"""🩺 التشخيص الأكاديمي — قراءة فقط، بقواعد ثابتة: الجدول الأسبوعي · المحاضرات · النصاب · الطلاب · البنية (شعب/مجموعات/مشترك)
وكل ملاحظة معها سببها والإجراء المقترح والأدلة. + «أثر التغيير» قبل تنفيذه."""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from ._active_semester import get_active_semester
from .deps import get_current_user, get_db, has_permission
from .rc_diagnose import _f

router = APIRouter(tags=["diagnose"])
AREAS = {
    "schedule": ("الجدول الأسبوعي", ("view_schedule", "manage_schedule")),
    "lectures": ("المحاضرات والجدول اليومي", ("view_lectures", "manage_lectures", "manage_schedule")),
    "workload": ("نصاب المدرسين", ("view_teaching_load", "manage_teaching_load")),
    "students": ("حالات الطلاب وتسجيلهم", ("view_students", "manage_students")),
    "structure": ("المستويات والشعب والمجموعات والمقررات المشتركة", ("view_courses", "manage_courses")),
}
WD_AR = {5: "السبت", 6: "الأحد", 0: "الاثنين", 1: "الثلاثاء", 2: "الأربعاء", 3: "الخميس", 4: "الجمعة"}
ST_AR = {"active": "مستمر", "repeat": "إعادة", "expelled": "مفصول", "frozen": "مجمَّد", "graduated": "متخرج", "withdrawn": "منسحب", "suspended": "موقوف"}
NAV = {"schedule": "/weekly-schedule", "courses": "/(tabs)/courses", "students": "/students", "load": "/teaching-load", "teachers": "/manage-teachers"}


def _can(user: dict, area: str) -> bool:
    return any(has_permission(user, p) for p in AREAS[area][1])


def _norm(s) -> str:
    return " ".join(str(s or "").split()).lower()


def _lv(x) -> str:
    try:
        return str(int(x))
    except (TypeError, ValueError):
        return str(x or "")


def _oids(ids) -> list:
    return [ObjectId(x) for x in ids if x and ObjectId.is_valid(str(x))]


def _today() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%d")


def _overlaps(items: list) -> list:
    """items: [(start_min, end_min, obj)] → أزواج متداخلة"""
    items = sorted((x for x in items if x[0] is not None and x[1] is not None), key=lambda x: x[0])
    out = []
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if b[0] >= a[1]:
                break
            out.append((a[2], b[2]))
    return out


class Ctx:
    """بيانات النطاق (قسم/كلية/فصل) محمّلة مرة واحدة"""

    async def load(self, db, user: dict, department_id: str = "", faculty_id: str = "", semester_id: str = ""):
        from .assistant_tools import _scope
        from .weekly_schedule import _faculty_slot_times, _effective_times, _t2m
        self.db, self.user = db, user
        self.sem = semester_id or (await get_active_semester(db) or {}).get("id", "")
        sdoc = await db.semesters.find_one({"_id": ObjectId(self.sem)}) if ObjectId.is_valid(self.sem) else None
        self.sem_doc = sdoc or {}
        self.today = _today()
        self.dn = {str(d["_id"]): d async for d in db.departments.find({}, {"name": 1, "faculty_id": 1})}
        if department_id:
            self.deps = [department_id]
        elif faculty_id:
            self.deps = [k for k, d in self.dn.items() if d.get("faculty_id") == faculty_id]
        else:
            self.deps = list(self.dn)
        cscope = await _scope(user, "courses")
        self.unscoped = not cscope and not department_id and not faculty_id
        semq = {"$or": [{"semester_id": self.sem}, {"semester_id": {"$in": [None, ""]}}, {"semester_id": {"$exists": False}}]} if self.sem else {}
        q = {"$and": [cscope, {"department_id": {"$in": self.deps}}, {"is_deleted": {"$ne": True}}, semq]}
        self.courses = {str(c["_id"]): c for c in await db.courses.find(q).to_list(5000)}
        if not self.courses and (department_id or faculty_id) and not await db.courses.find_one({"$and": [cscope, {"department_id": {"$in": self.deps}}]}):
            if cscope:
                raise HTTPException(status_code=403, detail="هذا القسم خارج نطاقك")
        self.deps = sorted({c.get("department_id") for c in self.courses.values() if c.get("department_id")} | (set(self.deps) if (department_id or faculty_id) else set()))
        self.active = {k: c for k, c in self.courses.items() if c.get("is_active") is not False}
        cids = list(self.courses)
        self.slots = await db.weekly_schedule.find({"$or": [{"course_id": {"$in": cids}}, {"department_id": {"$in": self.deps}, "semester_id": self.sem}]}).to_list(20000)
        extra = {s.get("course_id") for s in self.slots} - set(cids)
        self.other_courses = {str(c["_id"]): c async for c in db.courses.find({"_id": {"$in": _oids(extra)}})}
        self.teachers = {str(t["_id"]): t async for t in db.teachers.find({}, {"full_name": 1, "weekly_hours": 1, "is_active": 1, "department_id": 1})}
        self.rooms = {str(r["_id"]): r async for r in db.rooms.find({}, {"name": 1, "is_active": 1})}
        st = {}
        for f in {s.get("faculty_id", "") for s in self.slots}:
            st[f] = await _faculty_slot_times(db, f)
        for s in self.slots:
            a, b, _ = _effective_times(s, *st.get(s.get("faculty_id", ""), {}).get(s.get("slot_number"), ("", "")))
            s["_a"], s["_b"], s["_st"] = _t2m(a), _t2m(b), a
        self._t2m = _t2m
        self.settings = await db.schedule_settings.find_one({"_id": "global"}) or {}
        return self

    def cname(self, cid: str) -> str:
        c = self.courses.get(cid) or self.other_courses.get(cid) or {}
        return (c.get("name") or "؟").strip() + (f" (شعبة {c['section']})" if c.get("section") else "")

    def cloc(self, c: dict) -> str:
        return f"{(c.get('name') or '').strip()} — {self.dep(c.get('department_id'))} م{_lv(c.get('level'))}" + (f" شعبة {c['section']}" if c.get("section") else "")

    def dep(self, d) -> str:
        return (self.dn.get(d or "") or {}).get("name", "؟")

    def tname(self, t) -> str:
        return (self.teachers.get(t or "") or {}).get("full_name", "") or ("بدون مدرس" if not t else "مدرس محذوف")

    def sloc(self, s: dict) -> str:
        g = f" [{s.get('group_name') or 'مجموعة ' + str(s['group'])}]" if s.get("group") else ""
        return f"{self.cname(s.get('course_id', ''))}{g} — {s.get('day')} {s.get('_st') or 'فترة ' + str(s.get('slot_number'))}"

    def slot_hours(self, s: dict) -> float:
        return max((s["_b"] - s["_a"]) / 60, 0) if s.get("_a") is not None and s.get("_b") is not None else 0.0

    async def lectures(self) -> list:
        if not hasattr(self, "_lec"):
            self._lec = await self.db.lectures.find({"course_id": {"$in": list(self.courses)}}).to_list(100000)
        return self._lec

    async def enrolments(self) -> list:
        if not hasattr(self, "_enr"):
            self._enr = await self.db.enrollments.find({"course_id": {"$in": list(self.courses)}}, {"course_id": 1, "student_id": 1, "group": 1}).to_list(300000)
        return self._enr

    async def students(self) -> dict:
        if not hasattr(self, "_stu"):
            from .assistant_tools import _scope
            ids = {e["student_id"] for e in await self.enrolments()}
            q = {"$and": [await _scope(self.user, "students"), {"$or": [{"_id": {"$in": _oids(ids)}}, {"department_id": {"$in": self.deps}}]}]}
            self._stu = {str(s["_id"]): s async for s in self.db.students.find(q, {"full_name": 1, "student_id": 1, "level": 1, "section": 1, "department_id": 1, "status": 1,
                                                                                 "is_active": 1, "excluded_course_ids": 1})}
        return self._stu


def _sname(s: dict) -> str:
    return f"{s.get('full_name', '')} ({s.get('student_id', '')})"


def _shared_scopes(c: dict) -> set:
    return {(str(l.get("department_id") or ""), _lv(l.get("level"))) for l in c.get("shared_links") or [] if l.get("department_id")}


# ==================== 🗓️ الجدول الأسبوعي ====================
async def check_schedule(x: Ctx) -> list:
    from .schedule_integrity import ISSUE_LABELS, _scan
    out = []
    # 1) تكامل الخانات مع المقررات/الإسناد/القاعات (الفحص القائم)
    issues = []
    for fid in {(x.dn.get(d) or {}).get("faculty_id") for d in x.deps} - {None, ""}:
        _, iss = await _scan(x.db, fid, None)
        mine = {str(s["_id"]) for s in x.slots}
        issues += [i for i in iss if i["slot_id"] in mine]
    by: dict = {}
    for i in issues:
        by.setdefault(i["type"], []).append(i)
    for t, lst in by.items():
        fixable = all(i.get("fixable") for i in lst)
        out.append(_f(f"integrity_{t}", "high" if t in ("orphan_course", "teacher_mismatch", "group_mismatch", "archived_course_unmatched") else "medium", ISSUE_LABELS.get(t, t),
                      "خانة في الجدول لم تعد تطابق بيانات المقرر أو الإسناد أو القاعة (غالباً بعد تعديل المقرر أو حذف/أرشفة).",
                      "افتح الجدول الأسبوعي ← «فحص التكامل» ← إصلاح تلقائي." if fixable else "تحتاج معالجة يدوية كما في وصف كل خانة.", [i["desc"] for i in lst], NAV["schedule"]))

    # 2) تداخل الوقت الفعلي: مدرس / قاعة / شعبة
    def pairs(keyf, skip=None):
        g: dict = {}
        for s in x.slots:
            k = keyf(s)
            if k:
                g.setdefault((s.get("day"), k), []).append((s["_a"], s["_b"], s))
        res = []
        for lst in g.values():
            for a, b in _overlaps(lst):
                if a.get("merge_group_id") and a.get("merge_group_id") == b.get("merge_group_id"):
                    continue
                if skip and skip(a, b):
                    continue
                res.append(f"{x.sloc(a)} ↔ {x.sloc(b)}")
        return res

    def parallel_groups(a, b):
        if a.get("course_id") == b.get("course_id"):
            return (a.get("group") or "") != (b.get("group") or "")
        return bool(a.get("group") and b.get("group") and a.get("teacher_id") != b.get("teacher_id") and a.get("room_id") != b.get("room_id"))

    for code, title, keyf, skip, why in (
        ("clash_teacher", "تعارض مدرس: محاضرتان في الوقت نفسه", lambda s: s.get("teacher_id"), None, "المدرس نفسه في خانتين يتداخل وقتهما في اليوم نفسه."),
        ("clash_room", "تعارض قاعة: محاضرتان في القاعة نفسها والوقت نفسه", lambda s: s.get("room_id"), None, "القاعة نفسها محجوزة لخانتين يتداخل وقتهما."),
        ("clash_section", "تعارض شعبة: محاضرتان لطلاب الشعبة أنفسهم في الوقت نفسه", lambda s: (s.get("department_id"), _lv(s.get("level"))), lambda a, b: bool(a.get("section") and b.get("section") and a["section"] != b["section"]) or parallel_groups(a, b),
         "طلاب القسم/المستوى/الشعبة أنفسهم لهم خانتان يتداخل وقتهما (مقرر بلا شعبة يخص كل شعب المستوى؛ المجموعات المتوازية مستثناة).")):
        p = pairs(keyf, skip)
        if p:
            out.append(_f(code, "high", title, why, "انقل إحدى الخانتين إلى وقت آخر (أو غيّر المدرس/القاعة) من الجدول الأسبوعي. النظام يمنع التداخل عند الإدخال، فهذه بقايا قديمة أو من الاستيراد.", p, NAV["schedule"]))

    # 3) مقررات بلا خانات · 4) ساعات الجدول ≠ ساعات الخطة
    per: dict = {}
    for s in x.slots:
        per.setdefault(s.get("course_id"), {}).setdefault(s.get("group") or "", []).append(s)
    nos = [x.cloc(c) + f" — {x.tname(c.get('teacher_id'))}" for k, c in x.active.items() if k not in per]
    if nos:
        out.append(_f("no_slots", "medium", "مقررات نشطة غير مدرجة في الجدول الأسبوعي", "المقرر بلا خانة في الجدول لن تُولَّد له محاضرات ولن يظهر في الجدول اليومي لمدرّسه وطلابه.",
                      "أدرج المقرر في الجدول الأسبوعي (أو «إدراج غير المدرج تلقائياً»)، ثم ولّد المحاضرات. إن كان المقرر لا يُدرَّس هذا الفصل فعطّله.", nos, NAV["schedule"]))
    hrs = []
    for cid, groups in per.items():
        c = x.active.get(cid)
        if not c:
            continue
        plan = float(c.get("weekly_hours") or c.get("credit_hours") or 0)
        got = max(sum(x.slot_hours(s) for s in lst if s.get("slot_type") != "practical") for lst in groups.values())
        if plan and abs(got - plan) > 0.26:
            hrs.append(f"{x.cloc(c)}: في الجدول {got:g} ساعة والخطة {plan:g}")
    if hrs:
        out.append(_f("hours_mismatch", "medium", "ساعات المقرر في الجدول تختلف عن ساعاته الأسبوعية", "مجموع مدد خانات المقرر (النظرية) لا يساوي ساعاته الأسبوعية؛ يؤثر على نصاب المدرس الفعلي وعدد المحاضرات.",
                      "أضف/احذف خانة أو عدّل مدتها، أو صحّح الساعات الأسبوعية للمقرر إن كانت هي الخطأ.", hrs, NAV["schedule"]))

    # 5) خانات بلا مدرس / بلا قاعة · 6) خانات مقرر من فصل آخر · 7) يوم خارج أيام الدوام
    nt = [x.sloc(s) for s in x.slots if not s.get("teacher_id")]
    if nt:
        out.append(_f("slot_no_teacher", "high", "خانات بلا مدرس", "المحاضرات المولَّدة منها لن تظهر في جدول أي مدرس ولن تُحسب في نصاب.", "أسند المقرر (أو المجموعة) لمدرس من صفحة المقررات؛ الخانات تتبع الإسناد تلقائياً.", nt, NAV["courses"]))
    nr = [x.sloc(s) for s in x.slots if not s.get("room_id")]
    if nr:
        out.append(_f("slot_no_room", "info", "خانات بلا قاعة", "لن يُفحص تعارض القاعات لهذه الخانات، وتظهر المحاضرة بلا مكان.", "حدّد القاعة من الجدول الأسبوعي.", nr, NAV["schedule"]))
    osem = [x.sloc(s) for s in x.slots if x.sem and str((x.courses.get(s.get("course_id")) or x.other_courses.get(s.get("course_id")) or {}).get("semester_id") or x.sem) != x.sem]
    if osem:
        out.append(_f("slot_other_semester", "high", "خانات في جدول هذا الفصل مقرراتها من فصل آخر", "الجدول تابع للفصل؛ خانة مقررها من فصل آخر تولّد محاضرات لمقرر خطأ.",
                      "استبدل المقرر بمقرر الفصل الحالي (فحص التكامل يعيد الربط تلقائياً إن وُجد مكافئ).", osem, NAV["schedule"]))
    wd = set(x.settings.get("working_days") or [])
    off = [x.sloc(s) for s in x.slots if wd and s.get("day") not in wd]
    if off:
        out.append(_f("slot_off_day", "medium", "خانات في يوم خارج أيام الدوام", "اليوم ليس ضمن أيام الدوام في إعدادات الجدول.", "انقل الخانة أو أضف اليوم لأيام الدوام.", off, NAV["schedule"]))

    # 8) مشاركة بلا خانات
    orph = []
    for c in x.active.values():
        for l in c.get("shared_links") or []:
            sec = l.get("section") or ""
            if not any(s.get("course_id") == str(c["_id"]) and s.get("department_id") == l.get("department_id") and _lv(s.get("level")) == _lv(l.get("level")) and (s.get("section") or "") == sec for s in x.slots):
                orph.append(f"{x.cloc(c)} ← مشترك مع {x.dep(l.get('department_id'))} م{_lv(l.get('level'))}{' شعبة ' + sec if sec else ''} بلا خانة في جدولهم")
    if orph:
        out.append(_f("shared_no_slot", "medium", "مقرر مشترك بلا خانة في جدول القسم/المستوى المشارك", "المشاركة مسجّلة على المقرر لكن لا توجد خانة في جدول الطرف المشارك، فلا يظهر المقرر في جدول طلابه.",
                      "ادمج الخانة في جدول الطرف المشارك (دمج الشعب)، أو أزل المشاركة من «سلامة روابط المشاركة» في صفحة المقررات.", orph, NAV["courses"]))
    return out


# ==================== 📅 المحاضرات والجدول اليومي ====================
async def check_lectures(x: Ctx) -> list:
    from .schedule_integrity import expected_slot_teacher
    out, lecs = [], await x.lectures()
    live = [l for l in lecs if l.get("status") != "cancelled"]
    fut = [l for l in live if str(l.get("date") or "") >= x.today and l.get("status") == "scheduled"]
    lloc = lambda l: f"{x.cname(l.get('course_id', ''))}{' [' + (l.get('group_name') or 'مجموعة ' + str(l['group'])) + ']' if l.get('group') else ''} — {l.get('date')} {l.get('start_time')}"  # noqa: E731
    ended = bool(x.sem_doc.get("end_date")) and str(x.sem_doc["end_date"])[:10] < x.today

    # 1) لم تُولَّد
    slots_by: dict = {}
    for s in x.slots:
        slots_by.setdefault(s.get("course_id"), []).append(s)
    futc = {l.get("course_id") for l in fut}
    if not ended:
        ng = [x.cloc(c) for k, c in x.active.items() if k in slots_by and k not in futc]
        if ng:
            out.append(_f("not_generated", "high", "مقررات في الجدول الأسبوعي بلا محاضرات قادمة", "للمقرر خانات في الجدول الأسبوعي لكن لا توجد له محاضرات مجدولة من اليوم فصاعداً، فلا يظهر في الجدول اليومي.",
                          "من الجدول الأسبوعي ← «توليد المحاضرات» للفترة المطلوبة.", ng, NAV["schedule"]))
        part = []
        for cid, sl in slots_by.items():
            if cid not in futc or cid not in x.active:
                continue
            days = {(WD_AR.get(datetime.strptime(l["date"], "%Y-%m-%d").weekday()), l.get("group") or "") for l in fut if l.get("course_id") == cid}
            for s in sl:
                if (s.get("day"), s.get("group") or "") not in days and (s.get("day"), "") not in days:
                    part.append(x.sloc(s))
        if part:
            out.append(_f("slot_not_generated", "medium", "خانات في الجدول الأسبوعي بلا محاضرات قادمة في يومها", "أُضيفت الخانة أو نُقلت بعد التوليد ولم تُولَّد محاضراتها.",
                          "أعد «توليد المحاضرات» (لا يكرر الموجود).", part, NAV["schedule"]))

    # 2) مكررة
    seen: dict = {}
    for l in live:
        seen.setdefault((l.get("course_id"), l.get("date"), l.get("group") or ""), []).append((x._t2m(l.get("start_time")), x._t2m(l.get("end_time")), l))
    dup = [f"{lloc(a)} ↔ {b.get('start_time')}" for v in seen.values() if len(v) > 1 for a, b in _overlaps(v)]
    if dup:
        out.append(_f("lecture_dup", "high", "محاضرات مكررة أو متداخلة للمقرر نفسه في اليوم نفسه", "للمقرر (والمجموعة) محاضرتان يتداخل وقتهما في التاريخ نفسه — وُلِّدت مرتين بوقتين مختلفين أو أُضيفت يدوياً فوق المولَّدة؛ تتضاعف في التحضير والغياب ونصاب المدرس.",
                      "احذف/ألغِ النسخة الزائدة من محاضرات المقرر (أبقِ التي عليها تحضير).", dup, NAV["courses"]))

    # 3) مدرس المحاضرة ≠ مدرس المقرر/المجموعة
    tm = []
    for l in fut:
        c = x.courses.get(l.get("course_id")) or {}
        exp = expected_slot_teacher(c, {"group": l.get("group")})
        if (l.get("teacher_id") or "") != exp and not l.get("swap_id") and not l.get("substitute_teacher_id"):
            tm.append(f"{lloc(l)}: على {x.tname(l.get('teacher_id'))} والمسند {x.tname(exp)}")
    if tm:
        out.append(_f("lecture_teacher", "high", "محاضرات قادمة مدرّسها غير المسند للمقرر", "المحاضرة مسجّلة على مدرس آخر (أو بلا مدرس)، فلا تظهر في الجدول اليومي للمدرس المسند ولا يستطيع تحضيرها.",
                      "أعد حفظ إسناد المقرر (تعديل المقرر ← المدرس) لتُحدَّث المحاضرات القادمة، أو أعد توليد المحاضرات.", tm, NAV["courses"]))

    # 4) تعارض في اليوم نفسه: مدرس / قاعة
    for code, title, key in (("day_clash_teacher", "تعارض مدرس في الجدول اليومي", "teacher_id"), ("day_clash_room", "تعارض قاعة في الجدول اليومي", "room")):
        g: dict = {}
        for l in fut:
            if l.get(key):
                g.setdefault((l.get("date"), l[key]), []).append((x._t2m(l.get("start_time")), x._t2m(l.get("end_time")), l))
        res = []
        for (_, k), lst in g.items():
            for a, b in _overlaps(lst):
                sa = {(s.get("merge_group_id")) for s in slots_by.get(a.get("course_id"), []) if s.get("merge_group_id")}
                sb = {(s.get("merge_group_id")) for s in slots_by.get(b.get("course_id"), []) if s.get("merge_group_id")}
                if a.get("course_id") == b.get("course_id") and (a.get("group") or "") == (b.get("group") or "") or (sa & sb):
                    continue
                res.append(f"{x.tname(k) if key == 'teacher_id' else k}: {lloc(a)} ↔ {lloc(b)}")
        if res:
            out.append(_f(code, "high", title, "محاضرتان قادمتان يتداخل وقتهما في التاريخ نفسه (غالباً بعد إعادة جدولة أو تبديل أو توليد من جدول فيه تعارض).",
                          "أعد جدولة إحداهما، أو صحّح التعارض في الجدول الأسبوعي ثم «مزامنة أوقات المحاضرات».", res, NAV["schedule"]))

    # 5) محاضرات قادمة لا تطابق الجدول الأسبوعي الحالي
    stale = []
    for l in fut:
        if not l.get("generated_from_schedule") or l.get("rescheduled") or l.get("swap_id"):
            continue
        sl = slots_by.get(l.get("course_id"), [])
        day = WD_AR.get(datetime.strptime(l["date"], "%Y-%m-%d").weekday())
        if not any(s.get("day") == day and (s.get("_st") or "") == (l.get("start_time") or "") and (s.get("group") or "") in ("", l.get("group") or "") for s in sl):
            stale.append(lloc(l) + f" ({day})")
    if stale:
        out.append(_f("lecture_stale", "high", "محاضرات قادمة لا تطابق الجدول الأسبوعي الحالي", "عُدّل الجدول الأسبوعي (نقل/حذف/تغيير وقت) بعد توليد المحاضرات ولم تُحدَّث المحاضرات القادمة، فالجدول اليومي يعرض الموعد القديم.",
                      "من الجدول الأسبوعي ← «مزامنة أوقات المحاضرات»؛ وللخانات المحذوفة احذف محاضراتها القادمة ثم أعد التوليد.", stale, NAV["schedule"]))

    # 6) فصل المحاضرة ≠ فصل المقرر · 7) خارج تواريخ الفصل · 8) فائتة لم تُنفَّذ
    osem = [lloc(l) for l in live if l.get("semester_id") and (x.courses.get(l.get("course_id")) or {}).get("semester_id") and str(l["semester_id"]) != str(x.courses[l["course_id"]]["semester_id"])]
    if osem:
        out.append(_f("lecture_semester", "high", "محاضرات فصلها غير فصل مقررها", "تظهر في تقارير فصل آخر وتغيب عن فصل مقررها.", "بلّغ إدارة النظام لتصحيح فصل هذه المحاضرات (لا يُصحَّح من الواجهة).", osem))
    sd, ed = str(x.sem_doc.get("start_date") or "")[:10], str(x.sem_doc.get("end_date") or "")[:10]
    if sd and ed:
        oo = [lloc(l) for l in live if l.get("semester_id") == x.sem and not (sd <= str(l.get("date") or "") <= ed)]
        if oo:
            out.append(_f("lecture_out_of_term", "medium", "محاضرات خارج تواريخ الفصل", f"تاريخها قبل {sd} أو بعد {ed}.", "صحّح تواريخ الفصل من إعدادات الفصول، أو احذف المحاضرات الخارجة.", oo))
    elif x.sem:
        out.append(_f("term_no_dates", "medium", "الفصل الدراسي بلا تاريخ بداية/نهاية", "بلا تواريخ لا يُعرف مدى التوليد ولا تُفحص المحاضرات الخارجة عن الفصل.", "حدّد تاريخي بداية ونهاية الفصل من إعدادات الفصول.", [x.sem_doc.get("name", "")]))
    past: dict = {}
    for l in live:
        if l.get("status") == "scheduled" and str(l.get("date") or "") < x.today:
            past[l.get("teacher_id") or ""] = past.get(l.get("teacher_id") or "", 0) + 1
    if past:
        out.append(_f("lecture_missed", "medium", "محاضرات فات موعدها ولم تُحضَّر ولم تُلغَ", "تبقى «مجدولة» فلا تُحسب منفَّذة في نصاب المدرس ولا في نسب غياب الطلاب.",
                      "يحضّرها المدرس (أو تُسجَّل غياب مدرس/تُلغى بسبب) من صفحة محاضرات المقرر.", [f"{x.tname(t)}: {n} محاضرة" for t, n in sorted(past.items(), key=lambda kv: -kv[1])]))
    return out


# ==================== ⚖️ نصاب المدرسين ====================
async def check_workload(x: Ctx) -> list:
    out, db = [], x.db
    loads = await db.teaching_loads.find({"course_id": {"$in": list(x.courses)}}).to_list(20000)
    by_c: dict = {}
    for l in loads:
        by_c.setdefault(l["course_id"], []).append(l)
    nt = [x.cloc(c) for c in x.active.values() if not c.get("teacher_id") and not any(g.get("teacher_id") for g in c.get("groups") or [])]
    if nt:
        out.append(_f("course_no_teacher", "high", "مقررات نشطة بلا مدرس", "لا تدخل في نصاب أحد، ومحاضراتها لا تظهر في جدول أي مدرس.", "أسند المقرر من صفحة المقررات أو العبء التدريسي.", nt, NAV["courses"]))
    inact = [f"{x.cloc(c)}: {x.tname(c.get('teacher_id'))}" for c in x.active.values() if c.get("teacher_id") and (x.teachers.get(c["teacher_id"]) or {"is_active": None}).get("is_active") in (False, None)]
    if inact:
        out.append(_f("teacher_inactive", "high", "مقررات مسندة لمدرس معطَّل أو محذوف", "المدرس لا يظهر في تقارير النصاب ولا يستطيع الدخول للتحضير.", "أسند المقرر لمدرس فعّال، أو أعد تفعيل المدرس.", inact, NAV["courses"]))
    miss, wrong, dupl, hdiff = [], [], [], []
    sched: dict = {}
    seen = set()
    w = float(x.settings.get("practical_hour_weight", 0.5))
    tact: dict = {}
    for s in x.slots:
        g = s.get("merge_group_id")
        if g and g in seen:
            continue
        seen.add(g)
        h = x.slot_hours(s) * (w if s.get("slot_type") == "practical" else 1)
        sched[s.get("course_id")] = sched.get(s.get("course_id"), 0) + h
        if s.get("teacher_id"):
            tact[s["teacher_id"]] = tact.get(s["teacher_id"], 0) + h
    for k, c in x.active.items():
        ls = by_c.get(k, [])
        if c.get("excluded_from_load"):
            continue
        if c.get("teacher_id") and not any(l["teacher_id"] == c["teacher_id"] for l in ls):
            miss.append(f"{x.cloc(c)}: {x.tname(c['teacher_id'])}")
        gt = {g.get("teacher_id") for g in c.get("groups") or []}
        wrong += [f"{x.cloc(c)}: عبء مسجّل على {x.tname(l['teacher_id'])} والمسند {x.tname(c.get('teacher_id'))}" for l in ls if l["teacher_id"] != c.get("teacher_id") and l["teacher_id"] not in gt]
        tl = [l["teacher_id"] for l in ls]
        if len(tl) != len(set(tl)):
            dupl.append(x.cloc(c))
        for l in ls:
            if k in sched and l["teacher_id"] == c.get("teacher_id") and not c.get("groups") and abs(float(l.get("weekly_hours") or 0) - sched[k]) > 0.26:
                hdiff.append(f"{x.cloc(c)}: العبء المسجّل {float(l.get('weekly_hours') or 0):g} والجدول الفعلي {sched[k]:g}")
    for code, sev, title, why, fix, items in (
        ("load_missing", "high", "مقررات مسندة بلا سجل عبء تدريسي", "المقرر مسند للمدرس لكنه غير محسوب في نصابه.", "افتح العبء التدريسي ← «مزامنة» (ينشئ السجلات الناقصة).", miss),
        ("load_wrong_teacher", "high", "سجل عبء على مدرس غير المسند للمقرر", "بقايا إسناد قديم: يُحسب المقرر في نصاب مدرس لا يدرّسه.", "العبء التدريسي ← «تنظيف السجلات اليتيمة» ثم «مزامنة».", wrong),
        ("load_duplicate", "high", "سجل عبء مكرر للمقرر والمدرس أنفسهما", "يُحسب المقرر مرتين في النصاب.", "احذف السجل المكرر من العبء التدريسي.", dupl),
        ("load_hours_diff", "medium", "ساعات العبء المسجّلة تختلف عن ساعات الجدول الفعلية", "النصاب «المسجّل» يُحسب من سجل العبء، و«الفعلي» من مدد خانات الجدول (العملي بوزن مخفّض)، وهما مختلفان لهذا المقرر.",
         "وحّد: عدّل ساعات العبء، أو صحّح مدة/عدد خانات المقرر في الجدول.", hdiff)):
        if items:
            out.append(_f(code, sev, title, why, fix, items, NAV["load"]))
    orphan = await db.teaching_loads.count_documents({"semester_id": x.sem, "course_id": {"$nin": [str(c["_id"]) async for c in db.courses.find({}, {"_id": 1})]}}) if x.unscoped and x.sem else 0
    if orphan:
        out.append(_f("load_orphan", "medium", "سجلات عبء لمقررات محذوفة", "لا تظهر في التقارير لكنها بقايا في البيانات.", "العبء التدريسي ← «تنظيف السجلات اليتيمة».", [f"{orphan} سجل"], NAV["load"]))
    # النصاب: المسجّل مقابل نصاب المدرس
    tot: dict = {}
    for k, ls in by_c.items():
        c = x.active.get(k)
        if c and not c.get("excluded_from_load"):
            for l in ls:
                tot[l["teacher_id"]] = tot.get(l["teacher_id"], 0) + float(l.get("weekly_hours") or 0)
    under, over, non = [], [], []
    for t, h in tot.items():
        n = (x.teachers.get(t) or {}).get("weekly_hours")
        try:
            n = float(n) if n not in (None, "") else None
        except (TypeError, ValueError):
            n = None
        if not n:
            non.append(f"{x.tname(t)}: مسند {h:g} ساعة")
        elif h < n - 0.01:
            under.append(f"{x.tname(t)}: {h:g} من نصاب {n:g} (ينقصه {n - h:g})")
        elif h > n + 0.01:
            over.append(f"{x.tname(t)}: {h:g} من نصاب {n:g} (زائد {h - n:g})")
    for code, sev, title, why, fix, items in (
        ("nisab_missing", "medium", "مدرسون بلا نصاب محدَّد", "بلا نصاب لا يُحسب النقص ولا الساعات الإضافية للمدرس.", "حدّد النصاب الأسبوعي في بيانات المدرس.", non),
        ("nisab_under", "info", "مدرسون دون النصاب", "الساعات المسندة أقل من النصاب (ضمن المقررات المفحوصة في هذا النطاق فقط؛ قد يدرّس في قسم آخر).", "راجع الإسناد.", under),
        ("nisab_over", "info", "مدرسون فوق النصاب (ساعات إضافية)", "الزائد يُحسب ساعات إضافية.", "للعلم — راجع إن كان غير مقصود.", over)):
        if items:
            out.append(_f(code, sev, title, why, fix, items, NAV["teachers"] if code == "nisab_missing" else NAV["load"]))
    exc = [x.cloc(c) for c in x.active.values() if c.get("excluded_from_load")]
    if exc:
        out.append(_f("load_excluded", "info", "مقررات خارج النصاب", "معلَّمة «مقرر إضافي خارج النصاب» فلا تُحسب في نصاب مدرّسها.", "للعلم.", exc, NAV["courses"]))
    nocr = [x.cloc(c) for c in x.active.values() if c.get("credit_hours") in (None, "")]
    if nocr:
        out.append(_f("course_no_hours", "medium", "مقررات بلا ساعات معتمدة", "عند الإسناد يُنشأ لها عبء بـ3 ساعات افتراضياً، وقد لا يكون صحيحاً.", "حدّد الساعات من صفحة المقررات ثم راجع ساعات العبء.", nocr, NAV["courses"]))
    gnt = [f"{x.cloc(c)}: {g.get('name') or g.get('key')}" for c in x.active.values() for g in c.get("groups") or [] if not g.get("teacher_id") and not c.get("teacher_id")]
    if gnt:
        out.append(_f("group_no_teacher", "high", "مجموعات بلا مدرس", "لا مدرس للمجموعة ولا للمقرر.", "أسند المجموعة من صفحة مجموعات المقرر.", gnt, NAV["courses"]))
    return out


# ==================== 🎓 الطلاب: الحالة والمستوى والتسجيل ====================
async def check_students(x: Ctx) -> list:
    out = []
    enr, stu = await x.enrolments(), await x.students()
    by_s: dict = {}
    for e in enr:
        by_s.setdefault(e["student_id"], []).append(e)
    bad_st = [f"{_sname(s)} — {ST_AR.get(s.get('status'), s.get('status'))}: {len(by_s[k])} مقرر" for k, s in stu.items() if k in by_s and (s.get("status") or "active") not in ("active", "repeat")]
    if bad_st:
        out.append(_f("status_enrolled", "medium", "طلاب غير مستمرين ما زالوا مسجّلين في مقررات الفصل", "تغيير حالة الطالب (مفصول/مجمَّد/متخرج…) لا يحذف تسجيله؛ يبقى في كشوف الحضور والنتائج.",
                      "إن كانت الحالة نهائية فألغِ تسجيله من مقررات الفصل (صفحة الطالب ← المقررات)، وإن عاد فأعد حالته «مستمر».", bad_st, NAV["students"]))
    rep = [f"{_sname(s)}: {len(by_s[k])} مقرر" for k, s in stu.items() if k in by_s and s.get("status") == "repeat"]
    if rep:
        out.append(_f("repeat_enrolled", "medium", "طلاب حالتهم «إعادة» مسجّلون في مقررات", "حالة «إعادة» تُخرج الطالب من كشوف مركز النتائج (لا تُرصد له درجات).", "إن كان يدرس فعلاً هذا الفصل فغيّر حالته إلى «مستمر».", rep, NAV["students"]))
    in_deps = {k: s for k, s in stu.items() if s.get("department_id") in x.deps}
    none = [f"{_sname(s)} — {x.dep(s.get('department_id'))} م{_lv(s.get('level'))}" for k, s in in_deps.items() if (s.get("status") or "active") == "active" and s.get("is_active") is not False and k not in by_s]
    if none:
        out.append(_f("active_no_courses", "high", "طلاب مستمرون بلا أي مقرر في هذا الفصل", "الطالب لا يظهر في أي كشف حضور أو نتيجة. يحدث بعد إضافة/استيراد طلاب أو ترحيل بلا تسجيل، أو لعدم وجود مقررات لمستواه/شعبته.",
                      "سجّله في مقررات مستواه (صفحة المقرر ← الطلاب ← تسجيل طلاب المستوى/الشعبة)، أو تحقق من مستواه وشعبته.", none, NAV["students"]))
    nolv = [_sname(s) for s in in_deps.values() if not s.get("level") or not s.get("department_id")]
    if nolv:
        out.append(_f("student_no_level", "high", "طلاب بلا مستوى أو قسم", "لا يدخلون في أي كشف مستوى.", "أكمل بيانات الطالب.", nolv, NAV["students"]))
    other, sec, miss = [], [], []
    # المقررات المتوقعة لكل (قسم، مستوى، شعبة)
    for k, s in stu.items():
        if (s.get("status") or "active") != "active":
            continue
        sk = (str(s.get("department_id") or ""), _lv(s.get("level")))
        mine = {e["course_id"] for e in by_s.get(k, [])}
        for cid in mine:
            c = x.courses.get(cid) or {}
            ck = (str(c.get("department_id") or ""), _lv(c.get("level")))
            if ck != sk and sk not in _shared_scopes(c):
                other.append(f"{_sname(s)} ({x.dep(sk[0])} م{sk[1]}) في {x.cloc(c)}")
            elif ck == sk and c.get("section") and s.get("section") and c["section"] != s["section"] and not c.get("shared_links"):
                sec.append(f"{_sname(s)} شعبته «{s['section']}» مسجّل في {x.cloc(c)}")
        if k in by_s and s.get("department_id") in x.deps:
            names_have = {_norm((x.courses.get(c) or {}).get("name")) for c in mine}
            exp = {_norm(c.get("name")): c for c in x.active.values() if (str(c.get("department_id") or ""), _lv(c.get("level"))) == sk and (not c.get("section") or not s.get("section") or c["section"] == s["section"])
                   and str(c["_id"]) not in (s.get("excluded_course_ids") or [])}
            lack = [c.get("name", "").strip() for n, c in exp.items() if n not in names_have]
            if lack:
                miss.append(f"{_sname(s)}: ينقصه {len(lack)} — {'، '.join(lack[:4])}")
    for code, sev, title, why, fix, items in (
        ("enrol_other_scope", "medium", "طلاب مسجّلون في مقرر قسم أو مستوى آخر (غير مشترك)", "قد يكون حامل مادة، أو تسجيلاً خطأ، أو بقي بعد ترحيل الطالب/تغيير مستواه. لا يدخل هذا المقرر في ملخص نتيجة مستواه.",
         "إن كان خطأ فاحذف التسجيل. إن كان المقرر مشتركاً فاربطه بقسم الطالب ومستواه. حامل المادة تُدخل نتيجته من «النتائج السابقة».", other),
        ("enrol_other_section", "medium", "طلاب مسجّلون في شعبة غير شعبتهم", "شعبة الطالب في بياناته تخالف شعبة المقرر المسجّل فيه.", "صحّح شعبة الطالب، أو انقل تسجيله للشعبة الصحيحة.", sec),
        ("enrol_missing", "medium", "طلاب ينقصهم مقررات من مقررات مستواهم وشعبتهم", "أُضيف المقرر بعد تسجيل الطلاب، أو أُضيف الطالب/رُحّل بعد تسجيل زملائه، أو حُذف تسجيله.",
         "صفحة المقرر ← الطلاب ← «تسجيل طلاب المستوى/الشعبة». إن كان الإعفاء مقصوداً فاستثنِ المقرر للطالب.", miss)):
        if items:
            out.append(_f(code, sev, title, why, fix, items, NAV["courses"]))
    dbl: dict = {}
    for k, es in by_s.items():
        g: dict = {}
        for e in es:
            c = x.courses.get(e["course_id"]) or {}
            g.setdefault((_norm(c.get("name")), c.get("department_id"), _lv(c.get("level"))), []).append(c)
        for cs in g.values():
            if len(cs) > 1 and k in stu:
                dbl[k] = f"{_sname(stu[k])} — {cs[0].get('name', '').strip()}: الشعب {'، '.join(c.get('section') or '—' for c in cs)}"
    if dbl:
        out.append(_f("double_enrol", "high", "طلاب مسجّلون في شعبتين للمقرر نفسه", "يظهر الطالب في كشفين، ويتضاعف غيابه، وقد ينقسم المقرر عمودين في ملخص النتائج.", "احذف التسجيل الزائد من صفحة طلاب المقرر.", list(dbl.values()), NAV["courses"]))
    return out


# ==================== 🧩 المستويات والشعب والمجموعات والمشترك ====================
async def check_structure(x: Ctx) -> list:
    out = []
    enr, stu = await x.enrolments(), await x.students()
    by_c: dict = {}
    for e in enr:
        by_c.setdefault(e["course_id"], []).append(e)
    # مقررات مكررة · ساعات مختلفة بين الشعب
    g: dict = {}
    for c in x.active.values():
        g.setdefault((c.get("department_id"), _lv(c.get("level")), _norm(c.get("name"))), []).append(c)
    dup = [f"{x.cloc(cs[0])} × {n}" for cs in g.values() for sec in {c.get("section") or "" for c in cs} if (n := sum(1 for c in cs if (c.get("section") or "") == sec)) > 1]
    if dup:
        out.append(_f("course_dup", "high", "مقرر مكرر (الاسم والقسم والمستوى والشعبة أنفسها)", "نسختان للمقرر نفسه: يتوزع الطلاب والمحاضرات والدرجات بينهما.", "صفحة المقررات ← أدوات ← «دمج المكررات».", dup, NAV["courses"]))
    cr = [f"{cs[0].get('name', '').strip()} — {x.dep(cs[0].get('department_id'))} م{_lv(cs[0].get('level'))}: " + "، ".join(f"شعبة {c.get('section') or '—'} = {c.get('credit_hours') if c.get('credit_hours') is not None else 'غير محددة'}" for c in cs)
          for cs in g.values() if len({str(c.get("credit_hours")) for c in cs}) > 1]
    if cr:
        out.append(_f("credits_mismatch", "high", "ساعات معتمدة مختلفة بين شعب المقرر نفسه", "يغيّر المعدل ونسبة الرسوب بين طلاب الشعب، ويفصل المقرر عمودين في ملخص النتائج.", "وحّد الساعات من صفحة المقررات.", cr, NAV["courses"]))
    # شعب: مقرر لشعبة بلا طلاب · طلاب شعبة بلا مقررات
    ssec: dict = {}
    for s in stu.values():
        if (s.get("status") or "active") == "active" and s.get("department_id") in x.deps:
            ssec.setdefault((s.get("department_id"), _lv(s.get("level"))), {}).setdefault(s.get("section") or "", 0)
            ssec[(s.get("department_id"), _lv(s.get("level")))][s.get("section") or ""] += 1
    csec: dict = {}
    for c in x.active.values():
        csec.setdefault((c.get("department_id"), _lv(c.get("level"))), set()).add(c.get("section") or "")
    a, b, c0 = [], [], []
    for k, secs in csec.items():
        have = ssec.get(k, {})
        if not have:
            c0.append(f"{x.dep(k[0])} م{k[1]}: {sum(1 for c in x.active.values() if (c.get('department_id'), _lv(c.get('level'))) == k)} مقرر بلا طلاب مستمرين في المستوى")
            continue
        a += [f"{x.dep(k[0])} م{k[1]}: مقررات للشعبة «{s}» ولا طلاب فيها (شعب الطلاب: {'، '.join(x or 'بلا شعبة' for x in have)})" for s in secs if s and s not in have]
        if any(secs - {""}) and "" not in secs:
            b += [f"{x.dep(k[0])} م{k[1]}: {n} طالب {'في الشعبة «' + s + '»' if s else 'بلا شعبة'} ولا مقررات لشعبتهم" for s, n in have.items() if s not in secs]
    for k, have in ssec.items():
        if k not in csec:
            b.append(f"{x.dep(k[0])} م{k[1]}: {sum(have.values())} طالب مستمر ولا مقررات للمستوى في هذا الفصل")
    for code, sev, title, why, fix, items, nav in (
        ("section_no_students", "medium", "مقررات لشعبة لا طلاب فيها", "اسم الشعبة في المقرر لا يطابق شعبة أي طالب (اختلاف كتابة مثل «أ» و«ا»، أو شعبة لم يُوزَّع طلابها).", "وحّد اسم الشعبة بين المقررات وبيانات الطلاب، أو وزّع الطلاب على الشعب.", a, NAV["courses"]),
        ("students_no_section_courses", "high", "طلاب لا مقررات لشعبتهم أو مستواهم", "لن يُسجَّلوا تلقائياً في أي مقرر ولن يظهر لهم جدول.", "أنشئ مقررات الشعبة/المستوى (توليد من الخطة)، أو صحّح شعبة الطلاب.", b, NAV["students"]),
        ("level_no_students", "info", "مستويات لها مقررات بلا طلاب", "قد يكون مستوى بلا طلاب هذا الفصل.", "عطّل المقررات إن كانت لا تُدرَّس.", c0, NAV["courses"])):
        if items:
            out.append(_f(code, sev, title, why, fix, items, nav))
    # مجموعات
    ng, bk, eg, gs = [], [], [], []
    slot_groups: dict = {}
    for s in x.slots:
        slot_groups.setdefault(s.get("course_id"), set()).add(s.get("group") or "")
    for k, c in x.active.items():
        keys = {str(gr.get("key")) for gr in c.get("groups") or []}
        if not keys:
            continue
        es = by_c.get(k, [])
        n = sum(1 for e in es if not e.get("group"))
        if n:
            ng.append(f"{x.cloc(c)}: {n} طالب بلا مجموعة")
        n = sum(1 for e in es if e.get("group") and str(e["group"]) not in keys)
        if n:
            bk.append(f"{x.cloc(c)}: {n} طالب في مجموعة غير موجودة")
        for gr in c["groups"]:
            if not any(str(e.get("group")) == str(gr.get("key")) for e in es):
                eg.append(f"{x.cloc(c)}: {gr.get('name') or gr.get('key')}")
        sg = slot_groups.get(k, set()) - {""}
        if sg and keys - sg:
            gs.append(f"{x.cloc(c)}: " + "، ".join((gr.get("name") or str(gr.get("key"))) for gr in c["groups"] if str(gr.get("key")) not in sg) + " بلا خانة")
    for code, sev, title, why, fix, items in (
        ("group_unassigned", "medium", "طلاب بلا مجموعة في مقرر مقسّم إلى مجموعات", "لا يظهرون في كشف تحضير أي مجموعة (يظهرون فقط في المحاضرات العامة للمقرر).", "صفحة المقرر ← المجموعات ← وزّع الطلاب.", ng),
        ("group_bad_key", "high", "طلاب في مجموعة محذوفة", "حُذفت المجموعة أو أُعيد ترقيمها وبقي تسجيل الطلاب عليها.", "أعد توزيع هؤلاء الطلاب على المجموعات الحالية.", bk),
        ("group_empty", "info", "مجموعات بلا طلاب", "مجموعة معرَّفة ولم يُوزَّع عليها أحد.", "وزّع الطلاب أو احذف المجموعة.", eg),
        ("group_no_slot", "medium", "مجموعات بلا خانة في الجدول", "لبعض مجموعات المقرر خانات ولهذه لا؛ لن تُولَّد لها محاضرات.", "أضف خانة للمجموعة في الجدول الأسبوعي.", gs)):
        if items:
            out.append(_f(code, sev, title, why, fix, items, NAV["courses"]))
    # مشترك
    bad, nost, mg = [], [], []
    for k, c in x.active.items():
        for l in c.get("shared_links") or []:
            d, lv = str(l.get("department_id") or ""), _lv(l.get("level"))
            if d not in x.dn:
                bad.append(f"{x.cloc(c)}: مشاركة مع قسم محذوف")
            elif not any((str((stu.get(e["student_id"]) or {}).get("department_id") or ""), _lv((stu.get(e["student_id"]) or {}).get("level"))) == (d, lv) for e in by_c.get(k, [])):
                nost.append(f"{x.cloc(c)}: لا طلاب مسجّلون من {x.dep(d)} م{lv}")
    groups: dict = {}
    for s in x.slots:
        if s.get("merge_group_id"):
            groups.setdefault(s["merge_group_id"], []).append(s)
    for lst in groups.values():
        if len({(s.get("day"), s.get("_a"), s.get("_b")) for s in lst}) > 1 or len({s.get("teacher_id") for s in lst}) > 1 or len({s.get("room_id") for s in lst}) > 1:
            mg.append(x.sloc(lst[0]) + " — أعضاء المحاضرة المشتركة يختلفون في الوقت أو المدرس أو القاعة")
    for code, sev, title, why, fix, items in (
        ("shared_bad_link", "high", "مشاركة مع قسم غير موجود", "رابط المشاركة يشير إلى قسم محذوف.", "أزل المشاركة من «سلامة روابط المشاركة».", bad),
        ("shared_no_students", "medium", "مقرر مشترك لا طلاب مسجّلون فيه من الطرف المشارك", "المشاركة تجمع الجدول فقط؛ طلاب الطرف المشارك لم يُسجَّلوا في المقرر، فلا يظهرون في تحضيره ولا يدخل في نتيجتهم.",
         "سجّل طلاب القسم/المستوى المشارك في المقرر (صفحة المقرر ← الطلاب).", nost),
        ("shared_out_of_sync", "high", "محاضرة مشتركة أعضاؤها غير متطابقين", "خانات المحاضرة المشتركة يجب أن تتطابق في اليوم والوقت والمدرس والقاعة؛ اختلافها يولّد محاضرات متضاربة.", "فكّ الدمج ثم أعد دمج الخانات من الجدول الأسبوعي.", mg)):
        if items:
            out.append(_f(code, sev, title, why, fix, items, NAV["schedule"] if code == "shared_out_of_sync" else NAV["courses"]))
    return out


CHECKS = {"schedule": check_schedule, "lectures": check_lectures, "workload": check_workload, "students": check_students, "structure": check_structure}


async def diagnose(db, user: dict, area: str = "all", department_id: str = "", faculty_id: str = "", semester_id: str = "") -> dict:
    areas = [a for a in (CHECKS if area in ("all", "") else [area]) if a in CHECKS and _can(user, a)]
    if not areas:
        raise HTTPException(status_code=403, detail="لا تملك صلاحية عرض هذا الفحص")
    x = await Ctx().load(db, user, department_id, faculty_id, semester_id)
    order = {"high": 0, "medium": 1, "info": 2}
    res = []
    for a in areas:
        fs = sorted(await CHECKS[a](x), key=lambda f: order[f["severity"]])
        res.append({"area": a, "title": AREAS[a][0], "summary": {k: sum(1 for f in fs if f["severity"] == k) for k in order}, "findings": fs})
    return {"semester": x.sem_doc.get("name", ""), "scope": "، ".join(x.dep(d) for d in x.deps[:6]) + (" …" if len(x.deps) > 6 else ""),
            "counts": {"courses": len(x.active), "slots": len(x.slots)}, "areas": res,
            "note": "فحص آلي بقواعد ثابتة على البيانات الحالية. ما لا يظهر هنا لم يُفحص، وليس بالضرورة سليماً."}


@router.get("/diagnose/academic")
async def get_diagnose(area: str = "all", department_id: str = "", faculty_id: str = "", semester_id: str = "", current_user: dict = Depends(get_current_user)):
    return await diagnose(get_db(), current_user, area, department_id, faculty_id, semester_id)


# ==================== 🔮 أثر التغيير (قبل التنفيذ) ====================
async def _find(db, col: str, scope: dict, ident: str, fields: tuple) -> list:
    import re
    if ObjectId.is_valid(ident):
        d = await db[col].find_one({"$and": [scope, {"_id": ObjectId(ident)}]})
        return [d] if d else []
    rx = {"$regex": re.escape(ident.strip()), "$options": "i"}
    return await db[col].find({"$and": [scope, {"$or": [{f: rx} for f in fields]}]}).limit(8).to_list(8)


async def impact(db, user: dict, kind: str, ident: str, semester_id: str = "") -> dict:
    """ماذا يترتب على تعديل مقرر/مدرس/طالب، وما الذي يحدّثه النظام تلقائياً وما الذي يبقى على المستخدم"""
    from .assistant_tools import _scope
    today = _today()
    sem = semester_id or (await get_active_semester(db) or {}).get("id", "")
    if kind == "course":
        if not _can(user, "structure"):
            raise HTTPException(status_code=403, detail="غير مصرح")
        found = await _find(db, "courses", {"$and": [await _scope(user, "courses"), {"semester_id": sem} if sem and not ObjectId.is_valid(ident) else {}]}, ident, ("name", "code"))
        if len(found) != 1:
            return {"matches": [{"id": str(c["_id"]), "name": c.get("name"), "level": c.get("level"), "section": c.get("section") or ""} for c in found], "note": "حدّد مقرراً واحداً بمعرّفه" if found else "لم أجد المقرر"}
        c, cid = found[0], str(found[0]["_id"])
        n = {"slots": await db.weekly_schedule.count_documents({"course_id": cid}),
             "future_lectures": await db.lectures.count_documents({"course_id": cid, "date": {"$gte": today}, "status": "scheduled"}),
             "done_lectures": await db.lectures.count_documents({"course_id": cid, "status": "completed"}),
             "students": await db.enrollments.count_documents({"course_id": cid}),
             "attendance": await db.attendance.count_documents({"course_id": cid}),
             "marks": await db.rc_marks.count_documents({"course_id": cid}),
             "loads": await db.teaching_loads.count_documents({"course_id": cid}),
             "groups": len(c.get("groups") or []), "shared_links": len(c.get("shared_links") or [])}
        A = []
        A.append({"action": "تغيير المدرس", "auto": [f"تُحدَّث خانات الجدول ({n['slots']}) إلى المدرس الجديد (عدا مجموعات لها مدرّسها)", f"تُنقل المحاضرات القادمة غير المنفَّذة ({n['future_lectures']}) للمدرس الجديد",
                  f"المحاضرات المنفَّذة ({n['done_lectures']}) تبقى محسوبة للمدرس القديم", "يُحذف عبء المدرس القديم ويُنشأ عبء للجديد بساعات المقرر"],
                  "todo": ["افحص تعارض المدرس الجديد في الجدول الأسبوعي (قد يكون له محاضرة في الوقت نفسه)", "راجع نصاب المدرسَين بعد التغيير"]})
        A.append({"action": "تغيير المستوى أو الشعبة", "auto": [f"تُنقل خانات الجدول ({n['slots']}) إلى المستوى/الشعبة الجديدة"],
                  "todo": [f"الطلاب المسجّلون ({n['students']}) يبقون كما هم — احذف تسجيل غير المعنيين وسجّل طلاب المستوى/الشعبة الجديدة", "افحص تعارض الشعبة في الجدول بعد النقل",
                           "المحاضرات القادمة تبقى بمواعيدها — راجع الجدول اليومي لطلاب المستوى/الشعبة الجديدة"] + ([f"في المقرر درجات مرصودة ({n['marks']}) ستنتقل معه إلى كشوف المستوى الجديد"] if n["marks"] else [])})
        A.append({"action": "تغيير الساعات المعتمدة/الأسبوعية", "auto": [],
                  "todo": ["سجل العبء التدريسي لا يتغير تلقائياً — عدّل ساعاته أو أعد المزامنة", "عدّل عدد/مدة خانات الجدول لتطابق الساعات ثم أعد توليد/مزامنة المحاضرات",
                           "وحّد الساعات في كل شعب المقرر (اختلافها يفصل المقرر عمودين في ملخص النتائج)"] + (["النقاط ونسبة الرسوب في مركز النتائج ستُحسب بالساعات الجديدة فوراً"] if n["marks"] else [])})
        A.append({"action": "حذف المقرر", "auto": [f"تُحذف خاناته من الجدول ({n['slots']}) وسجلات عبئه ({n['loads']})"],
                  "todo": ([f"الحذف العادي مرفوض: فيه {n['students']} طالب مسجّل — استخدم «الحذف الآمن»"] if n["students"] else [])
                  + ([f"فيه {n['done_lectures']} محاضرة منفَّذة و{n['attendance']} سجل حضور و{n['marks']} درجة — الحذف يُفقدها؛ الأفضل «تعطيل» المقرر"] if (n["done_lectures"] or n["attendance"] or n["marks"]) else [])
                  + ([f"له {n['shared_links']} رابط مشاركة — فُكّ المشاركة أولاً"] if n["shared_links"] else [])})
        A.append({"action": "جعله مشتركاً مع قسم/مستوى آخر", "auto": ["تظهر خانته في جدول الطرف المشارك، وتُحسب المحاضرة مرة واحدة في نصاب المدرس"],
                  "todo": ["سجّل طلاب الطرف المشارك في المقرر (المشاركة لا تسجّلهم)", "في مركز النتائج: لكل طرف كشفه ولائحته واعتماده — يرصد كل قسم لطلابه", "افحص تعارض شعبة الطرف المشارك في وقت المحاضرة"]})
        return {"course": {"id": cid, "name": c.get("name"), "level": c.get("level"), "section": c.get("section") or "", "credit_hours": c.get("credit_hours")}, "linked": n, "actions": A}
    if kind == "teacher":
        if not _can(user, "workload") and not has_permission(user, "view_teachers"):
            raise HTTPException(status_code=403, detail="غير مصرح")
        found = await _find(db, "teachers", await _scope(user, "teachers"), ident, ("full_name", "teacher_id"))
        if len(found) != 1:
            return {"matches": [{"id": str(t["_id"]), "name": t.get("full_name")} for t in found], "note": "حدّد مدرساً واحداً" if found else "لم أجد المدرس"}
        t, tid = found[0], str(found[0]["_id"])
        cs = await db.courses.find({"$or": [{"teacher_id": tid}, {"groups.teacher_id": tid}], "is_active": {"$ne": False}, **({"semester_id": sem} if sem else {})}, {"name": 1, "section": 1}).to_list(200)
        n = {"courses": len(cs), "slots": await db.weekly_schedule.count_documents({"teacher_id": tid, "semester_id": sem}),
             "future_lectures": await db.lectures.count_documents({"teacher_id": tid, "date": {"$gte": today}, "status": "scheduled"}),
             "missed_lectures": await db.lectures.count_documents({"teacher_id": tid, "date": {"$lt": today}, "status": "scheduled"}),
             "loads": await db.teaching_loads.count_documents({"teacher_id": tid, "semester_id": sem})}
        return {"teacher": {"id": tid, "name": t.get("full_name"), "nisab": t.get("weekly_hours")}, "linked": n, "courses": [(c.get("name") or "").strip() + (f" ({c['section']})" if c.get("section") else "") for c in cs][:20],
                "actions": [{"action": "تعطيل أو حذف المدرس", "auto": [],
                             "todo": [f"أسند مقرراته ({n['courses']}) لمدرس آخر أولاً — وإلا تبقى خاناته ({n['slots']}) ومحاضراته القادمة ({n['future_lectures']}) على مدرس معطَّل لا يحضّرها أحد",
                                      f"له {n['missed_lectures']} محاضرة فائتة غير محضَّرة — عالجها قبل التعطيل" if n["missed_lectures"] else "لا محاضرات فائتة معلّقة"]},
                            {"action": "تغيير النصاب", "auto": ["يُعاد حساب النقص/الإضافي في تقارير العبء فوراً"], "todo": ["راجع تقرير الساعات الإضافية للفترة الحالية"]},
                            {"action": "نقله إلى قسم آخر", "auto": [], "todo": ["مقرراته وخاناته تبقى في أقسامها — يظهر تنبيه «مدرس من قسم آخر» عند الإسناد", "راجع نطاق صلاحياته إن كان مرتبطاً بالقسم"]}]}
    if kind == "student":
        if not _can(user, "students"):
            raise HTTPException(status_code=403, detail="غير مصرح")
        found = await _find(db, "students", await _scope(user, "students"), ident, ("full_name", "student_id", "reference_number"))
        if len(found) != 1:
            return {"matches": [{"id": str(s["_id"]), "name": s.get("full_name"), "reg_no": s.get("student_id")} for s in found], "note": "حدّد طالباً واحداً" if found else "لم أجد الطالب"}
        s, sid = found[0], str(found[0]["_id"])
        cids = [e["course_id"] async for e in db.enrollments.find({"student_id": sid}, {"course_id": 1})]
        cur = [c async for c in db.courses.find({"_id": {"$in": _oids(cids)}, **({"semester_id": sem} if sem else {})}, {"name": 1, "level": 1, "section": 1})]
        ccur = [str(c["_id"]) for c in cur]
        n = {"courses": len(cur), "attendance": await db.attendance.count_documents({"student_id": sid, "course_id": {"$in": ccur}}),
             "marks": await db.rc_marks.count_documents({"student_db_id": sid, "course_id": {"$in": ccur}})}
        return {"student": {"id": sid, "name": s.get("full_name"), "reg_no": s.get("student_id"), "level": s.get("level"), "section": s.get("section") or "", "status": ST_AR.get(s.get("status") or "active", s.get("status"))},
                "linked": n, "courses": [(c.get("name") or "").strip() for c in cur],
                "actions": [{"action": "تغيير الحالة (فصل/تجميد/تخرج/انسحاب)", "auto": ["يُسجَّل التغيير في سجل الحالات"],
                             "todo": [f"تسجيله في مقررات الفصل ({n['courses']}) لا يُحذف — يبقى في كشوف الحضور والنتائج حتى تلغيه", f"له {n['marks']} درجة مرصودة و{n['attendance']} سجل حضور تبقى محفوظة"]},
                            {"action": "جعل حالته «إعادة»", "auto": [], "todo": ["يخرج من كل كشوف مركز النتائج (لا تُرصد له درجات)", "إن كان سيدرس هذا الفصل معيداً فأبقه «مستمر»؛ النظام يعرف المعيد من نتيجته السابقة في المستوى"]},
                            {"action": "نقله/ترحيله إلى مستوى أو قسم أو شعبة أخرى (أداة النقل)", "auto": ["يُلغى تسجيله في مقررات الفصل الحالي", "تُحدَّث كليته/قسمه/مستواه/شعبته ويُسجَّل في سجل النقل"],
                             "todo": ["سجّله في مقررات الوجهة (لا يُسجَّل تلقائياً إن لم تكن المقررات موجودة)"] + ([f"درجاته المرصودة ({n['marks']}) في مقررات المستوى الحالي تبقى على تلك المقررات — راجعها في مركز النتائج"] if n["marks"] else [])},
                            {"action": "تعديل المستوى أو الشعبة يدوياً من بيانات الطالب", "auto": [],
                             "todo": ["لا يتغير تسجيله: يبقى في مقررات المستوى/الشعبة القديمة — استخدم أداة النقل بدلاً من التعديل اليدوي", "في مركز النتائج يظهر كطالب «من مستوى آخر» في مقرراته القديمة ولا يدخل ملخص أي مستوى"]}]}
    raise HTTPException(status_code=400, detail="النوع غير معروف")


@router.get("/diagnose/impact")
async def get_impact(kind: str, id: str, semester_id: str = "", current_user: dict = Depends(get_current_user)):
    return await impact(get_db(), current_user, kind, id, semester_id)

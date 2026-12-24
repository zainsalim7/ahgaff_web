"""🏢 شؤون الموظفين — أدوات مشتركة (صلاحيات، إعدادات العمل، أيام العمل، الإشعارات)"""
import logging
from datetime import datetime, timedelta, timezone, date
from typing import Optional, List, Iterable

from fastapi import HTTPException
from bson import ObjectId

from .deps import has_permission

YEMEN_TZ = timezone(timedelta(hours=3))
P_VIEW, P_MANAGE, P_ORG = "hr_view_employees", "hr_manage_employees", "hr_manage_org"
P_LEAVES, P_ATTEND, P_CORR = "hr_manage_leaves", "hr_manage_attendance", "hr_manage_correspondence"
P_TASKS, P_APPRAISE = "hr_manage_tasks", "hr_manage_appraisals"
P_WORK_SETTINGS = "hr_manage_work_settings"
P_LEAVE_SETTINGS = "hr_manage_leave_settings"

AR_DAYS = {5: "السبت", 6: "الأحد", 0: "الاثنين", 1: "الثلاثاء", 2: "الأربعاء", 3: "الخميس", 4: "الجمعة"}
DEFAULT_SETTINGS = {
    "work_days": ["السبت", "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس"],
    "work_start": "08:00", "work_end": "14:00", "late_grace_minutes": 15, "early_leave_grace_minutes": 0,
    "allow_self_checkin": True, "annual_leave_days": 30, "holidays": [], "geofence_required": True,
    "correction_enabled": True, "correction_window_minutes": 10,
    "auto_checkout_enabled": True, "auto_checkout_after_minutes": 60,
    "auto_absent_enabled": True,
    "device_binding_enabled": True, "device_auto_request": True,
}


def _now() -> str:
    return datetime.now(YEMEN_TZ).isoformat()


def _today() -> str:
    return datetime.now(YEMEN_TZ).strftime("%Y-%m-%d")


def _oid(v: str, what: str = "المعرّف") -> ObjectId:
    if not v or not ObjectId.is_valid(v):
        raise HTTPException(status_code=400, detail=f"{what} غير صحيح")
    return ObjectId(v)


def _ser(d: dict) -> dict:
    d = dict(d)
    d["id"] = str(d.pop("_id"))
    return d


def _can_view(u: dict) -> bool:
    return has_permission(u, P_VIEW) or has_permission(u, P_MANAGE)


def _guard(u: dict, perm: str):
    if not has_permission(u, perm):
        raise HTTPException(status_code=403, detail="ليست لديك صلاحية على شؤون الموظفين")


def _guard_any(u: dict, *perms: str):
    """يكفي امتلاك واحدة من الصلاحيات (الصلاحية الشاملة أو المفصّلة)"""
    if not any(has_permission(u, p) for p in perms):
        raise HTTPException(status_code=403, detail="ليست لديك صلاحية على هذه العملية")


def parse_date(s: Optional[str], what: str = "التاريخ") -> date:
    try:
        return datetime.strptime((s or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{what} غير صحيح (YYYY-MM-DD)")


def user_id_of(u: dict) -> str:
    return str(u.get("id") or u.get("_id") or "")


async def get_hr_settings(db) -> dict:
    doc = await db.hr_settings.find_one({"_id": "global"}) or {}
    return normalize_shifts({**DEFAULT_SETTINGS, **{k: v for k, v in doc.items() if k != "_id"}})


def normalize_shifts(s: dict) -> dict:
    """يضمن وجود فترات الدوام؛ الفترة الأولى (الأساسية) تُغذّي الحقول القديمة work_start/work_end للتوافق"""
    shifts = [sh for sh in (s.get("shifts") or []) if sh.get("id")]
    if not shifts:
        shifts = [{"id": "main", "name": "الدوام الأساسي", "work_start": s.get("work_start", "08:00"), "work_end": s.get("work_end", "14:00"),
                   "late_grace_minutes": int(s.get("late_grace_minutes", 15)), "early_leave_grace_minutes": int(s.get("early_leave_grace_minutes", 0)), "is_active": True}]
    main = shifts[0]
    return {**s, "shifts": shifts, "work_start": main["work_start"], "work_end": main["work_end"], "late_grace_minutes": int(main.get("late_grace_minutes", 0)),
            "early_leave_grace_minutes": int(main.get("early_leave_grace_minutes", 0))}


def employee_shifts(emp: dict, settings: dict) -> list:
    """فترات الموظف (المفعّلة)؛ من لا تكليف له → الفترة الأساسية"""
    shifts = settings["shifts"]
    ids = [i for i in (emp.get("shift_ids") or []) if any(sh["id"] == i for sh in shifts)]
    chosen = [sh for sh in shifts if sh["id"] in ids and sh.get("is_active", True)] if ids else []
    return chosen or [shifts[0]]


def _hm_min(s: str) -> int:
    h, m = (s or "00:00").split(":")[:2]
    return int(h) * 60 + int(m)


def pick_shift(shifts: list, now_hm: str) -> dict:
    """الفترة المناسبة لتسجيل الحضور الآن: الجارية، وإلا القادمة الأقرب، وإلا الأخيرة المنقضية"""
    now = _hm_min(now_hm)
    running = [sh for sh in shifts if _hm_min(sh["work_start"]) - 90 <= now <= _hm_min(sh["work_end"])]
    if running:
        return min(running, key=lambda sh: abs(now - _hm_min(sh["work_start"])))
    upcoming = [sh for sh in shifts if _hm_min(sh["work_start"]) > now]
    if upcoming:
        return min(upcoming, key=lambda sh: _hm_min(sh["work_start"]))
    return max(shifts, key=lambda sh: _hm_min(sh["work_end"]))


def shift_late(check_in: Optional[str], shift: dict) -> int:
    if not check_in:
        return 0
    return max(0, _hm_min(check_in) - _hm_min(shift["work_start"]) - int(shift.get("late_grace_minutes", 0)))


def is_work_day(d: date, settings: dict) -> bool:
    if d.strftime("%Y-%m-%d") in {h.get("date") for h in settings.get("holidays", [])}:
        return False
    return AR_DAYS[d.weekday()] in settings.get("work_days", [])


OFF_NOTE = "يوم راحة (OFF)"


def is_off_day(emp: Optional[dict], d: date) -> bool:
    """يوم راحة أسبوعي خاص بالموظف: لا دوام فيه ولا غياب"""
    return AR_DAYS[d.weekday()] in ((emp or {}).get("off_days") or [])


def holiday_name(d: date, settings: dict) -> str:
    for h in settings.get("holidays", []):
        if h.get("date") == d.strftime("%Y-%m-%d"):
            return h.get("name") or "عطلة رسمية"
    return ""


def work_days_between(start: date, end: date, settings: dict) -> int:
    n, cur = 0, start
    while cur <= end:
        if is_work_day(cur, settings):
            n += 1
        cur += timedelta(days=1)
    return n


async def find_my_employee(db, current_user: dict) -> Optional[dict]:
    """ملف الموظف المرتبط بالمستخدم الحالي (إداري عبر user_id أو معلم عبر teacher_id)"""
    uid = user_id_of(current_user)
    e = await db.employees.find_one({"user_id": uid})
    if not e and ObjectId.is_valid(uid):
        u = await db.users.find_one({"_id": ObjectId(uid)}, {"teacher_record_id": 1, "username": 1, "employee_record_id": 1})
        if (u or {}).get("employee_record_id") and ObjectId.is_valid(u["employee_record_id"]):
            e = await db.employees.find_one({"_id": ObjectId(u["employee_record_id"])})
        if e:
            return dict(e)  # وثيقة داخلية — المستهلكون يسلسلونها بـ _ser قبل الإرجاع
        tid = (u or {}).get("teacher_record_id")
        if not tid:
            t = await db.teachers.find_one({"$or": [{"user_id": uid}, {"teacher_id": (u or {}).get("username", "")}]}, {"_id": 1})
            tid = str(t["_id"]) if t else None
        if tid:
            e = await db.employees.find_one({"teacher_id": tid})
    return dict(e) if e else None


async def employee_user_ids(db, employee_ids: Iterable[str]) -> dict:
    """employee_id -> user_id (للإداريين مباشرة، وللمعلمين عبر جدول المعلمين)"""
    ids = [ObjectId(i) for i in set(employee_ids) if i and ObjectId.is_valid(i)]
    if not ids:
        return {}
    out, teacher_map = {}, {}
    async for e in db.employees.find({"_id": {"$in": ids}}, {"user_id": 1, "teacher_id": 1}):
        if e.get("user_id"):
            out[str(e["_id"])] = e["user_id"]
        elif e.get("teacher_id") and ObjectId.is_valid(e["teacher_id"]):
            teacher_map[e["teacher_id"]] = str(e["_id"])
    if teacher_map:
        async for t in db.teachers.find({"_id": {"$in": [ObjectId(i) for i in teacher_map]}}, {"user_id": 1}):
            if t.get("user_id"):
                out[teacher_map[str(t["_id"])]] = t["user_id"]
    return out


async def notify_users(db, user_ids: Iterable[str], title: str, message: str, ntype: str = "hr", extra: dict = None):
    """إشعار داخل التطبيق + FCM لمجموعة مستخدمين"""
    uids = [u for u in set(user_ids) if u]
    if not uids:
        return
    try:
        await db.notifications.insert_many([{"user_id": u, "title": title, "message": message, "type": ntype, "is_read": False, "created_at": _now(), **(extra or {})} for u in uids])
        from services.firebase_service import send_notification_to_many
        tokens = [d["token"] for d in await db.fcm_tokens.find({"user_id": {"$in": uids}}).to_list(2000) if d.get("token")]
        if tokens:
            push_data = {k: str(v) for k, v in ((extra or {}).get("data") or {}).items() if v is not None}
            await send_notification_to_many(tokens, title, message, push_data or None)
    except Exception as e:
        logging.error(f"HR notify error: {e}")


async def hr_manager_user_ids(db, perm: str) -> List[str]:
    """مستخدمو الإدارة الذين يملكون صلاحية معيّنة: admin، أو مباشرة، أو عبر دور (role_id / دور نظامي)"""
    role_ids = [str(r["_id"]) for r in await db.roles.find({"permissions": perm}, {"_id": 1}).to_list(500)]
    system_keys = [r["system_key"] for r in await db.roles.find({"permissions": perm, "system_key": {"$exists": True, "$ne": ""}}, {"system_key": 1}).to_list(50)]
    ors = [{"role": "admin"}, {"permissions": perm}, {"custom_permissions": perm}]
    if role_ids:
        ors.append({"role_id": {"$in": role_ids}})
    if system_keys:
        ors.append({"role": {"$in": system_keys}, "role_id": {"$in": [None, ""]}})
    out = []
    async for u in db.users.find({"is_active": {"$ne": False}, "$or": ors}, {"_id": 1}):
        out.append(str(u["_id"]))
    return out


async def enrich_employee_refs(db, docs: List[dict], key: str = "employee_id") -> List[dict]:
    """إضافة اسم الموظف ورقمه ووحدته لأي مستندات تحمل employee_id"""
    ids = {d.get(key) for d in docs if d.get(key) and ObjectId.is_valid(d[key])}
    emps = {str(e["_id"]): e for e in await db.employees.find({"_id": {"$in": [ObjectId(i) for i in ids]}}, {"full_name": 1, "employee_no": 1, "org_unit_id": 1, "job_title": 1}).to_list(5000)} if ids else {}
    unit_ids = {e.get("org_unit_id") for e in emps.values() if e.get("org_unit_id") and ObjectId.is_valid(e["org_unit_id"])}
    units = {str(u["_id"]): u.get("name", "") for u in await db.org_units.find({"_id": {"$in": [ObjectId(i) for i in unit_ids]}}, {"name": 1}).to_list(2000)} if unit_ids else {}
    for d in docs:
        e = emps.get(d.get(key) or "", {})
        d["employee_name"] = e.get("full_name", "")
        d["employee_no"] = e.get("employee_no", "")
        d["job_title"] = e.get("job_title", "")
        d["org_unit_name"] = units.get(e.get("org_unit_id") or "", "")
    return docs


async def team_of(db, emp: Optional[dict]) -> List[dict]:
    """الموظفون الذين مديرهم المباشر هو هذا الموظف"""
    if not emp:
        return []
    docs = await db.employees.find({"manager_employee_id": str(emp["_id"]), "status": {"$ne": "ended"}}, {"full_name": 1, "employee_no": 1, "job_title": 1, "org_unit_id": 1}).sort("full_name", 1).to_list(500)
    return [_ser(d) for d in docs]


async def can_act_on(db, current_user: dict, target_employee_id: str, perm: str) -> bool:
    """HR بالصلاحية، أو المدير المباشر للموظف"""
    if has_permission(current_user, perm):
        return True
    me = await find_my_employee(db, current_user)
    if not me or not ObjectId.is_valid(target_employee_id):
        return False
    t = await db.employees.find_one({"_id": ObjectId(target_employee_id)}, {"manager_employee_id": 1})
    return bool(t and t.get("manager_employee_id") == str(me["_id"]))


# ══════════════ نطاق الوحدة (hr_scope) ══════════════
# user.hr_scope: ALL | MY_UNIT | UNITS · user.hr_scope_unit_ids: [...] — None = كل الجامعة

async def _descendants(db, roots: set) -> set:
    units = await db.org_units.find({"is_active": {"$ne": False}}, {"parent_id": 1}).to_list(5000)
    children: dict = {}
    for u in units:
        children.setdefault(u.get("parent_id") or None, []).append(str(u["_id"]))
    out, stack = set(roots), list(roots)
    while stack:
        for ch in children.get(stack.pop(), []):
            if ch not in out:
                out.add(ch); stack.append(ch)
    return out


async def hr_scope_units(db, current_user: dict, unset: str = "MY_UNIT") -> Optional[set]:
    """مجموعة معرّفات الوحدات المسموح بها، أو None إن كان النطاق كل الجامعة · unset: ما يُفترض لمن لم يُضبط له نطاق
    (شؤون الموظفين: وحدته فقط · العزل خارج شؤون الموظفين كالخطابات والسندات: بلا قيد كما كان)"""
    if current_user.get("role") == "admin":
        return None
    uid = user_id_of(current_user)
    u = await db.users.find_one({"_id": ObjectId(uid)}, {"hr_scope": 1, "hr_scope_unit_ids": 1}) if ObjectId.is_valid(uid) else None
    scope = (u or {}).get("hr_scope") or unset
    if scope == "ALL":
        return None
    roots: set = set()
    if scope == "UNITS":
        roots = {str(x) for x in (u or {}).get("hr_scope_unit_ids") or [] if x}
    else:
        emp = await find_my_employee(db, current_user)
        if emp:
            heads = await db.org_units.find({"head_employee_id": str(emp["_id"]), "is_active": {"$ne": False}}, {"_id": 1}).to_list(50)
            roots = {str(h["_id"]) for h in heads} or ({str(emp["org_unit_id"])} if emp.get("org_unit_id") else set())
    return await _descendants(db, roots) if roots else set()


async def scope_filter(db, current_user: dict, field: str = "org_unit_id") -> dict:
    s = await hr_scope_units(db, current_user)
    return {} if s is None else {field: {"$in": list(s)}}


async def scope_employee_ids(db, current_user: dict) -> Optional[list]:
    """قائمة معرّفات الموظفين داخل النطاق (None = الكل) — للجداول التي تخزّن employee_id فقط"""
    s = await hr_scope_units(db, current_user)
    if s is None:
        return None
    return [str(e["_id"]) for e in await db.employees.find({"org_unit_id": {"$in": list(s)}}, {"_id": 1}).to_list(20000)]


async def assert_in_scope(db, current_user: dict, employee_id: Optional[str] = None, unit_id: Optional[str] = None):
    s = await hr_scope_units(db, current_user)
    if s is None:
        return
    if employee_id:
        e = await db.employees.find_one({"_id": ObjectId(employee_id)}, {"org_unit_id": 1}) if ObjectId.is_valid(str(employee_id)) else None
        if not e or str(e.get("org_unit_id") or "") not in s:
            raise HTTPException(status_code=403, detail="هذا الموظف خارج نطاق صلاحيتك (وحدتك وما تبعها فقط)")
    if unit_id and str(unit_id) not in s:
        raise HTTPException(status_code=403, detail="هذه الوحدة خارج نطاق صلاحيتك")


async def in_scope(db, current_user: dict, employee_id: Optional[str]) -> bool:
    """هل الموظف داخل نطاق المستخدم؟ (True دائماً لنطاق كل الجامعة)"""
    s = await hr_scope_units(db, current_user)
    if s is None:
        return True
    e = await db.employees.find_one({"_id": ObjectId(employee_id)}, {"org_unit_id": 1}) if employee_id and ObjectId.is_valid(str(employee_id)) else None
    return bool(e) and str(e.get("org_unit_id") or "") in s


def restrict_ids(q: dict, field: str, allowed: Optional[list]) -> dict:
    """تقاطع شرط employee_id الحالي في الاستعلام مع قائمة المسموح (None = بلا قيد)"""
    if allowed is None:
        return q
    cur = q.get(field)
    ok = set(allowed)
    if isinstance(cur, dict):
        ok &= set(cur.get("$in", []))
    elif isinstance(cur, str):
        ok &= {cur}
    return {**q, field: {"$in": list(ok)}}


_ACADEMIC_SCOPED_ROLES = {"dean", "department_head", "admin", "university_president"}


def has_own_academic_scope(user: dict) -> bool:
    """هل لدى المستخدم نطاقاً أكاديمياً خاصاً به (faculty_id/department_id) مستقلاً عن hr_scope؟"""
    return bool(user.get("faculty_id") or user.get("department_id") or user.get("department_ids") or user.get("faculty_ids"))


async def hr_scope_isolation_faculty_ids(db, current_user: dict) -> Optional[list]:
    """🔒 نطاق «عزل الوحدات» الإضافي (خطابات/سندات مالية/تقارير/سجل نشاط) — يُطبَّق فقط على من ليس له نطاق أكاديمي
    خاص به أصلاً (غير عميد/رئيس قسم/أدمن/رئيس جامعة)، حفاظاً على سلوك الأدوار الأكاديمية الحالي بلا أي تغيير."""
    if current_user.get("role") in _ACADEMIC_SCOPED_ROLES:
        return None
    return await hr_scope_faculty_ids(db, current_user)


async def hr_scope_isolation_department_ids(db, current_user: dict) -> Optional[list]:
    if current_user.get("role") in _ACADEMIC_SCOPED_ROLES:
        return None
    return await hr_scope_department_ids(db, current_user)


async def hr_scope_faculty_ids(db, current_user: dict) -> Optional[list]:
    """🏛️ الكليات الأكاديمية المقابلة لنطاق hr_scope الحالي (عبر وحدات نوع «كلية» المرتبطة بها) — None إن لم يكن
    المستخدم مقيَّداً (ALL/الأدمن)، أداة العزل العامة التي تُستخدم خارج شؤون الموظفين أيضاً (الخطابات، السندات المالية، التقارير)."""
    s = await hr_scope_units(db, current_user, unset="ALL")
    if s is None:
        return None
    if not s:
        return []
    rows = await db.org_units.find({"_id": {"$in": [ObjectId(x) for x in s if ObjectId.is_valid(x)]}, "faculty_id": {"$exists": True, "$ne": None}}, {"faculty_id": 1}).to_list(2000)
    return list({r["faculty_id"] for r in rows if r.get("faculty_id")})


async def hr_scope_department_ids(db, current_user: dict) -> Optional[list]:
    """أقسام الكليات المقابلة لنطاق hr_scope — None إن لم يكن مقيَّداً (للشاشات التي تُفلتر بمعرّف القسم)"""
    fac_ids = await hr_scope_faculty_ids(db, current_user)
    if fac_ids is None:
        return None
    if not fac_ids:
        return []
    rows = await db.departments.find({"faculty_id": {"$in": fac_ids}}, {"_id": 1}).to_list(2000)
    return [str(d["_id"]) for d in rows]


async def scope_summary(db, current_user: dict) -> dict:
    s = await hr_scope_units(db, current_user)
    if s is None:
        return {"scope": "ALL", "label": "كل الجامعة", "unit_ids": None}
    units = await db.org_units.find({"_id": {"$in": [ObjectId(x) for x in s if ObjectId.is_valid(x)]}}, {"name": 1, "parent_id": 1}).to_list(5000)
    roots = [u["name"] for u in units if not u.get("parent_id") or u["parent_id"] not in s]
    label = (" · ".join(roots[:2]) + (f" +{len(roots) - 2}" if len(roots) > 2 else "")) if roots else "لا توجد وحدة محددة"
    extra = len(units) - len(roots)
    return {"scope": "UNIT", "label": label + (f" + {extra} وحدة تابعة" if extra > 0 else ""), "unit_ids": list(s), "units_count": len(units)}

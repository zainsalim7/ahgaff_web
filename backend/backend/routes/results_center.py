"""🎓 مركز النتائج: إعدادات اللائحة · رصد السعي وإقفاله · كشف الأهلية · الدور الأول/الثاني/الاستثنائي · قرارات المجلس · الاعتماد إلى النتائج"""
import io
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from .deps import get_current_user, get_db, has_permission, log_activity
from .prep_leave import _user_scope, _target_in_scope
from ._active_semester import get_active_semester
from services.absence_engine import course_profiles
from services import rc_engine as E

router = APIRouter()
STAGE_AR = {"first": "دور أول", "second": "دور ثان", "tasfiya": "تصفية", "pending": "معلّق", "failed": "راسب"}
FIELD_PERM = {"coursework": "rc_enter_coursework", "first_exam": "rc_enter_exams", "second_exam": "rc_enter_exams", "exceptional_exam": "rc_enter_exams"}


def _need(user: dict, perm: str, label: str):
    if not has_permission(user, perm):
        raise HTTPException(status_code=403, detail=f"غير مصرح لك — تتطلب صلاحية «{label}»")


def _view(user: dict):
    if not any(has_permission(user, p) for p in ("rc_view", *set(FIELD_PERM.values()), "rc_approve", "rc_manage_settings", "rc_board_decisions")):
        raise HTTPException(status_code=403, detail="غير مصرح لك — تتطلب صلاحية «عرض مركز النتائج»")


def _now():
    return datetime.now(timezone.utc)


async def migrate_absence_limits(db) -> None:
    """مرة واحدة: حدود الغياب الجديدة 10.9% · 15.9% · 25.9% لكل الكليات"""
    if await db.migrations.find_one({"key": "absence_limits_10_9_15_9_25_9"}):
        return
    await db.faculties.update_many({}, {"$set": {"max_unexcused_percent": 10.9, "max_excused_percent": 15.9, "max_absence_percent": 25.9}})
    await db.migrations.insert_one({"key": "absence_limits_10_9_15_9_25_9", "at": _now()})


async def migrate_repeat_dismiss_limits(db) -> None:
    """مرة واحدة: حد الفصل القديم يصبح «حد الإعادة»، وحد الفصل الجديد 75%"""
    if await db.migrations.find_one({"key": "absence_repeat_limit_split"}):
        return
    async for f in db.faculties.find({}, {"dismiss_absence_percent": 1}):
        await db.faculties.update_one({"_id": f["_id"]}, {"$set": {"repeat_absence_percent": float(f.get("dismiss_absence_percent") or 50.9), "dismiss_absence_percent": 75.0}})
    await db.migrations.insert_one({"key": "absence_repeat_limit_split", "at": _now()})


# ==================== ⚙️ إعدادات اللائحة (لكل كلية) ====================
async def _settings(db, faculty_id: Optional[str]) -> dict:
    d = await db.rc_settings.find_one({"faculty_id": faculty_id}) if faculty_id else None
    return {**E.DEFAULTS, **{k: d[k] for k in E.DEFAULTS if d and d.get(k) is not None}}


async def _course_faculty(db, course: dict) -> Optional[str]:
    if course.get("faculty_id"):
        return course["faculty_id"]
    dep = await db.departments.find_one({"_id": ObjectId(course["department_id"])}, {"faculty_id": 1}) if ObjectId.is_valid(course.get("department_id") or "") else None
    return (dep or {}).get("faculty_id")


NUM_KEYS = ("coursework_max", "coursework_pass_pct", "exam_pass_pct", "pass_mark", "second_cap", "exceptional_cap", "r1_repeat_pct", "r1_dismiss_pct")
SET_KEYS = (*NUM_KEYS, "grade_scale", "blank_as_zero")


def _scope_id(dep: str, level) -> str:
    return f"{dep}|{'*' if level in (None, '') else int(level)}"


async def _scoped(db, dep: Optional[str], level=None) -> tuple:
    """(تخصيص القسم، تخصيص المستوى داخل القسم) — البنود المخصّصة فقط"""
    if not dep:
        return {}, {}
    docs = {d["_id"]: d.get("values") or {} async for d in db.rc_settings_scoped.find({"_id": {"$in": [_scope_id(dep, None), *([_scope_id(dep, level)] if level not in (None, "") else [])]}})}
    return docs.get(_scope_id(dep, None), {}), (docs.get(_scope_id(dep, level), {}) if level not in (None, "") else {})


COURSE_KEYS = ("coursework_max", "coursework_pass_pct", "exam_pass_pct", "pass_mark", "second_cap", "exceptional_cap")  # ما يُخصَّص لمقرر بعينه


def _course_scope_id(dep: str, level, name: str) -> str:
    from .rc_level_entry import _norm
    return f"{dep}|{int(level)}|c:{_norm(name)}"


async def _course_custom(db, dep: str, level, name: str) -> dict:
    """تخصيص مقرر بعينه (بالاسم داخل القسم والمستوى، فيشمل كل شعبه)"""
    if not dep or level in (None, "") or not name:
        return {}
    try:
        d = await db.rc_settings_scoped.find_one({"_id": _course_scope_id(dep, level, name)})
    except (TypeError, ValueError):
        return {}
    return (d or {}).get("values") or {}


async def _course_settings(db, course: dict) -> dict:
    """لائحة المقرر = لائحة الكلية ⊕ تخصيص القسم ⊕ تخصيص المستوى ⊕ تخصيص المقرر (الأخص يغلب)"""
    base = await _settings(db, await _course_faculty(db, course))
    dep = str(course.get("department_id") or "")
    dep_v, lvl_v = await _scoped(db, dep, course.get("level"))
    return {**base, **dep_v, **lvl_v, **(await _course_custom(db, dep, course.get("level"), course.get("name") or ""))}


def _validate(data: dict, base: dict) -> dict:
    try:
        cfg = {k: float(data[k] if data.get(k) not in (None, "") else base[k]) for k in NUM_KEYS}
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="أكمل كل الحقول بأرقام صحيحة")
    cfg = {k: int(v) if v.is_integer() else v for k, v in cfg.items()}
    if not (0 <= cfg["coursework_max"] < 100) or not (0 < cfg["coursework_pass_pct"] <= 100) or not (0 < cfg["pass_mark"] <= 100) or not (0 < cfg["exam_pass_pct"] <= 100):
        raise HTTPException(status_code=400, detail="قيم غير صحيحة: درجة السعي بين 0 و99، والنسب بين 1 و100")
    if not (0 < cfg["second_cap"] <= 100) or not (0 < cfg["exceptional_cap"] <= 100):
        raise HTTPException(status_code=400, detail="السقف بين 1 و100")
    if not (0 < cfg["r1_repeat_pct"] < cfg["r1_dismiss_pct"] <= 100):
        raise HTTPException(status_code=400, detail="نسبة الإعادة بعد الدور الأول يجب أن تكون أقل من نسبة الفصل (بين 1 و100)")
    scale = data.get("grade_scale") or base.get("grade_scale") or E.DEFAULT_SCALE
    try:
        scale = sorted([{"min": float(g["min"]), "label": str(g["label"]).strip()} for g in scale if str(g.get("label", "")).strip()], key=lambda g: -g["min"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="سلم التقديرات غير صحيح")
    cfg["grade_scale"] = scale
    bz = data.get("blank_as_zero")
    cfg["blank_as_zero"] = bool(base.get("blank_as_zero") if bz is None else bz)
    return cfg


async def _scope_guard(db, u: dict, fid: str, dep: str):
    sc = await _user_scope(db, u)
    if dep:
        d = await db.departments.find_one({"_id": ObjectId(dep)}, {"faculty_id": 1}) if ObjectId.is_valid(dep) else None
        if not d or d.get("faculty_id") != fid:
            raise HTTPException(status_code=400, detail="القسم لا يتبع هذه الكلية")
        if not await _target_in_scope(db, sc, "department", dep):
            raise HTTPException(status_code=403, detail="هذا القسم خارج نطاقك")
    elif not await _target_in_scope(db, sc, "faculty", fid):
        raise HTTPException(status_code=403, detail="هذه الكلية خارج نطاقك")


@router.get("/rc/settings")
async def get_settings(faculty_id: str, department_id: str = "", level: Optional[int] = None, course: str = "", current_user: dict = Depends(get_current_user)):
    """بدون قسم: لائحة الكلية · مع قسم (± مستوى): اللائحة النافذة + الموروث + البنود المخصّصة"""
    _view(current_user)
    db = get_db()
    sc = await _user_scope(db, current_user)
    if sc is not None and faculty_id not in sc["facs"]:
        raise HTTPException(status_code=403, detail="هذه الكلية خارج نطاقك")
    fac = await _settings(db, faculty_id)
    dep_ids = {str(d["_id"]): d.get("name", "") async for d in db.departments.find({"faculty_id": faculty_id}, {"name": 1})}
    customs = [{"department_id": d["department_id"], "department_name": dep_ids.get(d["department_id"], ""), "level": d.get("level"), "course": d.get("course_name") or "", "keys": sorted((d.get("values") or {}).keys()),
                "updated_at": d.get("updated_at"), "updated_by_name": d.get("updated_by_name", "")}
               async for d in db.rc_settings_scoped.find({"department_id": {"$in": list(dep_ids)}}) if d.get("values")]
    if not department_id:
        return {**fac, "final_max": 100 - fac["coursework_max"], "faculty_id": faculty_id, "customs": customs}
    dep_v, lvl_v = await _scoped(db, department_id, level)
    parent = {**fac, **dep_v} if level is not None else fac
    own = lvl_v if level is not None else dep_v
    names = sorted({(c.get("name") or "").strip() for c in await scope_courses(db, department_id, level) if c.get("is_active") is not False} - {""}) if level is not None else []
    if course and level is not None:
        parent, own = {**parent, **lvl_v}, await _course_custom(db, department_id, level, course)
    cfg = {**parent, **own}
    return {**cfg, "final_max": 100 - cfg["coursework_max"], "faculty_id": faculty_id, "department_id": department_id, "level": level, "course": course, "courses": names,
            "course_keys": list(COURSE_KEYS), "inherited": {k: parent[k] for k in SET_KEYS}, "custom_keys": sorted(own), "customs": customs,
            "inherited_from": "لائحة المستوى" if course and level is not None else ("تخصيص القسم" if level is not None and dep_v else "لائحة الكلية")}


async def _marks_fit(db, courses: list, cfg: dict):
    """تغيير درجة السعي مسموح ما لم تتجاوز درجات مرصودة الحدود الجديدة"""
    fmax = 100 - cfg["coursework_max"]
    over = {"$or": [{"coursework": {"$gt": cfg["coursework_max"]}}, {"first_exam": {"$gt": fmax}}]}
    bad = bool(await db.rc_marks.find_one({"course_id": {"$in": [str(c["_id"]) for c in courses if not is_shared(c)]}, **over}))
    for c in [] if bad else [c for c in courses if is_shared(c)]:  # مقرر مشترك: درجات طلاب هذا الموقع فقط
        sids = [ObjectId(m["student_db_id"]) async for m in db.rc_marks.find({"course_id": str(c["_id"]), **over}, {"student_db_id": 1}) if ObjectId.is_valid(m.get("student_db_id") or "")]
        bad = bad or any([_in_view(c, s) async for s in db.students.find({"_id": {"$in": sids}}, {"department_id": 1, "level": 1})])
    if bad:
        raise HTTPException(status_code=400, detail=f"توجد درجات مرصودة تتجاوز الحد الجديد (السعي {cfg['coursework_max']} · النهائي {fmax}) — عدّلها أولاً")


@router.put("/rc/settings")
async def put_settings(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    _need(current_user, "rc_manage_settings", "إعدادات لائحة الدرجات")
    db = get_db()
    fid = data.get("faculty_id") or ""
    dep = str(data.get("department_id") or "")
    await _scope_guard(db, current_user, fid, dep)
    if dep:
        return await _put_scoped(db, current_user, fid, dep, data)
    cfg = _validate(data, E.DEFAULTS)
    old = await _settings(db, fid)
    dep_ids = [str(d["_id"]) async for d in db.departments.find({"faculty_id": fid}, {"_id": 1})]
    cids = [str(c["_id"]) async for c in db.courses.find({"$or": [{"faculty_id": fid}, {"department_id": {"$in": dep_ids}}]}, {"_id": 1})]
    if old["coursework_max"] != cfg["coursework_max"] and await db.rc_marks.find_one(
            {"course_id": {"$in": cids}, "$or": [{"coursework": {"$ne": None}}, {"first_exam": {"$ne": None}}]}):
        raise HTTPException(status_code=400, detail="لا يمكن تغيير درجة السعي بعد بدء رصد الدرجات في مقررات هذه الكلية")
    rules = ("coursework_pass_pct", "exam_pass_pct", "pass_mark", "second_cap", "exceptional_cap")
    if any(old[k] != cfg[k] for k in rules) and await db.rc_sheets.find_one({"course_id": {"$in": cids}, "coursework_locked": True}):
        raise HTTPException(status_code=400, detail="لا يمكن تغيير نسب النجاح أو السقوف بعد إقفال السعي في مقررات هذه الكلية — افتح السعي أولاً")
    await db.rc_settings.update_one({"faculty_id": fid}, {"$set": {**cfg, "updated_at": _now(), "updated_by_name": current_user.get("full_name", "")}}, upsert=True)
    await log_activity(current_user, "rc_update_settings", "rc_settings", fid, "", cfg)
    return {"message": "تم حفظ إعدادات اللائحة", **cfg, "final_max": 100 - cfg["coursework_max"]}


async def _put_scoped(db, u: dict, fid: str, dep: str, data: dict) -> dict:
    """تخصيص قسم أو مستوى داخل قسم: تُحفظ البنود المختارة فقط ويُورث الباقي ويتبع تعديلات الأصل · يُعاد الحساب فوراً"""
    level = data.get("level")
    level = None if level in (None, "") else int(level)
    cname = str(data.get("course") or "").strip() if level is not None else ""
    keys = [k for k in data.get("custom_keys") or [] if k in (COURSE_KEYS if cname else SET_KEYS)]
    fac = await _settings(db, fid)
    dep_v, _lv = await _scoped(db, dep, level)
    parent = {**fac, **dep_v, **_lv} if cname else ({**fac, **dep_v} if level is not None else fac)
    cfg = _validate({k: data.get(k) for k in keys}, parent)
    values = {k: cfg[k] for k in keys}
    cs = await scope_courses(db, dep, level)
    if cname:
        from .rc_level_entry import _norm
        cs = [c for c in cs if _norm(c.get("name")) == _norm(cname)]
        if not cs:
            raise HTTPException(status_code=404, detail="المقرر غير موجود في هذا المستوى")
    if "coursework_max" in values:
        await _marks_fit(db, cs, cfg)
    sid = _course_scope_id(dep, level, cname) if cname else _scope_id(dep, level)
    old = await db.rc_settings_scoped.find_one({"_id": sid}) or {}
    await db.rc_settings_scoped.update_one({"_id": sid}, {"$set": {"faculty_id": fid, "department_id": dep, "level": level, "course_name": cname, "values": values, "updated_at": _now(),
                                                                  "updated_by_name": u.get("full_name", "")}}, upsert=True)
    where = f"مقرر «{cname}» · المستوى {level}" if cname else (f"المستوى {level}" if level is not None else "القسم كله")
    await log_activity(u, "rc_update_settings_scoped", "rc_settings_scoped", sid, where, {"before": old.get("values") or {}, "after": values})
    msg = f"تم حفظ تخصيص اللائحة ({where}) — {len(values)} بند مخصّص، ويُعاد حساب النتائج" if values else f"أُلغي التخصيص ({where}) — يعود للائحة الأصل"
    return {"message": msg, **{**parent, **values}, "final_max": 100 - {**parent, **values}["coursework_max"], "custom_keys": sorted(values)}


# ==================== 📚 المقررات ====================
# ==================== 🔗 المقرر المشترك: لكل قسم/مستوى مشارك كشفه الخاص بطلابه ولائحته واعتماده ====================
def _lv(x) -> str:
    try:
        return str(int(x))
    except (TypeError, ValueError):
        return str(x or "")


def vid(course: dict) -> str:
    """معرّف الكشف: معرّف المقرر في موقعه الأصلي، و«المقرر~القسم~المستوى» في الموقع المشارك"""
    return course.get("_vid") or str(course["_id"])


def rid(x) -> str:
    """معرّف المقرر الحقيقي من معرّف الكشف"""
    return str(x or "").split("~")[0]


def _guest_scopes(course: dict) -> set:
    home = (str(course.get("_home_dep", course.get("department_id")) or ""), _lv(course.get("_home_level", course.get("level"))))
    return {(str(l.get("department_id") or ""), _lv(l.get("level"))) for l in course.get("shared_links") or []
            if l.get("department_id") and l.get("level") not in (None, "")} - {home}


def is_shared(course: dict) -> bool:
    return bool(course.get("_vid") or _guest_scopes(course))


def _as_guest(course: dict, dep: str, level) -> dict:
    return {**course, "_home_dep": course.get("department_id"), "_home_level": course.get("level"), "department_id": dep, "level": int(level), "section": "",
            "faculty_id": None, "_vid": f"{course['_id']}~{dep}~{_lv(level)}"}


def _in_view(course: dict, st: dict) -> bool:
    """هل الطالب من طلاب هذا الكشف؟ الموقع المشارك: طلابه فقط · الأصلي: كل المسجلين عدا طلاب المواقع المشاركة"""
    k = (str(st.get("department_id") or ""), _lv(st.get("level")))
    if course.get("_vid"):
        return k == (str(course.get("department_id") or ""), _lv(course.get("level")))
    return k not in _guest_scopes(course)


async def scope_courses(db, dep: str, level=None, sem=None) -> list:
    """مقررات القسم/المستوى في المركز: مقرراته الأصلية + المقررات المشتركة معه من موقع آخر"""
    sq = {"semester_id": sem} if sem else {}
    out = await db.courses.find({"department_id": dep, **({"level": level} if level is not None else {}), **sq}).to_list(1000)
    lm = {"department_id": dep, **({"level": {"$in": [level, str(level)]}} if level is not None else {})}
    async for c in db.courses.find({"shared_links": {"$elemMatch": lm}, **sq}):
        for d, lv in sorted(_guest_scopes(c)):
            if d == dep and (level is None or lv == _lv(level)):
                out.append(_as_guest(c, d, lv))
    return out


async def view_course(db, sheet_id: str) -> Optional[dict]:
    """المقرر من معرّف كشفه (أصلياً أو في موقع مشارك)"""
    parts = str(sheet_id or "").split("~")
    c = await db.courses.find_one({"_id": ObjectId(parts[0])}) if ObjectId.is_valid(parts[0]) else None
    if c and len(parts) == 3:
        return _as_guest(c, parts[1], parts[2]) if (parts[1], _lv(parts[2])) in _guest_scopes(c) else None
    return c if len(parts) == 1 else None


async def _course_scoped(db, user: dict, course_id: str) -> dict:
    c = await view_course(db, course_id)
    if not c:
        raise HTTPException(status_code=404, detail="المقرر غير موجود")
    sc = await _user_scope(db, user)
    if sc is not None and c.get("department_id") not in sc["deps"]:
        raise HTTPException(status_code=403, detail="هذا المقرر خارج نطاقك")
    return c


@router.get("/rc/courses")
async def list_courses(faculty_id: str = "", department_id: str = "", level: int = 0, semester_id: str = "",
                       current_user: dict = Depends(get_current_user)):
    _view(current_user)
    db = get_db()
    sc = await _user_scope(db, current_user)
    if not semester_id:
        sem = await get_active_semester(db)
        semester_id = (sem or {}).get("id", "")
    q: dict = {"semester_id": semester_id} if semester_id else {}
    if department_id:
        q["department_id"] = department_id
    elif faculty_id:
        q["department_id"] = {"$in": [str(d["_id"]) async for d in db.departments.find({"faculty_id": faculty_id}, {"_id": 1})]}
    if level:
        q["level"] = level
    dq = q.get("department_id")
    if sc is not None:
        q = {"$and": [q, {"department_id": {"$in": list(sc["deps"])}}]}
    courses = await db.courses.find(q).sort([("level", 1), ("name", 1), ("section", 1)]).to_list(500)
    # 🔗 المقررات المشتركة مع هذا النطاق من موقع آخر: كشف مستقل لطلاب القسم/المستوى المشارك
    lm = {**({"department_id": dq} if dq else {}), **({"level": {"$in": [level, str(level)]}} if level else {})}
    okd = (lambda d: d == dq) if isinstance(dq, str) else ((lambda d: d in dq["$in"]) if dq else (lambda d: True))
    async for c in db.courses.find({"shared_links": {"$elemMatch": lm} if lm else {"$exists": True, "$ne": []}, **({"semester_id": semester_id} if semester_id else {})}):
        for d, lv in sorted(_guest_scopes(c)):
            if okd(d) and (not level or lv == _lv(level)) and (sc is None or d in sc["deps"]):
                courses.append(_as_guest(c, d, lv))
    courses.sort(key=lambda c: (c.get("level") or 0, c.get("name") or "", str(c.get("section") or "")))
    ids = [str(c["_id"]) for c in courses]
    sheets = {s["course_id"]: s async for s in db.rc_sheets.find({"course_id": {"$in": [vid(c) for c in courses]}})}
    enr: dict = {}
    async for e in db.enrollments.aggregate([{"$match": {"course_id": {"$in": ids}}},
                                             {"$addFields": {"sid": {"$convert": {"input": "$student_id", "to": "objectId", "onError": None, "onNull": None}}}},
                                             {"$lookup": {"from": "students", "localField": "sid", "foreignField": "_id", "as": "s"}},
                                             {"$match": {"s.0": {"$exists": True}}}, {"$group": {"_id": "$course_id", "n": {"$sum": 1}}}]):
        enr[e["_id"]] = e["n"]
    cw: dict = {}
    async for e in db.rc_marks.aggregate([{"$match": {"course_id": {"$in": ids}, "coursework": {"$ne": None}}}, {"$group": {"_id": "$course_id", "n": {"$sum": 1}}}]):
        cw[e["_id"]] = e["n"]
    deps = {str(d["_id"]): d.get("name", "") async for d in db.departments.find({"_id": {"$in": [ObjectId(c["department_id"]) for c in courses if ObjectId.is_valid(c.get("department_id") or "")]}}, {"name": 1})}
    from .rc_level_entry import _norm
    groups: dict = {}  # شُعب المقرر الواحد (نفس القسم والمستوى والفصل والاسم) = بطاقة واحدة
    for c in courses:
        cid = str(c["_id"])
        g = groups.setdefault((c.get("department_id"), c.get("level"), str(c.get("semester_id") or ""), _norm(c.get("name", ""))), {
            "id": vid(c), "ids": [], "sections": [], "name": (c.get("name") or "").strip(), "code": c.get("code", ""), "level": c.get("level"), "section": "",
            "department_id": c.get("department_id"), "department_name": deps.get(c.get("department_id"), ""), "students": 0, "coursework_entered": 0, "locked": True})
        g["ids"].append(vid(c))
        if c.get("section"):
            g["sections"].append(c["section"])
        if is_shared(c):  # الأعداد لطلاب هذا الموقع فقط
            rws = (await _build(db, c))["rows"]
            g["shared"] = True
            g["students"] += len(rws)
            g["coursework_entered"] += sum(1 for r in rws if r.get("coursework") is not None)
        else:
            g["students"] += enr.get(cid, 0)
            g["coursework_entered"] += cw.get(cid, 0)
        g["locked"] = g["locked"] and bool((sheets.get(vid(c)) or {}).get("coursework_locked"))
    return {"semester_id": semester_id, "items": list(groups.values()), "sheet_count": len(courses)}


# ==================== 🔎 الاستعلام عن طالب ====================
@router.get("/rc/student-lookup")
async def student_lookup(q: str = "", student_db_id: str = "", semester_id: str = "", current_user: dict = Depends(get_current_user)):
    """بحث بالاسم/رقم القيد ضمن النطاق، ثم وضع الطالب في كل مقرراته للفصل (السعي · الأدوار · الأهلية · النتيجة)"""
    import re
    _view(current_user)
    db = get_db()
    sc = await _user_scope(db, current_user)
    deps_q = {"department_id": {"$in": list(sc["deps"])}} if sc is not None else {}
    if not student_db_id:
        t = q.strip()
        if len(t) < 2:
            return {"matches": []}
        rx = re.escape(t)
        found = await db.students.find({**deps_q, "$or": [{"full_name": {"$regex": rx, "$options": "i"}}, {"student_id": {"$regex": f"^{rx}"}}]},
                                       {"full_name": 1, "student_id": 1, "level": 1, "section": 1, "department_id": 1, "status": 1}).limit(20).to_list(20)
        dn = {str(d["_id"]): d.get("name", "") async for d in db.departments.find({"_id": {"$in": [ObjectId(x["department_id"]) for x in found if ObjectId.is_valid(x.get("department_id") or "")]}}, {"name": 1})}
        return {"matches": [{"id": str(x["_id"]), "name": x.get("full_name", ""), "reg_no": str(x.get("student_id") or ""), "level": x.get("level"),
                             "section": x.get("section") or "", "department_name": dn.get(x.get("department_id"), ""), "status": x.get("status", "")} for x in found]}
    st = await db.students.find_one({"_id": ObjectId(student_db_id), **deps_q}) if ObjectId.is_valid(student_db_id) else None
    if not st:
        raise HTTPException(status_code=404, detail="الطالب غير موجود ضمن نطاقك")
    if not semester_id:
        semester_id = (await get_active_semester(db) or {}).get("id", "")
    cids = [e["course_id"] async for e in db.enrollments.find({"student_id": student_db_id}, {"course_id": 1}) if ObjectId.is_valid(e.get("course_id") or "")]
    cq: dict = {"_id": {"$in": [ObjectId(x) for x in cids]}}
    if semester_id:
        cq["semester_id"] = semester_id
    rows = []
    for c in await db.courses.find(cq).sort([("level", 1), ("name", 1)]).to_list(100):
        if (str(st.get("department_id") or ""), _lv(st.get("level"))) in _guest_scopes(c):
            c = _as_guest(c, str(st["department_id"]), st["level"])  # مقرر مشترك: بلائحة قسم الطالب ومستواه
        if sc is not None and c.get("department_id") not in sc["deps"]:
            continue
        cid = str(c["_id"])
        cfg = await _course_settings(db, c)
        att = (await course_profiles(db, c, [student_db_id])).get(student_db_id) or {}
        m = E.no_cw(await db.rc_marks.find_one({"course_id": cid, "student_db_id": student_db_id}) or {}, cfg)
        r = E.compute(m, cfg, att, (await _decisions(db, cid)).get(student_db_id) or {})
        rows.append({"course_id": vid(c), "name": c.get("name", ""), "code": c.get("code", ""), "level": c.get("level"), "section": c.get("section", ""),
                     **{k: m.get(k) for k in E.FIELDS}, "att_pct": att.get("pct_total"), "att_outcome_ar": att.get("outcome_ar"),
                     "eligibility": r.get("eligibility"), "final": r.get("final"), "result": r.get("result"), "stage_label": STAGE_AR.get(r.get("stage"), ""),
                     "letter": r.get("letter"), "eligible": r.get("eligible"), "reasons": r.get("reasons") or [],
                     "rule": {"coursework_max": cfg["coursework_max"], "final_max": 100 - cfg["coursework_max"], "coursework_min": round(cfg["coursework_max"] * cfg["coursework_pass_pct"] / 100, 2)}})
    return {"student": {"id": student_db_id, "name": st.get("full_name", ""), "reg_no": str(st.get("student_id") or ""), "level": st.get("level"),
                        "section": st.get("section") or "", "status": st.get("status", "")}, "semester_id": semester_id, "rows": rows,
            "note": "الطالب مسجّل «إعادة» — يظهر في الكشوف بإشارة «معيد»، وإعادته الثانية على التوالي فصل" if st.get("status") == "repeat" else ""}


# ==================== 📋 كشف المقرر ====================
async def _decisions(db, cid: str) -> dict:
    out: dict = {}
    async for d in db.rc_decisions.find({"course_id": cid}):
        out.setdefault(d["student_db_id"], {})[d["kind"]] = {
            "id": str(d["_id"]), "capped": d.get("capped", True), "deduct_pct": d.get("deduct_pct", 0), "reason": d.get("reason", ""), "session_label": d.get("session_label", ""),
            "decided_by_name": d.get("decided_by_name", ""), "decided_at": d["created_at"].isoformat() if isinstance(d.get("created_at"), datetime) else d.get("created_at")}
    return out


async def _build(db, course: dict) -> dict:
    cid = str(course["_id"])
    fid = await _course_faculty(db, course)
    cfg = await _course_settings(db, course)
    sids = [e["student_id"] async for e in db.enrollments.find({"course_id": cid}, {"student_id": 1}) if e.get("student_id")]
    # الطلاب المسجلون «إعادة» يدخلون الكشوف بإشارة «معيد» ويُعاملون بالقواعد نفسها (إعادتهم الثانية على التوالي فصل)
    studs = {str(s["_id"]): s async for s in db.students.find({"_id": {"$in": [ObjectId(x) for x in sids if ObjectId.is_valid(x)]}},
                                                                {"full_name": 1, "student_id": 1, "section": 1, "user_id": 1, "department_id": 1, "level": 1, "status": 1})}
    if is_shared(course):  # مقرر مشترك: كل موقع يرى طلابه فقط
        studs = {k: s for k, s in studs.items() if _in_view(course, s)}
    sheet_id = vid(course)
    profiles = await course_profiles(db, course, list(studs)) if studs else {}
    from services.absence_freeze import apply_frozen
    profiles = await apply_frozen(db, course, profiles)
    marks = {m["student_db_id"]: m async for m in db.rc_marks.find({"course_id": cid})}
    decs = await _decisions(db, cid)
    rows = []
    for sid, st in studs.items():
        m = E.no_cw(marks.get(sid) or {}, cfg)
        att = profiles.get(sid) or {}
        r = E.compute(m, cfg, att, decs.get(sid) or {})
        rows.append({
            "student_db_id": sid, "name": st.get("full_name", ""), "reg_no": str(st.get("student_id") or ""), "section": st.get("section", ""),
            "course_id": sheet_id, "course_section": course.get("section") or "",
            "st_level": st.get("level"), "st_department_id": str(st.get("department_id") or ""), "repeat": st.get("status") == "repeat",
            **{k: m.get(k) for k in E.FIELDS},
            "att": {k: att.get(k) for k in ("pct_unexcused", "pct_excused", "pct_total", "status", "status_ar", "exceeded_unexcused", "exceeded_excused", "exceeded_total", "outcome", "outcome_ar")},
            **({"att_override": True} if att.get("eligibility_override") else {}),
            "decisions": decs.get(sid) or {}, **r, "stage_label": STAGE_AR.get(r["stage"], ""),
        })
    rows.sort(key=lambda x: x["name"])
    sheet = await db.rc_sheets.find_one({"course_id": sheet_id}) or {}
    counts = {"students": len(rows), "eligible": sum(r["eligible"] for r in rows), "not_eligible": sum(1 for r in rows if r["eligibility"] == "غير مؤهل"),
              "pass1": sum(1 for r in rows if r["pass1"]), "in_second": sum(r["in_second"] for r in rows),
              "pass2": sum(1 for r in rows if r["pass2"]), "in_exc": sum(r["in_exc"] for r in rows), "passed": sum(1 for r in rows if r["result"] == "ناجح"),
              "failed": sum(1 for r in rows if r["result"] == "راسب"), "pending": sum(1 for r in rows if r["stage"] == "pending")}
    return {"course": {"id": sheet_id, "name": course.get("name", ""), "code": course.get("code", ""), "section": course.get("section") or "", "level": course.get("level"), "department_id": course.get("department_id"),
                       "shared": is_shared(course), "guest": bool(course.get("_vid")),
                       "semester_id": str(course.get("semester_id") or ""), "faculty_id": fid}, "settings": {**cfg, "final_max": 100 - cfg["coursework_max"]}, "rows": rows, "counts": counts,
            "sheet": {"coursework_locked": bool(sheet.get("coursework_locked")), "locked_by_name": sheet.get("locked_by_name", ""),
                      "locked_at": sheet["locked_at"].isoformat() if isinstance(sheet.get("locked_at"), datetime) else None,
                      "stages": {k: bool((sheet.get("stages") or {}).get(k, {}).get("approved")) for k in ("first", "second", "exc")},
                      "final_locked": bool(await db.rc_level_locks.find_one({"_id": f"{course.get('department_id') or ''}|{course.get('level') or ''}|{course.get('semester_id') or ''}", "locked": True}))}}


async def _siblings(db, course: dict) -> list:
    """شُعب المقرر نفسه: نفس القسم والمستوى والفصل والاسم (المقرر نفسه إن لم تكن له شُعب)"""
    from .rc_level_entry import _norm
    k = _norm(course.get("name", ""))
    sibs = [c for c in await scope_courses(db, course.get("department_id"), course.get("level"), course.get("semester_id")) if _norm(c.get("name", "")) == k]
    return sorted(sibs, key=lambda c: (str(c.get("section") or ""), vid(c))) if len(sibs) > 1 else [course]


def merge_sheets(parts: list) -> dict:
    """كشف واحد للمقرر متعدد الشُعب — «معتمد» = كل الشُعب · sheet.any = أي شعبة (لفتح اعتماد جزئي قديم)"""
    first = parts[0]
    stages = ("first", "second", "exc")
    sheet = {**first["sheet"], "coursework_locked": all(p["sheet"]["coursework_locked"] for p in parts),
             "stages": {k: all(p["sheet"]["stages"][k] for p in parts) for k in stages},
             "any": {"coursework": any(p["sheet"]["coursework_locked"] for p in parts), **{k: any(p["sheet"]["stages"][k] for p in parts) for k in stages}}}
    return {**first, "course": {**first["course"], "ids": [p["course"]["id"] for p in parts], "sections": [p["course"]["section"] for p in parts if p["course"]["section"]]},
            "rows": sorted([r for p in parts for r in p["rows"]], key=lambda x: x["name"]),
            "counts": {k: sum(p["counts"][k] for p in parts) for k in first["counts"]}, "sheet": sheet}


def merge_by_name(sheets: list) -> list:
    from .rc_level_entry import _norm
    groups: dict = {}
    for s in sheets:
        groups.setdefault(_norm(s["course"]["name"]), []).append(s)
    return [merge_sheets(sorted(g, key=lambda s: s["course"]["section"])) for g in groups.values()]


async def _build_group(db, course: dict) -> dict:
    return merge_sheets([await _build(db, c) for c in await _siblings(db, course)])


@router.get("/rc/courses/{course_id}/sheet")
async def get_sheet(course_id: str, current_user: dict = Depends(get_current_user)):
    _view(current_user)
    db = get_db()
    return await _build_group(db, await _course_scoped(db, current_user, course_id))


async def _no_final_lock(db, course: dict):
    if await db.rc_level_locks.find_one({"_id": f"{course.get('department_id') or ''}|{course.get('level') or ''}|{course.get('semester_id') or ''}", "locked": True}):
        raise HTTPException(status_code=400, detail="كشوف المستوى مقفلة نهائياً")


STAGE_OF = {"first_exam": ("first", "الدور الأول"), "second_exam": ("second", "الدور الثاني"), "exceptional_exam": ("exc", "التصفية")}


def stage_block(field: str, sheet: dict) -> Optional[str]:
    """منع الرصد بعد اعتماد المرحلة أو الإقفال النهائي"""
    if sheet.get("final_locked"):
        return "كشوف المستوى مقفلة نهائياً"
    if field in STAGE_OF and (sheet.get("stages") or {}).get(STAGE_OF[field][0]):
        return f"{STAGE_OF[field][1]} معتمد — يلزم فتحه بصلاحية"
    return None


def _allowed(field: str, row: dict, locked: bool) -> Optional[str]:
    """None = مسموح · وإلا سبب المنع"""
    if field == "coursework":
        return "السعي مقفل — يلزم فتحه بصلاحية أعلى" if locked else None
    if row.get("coursework") is None and not (field == "second_exam" and row["in_second"]):
        return "ارصد سعي الطالب أولاً لتحديد أهليته"
    if field == "first_exam":
        return None if row["eligible"] else "الطالب غير مؤهل للدور الأول" + (f" — {'، '.join(row['reasons'])}" if row.get("reasons") else "")
    if field == "second_exam":
        return None if row["in_second"] else "الطالب ليس من طلاب الدور الثاني"
    return None if row["in_exc"] else "لا يوجد قرار مجلس بدخول الطالب الدور الاستثنائي (أو لم يرسب في الثاني)"


async def zero_first_ids(db, course: dict, cfg: dict) -> set:
    """عند تفعيل «غير المرصود صفراً»: طلاب رُصد لهم دور أول في أي مقرر من مقررات المستوى"""
    if not cfg.get("blank_as_zero"):
        return set()
    cids = [str(c["_id"]) for c in await scope_courses(db, course.get("department_id"), course.get("level"), course.get("semester_id"))]
    return set(await db.rc_marks.distinct("student_db_id", {"course_id": {"$in": cids}, "first_exam": {"$ne": None}}))


def zero_second_ok(row: dict, cfg: dict, sheet: dict) -> bool:
    """مؤهل للدور الأول ولم تُرصد درجته فيه: لو احتُسبت صفراً هل يدخل الدور الثاني؟"""
    if row.get("first_exam") is not None or not row.get("eligible") or stage_block("first_exam", sheet):
        return False
    m = {**{k: row.get(k) for k in E.FIELDS}, "grace": row.get("grace"), "first_exam": 0}
    return bool(E.compute(m, cfg, {**(row.get("att") or {}), "eligibility_override": row.get("att_override")}, row.get("decisions") or {})["in_second"])


async def _save(db, user: dict, course: dict, field: str, items: list, via: str, op_id: Optional[str] = None) -> dict:
    if field not in E.FIELDS:
        raise HTTPException(status_code=400, detail="حقل غير معروف")
    _need(user, FIELD_PERM[field], "رصد السعي" if field == "coursework" else "رصد درجات الأدوار")
    data = await _build(db, course)
    cfg, locked = data["settings"], data["sheet"]["coursework_locked"]
    by_id = {r["student_db_id"]: r for r in data["rows"]}
    mx = E.field_max(field, cfg)
    saved, errors, now = 0, [], _now()
    op_id = op_id or str(ObjectId())
    zset = await zero_first_ids(db, course, cfg) if field == "second_exam" else set()
    for it in items:
        row = by_id.get(it.get("student_db_id") or "")
        if not row:
            errors.append({"student_db_id": it.get("student_db_id"), "error": "الطالب غير مسجّل في المقرر"})
            continue
        val, err = E.parse_mark(it.get("value"), mx, field != "coursework")
        old = row.get(field)
        if err:
            errors.append({"student_db_id": row["student_db_id"], "name": row["name"], "error": err})
            continue
        if val == old:
            continue
        auto0 = val is not None and row["student_db_id"] in zset and zero_second_ok(row, cfg, data["sheet"])
        block = stage_block(field, data["sheet"]) or _allowed(field, {**row, "in_second": True} if auto0 else row, locked)
        if not block and old is not None and not has_permission(user, "rc_edit_marks"):
            block = "تعديل درجة مرصودة يحتاج صلاحية «تعديل الدرجات»"
        if not block and field == "coursework" and any(row.get(k) is not None for k in ("first_exam", "second_exam", "exceptional_exam")):
            m2 = {k: row.get(k) for k in E.FIELDS}
            m2["coursework"] = val
            n = E.compute(m2, cfg, {"status": row["att"].get("status"), "outcome": row["att"].get("outcome")}, row.get("decisions") or {})
            if val is None or any(n[k] != row[k] for k in ("eligible", "in_second", "in_exc")):
                block = "تعديل السعي يغيّر أهلية الطالب وقد رُصدت له درجة دور — احذف درجة الدور أولاً"
        if block:
            errors.append({"student_db_id": row["student_db_id"], "name": row["name"], "error": block})
            continue
        if auto0:  # الدور الأول غير المرصود يُسجَّل صفراً مع رصد الدور الثاني (يُتراجع عنهما معاً)
            await db.rc_log.insert_one({"course_id": str(course["_id"]), "student_db_id": row["student_db_id"], "reg_no": row["reg_no"], "name": row["name"], "field": "first_exam",
                                        "old": None, "new": 0, "via": "auto_zero", "op_id": op_id, "by_name": user.get("full_name", ""), "by": user.get("id"), "at": now})
        await db.rc_marks.update_one({"course_id": str(course["_id"]), "student_db_id": row["student_db_id"]},
                                     {"$set": {**({"first_exam": 0} if auto0 else {}), field: val, "updated_at": now, "updated_by_name": user.get("full_name", "")},
                                      "$setOnInsert": {"created_at": now}}, upsert=True)
        await db.rc_log.insert_one({"course_id": str(course["_id"]), "student_db_id": row["student_db_id"], "reg_no": row["reg_no"], "name": row["name"],
                                    "field": field, "old": old, "new": val, "via": via, "op_id": op_id, "by_name": user.get("full_name", ""), "by": user.get("id"), "at": now})
        saved += 1
    if saved:
        await log_activity(user, "rc_save_marks", "rc_marks", str(course["_id"]), course.get("name", ""), {"field": field, "saved": saved, "via": via})
    msg = f"تم حفظ {saved} درجة ({E.FIELDS[field]})"
    if errors:
        msg += f" · لم تُحفظ {len(errors)}"
    return {"saved": saved, "errors": errors, "message": msg, "op_id": op_id}


@router.put("/rc/courses/{course_id}/marks")
async def put_marks(course_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    return await _save(db, current_user, course, data.get("field", ""), data.get("marks") or [], "manual")


@router.post("/rc/courses/{course_id}/import")
async def import_marks(course_id: str, file: UploadFile = File(...), field: str = Form(...), commit: str = Form("false"),
                       current_user: dict = Depends(get_current_user)):
    """Excel: رقم القيد | الدرجة — commit=false معاينة"""
    from .student_results import _rows, _text
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    if field not in E.FIELDS:
        raise HTTPException(status_code=400, detail="حقل غير معروف")
    _need(current_user, FIELD_PERM[field], "رصد السعي" if field == "coursework" else "رصد درجات الأدوار")
    try:
        rows = _rows(await file.read(), file.filename)
    except Exception:
        raise HTTPException(status_code=400, detail="تعذّرت قراءة الملف — استخدم Excel (xlsx/xls) أو CSV")
    data = await _build(db, course)
    by_reg = {r["reg_no"]: r for r in data["rows"]}
    mx, locked = E.field_max(field, data["settings"]), data["sheet"]["coursework_locked"]
    out, seen = [], set()
    for x in rows:
        x = list(x) + [None, None]
        reg, raw = _text(x[0]), x[1]
        if not reg or not any(ch.isdigit() for ch in reg):
            continue
        row = by_reg.get(reg)
        item = {"reg_no": reg, "name": (row or {}).get("name", ""), "value": _text(raw), "old": (row or {}).get(field)}
        val, err = E.parse_mark(raw, mx, field != "coursework")
        if not row:
            item["status"], item["reason"] = "skipped", "غير مسجّل في المقرر — تم تجاوزه"
        elif reg in seen:
            item["status"], item["reason"] = "rejected", "مكرر في الملف"
        elif err:
            item["status"], item["reason"] = "rejected", err
        elif val == row.get(field):
            item["status"] = "unchanged"
        elif row.get(field) is not None:
            item["status"], item["reason"] = "exists", "له درجة مرصودة (عدّلها يدوياً إن لزم)"
        elif _allowed(field, row, locked):
            item["status"], item["reason"] = "rejected", _allowed(field, row, locked)
        else:
            item["status"], item["student_db_id"], item["parsed"] = "ok", row["student_db_id"], val
        seen.add(reg)
        out.append(item)
    counts = {k: sum(1 for i in out if i["status"] == k) for k in ("ok", "unchanged", "exists", "rejected", "skipped")}
    if commit.lower() != "true":
        return {"preview": True, "rows": out, "counts": counts}
    res = await _save(db, current_user, course, field, [{"student_db_id": i["student_db_id"], "value": i["parsed"]} for i in out if i["status"] == "ok"], "excel")
    return {**res, "counts": counts}


def _xlsx(title: str, head: list, body: list, fname: str) -> StreamingResponse:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:30]
    ws.sheet_view.rightToLeft = True
    ws.append(head)
    for r in body:
        ws.append(r)
    for i in range(1, len(head) + 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 18
    ws.column_dimensions["A"].number_format = "@"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename={fname}"})


@router.get("/rc/courses/{course_id}/template")
async def template(course_id: str, field: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    if field not in E.FIELDS:
        raise HTTPException(status_code=400, detail="حقل غير معروف")
    _need(current_user, FIELD_PERM[field], "رصد الدرجات")
    data = await _build(db, course)
    rows = [r for r in data["rows"] if field == "coursework" or not _allowed(field, r, True)]
    mx = E.field_max(field, data["settings"])
    return _xlsx(E.FIELDS[field], ["رقم القيد", f"{E.FIELDS[field]} (من {E.fmt(mx)})", "اسم الطالب (للمرجع فقط)"],
                 [[r["reg_no"], E.fmt(r.get(field)) if isinstance(r.get(field), (int, float)) else (r.get(field) or ""), r["name"]] for r in rows], f"rc_{field}.xlsx")


@router.get("/rc/courses/{course_id}/export")
async def export_sheet(course_id: str, current_user: dict = Depends(get_current_user)):
    _view(current_user)
    db = get_db()
    d = await _build_group(db, await _course_scoped(db, current_user, course_id))
    v = lambda x: E.fmt(x) if isinstance(x, (int, float)) else (x or "")
    head = ["رقم القيد", "الاسم", "الشعبة", "السعي", "غياب بلا عذر %", "غياب بعذر %", "الإجمالي %", "الأهلية", "سبب عدم الأهلية",
            "الدور الأول", "مجموع الدور الأول", "الدور الثاني", "المعتمد في الثاني", "الاستثنائي", "المعتمد في الاستثنائي", "الدرجة النهائية", "التقدير", "النتيجة", "الدور"]
    body = [[r["reg_no"], r["name"], r.get("course_section") or r["section"], v(r["coursework"]), v(r["att"]["pct_unexcused"]), v(r["att"]["pct_excused"]), v(r["att"]["pct_total"]),
             r["eligibility"], "، ".join(r["reasons"]), v(r["first_exam"] if r["eligible"] else None), v(r["total1"]),
             v(r["second_exam"] if r["in_second"] else None), v(r["final2"]), v(r["exceptional_exam"] if r["in_exc"] else None), v(r["final3"]), v(r["final"]), r["letter"] or "", r["result"], r["stage_label"]] for r in d["rows"]]
    return _xlsx("كشف المقرر", head, body, "rc_sheet.xlsx")


@router.post("/rc/courses/{course_id}/lock")
async def lock(course_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    locked = bool(data.get("locked"))
    st = (await _build(db, course))["sheet"]
    if st["final_locked"]:
        raise HTTPException(status_code=400, detail="كشوف المستوى مقفلة نهائياً")
    if not locked and st["stages"]["first"]:
        raise HTTPException(status_code=400, detail="افتح اعتماد الدور الأول أولاً")
    if locked and not (has_permission(current_user, "rc_enter_coursework") or has_permission(current_user, "rc_approve_stages")):
        _need(current_user, "rc_enter_coursework", "رصد السعي")
    if locked:
        d = await _build(db, course)
        missing = sum(1 for r in d["rows"] if r["coursework"] is None and r["att_ok"])
        if missing:
            raise HTTPException(status_code=400, detail=f"لا يمكن الإقفال: {missing} طالب مؤهل بالحضور بلا درجة سعي")
    elif not has_permission(current_user, "rc_reopen_stages"):
        _need(current_user, "rc_unlock_coursework", "فتح السعي بعد إقفاله")
    now = _now()
    await db.rc_sheets.update_one({"course_id": vid(course)}, {"$set": {"coursework_locked": locked, "locked_at": now if locked else None,
                                                                      "locked_by_name": current_user.get("full_name", "") if locked else ""}}, upsert=True)
    await db.rc_log.insert_one({"course_id": vid(course), "field": "lock", "new": locked, "by_name": current_user.get("full_name", ""), "by": current_user.get("id"), "at": now})
    await log_activity(current_user, "rc_lock_coursework" if locked else "rc_unlock_coursework", "rc_sheets", course_id, course.get("name", ""))
    return {"locked": locked, "message": "تم إقفال السعي واعتماد كشف الأهلية" if locked else "تم فتح السعي للتعديل"}


@router.get("/rc/courses/{course_id}/log")
async def course_log(course_id: str, current_user: dict = Depends(get_current_user)):
    _view(current_user)
    db = get_db()
    sibs = await _siblings(db, await _course_scoped(db, current_user, course_id))
    ids = list({str(c["_id"]) for c in sibs} | {vid(c) for c in sibs})
    q: dict = {"course_id": {"$in": ids}}
    if any(is_shared(c) for c in sibs):  # مقرر مشترك: سجل طلاب هذا الموقع فقط
        mine = [r["student_db_id"] for c in sibs for r in (await _build(db, c))["rows"]]
        q = {"$or": [{"course_id": {"$in": [vid(c) for c in sibs]}, "field": "lock"}, {"course_id": {"$in": ids}, "student_db_id": {"$in": mine}}]}
    items = []
    async for x in db.rc_log.find(q).sort("at", -1).limit(300):
        items.append({"id": str(x["_id"]), "op_id": x.get("op_id") or str(x["_id"]), "undone": bool(x.get("undone")), "field": x.get("field"), "field_name": E.FIELDS.get(x.get("field"), {"lock": "إقفال/فتح السعي", "decision": "قرار مجلس"}.get(x.get("field"), "")),
                      "name": x.get("name", ""), "reg_no": x.get("reg_no", ""), "old": x.get("old"), "new": x.get("new"), "via": x.get("via", ""),
                      "note": x.get("note", ""), "by_name": x.get("by_name", ""), "at": x["at"].isoformat() if isinstance(x.get("at"), datetime) else x.get("at")})
    return {"items": items}


@router.post("/rc/courses/{course_id}/log/{log_id}/undo")
async def undo_mark(course_id: str, log_id: str, current_user: dict = Depends(get_current_user)):
    """↩️ التراجع عن رصد درجة: تعود القيمة السابقة (ضمن نفس قواعد الرصد والصلاحيات)"""
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    x = await db.rc_log.find_one({"_id": ObjectId(log_id), "course_id": course_id}) if ObjectId.is_valid(log_id) else None
    if not x or x.get("field") not in E.FIELDS:
        raise HTTPException(status_code=404, detail="السجل غير موجود")
    if x.get("undone"):
        raise HTTPException(status_code=400, detail="تم التراجع عن هذا الرصد مسبقاً")
    m = await db.rc_marks.find_one({"course_id": course_id, "student_db_id": x["student_db_id"]}) or {}
    if m.get(x["field"]) != x.get("new"):
        raise HTTPException(status_code=400, detail="تغيّرت الدرجة بعد هذا الرصد — تراجع عن آخر تعديل أولاً")
    res = await _save(db, current_user, course, x["field"], [{"student_db_id": x["student_db_id"], "value": x.get("old")}], "undo")
    if res["errors"]:
        raise HTTPException(status_code=400, detail=res["errors"][0]["error"])
    await db.rc_log.update_one({"_id": x["_id"]}, {"$set": {"undone": True, "undone_by_name": current_user.get("full_name", "")}})
    return {"message": f"تم التراجع: {E.FIELDS[x['field']]} لـ {x.get('name', '')} عادت إلى {E.fmt(x.get('old')) if isinstance(x.get('old'), (int, float)) else (x.get('old') or 'فارغ')}"}


REVERSE = ["exceptional_exam", "second_exam", "first_exam", "coursework"]


@router.post("/rc/courses/{course_id}/undo-bulk")
async def undo_bulk(course_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """↩️ تراجع جماعي: عملية كاملة (op_id) أو مجموعة سجلات (log_ids) — الأحدث أولاً، وتُتخطّى الدرجة التي تغيّرت بعدها"""
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    q: dict = {"course_id": course_id, "field": {"$in": list(E.FIELDS)}, "undone": {"$ne": True}, "via": {"$ne": "undo"}}
    if data.get("op_id"):
        q["op_id"] = data["op_id"]
    elif data.get("log_ids"):
        q["_id"] = {"$in": [ObjectId(x) for x in data["log_ids"] if ObjectId.is_valid(x)]}
    else:
        raise HTTPException(status_code=400, detail="حدّد العملية أو السجلات")
    logs = await db.rc_log.find(q).sort("at", -1).to_list(5000)
    if not logs:
        raise HTTPException(status_code=400, detail="لا يوجد ما يُتراجع عنه")
    marks = {m["student_db_id"]: m async for m in db.rc_marks.find({"course_id": course_id})}
    latest: dict = {}
    first: dict = {}
    for x in logs:
        latest.setdefault((x["student_db_id"], x["field"]), x)
        first[(x["student_db_id"], x["field"])] = x
    op, done, skipped = str(ObjectId()), 0, []
    # التفريغ أولاً (الأدوار قبل السعي) ثم الإعادة (السعي قبل الأدوار) حتى لا تتعارض قواعد الأهلية
    passes = [(f, True) for f in REVERSE] + [(f, False) for f in reversed(REVERSE)]
    for fld, clearing in passes:
        xs = [x for (sid, f), x in latest.items() if f == fld and (first[(sid, f)].get("old") is None) == clearing]
        ok = [x for x in xs if (marks.get(x["student_db_id"]) or {}).get(fld) == x.get("new")]
        skipped += [{"name": x.get("name", ""), "error": "تغيّرت الدرجة بعد هذا الرصد"} for x in xs if x not in ok]
        if not ok:
            continue
        res = await _save(db, current_user, course, fld, [{"student_db_id": x["student_db_id"], "value": first[(x["student_db_id"], fld)].get("old")} for x in ok], "undo", op)
        bad = {e["student_db_id"] for e in res["errors"]}
        skipped += [{"name": e.get("name", ""), "error": e["error"]} for e in res["errors"]]
        good = {x["student_db_id"] for x in ok if x["student_db_id"] not in bad}
        done += len(good)
        if good:
            await db.rc_log.update_many({"_id": {"$in": [y["_id"] for y in logs if y["field"] == fld and y["student_db_id"] in good]}},
                                        {"$set": {"undone": True, "undone_by_name": current_user.get("full_name", "")}})
    msg = f"تم التراجع عن {done} درجة"
    if skipped:
        msg += f" · تُخطّيت {len(skipped)}"
    return {"undone": done, "skipped": skipped, "message": msg}


@router.post("/rc/courses/{course_id}/reset")
async def reset_marks(course_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """🧹 تفريغ الدرجات (تعود بلا إدخال) — مسجّل ويمكن التراجع عنه كعملية واحدة"""
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    fields = [f for f in REVERSE if f in (data.get("fields") or [])]
    if not fields:
        raise HTTPException(status_code=400, detail="اختر الدرجات المراد تفريغها")
    op, total, errors = str(ObjectId()), 0, []
    for fld in fields:
        sids = [m["student_db_id"] async for m in db.rc_marks.find({"course_id": course_id, fld: {"$ne": None}}, {"student_db_id": 1})]
        if is_shared(course):
            mine = {r["student_db_id"] for r in (await _build(db, course))["rows"]}
            sids = [x for x in sids if x in mine]
        if not sids:
            continue
        res = await _save(db, current_user, course, fld, [{"student_db_id": x, "value": None} for x in sids], "reset", op)
        total += res["saved"]
        errors += [{**e, "field": E.FIELDS[fld]} for e in res["errors"]]
    msg = f"تم تفريغ {total} درجة" + (f" · لم تُفرَّغ {len(errors)}" if errors else "")
    return {"cleared": total, "errors": errors, "op_id": op, "message": msg}


# ==================== 🏛️ قرارات مجلس الكلية (درجات) ====================
@router.get("/rc/board-sessions")
async def board_sessions(current_user: dict = Depends(get_current_user)):
    _need(current_user, "rc_board_decisions", "قرارات المجلس في الدرجات")
    db = get_db()
    return {"items": [{"id": str(s["_id"]), "label": f"جلسة {s.get('meeting_number', '')} · {s.get('meeting_date', '')}" + (f" · {s['title']}" if s.get("title") else "")}
                      async for s in db.faculty_board_sessions.find({}).sort("meeting_date", -1).limit(100)]}


@router.post("/rc/courses/{course_id}/decisions")
async def add_decision(course_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    _need(current_user, "rc_board_decisions", "قرارات المجلس في الدرجات")
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    await _no_final_lock(db, course)
    kind, sid, reason = data.get("kind"), data.get("student_db_id") or "", (data.get("reason") or "").strip()
    if kind not in ("second_uncapped", "exceptional"):
        raise HTTPException(status_code=400, detail="نوع القرار غير معروف")
    if not reason:
        raise HTTPException(status_code=400, detail="اكتب سبب القرار")
    d = await _build(db, course)
    row = next((r for r in d["rows"] if r["student_db_id"] == sid), None)
    if not row:
        raise HTTPException(status_code=404, detail="الطالب غير مسجّل في المقرر")
    if kind == "second_uncapped" and not row["in_second"]:
        raise HTTPException(status_code=400, detail="الطالب ليس من طلاب الدور الثاني")
    if kind == "exceptional" and row["pass2"] is not False:
        raise HTTPException(status_code=400, detail="الدور الاستثنائي لمن رسب في الدور الثاني فقط (بعد رصد درجته)")
    label = ""
    if data.get("session_id") and ObjectId.is_valid(data["session_id"]):
        s = await db.faculty_board_sessions.find_one({"_id": ObjectId(data["session_id"])})
        label = f"جلسة {s.get('meeting_number', '')} · {s.get('meeting_date', '')}" if s else ""
    capped = bool(data.get("capped", True)) if kind == "exceptional" else False
    deduct = float(data.get("deduct_pct") or 0) if kind == "second_uncapped" else 0
    if not 0 <= deduct < 100:
        raise HTTPException(status_code=400, detail="نسبة الخصم غير صحيحة")
    now = _now()
    await db.rc_decisions.update_one({"course_id": course_id, "student_db_id": sid, "kind": kind}, {"$set": {
        "capped": capped, "deduct_pct": deduct, "reason": reason, "session_id": data.get("session_id") or None, "session_label": label,
        "decided_by": current_user.get("id"), "decided_by_name": current_user.get("full_name", ""), "created_at": now}}, upsert=True)
    note = {"second_uncapped": "احتساب درجة الدور الثاني كاملة" + (f" مع خصم {deduct:g}%" if deduct else ""), "exceptional": "دخول الدور الاستثنائي" + ("" if capped else " بلا سقف")}[kind]
    await db.rc_log.insert_one({"course_id": course_id, "student_db_id": sid, "reg_no": row["reg_no"], "name": row["name"], "field": "decision",
                                "new": note, "note": reason, "by_name": current_user.get("full_name", ""), "by": current_user.get("id"), "at": now})
    await log_activity(current_user, "rc_board_decision", "rc_decisions", course_id, row["name"], {"kind": kind, "capped": capped, "reason": reason})
    return {"message": f"تم تسجيل القرار: {note}"}


@router.delete("/rc/courses/{course_id}/decisions/{student_db_id}/{kind}")
async def delete_decision(course_id: str, student_db_id: str, kind: str, current_user: dict = Depends(get_current_user)):
    _need(current_user, "rc_board_decisions", "قرارات المجلس في الدرجات")
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    course_id = str(course["_id"])
    await _no_final_lock(db, course)
    if kind == "exceptional" and await db.rc_marks.find_one({"course_id": course_id, "student_db_id": student_db_id, "exceptional_exam": {"$ne": None}}):
        raise HTTPException(status_code=400, detail="احذف درجة الدور الاستثنائي أولاً")
    r = await db.rc_decisions.delete_one({"course_id": course_id, "student_db_id": student_db_id, "kind": kind})
    if not r.deleted_count:
        raise HTTPException(status_code=404, detail="القرار غير موجود")
    await db.rc_log.insert_one({"course_id": course_id, "student_db_id": student_db_id, "field": "decision", "new": "إلغاء قرار", "note": kind,
                                "by_name": current_user.get("full_name", ""), "by": current_user.get("id"), "at": _now()})
    await log_activity(current_user, "rc_board_decision_delete", "rc_decisions", course_id, student_db_id, {"kind": kind})
    return {"message": "تم إلغاء القرار"}


# ==================== ✅ الاعتماد ← النتائج (مسودة) ====================
async def excluded_ids(db, department_id: str, level: int, semester_id: str, courses: list = None) -> set:
    """المقررات المستثناة من النتيجة — استثناء أي شعبة يستثني المقرر كله (كل شُعبه بالاسم نفسه)"""
    from .rc_level_entry import _norm
    ex = set(((await db.rc_level_excluded.find_one({"_id": f"{department_id}|{level}|{semester_id}"})) or {}).get("course_ids") or [])
    if not ex:
        return ex
    if courses is None:
        courses = await scope_courses(db, department_id, level, semester_id)
    names = {_norm(c.get("name", "")) for c in courses if vid(c) in ex}
    return ex | {vid(c) for c in courses if _norm(c.get("name", "")) in names}


async def _collect(db, user: dict, department_id: str, level: int, semester_id: str, with_excluded: bool = False):
    sc = await _user_scope(db, user)
    if sc is not None and department_id not in sc["deps"]:
        raise HTTPException(status_code=403, detail="هذا القسم خارج نطاقك")
    courses = sorted(await scope_courses(db, department_id, level, semester_id), key=lambda c: c.get("name") or "")
    excl = await excluded_ids(db, department_id, level, semester_id, courses)
    if not with_excluded:
        courses = [c for c in courses if vid(c) not in excl]  # المقررات المستثناة من النتيجة كلياً
    if not courses:
        raise HTTPException(status_code=400, detail="لا توجد مقررات لهذا القسم والمستوى في الفصل المختار")
    cc = {c.get("curriculum_course_id"): c for c in courses if c.get("curriculum_course_id")}
    credits = {str(x["_id"]): x.get("credit_hours") async for x in db.curriculum_courses.find({"_id": {"$in": [ObjectId(k) for k in cc if ObjectId.is_valid(k)]}}, {"credit_hours": 1})}
    sheets = []
    for c in courses:
        d = await _build(db, c)
        _ch = c.get("credit_hours")  # الصفر قيمة صريحة (مقرر بلا ساعات)
        d["credits"] = _ch if _ch is not None else (credits.get(c.get("curriculum_course_id") or "") or "")
        sheets.append(d)
    return courses, sheets


@router.get("/rc/publish/preview")
async def publish_preview(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    _need(current_user, "rc_approve", "اعتماد الكشوف")
    db = get_db()
    _, sheets = await _collect(db, current_user, department_id, level, semester_id)
    approved = await _approved_ids(db, department_id, level, semester_id)
    return {"courses": [{"id": s["course"]["id"], "name": s["course"]["name"], "credits": s["credits"], "locked": s["sheet"]["coursework_locked"],
                         "first_ok": bool(s["sheet"]["stages"]["first"]), "approved": s["course"]["id"] in approved, **s["counts"]} for s in sheets]}


async def _approved_ids(db, dep_id: str, level: int, sem_id: str) -> set:
    """مقررات اعتُمدت سابقاً لهذا القسم/المستوى/الفصل (آخر اعتماد) — تبقى في البيان عند الاعتماد الجزئي التالي"""
    last = await db.grade_imports.find_one({"source": "results_center", "department_id": dep_id, "level": level, "semester_id": sem_id},
                                           {"course_ids": 1}, sort=[("_id", -1)])
    return set((last or {}).get("course_ids") or [])


def _unmarked(r: dict):
    """إشارة المقرر الذي نُشر قبل اكتمال رصده"""
    if r.get("att_ok") and r.get("coursework") is None:
        return "لم يُرصد السعي"
    if r.get("eligible") and r.get("first_exam") is None:
        return "لم تُرصد الدرجة"
    return None


@router.post("/rc/publish")
async def publish(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """يبني بيان درجات الفصل لكل طالب من كشوف المقررات ← «النتائج» كمسودة (تُنشر من «النشر للطلاب»)"""
    from .student_results import link_grades_import, _text
    _need(current_user, "rc_approve", "اعتماد الكشوف")
    _need(current_user, "manage_results", "إدارة النتائج")
    db = get_db()
    dep_id, sem_id, year = data.get("department_id") or "", data.get("semester_id") or "", _text(data.get("academic_year"))
    try:
        level, sem_no = int(data.get("level")), int(data.get("semester_no"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="اختر المستوى والفصل")
    if sem_no not in (1, 2) or not year:
        raise HTTPException(status_code=400, detail="اختر الفصل الدراسي (الأول/الثاني) والسنة الدراسية")
    courses, all_sheets = await _collect(db, current_user, dep_id, level, sem_id)
    picked = set(data.get("course_ids") or [s["course"]["id"] for s in all_sheets]) | await _approved_ids(db, dep_id, level, sem_id)
    sheets = [s for s in all_sheets if s["course"]["id"] in picked]
    rest = [s for s in all_sheets if s["course"]["id"] not in picked]
    if not sheets:
        raise HTTPException(status_code=400, detail="اختر مقرراً واحداً على الأقل")
    unlocked = [s["course"]["name"] for s in sheets if not s["sheet"]["coursework_locked"]]
    if unlocked:
        raise HTTPException(status_code=400, detail="أقفل السعي أولاً في: " + "، ".join(unlocked))
    prev = await _approved_ids(db, dep_id, level, sem_id)
    no_first = [s["course"]["name"] for s in sheets if not s["sheet"]["stages"]["first"] and s["course"]["id"] not in prev]
    if no_first:
        raise HTTPException(status_code=400, detail="اعتمد الدور الأول أولاً في: " + "، ".join(no_first))
    dep = await db.departments.find_one({"_id": ObjectId(dep_id)}, {"faculty_id": 1}) if ObjectId.is_valid(dep_id) else None
    fid = (dep or {}).get("faculty_id")
    per: dict = {}
    for s in sheets:
        for r in s["rows"]:
            p = per.setdefault(r["student_db_id"], {"name": r["name"], "reg_no": r["reg_no"], "grades": [], "rows": []})
            p["grades"].append({"course_name": s["course"]["name"], "credits": str(s["credits"] or ""), "total": E.fmt(r["final"]) or "",
                                "letter": _unmarked(r) or r["letter"] or r["result"], "grade_letter": _unmarked(r) or r["letter"] or r["result"],
                                "stage": r["stage"] if r["stage"] in ("first", "second", "tasfiya") else "first"})
            p["rows"].append((r, s["credits"], s["settings"]))
    async for pr in db.rc_prior_results.find({"department_id": dep_id, "level": level, "semester_id": sem_id}):
        s = next((x for x in sheets if x["course"]["id"] == pr["course_id"]), None)
        p = per.get(pr["student_db_id"])
        if not s or not p or any(r["student_db_id"] == pr["student_db_id"] for r in s["rows"]):
            continue
        if pr.get("ok") is False:
            fr = prior_row(pr, s["settings"])
            if fr:
                lt = fr.get("letter") or fr["result"]
                p["grades"].append({"course_name": s["course"]["name"], "credits": str(s["credits"] or ""), "total": E.fmt(fr.get("final")) or "", "letter": lt, "grade_letter": lt,
                                    "stage": fr["stage"] if fr["stage"] in ("first", "second", "tasfiya") else "first", "prior": True, "prior_note": pr.get("note", "")})
                p["rows"].append((fr, s["credits"], s["settings"]))
            continue
        t = prior_total(pr)
        lt = E.letter(t, s["settings"]) or "ناجح"
        p["grades"].append({"course_name": s["course"]["name"], "credits": str(s["credits"] or ""), "total": E.fmt(t) or "", "letter": lt, "grade_letter": lt,
                            "stage": "first", "prior": True, "prior_note": pr.get("note", "")})
        p["rows"].append(({"pass1": True, "total1": t, "result": "ناجح"}, s["credits"], s["settings"]))
    rnd = next((k for k in ("exc", "second") if all(s["sheet"]["stages"].get(k) for s in sheets)), "first")
    rest_ids = [(s, {r["student_db_id"] for r in s["rows"]}) for s in rest]
    for sid, p in per.items():
        mine = [s for s, ids in rest_ids if sid in ids]
        p["rest"] = len(mine)
        p["grades"] += [{"course_name": s["course"]["name"], "credits": str(s["credits"] or ""), "total": "", "letter": "لم تصدر بعد",
                         "grade_letter": "لم تصدر بعد", "stage": "first"} for s in mine]
    olds = [str(o["_id"]) async for o in db.grade_imports.find({"source": "results_center", "department_id": dep_id, "level": level,
                                                                 "semester_no": sem_no, "academic_year": year}, {"_id": 1})]
    imp = {"source": "results_center", "filename": "مركز النتائج", "faculty_id": fid, "department_id": dep_id, "level": level,
           "semester_no": sem_no, "academic_year": year, "batch_no": "", "courses": [{"name": s["course"]["name"], "credits": s["credits"]} for s in all_sheets],
           "semester_id": sem_id, "course_ids": [s["course"]["id"] for s in sheets], "partial": bool(rest),
           "students_count": len(per), "supersedes": olds, "imported_by": current_user.get("username", ""), "imported_at": _now().isoformat()}
    iid = str((await db.grade_imports.insert_one(imp)).inserted_id)
    docs, students = [], []
    for sid, p in per.items():
        failed = sum(1 for r, _, _ in p["rows"] if r["result"] == "راسب")
        cells = [_lcell(r, _units(c), rnd) for r, c, _ in p["rows"]]
        label = _llabel(cells)
        gpa = None
        if p["rest"]:
            status = f"نتائج جزئية: صدرت {len(p['rows'])} من {len(p['rows']) + p['rest']} مقرر" + (f" · راسب في {failed}" if failed else "")
        else:
            status = label or "ناجح"
            units = sum(c["units"] for c in cells)
            if not label and units:
                gpa = round(sum(c["weighted"] for c in cells) / units, 2)
        s = {"student_db_id": sid, "sem_status": status, "sem_gpa": E.fmt(gpa), "cum_gpa": None, "sem_grade": E.points_letter(gpa) if gpa is not None else None}
        students.append(s)
        docs.append({"import_id": iid, "student_db_id": sid, "student_name": p["name"], "reg_no": p["reg_no"], "faculty_id": fid, "department_id": dep_id,
                     "level": level, "semester_no": sem_no, "academic_year": year, "batch_no": "", "grades": p["grades"], "result": E.fmt(gpa) or "",
                     "note": "", "sem_stage": None, "sem_status": status, "sem_gpa": s["sem_gpa"], "cum_gpa": None, "created_at": _now().isoformat()})
    if docs:
        await db.student_grades.insert_many(docs)
    by_id = {str(x["_id"]): x async for x in db.students.find({"_id": {"$in": [ObjectId(k) for k in per if ObjectId.is_valid(k)]}},
                                                              {"student_id": 1, "department_id": 1, "user_id": 1, "full_name": 1})}
    linked = await link_grades_import(db, current_user, iid, imp, students, by_id, bool(data.get("notify", True)))
    if data.get("publish") and linked.get("results_batch_id"):
        from .student_results import _publish_one
        b = await db.result_batches.find_one({"_id": ObjectId(linked["results_batch_id"])})
        pr = await _publish_one(db, current_user, b)
        linked = {**linked, "draft": False, "published": pr["published"], "notified": pr["notified"]}
    await log_activity(current_user, "rc_publish", "grade_imports", iid, f"م{level} ف{sem_no} {year}", {"students": len(docs), "courses": len(sheets), "partial": bool(rest)})
    return {"import_id": iid, "students": len(docs), "courses": len(sheets), "partial": bool(rest), **linked,
            "message": f"{'تم النشر' if data.get('publish') else 'تم الاعتماد'}: {len(docs)} طالب و{len(sheets)} من {len(all_sheets)} مقرر" + (" (اعتماد جزئي — بقية المقررات «لم تصدر بعد»)" if rest else "") + ((f" · نُشرت للطلاب: تحدّثت نتيجة {linked['published']} طالب" if linked.get("published") else " · لا تغييرات جديدة — المنشور للطلاب كما هو") if linked.get("draft") is False else " · حُفظت في «النتائج» كمسودة مخفية — انشرها من «سجل العمليات»")}


# ==================== 📊 كشف الدور الأول للمستوى (نقاط · فصلي · تراكمي) ====================
async def _prev_from_system(db, sids: list, level: int, term: Optional[int]) -> dict:
    """التراكمي السابق من بيانات الفصول المعتمدة والمنشورة في مركز النتائج (غير الفصل الحالي)"""
    pub = {b["grade_import_id"] async for b in db.result_batches.find(
        {"grade_import_id": {"$exists": True, "$ne": None}, "draft": {"$ne": True}, "undone": {"$ne": True}}, {"grade_import_id": 1})}
    imps = [str(i["_id"]) async for i in db.grade_imports.find({"source": "results_center", "_id": {"$in": [ObjectId(x) for x in pub if ObjectId.is_valid(x)]}},
                                                              {"level": 1, "semester_no": 1}) if not (i.get("level") == level and i.get("semester_no") == term)]
    out: dict = {}
    async for g in db.student_grades.find({"import_id": {"$in": imps}, "student_db_id": {"$in": sids}}, {"student_db_id": 1, "grades": 1}):
        o = out.setdefault(g["student_db_id"], {"points": 0.0, "units": 0.0})
        for c in g.get("grades") or []:
            try:
                t, u = float(c.get("total")), float(c.get("credits"))
            except (TypeError, ValueError):
                continue
            o["points"] += round(t / 20, 2) * u
            o["units"] += u
    return out


LEVEL_ROUNDS = ("first", "second", "exc")


def _units(c) -> float:
    try:
        return float(c or 0)
    except (TypeError, ValueError):
        return 0.0


def _lcell(r: dict, u: float, rnd: str) -> dict:
    def ok(t):
        pt = E.points(t)
        return {"points": pt, "letter": E.points_letter(pt), "weighted": round(pt * u, 2), "units": u, "state": "pass", "grace": bool(r.get("grace"))}
    out = lambda st, lt=None: {"points": None, "letter": lt, "weighted": None, "units": u, "state": st}
    if r.get("att_outcome") in ("repeat", "dismiss") and not r.get("att_ok"):
        return {**out("blocked", "هـ"), "att": r["att_outcome"]}
    if r["pass1"]:
        return ok(r["total1"])
    if not r["in_second"]:
        return out("pending")
    if rnd == "first":
        return out("second", "هـ")
    if r["pass2"]:
        return ok(r["final2"])
    if r["pass2"] is None:
        return out("pending")
    if not r["in_exc"]:
        return out("failed", "هـ")
    if rnd == "second":
        return out("exc", "هـ")
    if r["pass3"]:
        return ok(r["final3"])
    return out("pending") if r["pass3"] is None else out("failed", "هـ")


R1_AR = {"repeat": "إعادة", "dismiss": "فصل"}
PEND_FIELD = {"بانتظار السعي": "coursework", "بانتظار الدور الأول": "first_exam", "بانتظار الدور الثاني": "second_exam", "بانتظار الدور الاستثنائي": "exceptional_exam"}


def _zeroed(r: dict, cfg: dict, has: dict, u: float, rnd: str):
    """has: ما رُصد للطالب في أي مقرر — خانته الفارغة في بقية المقررات = صفر (في كشف المستوى فقط) · يعيد الصف محسوباً أو None إن لم يتغير"""
    m = {**{k: r.get(k) for k in E.FIELDS}, "grace": r.get("grace")}
    att = {**(r.get("att") or {}), "eligibility_override": r.get("att_override")}
    x = r
    for _ in E.FIELDS:
        if _lcell(x, u, rnd)["state"] != "pending":
            break
        k = PEND_FIELD.get(x.get("result"))
        if not k or not has.get("first_exam" if k == "coursework" else k):
            break
        m[k] = 0
        x = {**r, **E.compute(m, cfg, att, r.get("decisions") or {})}
    return None if x is r else x


def prior_total(pr: dict) -> float:
    if pr.get("total") is not None:
        return round(float(pr["total"]), 2)
    return round(float(pr.get("coursework") or 0) + float(pr.get("exam") or 0), 2)


def _prior_cell(t: float, u: float, note: str = "") -> dict:
    pt = E.points(t)
    return {"points": pt, "letter": E.points_letter(pt), "weighted": round(pt * u, 2), "units": u, "state": "pass", "prior": True, "prior_total": t, "prior_note": note}


def prior_row(pr: dict, cfg: dict):
    """درجة مرصودة لغير مسجّل ولم ينجح بها: صف محسوب بقواعد الكشف — None إن لم يكتمل دورها الأول (تبقى غير محتسبة)"""
    from .rc_level_extras import prior_marks
    if pr.get("empty"):
        return None
    m = prior_marks(pr)
    r = E.compute(m, cfg, {}, {"exceptional": {"capped": True}} if m.get("exceptional_exam") is not None else {})
    return None if _lcell(r, 0, "first")["state"] == "pending" else r


def _r1(cells: list, cfg: dict):
    """قرار ما بعد الدور الأول بنسبة الساعات الراسبة (يشمل المحروم بالغياب) — لافتة فقط، لا يغيّر النتائج"""
    if not cells or any(c["state"] == "pending" for c in cells):
        return None
    units = sum(c["units"] for c in cells)
    failed = sum(c["units"] for c in cells if c["state"] != "pass")
    pct = round(failed * 100 / units, 1) if units else 0
    dec = "dismiss" if pct > cfg["r1_dismiss_pct"] else "repeat" if pct > cfg["r1_repeat_pct"] else None
    return {"failed_units": round(failed, 2), "units": round(units, 2), "pct": pct, "decision": dec, "label": R1_AR.get(dec),
            "repeat_pct": cfg["r1_repeat_pct"], "dismiss_pct": cfg["r1_dismiss_pct"]}


def _llabel(cells: list):
    sts = {c["state"] for c in cells}
    if "blocked" in sts:
        return "فصل" if any(c.get("att") == "dismiss" for c in cells) else "إعادة"
    if "pending" in sts:
        return "غير مكتمل"
    for k, lb in (("second", "دور ثانٍ"), ("exc", "تصفية"), ("failed", "راسب")):
        if k in sts:
            return lb
    return None


def dup_skips(sheets: list) -> set:
    """تسجيل مزدوج في شعبتين لمقرر واحد: تُهمل الخانة الفارغة وتبقى المرصودة (إن رُصدت الشعبتان بقيتا) → {(رقم الكشف، الطالب)}"""
    from .rc_level_entry import _norm
    seen: dict = {}
    for i, s in enumerate(sheets):
        for r in s["rows"]:
            seen.setdefault((_norm(s["course"]["name"]), r["student_db_id"]), []).append((i, r))
    skip = set()
    for (_, sid), lst in seen.items():
        if len(lst) < 2:
            continue
        full = [i for i, r in lst if any(r.get(k) is not None for k in E.FIELDS)]
        keep = full or [next((i for i, r in lst if r.get("section") and r.get("section") == r.get("course_section")), lst[0][0])]
        skip |= {(i, sid) for i, _ in lst if i not in keep}
    return skip


async def _level_sheet(db, user: dict, department_id: str, level: int, semester_id: str, rnd: str = "first", all_students: bool = False) -> dict:
    if rnd not in LEVEL_ROUNDS:
        raise HTTPException(status_code=400, detail="دور غير معروف")
    _, sheets = await _collect(db, user, department_id, level, semester_id)
    exd = {"course_ids": await excluded_ids(db, department_id, level, semester_id)}
    excl_names = sorted({(c.get("name") or "").strip() async for c in db.courses.find({"_id": {"$in": [ObjectId(rid(x)) for x in exd.get("course_ids") or [] if ObjectId.is_valid(rid(x))]}}, {"name": 1})})
    sem = await db.semesters.find_one({"_id": ObjectId(semester_id)}, {"term": 1}) if ObjectId.is_valid(semester_id) else None
    term = (sem or {}).get("term")
    courses = [{"id": s["course"]["id"], "name": s["course"]["name"], "credits": s["credits"]} for s in sheets]
    per: dict = {}
    others: dict = {}
    inr: set = set()
    cfg1 = sheets[0]["settings"] if sheets else E.DEFAULTS
    bz = bool(cfg1.get("blank_as_zero"))
    marked: dict = {}  # لكل طالب: الخانات التي رُصدت له في أي مقرر
    for s in sheets if bz else []:
        for r in s["rows"]:
            m = marked.setdefault(r["student_db_id"], {})
            for k in E.FIELDS:
                m[k] = m.get(k) or r.get(k) is not None
    skips = dup_skips(sheets)
    for i, s in enumerate(sheets):
        try:
            u = float(s["credits"] or 0)
        except (TypeError, ValueError):
            u = 0.0
        for r in s["rows"]:
            if (i, r["student_db_id"]) in skips:
                continue
            if str(r.get("st_level") or "") != str(level) or (r.get("st_department_id") and r["st_department_id"] != department_id):
                o = others.setdefault(r["student_db_id"], {"name": r["name"], "reg_no": r["reg_no"], "level": r.get("st_level"), "courses": []})
                o["courses"].append(s["course"]["name"])
                continue
            p = per.setdefault(r["student_db_id"], {"student_db_id": r["student_db_id"], "name": r["name"], "reg_no": r["reg_no"], "repeat": bool(r.get("repeat")), "cells": [None] * len(sheets),
                                                    "_c1": [], "_in1": False})
            has = marked.get(r["student_db_id"]) or {}
            z1 = _zeroed(r, s["settings"], has, u, "first") if bz else None
            zr = _zeroed(r, s["settings"], has, u, rnd) if bz else None
            p["_c1"].append({**_lcell(z1, u, "first"), "zero": True} if z1 else _lcell(r, u, "first"))
            p["_in1"] = p["_in1"] or bool(r.get("eligible"))
            if (zr or r)[{"first": "eligible", "second": "in_second", "exc": "in_exc"}[rnd]]:
                inr.add(r["student_db_id"])
            p["cells"][i] = {**_lcell(zr, u, rnd), "zero": True} if zr else _lcell(r, u, rnd)
    idx = {s["course"]["id"]: i for i, s in enumerate(sheets)}
    from .rc_level_entry import _norm
    nm = [_norm(s["course"]["name"]) for s in sheets]
    had_prior = set()
    async for pr in db.rc_prior_results.find({"department_id": department_id, "level": level, "semester_id": semester_id}):
        had_prior.add(pr["student_db_id"])
        i, p = idx.get(pr["course_id"]), per.get(pr["student_db_id"])
        if i is None or not p or any(p["cells"][j] is not None for j in range(len(sheets)) if nm[j] == nm[i]):
            continue  # مقرر مستثنى/محذوف أو الطالب صار مسجّلاً فيه — تُتجاهل النتيجة السابقة
        if pr.get("ok") is False:  # لم ينجح بها: تُعامل كأي مقرر (هـ ← الدور التالي) متى اكتمل دورها الأول
            fr = prior_row(pr, sheets[i]["settings"])
            if not fr:
                continue
            fu, ft = _units(sheets[i]["credits"]), {"prior": True, "prior_total": fr.get("final") if fr.get("final") is not None else fr.get("total1"), "prior_note": pr.get("note", "")}
            p["cells"][i] = {**_lcell(fr, fu, rnd), **ft}
            p["_c1"].append({**_lcell(fr, fu, "first"), **ft})
            if fr[{"first": "eligible", "second": "in_second", "exc": "in_exc"}[rnd]]:
                inr.add(pr["student_db_id"])
            continue
        c = _prior_cell(prior_total(pr), _units(sheets[i]["credits"]), pr.get("note", ""))
        p["cells"][i] = c
        p["_c1"].append(c)
    if not all_students:  # all_students: كل طلاب المستوى (حتى المحروم في كل مقرراته) — للتحقق عند إدخال النتائج السابقة
        per = {k: v for k, v in per.items() if k in inr}
    sids = list(per)
    base = {b["student_db_id"]: b async for b in db.rc_prev_totals.find({"semester_id": semester_id, "student_db_id": {"$in": sids}})}
    sysprev = await _prev_from_system(db, [x for x in sids if x not in base], level, term)
    # 🔁 المعيد: حالته «إعادة» في بياناته، أو له نتيجة سابقة مرحّلة في هذا المستوى — إعادته الثانية المتوالية فصل
    repeaters = {str(s["_id"]) async for s in db.students.find({"_id": {"$in": [ObjectId(x) for x in sids if ObjectId.is_valid(x)]}, "status": "repeat"}, {"_id": 1})}
    repeaters |= had_prior
    rows = []
    for sid, p in per.items():
        c1 = p.pop("_c1")
        p.pop("_in1")
        p["r1"] = _r1(c1, cfg1)  # تُطبَّق أيضاً على من حُرم بالسعي في كل مقرراته (ساعاته كلها راسبة)
        sev = {"إعادة": 1, "فصل": 2}
        if p["r1"] and p["r1"]["decision"] and sev.get(_llabel([c for c in c1 if c["state"] == "blocked"]) or "", 0) >= sev[p["r1"]["label"]]:
            p["r1"] = {**p["r1"], "decision": None, "label": None}  # قرار الغياب أشد أو مساوٍ — لا لافتة مكررة
        if sid in repeaters and ((p["r1"] or {}).get("decision") == "repeat" or (not (p["r1"] or {}).get("decision") and _llabel([c for c in p["cells"] if c]) == "إعادة")):
            _u = sum(c["units"] for c in c1)
            _f = sum(c["units"] for c in c1 if c["state"] != "pass")
            p["r1"] = {"failed_units": round(_f, 2), "units": round(_u, 2), "pct": round(_f * 100 / _u, 1) if _u else 0, "repeat_pct": cfg1["r1_repeat_pct"], "dismiss_pct": cfg1["r1_dismiss_pct"],
                       **(p["r1"] or {}), "decision": "dismiss", "label": "فصل", "second_repeat": True, "reason": "إعادة للمرة الثانية على التوالي"}
        cells = [c for c in p["cells"] if c]
        units = round(sum(c["units"] for c in cells), 2)
        label = _llabel(cells)
        spts = None if label else round(sum(c["weighted"] for c in cells), 2)
        b = base.get(sid)
        prev = {"points": b["points"], "units": b["units"], "source": "excel"} if b else (
            {**{k: round(v, 2) for k, v in sysprev[sid].items()}, "source": "system"} if sid in sysprev else {"points": 0, "units": 0, "source": "none"})
        prev["gpa"] = round(prev["points"] / prev["units"], 2) if prev["units"] else None
        cu = round(prev["units"] + units, 2)
        cpts = round(prev["points"] + spts, 2) if spts is not None else None
        slabel = ((p["r1"] or {}).get("label") or label) if label else None  # الحالة: فصل/إعادة/دور… وإن نجح تظهر درجاته
        rows.append({**p, "sem": {"points": spts, "units": units, "gpa": round(spts / units, 2) if spts is not None and units else None, "label": slabel},
                     "prev": prev, "cum": {"points": cpts, "units": cu, "gpa": round(cpts / cu, 2) if cpts is not None and cu else None, "label": slabel}})
    rows.sort(key=lambda x: x["name"])
    r1c = {k: sum(1 for x in rows if (x.get("r1") or {}).get("decision") == k) for k in R1_AR}
    pend = [c["name"] for i, c in enumerate(courses) if any((x["cells"][i] or {}).get("state") == "pending" for x in rows)]
    zeros = sum(1 for x in rows for c in x["cells"] if c and c.get("zero"))
    allz = [c["name"] for i, c in enumerate(courses) if any((x["cells"][i] or {}).get("zero") for x in rows)
            and not any(r.get("first_exam") is not None for r in sheets[i]["rows"])]
    return {"courses": courses, "rows": rows, "blank_as_zero": bz, "pending_courses": pend, "zero_cells": zeros, "unmarked_zero_courses": allz, "r1_counts": r1c, "r1_rule": {"repeat_pct": cfg1["r1_repeat_pct"], "dismiss_pct": cfg1["r1_dismiss_pct"]}, "excluded": sorted(others.values(), key=lambda x: x["name"]), "excluded_courses": sorted(excl_names), "missing_credits": [c["name"] for c in courses if not c["credits"]]}


def merge_sections(d: dict) -> dict:
    """للعرض والتصدير: شُعب المقرر الواحد (نفس الاسم والساعات) تُدمج في عمود واحد — الطالب في شعبة واحدة فخانته واحدة.
    لا تُدمج المجموعة إن وُجد طالب له خانتان فعليتان فيها (تسجيل مزدوج) حتى لا تختفي درجة."""
    from .rc_level_entry import _norm
    def clash(ix):
        return len(ix) > 1 and any(sum(1 for i in ix if r["cells"][i]) > 1 for r in d["rows"])

    def filled(i):
        return sum(1 for r in d["rows"] if r["cells"][i])

    byname: dict = {}
    for i, c in enumerate(d["courses"]):
        byname.setdefault(_norm(c["name"]), []).append(i)
    cols = []
    for ix in byname.values():
        sub: dict = {}
        for i in ix:
            sub.setdefault(str(d["courses"][i].get("credits")), []).append(i)
        live = [k for k, jx in sub.items() if any(filled(i) for i in jx)]
        if len(live) <= 1 and not clash(ix):  # شعبة بساعات مختلفة لا طلاب لها في هذا الكشف (شعبة قسم آخر/مقرر مشترك) لا تفتح عموداً فارغاً
            cols.append(ix)
            continue
        for jx in sub.values():
            cols += [[i] for i in jx] if clash(jx) else [jx]
    cols = [sorted(ix, key=lambda i: (-filled(i), i)) for ix in cols]  # رأس العمود من الشعبة الأكثر طلاباً
    cols.sort(key=lambda ix: min(ix))
    if len(cols) == len(d["courses"]):
        return d
    courses = [{**d["courses"][ix[0]], "ids": [d["courses"][i]["id"] for i in ix], "sections": len(ix)} for ix in cols]
    rows = [{**r, "cells": [next((r["cells"][i] for i in ix if r["cells"][i]), None) for ix in cols]} for r in d["rows"]]
    return {**d, "courses": courses, "rows": rows, "sheet_count": len(d["courses"]),
            **{k: list(dict.fromkeys(d.get(k) or [])) for k in ("pending_courses", "unmarked_zero_courses", "missing_credits") if isinstance(d.get(k), list)}}


@router.get("/rc/level-sheet")
async def level_sheet(department_id: str, level: int, semester_id: str, round: str = "first", current_user: dict = Depends(get_current_user)):
    _view(current_user)
    return merge_sections(await _level_sheet(get_db(), current_user, department_id, level, semester_id, round))


@router.get("/rc/level-sheet/export")
async def level_sheet_export(department_id: str, level: int, semester_id: str, fmt: str = "xlsx", round: str = "first", student_ids: str = "",
                             current_user: dict = Depends(get_current_user)):
    from services import level_sheet_export as X
    _view(current_user)
    db = get_db()
    d = merge_sections(await _level_sheet(db, current_user, department_id, level, semester_id, round))
    if student_ids:  # تصدير المحدد/المفلتر فقط من الصفحة
        ids = set(student_ids.split(","))
        d = {**d, "rows": [r for r in d["rows"] if r["student_db_id"] in ids]}
    d = {**d, "rows": [{**r, "name": r["name"] + " (معيد)"} if r.get("repeat") else r for r in d["rows"]]}
    dep = await db.departments.find_one({"_id": ObjectId(department_id)}, {"name": 1, "faculty_id": 1}) if ObjectId.is_valid(department_id) else None
    fac = await db.faculties.find_one({"_id": ObjectId(dep["faculty_id"])}, {"name": 1}) if dep and ObjectId.is_valid(str(dep.get("faculty_id") or "")) else None
    sem = await db.semesters.find_one({"_id": ObjectId(semester_id)}, {"name": 1, "academic_year": 1}) if ObjectId.is_valid(semester_id) else None
    title = X.title_of(level, ((dep or {}).get("name") or "").strip(), round)
    sn, yr = ((sem or {}).get("name") or "").strip(), str((sem or {}).get("academic_year") or "").strip()
    sub = " · ".join(x for x in [((fac or {}).get("name") or "").strip(), sn, "" if yr and yr in sn else yr] if x)
    if fmt == "pdf":
        return StreamingResponse(X.to_pdf(d, title, sub), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=rc_level_{round}_round.pdf"})
    return StreamingResponse(X.to_xlsx(d, title, sub), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename=rc_level_{round}_round.xlsx"})


@router.post("/rc/level-sheet/export")
async def level_sheet_export_selected(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    return await level_sheet_export(str(data.get("department_id") or ""), int(data.get("level") or 0), str(data.get("semester_id") or ""), data.get("fmt") or "xlsx",
                                    data.get("round") or "first", ",".join(data.get("student_ids") or []), current_user)


@router.get("/rc/prev-totals/template")
async def prev_totals_template(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    """قالب تعبئة: رقم القيد | اسم الطالب | النقاط السابقة | الوحدات السابقة — بطلاب المستوى وما رُفع لهم سابقاً"""
    import io
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    _need(current_user, "rc_approve", "اعتماد الكشوف")
    db = get_db()
    d = await _level_sheet(db, current_user, department_id, level, semester_id)
    old = {x["student_db_id"]: x async for x in db.rc_prev_totals.find({"semester_id": semester_id, "student_db_id": {"$in": [r["student_db_id"] for r in d["rows"]]}})}
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "التراكمي السابق"
    ws.sheet_view.rightToLeft = True
    box = Border(*(Side(style="thin", color="94a3b8"),) * 4)
    ws.append(["رقم القيد", "اسم الطالب", "مجموع النقاط المرجحة السابق", "مجموع الوحدات السابق"])
    for r in sorted(d["rows"], key=lambda x: x["name"]):
        o = old.get(r["student_db_id"]) or {}
        ws.append([r["reg_no"], r["name"], o.get("points"), o.get("units")])
    for row in ws.iter_rows():
        for c in row:
            c.border, c.alignment = box, Alignment(horizontal="right" if c.column == 2 else "center", vertical="center")
            if c.row == 1:
                c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F766E")
            elif c.column > 2:
                c.fill = PatternFill("solid", fgColor="FFFBEB")
    for col, w in zip("ABCD", (16, 38, 28, 24)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=rc_prev_totals_template.xlsx"})


@router.post("/rc/prev-totals/import")
async def import_prev_totals(file: UploadFile = File(...), department_id: str = Form(...), level: int = Form(...), semester_id: str = Form(...),
                             commit: str = Form("false"), current_user: dict = Depends(get_current_user)):
    """Excel: رقم القيد | مجموع النقاط المرجحة السابق | مجموع الوحدات السابق"""
    from .student_results import _rows, _text
    _need(current_user, "rc_approve", "اعتماد الكشوف")
    db = get_db()
    d = await _level_sheet(db, current_user, department_id, level, semester_id)
    by_reg = {r["reg_no"]: r for r in d["rows"]}
    try:
        rows = _rows(await file.read(), file.filename)
    except Exception:
        raise HTTPException(status_code=400, detail="تعذّرت قراءة الملف — استخدم Excel (xlsx/xls) أو CSV")
    # القالب المنزَّل فيه عمود «اسم الطالب» بعد رقم القيد؛ الملف القديم بثلاثة أعمدة يبقى مقبولاً
    off = 1 if any("اسم" in (_text((list(x) + [None, None])[1]) or "") for x in rows[:5]) else 0
    out = []
    for x in rows:
        x = list(x) + [None, None, None, None]
        reg = _text(x[0])
        if not reg or not any(ch.isdigit() for ch in reg):
            continue
        if off and not _text(x[2]) and not _text(x[3]):
            continue  # سطر لم يُعبَّأ في القالب
        it = {"reg_no": reg, "name": (by_reg.get(reg) or {}).get("name", ""), "points": _text(x[1 + off]), "units": _text(x[2 + off])}
        try:
            pts, un = float(str(x[1 + off]).replace("٫", ".")), float(str(x[2 + off]).replace("٫", "."))
            ok = pts >= 0 and un >= 0
        except (TypeError, ValueError):
            ok = False
        if reg not in by_reg:
            it.update(status="rejected", reason="ليس من طلاب هذا المستوى")
        elif not ok:
            it.update(status="rejected", reason="قيم غير رقمية")
        else:
            it.update(status="ok", student_db_id=by_reg[reg]["student_db_id"], p=pts, u=un)
        out.append(it)
    counts = {k: sum(1 for i in out if i["status"] == k) for k in ("ok", "rejected")}
    if commit.lower() != "true":
        return {"preview": True, "rows": out, "counts": counts}
    now = _now()
    for i in out:
        if i["status"] == "ok":
            await db.rc_prev_totals.update_one({"semester_id": semester_id, "student_db_id": i["student_db_id"]}, {"$set": {
                "points": i["p"], "units": i["u"], "reg_no": i["reg_no"], "department_id": department_id, "level": level,
                "updated_at": now, "updated_by_name": current_user.get("full_name", "")}}, upsert=True)
    await log_activity(current_user, "rc_import_prev_totals", "rc_prev_totals", department_id, f"م{level}", counts)
    return {"counts": counts, "message": f"تم حفظ التراكمي السابق لـ {counts['ok']} طالب"}

"""🔎 أدوات قراءة للمرشد — كل أداة مقيدة بصلاحيات المستخدم الحالي ولا تعدّل أي بيانات"""
import json
import re
from typing import List, Optional

from bson import ObjectId
from fastapi import HTTPException

from models.permissions import UserRole

STAFF_WEB = {"admin", "dean", "department_head", "registrar", "registration_manager", "university_president"}
STAFF_ACADEMIC = {"admin", "dean", "department_head", "registrar", "registration_manager", "teacher", "university_president"}


def _oid(x: str) -> Optional[ObjectId]:
    return ObjectId(x) if x and ObjectId.is_valid(x) else None


def _rx(q: str) -> dict:
    return {"$regex": re.escape((q or "").strip()), "$options": "i"}


def _server():
    import sys
    for name in ("ahgaff_server", "_actual_server", "server", "__main__"):
        m = sys.modules.get(name)
        if m is not None and hasattr(m, "get_user_scope_filter"):
            return m
    raise RuntimeError("server module not found")


async def _scope(user: dict, kind: str) -> dict:
    return await _server().get_user_scope_filter(user, kind)


def _profile_view(p: dict) -> dict:
    return {k: p[k] for k in ("executed_count", "executed_hours", "unexcused_hours", "excused_hours", "pct_unexcused", "pct_total", "attendance_rate",
                              "limit_unexcused", "limit_total", "remaining_unexcused_hours", "status_ar", "exceeded_unexcused", "exceeded_total") if k in p}


async def _visible_course(db, user: dict, course_id: str) -> dict:
    oid = _oid(course_id)
    if not oid:
        raise ValueError("معرّف المقرر غير صالح")
    course = await db.courses.find_one({"_id": oid, **(await _scope(user, "courses"))})
    if not course:
        raise PermissionError("المقرر غير موجود أو خارج نطاق صلاحياتك")
    return course


# ---------------- الأدوات ----------------
async def search_courses(db, user: dict, query: str = "", limit: int = 8) -> dict:
    q = {"is_active": True, **(await _scope(user, "courses"))}
    if query.strip():
        q["$or"] = [{"name": _rx(query)}, {"code": _rx(query)}, {"teacher_name": _rx(query)}]
    if user["role"] in (UserRole.TEACHER, UserRole.STUDENT):
        sem = await db.semesters.find_one({"status": "active"}, {"_id": 1})
        if sem:
            q["semester_id"] = str(sem["_id"])
    rows = await db.courses.find(q, {"name": 1, "code": 1, "level": 1, "section": 1, "teacher_name": 1, "department_id": 1, "groups": 1, "semester_id": 1}).limit(limit).to_list(limit)
    if not rows and "semester_id" in q:
        q.pop("semester_id")
        rows = await db.courses.find(q, {"name": 1, "code": 1, "level": 1, "section": 1, "teacher_name": 1, "department_id": 1, "groups": 1, "semester_id": 1}).sort("_id", -1).limit(limit).to_list(limit)
    sems = {str(s["_id"]): s.get("name", "") for s in await db.semesters.find({}, {"name": 1}).to_list(50)}
    deps = {str(d["_id"]): d.get("name", "") for d in await db.departments.find({"_id": {"$in": [o for o in (_oid(r.get("department_id")) for r in rows) if o]}}, {"name": 1}).to_list(50)}
    return {"count": len(rows), "courses": [{"course_id": str(r["_id"]), "name": r.get("name"), "code": r.get("code"), "level": r.get("level"), "section": r.get("section"),
                                              "teacher": r.get("teacher_name"), "department": deps.get(str(r.get("department_id")), ""), "semester": sems.get(str(r.get("semester_id")), ""),
                                              "groups": [{"key": g.get("key"), "name": g.get("name"), "leader": g.get("teacher_name")} for g in (r.get("groups") or [])]} for r in rows]}


async def course_absence_stats(db, user: dict, course_id: str, group: Optional[str] = None, top: int = 10) -> dict:
    from services.absence_engine import course_profiles, course_limits
    from .course_groups_tools import teacher_group_keys
    course = await _visible_course(db, user, course_id)
    keys = await teacher_group_keys(db, course, user)
    if group and keys is not None and group not in keys:
        raise PermissionError("هذه المجموعة ليست ضمن مجموعاتك")
    enr_q = {"course_id": course_id}
    if group:
        enr_q["group"] = group
    elif keys is not None:
        enr_q["group"] = {"$in": keys}
    enrolls = await db.enrollments.find(enr_q, {"student_id": 1, "group": 1}).to_list(2000)
    sids = [e["student_id"] for e in enrolls if e.get("student_id")]
    limits = await course_limits(db, course)
    profiles = await course_profiles(db, course, sids, limits) if sids else {}
    students = {str(s["_id"]): s for s in await db.students.find({"_id": {"$in": [o for o in (_oid(s) for s in sids) if o]}}, {"full_name": 1, "name": 1, "student_id": 1}).to_list(2000)}
    by_status: dict = {}
    for p in profiles.values():
        by_status[p["status_ar"].split(" ·")[0]] = by_status.get(p["status_ar"].split(" ·")[0], 0) + 1
    ranked = sorted(profiles.items(), key=lambda kv: -max(kv[1]["pct_unexcused"] / (limits["unexcused_limit"] or 1), kv[1]["pct_total"] / (limits["total_limit"] or 1)))
    executed = await db.lectures.count_documents({"course_id": course_id, "status": "completed", **({"group": group} if group else {})})
    at_risk = [{"name": (students.get(sid) or {}).get("full_name") or (students.get(sid) or {}).get("name"), "student_number": (students.get(sid) or {}).get("student_id"),
                **_profile_view(p)} for sid, p in ranked[:top] if p["status"] in ("candidate", "danger", "warning")]
    return {"course": {"name": course.get("name"), "code": course.get("code"), "teacher": course.get("teacher_name"), "level": course.get("level")},
            "scope": f"المجموعة {group}" if group else (f"مجموعاتك {', '.join(keys)}" if keys else "كل طلاب المقرر"),
            "students_count": len(sids), "executed_lectures": executed, "limits": limits, "students_by_status": by_status,
            "at_risk_students": at_risk, "note": "النسب من ساعات المحاضرات المنفَّذة فقط؛ الحرمان قرار مجلس الكلية."}


async def search_students(db, user: dict, query: str, limit: int = 8) -> dict:
    if user["role"] == UserRole.STUDENT:
        raise PermissionError("البحث عن طلاب آخرين غير متاح للطالب")
    q = {**(await _scope(user, "students"))}
    if user["role"] == UserRole.TEACHER:
        cids = [str(c["_id"]) for c in await db.courses.find({**(await _scope(user, "courses"))}, {"_id": 1}).to_list(500)]
        sids = {e["student_id"] for e in await db.enrollments.find({"course_id": {"$in": cids}}, {"student_id": 1}).to_list(20000)}
        q["_id"] = {"$in": [o for o in (_oid(s) for s in sids) if o]}
    q["$or"] = [{"full_name": _rx(query)}, {"name": _rx(query)}, {"student_id": _rx(query)}]
    rows = await db.students.find(q, {"full_name": 1, "name": 1, "student_id": 1, "level": 1, "section": 1, "department_id": 1, "status": 1, "is_active": 1}).limit(limit).to_list(limit)
    deps = {str(d["_id"]): d.get("name", "") for d in await db.departments.find({"_id": {"$in": [o for o in (_oid(r.get("department_id")) for r in rows) if o]}}, {"name": 1}).to_list(50)}
    return {"count": len(rows), "students": [{"student_db_id": str(r["_id"]), "name": r.get("full_name") or r.get("name"), "student_number": r.get("student_id"), "level": r.get("level"),
                                               "section": r.get("section"), "department": deps.get(str(r.get("department_id")), ""), "status": r.get("status")} for r in rows]}


async def student_absence_summary(db, user: dict, student_db_id: str) -> dict:
    from services.absence_engine import student_profile
    from .course_groups_tools import teacher_group_keys
    if user["role"] == UserRole.STUDENT:
        return await my_absence_summary(db, user)
    oid = _oid(student_db_id)
    if not oid:
        found = await db.students.find_one({"student_id": student_db_id.strip()}, {"_id": 1})
        oid = found["_id"] if found else None
    if not oid:
        raise ValueError("الطالب غير موجود")
    st = await db.students.find_one({"_id": oid, **(await _scope(user, "students"))})
    if not st:
        raise PermissionError("الطالب خارج نطاق صلاحياتك")
    sid = str(oid)
    cids = [e["course_id"] for e in await db.enrollments.find({"student_id": sid}, {"course_id": 1}).to_list(200)]
    courses = await db.courses.find({"_id": {"$in": [o for o in (_oid(c) for c in cids) if o]}, "is_active": True, **(await _scope(user, "courses"))}).to_list(200)
    items = []
    for c in courses:
        try:
            keys = await teacher_group_keys(db, c, user)
        except HTTPException:
            continue
        if keys is not None:
            en = await db.enrollments.find_one({"course_id": str(c["_id"]), "student_id": sid}, {"group": 1})
            if not en or en.get("group") not in keys:
                continue
        p = await student_profile(db, sid, c)
        items.append({"course": c.get("name"), "code": c.get("code"), "teacher": c.get("teacher_name"), **_profile_view(p)})
    items.sort(key=lambda x: -max(x.get("pct_unexcused", 0) / (x.get("limit_unexcused") or 1), x.get("pct_total", 0) / (x.get("limit_total") or 1)))
    return {"student": {"name": st.get("full_name") or st.get("name"), "student_number": st.get("student_id"), "level": st.get("level"), "section": st.get("section"), "status": st.get("status")},
            "courses_count": len(items), "courses": items, "note": "تظهر فقط المقررات ضمن نطاق صلاحياتك"}


async def my_absence_summary(db, user: dict) -> dict:
    data = await _server().my_absence_profile(user)
    return {"student_number": data["student_id"], "rule": data["rule"], "courses": [{"course": c["course_name"], "code": c.get("course_code"), "teacher": c.get("teacher_name"), **_profile_view(c)} for c in data["courses"]]}


async def my_leaves(db, user: dict) -> dict:
    from .hr_leaves import my_leaves as _my
    data = await _my(None, user)
    reqs = [{"type": r.get("type_name") or r.get("leave_type_name") or r.get("type"), "from": r.get("start_date"), "to": r.get("end_date"), "days": r.get("working_days") or r.get("days"), "status": r.get("status_ar") or r.get("status")} for r in (data.get("requests") or [])[:10]]
    return {"profile": data.get("profile"), "balance": data.get("balance"), "recent_requests": reqs, "team_pending_count": len(data.get("team_pending") or [])}


async def my_courses_today(db, user: dict) -> dict:
    from datetime import datetime, timedelta, timezone
    today = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%d")
    q = {"date": today, "status": {"$ne": "cancelled"}}
    if user["role"] == UserRole.STUDENT:
        st = await db.students.find_one({"user_id": user["id"]}) or await db.students.find_one({"student_id": user.get("username")})
        if not st:
            raise ValueError("لا يوجد سجل طالب")
        cids = [e["course_id"] for e in await db.enrollments.find({"student_id": str(st["_id"])}, {"course_id": 1}).to_list(100)]
        q["course_id"] = {"$in": cids}
    else:
        cids = [str(c["_id"]) for c in await db.courses.find({**(await _scope(user, "courses")), "is_active": True}, {"_id": 1}).to_list(1000)]
        q["course_id"] = {"$in": cids}
    lecs = await db.lectures.find(q, {"course_id": 1, "start_time": 1, "end_time": 1, "room": 1, "status": 1, "group_name": 1}).sort("start_time", 1).limit(40).to_list(40)
    names = {str(c["_id"]): c.get("name") for c in await db.courses.find({"_id": {"$in": [o for o in (_oid(l["course_id"]) for l in lecs) if o]}}, {"name": 1}).to_list(100)}
    return {"date": today, "count": len(lecs), "lectures": [{"course": names.get(l["course_id"]), "time": f"{l.get('start_time')}–{l.get('end_time')}", "room": l.get("room"), "status": l.get("status"), "group": l.get("group_name")} for l in lecs]}


async def pending_student_excuses(db, user: dict) -> dict:
    from .student_excuses import list_excuses
    data = await list_excuses(status="pending", current_user=user)
    items = data.get("items") or []
    return {"pending_count": len(items), "pending_by_route": data.get("pending_by_route"),
            "sample": [{"student": i.get("student_name"), "type": i.get("excuse_type") or i.get("type"), "route": i.get("route"), "from": i.get("from_date") or i.get("start_date"), "to": i.get("to_date") or i.get("end_date")} for i in items[:8]]}


async def student_overview(db, user: dict, student_db_id: str) -> dict:
    """بيان الطالب: بياناته الأساسية ومقرراته ورابط صفحته"""
    oid = _oid(student_db_id)
    q = {"_id": oid} if oid else {"$or": [{"student_id": student_db_id.strip()}, {"reference_number": student_db_id.strip()}]}
    st = await db.students.find_one({**q, **(await _scope(user, "students"))})
    if not st:
        raise PermissionError("الطالب غير موجود أو خارج نطاق صلاحياتك")
    dep = await db.departments.find_one({"_id": _oid(st.get("department_id"))}, {"name": 1, "faculty_id": 1}) if _oid(st.get("department_id")) else None
    fac = await db.faculties.find_one({"_id": _oid((dep or {}).get("faculty_id") or st.get("faculty_id"))}, {"name": 1}) if _oid((dep or {}).get("faculty_id") or st.get("faculty_id")) else None
    cids = [e["course_id"] for e in await db.enrollments.find({"student_id": str(st["_id"])}, {"course_id": 1}).to_list(200)]
    sem = await db.semesters.find_one({"status": "active"}, {"_id": 1})
    cq = {"_id": {"$in": [o for o in (_oid(c) for c in cids) if o]}, "is_active": True, **({"semester_id": str(sem["_id"])} if sem else {})}
    courses = await db.courses.find(cq, {"name": 1, "code": 1, "teacher_name": 1, "section": 1}).limit(40).to_list(40)
    return {"student": {"name": st.get("full_name") or st.get("name"), "student_number": st.get("student_id"), "reference_number": st.get("reference_number"),
                        "faculty": (fac or {}).get("name"), "department": (dep or {}).get("name"), "level": st.get("level"), "section": st.get("section"),
                        "status": STUDENT_STATUS.get(st.get("status") or "active", st.get("status")), "nationality": st.get("nationality"), "phone": st.get("phone"),
                        "has_account": bool(st.get("user_id"))},
            "current_courses": [{"course_id": str(c["_id"]), "name": c.get("name"), "code": c.get("code"), "teacher": c.get("teacher_name"), "section": c.get("section")} for c in courses],
            "open_path": f"/student-details?studentId={st['_id']}", "open_label": f"بيان الطالب {st.get('full_name') or ''}".strip()}


async def search_teachers(db, user: dict, query: str = "", limit: int = 8) -> dict:
    q = {**(await _scope(user, "teachers"))}
    if query.strip():
        q["$or"] = [{"full_name": _rx(query)}, {"teacher_id": _rx(query)}, {"employee_number": _rx(query)}]
    rows = await db.teachers.find(q, {"full_name": 1, "teacher_id": 1, "academic_title": 1, "department_id": 1, "is_active": 1}).limit(limit).to_list(limit)
    deps = {str(d["_id"]): d.get("name", "") for d in await db.departments.find({"_id": {"$in": [o for o in (_oid(r.get("department_id")) for r in rows) if o]}}, {"name": 1}).to_list(50)}
    return {"count": len(rows), "teachers": [{"teacher_db_id": str(r["_id"]), "name": r.get("full_name"), "teacher_number": r.get("teacher_id"), "title": r.get("academic_title"),
                                               "department": deps.get(str(r.get("department_id")), ""), "active": r.get("is_active", True)} for r in rows]}


async def teacher_overview(db, user: dict, teacher_db_id: str) -> dict:
    """بيان المدرس: بياناته ومقرراته في الفصل الحالي ومحاضراته القادمة ورابط صفحته"""
    oid = _oid(teacher_db_id)
    q = {"_id": oid} if oid else {"teacher_id": teacher_db_id.strip()}
    tc = await db.teachers.find_one({**q, **(await _scope(user, "teachers"))})
    if not tc:
        raise PermissionError("المدرس غير موجود أو خارج نطاق صلاحياتك")
    tid = str(tc["_id"])
    dep = await db.departments.find_one({"_id": _oid(tc.get("department_id"))}, {"name": 1}) if _oid(tc.get("department_id")) else None
    sem = await db.semesters.find_one({"status": "active"}, {"_id": 1, "name": 1})
    courses = await db.courses.find({"teacher_id": tid, "is_active": True, **({"semester_id": str(sem["_id"])} if sem else {})}, {"name": 1, "code": 1, "level": 1, "section": 1}).limit(40).to_list(40)
    today = _today()
    lecs = await db.lectures.find({"teacher_id": tid, "date": {"$gte": today}, "status": {"$ne": "cancelled"}}, LEC_FIELDS).sort([("date", 1), ("start_time", 1)]).limit(8).to_list(8)
    return {"teacher": {"name": tc.get("full_name"), "teacher_number": tc.get("teacher_id"), "title": tc.get("academic_title"), "department": (dep or {}).get("name"),
                        "weekly_hours": tc.get("weekly_hours"), "phone": tc.get("phone"), "active": tc.get("is_active", True), "has_account": bool(tc.get("user_id"))},
            "semester": (sem or {}).get("name"),
            "courses": [{"course_id": str(c["_id"]), "name": c.get("name"), "code": c.get("code"), "level": c.get("level"), "section": c.get("section")} for c in courses],
            "upcoming_lectures": [_lec(x) for x in lecs],
            "open_path": f"/teacher-courses?teacherId={tid}", "open_label": f"مقررات المدرس {tc.get('full_name') or ''}".strip()}


async def find_lectures(db, user: dict, course_id: str = "", teacher_db_id: str = "", date: str = "", date_to: str = "") -> dict:
    """محاضرات مقرر أو مدرس في يوم أو فترة — ضمن مقررات نطاق المستخدم"""
    if not course_id and not teacher_db_id and not date:
        raise ValueError("حدد مقرراً أو مدرساً أو تاريخاً")
    q: dict = {}
    if course_id:
        await _visible_course(db, user, course_id)
        q["course_id"] = course_id
    else:
        cq = {**(await _scope(user, "courses"))}
        if teacher_db_id:
            if not await db.teachers.find_one({"_id": _oid(teacher_db_id), **(await _scope(user, "teachers"))}, {"_id": 1}):
                raise PermissionError("المدرس غير موجود أو خارج نطاق صلاحياتك")
            q["teacher_id"] = teacher_db_id
        if cq:
            q["course_id"] = {"$in": [str(c["_id"]) for c in await db.courses.find(cq, {"_id": 1}).to_list(3000)]}
    d1 = (date or _today())[:10]
    q["date"] = {"$gte": d1, "$lte": (date_to or d1)[:10]} if (date or date_to or not (course_id or teacher_db_id)) else {"$gte": d1}
    lecs = await db.lectures.find(q, LEC_FIELDS).sort([("date", 1), ("start_time", 1)]).limit(40).to_list(40)
    out = {"count": len(lecs), "lectures": [_lec(x) for x in lecs], "note": "يُعرض حتى 40 محاضرة"}
    if course_id:
        out.update({"open_path": f"/course-lectures?courseId={course_id}", "open_label": "محاضرات المقرر"})
    return out


STUDENT_STATUS = {"active": "مستمر", "repeat": "إعادة", "expelled": "مفصول", "frozen": "مجمَّد", "graduated": "متخرج"}
LEC_STATUS = {"scheduled": "مجدولة", "completed": "منفَّذة", "cancelled": "ملغاة", "absent": "غياب المدرس", "absent_excused": "غياب المدرس بعذر"}
LEC_FIELDS = {"course_id": 1, "course_name": 1, "teacher_name": 1, "date": 1, "start_time": 1, "end_time": 1, "room": 1, "status": 1, "group_name": 1}


def _today() -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%d")


def _lec(x: dict) -> dict:
    return {"course": x.get("course_name"), "course_id": x.get("course_id"), "teacher": x.get("teacher_name"), "date": x.get("date"), "time": f"{x.get('start_time')}–{x.get('end_time')}",
            "room": x.get("room"), "group": x.get("group_name"), "status": LEC_STATUS.get(x.get("status"), x.get("status"))}


P_STU, P_TCH, P_CRS = ("view_students", "manage_students"), ("view_teachers", "manage_teachers"), ("view_courses", "manage_courses", "view_lectures", "manage_lectures")

P_RC = ("rc_view", "rc_approve", "rc_manage_settings", "rc_enter_coursework", "rc_enter_exams")


async def _dep_id(db, department: str) -> str:
    if _oid(department):
        return department
    d = await db.departments.find_one({"name": _rx(department)}, {"_id": 1}) if department else None
    if not d:
        raise ValueError("لم أجد القسم — اذكر اسمه كما في النظام أو افتح صفحة المستوى في مركز النتائج")
    return str(d["_id"])


async def _sem_id(db, semester_id: str) -> str:
    if semester_id:
        return semester_id
    from ._active_semester import get_active_semester
    return (await get_active_semester(db) or {}).get("id", "")


async def rc_level_check(db, user: dict, department: str = "", level: int = 0, semester_id: str = "") -> dict:
    from .rc_diagnose import level_check
    if not level:
        raise ValueError("حدّد المستوى")
    res = await level_check(db, user, await _dep_id(db, department), int(level), await _sem_id(db, semester_id))
    for f in res["findings"]:
        f["items"] = f["items"][:12]
    return res


async def rc_student_why(db, user: dict, student: str, semester_id: str = "") -> dict:
    from .results_center import student_lookup
    sid = student
    if not _oid(student):
        m = (await student_lookup(q=student, student_db_id="", semester_id="", current_user=user))["matches"]
        if len(m) != 1:
            return {"matches": m, "note": "حدّد طالباً واحداً من النتائج ثم أعد الاستعلام بمعرّفه" if m else "لا يوجد طالب بهذا الاسم أو الرقم ضمن نطاقك"}
        sid = m[0]["id"]
    return await student_lookup(q="", student_db_id=sid, semester_id=semester_id, current_user=user)


async def academic_check(db, user: dict, area: str = "all", department: str = "", faculty_id: str = "", semester_id: str = "") -> dict:
    from .academic_diagnose import diagnose
    dep = await _dep_id(db, department) if department else ""
    res = await diagnose(db, user, area or "all", dep, "" if dep else faculty_id, semester_id)
    cap = 10 if len(res["areas"]) == 1 else 4
    for a in res["areas"]:
        for f in a["findings"]:
            f["items"] = f["items"][:cap]
            f.pop("nav", None)
    return res


async def change_impact(db, user: dict, kind: str, target: str, semester_id: str = "") -> dict:
    from .academic_diagnose import impact
    return await impact(db, user, kind, target, semester_id)


P_DIAG = ("view_schedule", "manage_schedule", "view_lectures", "manage_lectures", "view_teaching_load", "manage_teaching_load", "view_students", "manage_students", "view_courses", "manage_courses")

TOOLS = {
    "academic_check": {"fn": academic_check, "roles": set(), "perms": P_DIAG, "desc": "فحص آلي بقواعد ثابتة لمشكلات الفصل الحالي، وكل ملاحظة معها السبب (why) والإجراء (fix) والأدلة. المجالات area: schedule (الجدول الأسبوعي: تعارض مدرس/قاعة/شعبة، خانات لا تطابق المقرر أو الإسناد، مقررات غير مدرجة، ساعات لا تطابق الخطة، خانات بلا مدرس، مقرر من فصل آخر) · lectures (الجدول اليومي والمحاضرات: لم تُولَّد، مكررة، مدرسها غير المسند فلا يراها في جدوله، تعارض يومي، لا تطابق الجدول الأسبوعي بعد تعديله، فائتة لم تُحضَّر) · workload (نصاب المدرسين: مقرر بلا مدرس، بلا سجل عبء، عبء على مدرس خطأ أو مكرر، ساعات العبء ≠ الجدول، دون/فوق النصاب) · students (طلاب غير مستمرين مسجّلون، مستمرون بلا مقررات، في مقرر قسم/مستوى/شعبة أخرى، ينقصهم مقررات، تسجيل مزدوج) · structure (مقرر مكرر، ساعات مختلفة بين الشعب، شعبة بلا طلاب أو طلاب بلا مقررات، مجموعات بلا طلاب/مدرس/خانة، مقرر مشترك بلا طلاب أو غير متطابق) · all. استخدمها لأي سؤال «لماذا لا يظهر/مكرر/متعارض/ناقص» أو «ما الناقص لإكمال الجدول». حدّد department (اسم أو معرّف) أو faculty_id لتضييق النطاق.",
                       "params": {"area": {"type": "string", "enum": ["all", "schedule", "lectures", "workload", "students", "structure"]}, "department": {"type": "string", "description": "اسم القسم أو department_id (اختياري)"},
                                  "faculty_id": {"type": "string"}, "semester_id": {"type": "string"}}, "required": ["area"]},
    "change_impact": {"fn": change_impact, "roles": set(), "perms": P_DIAG, "desc": "أثر تعديل مقرر أو مدرس أو طالب قبل تنفيذه: ما يرتبط به (خانات، محاضرات قادمة ومنفَّذة، طلاب، درجات، عبء)، ولكل إجراء محتمل (تغيير المدرس/المستوى/الشعبة/الساعات، حذف، مشاركة، تعطيل مدرس، تغيير حالة طالب أو نقله) ما يحدّثه النظام تلقائياً (auto) وما يبقى على المستخدم إكماله (todo). استخدمها لأسئلة «ماذا يترتب لو غيّرت/حذفت/نقلت…» و«ما الذي ينقص بعد التعديل».",
                      "params": {"kind": {"type": "string", "enum": ["course", "teacher", "student"]}, "target": {"type": "string", "description": "الاسم أو الرقم/الرمز أو المعرّف"}, "semester_id": {"type": "string"}}, "required": ["kind", "target"]},
    "rc_level_check": {"fn": rc_level_check, "roles": set(), "perms": P_RC, "desc": "فحص سلامة بيانات مستوى في مركز النتائج بقواعد ثابتة: تسجيل مزدوج في شعبتين، ساعات مختلفة بين شعب المقرر، مقررات بلا ساعات، درجات فوق السقف، سعي صفر، غير مؤهلين بسبب السعي، طلاب «إعادة» خارج الكشوف، طلاب من قسم آخر. كل ملاحظة معها السبب (why) والإجراء (fix) والأمثلة. استخدمها عند أي سؤال «لماذا المقرر مكرر/عمودان، لماذا الأعداد غريبة، أين الخطأ في الملخص». خذ department و level و semester_id من معرّفات الصفحة الحالية إن وُجدت.",
                       "params": {"department": {"type": "string", "description": "معرّف القسم department_id أو اسمه"}, "level": {"type": "integer"}, "semester_id": {"type": "string", "description": "اختياري — الافتراضي الفصل الحالي"}}, "required": ["department", "level"]},
    "rc_student_why": {"fn": rc_student_why, "roles": set(), "perms": P_RC, "desc": "وضع طالب في كل مقرراته بمركز النتائج مع سبب كل حالة: السعي والأدوار، نسبة الغياب وقرارها، هل هو مؤهل للدور الأول ولماذا (reasons)، والحدود المطبقة عليه (rule: سقف السعي، أدنى سعي، سقف الامتحان). استخدمها لأسئلة «لماذا الطالب غير مؤهل/راسب/دور ثانٍ/فصل». يقبل رقم القيد أو الاسم أو student_db_id.",
                       "params": {"student": {"type": "string"}, "semester_id": {"type": "string", "description": "اختياري — الافتراضي الفصل الحالي"}}, "required": ["student"]},
    "search_courses": {"fn": search_courses, "roles": STAFF_ACADEMIC, "perms": P_CRS, "desc": "البحث عن مقرر بالاسم أو الرمز أو اسم الأستاذ ضمن نطاق صلاحيات المستخدم (يعيد course_id والمجموعات).",
                       "params": {"query": {"type": "string", "description": "جزء من اسم المقرر أو رمزه أو اسم الأستاذ (قد يكون فارغاً لعرض أول المقررات)"}}},
    "course_absence_stats": {"fn": course_absence_stats, "roles": STAFF_ACADEMIC, "perms": P_CRS, "desc": "إحصائيات غياب مقرر وفق اللائحة: عدد المحاضرات المنفذة، توزيع الطلاب حسب الحالة، والطلاب المعرّضون للإنذار/الحرمان. استخدم search_courses أولاً للحصول على course_id.",
                             "params": {"course_id": {"type": "string"}, "group": {"type": "string", "description": "رمز المجموعة (اختياري)"}}, "required": ["course_id"]},
    "search_students": {"fn": search_students, "roles": STAFF_ACADEMIC, "perms": P_STU, "desc": "البحث عن طالب بالاسم أو رقم القيد ضمن نطاق صلاحيات المستخدم.",
                        "params": {"query": {"type": "string"}}, "required": ["query"]},
    "student_absence_summary": {"fn": student_absence_summary, "roles": STAFF_ACADEMIC, "perms": P_STU, "desc": "نسب غياب طالب في كل مقرراته (ضمن نطاق المستخدم) وفق اللائحة. يقبل student_db_id من نتائج البحث أو رقم القيد.",
                                "params": {"student_db_id": {"type": "string"}}, "required": ["student_db_id"]},
    "student_overview": {"fn": student_overview, "roles": STAFF_WEB, "perms": P_STU, "desc": "بيان طالب: كليته وقسمه ومستواه وحالته ومقرراته الحالية ورابط فتح صفحته. يقبل student_db_id من نتائج البحث أو رقم القيد.",
                         "params": {"student_db_id": {"type": "string"}}, "required": ["student_db_id"]},
    "search_teachers": {"fn": search_teachers, "roles": STAFF_WEB, "perms": P_TCH, "desc": "البحث عن مدرس بالاسم أو رقمه ضمن نطاق صلاحيات المستخدم (يعيد teacher_db_id).",
                        "params": {"query": {"type": "string"}}, "required": ["query"]},
    "teacher_overview": {"fn": teacher_overview, "roles": STAFF_WEB, "perms": P_TCH, "desc": "بيان مدرس: قسمه ولقبه ومقرراته في الفصل الحالي ومحاضراته القادمة ورابط فتح صفحته. استخدم search_teachers أولاً.",
                         "params": {"teacher_db_id": {"type": "string"}}, "required": ["teacher_db_id"]},
    "find_lectures": {"fn": find_lectures, "roles": STAFF_WEB, "perms": P_CRS, "desc": "محاضرات مقرر أو مدرس في يوم أو فترة (التاريخ بصيغة YYYY-MM-DD؛ بلا تاريخ: القادمة للمقرر أو المدرس، ومحاضرات اليوم إن لم يُحدَّد أيٌّ منهما). يعيد الوقت والقاعة والحالة ورابط محاضرات المقرر.",
                      "params": {"course_id": {"type": "string"}, "teacher_db_id": {"type": "string"}, "date": {"type": "string"}, "date_to": {"type": "string"}}},
    "my_absence_summary": {"fn": my_absence_summary, "roles": {"student"}, "desc": "نسب غياب الطالب الحالي في كل مقرراته وما تبقى له قبل الإنذار/الحرمان.", "params": {}},
    "my_leaves": {"fn": my_leaves, "roles": None, "desc": "رصيد إجازات الموظف/الأستاذ الحالي وطلباته الأخيرة وعدد طلبات فريقه المعلّقة.", "params": {}},
    "my_courses_today": {"fn": my_courses_today, "roles": None, "desc": "محاضرات اليوم للمستخدم الحالي (مقرراته أو مقررات نطاقه).", "params": {}},
    "pending_student_excuses": {"fn": pending_student_excuses, "roles": {"admin", "dean", "registrar", "registration_manager", "department_head"}, "desc": "عدد طلبات أعذار غياب الطلاب المعلّقة التي تنتظر المراجعة ضمن صلاحيات المستخدم.", "params": {}},
}


def _tool_ok(user: dict, t: dict) -> bool:
    """متاحة للدور، أو لمن يملك إحدى صلاحياتها (الأدوار المخصصة) — والنطاق يُفرض داخل الأداة دائماً"""
    from .deps import has_permission
    return t["roles"] is None or user["role"] == UserRole.ADMIN or user["role"] in t["roles"] or any(has_permission(user, p) for p in t.get("perms") or ())


def tools_for(user: dict) -> List[dict]:
    out = []
    for name, t in TOOLS.items():
        if not _tool_ok(user, t):
            continue
        if name == "my_absence_summary" and user["role"] != UserRole.STUDENT:
            continue
        out.append({"type": "function", "function": {"name": name, "description": t["desc"],
                                                      "parameters": {"type": "object", "properties": t["params"], "required": t.get("required", [])}}})
    return out


TOOL_LABELS = {"academic_check": "يفحص بيانات الجدول والمحاضرات والنصاب والطلاب", "change_impact": "يحسب أثر التغيير", "rc_level_check": "يفحص بيانات المستوى في مركز النتائج", "rc_student_why": "يقرأ وضع الطالب في مركز النتائج", "search_courses": "يبحث عن المقرر", "course_absence_stats": "يقرأ إحصائيات غياب المقرر", "search_students": "يبحث عن الطالب", "student_absence_summary": "يقرأ نسب غياب الطالب",
               "my_absence_summary": "يقرأ نسب غيابك", "my_leaves": "يقرأ رصيد إجازاتك", "my_courses_today": "يقرأ محاضرات اليوم", "pending_student_excuses": "يعدّ الأعذار المعلّقة",
               "student_overview": "يقرأ بيان الطالب", "search_teachers": "يبحث عن المدرس", "teacher_overview": "يقرأ بيان المدرس", "find_lectures": "يبحث عن المحاضرات"}


async def run_tool(db, user: dict, name: str, args: dict) -> str:
    t = TOOLS.get(name)
    if not t or not _tool_ok(user, t):
        return json.dumps({"error": "الأداة غير متاحة لدورك"}, ensure_ascii=False)
    try:
        allowed = set(t["params"].keys())
        res = await t["fn"](db, user, **{k: v for k, v in (args or {}).items() if k in allowed})
        return json.dumps(res, ensure_ascii=False, default=str)[:12000]
    except (PermissionError, ValueError) as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)
    except HTTPException as e:
        return json.dumps({"error": str(e.detail)}, ensure_ascii=False)
    except Exception as e:
        import logging
        logging.exception(f"assistant tool {name} failed: {e}")
        return json.dumps({"error": f"تعذر تنفيذ الأداة: {type(e).__name__}: {str(e)[:120]}"}, ensure_ascii=False)

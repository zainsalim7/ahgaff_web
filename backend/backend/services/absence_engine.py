"""📐 محرّك احتساب غياب الطلاب — المصدر الوحيد للحقيقة (لائحة الكلية).

القاعدة:
- المقام = ساعات المحاضرات المنفَّذة فعلاً (status=completed) حتى تاريخه — لا المجدولة ولا الملغاة ولا غياب الأستاذ.
- العدّ بالساعات (كل محاضرة بمدتها الفعلية).
- غياب بلا عذر > 10.9%  أو  بعذر > 15.9%  أو  الإجمالي (بعذر + بلا عذر) يبلغ 25.9% ⇒ مرشَّح للحرمان (قرار مجلس الكلية). الحدود من إعدادات الكلية.
- الحدّان الفرديان: أكبر من · الإجمالي: يبلغ أو يتجاوز. لا حالة «متأخر» (تُعامل حضوراً). السجل المفقود في محاضرة منفَّذة = غياب بلا عذر (إلا إن سبقت المحاضرة تاريخ تسجيل الطالب).
- قبل تنفيذ MIN_EXECUTED محاضرات تُعرض النسب بعلامة «مؤشر مبكر».
- المحصلة النهائية (لائحة الجامعة): دور أول · دور ثانٍ (تجاوز حد بلا عذر/بعذر/الإجمالي = دور ثانٍ) · إعادة (تجاوز حد الإعادة) · فصل (تجاوز حد الفصل).
"""
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from bson import ObjectId

DEFAULT_UNEXCUSED_LIMIT = 10.9
DEFAULT_EXCUSED_LIMIT = 15.9
DEFAULT_TOTAL_LIMIT = 25.9
DEFAULT_REPEAT_LIMIT = 50.9
DEFAULT_DISMISS_LIMIT = 75.0
MIN_EXECUTED = 4

STATUS_AR = {
    "excellent": "ممتاز", "good": "جيد", "warning": "إنذار", "danger": "خطر الحرمان",
    "candidate": "تجاوز الحد — مرشَّح للحرمان (بانتظار مجلس الكلية)", "deprived": "محروم بقرار المجلس", "exempted": "مستثنى بقرار المجلس",
}


def lecture_hours(lec: dict) -> float:
    if lec.get("credited_minutes"):
        return round(float(lec["credited_minutes"]) / 60, 2)
    try:
        s = datetime.strptime(lec.get("start_time", "00:00"), "%H:%M")
        e = datetime.strptime(lec.get("end_time", "00:00"), "%H:%M")
        return round(((e - s).seconds / 3600) or 1.0, 2)
    except Exception:
        return 1.0


async def faculty_limits(db, faculty_id: Optional[str]) -> dict:
    fac = await db.faculties.find_one({"_id": ObjectId(faculty_id)}, {"max_absence_percent": 1, "max_unexcused_percent": 1, "max_excused_percent": 1, "repeat_absence_percent": 1, "dismiss_absence_percent": 1}) if faculty_id and ObjectId.is_valid(faculty_id) else None
    fac = fac or {}
    return {"unexcused_limit": float(fac.get("max_unexcused_percent") or DEFAULT_UNEXCUSED_LIMIT),
            "excused_limit": float(fac.get("max_excused_percent") or DEFAULT_EXCUSED_LIMIT),
            "total_limit": float(fac.get("max_absence_percent") or DEFAULT_TOTAL_LIMIT),
            "repeat_limit": float(fac.get("repeat_absence_percent") or DEFAULT_REPEAT_LIMIT),
            "dismiss_limit": float(fac.get("dismiss_absence_percent") or DEFAULT_DISMISS_LIMIT), "min_executed": MIN_EXECUTED}


async def course_limits(db, course: dict) -> dict:
    fid = course.get("faculty_id")
    if not fid and course.get("department_id") and ObjectId.is_valid(course["department_id"]):
        dep = await db.departments.find_one({"_id": ObjectId(course["department_id"])}, {"faculty_id": 1})
        fid = (dep or {}).get("faculty_id")
    return await faculty_limits(db, fid)


def classify(unexcused_h: float, excused_h: float, executed_h: float, executed_count: int, limits: dict) -> dict:
    lu, lt = limits["unexcused_limit"], limits["total_limit"]
    le = limits.get("excused_limit", DEFAULT_EXCUSED_LIMIT)
    pct_u = round(unexcused_h / executed_h * 100, 2) if executed_h > 0 else 0.0
    pct_e = round(excused_h / executed_h * 100, 2) if executed_h > 0 else 0.0
    pct_t = round((unexcused_h + excused_h) / executed_h * 100, 2) if executed_h > 0 else 0.0
    ex_u, ex_e, ex_t = pct_u > lu, pct_e > le, pct_t >= lt
    severity = max(pct_u / lu if lu else 0, pct_e / le if le else 0, pct_t / lt if lt else 0)
    if executed_h <= 0:
        status = "excellent"
    elif ex_u or ex_e or ex_t:
        status = "candidate"
    elif severity >= 0.8:
        status = "danger"
    elif severity >= 0.6:
        status = "warning"
    elif severity >= 0.3:
        status = "good"
    else:
        status = "excellent"
    return {
        "executed_count": executed_count, "executed_hours": round(executed_h, 2),
        "unexcused_hours": round(unexcused_h, 2), "excused_hours": round(excused_h, 2), "absent_hours": round(unexcused_h + excused_h, 2),
        "present_hours": round(max(0.0, executed_h - unexcused_h - excused_h), 2),
        "pct_unexcused": pct_u, "pct_excused": pct_e, "pct_total": pct_t, "limit_excused": le, "exceeded_excused": ex_e, "attendance_rate": round(100 - pct_t, 2) if executed_h > 0 else 100.0,
        "limit_unexcused": lu, "limit_total": lt,
        "remaining_unexcused_hours": round(max(0.0, executed_h * lu / 100 - unexcused_h), 2),
        "remaining_total_hours": round(max(0.0, executed_h * lt / 100 - unexcused_h - excused_h), 2),
        "exceeded_unexcused": ex_u, "exceeded_total": ex_t,
        "early": executed_count < limits.get("min_executed", MIN_EXECUTED),
        "status": status, "status_ar": STATUS_AR[status] + (" · مؤشر مبكر" if executed_count < limits.get("min_executed", MIN_EXECUTED) and executed_count > 0 else ""),
        **outcome_of(unexcused_h, excused_h, executed_h, ex_u, ex_e, ex_t, pct_t, limits),
    }


OUTCOME_AR = {"first": "دور أول", "takmili": "دور ثانٍ", "repeat": "إعادة", "dismiss": "فصل"}


def outcome_of(unexcused_h, excused_h, executed_h, ex_u, ex_e, ex_t, pct_t, limits) -> dict:
    """المحصلة النهائية للغياب بأعمدة الكشف الرسمي: التجاوز بالساعات فوق حد بلا عذر وفوق الحد الإجمالي"""
    lu, lt = limits["unexcused_limit"], limits["total_limit"]
    lr, ld = limits.get("repeat_limit", DEFAULT_REPEAT_LIMIT), limits.get("dismiss_limit", DEFAULT_DISMISS_LIMIT)
    h_u, h_t = executed_h * lu / 100, executed_h * lt / 100
    if executed_h <= 0:
        oc = "first"
    elif pct_t > ld:
        oc = "dismiss"
    elif pct_t > lr:
        oc = "repeat"
    elif ex_t or ex_u or ex_e:
        oc = "takmili"
    else:
        oc = "first"
    return {"outcome": oc, "outcome_ar": OUTCOME_AR[oc], "limit_repeat": lr, "limit_dismiss": ld,
            "hours_unexcused_limit": round(h_u, 3), "hours_total_limit": round(h_t, 3),
            "excess_unexcused_hours": round(max(0.0, unexcused_h - h_u), 3), "excess_total_hours": round(max(0.0, unexcused_h + excused_h - h_t), 3)}


def apply_decision_outcome(prof: dict) -> None:
    """قرار المجلس: الاستثناء ⇒ دور أول · الحرمان ⇒ دور ثانٍ على الأقل"""
    if prof.get("status") == "exempted":
        prof["outcome"] = "first"
    elif prof.get("status") == "deprived" and prof.get("outcome") == "first":
        prof["outcome"] = "takmili"
    prof["outcome_ar"] = OUTCOME_AR[prof["outcome"]]


async def executed_lectures(db, course_id: str, date_from: str = None, date_to: str = None) -> List[dict]:
    q: dict = {"course_id": course_id, "status": "completed"}
    if date_from or date_to:
        date_q: dict = {}
        if date_from:
            date_q["$gte"] = date_from
        if date_to:
            date_q["$lte"] = date_to
        q["date"] = date_q
    return await db.lectures.find(q, {"date": 1, "start_time": 1, "end_time": 1, "credited_minutes": 1}).to_list(2000)


async def prep_excluded_dates(db, course: dict) -> set:
    """أيام وضع «استبعاد» فقط (الوضع الافتراضي للفترات القديمة)."""
    return (await prep_dates_by_mode(db, course))["exclude"]


async def prep_teacher_free_dates(db, course: dict) -> set:
    """أيام الفترات بكلا الوضعين — لا تُحتسب في نصاب/تنفيذ المدرس."""
    m = await prep_dates_by_mode(db, course)
    return m["exclude"] | m["present"]


async def prep_dates_by_mode(db, course: dict) -> dict:
    """📅 فترات «إجازة التحضير» لهذا المقرر مقسومة حسب الوضع:
    exclude = تُستبعد محاضراتها من حساب الطالب · present = يُحتسب فيها كل الطلاب حاضرين (حتى المعذور/الغائب)."""
    cid = str(course["_id"])
    dep_id = course.get("department_id")
    fac_id = course.get("faculty_id")
    if not fac_id and dep_id and ObjectId.is_valid(dep_id):
        dep = await db.departments.find_one({"_id": ObjectId(dep_id)}, {"faculty_id": 1})
        fac_id = (dep or {}).get("faculty_id")
    ors = [{"scope": "all"}, {"scope": "course", "scope_id": cid}]
    if dep_id:
        ors.append({"scope": "department", "scope_id": dep_id})
    if fac_id:
        ors.append({"scope": "faculty", "scope_id": fac_id})
    out = {"exclude": set(), "present": set()}
    async for p in db.prep_leave_periods.find({"$or": ors}):
        bucket = out["present" if p.get("mode") == "present" else "exclude"]
        try:
            d = datetime.strptime(p["date_from"], "%Y-%m-%d").date()
            last = datetime.strptime(p["date_to"], "%Y-%m-%d").date()
        except Exception:
            continue
        while d <= last:
            bucket.add(d.strftime("%Y-%m-%d"))
            d += timedelta(days=1)
    return out


async def board_decisions_map(db, cid: str, student_ids: List[str]) -> Dict[str, dict]:
    """🏛️ آخر قرار نافذ لكل طالب (مجلس الكلية) — عام يُستبدل بقرار خاص بالمقرر إن وُجد"""
    if not student_ids:
        return {}
    out: Dict[str, dict] = {}
    async for d in db.faculty_board_decisions.find({"student_id": {"$in": student_ids}, "scope": "general"}):
        out[d["student_id"]] = d
    async for d in db.faculty_board_decisions.find({"student_id": {"$in": student_ids}, "scope": "course", "course_id": cid}):
        out[d["student_id"]] = d
    return out


async def course_profiles(db, course: dict, student_ids: Optional[List[str]] = None, limits: Optional[dict] = None, date_from: str = None, date_to: str = None) -> Dict[str, dict]:
    """{student_db_id: profile} لكل طلاب المقرر (أو قائمة محددة) — استعلامان فقط.
    date_from/date_to (اختياريان، إضافيان) يحصران المحاضرات المحتسَبة ضمن فترة معيّنة فقط - الاستدعاء بلا هذين
    المعاملين يُبقي السلوك كما هو تماماً (كل محاضرات المقرر المنفَّذة)."""
    cid = str(course["_id"])
    limits = limits or await course_limits(db, course)
    lecs = await executed_lectures(db, cid, date_from=date_from, date_to=date_to)
    _pm = await prep_dates_by_mode(db, course)
    excluded_dates, present_dates = _pm["exclude"], _pm["present"]
    if excluded_dates:
        lecs = [l for l in lecs if str(l.get("date", ""))[:10] not in excluded_dates]
    if student_ids is None:
        student_ids = [e["student_id"] async for e in db.enrollments.find({"course_id": cid}, {"student_id": 1}) if e.get("student_id")]
    enrolled_at = {e["student_id"]: e.get("enrolled_at") async for e in db.enrollments.find({"course_id": cid, "student_id": {"$in": student_ids}}, {"student_id": 1, "enrolled_at": 1})}
    decisions = await board_decisions_map(db, cid, student_ids)
    hours = {str(l["_id"]): lecture_hours(l) for l in lecs}
    dates = {str(l["_id"]): l.get("date", "") for l in lecs}
    recs: Dict[str, Dict[str, str]] = {sid: {} for sid in student_ids}
    if lecs and student_ids:
        async for r in db.attendance.find({"course_id": cid, "lecture_id": {"$in": list(hours)}, "student_id": {"$in": student_ids}}, {"lecture_id": 1, "student_id": 1, "status": 1}):
            recs.setdefault(r["student_id"], {})[r["lecture_id"]] = r.get("status")
    out = {}
    for sid in student_ids:
        en = enrolled_at.get(sid)
        en_date = en.strftime("%Y-%m-%d") if isinstance(en, datetime) else None
        exec_h = exec_n = unexc = exc = 0.0
        for lid, h in hours.items():
            st = recs.get(sid, {}).get(lid)
            if present_dates and str(dates.get(lid, ""))[:10] in present_dates:
                st = "present"  # 🟢 حضور معتمد إداري
            if st is None and en_date and dates.get(lid, "") < en_date:
                continue  # محاضرة سبقت تسجيل الطالب
            exec_h += h; exec_n += 1
            if st == "absent" or st is None:
                unexc += h
            elif st == "excused":
                exc += h
        prof = classify(unexc, exc, exec_h, int(exec_n), limits)
        dec = decisions.get(sid)
        if dec:
            prof["status"] = dec["decision"]
            prof["status_ar"] = STATUS_AR[dec["decision"]]
            prof["board_decision"] = {
                "id": str(dec["_id"]), "scope": dec.get("scope"), "reason": dec.get("reason", ""),
                "decided_by_name": dec.get("decided_by_name", ""), "decided_at": dec.get("created_at"),
            }
            apply_decision_outcome(prof)
        out[sid] = prof
    if out:
        from .elig_override import apply_override, overrides_for_course
        for sid, o in (await overrides_for_course(db, course, list(out))).items():
            apply_override(out[sid], o)
    return out


async def student_profile(db, student_db_id: str, course: dict) -> dict:
    return (await course_profiles(db, course, [student_db_id])).get(student_db_id) or classify(0, 0, 0, 0, await course_limits(db, course))

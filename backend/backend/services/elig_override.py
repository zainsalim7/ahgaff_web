"""🛡️ تطبيق استثناءات الأهلية على ملفات الغياب (يُستدعى من absence_engine.course_profiles فقط)"""
from .absence_engine import OUTCOME_AR

SCOPE_AR = {"student": "طالب في كل مقرراته", "course": "مقرر كامل لكل طلابه", "level": "مستوى كامل"}


async def overrides_for_course(db, course: dict, student_ids) -> dict:
    """{student_id: override} — الأخص يغلب: طالب > مقرر > مستوى"""
    sem = str(course.get("semester_id") or "")
    if not sem or not student_ids:
        return {}
    cid = str(course["_id"])
    ors = [{"scope": "course", "course_id": cid}, {"scope": "student", "student_id": {"$in": list(student_ids)}}]
    if course.get("department_id") and course.get("level") is not None:
        ors.append({"scope": "level", "department_id": str(course["department_id"]), "level": int(course["level"])})
    found = {"level": None, "course": None, "student": {}}
    async for o in db.rc_elig_overrides.find({"active": True, "semester_id": sem, "$or": ors}):
        if o["scope"] == "student":
            found["student"][o["student_id"]] = o
        else:
            found[o["scope"]] = o
    out = {}
    for sid in student_ids:
        o = found["student"].get(sid) or found["course"] or found["level"]
        if o:
            out[sid] = o
    return out


def apply_override(prof: dict, o: dict) -> None:
    prof["eligibility_override"] = {"id": str(o["_id"]), "scope": o["scope"], "scope_ar": SCOPE_AR[o["scope"]], "reason": o.get("reason", ""),
                                    "by": o.get("by_name", ""), "at": o.get("created_at"), "from": prof.get("outcome"), "from_ar": prof.get("outcome_ar")}
    prof["outcome"] = o["outcome"]
    prof["outcome_ar"] = OUTCOME_AR[o["outcome"]]



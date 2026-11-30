"""❄️ تجميد محصلة الغياب لمستوى/فصل: بعد الاعتماد تُقرأ الأهلية من اللقطة المعتمدة لا من الحساب اللحظي"""
from typing import Optional


def freeze_key(department_id, level, semester_id) -> str:
    return f"{department_id or ''}|{level or ''}|{semester_id or ''}"


async def frozen_profiles(db, course: dict) -> Optional[dict]:
    """لقطة المقرر {student_id: profile} إن كانت محصلة مستواه معتمدة، وإلا None"""
    k = freeze_key(course.get("department_id"), course.get("level"), str(course.get("semester_id") or ""))
    doc = await db.rc_absence_freeze.find_one({"_id": k, "frozen": True}, {f"profiles.{course['_id']}": 1})
    if not doc:
        return None
    return (doc.get("profiles") or {}).get(str(course["_id"])) or {}


async def apply_frozen(db, course: dict, live: dict) -> dict:
    snap = await frozen_profiles(db, course)
    if snap is None:
        return live
    return {sid: snap.get(sid, p) for sid, p in live.items()}

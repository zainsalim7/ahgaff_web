"""🕊 الخانات الحرة (نشاط، مكتبة، ساعات بحثية…): نص يظهر في التصدير والعرض فقط — ليست مقرراً ولا مدرساً ولا تدخل الجدول الأسبوعي ولا أي فحص"""
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import weekly_schedule as W
from .deps import get_current_user, get_db

router = APIRouter()
COL = "schedule_free_slots"
MARK = "خانة حرة"
LIVE = {"deleted": {"$ne": True}}


def sec_of(d: dict) -> tuple:
    return (d.get("department_id"), int(d.get("level") or 0), d.get("section") or "")


async def visible(db, q: dict) -> list:
    """الخانات الحرة ضمن النطاق — تُخفى أي خانة وُضعت في موقعها محاضرة حقيقية (الخانة الحرة فراغ في الأصل)"""
    fq = {k: q[k] for k in ("faculty_id", "department_id", "level", "section") if q.get(k) not in (None, "")}
    free = await db[COL].find({**fq, **LIVE}).to_list(3000)
    if not free:
        return []
    real = {(*sec_of(s), s.get("day"), s.get("slot_number")) async for s in db.weekly_schedule.find(
        {"department_id": {"$in": list({f["department_id"] for f in free})}}, {"department_id": 1, "level": 1, "section": 1, "day": 1, "slot_number": 1})}
    return [f for f in free if (*sec_of(f), f["day"], f["slot_number"]) not in real]


async def inject(db, query: dict, slots: list, courses_map: dict) -> None:
    """تصدير الجدول: تُضاف الخانات الحرة كخانات نصية (بلا مدرس ولا قاعة). لا تُضاف لتصدير مدرس أو قاعة"""
    if query.get("teacher_id") or query.get("room_id"):
        return
    for f in await visible(db, query):
        key = f"free:{f['_id']}"
        courses_map[key] = {"name": f["title"] + (f" — {f['note']}" if f.get("note") else ""), "code": ""}
        slots.append({"_id": f["_id"], "faculty_id": f["faculty_id"], "department_id": f["department_id"], "level": f["level"], "section": f.get("section") or "", "day": f["day"],
                      "slot_number": f["slot_number"], "course_id": key, "teacher_id": None, "room_id": None,
                      "actual_start_time": f.get("start") or None, "actual_end_time": f.get("end") or None, "is_free": True})


def doc_of(faculty_id: str, sec: tuple, day: str, n: int, title: str, note: str, start: str, end: str, user: dict, batch: str = "") -> dict:
    return {"faculty_id": faculty_id, "department_id": sec[0], "level": int(sec[1]), "section": sec[2], "day": day, "slot_number": int(n), "title": title.strip()[:80], "note": (note or "").strip()[:80],
            "start": start or "", "end": end or "", "created_by": user.get("id"), "created_at": datetime.now(timezone.utc), "upload_batch_id": batch}


class FreeIn(BaseModel):
    faculty_id: str
    department_id: str
    level: int
    section: str = ""
    day: str
    slot_number: int
    title: str
    note: str = ""


def _out(f: dict) -> dict:
    return {"id": str(f["_id"]), **{k: f.get(k) for k in ("department_id", "level", "section", "day", "slot_number", "title", "note", "start", "end")}}


@router.get("/weekly-schedule/free-slots")
async def list_free(faculty_id: str, department_id: str = "", current_user: dict = Depends(get_current_user)):
    db = get_db()
    await W.assert_view_schedule(db, current_user)
    return [_out(f) for f in await visible(db, {"faculty_id": faculty_id, "department_id": department_id})]


@router.post("/weekly-schedule/free-slots")
async def add_free(data: FreeIn, current_user: dict = Depends(get_current_user)):
    from .schedule_upload import _allowed_deps, _can
    _can(current_user)
    db = get_db()
    if data.department_id not in await _allowed_deps(db, current_user, data.faculty_id):
        raise HTTPException(status_code=403, detail="القسم خارج نطاق صلاحياتك")
    if not data.title.strip():
        raise HTTPException(status_code=400, detail="اكتب عنوان الخانة")
    sec = (data.department_id, data.level, data.section.strip())
    q = {"department_id": sec[0], "level": sec[1], "section": sec[2], "day": data.day, "slot_number": data.slot_number}
    if await db.weekly_schedule.find_one(q, {"_id": 1}):
        raise HTTPException(status_code=400, detail="في هذا الموقع محاضرة — الخانة الحرة تكون في موقع فارغ")
    await db[COL].update_many({**q, **LIVE}, {"$set": {"deleted": True}})
    r = await db[COL].insert_one(doc_of(data.faculty_id, sec, data.day, data.slot_number, data.title, data.note, "", "", current_user))
    return {"id": str(r.inserted_id)}


@router.delete("/weekly-schedule/free-slots/{free_id}")
async def del_free(free_id: str, current_user: dict = Depends(get_current_user)):
    from .schedule_upload import _allowed_deps, _can
    _can(current_user)
    db = get_db()
    f = await db[COL].find_one({"_id": ObjectId(free_id), **LIVE}) if ObjectId.is_valid(free_id) else None
    if not f or f["department_id"] not in await _allowed_deps(db, current_user, f["faculty_id"]):
        raise HTTPException(status_code=404, detail="غير موجودة")
    await db[COL].update_one({"_id": f["_id"]}, {"$set": {"deleted": True, "deleted_by": current_user.get("id")}})
    return {"message": "حُذفت"}

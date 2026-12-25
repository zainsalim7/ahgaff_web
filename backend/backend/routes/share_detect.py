"""🔗 كشف الاشتراك المحتمل عند توليد المحاضرات: مقرران لمدرس واحد في وقت واحد، بالقاعة نفسها أو بالاسم نفسه (قراءة فقط)"""
import re
from datetime import datetime

from bson import ObjectId

from .schedule_import import _norm
from .weekly_schedule import _ARABIC_DAY_TO_WEEKDAY, _effective_times, _t2m

WD_AR = {v: k for k, v in _ARABIC_DAY_TO_WEEKDAY.items()}
LIVE = {"is_deleted": {"$ne": True}, "is_active": {"$ne": False}}


def _key(name) -> str:
    return _norm(re.sub(r"\s*\([أ-ي]\)\s*$", "", str(name or "")))


def _hit(a0, a1, b0, b1) -> bool:
    x = [_t2m(v) for v in (a0, a1, b0, b1)]
    return None not in x and x[0] < x[3] and x[2] < x[1]


async def _times(db, cache: dict, fac: str) -> dict:
    if fac not in cache:
        st = await db.schedule_settings.find_one({"_id": f"faculty_{fac}"}) or await db.schedule_settings.find_one({"_id": "global"}) or {}
        cache[fac] = {s["slot_number"]: (s.get("start_time", ""), s.get("end_time", "")) for s in st.get("time_slots", [])}
    return cache[fac]


async def _cell_range(db, cache: dict, cell: dict):
    d = (await _times(db, cache, cell.get("faculty_id") or "")).get(cell.get("slot_number")) or ("", "")
    return _effective_times(cell, d[0], d[1])[:2]


async def _pair(db, a: dict, b: dict, matches: set, same_room: bool, same_name: bool, deps: dict) -> dict:
    """a و b وثيقتا مقررين. المقترح أساسياً: صاحب الدرجات المرصودة، ثم الأكثر محاضرات، ثم b"""
    out, n = {}, {}
    for k, c in (("a", a), ("b", b)):
        cid = str(c["_id"])
        if c.get("department_id") not in deps and ObjectId.is_valid(c.get("department_id") or ""):
            deps[c["department_id"]] = (await db.departments.find_one({"_id": ObjectId(c["department_id"])}, {"name": 1}) or {}).get("name", "")
        n[k] = (await db.rc_marks.count_documents({"course_id": cid}), await db.lectures.count_documents({"course_id": cid}))
        out[k] = {"id": cid, "name": c.get("name", ""), "code": c.get("code", ""),
                  "where": f"{deps.get(c.get('department_id'), '')} م{c.get('level') or '؟'}" + (f" شعبة {c['section']}" if c.get("section") else "")}
    both = n["a"][0] and n["b"][0]
    return {**out, "matches": sorted(matches), "same_room": same_room, "same_name": same_name, "primary_id": out["a" if n["a"] > n["b"] else "b"]["id"],
            "blocked": "للمقررين درجات مرصودة — راجعوهما وادمجوهما من صفحة المقررات «دمج كمشترك»" if both else ""}


async def for_course(db, course: dict, schedule: list, room: str, start_date: str, end_date: str) -> list:
    """توليد من صفحة المقرر: schedule = [(اليوم بالعربية، البداية، النهاية)]"""
    tid, cid = course.get("teacher_id"), str(course["_id"])
    if not tid or not schedule:
        return []
    q = {"teacher_id": tid, "_id": {"$ne": course["_id"]}, **LIVE}
    if course.get("semester_id"):
        q["semester_id"] = course["semester_id"]
    others = {str(c["_id"]): c for c in await db.courses.find(q).to_list(500)}
    if not others:
        return []
    cache, found = {}, {}
    rooms = {str(r["_id"]): r.get("name", "") async for r in db.rooms.find({}, {"name": 1})}
    occ = []
    async for s in db.weekly_schedule.find({"course_id": {"$in": list(others)}}):
        if not s.get("group"):
            st, en = await _cell_range(db, cache, s)
            occ.append((s["course_id"], s.get("day"), st, en, rooms.get(s.get("room_id") or "", "")))
    async for lec in db.lectures.find({"course_id": {"$in": list(others)}, "date": {"$gte": start_date, "$lte": end_date}, "status": {"$ne": "cancelled"}}):
        if not lec.get("group"):
            try:
                day = WD_AR.get(datetime.strptime(lec["date"], "%Y-%m-%d").weekday())
            except (ValueError, KeyError, TypeError):
                continue
            occ.append((lec["course_id"], day, lec.get("start_time"), lec.get("end_time"), lec.get("room") or ""))
    for oc, day, st, en, rm in occ:
        for d, s0, e0 in schedule:
            if d == day and _hit(s0, e0, st, en):
                f = found.setdefault(oc, {"m": set(), "room": False})
                f["m"].add(f"{day} {st}")
                f["room"] = f["room"] or bool(room.strip() and _norm(rm) == _norm(room))
    deps, out = {}, []
    for oc, f in found.items():
        same_name = _key(others[oc].get("name")) == _key(course.get("name"))
        if f["room"] or same_name:
            out.append(await _pair(db, course, others[oc], f["m"], f["room"], same_name, deps))
    return out


async def for_slots(db, scope: list) -> list:
    """توليد من الجدول الأسبوعي: خانات متطابقة لمقررين مختلفين غير مدموجين"""
    tids = list({s.get("teacher_id") for s in scope if s.get("teacher_id") and not s.get("group")})
    if not tids:
        return []
    allc = [s for s in await db.weekly_schedule.find({"teacher_id": {"$in": tids}}).to_list(20000) if not s.get("group") and s.get("course_id")]
    ids = {str(s["_id"]) for s in scope}
    cache, pairs = {}, {}
    by = {}
    for s in allc:
        by.setdefault((s["teacher_id"], s.get("day")), []).append(s)
    for grp in by.values():
        for s in grp:
            if str(s["_id"]) not in ids:
                continue
            for o in grp:
                if o["course_id"] == s["course_id"]:
                    continue
                r1, r2 = await _cell_range(db, cache, s), await _cell_range(db, cache, o)
                if not _hit(*r1, *r2):
                    continue
                p = pairs.setdefault(frozenset((s["course_id"], o["course_id"])), {"a": s["course_id"], "b": o["course_id"], "m": set(), "room": False})
                p["m"].add(f"{s.get('day')} {r1[0]}")
                p["room"] = p["room"] or bool(s.get("room_id") and s.get("room_id") == o.get("room_id"))
    deps, out = {}, []
    for p in list(pairs.values())[:60]:
        if not (ObjectId.is_valid(p["a"]) and ObjectId.is_valid(p["b"])):
            continue
        a, b = await db.courses.find_one({"_id": ObjectId(p["a"]), **LIVE}), await db.courses.find_one({"_id": ObjectId(p["b"]), **LIVE})
        if not a or not b or not a.get("teacher_id") or a.get("teacher_id") != b.get("teacher_id"):
            continue
        same_name = _key(a.get("name")) == _key(b.get("name"))
        if p["room"] or same_name:
            out.append(await _pair(db, a, b, p["m"], p["room"], same_name, deps))
    return out

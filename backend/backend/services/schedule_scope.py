"""🗓️ الجدول الأسبوعي تابع للفصل: كل خانة تُنسب لفصل مقررها، وكل قراءة عامة تُحصر في فصل السياق (النشط افتراضياً).

يُطبَّق مركزياً على مجموعة weekly_schedule حتى تتسق كل الشاشات (العرض، التعارض، التوليد، التصدير، العبء):
- الاستعلام الذي يحدد _id أو course_id أو semester_id لا يُمَس (المقرر يحدد فصله).
- الخانات التي لا فصل لمقررها تبقى ظاهرة في كل الفصول حتى لا تضيع.
- بلا فصل نشط لا يُطبَّق أي حصر (السلوك القديم).
"""
import time
from contextvars import ContextVar
from typing import Optional

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorCollection, AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError


class TimeOverlap(DuplicateKeyError):
    """⛔ إدراج خانة يتداخل وقتها مع محاضرة قائمة لنفس المدرس/القاعة/الشعبة — يُعامَل كتعارض فريد في كل مسارات الإدراج"""
    def __init__(self, conflicts: list):
        super().__init__(conflicts[0])
        self.conflicts = conflicts

    def __str__(self):
        return self.conflicts[0]

HEADER = "x-schedule-semester"
_ctx: ContextVar[Optional[str]] = ContextVar("schedule_semester", default=None)
_active = {"id": None, "at": 0.0}
EXEMPT = ("_id", "course_id", "semester_id")


async def refresh_active(db, force: bool = False) -> Optional[str]:
    if force or time.time() - _active["at"] > 5:
        s = await db.semesters.find_one({"status": "active"}, {"_id": 1})
        sid = str(s["_id"]) if s else ((await db.settings.find_one({"_id": "system_settings"}, {"current_semester_id": 1})) or {}).get("current_semester_id")
        _active.update(id=str(sid) if sid else None, at=time.time())
    return _active["id"]


def set_context(semester_id: Optional[str]):
    return _ctx.set(semester_id or None)


def reset_context(token):
    _ctx.reset(token)


def current() -> Optional[str]:
    return _ctx.get() or _active["id"]


def _sem_filter() -> Optional[dict]:
    sid = current()
    return {"$or": [{"semester_id": sid}, {"semester_id": {"$in": [None, ""]}}, {"semester_id": {"$exists": False}}]} if sid else None


def courses_q(q: dict) -> dict:
    """مقررات فصل الجدول المعروض (+ التي بلا فصل) — لقوائم «غير المدرج» والتوليد التلقائي"""
    f = _sem_filter()
    return {"$and": [q, f]} if f else q


def scoped(q: Optional[dict]) -> dict:
    q = q or {}
    f = _sem_filter()
    if not f or any(k in q for k in EXEMPT):
        return q
    return {"$and": [q, f]} if q else f


# ───────── ⏱ الوقت ملك المحاضرة: كل خانة تحفظ بدايتها ونهايتها، والفترة قالب اقتراح فقط ─────────
TIME_KEYS = ("slot_number", "duration_minutes", "pinned_start_time")


def _m(v) -> Optional[int]:
    try:
        h, mm = str(v).split(":")[:2]
        return int(h) * 60 + int(mm)
    except (ValueError, AttributeError):
        return None


def _hm(m: int) -> str:
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


async def template(db, faculty_id: str) -> dict:
    """قالب أوقات الكلية: رقم الفترة → (بداية، نهاية)"""
    st = await db.schedule_settings.find_one({"_id": f"faculty_{faculty_id}"}) or await db.schedule_settings.find_one({"_id": "global"})
    return {s["slot_number"]: (s.get("start_time", ""), s.get("end_time", "")) for s in (st or {}).get("time_slots", [])}


def retime(doc: dict, tpl: dict, prev: Optional[dict] = None, changed=()) -> dict:
    """يحسب وقت الخانة الفعلي ويعيد الحقول الواجب حفظها ({} إن تعذر).
    البداية: المثبّتة، وإلا بداية الفترة عند النقل/الإنشاء، وإلا بدايتها الحالية. المدة: المخصصة، وإلا مدتها الحالية، وإلا مدة الفترة."""
    base = tpl.get(doc.get("slot_number"))
    b0, b1 = (_m(base[0]), _m(base[1])) if base else (None, None)
    p0, p1 = (_m((prev or {}).get("actual_start_time")), _m((prev or {}).get("actual_end_time")))
    pin = _m(doc.get("pinned_start_time"))
    moved = prev is None or "slot_number" in changed or "pinned_start_time" in changed
    start = pin if pin is not None else (b0 if (moved and b0 is not None) else (p0 if p0 is not None else b0))
    try:
        dur = int(doc.get("duration_minutes") or 0)
    except (TypeError, ValueError):
        dur = 0
    if not dur:
        dur = (p1 - p0) if (p0 is not None and p1 is not None and p1 > p0 and "duration_minutes" not in changed) else ((b1 - b0) if (b0 is not None and b1 is not None) else 0)
    if start is None or dur <= 0:
        return {}
    out = {"actual_start_time": _hm(start), "actual_end_time": _hm(start + dur)}
    out.update(display(out, base))
    return out


def display(doc: dict, base) -> dict:
    """حقلا العرض «وقت مختلف عن العمود»: يظهران فقط إن اختلف وقت المحاضرة عن وقت فترتها في القالب"""
    if not base or not doc.get("actual_start_time"):
        return {}
    st, en = doc["actual_start_time"], doc.get("actual_end_time")
    diff_s, diff_e = _m(st) != _m(base[0]), _m(en) != _m(base[1])
    return {"computed_start_time": st if diff_s else None, "computed_end_time": en if (diff_s or diff_e) else None}


def _split(fields: dict):
    sets = {k: v for k, v in fields.items() if v is not None}
    unsets = {k: "" for k, v in fields.items() if v is None}
    return {**({"$set": sets} if sets else {}), **({"$unset": unsets} if unsets else {})}


class ScopedSchedule(AsyncIOMotorCollection):
    def find(self, filter=None, *a, **k):
        return super().find(scoped(filter), *a, **k)

    async def find_one(self, filter=None, *a, **k):
        return await super().find_one(scoped(filter) if isinstance(filter, dict) or filter is None else filter, *a, **k)

    async def count_documents(self, filter, *a, **k):
        return await super().count_documents(scoped(filter), *a, **k)

    async def distinct(self, key, filter=None, *a, **k):
        return await super().distinct(key, scoped(filter), *a, **k)

    async def delete_many(self, filter, *a, **k):
        return await super().delete_many(scoped(filter), *a, **k)

    async def update_many(self, filter, update, *a, **k):
        ch = self._time_change(update)
        before = await AsyncIOMotorCollection.find(self, scoped(filter)).to_list(5000) if ch else []
        res = await super().update_many(scoped(filter), update, *a, **k)
        if before:
            await self._retime_after(before, ch)
        return res

    def aggregate(self, pipeline, *a, **k):
        f = _sem_filter()
        first = pipeline[0].get("$match") if pipeline and isinstance(pipeline[0], dict) else None
        if f and not (isinstance(first, dict) and any(x in first for x in EXEMPT)):
            pipeline = [{"$match": f}, *pipeline]
        return super().aggregate(pipeline, *a, **k)

    async def _stamp(self, docs: list):
        """تُنسب الخانة الجديدة لفصل مقررها، وإلا فلفصل السياق"""
        need = [d for d in docs if not d.get("semester_id")]
        if not need:
            return
        ids = {d.get("course_id") for d in need if d.get("course_id") and ObjectId.is_valid(str(d.get("course_id")))}
        sem = {}
        if ids:
            async for c in self.database.courses.find({"_id": {"$in": [ObjectId(str(i)) for i in ids]}}, {"semester_id": 1}):
                sem[str(c["_id"])] = c.get("semester_id")
        for d in need:
            sid = sem.get(str(d.get("course_id"))) or current()
            if sid:
                d["semester_id"] = str(sid)

    async def _stamp_times(self, docs: list):
        """الخانة الجديدة تُحفظ بوقتها: المُدخل إن وُجد، وإلا وقت فترتها في القالب لحظة الإنشاء"""
        tpls: dict = {}
        for d in docs:
            moved = d.pop("_retime", False)
            fid = d.get("faculty_id") or ""
            if fid not in tpls:
                tpls[fid] = await template(self.database, fid)
            if d.get("actual_start_time") and d.get("actual_end_time") and not moved:
                f = display(d, tpls[fid].get(d.get("slot_number")))
            else:
                f = retime(d, tpls[fid], prev=d if moved else None, changed=("slot_number",) if moved else ())
            for key, v in f.items():
                if v is None:
                    d.pop(key, None)
                else:
                    d[key] = v

    async def _retime_after(self, before: list, changed: set):
        tpls: dict = {}
        for prev in before:
            cur = await AsyncIOMotorCollection.find_one(self, {"_id": prev["_id"]})
            if not cur:
                continue
            fid = cur.get("faculty_id") or ""
            if fid not in tpls:
                tpls[fid] = await template(self.database, fid)
            f = retime(cur, tpls[fid], prev=prev, changed=changed)
            if f:
                await AsyncIOMotorCollection.update_one(self, {"_id": cur["_id"]}, _split(f))

    @staticmethod
    def _time_change(update) -> set:
        if not isinstance(update, dict) or "actual_start_time" in (update.get("$set") or {}):
            return set()
        return {k for k in TIME_KEYS if k in (update.get("$set") or {}) or k in (update.get("$unset") or {})}

    async def _check_free(self, docs: list):
        todo = [d for d in docs if not d.pop("_nocheck", False)]
        if not todo:
            return
        from routes.weekly_schedule import _time_conflicts
        c = await _time_conflicts(self.database, todo, {str(d["_id"]) for d in docs if d.get("_id")})
        if c:
            raise TimeOverlap(c)

    async def insert_one(self, document, *a, **k):
        await self._stamp_times([document])
        await self._check_free([document])
        await self._stamp([document])
        return await super().insert_one(document, *a, **k)

    async def insert_many(self, documents, *a, **k):
        await self._stamp_times(documents)
        await self._check_free(documents)
        await self._stamp(documents)
        return await super().insert_many(documents, *a, **k)

    async def update_one(self, filter, update, *a, **k):
        st = update.get("$set") if isinstance(update, dict) else None
        if isinstance(st, dict) and st.get("course_id") and "semester_id" not in st and ObjectId.is_valid(str(st["course_id"])):
            c = await self.database.courses.find_one({"_id": ObjectId(str(st["course_id"]))}, {"semester_id": 1})
            if c and c.get("semester_id"):
                update = {**update, "$set": {**st, "semester_id": str(c["semester_id"])}}
        ch = self._time_change(update)
        prev = await AsyncIOMotorCollection.find_one(self, filter) if ch else None
        res = await super().update_one(filter, update, *a, **k)
        if prev:
            await self._retime_after([prev], ch)
        return res


class ScopedDatabase(AsyncIOMotorDatabase):
    def __getitem__(self, name):
        if name == "weekly_schedule":
            return ScopedSchedule(self, name)
        return super().__getitem__(name)


def install(db):
    """يفعّل الحصر على كائن قاعدة البيانات نفسه (كل من يستخدم db.weekly_schedule)"""
    db.__class__ = ScopedDatabase
    return db


def unscoped(db) -> AsyncIOMotorCollection:
    return AsyncIOMotorDatabase.__getitem__(db, "weekly_schedule")


async def backfill(db) -> int:
    """ينسب الخانات القديمة لفصول مقرراتها (مرة واحدة، آمن للتكرار)"""
    col = unscoped(db)
    rows = await col.find({"$or": [{"semester_id": {"$in": [None, ""]}}, {"semester_id": {"$exists": False}}]}, {"course_id": 1}).to_list(100000)
    ids = {str(r.get("course_id")) for r in rows if r.get("course_id") and ObjectId.is_valid(str(r.get("course_id")))}
    sem = {}
    async for c in db.courses.find({"_id": {"$in": [ObjectId(i) for i in ids]}}, {"semester_id": 1}):
        if c.get("semester_id"):
            sem.setdefault(str(c["semester_id"]), []).append(str(c["_id"]))
    n = 0
    for sid, cids in sem.items():
        n += (await col.update_many({"course_id": {"$in": cids}, "$or": [{"semester_id": {"$in": [None, ""]}}, {"semester_id": {"$exists": False}}]}, {"$set": {"semester_id": sid}})).modified_count
    return n


async def backfill_times(db) -> int:
    """يثبّت الخانات القديمة على أوقاتها الفعلية الحالية (فترة + إزاحة/مدة/بداية مثبّتة) — مرة واحدة"""
    col, tpls, n = unscoped(db), {}, 0
    async for s in col.find({"$or": [{"actual_start_time": {"$in": [None, ""]}}, {"actual_start_time": {"$exists": False}}]}):
        fid = s.get("faculty_id") or ""
        if fid not in tpls:
            tpls[fid] = await template(db, fid)
        base = tpls[fid].get(s.get("slot_number"))
        if not base or _m(base[0]) is None or _m(base[1]) is None:
            continue
        st = _m(s.get("computed_start_time")) if s.get("computed_start_time") else _m(base[0])
        if s.get("computed_end_time"):
            en = _m(s["computed_end_time"])
        elif s.get("duration_minutes"):
            en = st + int(s["duration_minutes"])
        else:
            en = _m(base[1])
        if st is None or en is None or en <= st:
            continue
        f = {"actual_start_time": _hm(st), "actual_end_time": _hm(en)}
        await col.update_one({"_id": s["_id"]}, _split({**f, **display(f, base)}))
        n += 1
    return n


async def refresh_display(db, faculty_id: str = "") -> None:
    """بعد تعديل قالب الفترات: أوقات المحاضرات القائمة لا تتغير — يُحدَّث فقط مؤشر «يختلف عن العمود»"""
    col, tpls = unscoped(db), {}
    q = {"actual_start_time": {"$nin": [None, ""]}, **({"faculty_id": faculty_id} if faculty_id else {})}
    async for s in col.find(q, {"faculty_id": 1, "slot_number": 1, "actual_start_time": 1, "actual_end_time": 1}):
        fid = s.get("faculty_id") or ""
        if fid not in tpls:
            tpls[fid] = await template(db, fid)
        f = display(s, tpls[fid].get(s.get("slot_number")))
        if f:
            await col.update_one({"_id": s["_id"]}, _split(f))

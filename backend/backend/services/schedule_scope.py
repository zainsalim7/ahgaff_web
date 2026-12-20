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
        return await super().update_many(scoped(filter), update, *a, **k)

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

    async def insert_one(self, document, *a, **k):
        await self._stamp([document])
        return await super().insert_one(document, *a, **k)

    async def insert_many(self, documents, *a, **k):
        await self._stamp(documents)
        return await super().insert_many(documents, *a, **k)

    async def update_one(self, filter, update, *a, **k):
        st = update.get("$set") if isinstance(update, dict) else None
        if isinstance(st, dict) and st.get("course_id") and "semester_id" not in st and ObjectId.is_valid(str(st["course_id"])):
            c = await self.database.courses.find_one({"_id": ObjectId(str(st["course_id"]))}, {"semester_id": 1})
            if c and c.get("semester_id"):
                update = {**update, "$set": {**st, "semester_id": str(c["semester_id"])}}
        return await super().update_one(filter, update, *a, **k)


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

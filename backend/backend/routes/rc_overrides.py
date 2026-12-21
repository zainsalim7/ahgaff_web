"""🛡️ استثناءات الأهلية: تجاوز أثر الغياب في القرار بصلاحية عليا — طالب (كل مقرراته) · مقرر (كل طلابه) · مستوى كامل لفصل.
الحساب الحازم يبقى كما هو؛ يتغيّر قرار الأهلية فقط لمن عليه استثناء نافذ، وتبقى الساعات والنسب ظاهرة بلا تغيير."""
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, HTTPException

from .deps import get_current_user, get_db, log_activity
from .results_center import _need, _user_scope, _view
from services.absence_engine import OUTCOME_AR
from services.absence_freeze import freeze_key
from services.elig_override import SCOPE_AR

router = APIRouter()
PERM = ("rc_override_eligibility", "استثناءات الأهلية")


def _now():
    return datetime.now(timezone.utc).isoformat()


async def _frozen_keys(db, o: dict) -> list:
    """مفاتيح محصلات المستويات المتأثرة بالاستثناء"""
    if o["scope"] == "level":
        keys = [freeze_key(o["department_id"], o["level"], o["semester_id"])]
    elif o["scope"] == "course":
        from .results_center import _guest_scopes
        c = await db.courses.find_one({"_id": ObjectId(o["course_id"])}, {"department_id": 1, "level": 1, "semester_id": 1, "shared_links": 1})
        keys = [freeze_key(c.get("department_id"), c.get("level"), str(c.get("semester_id") or ""))] + [freeze_key(d, int(lv), str(c.get("semester_id") or "")) for d, lv in _guest_scopes(c)]
    else:
        cids = [ObjectId(e["course_id"]) async for e in db.enrollments.find({"student_id": o["student_id"]}, {"course_id": 1}) if ObjectId.is_valid(e.get("course_id") or "")]
        keys = list({freeze_key(c.get("department_id"), c.get("level"), str(c.get("semester_id") or ""))
                     async for c in db.courses.find({"_id": {"$in": cids}, "semester_id": o["semester_id"]}, {"department_id": 1, "level": 1, "semester_id": 1})})
    return [f["_id"] async for f in db.rc_absence_freeze.find({"_id": {"$in": keys}, "frozen": True}, {"_id": 1})]


async def _guard_frozen(db, o: dict):
    if await _frozen_keys(db, o):
        raise HTTPException(status_code=400, detail="محصلة الغياب معتمدة لهذا المستوى — فك اعتمادها أولاً ثم أضف/ألغِ الاستثناء وأعد اعتمادها")


async def _guard_dep(db, u: dict, dep: str):
    sc = await _user_scope(db, u)
    if sc is not None and dep not in sc["deps"]:
        raise HTTPException(status_code=403, detail="هذا القسم خارج نطاقك")


def _out(o: dict, names: dict) -> dict:
    return {"id": str(o["_id"]), "scope": o["scope"], "scope_ar": SCOPE_AR[o["scope"]], "outcome": o["outcome"], "outcome_ar": OUTCOME_AR[o["outcome"]],
            "reason": o.get("reason", ""), "by": o.get("by_name", ""), "at": o.get("created_at"), "target": names.get(str(o["_id"]), ""),
            "course_id": o.get("course_id"), "student_id": o.get("student_id")}


@router.get("/rc/eligibility-overrides")
async def list_overrides(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    _view(current_user)
    db = get_db()
    await _guard_dep(db, current_user, department_id)
    from .results_center import scope_courses
    courses = {str(c["_id"]): c.get("name", "") for c in await scope_courses(db, department_id, level, semester_id)}
    sids = list({e["student_id"] async for e in db.enrollments.find({"course_id": {"$in": list(courses)}}, {"student_id": 1}) if e.get("student_id")})
    q = {"active": True, "semester_id": semester_id, "$or": [{"scope": "level", "department_id": department_id, "level": level},
                                                              {"scope": "course", "course_id": {"$in": list(courses)}}, {"scope": "student", "student_id": {"$in": sids}}]}
    items = await db.rc_elig_overrides.find(q).sort("created_at", -1).to_list(500)
    st_ids = [ObjectId(o["student_id"]) for o in items if o["scope"] == "student" and ObjectId.is_valid(o["student_id"])]
    snames = {str(s["_id"]): f"{s.get('full_name', '')} ({s.get('student_id', '')})" async for s in db.students.find({"_id": {"$in": st_ids}}, {"full_name": 1, "student_id": 1})}
    names = {str(o["_id"]): (snames.get(o.get("student_id"), "") if o["scope"] == "student" else courses.get(o.get("course_id"), "") if o["scope"] == "course" else f"المستوى {level}")
             for o in items}
    fz = await db.rc_absence_freeze.find_one({"_id": freeze_key(department_id, level, semester_id), "frozen": True}, {"_id": 1})
    return {"items": [_out(o, names) for o in items], "frozen": bool(fz)}


@router.post("/rc/eligibility-overrides")
async def create_override(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    _need(current_user, *PERM)
    db = get_db()
    scope, outcome, reason = data.get("scope"), data.get("outcome"), " ".join(str(data.get("reason") or "").split())
    dep, sem = str(data.get("department_id") or ""), str(data.get("semester_id") or "")
    if scope not in SCOPE_AR:
        raise HTTPException(status_code=400, detail="حدد نطاق الاستثناء")
    if outcome not in OUTCOME_AR:
        raise HTTPException(status_code=400, detail="اختر القرار الجديد")
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="اكتب سبب الاستثناء (رقم القرار/المذكرة وسببه)")
    if not dep or not sem:
        raise HTTPException(status_code=400, detail="اختر القسم والفصل")
    try:
        level = int(data.get("level"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="اختر المستوى")
    await _guard_dep(db, current_user, dep)
    o = {"scope": scope, "semester_id": sem, "outcome": outcome, "reason": reason, "active": True, "created_at": _now(),
         "by": current_user.get("id"), "by_name": current_user.get("full_name") or current_user.get("username", ""), "ctx": {"department_id": dep, "level": level}}
    if scope == "level":
        o.update(department_id=dep, level=level)
        match = {"scope": "level", "department_id": dep, "level": level}
    elif scope == "course":
        cid = str(data.get("course_id") or "").split("~")[0]  # المقرر المشترك: الاستثناء على المقرر نفسه بكل مواقعه
        c = await db.courses.find_one({"_id": ObjectId(cid)}, {"department_id": 1, "level": 1, "semester_id": 1}) if ObjectId.is_valid(cid) else None
        if not c or str(c.get("semester_id") or "") != sem:
            raise HTTPException(status_code=400, detail="اختر مقرراً من هذا الفصل")
        await _guard_dep(db, current_user, str(c.get("department_id") or ""))
        o["course_id"] = cid
        match = {"scope": "course", "course_id": cid}
    else:
        sid = str(data.get("student_id") or "")
        if not ObjectId.is_valid(sid) or not await db.students.find_one({"_id": ObjectId(sid)}, {"_id": 1}):
            raise HTTPException(status_code=400, detail="اختر الطالب")
        o["student_id"] = sid
        match = {"scope": "student", "student_id": sid}
    await _guard_frozen(db, o)
    await db.rc_elig_overrides.update_many({**match, "semester_id": sem, "active": True},
                                           {"$set": {"active": False, "replaced_at": _now(), "cancelled_by_name": o["by_name"]}})
    r = await db.rc_elig_overrides.insert_one(o)
    await log_activity(current_user, "rc_elig_override", "rc_elig_overrides", str(r.inserted_id), f"{SCOPE_AR[scope]} ← {OUTCOME_AR[outcome]}: {reason}")
    return {"ok": True, "id": str(r.inserted_id), "message": f"تم تسجيل الاستثناء ({SCOPE_AR[scope]}) — القرار: {OUTCOME_AR[outcome]}"}


@router.post("/rc/eligibility-overrides/{oid}/cancel")
async def cancel_override(oid: str, current_user: dict = Depends(get_current_user)):
    _need(current_user, *PERM)
    db = get_db()
    o = await db.rc_elig_overrides.find_one({"_id": ObjectId(oid), "active": True}) if ObjectId.is_valid(oid) else None
    if not o:
        raise HTTPException(status_code=404, detail="الاستثناء غير موجود")
    await _guard_dep(db, current_user, (o.get("ctx") or {}).get("department_id") or o.get("department_id") or "")
    await _guard_frozen(db, o)
    who = current_user.get("full_name") or current_user.get("username", "")
    await db.rc_elig_overrides.update_one({"_id": o["_id"]}, {"$set": {"active": False, "cancelled_at": _now(), "cancelled_by_name": who}})
    await log_activity(current_user, "rc_elig_override_cancel", "rc_elig_overrides", oid, SCOPE_AR[o["scope"]])
    return {"ok": True, "message": "أُلغي الاستثناء — عاد القرار للحساب الحازم"}

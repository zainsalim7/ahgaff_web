"""🧭 مسار مركز النتائج للمستوى: الغياب (اعتماد/نشر) ← السعي ← الأدوار (اعتماد فردي/جماعي) ← الإقفال النهائي ← النشر"""
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException

from .deps import get_current_user, get_db, has_permission, log_activity
from .results_center import _collect, _in_view, _need, _view, is_shared, merge_by_name
from services.absence_engine import course_profiles
from services.absence_freeze import freeze_key

router = APIRouter()
STAGES = {"coursework": "السعي", "first": "الدور الأول", "second": "الدور الثاني", "exc": "التصفية"}
ORDER = ("coursework", "first", "second", "exc")


def _now():
    return datetime.now(timezone.utc)


def _who(u):
    return u.get("full_name") or u.get("username", "")


def _approved(s: dict, stage: str) -> bool:
    return s["sheet"]["coursework_locked"] if stage == "coursework" else s["sheet"]["stages"][stage]


def _any(s: dict, stage: str) -> bool:
    """أي شعبة من شُعب المقرر معتمدة (اعتماد جزئي سابق للدمج)"""
    a = s["sheet"].get("any")
    return a[stage] if a else _approved(s, stage)


def _readiness(s: dict, stage: str):
    """None = جاهز للاعتماد · وإلا السبب"""
    rows = s["rows"]
    if stage == "coursework":
        n = sum(1 for r in rows if r["coursework"] is None and r["att_ok"])
        return f"{n} طالب مؤهل بالحضور بلا درجة سعي" if n else None
    prev = ORDER[ORDER.index(stage) - 1]
    if not _approved(s, prev):
        return f"اعتمد {STAGES[prev]} أولاً"
    field, need = {"first": ("first_exam", "eligible"), "second": ("second_exam", "in_second"), "exc": ("exceptional_exam", "in_exc")}[stage]
    n = sum(1 for r in rows if r[need] and r[field] is None)
    return f"{n} طالب بلا درجة {STAGES[stage]}" if n else None


def _missing(s: dict, stage: str) -> int:
    """عدد الطلاب بلا درجة في المرحلة حين يكون نقص الرصد هو المانع الوحيد (يجوز الاعتماد معه بتأكيد صريح)"""
    if stage != "coursework" and not _approved(s, ORDER[ORDER.index(stage) - 1]):
        return 0
    field, need = {"coursework": ("coursework", "att_ok"), "first": ("first_exam", "eligible"), "second": ("second_exam", "in_second"), "exc": ("exceptional_exam", "in_exc")}[stage]
    return sum(1 for r in s["rows"] if r[need] and r[field] is None)


async def _level(db, u, d: dict):
    try:
        level = int(d.get("level"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="اختر المستوى")
    dep, sem = d.get("department_id") or "", d.get("semester_id") or ""
    courses, sheets = await _collect(db, u, dep, level, sem)
    return dep, level, sem, courses, merge_by_name(sheets)  # المقرر متعدد الشُعب وحدة واحدة في الاعتماد


@router.post("/rc/workflow/status")
async def status(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    _view(current_user)
    db = get_db()
    dep, level, sem, _, sheets = await _level(db, current_user, data)
    k = freeze_key(dep, level, sem)
    fz = await db.rc_absence_freeze.find_one({"_id": k}, {"profiles": 0}) or {}
    lock = await db.rc_level_locks.find_one({"_id": k}) or {}
    courses = []
    for s in sheets:
        courses.append({"id": s["course"]["id"], "ids": s["course"]["ids"], "sections": s["course"]["sections"], "name": s["course"]["name"], "students": len(s["rows"]),
                        "stages": {st: {"approved": _approved(s, st), "ready": _readiness(s, st), "missing": _missing(s, st)} for st in ORDER}})
    summary = {st: sum(1 for c in courses if c["stages"][st]["approved"]) for st in ORDER}
    pub = await db.grade_imports.find_one({"source": "results_center", "department_id": dep, "level": level, "semester_id": sem}, sort=[("imported_at", -1)])
    return {"absence": {"frozen": bool(fz.get("frozen")), "at": fz.get("frozen_at"), "by": fz.get("frozen_by", ""), "published": bool(fz.get("published")),
                        "published_at": fz.get("published_at")},
            "final_locked": bool(lock.get("locked")), "final_by": lock.get("by", ""), "courses": courses, "summary": summary, "total": len(courses),
            "results_draft": bool(pub), "results_at": (pub or {}).get("imported_at")}


@router.post("/rc/workflow/absence")
async def absence(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """freeze/unfreeze (rc_approve_absence) · publish/unpublish (rc_publish_absence)"""
    db = get_db()
    act = data.get("action")
    dep, level, sem, courses, sheets = await _level(db, current_user, data)
    k = freeze_key(dep, level, sem)
    fz = await db.rc_absence_freeze.find_one({"_id": k}, {"profiles": 0}) or {}
    if act in ("freeze", "unfreeze") and await db.rc_level_locks.find_one({"_id": k, "locked": True}):
        raise HTTPException(status_code=400, detail="كشوف المستوى مقفلة نهائياً")
    if act in ("freeze", "unfreeze"):
        _need(current_user, "rc_approve_absence", "اعتماد محصلة الغياب")
        if act == "freeze":
            if fz.get("frozen"):
                raise HTTPException(status_code=400, detail="المحصلة معتمدة مسبقاً — فك الاعتماد أولاً لإعادة احتسابها")
            snap = {}
            for c in courses:
                sids = [e["student_id"] async for e in db.enrollments.find({"course_id": str(c["_id"])}, {"student_id": 1}) if e.get("student_id")]
                if is_shared(c):  # مقرر مشترك: محصلة طلاب هذا الموقع فقط
                    from bson import ObjectId
                    keep = {str(s["_id"]) async for s in db.students.find({"_id": {"$in": [ObjectId(x) for x in sids if ObjectId.is_valid(x)]}}, {"department_id": 1, "level": 1}) if _in_view(c, s)}
                    sids = [x for x in sids if x in keep]
                snap[str(c["_id"])] = await course_profiles(db, c, sids) if sids else {}
            await db.rc_absence_freeze.update_one({"_id": k}, {"$set": {"frozen": True, "profiles": snap, "frozen_at": _now().isoformat(), "frozen_by": _who(current_user),
                                                                         "department_id": dep, "level": level, "semester_id": sem}}, upsert=True)
            msg = "تم اعتماد محصلة الغياب وتجميدها — تعديل التحضير بعد الآن لا يغيّر الأهلية حتى يُفك الاعتماد"
        else:
            if fz.get("published"):
                raise HTTPException(status_code=400, detail="أوقف نشر المحصلة أولاً")
            if any(_any(s, "coursework") for s in sheets):
                raise HTTPException(status_code=400, detail="لا يمكن فك اعتماد المحصلة بعد اعتماد السعي في أي مقرر — افتح السعي أولاً")
            await db.rc_absence_freeze.update_one({"_id": k}, {"$set": {"frozen": False}, "$unset": {"profiles": ""}})
            msg = "تم فك اعتماد المحصلة — الغياب يُحسب لحظياً"
    elif act in ("publish", "unpublish"):
        _need(current_user, "rc_publish_absence", "نشر محصلة الغياب")
        if act == "publish" and not fz.get("frozen"):
            raise HTTPException(status_code=400, detail="اعتمد المحصلة أولاً ثم انشرها")
        await db.rc_absence_freeze.update_one({"_id": k}, {"$set": {"published": act == "publish", "published_at": _now().isoformat() if act == "publish" else None,
                                                                     "published_by": _who(current_user)}})
        msg = "تم نشر محصلة الغياب للطلاب" if act == "publish" else "تم إيقاف نشر المحصلة"
    else:
        raise HTTPException(status_code=400, detail="إجراء غير معروف")
    await db.rc_log.insert_one({"course_id": f"level:{k}", "field": f"absence_{act}", "by_name": _who(current_user), "by": current_user.get("id"), "at": _now()})
    await log_activity(current_user, f"rc_absence_{act}", "rc_absence_freeze", k, f"م{level}")
    return {"ok": True, "message": msg}


@router.post("/rc/workflow/stage")
async def stage(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """اعتماد/فتح مرحلة لمقرر أو لكل مقررات المستوى · preview=true للمعاينة"""
    db = get_db()
    st, act, preview = data.get("stage"), data.get("action", "approve"), bool(data.get("preview"))
    if st not in STAGES or act not in ("approve", "reopen"):
        raise HTTPException(status_code=400, detail="مرحلة أو إجراء غير معروف")
    if act == "approve" and not (has_permission(current_user, "rc_approve_stages") or (st == "coursework" and has_permission(current_user, "rc_enter_coursework"))):
        _need(current_user, "rc_approve_stages", "اعتماد مراحل الرصد")
    if act == "reopen" and not (has_permission(current_user, "rc_reopen_stages") or (st == "coursework" and has_permission(current_user, "rc_unlock_coursework"))):
        _need(current_user, "rc_reopen_stages", "فتح مرحلة بعد اعتمادها")
    dep, level, sem, _, sheets = await _level(db, current_user, data)
    if (await db.rc_level_locks.find_one({"_id": freeze_key(dep, level, sem), "locked": True})):
        raise HTTPException(status_code=400, detail="كشوف المستوى مقفلة نهائياً")
    pick = set(data.get("course_ids") or [])
    items = []
    for s in sheets:
        if pick and not pick & set(s["course"]["ids"]):
            continue
        if act == "approve":
            reason = "معتمد مسبقاً" if _approved(s, st) else _readiness(s, st)
        else:
            nxt = ORDER[ORDER.index(st) + 1] if st != "exc" else None
            reason = "غير معتمد" if not _any(s, st) else (f"افتح {STAGES[nxt]} أولاً" if nxt and _any(s, nxt) else None)
        miss = _missing(s, st) if act == "approve" and reason and reason != "معتمد مسبقاً" else 0
        items.append({"id": s["course"]["id"], "ids": s["course"]["ids"], "name": s["course"]["name"], "ok": reason is None or bool(miss and data.get("allow_missing")),
                      "reason": reason, "missing": miss})
    ok = [x for x in items if x["ok"]]
    if preview or not ok:
        return {"preview": True, "items": items, "ok": len(ok), "message": "" if ok else "لا يوجد مقرر جاهز لهذا الإجراء"}
    now, who = _now(), _who(current_user)
    for x in [{"id": cid, "missing": x.get("missing")} for x in ok for cid in x["ids"]]:
        if st == "coursework":
            await db.rc_sheets.update_one({"course_id": x["id"]}, {"$set": {"coursework_locked": act == "approve", "locked_at": now if act == "approve" else None,
                                                                            "locked_by_name": who if act == "approve" else ""}}, upsert=True)
        else:
            await db.rc_sheets.update_one({"course_id": x["id"]}, {"$set": {f"stages.{st}": {"approved": act == "approve", "at": now.isoformat(), "by": who}}}, upsert=True)
        await db.rc_log.insert_one({"course_id": x["id"], "field": f"stage_{st}", "new": act == "approve", "by_name": who, "by": current_user.get("id"), "at": now,
                                    **({"missing": x["missing"]} if x.get("missing") else {})})
    await log_activity(current_user, f"rc_stage_{act}", "rc_sheets", dep, f"{STAGES[st]} · م{level}", {"courses": len(ok)})
    verb = "اعتماد" if act == "approve" else "فتح"
    inc = sum(1 for x in ok if x.get("missing"))
    return {"ok": len(ok), "items": items, "message": f"تم {verb} {STAGES[st]} في {len(ok)} مقرر" + (f" (منها {inc} برصد غير مكتمل)" if inc else "") + (f" · لم يتم في {len(items) - len(ok)}" if len(items) > len(ok) else "")}


@router.post("/rc/workflow/final-lock")
async def final_lock(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    _need(current_user, "rc_final_lock", "الإقفال النهائي")
    db = get_db()
    dep, level, sem, _, sheets = await _level(db, current_user, data)
    locked = bool(data.get("locked"))
    if locked:
        missing = [s["course"]["name"] for s in sheets if not (s["sheet"]["coursework_locked"] and s["sheet"]["stages"]["first"])]
        if missing:
            raise HTTPException(status_code=400, detail="اعتمد السعي والدور الأول أولاً في: " + "، ".join(missing[:8]))
    await db.rc_level_locks.update_one({"_id": freeze_key(dep, level, sem)}, {"$set": {"locked": locked, "at": _now().isoformat(), "by": _who(current_user)}}, upsert=True)
    await log_activity(current_user, "rc_final_lock" if locked else "rc_final_unlock", "rc_level_locks", dep, f"م{level}")
    return {"ok": True, "message": "تم الإقفال النهائي لكشوف المستوى" if locked else "تم فك الإقفال النهائي"}


@router.get("/rc/my-absence")
async def my_absence(current_user: dict = Depends(get_current_user)):
    """للطالب: المحصلة النهائية المنشورة لمقرراته"""
    from bson import ObjectId
    db = get_db()
    st = await db.students.find_one({"user_id": str(current_user.get("id") or "")}, {"_id": 1})
    if not st:
        return {"items": []}
    sid = str(st["_id"])
    out = []
    async for f in db.rc_absence_freeze.find({"published": True, "frozen": True}):
        for cid, profs in (f.get("profiles") or {}).items():
            p = profs.get(sid)
            if not p:
                continue
            c = await db.courses.find_one({"_id": ObjectId(cid)}, {"name": 1, "code": 1}) if ObjectId.is_valid(cid) else None
            out.append({"course_id": cid, "course_name": (c or {}).get("name", ""), "code": (c or {}).get("code", ""), "published_at": f.get("published_at"),
                        **{k: p.get(k) for k in ("pct_unexcused", "pct_excused", "pct_total", "outcome", "outcome_ar", "status_ar")}})
    return {"items": out}

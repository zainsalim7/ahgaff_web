"""⛔ حجب نتيجة الطالب الوافد المتعثر في رسوم التغذية — القائمة تُزامَن كاملة من نظام الوافدين (منع عرض فقط)"""
import hmac
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, Header, HTTPException

from .deps import get_current_user, get_db, has_permission, log_activity
from .prep_leave import _user_scope

router = APIRouter()
REASON = "feeding_arrears"
DEFAULTS = {"enabled": True, "months": 3, "message": "نتيجتك محجوبة لوجود متأخرات تغذية تزيد عن {n} أشهر — يرجى مراجعة إدارة شؤون الوافدين"}
STALE_HOURS = 36


def _now():
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


async def _cfg(db) -> dict:
    d = await db.result_block_settings.find_one({"_id": REASON}) or {}
    return {**DEFAULTS, **{k: d[k] for k in DEFAULTS if d.get(k) is not None}, "last_sync": d.get("last_sync")}


async def student_block(db, student: dict) -> Optional[str]:
    """رسالة الحجب إن كان الطالب محجوباً وغير مستثنى والقاعدة مفعّلة"""
    sid = str((student or {}).get("_id") or "")
    if not sid or not await db.result_blocks.find_one({"student_db_id": sid, "reason": REASON, "active": True}, {"_id": 1}):
        return None
    cfg = await _cfg(db)
    if not cfg["enabled"] or await db.result_block_exempt.find_one({"_id": sid, "active": True}, {"_id": 1}):
        return None
    return cfg["message"].replace("{n}", str(cfg["months"]))


def _service(authorization: Optional[str] = Header(None)):
    secret = os.environ.get("RESULT_BLOCKS_SECRET")
    if not secret:
        raise HTTPException(status_code=503, detail="RESULT_BLOCKS_SECRET غير مُهيّأ")
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token or not hmac.compare_digest(token, secret):
        raise HTTPException(status_code=401, detail="unauthorized")


@router.get("/internal/result-blocks/config", dependencies=[Depends(_service)])
async def internal_config():
    cfg = await _cfg(get_db())
    return {"reason": REASON, "enabled": cfg["enabled"], "months": cfg["months"]}


@router.post("/internal/result-blocks/sync", dependencies=[Depends(_service)])
async def internal_sync(data: dict = Body(...)):
    """القائمة كاملة (replace) بأرقام القيد · القائمة الفارغة تُرفض إلا مع confirm_empty=true"""
    if data.get("reason") != REASON:
        raise HTTPException(status_code=400, detail="unknown reason")
    ids = data.get("student_ids")
    if not isinstance(ids, list):
        raise HTTPException(status_code=400, detail="student_ids must be a list")
    regs = list(dict.fromkeys(str(x).strip() for x in ids if str(x or "").strip()))
    if not regs and data.get("confirm_empty") is not True:
        raise HTTPException(status_code=400, detail="empty list rejected — send confirm_empty=true to lift all blocks")
    db = get_db()
    found = {str(s.get("student_id")).strip(): str(s["_id"]) async for s in db.students.find({"student_id": {"$in": regs}}, {"student_id": 1})}
    unmatched = [r for r in regs if r not in found]
    if regs and not found:
        raise HTTPException(status_code=400, detail="no student_ids matched any student — list not applied")
    now, sync_id = _now(), uuid.uuid4().hex
    for reg, sid in found.items():
        await db.result_blocks.update_one({"student_db_id": sid, "reason": REASON}, {"$set": {"reg_no": reg, "active": True, "synced_at": now, "sync_id": sync_id},
                                                                                 "$setOnInsert": {"first_blocked_at": now}}, upsert=True)
    await db.result_blocks.update_many({"reason": REASON, "active": True, "sync_id": {"$ne": sync_id}}, {"$set": {"active": False, "lifted_at": now}})
    last = {"at": now, "received": len(regs), "blocked": len(found), "unmatched": unmatched[:200], "unmatched_count": len(unmatched)}
    await db.result_block_settings.update_one({"_id": REASON}, {"$set": {"last_sync": last}}, upsert=True)
    await db.result_block_syncs.insert_one({"reason": REASON, **last})
    cfg = await _cfg(db)
    return {"blocked": len(found), "unmatched": unmatched, "enabled": cfg["enabled"], "months": cfg["months"], "synced_at": now.isoformat()}


def _view(user: dict):
    if not (has_permission(user, "view_results") or has_permission(user, "manage_results")):
        raise HTTPException(status_code=403, detail="غير مصرح لك — تتطلب صلاحية «عرض النتائج»")


def _manage(user: dict):
    if not has_permission(user, "manage_results"):
        raise HTTPException(status_code=403, detail="غير مصرح لك — تتطلب صلاحية «إدارة النتائج»")


@router.get("/results/blocks")
async def list_blocks(current_user: dict = Depends(get_current_user)):
    _view(current_user)
    db = get_db()
    sc = await _user_scope(db, current_user)
    cfg = await _cfg(db)
    blocks = {b["student_db_id"]: b async for b in db.result_blocks.find({"reason": REASON, "active": True})}
    exempt = {e["_id"]: e async for e in db.result_block_exempt.find({"active": True})}
    oids = [ObjectId(x) for x in {*blocks, *exempt} if ObjectId.is_valid(x)]
    studs = {str(s["_id"]): s async for s in db.students.find({"_id": {"$in": oids}}, {"full_name": 1, "student_id": 1, "department_id": 1, "level": 1})}
    deps = {str(d["_id"]): d.get("name", "") async for d in db.departments.find({}, {"name": 1})}
    items = []
    for sid in {*blocks, *exempt}:
        s, e = studs.get(sid) or {}, exempt.get(sid)
        if sc is not None and str(s.get("department_id") or "") not in sc["deps"]:
            continue
        items.append({"student_db_id": sid, "name": s.get("full_name", ""), "reg_no": str(s.get("student_id") or (blocks.get(sid) or {}).get("reg_no") or ""),
                      "department": deps.get(str(s.get("department_id") or ""), ""), "level": s.get("level"), "in_list": sid in blocks,
                      "synced_at": _iso((blocks.get(sid) or {}).get("synced_at")), "exempt": bool(e),
                      "exempt_note": (e or {}).get("note", ""), "exempt_by_name": (e or {}).get("by_name", ""), "exempt_at": _iso((e or {}).get("at"))})
    items.sort(key=lambda x: (x["exempt"], x["name"]))
    last = cfg.pop("last_sync") or None
    at = (last or {}).get("at")
    if isinstance(at, datetime) and at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    hours = round((_now() - at).total_seconds() / 3600, 1) if isinstance(at, datetime) else None
    return {**cfg, "items": items, "blocked_now": sum(1 for i in items if i["in_list"] and not i["exempt"]) if cfg["enabled"] else 0,
            "last_sync": {**last, "at": _iso(at), "hours_ago": hours} if last else None,
            "stale": bool(cfg["enabled"] and blocks and (hours is None or hours > STALE_HOURS)), "stale_hours": STALE_HOURS,
            "secret_configured": bool(os.environ.get("RESULT_BLOCKS_SECRET")), "can_manage": has_permission(current_user, "manage_results"), "can_settings": sc is None and has_permission(current_user, "manage_results")}


@router.put("/results/blocks/settings")
async def put_block_settings(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    _manage(current_user)
    db = get_db()
    if await _user_scope(db, current_user) is not None:
        raise HTTPException(status_code=403, detail="إعدادات الحجب للجامعة كلها — خارج نطاقك")
    try:
        months = int(data.get("months"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="عدد الأشهر رقم صحيح")
    msg = str(data.get("message") or "").strip()
    if not (1 <= months <= 24) or not msg:
        raise HTTPException(status_code=400, detail="عدد الأشهر بين 1 و24، ونص الرسالة مطلوب")
    vals = {"enabled": bool(data.get("enabled")), "months": months, "message": msg}
    await db.result_block_settings.update_one({"_id": REASON}, {"$set": {**vals, "updated_at": _now(), "updated_by_name": current_user.get("full_name", "")}}, upsert=True)
    await log_activity(current_user, "result_blocks_settings", "result_block_settings", REASON, "", vals)
    return {"message": "تم حفظ إعدادات حجب التغذية" + ("" if vals["enabled"] else " — القاعدة معطّلة والجميع يرى نتائجه"), **vals}


@router.post("/results/blocks/exempt")
async def set_exempt(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """استثناء يدوي محفوظ منفصلاً عن القائمة — لا تمسحه المزامنة"""
    _manage(current_user)
    db = get_db()
    sid = str(data.get("student_db_id") or "")
    s = await db.students.find_one({"_id": ObjectId(sid)}, {"full_name": 1, "department_id": 1}) if ObjectId.is_valid(sid) else None
    if not s:
        raise HTTPException(status_code=404, detail="الطالب غير موجود")
    sc = await _user_scope(db, current_user)
    if sc is not None and str(s.get("department_id") or "") not in sc["deps"]:
        raise HTTPException(status_code=403, detail="هذا الطالب خارج نطاقك")
    on = bool(data.get("exempt"))
    if on:
        note = str(data.get("note") or "").strip()
        if not note:
            raise HTTPException(status_code=400, detail="اكتب سبب الاستثناء")
        await db.result_block_exempt.update_one({"_id": sid}, {"$set": {"active": True, "note": note, "by": current_user.get("id"), "by_name": current_user.get("full_name", ""), "at": _now()}}, upsert=True)
    else:
        await db.result_block_exempt.update_one({"_id": sid}, {"$set": {"active": False, "removed_by_name": current_user.get("full_name", ""), "removed_at": _now()}})
    await log_activity(current_user, "result_block_exempt" if on else "result_block_unexempt", "result_block_exempt", sid, s.get("full_name", ""), {"note": data.get("note", "")})
    return {"exempt": on, "message": f"تم استثناء {s.get('full_name', '')} من الحجب" if on else f"أُلغي استثناء {s.get('full_name', '')}"}

"""⛔ حجب عرض نتيجة الطالب: متأخرات تغذية الوافدين (تُجلب بزر المزامنة، استبدال كامل) + حجب/رفع يدوي من الإدارة — منع عرض فقط"""
import asyncio
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

import httpx
from bson import ObjectId
from fastapi import APIRouter, Body, Depends, HTTPException

from .deps import get_current_user, get_db, has_permission, log_activity
from .prep_leave import _user_scope as _base_scope

router = APIRouter()
REASON = "feeding_arrears"
DEFAULTS = {"enabled": True, "feed_enabled": True, "manual_enabled": True, "months": 3,
            "message": "نتيجتك محجوبة لوجود متأخرات تغذية ({n} أشهر فأكثر) — يرجى مراجعة إدارة شؤون الوافدين",
            "manual_message": "نتيجتك محجوبة — يرجى مراجعة الإدارة",
            "notify_message": "عليك متأخرات تغذية، وستُحجب نتيجتك ما لم تسدد — يرجى مراجعة إدارة شؤون الوافدين"}
NOTIFY_TITLE = "تنبيه: حجب النتيجة"
_BG: set = set()
STALE_HOURS = 36
FEED_URL = "https://api.wafideen.ahgaff.net/api/internal/feeding-arrears"
ACTIONS = ("block", "lift", "auto")


def _now():
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


async def _doc(db) -> dict:
    return await db.result_block_settings.find_one({"_id": REASON}) or {}


def _cfg(d: dict) -> dict:
    return {**DEFAULTS, **{k: d[k] for k in DEFAULTS if d.get(k) is not None}}


def _state(b: dict, cfg: dict, status: Optional[str] = None) -> str:
    """lifted: رفعته الإدارة · manual: حجبته الإدارة · arrears: متأخراته بلغت الحد · arrears_off / manual_off: كان سيُحجب لكن هذا النوع من الحجب موقوف · exempt: خريج لا يُحجب بالمتأخرات · clear: غير محجوب"""
    if b.get("lifted"):
        return "lifted"
    man_off = False
    if b.get("manual"):
        if cfg.get("manual_enabled", True):
            return "manual"
        man_off = True  # حجب الإدارة مرفوع: يعود الطالب لحكم المتأخرات
    m = b.get("arrears_months")
    if not (b.get("in_feed") and isinstance(m, (int, float)) and m >= cfg["months"]):
        return "manual_off" if man_off else "clear"
    if status == "graduated":
        return "manual_off" if man_off else "exempt"
    return "arrears" if cfg.get("feed_enabled", True) else "manual_off" if man_off else "arrears_off"


async def student_block(db, student: dict) -> Optional[str]:
    """رسالة الحجب إن كان الطالب محجوباً فعلياً والقاعدة مفعّلة"""
    sid = str((student or {}).get("_id") or "")
    b = await db.result_blocks.find_one({"student_db_id": sid, "reason": REASON}) if sid else None
    if not b:
        return None
    cfg = _cfg(await _doc(db))
    st = _state(b, cfg, student.get("status")) if cfg["enabled"] else "clear"
    if st == "arrears":
        return cfg["message"].replace("{n}", str(cfg["months"]))
    return cfg["manual_message"] if st == "manual" else None


async def _feed_key(db) -> Optional[str]:
    """المفتاح المُدخل من الموقع أولاً، وإلا مفتاح البيئة"""
    return (await _doc(db)).get("feed_key") or os.environ.get("WAFIDEEN_FEEDING_KEY")


async def _feed_url(db) -> str:
    return (await _doc(db)).get("feed_url") or os.environ.get("WAFIDEEN_FEEDING_URL") or FEED_URL


async def _fetch_feed() -> dict:
    """يجلب متأخرات التغذية من نظام الوافدين — يرفع HTTPException برسالة واضحة عند أي فشل"""
    url, key = await _feed_url(get_db()), await _feed_key(get_db())
    if not key:
        raise HTTPException(status_code=400, detail="مفتاح المزامنة مع نظام الوافدين غير مُدخل — يدخله مدير النظام من «الإعدادات»")
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(url, headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as e:
        raise HTTPException(status_code=400, detail=f"تعذر الاتصال بنظام الوافدين ({type(e).__name__}) — لم يتغير شيء")
    if r.status_code != 200:
        why = {401: "مفتاح المزامنة خاطئ أو تغيّر في نظام الوافدين — حدّثه", 503: "لا مفتاح مضبوط في نظام الوافدين"}.get(r.status_code, "خطأ من نظام الوافدين")
        raise HTTPException(status_code=400, detail=f"{why} (رمز {r.status_code}) — لم يتغير شيء")
    try:
        data = r.json()
    except ValueError:
        data = None
    if not isinstance(data, dict) or data.get("reason") != REASON or not isinstance(data.get("students"), list):
        raise HTTPException(status_code=400, detail="رد نظام الوافدين بصيغة غير متوقعة — لم يتغير شيء")
    return data


def _parse(items: list) -> dict:
    out: dict = {}
    for i, x in enumerate(items):
        try:
            reg, m = str(x["student_id"] or "").strip(), int(x["arrears_months"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"بيانات غير صالحة من نظام الوافدين في السطر {i + 1} — لم يتغير شيء")
        if not reg or m < 0:
            raise HTTPException(status_code=400, detail=f"بيانات غير صالحة من نظام الوافدين في السطر {i + 1} — لم يتغير شيء")
        out[reg] = {"arrears_months": m}
    return out


@router.post("/results/blocks/sync")
async def sync_now(current_user: dict = Depends(get_current_user)):
    """زر المزامنة: يجلب القائمة من الوافدين ويطبّقها استبدالاً كاملاً · الفارغة أو الفاشلة لا تغيّر شيئاً · قرار الحجب هنا بحسب الحد"""
    db = get_db()
    await _full(db, current_user)
    data = await _fetch_feed()
    feed = _parse(data["students"])
    if not feed:
        raise HTTPException(status_code=400, detail="وصلت قائمة فارغة من نظام الوافدين — لم يتغير شيء")
    found = {str(s.get("student_id")).strip(): str(s["_id"]) async for s in db.students.find({"student_id": {"$in": list(feed)}}, {"student_id": 1})}
    unmatched = [r for r in feed if r not in found]
    if not found:
        raise HTTPException(status_code=400, detail=f"لم يطابق أي رقم جامعي من الوافدين ({len(feed)}) رقم قيد عندنا — لم يتغير شيء")
    cfg = _cfg(await _doc(db))
    now, sync_id = _now(), uuid.uuid4().hex
    for reg, sid in found.items():
        await db.result_blocks.update_one({"student_db_id": sid, "reason": REASON}, {"$set": {"reg_no": reg, "in_feed": True, **feed[reg], "synced_at": now, "sync_id": sync_id}}, upsert=True)
    gone = await db.result_blocks.update_many({"reason": REASON, "in_feed": True, "sync_id": {"$ne": sync_id}}, {"$set": {"in_feed": False, "arrears_months": None, "left_feed_at": now}})
    hit = sum(1 for r in found if feed[r]["arrears_months"] >= cfg["months"])
    last = {"at": now, "received": len(feed), "matched": len(found), "over_limit": hit, "unmatched": unmatched[:200], "unmatched_count": len(unmatched),
            "generated_at": data.get("generated_at"), "by_name": current_user.get("full_name", "")}
    await db.result_block_settings.update_one({"_id": REASON}, {"$set": {"last_sync": last}}, upsert=True)
    await db.result_block_syncs.insert_one({"reason": REASON, **last})
    await log_activity(current_user, "result_blocks_sync", "result_blocks", REASON, "", {"received": len(feed), "matched": len(found)})
    msg = f"تمت المزامنة: وصل {len(feed)} طالب · طابق {len(found)} · بلغ حد الحجب {hit} · خرج من القائمة {gone.modified_count}"
    return {"matched": len(found), "over_limit": hit, "removed": gone.modified_count, "unmatched": unmatched, "message": msg + (f" · لم يطابق {len(unmatched)}" if unmatched else "")}


async def _user_scope(db, user: dict):
    """نطاق الحجب: موظف «إدارة حجب النتائج» غير المربوط بكلية أو قسم يعمل على الجامعة كلها (في الحجب فقط)"""
    if has_permission(user, "manage_result_blocks") and not any(user.get(k) for k in ("faculty_id", "faculty_ids", "department_id", "department_ids")):
        return None
    return await _base_scope(db, user)


def _can(user: dict) -> bool:
    return has_permission(user, "manage_results") or has_permission(user, "manage_result_blocks")


def _view(user: dict):
    if not (has_permission(user, "view_results") or _can(user)):
        raise HTTPException(status_code=403, detail="غير مصرح لك — تتطلب صلاحية «عرض النتائج»")


def _manage(user: dict):
    if not _can(user):
        raise HTTPException(status_code=403, detail="غير مصرح لك — تتطلب صلاحية «إدارة حجب النتائج» أو «إدارة النتائج»")


async def _full(db, user: dict):
    _manage(user)
    if await _user_scope(db, user) is not None:
        raise HTTPException(status_code=403, detail="هذا الإجراء للجامعة كلها — خارج نطاقك")


def _row(sid: str, s: dict, b: dict, cfg: dict, deps: dict) -> dict:
    st = _state(b, cfg, s.get("status")) if b else "clear"
    return {"student_db_id": sid, "name": s.get("full_name", ""), "reg_no": str(s.get("student_id") or b.get("reg_no") or ""),
            "department": (deps.get(str(s.get("department_id") or "")) or {}).get("name", ""), "department_id": str(s.get("department_id") or ""),
            "faculty_id": (deps.get(str(s.get("department_id") or "")) or {}).get("faculty_id", ""), "level": s.get("level"), "status": s.get("status") or "active",
            "in_feed": bool(b.get("in_feed")), "arrears_months": b.get("arrears_months"), "synced_at": _iso(b.get("synced_at")),
            "manual": bool(b.get("manual")), "lifted": bool(b.get("lifted")), "state": st, "blocked": cfg["enabled"] and st in ("arrears", "manual"),
            "notified_at": _iso(b.get("notified_at")), "notified_count": b.get("notified_count", 0), "by_name": b.get("by_name", ""), "note": b.get("note", ""), "acted_at": _iso(b.get("acted_at"))}


@router.get("/results/blocks")
async def list_blocks(q: str = "", state: str = "", source: str = "", status: str = "", months_min: Optional[int] = None, page: int = 1, limit: int = 50,
                      faculty_id: str = "", department_id: str = "", level: str = "", ids_only: bool = False,
                      current_user: dict = Depends(get_current_user)):
    """state: blocked|lifted|clear · source: feed|manual · status: الحالة الأكاديمية للطالب"""
    _view(current_user)
    db = get_db()
    sc = await _user_scope(db, current_user)
    d = await _doc(db)
    cfg = _cfg(d)
    blocks = {b["student_db_id"]: b async for b in db.result_blocks.find({"reason": REASON, "$or": [{"in_feed": True}, {"manual": True}, {"lifted": True}]})}
    studs = {str(s["_id"]): s async for s in db.students.find({"_id": {"$in": [ObjectId(x) for x in blocks if ObjectId.is_valid(x)]}},
                                                              {"full_name": 1, "student_id": 1, "department_id": 1, "level": 1, "status": 1})}
    deps = {str(x["_id"]): {"name": x.get("name", ""), "faculty_id": str(x.get("faculty_id") or "")} async for x in db.departments.find({}, {"name": 1, "faculty_id": 1})}
    rows = [_row(sid, studs.get(sid) or {}, b, cfg, deps) for sid, b in blocks.items()
            if sc is None or str((studs.get(sid) or {}).get("department_id") or "") in sc["deps"]]
    counts = {"total": len(rows), "blocked": sum(r["blocked"] for r in rows), "lifted": sum(r["lifted"] for r in rows),
              "feed": sum(r["in_feed"] for r in rows), "manual": sum(r["manual"] for r in rows)}
    statuses = sorted({r["status"] for r in rows})
    facs = {str(x["_id"]): x.get("name", "") async for x in db.faculties.find({}, {"name": 1})}
    opts = {"faculties": sorted(({"id": f, "name": facs.get(f, "")} for f in {r["faculty_id"] for r in rows} if f), key=lambda x: x["name"]),
            "departments": sorted(({"id": i, "name": n, "faculty_id": f} for i, n, f in {(r["department_id"], r["department"], r["faculty_id"]) for r in rows} if i), key=lambda x: x["name"]),
            "levels": sorted({str(r["level"]) for r in rows if r["level"] not in (None, "")})}
    qq = q.strip()
    rows = [r for r in rows if (not qq or qq in r["name"] or qq in r["reg_no"])
            and (not state or (r["blocked"] if state == "blocked" else r["lifted"] if state == "lifted" else not r["blocked"] and not r["lifted"]))
            and (not source or (r["in_feed"] if source == "feed" else r["manual"]))
            and (not status or r["status"] == status)
            and (not faculty_id or r["faculty_id"] == faculty_id) and (not department_id or r["department_id"] == department_id)
            and (not level or str(r["level"]) == level)
            and (months_min is None or (r["arrears_months"] or 0) >= months_min)]
    rows.sort(key=lambda r: (not r["blocked"], -(r["arrears_months"] or 0), r["name"]))
    if ids_only:  # «تحديد الكل» عبر كل الصفحات المطابقة للفلاتر
        return {"ids": [r["student_db_id"] for r in rows], "total": len(rows)}
    limit = max(1, min(limit, 500))
    last = d.get("last_sync")
    at = (last or {}).get("at")
    if isinstance(at, datetime) and at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    hours = round((_now() - at).total_seconds() / 3600, 1) if isinstance(at, datetime) else None
    full = sc is None and _can(current_user)
    return {**cfg, "items": rows[(page - 1) * limit: page * limit], "total": len(rows), "page": page, "pages": max(1, -(-len(rows) // limit)), "counts": counts, "statuses": statuses, "options": opts,
            "last_sync": {**last, "at": _iso(at), "hours_ago": hours} if last else None,
            "stale": bool(cfg["enabled"] and cfg["feed_enabled"] and counts["feed"] and (hours is None or hours > STALE_HOURS)), "stale_hours": STALE_HOURS,
            "key_configured": bool(d.get("feed_key") or os.environ.get("WAFIDEEN_FEEDING_KEY")),
            "feed_url": d.get("feed_url") or os.environ.get("WAFIDEEN_FEEDING_URL") or FEED_URL, "key_set_at": _iso(d.get("feed_key_at")), "key_set_by_name": d.get("feed_key_by_name", ""),
            "can_manage": _can(current_user), "can_settings": full, "can_key": current_user.get("role") == "admin"}


@router.get("/results/blocks/search")
async def search_students(q: str, current_user: dict = Depends(get_current_user)):
    """بحث بالاسم أو رقم القيد لإضافة طالب للحجب من الموقع"""
    _manage(current_user)
    db = get_db()
    qq = q.strip()
    if len(qq) < 2:
        return {"items": []}
    sc = await _user_scope(db, current_user)
    flt: dict = {"$or": [{"full_name": {"$regex": re.escape(qq)}}, {"student_id": {"$regex": "^" + re.escape(qq)}}]}
    if sc is not None:
        flt["department_id"] = {"$in": list(sc["deps"])}
    studs = await db.students.find(flt, {"full_name": 1, "student_id": 1, "department_id": 1, "level": 1, "status": 1}).sort("full_name", 1).to_list(25)
    ids = [str(s["_id"]) for s in studs]
    blocks = {b["student_db_id"]: b async for b in db.result_blocks.find({"reason": REASON, "student_db_id": {"$in": ids}})}
    deps = {str(x["_id"]): {"name": x.get("name", ""), "faculty_id": str(x.get("faculty_id") or "")} async for x in db.departments.find({}, {"name": 1, "faculty_id": 1})}
    cfg = _cfg(await _doc(db))
    return {"items": [_row(str(s["_id"]), s, blocks.get(str(s["_id"])) or {}, cfg, deps) for s in studs]}


@router.post("/results/blocks/action")
async def block_action(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """block: حجب من الإدارة · lift: رفع الحجب (من الوافدين: يبقى مرفوعاً مهما وصل · من الموقع فقط: يخرج من القائمة) · auto: إعادة الطالب لحكم بيانات التغذية — فردي أو جماعي"""
    _manage(current_user)
    db = get_db()
    action = data.get("action")
    ids = list(dict.fromkeys(str(x) for x in data.get("student_db_ids") or [] if ObjectId.is_valid(str(x))))
    if action not in ACTIONS or not ids:
        raise HTTPException(status_code=400, detail="اختر طالباً واحداً على الأقل وإجراءً صحيحاً")
    sc = await _user_scope(db, current_user)
    studs = {str(s["_id"]): s async for s in db.students.find({"_id": {"$in": [ObjectId(x) for x in ids]}}, {"student_id": 1, "department_id": 1})}
    ok = [x for x in ids if x in studs and (sc is None or str(studs[x].get("department_id") or "") in sc["deps"])]
    if not ok:
        raise HTTPException(status_code=403, detail="الطلاب المحددون خارج نطاقك أو غير موجودين")
    cfg = _cfg(await _doc(db))
    old = {b["student_db_id"]: b async for b in db.result_blocks.find({"reason": REASON, "student_db_id": {"$in": ok}})}
    already = sum(1 for x in ok if _state(old.get(x) or {}, cfg) == "arrears") if action == "block" else 0
    flags = {"block": {"manual": True, "lifted": False}, "lift": {"manual": False, "lifted": True}, "auto": {"manual": False, "lifted": False}}[action]
    stamp = {"by": current_user.get("id"), "by_name": current_user.get("full_name", ""), "acted_at": _now(), "note": str(data.get("note") or "").strip()}
    for x in ok:
        await db.result_blocks.update_one({"student_db_id": x, "reason": REASON}, {"$set": {**flags, **({"lifted": False} if action == "lift" and not (old.get(x) or {}).get("in_feed") else {}), **stamp}, "$setOnInsert": {"reg_no": str(studs[x].get("student_id") or ""), "in_feed": False}}, upsert=True)
    await log_activity(current_user, f"result_block_{action}", "result_blocks", ",".join(ok[:20]), "", {"count": len(ok), "note": stamp["note"]})
    msg = {"block": f"تم حجب نتيجة {len(ok)} طالب", "lift": f"تم رفع الحجب عن {len(ok)} طالب", "auto": f"عاد {len(ok)} طالب لحكم بيانات التغذية"}[action]
    if already:
        msg += f" — {already} منهم محجوب أصلاً من الوافدين، فسُجّل أنه مطلوب من الإدارة أيضاً دون تكرار"
    if len(ok) < len(ids):
        msg += f" · تُجوهل {len(ids) - len(ok)} خارج نطاقك"
    return {"done": len(ok), "already_from_feed": already, "skipped": len(ids) - len(ok), "message": msg}


@router.post("/results/blocks/notify")
async def notify_selected(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """إشعار يدوي للطلاب المحددين بأن نتيجتهم ستُحجب — يُتجاوز المحجوب من الإدارة يدوياً ومن ليس له حساب"""
    _manage(current_user)
    db = get_db()
    ids = list(dict.fromkeys(str(x) for x in data.get("student_db_ids") or [] if ObjectId.is_valid(str(x))))
    if not ids:
        raise HTTPException(status_code=400, detail="اختر طالباً واحداً على الأقل")
    sc = await _user_scope(db, current_user)
    cfg = _cfg(await _doc(db))
    blocks = {b["student_db_id"]: b async for b in db.result_blocks.find({"reason": REASON, "student_db_id": {"$in": ids}})}
    studs = {str(s["_id"]): s async for s in db.students.find({"_id": {"$in": [ObjectId(x) for x in ids]}}, {"user_id": 1, "department_id": 1})}
    ok = [x for x in ids if x in studs and (sc is None or str(studs[x].get("department_id") or "") in sc["deps"])]
    manual = [x for x in ok if _state(blocks.get(x) or {}, cfg) == "manual"]
    send = [x for x in ok if x not in manual and studs[x].get("user_id")]
    if not send:
        raise HTTPException(status_code=400, detail="لا أحد من المحددين يمكن إشعاره (محجوب من الإدارة، أو بلا حساب في التطبيق، أو خارج نطاقك)")
    uids = [str(studs[x]["user_id"]) for x in send]
    body, now = cfg["notify_message"], _now()
    payload = {"type": "results", "route": "/results"}
    await db.notifications.insert_many([{"user_id": u, "title": NOTIFY_TITLE, "message": body, "type": "results", "data": payload, "is_read": False, "created_at": now.isoformat()} for u in uids])
    await db.result_blocks.update_many({"reason": REASON, "student_db_id": {"$in": send}}, {"$set": {"notified_at": now, "notified_by_name": current_user.get("full_name", "")}, "$inc": {"notified_count": 1}})
    tok = await db.fcm_tokens.find({"user_id": {"$in": uids}}, {"token": 1, "user_id": 1}).to_list(None)
    tokens = list({t["token"] for t in tok if t.get("token")})
    if tokens:
        from services.firebase_service import send_notification_to_many
        t = asyncio.create_task(send_notification_to_many(tokens, NOTIFY_TITLE, body, payload))
        _BG.add(t)
        t.add_done_callback(_BG.discard)
    await log_activity(current_user, "result_blocks_notify", "result_blocks", ",".join(send[:20]), "", {"count": len(send)})
    with_dev = len({t["user_id"] for t in tok})
    msg = f"أُرسل الإشعار إلى {len(send)} طالب (يظهر في إشعارات التطبيق) — {with_dev} منهم لديه جهاز مسجّل للتنبيه الفوري"
    skipped = len(ids) - len(send)
    return {"sent": len(send), "with_device": with_dev, "skipped_manual": len(manual), "skipped": skipped,
            "message": msg + (f" · تُجوهل {skipped} (محجوب من الإدارة: {len(manual)}، والباقي بلا حساب أو خارج نطاقك)" if skipped else "")}


@router.put("/results/blocks/settings")
async def put_block_settings(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    await _full(db, current_user)
    try:
        months = int(data.get("months"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="عدد الأشهر رقم صحيح")
    msg, mmsg = str(data.get("message") or "").strip(), str(data.get("manual_message") or "").strip()
    if not (1 <= months <= 24) or not msg or not mmsg:
        raise HTTPException(status_code=400, detail="عدد الأشهر بين 1 و24، ونصّا الرسالتين مطلوبان")
    vals = {"enabled": bool(data.get("enabled")), "months": months, "message": msg, "manual_message": mmsg}
    for k in ("feed_enabled", "manual_enabled"):
        if data.get(k) is not None:
            vals[k] = bool(data[k])
    if str(data.get("notify_message") or "").strip():
        vals["notify_message"] = str(data["notify_message"]).strip()
    await db.result_block_settings.update_one({"_id": REASON}, {"$set": {**vals, "updated_at": _now(), "updated_by_name": current_user.get("full_name", "")}}, upsert=True)
    await log_activity(current_user, "result_blocks_settings", "result_block_settings", REASON, "", vals)
    cfg = _cfg(await _doc(db))
    feed_on, man_on = cfg["feed_enabled"], cfg["manual_enabled"]
    tail = (" — الحجب معطّل والجميع يرى نتائجه" if not vals["enabled"] or not (feed_on or man_on) else "" if feed_on and man_on
            else " — حجب الوافدين مرفوع، وحجب الإدارة سارٍ" if man_on else " — حجب الإدارة مرفوع، وحجب الوافدين سارٍ")
    return {**vals, "feed_enabled": feed_on, "manual_enabled": man_on, "message": "تم حفظ الإعدادات" + tail}


@router.put("/results/blocks/key")
async def put_feed_key(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """مدير النظام فقط: إدخال/تغيير مفتاح مزامنة الوافدين — لا يُعاد عرضه أبداً"""
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="إدخال مفتاح المزامنة لمدير النظام فقط")
    key, url = str(data.get("key") or "").strip(), str(data.get("url") or "").strip()
    if not key and not url:
        raise HTTPException(status_code=400, detail="أدخل المفتاح أو الرابط")
    if key and (len(key) < 8 or any(c.isspace() for c in key)):
        raise HTTPException(status_code=400, detail="المفتاح قصير أو فيه مسافات")
    if url and (not url.startswith("https://") or any(c.isspace() for c in url)):
        raise HTTPException(status_code=400, detail="الرابط يجب أن يبدأ بـ https:// وبلا مسافات")
    vals: dict = {"feed_url": url} if url else {}
    if key:
        vals.update({"feed_key": key, "feed_key_at": _now(), "feed_key_by_name": current_user.get("full_name", "")})
    await get_db().result_block_settings.update_one({"_id": REASON}, {"$set": vals}, upsert=True)
    await log_activity(current_user, "result_blocks_key_set", "result_block_settings", REASON, "", {})
    return {"message": "تم الحفظ — جرّب زر «مزامنة متأخرات التغذية»"}

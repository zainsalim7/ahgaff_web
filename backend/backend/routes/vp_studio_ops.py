"""🎥 مدير الأستوديو + المونتاج: لوحة اليوم، متابعة الإنجاز، ملاحظات للمدرس (اطلاع فقط)، تقييم داخلي، سجل الانقطاعات أثناء التصوير،
التسليم للمونتاج وصفحة المونتاج وملف العلامات. البيانات الداخلية في vp_session_ops — لا تصل للمدرس أبداً."""
import uuid
from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from .deps import get_current_user, get_db, has_permission, log_activity
from .video_production import (UserRole, SessionIn, _contract, _create_session, my_studios, studio_allowed, _flow, _hist, _in_scope, _my_tids, _now, _oid, _scope_q, _sess_out, _settings, _teacher_user_ids, notify_users)

router = APIRouter(prefix="/video-production", tags=["الإنتاج المرئي - الأستوديو والمونتاج"])
P_MGR, P_EDIT, P_STUDIO = "vp_studio_manager", "vp_editor", "vp_studio"
KINDS = {"alert": "تنبيه", "tech": "ملاحظة فنية", "thanks": "شكر"}
RATINGS = {"excellent": "ممتاز", "good": "جيد", "redo": "يحتاج إعادة تصوير"}
H_STATUS = {"sent": "بانتظار استلام المونتاج", "received": "استلمه المونتاج", "editing": "قيد المونتاج", "done": "أُنجز المونتاج", "returned": "أُعيد للأستوديو"}
DEF_OPS = {"rewind_sec": 10, "delay_days": 7, "cut_reasons": ["توقف المدرس", "انقطاع كهرباء", "خطأ في الشرح", "إعادة مقطع", "ضجيج", "مشكلة صوت"],
           "note_templates": ["يرجى الحضور قبل الموعد بـ 10 دقائق", "الملحقات لم تُستلم", "يرجى إحضار العرض قبل الموعد بيوم", "شكراً على الأداء المتميز"]}


def _p(u, *perms) -> bool:
    return u.get("role") == UserRole.ADMIN or any(has_permission(u, p) for p in perms)


def _need(u, *perms):
    if not _p(u, *perms):
        raise HTTPException(status_code=403, detail="ليس لديك صلاحية لهذه الصفحة")


async def _sess(db, sid: str, u) -> dict:
    s = await db.vp_sessions.find_one({"_id": _oid(sid)})
    if not s or not _in_scope(u, s) or not studio_allowed(await my_studios(db, u), s.get("studio_id")):
        raise HTTPException(status_code=404, detail="الموعد غير موجود")
    return s


async def _ops(db, sid: str) -> dict:
    return await db.vp_session_ops.find_one({"_id": sid}) or {"_id": sid}


async def ops_settings(db) -> dict:
    d = await db.vp_ops_settings.find_one({"_id": "main"}) or {}
    return {k: d.get(k, v) for k, v in DEF_OPS.items()}


def _late(h: dict, days: int) -> bool:
    if not h or h.get("status") not in ("sent", "received", "editing"):
        return False
    return (h.get("sent_at") or "") < (_now() - timedelta(days=days)).isoformat()


def _row(s: dict, fl, o: dict, days: int) -> dict:
    x = _sess_out(dict(s), fl)
    h = o.get("handoff") or {}
    ev = sum(len(f.get("events") or []) for f in (o.get("rec") or {}).get("files") or [])
    return {**x, "handoff": {**h, "status_ar": H_STATUS.get(h.get("status"), "")} if h else None, "late": _late(h, days), "rec_events": ev,
            "review": o.get("review"), "internal_note": o.get("internal_note", "")}


# ---------------- الإعدادات ----------------
@router.get("/ops/settings")
async def get_ops_settings(u: dict = Depends(get_current_user)):
    _need(u, P_MGR, P_EDIT, P_STUDIO)
    return await ops_settings(get_db())


class OpsSettingsIn(BaseModel):
    rewind_sec: int = 10
    delay_days: int = 7
    cut_reasons: List[str] = []
    note_templates: List[str] = []


@router.put("/ops/settings")
async def put_ops_settings(body: OpsSettingsIn, u: dict = Depends(get_current_user)):
    _need(u, P_MGR)
    d = {"rewind_sec": max(0, min(body.rewind_sec, 120)), "delay_days": max(1, min(body.delay_days, 90)),
         "cut_reasons": [x.strip()[:40] for x in body.cut_reasons if x.strip()][:20], "note_templates": [x.strip()[:200] for x in body.note_templates if x.strip()][:30]}
    await get_db().vp_ops_settings.update_one({"_id": "main"}, {"$set": d}, upsert=True)
    return d


# ---------------- مدير الأستوديو ----------------
async def _rows(db, q: dict, u, limit=500) -> List[dict]:
    fl, days = await _flow(db), (await ops_settings(db))["delay_days"]
    ids = await my_studios(db, u)
    sq = {"studio_id": {"$in": [*ids, "", None]}} if ids is not None else {}
    ss = await db.vp_sessions.find({**_scope_q(u), **q, **sq}).sort([("date", 1), ("start", 1)]).to_list(limit)
    ops = {o["_id"]: o async for o in db.vp_session_ops.find({"_id": {"$in": [str(s["_id"]) for s in ss]}})}
    return [_row(s, fl, ops.get(str(s["_id"]), {}), days) for s in ss]


@router.get("/studio/board")
async def board(date: str = "", u: dict = Depends(get_current_user)):
    """لوحة اليوم لكل أستوديو"""
    _need(u, P_MGR, P_STUDIO)
    db = get_db()
    from .video_production import TZ
    day = date or _now().astimezone(TZ).date().isoformat()
    st = await _settings(db)
    ids = await my_studios(db, u)
    return {"date": day, "studios": [{"id": s["id"], "name": s["name"]} for s in st["studios"] if ids is None or s["id"] in ids],
            "items": await _rows(db, {"date": day, "status": {"$nin": ["rejected", "cancelled"]}}, u)}


@router.get("/studio/progress")
async def progress(u: dict = Depends(get_current_user)):
    """الإنجاز لكل عقد: المطلوب، المجدول، المصوَّر، في المونتاج، المنجز"""
    _need(u, P_MGR)
    db = get_db()
    fl = await _flow(db)
    film = fl.keys[0] if fl.keys else ""
    out = []
    async for c in db.vp_contracts.find({**_scope_q(u), "status": {"$in": ["teacher_accepted", "issued", "completed"]}},
                                        {"ref_no": 1, "teacher_name": 1, "course_name": 1, "department_name": 1, "required_hours": 1, "status": 1}):
        cid = str(c["_id"])
        ss = await db.vp_sessions.find({"contract_id": cid, "status": {"$nin": ["rejected", "cancelled"]}}, {"status": 1, "lecture_no": 1, "actual_minutes": 1, "est_minutes": 1}).to_list(2000)
        ops = {o["_id"]: o.get("handoff") or {} async for o in db.vp_session_ops.find({"_id": {"$in": [str(s["_id"]) for s in ss]}}, {"handoff": 1})}
        filmed = [s for s in ss if s["status"] in fl.done]
        out.append({"id": cid, "ref_no": c.get("ref_no"), "teacher_name": c.get("teacher_name"), "course_name": c.get("course_name"), "department_name": c.get("department_name", ""),
                    "required_hours": c.get("required_hours") or 0,
                    "recorded_hours": round(sum(float(s.get("actual_minutes") or s.get("est_minutes") or 0) for s in filmed) / 60, 1), "scheduled": sum(1 for s in ss if s["status"] in ("requested", "confirmed")), "filmed": len(filmed),
                    "editing": sum(1 for s in ss if (ops.get(str(s["_id"])) or {}).get("status") in ("sent", "received", "editing")),
                    "edited": sum(1 for s in ss if s["status"] == fl.last or (ops.get(str(s["_id"])) or {}).get("status") == "done"),
                    "by_status": {k: sum(1 for s in ss if s["status"] == k) for k in fl.keys}, "film_key": film})
    return {"items": out, "steps": [{"key": k, "name": fl.names[k]} for k in fl.keys]}


@router.get("/studio/delays")
async def delays(u: dict = Depends(get_current_user)):
    _need(u, P_MGR, P_EDIT)
    db = get_db()
    days = (await ops_settings(db))["delay_days"]
    ids = [_oid(o["_id"]) async for o in db.vp_session_ops.find({"handoff.status": {"$in": ["sent", "received", "editing"]},
                                                                  "handoff.sent_at": {"$lt": (_now() - timedelta(days=days)).isoformat()}}, {"_id": 1})]
    missing = await _rows(db, {"status": {"$nin": ["rejected", "cancelled", "requested", "confirmed"]}, "lecture_title": {"$in": ["", None]}, "details_done": {"$ne": True}}, u, 200)
    return {"delay_days": days, "late_editing": await _rows(db, {"_id": {"$in": ids}}, u), "missing_details": missing}


class ReviewIn(BaseModel):
    rating: str = ""
    reason: str = ""
    internal_note: str = ""


@router.put("/sessions/{sid}/review")
async def review(sid: str, body: ReviewIn, u: dict = Depends(get_current_user)):
    """تقييم داخلي + ملاحظة داخلية — لا يراهما المدرس"""
    _need(u, P_MGR)
    db = get_db()
    await _sess(db, sid, u)
    if body.rating and body.rating not in RATINGS:
        raise HTTPException(status_code=400, detail="تقييم غير صالح")
    rv = {"rating": body.rating, "rating_ar": RATINGS.get(body.rating, ""), "reason": body.reason.strip()[:500], "by": u.get("full_name", ""), "at": _now().isoformat()} if body.rating else None
    await db.vp_session_ops.update_one({"_id": sid}, {"$set": {"review": rv, "internal_note": body.internal_note.strip()[:2000]}}, upsert=True)
    return {"ok": True}


# ---------------- ملاحظات للمدرس (اطلاع فقط، تُحذف من الأستوديو) ----------------
class NoteIn(BaseModel):
    contract_id: str
    session_id: str = ""
    kind: str = "tech"
    text: str


@router.get("/studio/notes")
async def list_notes(contract_id: str = "", session_id: str = "", u: dict = Depends(get_current_user)):
    _need(u, P_MGR)
    q = {"deleted": {"$ne": True}, **({"contract_id": contract_id} if contract_id else {}), **({"session_id": session_id} if session_id else {})}
    return {"items": [_note_out(n) for n in await get_db().vp_studio_notes.find(q).sort("at", -1).to_list(300)]}


def _note_out(n: dict, teacher=False) -> dict:
    d = {"id": n["_id"], "contract_id": n["contract_id"], "session_id": n.get("session_id", ""), "kind": n["kind"], "kind_ar": KINDS[n["kind"]], "text": n["text"], "at": n["at"],
         "seen_at": n.get("seen_at"), "lecture": n.get("lecture", ""), "course_name": n.get("course_name", "")}
    return d if teacher else {**d, "by": n.get("by", "")}


@router.post("/studio/notes")
async def add_note(body: NoteIn, u: dict = Depends(get_current_user)):
    _need(u, P_MGR)
    db = get_db()
    c = await db.vp_contracts.find_one({"_id": _oid(body.contract_id)})
    if not c or not _in_scope(u, c):
        raise HTTPException(status_code=404, detail="العقد غير موجود")
    if body.kind not in KINDS or not body.text.strip():
        raise HTTPException(status_code=400, detail="اكتب الملاحظة واختر نوعها")
    lec = ""
    if body.session_id:
        s = await _sess(db, body.session_id, u)
        if s["contract_id"] != body.contract_id:
            raise HTTPException(status_code=400, detail="الموعد لا يتبع هذا العقد")
        lec = f"م{s['lecture_no']} · {s['date']}"
    n = {"_id": uuid.uuid4().hex, "contract_id": body.contract_id, "session_id": body.session_id, "teacher_id": c["teacher_id"], "kind": body.kind, "text": body.text.strip()[:1000],
         "lecture": lec, "course_name": c.get("course_name", ""), "at": _now().isoformat(), "by": u.get("full_name") or u.get("username", ""), "seen_at": None, "deleted": False}
    await db.vp_studio_notes.insert_one(n)
    await notify_users(db, await _teacher_user_ids(db, c["teacher_id"]), f"🎬 {KINDS[body.kind]} من الأستوديو", n["text"][:120], "video_production",
                       {"type": "video_studio_note", "id": n["_id"], "contract_id": body.contract_id, "session_id": body.session_id, "route": "/video-production"})
    return {"ok": True, "id": n["_id"]}


@router.delete("/studio/notes/{nid}")
async def del_note(nid: str, u: dict = Depends(get_current_user)):
    _need(u, P_MGR)
    r = await get_db().vp_studio_notes.update_one({"_id": nid, "deleted": {"$ne": True}}, {"$set": {"deleted": True, "deleted_at": _now().isoformat(), "deleted_by": u.get("full_name", "")}})
    if not r.modified_count:
        raise HTTPException(status_code=404, detail="الملاحظة غير موجودة")
    return {"ok": True}


@router.get("/my/studio-notes")
async def my_notes(contract_id: str = "", u: dict = Depends(get_current_user)):
    q = {"teacher_id": {"$in": await _my_tids(get_db(), u)}, "deleted": {"$ne": True}, **({"contract_id": contract_id} if contract_id else {})}
    items = [_note_out(n, teacher=True) for n in await get_db().vp_studio_notes.find(q).sort("at", -1).to_list(300)]
    return {"items": items, "unseen": sum(1 for n in items if not n["seen_at"])}


@router.post("/my/studio-notes/{nid}/seen")
async def my_note_seen(nid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    await db.vp_studio_notes.update_one({"_id": nid, "teacher_id": {"$in": await _my_tids(db, u)}, "seen_at": None}, {"$set": {"seen_at": _now().isoformat()}})
    return {"ok": True}


# ---------------- سجل الانقطاعات أثناء التصوير ----------------
class Ev(BaseModel):
    id: str = ""
    type: str = "cut"
    press: float = 0
    at: float = 0
    end: Optional[float] = None
    reason: str = ""
    note: str = ""
    by: str = ""  # "" المصور | teacher شاشة المدرس | remote زر لاسلكي


class RecFile(BaseModel):
    no: int = 1
    events: List[Ev] = []
    dur: Optional[float] = None  # مدة الملف (ث) حتى «ملف جديد» أو «إنهاء»


def _net(rec: dict) -> Optional[dict]:
    """مدة التصوير الفعلية = مدة الملفات − الانقطاعات"""
    fs = rec.get("files") or []
    if not any(f.get("dur") for f in fs):
        return None
    total = sum(f.get("dur") or 0 for f in fs)
    cuts = sum(max(0, (e.get("end") or e["at"]) - e["at"]) for f in fs for e in f.get("events") or [] if e.get("type") == "cut")
    net = max(0, total - cuts)
    return {"total_sec": round(total), "cuts_sec": round(cuts), "net_sec": round(net), "net_minutes": max(1, round(net / 60))}


class RecIn(BaseModel):
    files: List[RecFile] = []
    offset: float = 0
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    manual: bool = False


def _lock(s: dict, o: dict) -> dict:
    """التسجيل مفتوح لموعد مؤكد لم يُنهَ تصويره؛ تصحيح السجل مفتوح حتى التسليم للمونتاج (أو بعد إرجاعه للأستوديو)"""
    rec, h = o.get("rec") or {}, o.get("handoff") or {}
    edit = bool(h) and h.get("status") != "returned"
    recording = edit or bool(rec.get("ended_at")) or s["status"] != "confirmed"
    why = "سُلِّم للمونتاج — السجل مقفل" if edit else ("انتهى التصوير — يمكن تصحيح السجل حتى تسليمه للمونتاج" if recording else "")
    return {"recording": recording, "editing": edit, "reason": why}


@router.get("/sessions/{sid}/rec")
async def get_rec(sid: str, u: dict = Depends(get_current_user)):
    _need(u, P_STUDIO, P_MGR, P_EDIT)
    db = get_db()
    s = await _sess(db, sid, u)
    o = await _ops(db, sid)
    return {"session": {"id": sid, "ref_no": s["ref_no"], "teacher_name": s["teacher_name"], "course_name": s["course_name"], "lecture_no": s["lecture_no"],
                        "lecture_title": s.get("lecture_title", ""), "date": s["date"], "start": s["start"], "status": s["status"], "reshoot_of_ref": s.get("reshoot_of_ref", "")},
            "rec": o.get("rec") or {"files": [{"no": 1, "events": []}], "offset": 0}, "handoff": o.get("handoff"), "lock": _lock(s, o), "settings": await ops_settings(db),
            "net": _net(o.get("rec") or {}), "actual_minutes": s.get("actual_minutes"), "screen_code": (o.get("screen") or {}).get("code", ""), "steps": {k: (await _flow(db)).names.get(k, k) for k in ("filmed", "raw", "editing", "edited")}}


class FilmedIn(BaseModel):
    actual_minutes: int


@router.post("/sessions/{sid}/filmed")
async def mark_filmed(sid: str, body: FilmedIn, u: dict = Depends(get_current_user)):
    """✓ تم التصوير من صفحة المصور: بالمدة الفعلية (بعد خصم الانقطاعات) — تُحتسب من ساعات العقد ولو تجاوزتها"""
    from .video_production import SessAct, session_action
    if body.actual_minutes < 1 or body.actual_minutes > 600:
        raise HTTPException(status_code=400, detail="المدة الفعلية بين 1 و600 دقيقة")
    s = await _sess(get_db(), sid, u)
    if s["status"] != "confirmed":
        raise HTTPException(status_code=400, detail="الموعد ليس «حجز مؤكد»")
    return await session_action(sid, SessAct(action="advance", actual_minutes=body.actual_minutes), u)


@router.post("/sessions/{sid}/rec/end")
async def end_rec(sid: str, u: dict = Depends(get_current_user)):
    """⏹ إنهاء التصوير نهائياً: يُقفل التسجيل، ويبقى تصحيح السجل حتى التسليم"""
    _need(u, P_STUDIO, P_MGR)
    db = get_db()
    s = await _sess(db, sid, u)
    if _lock(s, await _ops(db, sid))["recording"]:
        raise HTTPException(status_code=400, detail="التسجيل مقفل لهذا الموعد")
    await db.vp_session_ops.update_one({"_id": sid}, {"$set": {"rec.ended_at": _now().isoformat(), "rec.ended_by": u.get("full_name", "")}}, upsert=True)
    await db.vp_sessions.update_one({"_id": s["_id"]}, {"$set": {"rec_ended": True}, "$push": {"history": _hist("إنهاء التصوير (قفل التسجيل)", u)}})
    return {"ok": True}


@router.put("/sessions/{sid}/rec")
async def put_rec(sid: str, body: RecIn, u: dict = Depends(get_current_user)):
    """يُحفظ السجل كاملاً مع كل ضغطة (الأوقات بالثواني من بداية كل ملف)"""
    _need(u, P_STUDIO, P_MGR)
    db = get_db()
    s = await _sess(db, sid, u)
    o = await _ops(db, sid)
    if _lock(s, o)["editing"]:
        raise HTTPException(status_code=400, detail="سُلِّم للمونتاج — السجل مقفل")
    if len(body.files) > 30 or sum(len(f.events) for f in body.files) > 500:
        raise HTTPException(status_code=400, detail="السجل كبير جداً")
    for f in body.files:
        for e in f.events:
            e.id = e.id or uuid.uuid4().hex[:8]
            if e.type not in ("cut", "mark") or e.at < 0 or (e.end is not None and e.end < e.at):
                raise HTTPException(status_code=400, detail="وقت غير صالح في السجل")
            e.reason, e.note = e.reason[:40], e.note[:300]
    old = o.get("rec") or {}
    rec = {**body.dict(), "started_at": old.get("started_at") or body.started_at, "ended_at": old.get("ended_at"), "ended_by": old.get("ended_by"),
           "updated_at": _now().isoformat(), "by": u.get("full_name", "")}
    await db.vp_session_ops.update_one({"_id": sid}, {"$set": {"rec": rec}}, upsert=True)
    return {"ok": True}


def _tc(sec: float, fps=25) -> str:
    sec = max(0.0, sec)
    h, m, s = int(sec // 3600), int(sec % 3600 // 60), int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}:{int(round((sec - int(sec)) * fps)) % fps:02d}"


@router.get("/sessions/{sid}/markers")
async def markers(sid: str, fmt: str = "csv", u: dict = Depends(get_current_user)):
    """ملف العلامات: CSV (عام/Premiere عبر الاستيراد) أو EDL بعلامات (DaVinci Resolve وغيره)"""
    _need(u, P_EDIT, P_MGR, P_STUDIO)
    db = get_db()
    s = await _sess(db, sid, u)
    rec = (await _ops(db, sid)).get("rec") or {}
    off = float(rec.get("offset") or 0)
    rows = [(f["no"], e) for f in rec.get("files") or [] for e in f.get("events") or []]
    from urllib.parse import quote
    from .video_production import _dl_name
    base = _dl_name("علامات المونتاج", s["ref_no"], s.get("teacher_name"))[:-4]
    if fmt == "edl":
        lines = [f"TITLE: {s['ref_no']}", "FCM: NON-DROP FRAME", ""]
        for i, (no, e) in enumerate(rows, 1):
            a, b = e["at"] + off, (e["end"] if e.get("end") is not None else e["at"] + 1) + off
            dur = max(1, int(round((b - a) * 25)))
            name = f"{'انقطاع' if e['type'] == 'cut' else 'علامة'} ملف {no}" + (f" - {e['reason']}" if e.get("reason") else "") + (f" - {e['note']}" if e.get("note") else "")
            lines += [f"{i:03d}  001      V     C        {_tc(a)} {_tc(a + 1 / 25)} {_tc(a)} {_tc(a + 1 / 25)}",
                      f" |C:{'ResolveColorRed' if e['type'] == 'cut' else 'ResolveColorYellow'} |M:{name} |D:{dur}", ""]
        body, ext, mt = "\n".join(lines), "edl", "text/plain"
    else:
        lines = ["File,Type,Start,End,Duration (sec),Pressed at,Reason,Note"]
        for no, e in rows:
            a = e["at"] + off
            b = (e["end"] + off) if e.get("end") is not None else ""
            q = lambda x: '"' + str(x).replace('"', '""') + '"'
            lines.append(",".join([str(no), "Cut" if e["type"] == "cut" else "Marker", _tc(a), _tc(b) if b != "" else "", f"{(b - a):.0f}" if b != "" else "",
                                   _tc(e.get("press", e["at"]) + off), q(e.get("reason", "")), q(e.get("note", ""))]))
        body, ext, mt = "\ufeff" + "\n".join(lines), "csv", "text/csv"
    return Response(body.encode("utf-8"), media_type=f"{mt}; charset=utf-8", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(base + '.' + ext)}"})


# ---------------- التسليم للمونتاج + صفحة المونتاج ----------------
class HandoffIn(BaseModel):
    mode: str = "cloud"  # cloud | direct
    link: str = ""
    files_count: int = 1
    note: str = ""


@router.post("/sessions/{sid}/handoff")
async def handoff(sid: str, body: HandoffIn, u: dict = Depends(get_current_user)):
    _need(u, P_STUDIO, P_MGR)
    db = get_db()
    s = await _sess(db, sid, u)
    fl = await _flow(db)
    if s["status"] not in fl.done:
        raise HTTPException(status_code=400, detail="التسليم بعد التصوير فقط")
    prev = (await _ops(db, sid)).get("handoff") or {}
    if prev and prev.get("status") != "returned":
        raise HTTPException(status_code=400, detail="سُلِّم للمونتاج مسبقاً")
    if body.mode not in ("cloud", "direct"):
        raise HTTPException(status_code=400, detail="اختر: رفع للسحابة أو تسليم مباشر")
    if body.link and not body.link.strip().lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="الرابط يجب أن يبدأ بـ http")
    o = await _ops(db, sid)
    h = {"status": "sent", "mode": body.mode, "link": body.link.strip() if body.mode == "cloud" else "", "files_count": max(1, min(body.files_count, 50)), "note": body.note.strip()[:1500], "sent_at": _now().isoformat(),
         "sent_by": u.get("full_name", ""), "log": ((o.get("handoff") or {}).get("log") or []) + [{"at": _now().isoformat(), "by": u.get("full_name", ""), "action": "تسليم للمونتاج"}]}
    await db.vp_session_ops.update_one({"_id": sid}, {"$set": {"handoff": h}}, upsert=True)
    await _sync_status(db, s, "raw", "رفع للسحابة" if body.mode == "cloud" else "تسليم مباشر للمونتاج", u)
    return {"ok": True}


async def _sync_status(db, s: dict, key: str, label: str, u: dict, note: str = ""):
    """مرحلة المسيرة تتبع التسليم والمونتاج تلقائياً (إن كانت المرحلة موجودة في المسيرة)"""
    fl = await _flow(db)
    sets = {"status": key, "updated_at": _now().isoformat()} if key in fl.keys and s["status"] != key else {}
    await db.vp_sessions.update_one({"_id": s["_id"]}, {**({"$set": sets} if sets else {}), "$push": {"history": _hist(label, u, note)}})


@router.get("/editing/queue")
async def editing_queue(status: str = "", u: dict = Depends(get_current_user)):
    _need(u, P_EDIT, P_MGR)
    db = get_db()
    q = {"handoff.status": status} if status else {"handoff": {"$exists": True, "$ne": None}}
    ids = [_oid(o["_id"]) async for o in db.vp_session_ops.find(q, {"_id": 1})]
    items = await _rows(db, {"_id": {"$in": ids}}, u)
    items.sort(key=lambda x: ((x["handoff"] or {}).get("status") == "done", (x["handoff"] or {}).get("sent_at") or ""))
    return {"items": items, "statuses": H_STATUS}


class EditIn(BaseModel):
    action: str
    note: str = ""


@router.post("/sessions/{sid}/editing")
async def editing_action(sid: str, body: EditIn, u: dict = Depends(get_current_user)):
    """استلمت ← بدأت ← أنجزت · أو إرجاع للأستوديو بسبب — لا ينقل مرحلة المسيرة (النقل يدوي)"""
    _need(u, P_EDIT, P_MGR)
    db = get_db()
    s = await _sess(db, sid, u)
    o = await _ops(db, sid)
    h = o.get("handoff")
    flow = {"receive": (("sent",), "received", "استلم المونتاج"), "start": (("sent", "received"), "editing", "بدأ المونتاج"),
            "done": (("received", "editing"), "done", "أُنجز المونتاج"), "return": (("sent", "received", "editing"), "returned", "إرجاع للأستوديو")}
    if body.action not in flow or not h or h.get("status") not in flow[body.action][0]:
        raise HTTPException(status_code=400, detail="إجراء غير متاح في هذه الحالة")
    if body.action == "return" and not body.note.strip():
        raise HTTPException(status_code=400, detail="اكتب سبب الإرجاع")
    _, to, label = flow[body.action]
    now = _now().isoformat()
    sets = {"handoff.status": to, f"handoff.{to}_at": now, **({"handoff.return_reason": body.note.strip()} if body.action == "return" else {})}
    await db.vp_session_ops.update_one({"_id": sid}, {"$set": sets, "$push": {"handoff.log": {"at": now, "by": u.get("full_name", ""), "action": label, "note": body.note.strip()}}})
    await _sync_status(db, s, {"receive": "editing", "start": "editing", "done": "edited", "return": "filmed"}[body.action], label, u, body.note.strip())
    await log_activity(u, "vp_editing", "vp_sessions", sid, label)
    return {"ok": True, "status": to}


NEW_STEPS = [
    {"key": "filmed", "name": "تم التصوير", "is_filming": True, "requires_link": False, "link_label": "", "notify": True},
    {"key": "raw", "name": "مرفوع للسحابة / مُسلَّم", "is_filming": False, "requires_link": False, "link_label": "", "notify": False},
    {"key": "editing", "name": "قيد المونتاج", "is_filming": False, "requires_link": False, "link_label": "", "notify": False},
    {"key": "edited", "name": "تم المونتاج", "is_filming": False, "requires_link": False, "link_label": "", "notify": True},
]


async def migrate_vp_pipeline_v3(db):
    """اسم مرحلة raw: «مرفوع للسحابة / مُسلَّم» (إن بقي الاسم الافتراضي السابق)"""
    st = await db.vp_settings.find_one({"_id": "main"}) or {}
    steps = st.get("pipeline_steps") or []
    ren = {("raw", "تسليم الخام للمونتاج"): "مرفوع للسحابة / مُسلَّم", ("edited", "أُنجز المونتاج"): "تم المونتاج"}
    if any((x.get("key"), x.get("name")) in ren for x in steps):
        await db.vp_settings.update_one({"_id": "main"}, {"$set": {"pipeline_steps": [{**x, "name": ren.get((x.get("key"), x.get("name")), x["name"])} for x in steps]}})


async def migrate_vp_pipeline_v2(db):
    """المسيرة: تصوير ← تسليم الخام ← مونتاج ← أُنجز. تُطبَّق فقط إن كانت المسيرة المحفوظة هي الافتراضية القديمة؛
    ما وصل «مرفوع للسحابة/منشور» يُعرض «أُنجز المونتاج» (لا يُحذف شيء وتبقى روابطه)"""
    st = await db.vp_settings.find_one({"_id": "main"}) or {}
    if st.get("pipeline_v2"):
        return
    steps = st.get("pipeline_steps")
    if steps and not ({"cloud", "published"} & {x.get("key") for x in steps}):
        await db.vp_settings.update_one({"_id": "main"}, {"$set": {"pipeline_v2": True}}, upsert=True)
        return
    names = {x["key"]: x["name"] for x in steps or []}
    gone = list(({"cloud", "published"} | set(names)) - {x["key"] for x in NEW_STEPS})
    async for s in db.vp_sessions.find({"status": {"$in": gone}}, {"status": 1}):
        await db.vp_sessions.update_one({"_id": s["_id"]}, {"$set": {"status": "edited", "legacy_status": s["status"]},
                                                            "$push": {"history": {"action": f"تحديث المسيرة: مكتمل (كان: {names.get(s['status'], s['status'])})", "by": "النظام",
                                                                                  "by_id": "", "at": _now().isoformat(), "note": ""}}})
    await db.vp_settings.update_one({"_id": "main"}, {"$set": {"pipeline_steps": NEW_STEPS, "pipeline_v2": True}}, upsert=True)


class ReshootIn(BaseModel):
    reason: str
    studio_id: str
    date: str
    start: str
    est_minutes: Optional[int] = None


@router.post("/sessions/{sid}/reshoot")
async def reshoot(sid: str, body: ReshootIn, u: dict = Depends(get_current_user)):
    """🔁 موعد إعادة تصوير جديد مرتبط بالأصلي (الأصلي يبقى كما هو بسجله). لا يُحتسب مرتين في ساعات العقد"""
    _need(u, P_STUDIO, P_MGR)
    db = get_db()
    s = await _sess(db, sid, u)
    if s["status"] not in (await _flow(db)).done:
        raise HTTPException(status_code=400, detail="إعادة التصوير بعد التصوير فقط — قبل ذلك عدّل الموعد نفسه")
    if s.get("reshoot_of"):
        raise HTTPException(status_code=400, detail="هذا موعد إعادة تصوير — اطلب الإعادة من الموعد الأصلي")
    if not body.reason.strip():
        raise HTTPException(status_code=400, detail="سبب إعادة التصوير مطلوب")
    ids = await my_studios(db, u)
    if ids is not None and body.studio_id not in ids:
        raise HTTPException(status_code=403, detail="اختر أحد أستوديوهاتك")
    c = await _contract(db, s["contract_id"], u, staff_only=True)
    sb = SessionIn(contract_id=s["contract_id"], lecture_no=s["lecture_no"], lecture_title=s.get("lecture_title") or "-", topic=s.get("topic", ""),
                   parts_count=s.get("parts_count", 1), part_no=s.get("part_no", 1), est_minutes=body.est_minutes or s.get("est_minutes") or 30,
                   studio_id=body.studio_id, date=body.date, start=body.start)
    r = await _create_session(db, sb, u, c, by_teacher=False, reshoot={"reshoot_of": sid, "reshoot_of_ref": s["ref_no"], "reshoot_reason": body.reason.strip()[:300]})
    await db.vp_sessions.update_one({"_id": s["_id"]}, {"$push": {"reshoots": {"id": r["id"], "ref_no": r["ref_no"], "reason": body.reason.strip()[:300], "at": _now().isoformat(), "by": u.get("full_name", "")},
                                                                  "history": _hist(f"طلب إعادة تصوير ← {r['ref_no']}", u, body.reason.strip())}})
    await log_activity(u, "vp_reshoot", "vp_sessions", sid, f"إعادة تصوير {s['ref_no']} ← {r['ref_no']}")
    return {"id": r["id"], "ref_no": r["ref_no"]}


# ───────── 📺 شاشة المدرس: رمز ربط 6 أرقام + مؤقت + توقف/استئناف (بلا تسجيل دخول) ─────────
import random  # noqa: E402
import re  # noqa: E402
from datetime import datetime  # noqa: E402

SCREEN_TTL_H = 12


class ScreenIn(BaseModel):
    reuse: str = ""


def _live_age(o: dict) -> float:
    lv = (o or {}).get("live") or {}
    return (_now() - datetime.fromisoformat(lv["at"])).total_seconds() if lv.get("at") else 1e9


@router.post("/sessions/{sid}/screen")
async def screen_code(sid: str, body: Optional[ScreenIn] = None, u: dict = Depends(get_current_user)):
    """رمز ربط شاشة المدرس — reuse: نقل نفس الرمز من جلسة سابقة لجلسة تالية دون إعادة الربط"""
    _need(u, P_STUDIO, P_MGR)
    db = get_db()
    s = await _sess(db, sid, u)
    if _lock(s, await _ops(db, sid))["recording"]:
        raise HTTPException(status_code=400, detail="التسجيل مقفل لهذا الموعد")
    reuse = (body.reuse if body else "") or ""
    if re.fullmatch(r"\d{6}", reuse):
        old = await db.vp_session_ops.find_one({"screen.code": reuse})
        if old and old["_id"] != sid:
            if ((old.get("live") or {}).get("state") in ("running", "paused")) and _live_age(old) <= 8 and not (old.get("rec") or {}).get("ended_at"):
                raise HTTPException(status_code=400, detail="شاشة المدرس مرتبطة بتصوير جارٍ في جلسة أخرى")
            await db.vp_session_ops.update_one({"_id": old["_id"]}, {"$unset": {"screen": ""}})
        if old:
            await db.vp_session_ops.update_one({"_id": sid}, {"$set": {"screen": {"code": reuse, "at": _now().isoformat()}, "cmds": []}}, upsert=True)
            return {"code": reuse, "reused": True}
    for _ in range(20):
        code = f"{random.randint(0, 999999):06d}"
        if not await db.vp_session_ops.find_one({"screen.code": code}):
            break
    await db.vp_session_ops.update_one({"_id": sid}, {"$set": {"screen": {"code": code, "at": _now().isoformat()}, "cmds": []}}, upsert=True)
    return {"code": code}


class LiveIn(BaseModel):
    state: str = "idle"  # idle | running | paused | ended
    elapsed: float = 0
    file_no: int = 1


@router.put("/sessions/{sid}/live")
async def put_live(sid: str, body: LiveIn, u: dict = Depends(get_current_user)):
    """المصور ينشر حالة المؤقت كل ثانية ويستلم أمراً واحداً من شاشة المدرس (مع عمره بالملّي ثانية)"""
    _need(u, P_STUDIO, P_MGR)
    db = get_db()
    now = _now()
    o = await db.vp_session_ops.find_one_and_update({"_id": sid}, {"$set": {"live": {**body.dict(), "at": now.isoformat()}}, "$pop": {"cmds": -1}}, projection={"cmds": {"$slice": 1}}, upsert=True)
    cmd = ((o or {}).get("cmds") or [None])[0]
    if cmd:
        cmd["age_ms"] = max(0, int((now - datetime.fromisoformat(cmd["at"])).total_seconds() * 1000))
    return {"cmd": cmd}


async def _by_code(db, code: str) -> dict:
    o = await db.vp_session_ops.find_one({"screen.code": code}) if re.fullmatch(r"\d{6}", code or "") else None
    if not o or datetime.fromisoformat(o["screen"]["at"]) < _now() - timedelta(hours=SCREEN_TTL_H):
        raise HTTPException(status_code=404, detail="الرمز غير صحيح أو انتهت صلاحيته")
    return o


@router.get("/screen/{code}")
async def screen_get(code: str):
    db = get_db()
    o = await _by_code(db, code)
    s = await db.vp_sessions.find_one({"_id": _oid(o["_id"])}, {"teacher_name": 1, "course_name": 1, "lecture_no": 1, "lecture_title": 1})
    lv = o.get("live") or {"state": "idle", "elapsed": 0, "file_no": 1}
    age = _live_age(o)
    if (o.get("rec") or {}).get("ended_at"):
        lv = {**lv, "state": "ended"}
    elif age > 8 and lv["state"] in ("running", "paused"):
        lv = {**lv, "state": "offline"}
    el = lv.get("elapsed", 0) + (age if lv["state"] in ("running", "paused") else 0)
    return {"teacher_name": (s or {}).get("teacher_name", ""), "course_name": (s or {}).get("course_name", ""), "lecture_no": (s or {}).get("lecture_no"),
            "lecture_title": (s or {}).get("lecture_title", ""), "state": lv["state"], "elapsed": round(el, 1), "file_no": lv.get("file_no", 1),
            "pending": len(o.get("cmds") or []), "connected": age <= 8}


class CmdIn(BaseModel):
    action: str  # pause | resume | start | end
    by: str = "teacher"


@router.post("/screen/{code}/cmd")
async def screen_cmd(code: str, body: CmdIn):
    if body.action not in ("pause", "resume", "start", "end") or body.by not in ("teacher", "remote"):
        raise HTTPException(status_code=400, detail="أمر غير معروف")
    db = get_db()
    o = await _by_code(db, code)
    st = (o.get("live") or {}).get("state", "idle")
    if (o.get("rec") or {}).get("ended_at"):
        raise HTTPException(status_code=400, detail="انتهى تصوير هذه الجلسة — بانتظار الجلسة التالية")
    if body.action in ("start", "end") and _live_age(o) > 8:
        raise HTTPException(status_code=400, detail="جهاز المصور غير متصل الآن")
    if body.action == "start" and st != "idle":
        raise HTTPException(status_code=400, detail="التصوير بدأ بالفعل")
    if body.action == "end" and st not in ("running", "paused"):
        raise HTTPException(status_code=400, detail="لا يوجد تصوير جارٍ لإنهائه")
    if len(o.get("cmds") or []) >= 5:
        raise HTTPException(status_code=429, detail="انتظر لحظة")
    await db.vp_session_ops.update_one({"_id": o["_id"]}, {"$push": {"cmds": {"action": body.action, "by": body.by, "at": _now().isoformat()}}})
    return {"ok": True}

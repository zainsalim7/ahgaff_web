import logging
"""🏛️ متابعة المجالس: سجل القرارات وحالة التنفيذ · مستخرج القرار · الإحالة لمجلس أعلى · دعوة الأعضاء"""
import uuid
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response

from .deps import get_current_user, get_db, log_activity
from .meetings import EDIT_ROLES, TYPES, load, my_role, now, oid
from .meeting_sessions import EDITABLE, OUTCOMES, _item, ctx
from services.meeting_pdf import hdate

router = APIRouter(prefix="/meetings", tags=["اجتماعات ومجالس الجامعة"])

EXEC = {"pending": "لم يبدأ", "in_progress": "جارٍ التنفيذ", "done": "نُفّذ", "blocked": "تعذّر التنفيذ"}
REF = {"pending": "بانتظار الإدراج", "added": "أُدرج في جدول أعمال", "declined": "اعتُذر عن إدراجه"}


def invite_text(s: dict, c: dict) -> str:
    """نص الدعوة الافتراضي: بيانات الجلسة وموعدها ومكانها وجدول أعمالها"""
    from services.meeting_pdf import DAYS, KINDS
    try:
        day = DAYS[datetime.strptime(s["date"], "%Y-%m-%d").weekday()]
    except (TypeError, ValueError):
        day = ""
    agenda = "\n".join(f"{n}. {i['title']}" for n, i in enumerate(s.get("items") or [], 1) if i.get("title"))
    where = "عن بُعد" + (f" ({s['place']})" if s.get("place") else "") if s.get("remote") else (s.get("place") or "")
    lines = [f"السادة أعضاء {c['name']} المحترمون", "السلام عليكم ورحمة الله وبركاته،",
             f"ندعوكم لحضور الجلسة {KINDS.get(s['kind'], '')} رقم ({s['number']}) للعام الجامعي {s['year']}" + (f" — {s['title']}" if s.get("title") else "") + "، وفق الآتي:",
             f"الموعد: يوم {day} {hdate(s['date'])}" + (f" الساعة {s['start_time']}" if s.get("start_time") else ""),
             f"المكان: {where}" if where else "", f"جدول الأعمال:\n{agenda}" if agenda else "", "نأمل حضوركم في الموعد المحدد.",
             f"أمين السر: {s['secretary_name']}" if s.get("secretary_name") else ""]
    return "\n".join(x for x in lines if x)


async def invite_members(db, s: dict, c: dict, text: str = ""):
    """إشعار أعضاء المجلس المرتبطين بحساب بنص الدعوة"""
    from .hr_common import notify_users
    msg = (text or "").strip() or s.get("invite_text") or invite_text(s, c)
    ids = [m["user_id"] for m in c.get("members") or [] if m.get("active", True) and m.get("user_id")]
    await notify_users(db, ids, f"دعوة لاجتماع {c['name']}", msg[:1500], "council",
                       {"data": {"route": f"/meetings?council={s['council_id']}&session={s['_id']}", "session_id": str(s["_id"])}})
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": {"invited_at": now().isoformat(), "invited_count": len(set(ids)), "invite_text": msg[:3000]}})
    return len(set(ids))


@router.get("/sessions/{session_id}/invite-text")
async def get_invite_text(session_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    s, c, _ = await ctx(db, session_id, current_user, edit=True)
    ms = [m for m in c.get("members") or [] if m.get("active", True)]
    return {"text": invite_text(s, c), "with_account": sum(1 for m in ms if m.get("user_id")), "without_account": [m["name"] for m in ms if not m.get("user_id")]}


@router.post("/sessions/{session_id}/invite")
async def resend_invite(session_id: str, data: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    db = get_db()
    s, c, _ = await ctx(db, session_id, current_user, edit=True)
    if s["status"] != "invited":
        raise HTTPException(status_code=400, detail="تُرسل الدعوة والجلسة في حالة «وُجّهت الدعوة»")
    n = await invite_members(db, s, c, str(data.get("text") or ""))
    return {"message": f"أُرسلت الدعوة إلى {n} عضو مرتبط بحساب", "count": n}


AI_SYS = "أنت أمين سر خبير بصياغة محاضر مجالس الجامعات بالعربية الفصحى الرسمية. التزم بالمضمون المعطى فقط ولا تضف وقائع أو أسماء أو أرقاماً غير واردة. أعد النص المطلوب وحده دون مقدمات أو شروح أو تنسيق Markdown."
AI_MODES = {"rewrite_discussion": "أعد صياغة مداولات البند الآتية بأسلوب محاضر رسمي واضح وموجز مع حفظ كل ما ورد فيها:",
            "rewrite_decision": "أعد صياغة نص القرار الآتي بصيغة قرار مجلس رسمية دقيقة مع حفظ مضمونه:",
            "draft_decision": "صُغ نص قرار رسمي للمجلس يستند إلى مداولات البند الآتية فقط (يبدأ بنحو «قرر المجلس…» أو «أوصى المجلس…»):"}


@router.post("/sessions/{session_id}/ai")
async def ai_assist(session_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """مساعد الصياغة: مقترح فقط — لا يُحفظ شيء حتى يعتمده المحرر"""
    db = get_db()
    await ctx(db, session_id, current_user, edit=True)
    mode = data.get("mode")
    src = str(data.get("discussion" if mode in ("rewrite_discussion", "draft_decision") else "decision") or "").strip()
    if mode not in AI_MODES or not src:
        raise HTTPException(status_code=400, detail="اكتب المداولات أولاً" if mode == "draft_decision" else "لا يوجد نص لإعادة صياغته")
    from .assistant import _classify, _llm_module, get_settings, resolve_key
    st = await get_settings(db)  # نفس مزوّد ومفتاح «مرشد الأحقاف» المضبوطين في إعداداته
    key, _ = resolve_key(st, st["provider"])
    if not key:
        raise HTTPException(status_code=503, detail="مساعد الصياغة يحتاج مفتاح الذكاء الاصطناعي: يضيفه مدير النظام من «إعدادات مرشد الأحقاف» ← مفتاح المزوّد")
    L = _llm_module()
    title = str(data.get("title") or "").strip()
    try:
        llm = L.LlmChat(api_key=key, session_id=f"mt-{session_id}-{uuid.uuid4().hex[:8]}", system_message=AI_SYS).with_model(st["provider"], st["model"])
        out = await llm.send_message(L.UserMessage(text=f"{AI_MODES[mode]}\n\nعنوان البند: {title or '—'}\n\nالنص:\n{src[:6000]}"))
    except Exception as e:
        logging.error(f"meeting ai failed: {e}")
        raise HTTPException(status_code=502, detail=f"تعذر الحصول على مقترح: {_classify(str(e))}")
    return {"text": str(out or "").strip()}


def _find(s: dict, item_id: str) -> dict:
    it = next((i for i in s.get("items") or [] if i["id"] == item_id and i.get("decision")), None)
    if not it:
        raise HTTPException(status_code=404, detail="القرار غير موجود")
    return it


def _void(i: dict) -> bool:
    """قرار عُدِّل أو أُلغي بقرار لاحق — لا يُتابَع تنفيذه"""
    return (i.get("superseded") or {}).get("effect") in ("amend", "revoke")


def _dec(s: dict, i: dict, today: str) -> dict:
    ex = i.get("execution") or {}
    st = ex.get("status") or "pending"
    return {"session_id": str(s["_id"]), "session_number": s["number"], "session_date": s["date"], "year": s["year"], "item_id": i["id"], "decision_no": i.get("decision_no") or "",
            "title": i["title"], "decision": i["decision"], "outcome": i.get("outcome") or "", "outcome_ar": OUTCOMES.get(i.get("outcome") or "", ""), "assignee": i.get("assignee") or "",
            "due_date": i.get("due_date") or "", "exec_status": st, "exec_status_ar": EXEC[st], "exec_note": ex.get("note") or "", "exec_by": ex.get("by") or "", "exec_at": ex.get("at") or "",
            "overdue": bool(i.get("due_date")) and i["due_date"] < today and st not in ("done",) and not _void(i), "referral": i.get("referral"),
            "superseded": i.get("superseded"), "reopens": {k: (i["reopens"] or {}).get(k) for k in ("number", "date", "decision_no")} if i.get("reopens") else None, "reopen_effect": i.get("reopen_effect") or ""}


@router.get("/councils/{council_id}/decisions")
async def decisions(council_id: str, q: str = "", status: str = "", year: str = "", current_user: dict = Depends(get_current_user)):
    """سجل قرارات المجلس من محاضره المعتمدة — لأعضائه فقط"""
    db = get_db()
    c = await load(db, council_id)
    role = my_role(c, current_user)
    if not role:
        raise HTTPException(status_code=403, detail="هذا المجلس مغلق على أعضائه")
    today, out, years = datetime.now(timezone.utc).strftime("%Y-%m-%d"), [], set()
    async for s in db.council_sessions.find({"council_id": council_id, "deleted_at": None, "status": "approved"}).sort([("date", -1), ("number", -1)]):
        years.add(s["year"])
        if year and s["year"] != year:
            continue
        out += [_dec(s, i, today) for i in s.get("items") or [] if i.get("decision") and i.get("kind") != "ratify"]
    stats = {k: sum(1 for d in out if d["exec_status"] == k) for k in EXEC}
    stats.update({"total": len(out), "overdue": sum(1 for d in out if d["overdue"])})
    qq = q.strip()
    if qq:
        out = [d for d in out if any(qq in str(d[k]) for k in ("title", "decision", "assignee", "decision_no"))]
    if status == "overdue":
        out = [d for d in out if d["overdue"]]
    elif status in EXEC:
        out = [d for d in out if d["exec_status"] == status]
    return {"items": out, "stats": stats, "years": sorted(years, reverse=True), "can_edit": role in EDIT_ROLES, "exec": EXEC}


@router.put("/sessions/{session_id}/items/{item_id}/execution")
async def set_execution(session_id: str, item_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """حالة تنفيذ القرار — متابعة لا تغيّر نص المحضر المعتمد"""
    db = get_db()
    s, c, _ = await ctx(db, session_id, current_user, edit=True)
    if s["status"] != "approved":
        raise HTTPException(status_code=400, detail="تُتابَع قرارات المحاضر المعتمدة فقط")
    _find(s, item_id)
    if data.get("status") not in EXEC:
        raise HTTPException(status_code=400, detail="حالة التنفيذ غير معروفة")
    ex = {"status": data["status"], "note": str(data.get("note") or "").strip()[:1000], "by": current_user.get("full_name", ""), "at": now().isoformat()}
    await db.council_sessions.update_one({"_id": s["_id"], "items.id": item_id}, {"$set": {"items.$.execution": ex}})
    await log_activity(current_user, "council_decision_execution", "council_sessions", session_id, f"{c['name']} — قرار {item_id}: {EXEC[ex['status']]}")
    return {"message": "تم تحديث حالة التنفيذ", **ex}


@router.get("/sessions/{session_id}/items/{item_id}/extract")
async def decision_extract(session_id: str, item_id: str, current_user: dict = Depends(get_current_user)):
    from services.meeting_pdf import extract_pdf, letterhead_for
    db = get_db()
    s, c, _ = await ctx(db, session_id, current_user)
    if s["status"] != "approved":
        raise HTTPException(status_code=400, detail="يُستخرج القرار من محضر معتمد")
    pdf = extract_pdf(s, c, _find(s, item_id), await letterhead_for(db, c))
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=decision_extract.pdf"})


async def _targets(db, c: dict) -> list:
    """المجالس الأعلى: مجلس الجهة نفسها (للجان) ثم الكلية ثم مستوى الجامعة — أسماء فقط"""
    owners = []
    if c["type"] == "committee":
        owners.append((c["owner_type"], c.get("owner_id") or ""))
    if c["owner_type"] == "department" and ObjectId.is_valid(c.get("owner_id") or ""):
        dep = await db.departments.find_one({"_id": ObjectId(c["owner_id"])}, {"faculty_id": 1})
        if dep and dep.get("faculty_id"):
            owners.append(("faculty", str(dep["faculty_id"])))
    owners.append(("university", ""))
    out = []
    if c["type"] == "trustees":
        return out
    for t, i in owners:
        async for x in db.councils.find({"owner_type": t, "owner_id": i, "deleted_at": None, "is_active": {"$ne": False}, "_id": {"$ne": c["_id"]}}):
            if c["type"] != "university" or x["type"] == "trustees":
                out.append({"id": str(x["_id"]), "name": x["name"], "type_ar": TYPES[x["type"]]})
    return out


@router.get("/councils/{council_id}/referral-targets")
async def referral_targets(council_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    c = await load(db, council_id)
    if my_role(c, current_user) not in EDIT_ROLES:
        raise HTTPException(status_code=403, detail="غير مصرح")
    return {"items": await _targets(db, c)}


@router.post("/sessions/{session_id}/items/{item_id}/refer")
async def refer(session_id: str, item_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """إحالة قرار/توصية إلى مجلس أعلى: يصله عنوان البند ونص القرار ومرفقاته فقط، لا المحضر"""
    db = get_db()
    s, c, _ = await ctx(db, session_id, current_user, edit=True)
    if s["status"] != "approved":
        raise HTTPException(status_code=400, detail="تُحال قرارات المحاضر المعتمدة فقط")
    it = _find(s, item_id)
    if (it.get("referral") or {}).get("status") in ("pending", "added"):
        raise HTTPException(status_code=400, detail="سبق إحالة هذا القرار")
    target = next((t for t in await _targets(db, c) if t["id"] == data.get("council_id")), None)
    if not target:
        raise HTTPException(status_code=400, detail="اختر مجلساً أعلى من القائمة")
    doc = {"from_council_id": s["council_id"], "from_council_name": c["name"], "from_session_id": session_id, "from_item_id": item_id,
           "from": {"number": s["number"], "date": s["date"], "year": s["year"], "decision_no": it.get("decision_no") or ""},
           "to_council_id": target["id"], "to_council_name": target["name"], "title": it["title"], "text": it["decision"], "note": str(data.get("note") or "").strip()[:1000],
           "attachments": [a for a in s.get("attachments") or [] if a.get("item_id") == item_id], "status": "pending", "created_at": now(), "by": current_user.get("full_name", "")}
    res = await db.council_referrals.insert_one(doc)
    ref = {"id": str(res.inserted_id), "to_council_name": target["name"], "status": "pending", "status_ar": REF["pending"], "at": now().isoformat()}
    await db.council_sessions.update_one({"_id": s["_id"], "items.id": item_id}, {"$set": {"items.$.referral": ref}})
    tc = await load(db, target["id"])
    from .hr_common import notify_users
    await notify_users(db, [m["user_id"] for m in tc.get("members") or [] if m.get("active", True) and m.get("user_id") and m["role"] in EDIT_ROLES],
                       f"إحالة واردة إلى {tc['name']}", f"من {c['name']}: {it['title']}", "council", {"data": {"route": f"/meetings?council={target['id']}"}})
    await log_activity(current_user, "council_refer", "council_referrals", ref["id"], f"{c['name']} → {target['name']}: {it['title']}")
    return {"message": f"أُحيل إلى {target['name']}", "referral": ref}


def _ref(r: dict) -> dict:
    return {"id": str(r["_id"]), "from_council_name": r["from_council_name"], "from": r["from"], "title": r["title"], "text": r["text"], "note": r.get("note") or "",
            "attachments": [{"id": a["id"], "name": a["name"]} for a in r.get("attachments") or []], "status": r["status"], "status_ar": REF[r["status"]],
            "by": r.get("by") or "", "created_at": r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else r["created_at"], "result": r.get("result")}


async def _incoming(db, referral_id: str, user: dict, edit: bool = True):
    r = await db.council_referrals.find_one({"_id": oid(referral_id, "الإحالة")})
    if not r:
        raise HTTPException(status_code=404, detail="الإحالة غير موجودة")
    c = await load(db, r["to_council_id"])
    role = my_role(c, user)
    if not role or (edit and role not in EDIT_ROLES):
        raise HTTPException(status_code=403, detail="هذا المجلس مغلق على أعضائه")
    return r, c


@router.get("/councils/{council_id}/referrals")
async def incoming(council_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    c = await load(db, council_id)
    role = my_role(c, current_user)
    if not role:
        raise HTTPException(status_code=403, detail="هذا المجلس مغلق على أعضائه")
    items = [_ref(r) async for r in db.council_referrals.find({"to_council_id": council_id}).sort("created_at", -1)]
    open_sessions = [{"id": str(s["_id"]), "name": f"الجلسة {s['number']} — {s['date']}"} async for s in
                     db.council_sessions.find({"council_id": council_id, "deleted_at": None, "status": {"$in": list(EDITABLE)}}).sort("date", -1)] if role in EDIT_ROLES else []
    return {"items": items, "pending": sum(1 for i in items if i["status"] == "pending"), "sessions": open_sessions, "can_edit": role in EDIT_ROLES}


async def _close(db, r: dict, status: str, result: dict):
    await db.council_referrals.update_one({"_id": r["_id"]}, {"$set": {"status": status, "result": result}})
    await db.council_sessions.update_one({"_id": oid(r["from_session_id"]), "items.id": r["from_item_id"]},
                                         {"$set": {"items.$.referral.status": status, "items.$.referral.status_ar": REF[status], "items.$.referral.result": result}})


@router.post("/referrals/{referral_id}/add")
async def add_to_agenda(referral_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    r, c = await _incoming(db, referral_id, current_user)
    if r["status"] != "pending":
        raise HTTPException(status_code=400, detail="عولجت هذه الإحالة من قبل")
    s = await db.council_sessions.find_one({"_id": oid(data.get("session_id"), "الجلسة"), "council_id": r["to_council_id"], "deleted_at": None})
    if not s or s["status"] not in EDITABLE:
        raise HTTPException(status_code=400, detail="اختر جلسة غير مقفلة من هذا المجلس")
    items = list(s.get("items") or [])
    new = _item({"kind": "normal", "title": r["title"], "presenter": r["from_council_name"],
                 "referred_from": {"referral_id": referral_id, "council_name": r["from_council_name"], **r["from"], "text": r["text"], "note": r.get("note") or ""}}, 0)
    at = next((n for n, i in enumerate(items) if i["kind"] == "aob"), len(items))
    items.insert(at, new)
    items = [{**i, "order": n} for n, i in enumerate(items, 1)]
    atts = [{**a, "id": uuid.uuid4().hex, "item_id": new["id"]} for a in r.get("attachments") or []]
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": {"items": items}, "$push": {"attachments": {"$each": atts}}})
    await _close(db, r, "added", {"session_number": s["number"], "session_date": s["date"], "by": current_user.get("full_name", "")})
    await log_activity(current_user, "council_referral_add", "council_referrals", referral_id, f"{c['name']} — جلسة {s['number']}")
    return {"message": f"أُدرج بنداً في الجلسة {s['number']}", "session_id": str(s["_id"])}


@router.post("/referrals/{referral_id}/decline")
async def decline(referral_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    r, c = await _incoming(db, referral_id, current_user)
    if r["status"] != "pending":
        raise HTTPException(status_code=400, detail="عولجت هذه الإحالة من قبل")
    reason = str(data.get("reason") or "").strip()[:500]
    if len(reason) < 3:
        raise HTTPException(status_code=400, detail="اكتب سبب الاعتذار")
    await _close(db, r, "declined", {"reason": reason, "by": current_user.get("full_name", "")})
    await log_activity(current_user, "council_referral_decline", "council_referrals", referral_id, f"{c['name']}: {reason}")
    return {"message": "تم الاعتذار عن إدراج الإحالة"}


@router.get("/referrals/{referral_id}/files/{file_id}")
async def referral_file(referral_id: str, file_id: str, current_user: dict = Depends(get_current_user)):
    from services.storage_service import get_object
    r, _ = await _incoming(get_db(), referral_id, current_user, edit=False)
    f = next((a for a in r.get("attachments") or [] if a["id"] == file_id), None)
    if not f:
        raise HTTPException(status_code=404, detail="الملف غير موجود")
    raw, ct = get_object(f["path"])
    return Response(raw, media_type=f.get("content_type") or ct)


@router.post("/sessions/{session_id}/addenda")
async def add_addendum(session_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """ملحق على محضر معتمد: يضيفه رئيس المجلس بتوقيعه ولا يمس النص الأصلي ولا يُحذف"""
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user)
    if s["status"] != "approved" or role != "chair":
        raise HTTPException(status_code=403, detail="الملحق يضيفه رئيس المجلس على محضر معتمد")
    text = str(data.get("text") or "").strip()[:8000]
    if len(text) < 10:
        raise HTTPException(status_code=400, detail="اكتب نص الملحق")
    ad = {"id": uuid.uuid4().hex[:10], "no": len(s.get("addenda") or []) + 1, "title": str(data.get("title") or "").strip()[:200], "text": text,
          "at": now().isoformat(), "by": current_user.get("full_name", ""), "by_user_id": str(current_user.get("id") or "")}
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$push": {"addenda": ad}})
    await log_activity(current_user, "council_addendum", "council_sessions", session_id, f"{c['name']} — جلسة {s['number']}: ملحق {ad['no']}")
    from .meeting_sessions import ser
    return ser({**s, "addenda": [*(s.get("addenda") or []), ad]}, c, role)


async def _mine(db, user: dict):
    me = str(user.get("id") or user.get("_id") or "")
    async for c in db.councils.find({"deleted_at": None, "members": {"$elemMatch": {"user_id": me, "active": True}}}):
        yield c, my_role(c, user)


@router.get("/my-summary")
async def my_summary(current_user: dict = Depends(get_current_user)):
    """لوحة العضو عبر كل مجالسه: الجلسات القادمة · القرارات المتأخرة · ما ينتظر توقيعه · الإحالات الواردة"""
    db = get_db()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = {"councils": 0, "upcoming": [], "overdue": [], "to_sign": [], "referrals": []}
    async for c, role in _mine(db, current_user):
        if not role:
            continue
        out["councils"] += 1
        cid, ed = str(c["_id"]), role in EDIT_ROLES
        async for s in db.council_sessions.find({"council_id": cid, "deleted_at": None}):
            base = {"council_id": cid, "council_name": c["name"], "session_id": str(s["_id"]), "number": s["number"], "date": s["date"]}
            if s["date"] >= today and (s["status"] == "invited" or (ed and s["status"] == "draft")):
                out["upcoming"].append({**base, "start_time": s.get("start_time") or "", "place": s.get("place") or "", "status": s["status"], "items": len(s.get("items") or [])})
            if s["status"] == "pending_sign" and role in ("chair", "secretary") and not (s.get("signatures") or {}).get(role):
                out["to_sign"].append(base)
            if s["status"] == "approved":
                out["overdue"] += [{**base, "item_id": i["id"], "decision_no": i.get("decision_no") or "", "title": i["title"], "assignee": i.get("assignee") or "", "due_date": i["due_date"]}
                                   for i in s.get("items") or [] if i.get("decision") and i.get("due_date") and i["due_date"] < today and (i.get("execution") or {}).get("status") != "done" and not _void(i)]
        if ed:
            n = await db.council_referrals.count_documents({"to_council_id": cid, "status": "pending"})
            if n:
                out["referrals"].append({"council_id": cid, "council_name": c["name"], "count": n})
    out["upcoming"].sort(key=lambda x: x["date"])
    out["overdue"].sort(key=lambda x: x["due_date"])
    return out


@router.get("/my-sessions")
async def my_sessions(current_user: dict = Depends(get_current_user)):
    """جلسات مجالسي (غير المسودات) — لاختيار جلسة حقيقية عند توثيق قرارات مجلس الكلية"""
    db = get_db()
    out = []
    async for c, role in _mine(db, current_user):
        async for s in db.council_sessions.find({"council_id": str(c["_id"]), "deleted_at": None, "status": {"$ne": "draft"}}).sort("date", -1).limit(30):
            out.append({"id": str(s["_id"]), "council_name": c["name"], "number": s["number"], "year": s["year"], "date": s["date"], "title": s.get("title") or "",
                        "label": f"{c['name']} — الجلسة {s['number']} ({s['year']}) بتاريخ {s['date']}"})
    return {"items": sorted(out, key=lambda x: x["date"], reverse=True)}

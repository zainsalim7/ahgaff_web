"""🏛️ جلسات المجالس ومحاضرها: الحضور والنصاب · جدول الأعمال والمداولات · القرارات والتصويت · التوقيع والاعتماد · التصديق على المحضر السابق"""
import base64
import uuid
from datetime import datetime

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response

from .deps import get_current_user, get_db, log_activity
from .meetings import EDIT_ROLES, ROLES, load, my_role, now, oid, uid

router = APIRouter(prefix="/meetings", tags=["اجتماعات ومجالس الجامعة"])

STATUS = {"draft": "مسودة", "invited": "وُجّهت الدعوة", "held": "منعقدة — تحرير المحضر", "pending_sign": "بانتظار التوقيع", "approved": "محضر معتمد"}
NEXT = {"draft": ("invited",), "invited": ("draft", "held"), "held": ("invited", "pending_sign"), "pending_sign": ("held",)}
KINDS = {"regular": "عادية", "extraordinary": "استثنائية", "urgent": "طارئة"}
ATT = {"present": "حاضر", "excused": "غائب بعذر", "absent": "غائب بدون عذر", "delegate": "أناب عنه"}
OUTCOMES = {"": "—", "approved": "أُقرّ", "rejected": "رُفض", "deferred": "أُجّل", "referred": "أُحيل", "noted": "أُحيط المجلس علماً"}
VOTES = {"": "بدون تصويت", "unanimous": "بالإجماع", "majority": "بالأغلبية"}
ITEM_KINDS = ("ratify", "normal", "aob")
REOPEN = {"confirm": "تأكيد القرار السابق", "amend": "تعديل القرار السابق", "revoke": "إلغاء القرار السابق"}
EDITABLE = ("draft", "invited", "held")
MAX_FILE = 15 * 1024 * 1024


def _s(v, n=300) -> str:
    return str(v or "").strip()[:n]


def year_of(date: str) -> str:
    """السنة الأكاديمية من تاريخ الجلسة (تبدأ في سبتمبر)"""
    d = datetime.strptime(date, "%Y-%m-%d")
    y = d.year if d.month >= 9 else d.year - 1
    return f"{y}/{y + 1}"


def quorum(s: dict, pct: float) -> dict:
    att = s.get("attendance") or []
    n = len(att)
    present = sum(1 for a in att if a["status"] in ("present", "delegate"))
    need = (n // 2 + 1) if pct == 50 else -(-n * pct // 100)
    return {"members": n, "present": present, "required": int(need), "met": n > 0 and present >= need}


async def ctx(db, session_id: str, user: dict, edit: bool = False):
    """الجلسة + مجلسها + صفة المستخدم — غير العضو لا يرى شيئاً، والمسودة للمحررين فقط"""
    s = await db.council_sessions.find_one({"_id": oid(session_id, "الجلسة"), "deleted_at": None})
    if not s:
        raise HTTPException(status_code=404, detail="الجلسة غير موجودة")
    c = await load(db, s["council_id"])
    role = my_role(c, user)
    if not role or (s["status"] == "draft" and role not in EDIT_ROLES):
        raise HTTPException(status_code=403, detail="هذا المجلس مغلق على أعضائه")
    if edit and role not in EDIT_ROLES:
        raise HTTPException(status_code=403, detail="تحرير المحضر للرئيس ونائبه وأمين السر")
    return s, c, role


def ser(s: dict, c: dict, role: str, full: bool = True) -> dict:
    out = {"id": str(s["_id"]), "council_id": s["council_id"], "council_name": c["name"], "number": s["number"], "year": s["year"], "kind": s["kind"], "kind_ar": KINDS[s["kind"]],
           "date": s["date"], "start_time": s.get("start_time") or "", "end_time": s.get("end_time") or "", "place": s.get("place") or "", "remote": bool(s.get("remote")),
           "status": s["status"], "status_ar": STATUS[s["status"]], "quorum": quorum(s, c.get("quorum_pct", 50)), "ratified": s.get("ratified"),
           "items_count": len(s.get("items") or []), "decisions_count": sum(1 for i in s.get("items") or [] if i.get("decision")),
           "can_edit": role in EDIT_ROLES and s["status"] in EDITABLE, "my_role": role}
    if not full:
        return out
    sig = {k: {x: v.get(x) for x in ("name", "at", "has_image")} for k, v in (s.get("signatures") or {}).items()}
    return {**out, "title": s.get("title") or "", "chair_name": s.get("chair_name") or "", "secretary_name": s.get("secretary_name") or "",
            "attendance": s.get("attendance") or [], "guests": s.get("guests") or [], "items": s.get("items") or [], "general_decisions": s.get("general_decisions") or "",
            "prev": s.get("prev"), "ratification": s.get("ratification") or {"status": "", "amendments": ""},
            "attachments": [{k: a.get(k) for k in ("id", "name", "item_id", "size")} for a in s.get("attachments") or []],
            "signed_copy": {k: s["signed_copy"].get(k) for k in ("id", "name", "at", "by")} if s.get("signed_copy") else None, "signatures": sig,
            "invited_at": s.get("invited_at"), "invited_count": s.get("invited_count", 0), "approved_at": s.get("approved_at"), "approved_by": s.get("approved_by") or "", "can_sign": s["status"] == "pending_sign" and role in ("chair", "secretary"),
            "can_approve": s["status"] == "pending_sign" and role in ("chair", "secretary"), "can_unapprove": s["status"] == "approved" and role == "chair" and not s.get("ratified"),
            "addenda": [{k: a.get(k) for k in ("id", "no", "title", "text", "at", "by")} for a in s.get("addenda") or []], "can_addendum": s["status"] == "approved" and role == "chair",
            "transitions": [{"to": t, "label": STATUS[t]} for t in NEXT.get(s["status"], ())] if role in EDIT_ROLES else []}


def _attendance(c: dict, old: list = None) -> list:
    prev = {a["member_id"]: a for a in old or []}
    return [{"member_id": m["id"], "name": m["name"], "title": m.get("title") or "", "role": m["role"], "role_ar": ROLES[m["role"]],
             "status": (prev.get(m["id"]) or {}).get("status", "present"), "delegate_name": (prev.get(m["id"]) or {}).get("delegate_name", ""), "note": (prev.get(m["id"]) or {}).get("note", "")}
            for m in c.get("members") or [] if m.get("active", True)]


def _item(i: dict, order: int) -> dict:
    v = i.get("vote") or {}
    num = lambda x: max(0, int(x or 0)) if str(x or "0").strip().lstrip("-").isdigit() else 0
    mode = v.get("mode") if v.get("mode") in VOTES else ""
    ro = i.get("reopens") if isinstance(i.get("reopens"), dict) and i["reopens"].get("session_id") and i["reopens"].get("item_id") else None
    return {"id": str(i.get("id") or uuid.uuid4().hex[:10]), "order": order, "kind": i.get("kind") if i.get("kind") in ITEM_KINDS else "normal",
            "title": _s(i.get("title"), 300), "presenter": _s(i.get("presenter"), 150), "discussion": _s(i.get("discussion"), 20000), "decision": _s(i.get("decision"), 8000),
            "outcome": i.get("outcome") if i.get("outcome") in OUTCOMES else "", "assignee": _s(i.get("assignee"), 200), "due_date": _s(i.get("due_date"), 10),
            "referred_to": _s(i.get("referred_to"), 200), "carried_from": i.get("carried_from") or None, "decision_no": i.get("decision_no") or "",
            "referred_from": i.get("referred_from") or None,
            "reopens": {"session_id": _s(ro["session_id"], 24), "item_id": _s(ro["item_id"], 12), "number": ro.get("number"), "date": _s(ro.get("date"), 10), "year": _s(ro.get("year"), 9),
                        "decision_no": _s(ro.get("decision_no"), 10), "title": _s(ro.get("title"), 300), "text": _s(ro.get("text"), 8000)} if ro else None,
            "reopen_effect": i.get("reopen_effect") if ro and i.get("reopen_effect") in REOPEN else "", "superseded": i.get("superseded") or None, "execution": i.get("execution") or None, "referral": i.get("referral") or None,
            "vote": {"mode": mode, "yes": num(v.get("yes")), "no": num(v.get("no")), "abstain": num(v.get("abstain")),
                     "reservations": [{"name": _s(r.get("name"), 120), "text": _s(r.get("text"), 1000)} for r in v.get("reservations") or [] if _s(r.get("name")) or _s(r.get("text"))]}}


@router.get("/councils/{council_id}/sessions")
async def list_sessions(council_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    c = await load(db, council_id)
    role = my_role(c, current_user)
    if not role:
        raise HTTPException(status_code=403, detail="هذا المجلس مغلق على أعضائه — لا يطّلع على جلساته غيرهم")
    q = {"council_id": council_id, "deleted_at": None, **({} if role in EDIT_ROLES else {"status": {"$ne": "draft"}})}
    items = [ser(s, c, role, False) async for s in db.council_sessions.find(q).sort([("date", -1), ("number", -1)])]
    return {"items": items, "can_create": role in EDIT_ROLES and c.get("is_active", True)}


@router.post("/councils/{council_id}/sessions")
async def create_session(council_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    c = await load(db, council_id)
    role = my_role(c, current_user)
    if role not in EDIT_ROLES:
        raise HTTPException(status_code=403, detail="إنشاء الجلسات للرئيس ونائبه وأمين السر")
    if not c.get("is_active", True):
        raise HTTPException(status_code=400, detail="المجلس معطّل")
    date = _s(data.get("date"), 10)
    try:
        year = year_of(date)
    except ValueError:
        raise HTTPException(status_code=400, detail="تاريخ الجلسة مطلوب بصيغة YYYY-MM-DD")
    base = {"council_id": council_id, "deleted_at": None}
    last = await db.council_sessions.find_one({**base, "year": year}, sort=[("number", -1)])
    prev = await db.council_sessions.find_one({**base, "status": "approved", "date": {"$lte": date}}, sort=[("date", -1), ("number", -1)])
    items = []
    if prev:
        items.append({"kind": "ratify", "title": f"التصديق على محضر الجلسة السابقة رقم ({prev['number']}) بتاريخ {prev['date']}"})
        items += [{"kind": "normal", "title": i["title"], "presenter": i.get("presenter"), "carried_from": {"session_id": str(prev["_id"]), "number": prev["number"], "date": prev["date"]}}
                  for i in prev.get("items") or [] if i.get("outcome") == "deferred"]
    items.append({"kind": "aob", "title": "ما يستجد من أعمال"})
    names = {m["role"]: m["name"] for m in c.get("members") or [] if m.get("active", True)}
    doc = {**base, "number": (last["number"] + 1) if last else 1, "year": year, "kind": data.get("kind") if data.get("kind") in KINDS else "regular", "date": date,
           "start_time": _s(data.get("start_time"), 5), "end_time": "", "place": _s(data.get("place"), 200), "remote": bool(data.get("remote")), "title": _s(data.get("title"), 200),
           "status": "draft", "chair_name": names.get("chair", ""), "secretary_name": names.get("secretary", ""), "attendance": _attendance(c), "guests": [],
           "items": [_item(i, n) for n, i in enumerate(items, 1)], "general_decisions": "", "ratification": {"status": "", "amendments": ""},
           "prev": {"session_id": str(prev["_id"]), "number": prev["number"], "date": prev["date"], "year": prev["year"]} if prev else None,
           "attachments": [], "signatures": {}, "signed_copy": None, "created_at": now(), "created_by": uid(current_user), "created_by_name": current_user.get("full_name", "")}
    res = await db.council_sessions.insert_one(doc)
    await log_activity(current_user, "council_session_create", "council_sessions", str(res.inserted_id), f"{c['name']} — جلسة {doc['number']}")
    return ser({**doc, "_id": res.inserted_id}, c, role)


@router.get("/sessions/{session_id}")
async def get_session(session_id: str, current_user: dict = Depends(get_current_user)):
    s, c, role = await ctx(get_db(), session_id, current_user)
    return ser(s, c, role)


@router.get("/sessions/{session_id}/prev-items")
async def prev_items(session_id: str, current_user: dict = Depends(get_current_user)):
    """بنود المحضر السابق بقراراتها — للتصويب في التدوين أو لإعادة طرح بند للنظر"""
    db = get_db()
    s, _, _ = await ctx(db, session_id, current_user)
    p = await db.council_sessions.find_one({"_id": oid(s["prev"]["session_id"]), "council_id": s["council_id"], "deleted_at": None}) if s.get("prev") else None
    if not p:
        return {"items": []}
    return {"session_id": str(p["_id"]), "number": p["number"], "date": p["date"], "year": p["year"],
            "items": [{"id": i["id"], "order": i["order"], "title": i["title"], "decision": i.get("decision") or "", "decision_no": i.get("decision_no") or "",
                       "outcome_ar": OUTCOMES.get(i.get("outcome") or "", ""), "superseded": i.get("superseded")} for i in p.get("items") or [] if i["kind"] != "ratify"]}


@router.put("/sessions/{session_id}")
async def update_session(session_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user, edit=True)
    if s["status"] not in EDITABLE:
        raise HTTPException(status_code=400, detail="المحضر مقفل — أعده إلى «منعقدة» لتعديله" if s["status"] == "pending_sign" else "المحضر معتمد ولا يُعدّل")
    date = _s(data.get("date"), 10) or s["date"]
    try:
        year = year_of(date)
    except ValueError:
        raise HTTPException(status_code=400, detail="تاريخ الجلسة غير صالح")
    try:
        number = int(data.get("number") or s["number"])
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="رقم الجلسة غير صالح")
    if number < 1 or await db.council_sessions.find_one({"council_id": s["council_id"], "year": year, "number": number, "deleted_at": None, "_id": {"$ne": s["_id"]}}):
        raise HTTPException(status_code=400, detail=f"رقم الجلسة {number} مستخدم في السنة {year}")
    ids = {m["id"] for m in c.get("members") or []} | {a["member_id"] for a in s.get("attendance") or []}
    known = {a["member_id"]: a for a in s.get("attendance") or []}
    att = []
    for a in data.get("attendance") or s.get("attendance") or []:
        if a.get("member_id") in ids and a.get("member_id") in known:
            att.append({**known[a["member_id"]], "status": a.get("status") if a.get("status") in ATT else "present", "delegate_name": _s(a.get("delegate_name"), 120), "note": _s(a.get("note"), 200)})
    guests = [{"name": _s(g.get("name"), 120), "title": _s(g.get("title"), 150)} for g in data.get("guests") or [] if _s(g.get("name"))]
    items = [_item(i, n) for n, i in enumerate([i for i in data.get("items") or [] if _s(i.get("title"))], 1)]
    rat = data.get("ratification") or {}
    upd = {"number": number, "year": year, "date": date, "kind": data.get("kind") if data.get("kind") in KINDS else s["kind"], "title": _s(data.get("title"), 200),
           "start_time": _s(data.get("start_time"), 5), "end_time": _s(data.get("end_time"), 5), "place": _s(data.get("place"), 200), "remote": bool(data.get("remote")),
           "chair_name": _s(data.get("chair_name"), 120), "secretary_name": _s(data.get("secretary_name"), 120), "attendance": att, "guests": guests, "items": items,
           "general_decisions": _s(data.get("general_decisions"), 8000),
           "ratification": {"status": rat.get("status") if rat.get("status") in ("as_is", "amended") else "", "amendments": _s(rat.get("amendments"), 4000)},
           "updated_at": now(), "updated_by": current_user.get("full_name", "")}
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": upd})
    if guests:  # تُحفظ الأسماء مرة واحدة لتُقترح في الجلسات القادمة
        have = {(p["name"], p.get("title", "")) for p in c.get("people") or []}
        new = [g for g in guests if (g["name"], g["title"]) not in have]
        if new:
            await db.councils.update_one({"_id": c["_id"]}, {"$push": {"people": {"$each": new}}})
    return ser({**s, **upd}, c, role)


@router.post("/sessions/{session_id}/refresh-members")
async def refresh_members(session_id: str, current_user: dict = Depends(get_current_user)):
    """تحديث كشف الحضور من عضوية المجلس الحالية (مع حفظ ما سُجّل)"""
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user, edit=True)
    if s["status"] not in EDITABLE:
        raise HTTPException(status_code=400, detail="المحضر مقفل")
    att = _attendance(c, s.get("attendance"))
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": {"attendance": att}})
    return ser({**s, "attendance": att}, c, role)


@router.post("/sessions/{session_id}/status")
async def set_status(session_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user, edit=True)
    to = data.get("to")
    if to not in NEXT.get(s["status"], ()):
        raise HTTPException(status_code=400, detail="انتقال غير مسموح من الحالة الحالية")
    upd = {"status": to}
    if to == "held":
        q = quorum(s, c.get("quorum_pct", 50))
        if not q["met"] and not data.get("force"):
            raise HTTPException(status_code=409, detail=f"النصاب غير مكتمل: الحاضرون {q['present']} والمطلوب {q['required']} من {q['members']}. سجّل الحضور أولاً، أو أكّد الانعقاد دون نصاب")
        upd["no_quorum"] = not q["met"]
    if to == "pending_sign":
        if not any(i["kind"] != "ratify" and (i.get("discussion") or i.get("decision")) for i in s.get("items") or []):
            raise HTTPException(status_code=400, detail="دوّن مداولات أو قرار بند واحد على الأقل قبل إنهاء المحضر")
        rat = next((i for i in s.get("items") or [] if i["kind"] == "ratify"), None)
        if rat and s.get("prev") and not (s.get("ratification") or {}).get("status"):
            raise HTTPException(status_code=400, detail="حدد نتيجة التصديق على محضر الجلسة السابقة")
        if any(i.get("reopens") and i.get("decision") and not i.get("reopen_effect") for i in s.get("items") or []):
            raise HTTPException(status_code=400, detail="حدد أثر القرار الجديد على القرار السابق (تأكيد / تعديل / إلغاء) في بند إعادة النظر")
        n = 0
        async for o in db.council_sessions.find({"council_id": s["council_id"], "year": s["year"], "deleted_at": None, "_id": {"$ne": s["_id"]}}, {"items.decision_no": 1}):
            n += sum(1 for i in o.get("items") or [] if i.get("decision_no"))
        items = []
        for i in s.get("items") or []:
            if i.get("decision") and i["kind"] != "ratify":
                n += 1
                i = {**i, "decision_no": str(n)}
            items.append(i)
        upd["items"] = items
    if s["status"] == "pending_sign":  # العودة للتحرير تُسقط الأرقام والتواقيع لأن النص قد يتغير
        upd.update({"items": [{**i, "decision_no": ""} for i in s.get("items") or []], "signatures": {}, "signed_copy": None})
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": upd})
    if to == "invited" and s["status"] == "draft":
        from .meeting_followup import invite_members
        upd.update({"invited_count": await invite_members(db, s, c, str(data.get("invite_text") or "")), "invited_at": now().isoformat()})
    await log_activity(current_user, "council_session_status", "council_sessions", session_id, f"{c['name']} — جلسة {s['number']}: {STATUS[to]}")
    return ser({**s, **upd}, c, role)


@router.post("/sessions/{session_id}/sign")
async def sign(session_id: str, data: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    """توقيع إلكتروني اختياري — للرئيس وأمين السر فقط، كلٌّ بحسابه"""
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user)
    if s["status"] != "pending_sign" or role not in ("chair", "secretary"):
        raise HTTPException(status_code=403, detail="التوقيع للرئيس وأمين السر بعد إنهاء المحضر")
    img = str(data.get("image") or "").split(",")[-1]
    if img:
        try:
            if len(base64.b64decode(img)) > 600_000:
                raise ValueError
        except Exception:
            raise HTTPException(status_code=400, detail="صورة التوقيع غير صالحة أو أكبر من 600KB")
    sig = {"name": current_user.get("full_name", ""), "user_id": uid(current_user), "at": now().isoformat(), "image": img, "has_image": bool(img)}
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": {f"signatures.{role}": sig}})
    await log_activity(current_user, "council_session_sign", "council_sessions", session_id, f"{c['name']} — جلسة {s['number']} ({ROLES[role]})")
    return ser({**s, "signatures": {**(s.get("signatures") or {}), role: sig}}, c, role)


async def _store(file: UploadFile, folder: str) -> dict:
    from services.storage_service import upload_file
    raw = await file.read()
    if not raw or len(raw) > MAX_FILE:
        raise HTTPException(status_code=400, detail="الملف فارغ أو أكبر من 15MB")
    r = upload_file(raw, file.filename or "file", file.content_type or "application/octet-stream", folder)
    return {"id": r["file_id"], "name": (file.filename or "file")[:150], "path": r["storage_path"], "content_type": r["content_type"], "size": r["size"]}


@router.post("/sessions/{session_id}/signed-copy")
async def upload_signed_copy(session_id: str, file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    """رفع النسخة الورقية الموقّعة (ممسوحة ضوئياً)"""
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user, edit=True)
    if s["status"] != "pending_sign":
        raise HTTPException(status_code=400, detail="تُرفع النسخة الموقّعة بعد إنهاء المحضر وطباعته")
    doc = {**await _store(file, "council-minutes"), "at": now().isoformat(), "by": current_user.get("full_name", "")}
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": {"signed_copy": doc}})
    return ser({**s, "signed_copy": doc}, c, role)


@router.post("/sessions/{session_id}/attachments")
async def add_attachment(session_id: str, item_id: str = "", file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user, edit=True)
    if s["status"] not in EDITABLE:
        raise HTTPException(status_code=400, detail="المحضر مقفل")
    doc = {**await _store(file, "council-attachments"), "item_id": item_id if any(i["id"] == item_id for i in s.get("items") or []) else ""}
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$push": {"attachments": doc}})
    return ser({**s, "attachments": [*(s.get("attachments") or []), doc]}, c, role)


@router.delete("/sessions/{session_id}/attachments/{file_id}")
async def remove_attachment(session_id: str, file_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user, edit=True)
    if s["status"] not in EDITABLE:
        raise HTTPException(status_code=400, detail="المحضر مقفل")
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$pull": {"attachments": {"id": file_id}}})
    return ser({**s, "attachments": [a for a in s.get("attachments") or [] if a["id"] != file_id]}, c, role)


@router.get("/sessions/{session_id}/files/{file_id}")
async def get_file(session_id: str, file_id: str, current_user: dict = Depends(get_current_user)):
    from services.storage_service import get_object
    s, _, _ = await ctx(get_db(), session_id, current_user)
    f = next((a for a in [*(s.get("attachments") or []), s.get("signed_copy") or {}] if a.get("id") == file_id), None)
    if not f:
        raise HTTPException(status_code=404, detail="الملف غير موجود")
    raw, ct = get_object(f["path"])
    return Response(raw, media_type=f.get("content_type") or ct)


@router.post("/sessions/{session_id}/approve")
async def approve(session_id: str, current_user: dict = Depends(get_current_user)):
    """اعتماد المحضر وإقفاله: بنسخة ورقية موقّعة مرفوعة، أو بتوقيع الرئيس وأمين السر إلكترونياً"""
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user)
    if s["status"] != "pending_sign" or role not in ("chair", "secretary"):
        raise HTTPException(status_code=403, detail="الاعتماد للرئيس أو أمين السر بعد إنهاء المحضر")
    sg = s.get("signatures") or {}
    if not s.get("signed_copy") and not (sg.get("chair") and sg.get("secretary")):
        raise HTTPException(status_code=400, detail="ارفع النسخة الورقية الموقّعة، أو ليوقّع الرئيس وأمين السر إلكترونياً")
    upd = {"status": "approved", "approved_at": now().isoformat(), "approved_by": current_user.get("full_name", ""),
           "approval_mode": "paper" if s.get("signed_copy") else "electronic"}
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": upd})
    rat = s.get("ratification") or {}
    if s.get("prev") and rat.get("status"):
        await db.council_sessions.update_one({"_id": oid(s["prev"]["session_id"]), "council_id": s["council_id"]}, {"$set": {"ratified": {
            "in_session_id": session_id, "number": s["number"], "date": s["date"], "status": rat["status"], "amendments": rat.get("amendments", "")}}})
    for i in s.get("items") or []:  # أثر إعادة النظر يُسجَّل على القرار القديم دون مساس نصّه
        if i.get("reopens") and i.get("decision") and i.get("reopen_effect"):
            await db.council_sessions.update_one({"_id": oid(i["reopens"]["session_id"]), "council_id": s["council_id"], "items.id": i["reopens"]["item_id"]}, {"$set": {"items.$.superseded": {
                "effect": i["reopen_effect"], "effect_ar": REOPEN[i["reopen_effect"]], "in_session_id": session_id, "number": s["number"], "date": s["date"], "year": s["year"], "decision_no": i.get("decision_no") or ""}}})
    await log_activity(current_user, "council_session_approve", "council_sessions", session_id, f"{c['name']} — جلسة {s['number']}")
    return ser({**s, **upd}, c, role)


@router.post("/sessions/{session_id}/unapprove")
async def unapprove(session_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    s, c, role = await ctx(db, session_id, current_user)
    if s["status"] != "approved" or role != "chair":
        raise HTTPException(status_code=403, detail="إلغاء الاعتماد لرئيس المجلس فقط")
    if s.get("ratified"):
        raise HTTPException(status_code=400, detail="صُودق على هذا المحضر في جلسة لاحقة ولا يُلغى اعتماده")
    if s.get("addenda"):
        raise HTTPException(status_code=400, detail="للمحضر ملاحق موقّعة ولا يُلغى اعتماده — أضف ملحقاً آخر للتصويب")
    reason = _s(data.get("reason"), 500)
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="اكتب سبب إلغاء الاعتماد")
    upd = {"status": "pending_sign", "approved_at": None, "approved_by": ""}
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": upd, "$push": {"unapprovals": {"at": now().isoformat(), "by": current_user.get("full_name", ""), "reason": reason}}})
    if s.get("prev"):
        await db.council_sessions.update_one({"_id": oid(s["prev"]["session_id"]), "ratified.in_session_id": session_id}, {"$unset": {"ratified": ""}})
    await db.council_sessions.update_many({"council_id": s["council_id"], "items.superseded.in_session_id": session_id}, {"$unset": {"items.$[x].superseded": ""}}, array_filters=[{"x.superseded.in_session_id": session_id}])
    await log_activity(current_user, "council_session_unapprove", "council_sessions", session_id, f"{c['name']} — جلسة {s['number']}: {reason}")
    return ser({**s, **upd}, c, role)


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    s, c, _ = await ctx(db, session_id, current_user, edit=True)
    if s["status"] != "draft":
        raise HTTPException(status_code=400, detail="تُحذف المسودة فقط — الجلسة بعد توجيه الدعوة تبقى موثقة")
    await db.council_sessions.update_one({"_id": s["_id"]}, {"$set": {"deleted_at": now(), "deleted_by": uid(current_user)}})
    await log_activity(current_user, "council_session_delete", "council_sessions", session_id, f"{c['name']} — جلسة {s['number']}")
    return {"message": "تم حذف المسودة"}


@router.get("/sessions/{session_id}/pdf")
async def minutes_pdf(session_id: str, current_user: dict = Depends(get_current_user)):
    from services.meeting_pdf import letterhead_for, minutes_pdf as build
    db = get_db()
    s, c, _ = await ctx(db, session_id, current_user)
    pdf = build(s, c, quorum(s, c.get("quorum_pct", 50)), await letterhead_for(db, c))
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=minutes_{s['number']}_{s['year'].replace('/', '-')}.pdf"})

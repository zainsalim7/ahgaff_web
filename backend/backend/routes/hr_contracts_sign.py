"""✍️ توقيع عقود الموظفين: توقيع وختم شؤون الموظفين، توقيع الموظف بالإصبع (+بصمة الجهاز)، وملاحق تعديل العقد"""
import base64
import hashlib
import json
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from .video_production import _dl_name
from .deps import get_current_user, get_db, log_activity
from .hr_contracts import (ContractIn, NoteIn, _admin_get, _apply, _can_read, _guard, _hist, _letterhead, _mine_get, _notify_admins,
                           _notify_emp, _now, _pdf, _settings, _settings_c, _owner_arg, owner_of_emp, owner_of_unit)

router = APIRouter(prefix="/hr/contracts", tags=["شؤون الموظفين - توقيع العقود"])
FP_ASSETS = {"signature": ("signatory_signature_id", "توقيع المسؤول"), "stamp": ("college_stamp_id", "ختم شؤون الموظفين")}
AM_STATUS = {"sent": "ملحق بانتظار توقيع الموظف", "returned": "أعاد الموظف الملحق بملاحظة", "accepted": "وقّع الموظف الملحق — بانتظار التعميد"}
BIO = {"verified": "verified", "success": "verified", "unavailable": "unavailable", "none": "unavailable"}


class AssetIn(BaseModel):
    image: str = ""


class AcceptIn(BaseModel):
    signature: str = ""
    biometric: str = "none"
    device: str = ""


class AmendIn(ContractIn):
    note: str = ""


# ══════════ توقيع وختم الطرف الأول ══════════
@router.post("/settings/first-party/{kind}")
async def upload_fp_asset(kind: str, body: AssetIn, unit_id: str = "", u: dict = Depends(get_current_user)):
    import io
    from PIL import Image
    _guard(u)
    if kind not in FP_ASSETS:
        raise HTTPException(status_code=404, detail="نوع غير معروف")
    db = get_db()
    key, label = FP_ASSETS[kind]
    owner = await _owner_arg(db, u, unit_id)
    if owner != "main" and not await db.hr_contract_settings.find_one({"_id": owner}, {"_id": 1}):
        # أول إعداد خاص بالجهة: تبدأ بنصوص الإعدادات المطبّقة عليها حالياً، بلا مسؤول/توقيع/ختم الجهة الأعلى
        base = await _settings(db, await owner_of_unit(db, owner))
        await db.hr_contract_settings.insert_one({"_id": owner, **{k: base.get(k, "") for k in ("first_party_org", "currency", "letterhead_id", "default_pay_method")}})
    if not body.image:
        await db.hr_contract_settings.update_one({"_id": owner}, {"$set": {key: ""}}, upsert=True)
        return {"ok": True, "id": ""}
    if not body.image.startswith("data:image/png;base64,"):
        raise HTTPException(status_code=400, detail=f"{label}: الصيغة PNG فقط")
    try:
        raw = base64.b64decode(body.image.split(",", 1)[1], validate=True)
        Image.open(io.BytesIO(raw)).verify()
    except Exception:
        raise HTTPException(status_code=400, detail=f"{label}: صورة غير صالحة")
    if len(raw) > 500_000:
        raise HTTPException(status_code=400, detail=f"{label}: الحد 500KB")
    aid = uuid.uuid4().hex
    await db.hr_assets.insert_one({"_id": aid, "kind": kind, "image": base64.b64encode(raw).decode(), "by_id": u.get("id"), "at": _now()})
    await db.hr_contract_settings.update_one({"_id": owner}, {"$set": {key: aid}}, upsert=True)
    return {"ok": True, "id": aid}


@router.get("/assets/{aid}")
async def get_asset(aid: str, u: dict = Depends(get_current_user)):
    _guard(u)
    doc = await get_db().hr_assets.find_one({"_id": aid})
    if not doc:
        raise HTTPException(status_code=404, detail="غير موجود")
    return Response(base64.b64decode(doc["image"]), media_type="image/png")


async def fp_snapshot(db, owner: str = "main") -> dict:
    """لقطة الطرف الأول (جهة الموظف) لحظة الإرسال — ثابتة حتى لو تغيّر المسؤول لاحقاً"""
    st = await _settings(db, owner)
    if not st.get("signatory_signature_id") or not st.get("college_stamp_id"):
        raise HTTPException(status_code=400, detail="ارفع توقيع المسؤول وختم شؤون الموظفين أولاً (عقود الموظفين ← الإعدادات)")
    return {"name": st.get("first_party_name") or "", "title": st.get("first_party_title") or "", "signature_image_id": st["signatory_signature_id"],
            "stamp_image_id": st["college_stamp_id"], "signed_at": _now()}


async def _asset(db, aid: str):
    doc = await db.hr_assets.find_one({"_id": aid}) if aid else None
    return base64.b64decode(doc["image"]) if doc else None


async def fp_for_pdf(db, fp: Optional[dict], f: dict) -> dict:
    fp = fp or {}
    return {"name": fp.get("name") or f.get("first_party_name") or "", "title": fp.get("title") or f.get("first_party_title") or "", "date": (fp.get("signed_at") or "")[:10],
            "sig": await _asset(db, fp.get("signature_image_id")), "stamp": await _asset(db, fp.get("stamp_image_id"))}


async def cur_fp(db, st: dict) -> dict:
    return {"name": st.get("first_party_name") or "", "title": st.get("first_party_title") or "",
            "sig": await _asset(db, st.get("signatory_signature_id")), "stamp": await _asset(db, st.get("college_stamp_id"))}


# ══════════ توقيع الموظف ══════════
def _h(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def contract_hash(c: dict) -> str:
    keys = ("ref_no", "employee_id", "employee_name", "national_id", "contract_date", "fields", "text")
    return _h({**{k: c.get(k) for k in keys}, "milestones": [[m.get("name"), m.get("amount"), m.get("due_date")] for m in c.get("milestones") or []]})


def amend_hash(c: dict, a: dict) -> str:
    return _h({"ref_no": c.get("ref_no"), "no": a.get("no"), "changes": a.get("changes"), "fields": a.get("fields"), "text": a.get("text"),
               "milestones": [[m.get("name"), m.get("amount"), m.get("due_date")] for m in a.get("milestones") or []]})


async def take_signature(db, request: Request, u: dict, body: AcceptIn, cid: str, h: str, scope: str) -> dict:
    from .video_production import _decode_sig
    raw = _decode_sig(body.signature)
    sid = uuid.uuid4().hex
    meta = {"id": sid, "at": _now(), "biometric": BIO.get(body.biometric, "unavailable"), "device": (body.device or "")[:120],
            "user_agent": (request.headers.get("user-agent") or "")[:200],
            "ip": (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip(),
            "hash": h, "code": h[:10].upper(), "by_id": u.get("id"), "by_name": u.get("full_name") or u.get("username", "")}
    await db.hr_signatures.insert_one({"_id": sid, "contract_id": cid, "scope": scope, "image": base64.b64encode(raw).decode(), **{k: v for k, v in meta.items() if k != "id"}})
    return meta


def bio_ar(meta: dict) -> str:
    return "مع تأكيد البصمة" if meta.get("biometric") == "verified" else "الجهاز لا يدعم البصمة"


async def sig_for_pdf(db, meta: Optional[dict], h: str) -> Optional[dict]:
    meta = meta or {}
    doc = await db.hr_signatures.find_one({"_id": meta.get("id")}) if meta.get("id") else None
    if not doc:
        return None
    return {"img": base64.b64decode(doc["image"]), "valid": h == meta.get("hash"), "at": meta["at"][:16].replace("T", " "),
            "device": meta.get("device") or "", "bio": meta.get("biometric") == "verified"}


# ══════════ ملاحق تعديل العقد ══════════
async def _changes(old: dict, new: dict) -> list:
    from services.hr_contract_pdf import HC_VARS
    out = []
    of, nf = old.get("fields") or {}, new.get("fields") or {}
    for k, nv in nf.items():
        ov = of.get(k, "")
        if str(ov or "").strip() != str(nv or "").strip() and not (k in ("salary", "hourly_rate", "max_hours_month", "max_hours_total", "piece_total") and float(ov or 0) == float(nv or 0)):
            fmt = lambda v: (f"{float(v):,.0f}" if isinstance(v, (int, float)) else str(v)) if v not in ("", None, 0, 0.0) else "—"
            out.append(f"{HC_VARS.get(k, k)}: من «{fmt(ov)}» إلى «{fmt(nv)}»")
    if (old.get("contract_date") or "") != (new.get("contract_date") or ""):
        out.append(f"تاريخ العقد: من «{old.get('contract_date') or '—'}» إلى «{new.get('contract_date') or '—'}»")
    oc = {(x.get("title") or "").strip(): x.get("body") for x in (old.get("text") or {}).get("clauses") or []}
    for x in (new.get("text") or {}).get("clauses") or []:
        t = (x.get("title") or "").strip()
        if t not in oc:
            out.append(f"إضافة بند: {t or (x.get('body') or '')[:40]}")
        elif oc[t] != x.get("body"):
            out.append(f"تعديل نص: {t or 'التمهيد'}")
    nt = {(x.get("title") or "").strip() for x in (new.get("text") or {}).get("clauses") or []}
    out += [f"حذف بند: {t}" for t in oc if t not in nt]
    om = [[m.get("name"), m.get("amount"), m.get("due_date")] for m in old.get("milestones") or []]
    if om != [[m.get("name"), m.get("amount"), m.get("due_date")] for m in new.get("milestones") or []]:
        out.append("تعديل جدول مراحل التسليم: " + "، ".join(f"{m['name']} ({m['amount']:,.0f})" for m in new.get("milestones") or []))
    return out


@router.post("/{cid}/amendment")
async def create_amendment(cid: str, body: AmendIn, u: dict = Depends(get_current_user)):
    """ملحق تعديل على عقد معمّد: يبقى العقد سارياً ببنوده الحالية حتى يوقّع الموظف الملحق ويُعمَّد"""
    db = get_db()
    c = await _admin_get(db, u, cid)
    if c["status"] != "issued":
        raise HTTPException(status_code=400, detail="ملاحق التعديل للعقود المعمّدة السارية فقط")
    if body.employee_id != c["employee_id"]:
        raise HTTPException(status_code=400, detail="لا يُغيَّر الموظف في ملحق التعديل")
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="اكتب سبب / وصف التعديل")
    old_ms = c.get("milestones") or []
    d = await _apply(db, {"milestones": old_ms, "text": c.get("text")}, body, u)
    keep = {m["id"]: m for m in d["milestones"]}
    for m in old_ms:
        if m.get("status") == "approved" and (m["id"] not in keep or abs(keep[m["id"]]["amount"] - m["amount"]) > 0.001):
            raise HTTPException(status_code=400, detail=f"المرحلة «{m['name']}» معتمدة — لا تُحذف ولا يُغيَّر مبلغها")
    changes = await _changes(c, d)
    if not changes:
        raise HTTPException(status_code=400, detail="لم تُجرِ أي تعديل على العقد")
    prev = c.get("amendment") or {}
    no = prev.get("no") or len(c.get("amendments") or []) + 1
    a = {"no": no, "status": "sent", "note": body.note.strip(), "fields": d["fields"], "text": d.get("text"), "milestones": d["milestones"],
         "contract_date": d["contract_date"], "changes": changes, "first_party_signature": await fp_snapshot(db, await owner_of_emp(db, c["employee_id"])), "employee_signature": None,
         "employee_note": "", "created_at": prev.get("created_at") or _now(), "sent_at": _now(), "by": u.get("full_name") or u.get("username", "")}
    await db.hr_contracts.update_one({"_id": c["_id"]}, {"$set": {"amendment": a}, "$push": {"history": _hist(u, f"ملحق تعديل رقم {no} — أُرسل للموظف للتوقيع", a["note"])}})
    await _notify_emp(db, c, "📝 ملحق تعديل على عقدك", f"ملحق تعديل رقم {no} على العقد {c['ref_no']} — راجعه ووقّع عليه أو أعده بملاحظة")
    await log_activity(u, "hr_contract_amend", f"ملحق تعديل {no} على العقد {c['ref_no']}")
    return {"ok": True, "no": no, "changes": changes}


def _pending(c: dict, *allowed: str) -> dict:
    a = c.get("amendment")
    if not a or a.get("status") not in allowed:
        raise HTTPException(status_code=400, detail="لا يوجد ملحق تعديل في هذه المرحلة")
    return a


@router.post("/{cid}/amendment/cancel")
async def cancel_amendment(cid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    a = _pending(c, "sent", "returned", "accepted")
    await db.hr_contracts.update_one({"_id": c["_id"]}, {"$unset": {"amendment": ""}, "$push": {"history": _hist(u, f"إلغاء ملحق التعديل رقم {a['no']}")}})
    return {"ok": True}


@router.post("/{cid}/amendment/accept")
async def accept_amendment(cid: str, body: AcceptIn, request: Request, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _mine_get(db, u, cid)
    a = _pending(c, "sent")
    meta = await take_signature(db, request, u, body, cid, amend_hash(c, a), f"amendment-{a['no']}")
    r = await db.hr_contracts.update_one({"_id": c["_id"], "amendment.status": "sent"},
                                         {"$set": {"amendment.status": "accepted", "amendment.employee_signature": meta, "amendment.accepted_at": meta["at"]},
                                          "$push": {"history": _hist(u, f"توقيع الموظف على ملحق التعديل رقم {a['no']} ({bio_ar(meta)}) — رمز التحقق {meta['code']}")}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="الملحق ليس بانتظار توقيعك")
    await _notify_admins(db, c, "📝 وقّع موظف ملحق تعديل", f"{c['employee_name']} وقّع الملحق {a['no']} على العقد {c['ref_no']} — بانتظار التعميد")
    return {"ok": True, "code": meta["code"]}


@router.post("/{cid}/amendment/return")
async def return_amendment(cid: str, body: NoteIn, u: dict = Depends(get_current_user)):
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="اكتب ملاحظتك على الملحق")
    db = get_db()
    c = await _mine_get(db, u, cid)
    a = _pending(c, "sent")
    await db.hr_contracts.update_one({"_id": c["_id"]}, {"$set": {"amendment.status": "returned", "amendment.employee_note": body.note.strip()},
                                                        "$push": {"history": _hist(u, f"أعاد الموظف ملحق التعديل رقم {a['no']}", body.note.strip())}})
    await _notify_admins(db, c, "↩️ أعاد موظف ملحق التعديل", f"{c['employee_name']} — {c['ref_no']}: {body.note.strip()}")
    return {"ok": True}


@router.post("/{cid}/amendment/issue")
async def issue_amendment(cid: str, u: dict = Depends(get_current_user)):
    """تعميد الملحق: تُطبَّق التعديلات على العقد ويُحفظ الملحق بتوقيعاته في سجل الملاحق"""
    db = get_db()
    c = await _admin_get(db, u, cid)
    a = _pending(c, "accepted")
    now = _now()
    done = {**a, "status": "issued", "issued_at": now, "issued_by": u.get("full_name") or u.get("username", ""),
            "before": {k: c.get(k) for k in ("fields", "text", "milestones", "contract_date")}}
    r = await db.hr_contracts.update_one({"_id": c["_id"], "amendment.status": "accepted"},
                                         {"$set": {"fields": a["fields"], "text": a["text"], "milestones": a["milestones"], "contract_date": a["contract_date"], "updated_at": now},
                                          "$unset": {"amendment": ""}, "$push": {"amendments": done, "history": _hist(u, f"تعميد ملحق التعديل رقم {a['no']} — أصبحت التعديلات سارية")}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="الملحق ليس بانتظار التعميد")
    await _notify_emp(db, c, "✅ تم تعميد ملحق التعديل", f"أصبح الملحق {a['no']} على العقد {c['ref_no']} سارياً")
    await log_activity(u, "hr_contract_amend_issue", f"تعميد ملحق {a['no']} على العقد {c['ref_no']}")
    return {"ok": True}


@router.get("/{cid}/amendment/pdf")
async def amendment_pdf(cid: str, no: int = 0, u: dict = Depends(get_current_user)):
    """PDF ملحق التعديل: الحالي (بدون no) أو ملحق معمّد سابق برقمه"""
    from services.hr_contract_pdf import amendment_pdf as build
    db = get_db()
    c = await _can_read(db, u, cid)
    a = next((x for x in c.get("amendments") or [] if x.get("no") == no), None) if no else c.get("amendment")
    if not a:
        raise HTTPException(status_code=404, detail="الملحق غير موجود")
    st = await _settings_c(db, c)
    h = amend_hash(c, a)
    a = {**a, "_fp": await fp_for_pdf(db, a.get("first_party_signature"), a.get("fields") or {}), "_sig": await sig_for_pdf(db, a.get("employee_signature"), h), "_hash": h[:16]}
    return _pdf(build(c, a, st, await _letterhead(db, st)), _dl_name(f"ملحق تعديل {a['no']}", c["ref_no"], c.get("employee_name")))


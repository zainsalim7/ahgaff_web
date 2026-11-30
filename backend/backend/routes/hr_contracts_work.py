"""⏱️ عقود الموظفين — الساعات (إدارة/موظف/بصمة) ومراحل العمل المقطوع (تسليم الموظف واعتماد الإدارة)"""
from datetime import datetime
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .deps import get_current_user, get_db, has_permission
from .hr_common import find_my_employee
from .hr_contracts import P_CONTRACTS, _admin_get, _balance, _can_read, _get, _hist, _mine_get, _notify_admins, _notify_emp, _now

router = APIRouter(prefix="/hr/contracts", tags=["شؤون الموظفين - عقود الموظفين (ساعات ومراحل)"])
SRC_AR = {"admin": "الإدارة", "employee": "الموظف", "attendance": "البصمة"}
ATTACH_OK = ("application/pdf", "image/jpeg", "image/png", "image/webp", "application/msword",
             "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/vnd.ms-excel",
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/zip")


class HoursIn(BaseModel):
    date: str
    hours: float
    note: str = ""


class RangeIn(BaseModel):
    date_from: str
    date_to: str


class NoteIn(BaseModel):
    note: str = ""


def _hm(t: str) -> int:
    h, m = (t or "0:0").split(":")[:2]
    return int(h) * 60 + int(m)


def _rate(c: dict) -> float:
    return float((c.get("fields") or {}).get("hourly_rate") or 0)


def _need_hours(c: dict, ended_ok: bool = False):
    if c["status"] not in (("issued", "ended") if ended_ok else ("issued",)):
        raise HTTPException(status_code=400, detail="تُسجَّل الساعات بعد تعميد العقد وأثناء سريانه")
    if _rate(c) <= 0:
        raise HTTPException(status_code=400, detail="هذا العقد ليس فيه سعر ساعة")


def _cap_error(c: dict, date: str, hours: float, skip_id: str = "") -> Optional[str]:
    f = c.get("fields") or {}
    ok = [h for h in c.get("hours") or [] if h["status"] == "approved" and h["id"] != skip_id]
    mm, mt = float(f.get("max_hours_month") or 0), float(f.get("max_hours_total") or 0)
    month = sum(h["hours"] for h in ok if h["date"][:7] == date[:7])
    if mm and month + hours > mm + 1e-6:
        return f"يتجاوز الحد الشهري ({mm:g} ساعة) — المعتمد في {date[:7]}: {month:g}"
    total = sum(h["hours"] for h in ok)
    if mt and total + hours > mt + 1e-6:
        return f"يتجاوز الحد الكلي للعقد ({mt:g} ساعة) — المعتمد: {total:g}"
    return None


def _dup(c: dict, date: str) -> bool:
    return any(h["date"] == date and h["status"] != "rejected" for h in c.get("hours") or [])


def _ledger_for_hours(c: dict, h: dict, by: str) -> dict:
    amt = round(h["hours"] * _rate(c), 2)
    return {"id": str(ObjectId()), "kind": "hours", "amount": amt, "date": h["date"], "note": f"{h['hours']:g} ساعة × {_rate(c):g}" + (f" — {h['note']}" if h.get("note") else ""),
            "period": h["date"][:7], "ref_id": h["id"], "created_at": _now(), "created_by": by}


def _valid_hours(body: HoursIn):
    if not body.date or len(body.date) < 10:
        raise HTTPException(status_code=400, detail="التاريخ مطلوب")
    if not 0 < body.hours <= 24:
        raise HTTPException(status_code=400, detail="عدد الساعات بين 0 و24")


@router.post("/{cid}/hours")
async def add_hours(cid: str, body: HoursIn, u: dict = Depends(get_current_user)):
    """الإدارة: تُعتمد مباشرة · الموظف: بانتظار اعتماد المسؤول"""
    db = get_db()
    _valid_hours(body)
    admin = has_permission(u, P_CONTRACTS)
    c = await _get(db, cid)
    me = await find_my_employee(db, u)
    own = bool(me and str(me["_id"]) == c["employee_id"])
    c = await (_admin_get(db, u, cid) if admin and not own else _mine_get(db, u, cid))
    _need_hours(c)
    date = body.date[:10]
    if _dup(c, date):
        raise HTTPException(status_code=400, detail=f"يوجد قيد ساعات لتاريخ {date} — عدّله أو احذفه")
    by = u.get("full_name") or u.get("username", "")
    h = {"id": str(ObjectId()), "date": date, "hours": round(body.hours, 2), "note": body.note.strip(), "source": "admin" if admin and not own else "employee",
         "status": "pending", "created_at": _now(), "created_by": by}
    upd: dict = {}
    if h["source"] == "admin":
        err = _cap_error(c, date, h["hours"])
        if err:
            raise HTTPException(status_code=400, detail=err)
        h.update(status="approved", approved_at=_now(), approved_by=by)
        upd = {"ledger": _ledger_for_hours(c, h, by)}
    await db.hr_contracts.update_one({"_id": c["_id"]}, {"$push": {"hours": h, **upd}})
    if h["source"] == "employee":
        await _notify_admins(db, c, "⏱️ ساعات عمل بانتظار الاعتماد", f"{c['employee_name']}: {h['hours']:g} ساعة بتاريخ {date}")
    else:
        await _notify_emp(db, c, "⏱️ اعتُمدت ساعات عمل لك", f"{h['hours']:g} ساعة بتاريخ {date}")
    return {"ok": True, "id": h["id"], "status": h["status"]}


@router.post("/{cid}/hours/from-attendance")
async def hours_from_attendance(cid: str, body: RangeIn, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    _need_hours(c)
    if not body.date_from or not body.date_to or body.date_to < body.date_from:
        raise HTTPException(status_code=400, detail="حدّد فترة صحيحة")
    by = u.get("full_name") or u.get("username", "")
    added, skipped, capped, items, led = 0, 0, 0, [], []
    recs = await db.hr_attendance.find({"employee_id": c["employee_id"], "date": {"$gte": body.date_from[:10], "$lte": body.date_to[:10]}}).sort("date", 1).to_list(400)
    work = {**c, "hours": list(c.get("hours") or [])}
    for r in recs:
        if not r.get("check_in") or not r.get("check_out"):
            skipped += 1
            continue
        try:
            mins = _hm(r["check_out"]) - _hm(r["check_in"])
            if mins < 0:
                mins += 24 * 60
        except (ValueError, TypeError):
            skipped += 1
            continue
        hrs = round(mins / 60, 2)
        if hrs <= 0 or _dup(work, r["date"]):
            skipped += 1
            continue
        if _cap_error(work, r["date"], hrs):
            capped += 1
            continue
        h = {"id": str(ObjectId()), "date": r["date"], "hours": hrs, "note": f"بصمة {r['check_in']}–{r['check_out']}", "source": "attendance", "status": "approved",
             "created_at": _now(), "created_by": by, "approved_at": _now(), "approved_by": by}
        work["hours"].append(h)
        items.append(h)
        led.append(_ledger_for_hours(c, h, by))
        added += 1
    if items:
        await db.hr_contracts.update_one({"_id": c["_id"]}, {"$push": {"hours": {"$each": items}, "ledger": {"$each": led}, "history": _hist(u, f"سحب {added} يوم من البصمة")}})
        await _notify_emp(db, c, "⏱️ اعتُمدت ساعات من سجل الحضور", f"{added} يوم · {sum(h['hours'] for h in items):g} ساعة")
    return {"added": added, "skipped": skipped, "capped": capped, "hours": round(sum(h["hours"] for h in items), 2),
            "message": f"أُضيف {added} يوم" + (f" · تُخطّي {skipped} (بلا انصراف أو مسجّل مسبقاً)" if skipped else "") + (f" · {capped} يتجاوز الحد" if capped else "")}


@router.post("/{cid}/hours/{hid}/approve")
async def approve_hours(cid: str, hid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    _need_hours(c, ended_ok=True)
    h = next((h for h in c.get("hours") or [] if h["id"] == hid), None)
    if not h or h["status"] != "pending":
        raise HTTPException(status_code=400, detail="لا يوجد قيد بانتظار الاعتماد")
    err = _cap_error(c, h["date"], h["hours"])
    if err:
        raise HTTPException(status_code=400, detail=err)
    by = u.get("full_name") or u.get("username", "")
    r = await db.hr_contracts.update_one({"_id": c["_id"], "hours": {"$elemMatch": {"id": hid, "status": "pending"}}},
                                         {"$set": {"hours.$.status": "approved", "hours.$.approved_at": _now(), "hours.$.approved_by": by}, "$push": {"ledger": _ledger_for_hours(c, h, by)}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="لا يوجد قيد بانتظار الاعتماد")
    await _notify_emp(db, c, "✅ اعتُمدت ساعاتك", f"{h['hours']:g} ساعة بتاريخ {h['date']}")
    return {"ok": True}


@router.post("/{cid}/hours/{hid}/reject")
async def reject_hours(cid: str, hid: str, body: NoteIn, u: dict = Depends(get_current_user)):
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="اكتب سبب الرفض")
    db = get_db()
    c = await _admin_get(db, u, cid)
    r = await db.hr_contracts.update_one({"_id": c["_id"], "hours": {"$elemMatch": {"id": hid, "status": "pending"}}},
                                         {"$set": {"hours.$.status": "rejected", "hours.$.reject_note": body.note.strip(), "hours.$.rejected_at": _now()}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="لا يوجد قيد بانتظار الاعتماد")
    h = next(h for h in c["hours"] if h["id"] == hid)
    await _notify_emp(db, c, "❌ رُفض قيد ساعات", f"{h['hours']:g} ساعة بتاريخ {h['date']}: {body.note.strip()}")
    return {"ok": True}


@router.delete("/{cid}/hours/{hid}")
async def delete_hours(cid: str, hid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _get(db, cid)
    h = next((h for h in c.get("hours") or [] if h["id"] == hid), None)
    if not h:
        raise HTTPException(status_code=404, detail="القيد غير موجود")
    me = await find_my_employee(db, u)
    if me and str(me["_id"]) == c["employee_id"] and not has_permission(u, P_CONTRACTS):
        if h["status"] != "pending" or h["source"] != "employee":
            raise HTTPException(status_code=400, detail="تحذف فقط ساعاتك التي لم تُعتمد بعد")
    else:
        c = await _admin_get(db, u, cid)
    upd: dict = {"$pull": {"hours": {"id": hid}}}
    if h["status"] == "approved":
        rest = [x for x in c.get("ledger") or [] if x.get("ref_id") != hid]
        b = _balance({**c, "ledger": rest})
        if b["balance"] - b["pending"] < -0.001:
            raise HTTPException(status_code=400, detail="لا يمكن الحذف: صُرفت مبالغ مقابل هذه الساعات وسيصبح الرصيد سالباً")
        upd["$pull"]["ledger"] = {"ref_id": hid}
    upd["$push"] = {"history": _hist(u, f"حذف قيد ساعات {h['date']} ({h['hours']:g})")}
    await db.hr_contracts.update_one({"_id": c["_id"]}, upd)
    return {"ok": True}


# ══════════ مراحل العمل المقطوع ══════════
def _ms(c: dict, mid: str) -> dict:
    m = next((m for m in c.get("milestones") or [] if m["id"] == mid), None)
    if not m:
        raise HTTPException(status_code=404, detail="المرحلة غير موجودة")
    if c["status"] != "issued":
        raise HTTPException(status_code=400, detail="تُتابَع المراحل بعد تعميد العقد وأثناء سريانه")
    return m


@router.post("/{cid}/milestones/{mid}/submit")
async def submit_milestone(cid: str, mid: str, note: str = Form(""), file: Optional[UploadFile] = File(None), u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _mine_get(db, u, cid)
    m = _ms(c, mid)
    if m["status"] not in ("open", "rejected"):
        raise HTTPException(status_code=400, detail="المرحلة مسلّمة أو معتمدة")
    if not note.strip() and not file:
        raise HTTPException(status_code=400, detail="اكتب ملاحظة الإنجاز أو أرفق ملفاً")
    st: dict = {"milestones.$.status": "submitted", "milestones.$.submit_note": note.strip(), "milestones.$.submitted_at": _now(), "milestones.$.reject_note": ""}
    if file:
        if file.content_type not in ATTACH_OK:
            raise HTTPException(status_code=400, detail="صيغة الملف غير مدعومة (PDF/صورة/Word/Excel/ZIP)")
        data = await file.read()
        if not data or len(data) > 20 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="الملف فارغ أو يتجاوز 20MB")
        from services.storage_service import upload_file
        stored = upload_file(data, file.filename or "file", file.content_type, f"hr_contracts/{c['employee_id']}")
        st.update({"milestones.$.file_path": stored["storage_path"], "milestones.$.file_name": stored["original_filename"], "milestones.$.file_type": file.content_type})
    await db.hr_contracts.update_one({"_id": c["_id"], "milestones.id": mid}, {"$set": st})
    await _notify_admins(db, c, "📦 تسليم مرحلة عمل", f"{c['employee_name']} سلّم «{m['name']}» في العقد {c['ref_no']} — بانتظار الاعتماد")
    return {"ok": True}


@router.get("/{cid}/milestones/{mid}/file")
async def milestone_file(cid: str, mid: str, u: dict = Depends(get_current_user)):
    import io
    from urllib.parse import quote
    from fastapi.responses import StreamingResponse
    from services.storage_service import get_object
    db = get_db()
    c = await _can_read(db, u, cid)
    m = next((m for m in c.get("milestones") or [] if m["id"] == mid), None)
    if not m or not m.get("file_path"):
        raise HTTPException(status_code=404, detail="لا يوجد ملف")
    try:
        data, ct = get_object(m["file_path"])
    except Exception:
        raise HTTPException(status_code=404, detail="تعذّر جلب الملف")
    return StreamingResponse(io.BytesIO(data), media_type=m.get("file_type") or ct, headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(m.get('file_name') or 'file')}"})


@router.post("/{cid}/milestones/{mid}/approve")
async def approve_milestone(cid: str, mid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    m = _ms(c, mid)
    if m["status"] == "approved":
        raise HTTPException(status_code=400, detail="المرحلة معتمدة مسبقاً")
    by = u.get("full_name") or u.get("username", "")
    led = {"id": str(ObjectId()), "kind": "milestone", "amount": m["amount"], "date": datetime.now().date().isoformat(), "note": m["name"], "period": "",
           "ref_id": mid, "created_at": _now(), "created_by": by}
    r = await db.hr_contracts.update_one({"_id": c["_id"], "milestones": {"$elemMatch": {"id": mid, "status": {"$ne": "approved"}}}},
                                         {"$set": {"milestones.$.status": "approved", "milestones.$.approved_at": _now(), "milestones.$.approved_by": by},
                                          "$push": {"ledger": led, "history": _hist(u, f"اعتماد إنجاز «{m['name']}»")}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="المرحلة معتمدة مسبقاً")
    await _notify_emp(db, c, "✅ اعتُمد إنجاز مرحلة", f"«{m['name']}» — استحقاق {m['amount']:,.0f}")
    return {"ok": True}


@router.post("/{cid}/milestones/{mid}/reject")
async def reject_milestone(cid: str, mid: str, body: NoteIn, u: dict = Depends(get_current_user)):
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="اكتب ملاحظات الرفض المطلوب تعديلها")
    db = get_db()
    c = await _admin_get(db, u, cid)
    m = _ms(c, mid)
    r = await db.hr_contracts.update_one({"_id": c["_id"], "milestones": {"$elemMatch": {"id": mid, "status": "submitted"}}},
                                         {"$set": {"milestones.$.status": "rejected", "milestones.$.reject_note": body.note.strip()}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="المرحلة ليست مسلّمة")
    await _notify_emp(db, c, "↩️ مرحلة تحتاج تعديلاً", f"«{m['name']}»: {body.note.strip()}")
    return {"ok": True}


@router.post("/{cid}/milestones/{mid}/reopen")
async def reopen_milestone(cid: str, mid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    m = _ms(c, mid)
    if m["status"] != "approved":
        raise HTTPException(status_code=400, detail="المرحلة غير معتمدة")
    b = _balance({**c, "ledger": [x for x in c.get("ledger") or [] if x.get("ref_id") != mid]})
    if b["balance"] - b["pending"] < -0.001:
        raise HTTPException(status_code=400, detail="لا يمكن: صُرفت مبالغ مقابل هذه المرحلة وسيصبح الرصيد سالباً")
    await db.hr_contracts.update_one({"_id": c["_id"], "milestones.id": mid}, {"$set": {"milestones.$.status": "submitted" if m.get("submitted_at") else "open"},
                                                                             "$unset": {"milestones.$.approved_at": "", "milestones.$.approved_by": ""}, "$pull": {"ledger": {"ref_id": mid}},
                                                                             "$push": {"history": _hist(u, f"إلغاء اعتماد «{m['name']}»")}})
    return {"ok": True}

"""✏️ طلبات تعديل البيانات الشخصية: الموظف يطلب تغيير هاتف/بريد/عنوان/مؤهل/… من التطبيق → HR يعتمد فيُحفظ في ملفه أو يرفض بسبب"""
import io
from datetime import datetime
from typing import List, Optional
from urllib.parse import quote

from bson import ObjectId
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .deps import get_db, get_current_user, log_activity
from .hr import ACADEMIC_RANKS, CATEGORIES, CONTRACT_TYPES, QUAL_LEVELS, STATUSES as EMP_STATUSES, _push_rank
from .hr_common import P_MANAGE, _now, _today, _oid, _ser, _can_view, _guard, find_my_employee, employee_user_ids, notify_users, hr_manager_user_ids, enrich_employee_refs

router = APIRouter(prefix="/hr/profile-requests", tags=["شؤون الموظفين - تعديل البيانات"])

EDITABLE_FIELDS = {"phone": "رقم الهاتف", "email": "البريد الإلكتروني", "address": "العنوان", "emergency_contact": "جهة اتصال للطوارئ",
                   "qualification": "المؤهل العلمي", "specialization": "التخصص", "national_id": "رقم الهوية", "id_expiry_date": "تاريخ انتهاء الهوية", "birth_date": "تاريخ الميلاد",
                   "gender": "الجنس", "nationality": "الجنسية", "birth_place": "محل الميلاد", "qualification_level": "درجة المؤهل", "exact_specialization": "التخصص الدقيق",
                   "qualification_university": "الجامعة المتخرج منها", "qualification_country": "بلد التخرج", "qualification_date": "تاريخ الحصول على المؤهل", "academic_rank": "اللقب العلمي"}
STATUSES = {"pending": "بانتظار الاعتماد", "approved": "معتمد", "rejected": "مرفوض", "cancelled": "ملغى"}
OPTIONS = {"gender": ["ذكر", "أنثى"], "qualification_level": QUAL_LEVELS, "academic_rank": ACADEMIC_RANKS}
ACADEMIC_ONLY = ("academic_rank",)
ATTACH_REQUIRED = ("academic_rank",)
REQUIRED = ("gender", "nationality", "qualification_level", "academic_rank")  # ما يعتمد عليه مركز الإحصاء
RECOMMENDED = ("birth_place", "exact_specialization", "qualification_university", "qualification_country", "qualification_date")
CAMPAIGN_FIELDS = ("gender", "nationality", "birth_place", "qualification_level", "exact_specialization", "qualification_university", "qualification_country", "qualification_date", "academic_rank")
ALLOWED = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MAX_MB = 10


class RequestIn(BaseModel):
    changes: dict  # {field: new_value}
    note: str = ""
    attachment_ids: List[str] = []


class DecisionIn(BaseModel):
    note: str = ""
    changes: Optional[dict] = None  # HR قد يصحّح القيم قبل الاعتماد
    rejected: Optional[dict] = None  # {field: سبب} — حقول تُرفض ويُعتمد الباقي


class CampaignIn(BaseModel):
    enabled: bool = False
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    message: str = ""
    fields: List[str] = list(CAMPAIGN_FIELDS)


async def get_campaign(db) -> dict:
    """حملة «تحديث البيانات» التي تفتحها الشؤون الإدارية: خارجها لا تظهر الحقول الإحصائية للموظف"""
    c = await db.hr_profile_campaign.find_one({"_id": "current"}) or {}
    today = _today()
    c = {"enabled": bool(c.get("enabled")), "start_date": c.get("start_date") or None, "end_date": c.get("end_date") or None, "message": c.get("message") or "",
         "fields": [k for k in (c.get("fields") or CAMPAIGN_FIELDS) if k in CAMPAIGN_FIELDS], "updated_by_name": c.get("updated_by_name", ""), "updated_at": c.get("updated_at", "")}
    c["active"] = c["enabled"] and (not c["start_date"] or c["start_date"] <= today) and (not c["end_date"] or today <= c["end_date"])
    c["state"] = "مفتوحة" if c["active"] else "مغلقة" if not c["enabled"] else "لم تبدأ بعد" if c["start_date"] and today < c["start_date"] else "انتهت مدتها"
    return c


def _fields_for(emp: dict, camp: Optional[dict] = None) -> dict:
    """camp=None ⇒ كل الحقول (للاعتماد من الشؤون الإدارية)؛ وإلا تُحجب حقول الحملة غير المفتوحة"""
    opened = None if camp is None else (camp["fields"] if camp["active"] else [])
    return {k: v for k, v in EDITABLE_FIELDS.items() if (k not in ACADEMIC_ONLY or emp.get("category") == "academic") and (opened is None or k not in CAMPAIGN_FIELDS or k in opened)}


def missing_fields(emp: dict, keys=REQUIRED, camp: Optional[dict] = None) -> list:
    return [k for k in keys if k in _fields_for(emp, camp) and not str(emp.get(k) or "").strip()]


def _check(changes: dict, emp: dict, camp: Optional[dict] = None):
    for k, v in changes.items():
        if k not in _fields_for(emp, camp):
            raise HTTPException(status_code=400, detail=f"«{EDITABLE_FIELDS.get(k, k)}» غير متاح للتعديل حالياً — تفتحه الشؤون الإدارية عند طلب تحديث البيانات" if k in _fields_for(emp) else f"«{EDITABLE_FIELDS.get(k, k)}» لا يُعدَّل لهذا الموظف")
        if k in OPTIONS and v and v not in OPTIONS[k]:
            raise HTTPException(status_code=400, detail=f"قيمة «{EDITABLE_FIELDS[k]}» ليست من القائمة المعتمدة")
        if k.endswith("_date") and v:
            try:
                datetime.strptime(v, "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail=f"صيغة «{EDITABLE_FIELDS[k]}» غير صحيحة (YYYY-MM-DD)")


def _view(r: dict) -> dict:
    d = _ser(r)
    rej = r.get("rejected_fields") or {}
    d["status_label"] = "معتمد جزئياً" if r.get("status") == "approved" and rej else STATUSES.get(r.get("status"), r.get("status"))
    st = r.get("status")
    d["changes_view"] = [{"field": k, "label": EDITABLE_FIELDS.get(k, k), "old": (r.get("old_values") or {}).get(k, ""), "new": v, "options": OPTIONS.get(k),
                          "decision": "rejected" if (k in rej or st == "rejected") else st, "reason": rej.get(k) or (r.get("decision_note", "") if st == "rejected" else "")}
                         for k, v in (r.get("changes") or {}).items()]
    d["attachments"] = r.get("attachments") or []
    return d


async def _load(db, rid: str) -> dict:
    r = await db.hr_profile_requests.find_one({"_id": _oid(rid)})
    if not r:
        raise HTTPException(status_code=404, detail="الطلب غير موجود")
    return r


@router.get("/meta")
async def meta(current_user: dict = Depends(get_current_user)):
    return {"fields": EDITABLE_FIELDS, "statuses": STATUSES, "options": OPTIONS, "academic_only": list(ACADEMIC_ONLY), "attachment_required": list(ATTACH_REQUIRED),
            "required": list(REQUIRED), "recommended": list(RECOMMENDED), "attachment_types": list(ALLOWED), "attachment_max_mb": MAX_MB}


@router.get("/campaign")
async def campaign_get(current_user: dict = Depends(get_current_user)):
    if not _can_view(current_user):
        raise HTTPException(status_code=403, detail="غير مصرح")
    return {**await get_campaign(get_db()), "all_fields": {k: EDITABLE_FIELDS[k] for k in CAMPAIGN_FIELDS}}


@router.put("/campaign")
async def campaign_set(data: CampaignIn, current_user: dict = Depends(get_current_user)):
    _guard(current_user, P_MANAGE)
    for v, lab in ((data.start_date, "تاريخ البداية"), (data.end_date, "تاريخ النهاية")):
        if v:
            try:
                datetime.strptime(v, "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail=f"صيغة {lab} غير صحيحة (YYYY-MM-DD)")
    if data.start_date and data.end_date and data.end_date < data.start_date:
        raise HTTPException(status_code=400, detail="تاريخ النهاية قبل تاريخ البداية")
    fields = [k for k in CAMPAIGN_FIELDS if k in data.fields]
    if data.enabled and not fields:
        raise HTTPException(status_code=400, detail="اختر حقلاً واحداً على الأقل")
    db = get_db()
    await db.hr_profile_campaign.update_one({"_id": "current"}, {"$set": {"enabled": data.enabled, "start_date": data.start_date or None, "end_date": data.end_date or None, "message": data.message.strip(),
                                                                         "fields": fields, "updated_by_name": current_user.get("full_name", ""), "updated_at": _now()}}, upsert=True)
    await log_activity(current_user, "hr_profile_campaign", "settings", "current", "حملة تحديث البيانات", {"enabled": data.enabled, "start_date": data.start_date, "end_date": data.end_date, "fields": fields})
    c = await get_campaign(db)
    return {**c, "message_text": f"حُفظ — الحملة الآن: {c['state']}"}


@router.post("/campaign/notify")
async def campaign_notify(dry: bool = False, current_user: dict = Depends(get_current_user)):
    """إشعار من تنقصه حقول الحملة المفتوحة ليكملها من تطبيقه"""
    _guard(current_user, P_MANAGE)
    return await send_reminders(get_db(), current_user, None, dry)


async def send_reminders(db, current_user: dict, only_ids: Optional[set], dry: bool) -> dict:
    from datetime import timedelta, timezone
    camp = await get_campaign(db)
    if not camp["active"]:
        raise HTTPException(status_code=400, detail=f"حملة تحديث البيانات {camp['state']} — افتحها من «طلبات تعديل البيانات» في الشؤون الإدارية أولاً")
    now = datetime.now(timezone.utc)
    last = await db.hr_profile_reminders.find_one(sort=[("at", -1)])
    if not dry and last and last["at"] > (now - timedelta(hours=12)).isoformat():
        raise HTTPException(status_code=400, detail="أُرسل تذكير خلال آخر 12 ساعة — انتظر قبل إعادة الإرسال")
    pending = {r["employee_id"] async for r in db.hr_profile_requests.find({"status": "pending"}, {"employee_id": 1})}
    lacking = {}
    async for e in db.employees.find({"is_deleted": {"$ne": True}, "status": {"$ne": "ended"}}):
        m = missing_fields(e, camp["fields"], camp)
        if m and (only_ids is None or str(e["_id"]) in only_ids) and str(e["_id"]) not in pending:
            lacking[str(e["_id"])] = m
    users = await employee_user_ids(db, list(lacking))
    out = {"reminded": len(users), "no_account": len(lacking) - len(users)}
    if dry:
        return out
    tail = (f" حتى {camp['end_date']}." if camp["end_date"] else ".") + (f" {camp['message']}" if camp["message"] else "")
    for eid, uid in users.items():
        await notify_users(db, [uid], "أكمل بياناتك", "تطلب الشؤون الإدارية إكمال: " + "، ".join(EDITABLE_FIELDS[k] for k in lacking[eid]) + " من «طلب تعديل بياناتي»" + tail,
                           "hr_profile", {"data": {"route": "/hr-profile-requests", "kind": "profile_incomplete"}})
    await db.hr_profile_reminders.insert_one({"at": now.isoformat(), "by": current_user.get("full_name", ""), **out})
    return {**out, "message": f"أُرسل التذكير إلى {len(users)} موظفاً" + (f" — {out['no_account']} بلا حساب دخول لم يصلهم" if out["no_account"] else "")}


@router.get("/my")
async def my_requests(current_user: dict = Depends(get_current_user)):
    db = get_db()
    emp = await find_my_employee(db, current_user)
    if not emp:
        return {"profile": None, "items": [], "current": {}}
    items = [_view(r) for r in await db.hr_profile_requests.find({"employee_id": str(emp["_id"])}).sort("created_at", -1).to_list(100)]
    camp = await get_campaign(db)
    fields = _fields_for(emp, camp)
    pending = next((r for r in items if r["status"] == "pending"), None)
    field_status = {}
    for r in reversed(items):  # الأحدث يغلب
        if r["status"] == "cancelled":
            continue
        for c in r["changes_view"]:
            field_status[c["field"]] = {"decision": c["decision"], "reason": c["reason"], "value": c["new"], "request_id": r["id"]}
    unit = await db.org_units.find_one({"_id": ObjectId(emp["org_unit_id"])}, {"name": 1}) if ObjectId.is_valid(str(emp.get("org_unit_id") or "")) else None
    readonly = [{"label": lab, "value": val} for lab, val in (("الرقم الوظيفي", emp.get("employee_no")), ("الفئة", CATEGORIES.get(emp.get("category"))), ("المسمى الوظيفي", emp.get("job_title")),
                                                              ("الوحدة", (unit or {}).get("name")), ("نوع التعاقد", CONTRACT_TYPES.get(emp.get("contract_type"))),
                                                              ("الحالة الوظيفية", EMP_STATUSES.get(emp.get("status"))), ("صفة الانتماء", emp.get("affiliation")), ("جهة الانتداب", emp.get("home_institution"))) if val]
    return {"profile": {"id": str(emp["_id"]), "full_name": emp.get("full_name", ""), "category": emp.get("category") or ""}, "current": {k: emp.get(k) or "" for k in fields}, "items": items,
            "has_pending": bool(pending), "pending_fields": [c["field"] for c in pending["changes_view"]] if pending else [], "fields": fields,
            "missing": missing_fields(emp, REQUIRED, camp), "recommended_missing": missing_fields(emp, RECOMMENDED, camp),
            "campaign": {k: camp[k] for k in ("active", "message", "start_date", "end_date", "fields")}, "field_status": field_status, "readonly": readonly}


@router.post("/my/attachment")
async def upload_attachment(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    emp = await find_my_employee(db, current_user)
    if not emp:
        raise HTTPException(status_code=404, detail="لا يوجد ملف إداري مرتبط بحسابك")
    if file.content_type not in ALLOWED:
        raise HTTPException(status_code=400, detail="صيغة الملف غير مدعومة (PDF أو صورة)")
    data = await file.read()
    if not data or len(data) > MAX_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"الملف فارغ أو يتجاوز {MAX_MB}MB")
    from services.storage_service import upload_file
    stored = upload_file(data, file.filename or f"attachment.{ALLOWED[file.content_type]}", file.content_type, f"hr_profile_requests/{emp['_id']}")
    r = await db.hr_profile_attachments.insert_one({"employee_id": str(emp["_id"]), "storage_path": stored["storage_path"], "original_filename": stored["original_filename"],
                                                    "content_type": file.content_type, "size": stored["size"], "request_id": None, "created_at": _now()})
    return {"id": str(r.inserted_id), "name": stored["original_filename"]}


@router.get("/attachment/{aid}")
async def get_attachment(aid: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    a = await db.hr_profile_attachments.find_one({"_id": _oid(aid)})
    if not a:
        raise HTTPException(status_code=404, detail="المرفق غير موجود")
    emp = await find_my_employee(db, current_user)
    if not (emp and str(emp["_id"]) == a["employee_id"]) and not _can_view(current_user):
        raise HTTPException(status_code=403, detail="غير مصرح")
    from services.storage_service import get_object
    try:
        data, ct = get_object(a["storage_path"])
    except Exception:
        raise HTTPException(status_code=404, detail="تعذّر جلب الملف من التخزين")
    return StreamingResponse(io.BytesIO(data), media_type=a.get("content_type") or ct, headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(a.get('original_filename') or 'attachment')}"})


@router.post("/my")
async def request_change(data: RequestIn, current_user: dict = Depends(get_current_user)):
    db = get_db()
    emp = await find_my_employee(db, current_user)
    if not emp:
        raise HTTPException(status_code=404, detail="لا يوجد ملف إداري مرتبط بحسابك")
    changes = {k: str(v).strip() for k, v in (data.changes or {}).items() if k in EDITABLE_FIELDS and str(v or "").strip() != str(emp.get(k) or "").strip()}
    if not changes:
        raise HTTPException(status_code=400, detail="لا توجد تغييرات فعلية على البيانات")
    _check(changes, emp, await get_campaign(db))
    if await db.hr_profile_requests.count_documents({"employee_id": str(emp["_id"]), "status": "pending"}):
        raise HTTPException(status_code=400, detail="لديك طلب تعديل معلّق — انتظر قراره أو ألغِه أولاً")
    aids = [ObjectId(a) for a in data.attachment_ids if ObjectId.is_valid(a)]
    atts = await db.hr_profile_attachments.find({"_id": {"$in": aids}, "employee_id": str(emp["_id"]), "request_id": None}).to_list(20) if aids else []
    need = [EDITABLE_FIELDS[k] for k in ATTACH_REQUIRED if changes.get(k)]
    if need and not atts:
        raise HTTPException(status_code=400, detail=f"أرفق صورة المستند المؤيِّد لتعديل: {'، '.join(need)}")
    doc = {"employee_id": str(emp["_id"]), "changes": changes, "old_values": {k: emp.get(k) or "" for k in changes}, "note": data.note.strip(), "status": "pending",
           "attachments": [{"id": str(a["_id"]), "name": a.get("original_filename", "")} for a in atts], "requested_by": current_user["id"], "created_at": _now()}
    r = await db.hr_profile_requests.insert_one(doc)
    if atts:
        await db.hr_profile_attachments.update_many({"_id": {"$in": [a["_id"] for a in atts]}}, {"$set": {"request_id": str(r.inserted_id)}})
    labels = "، ".join(EDITABLE_FIELDS[k] for k in changes)
    await notify_users(db, await hr_manager_user_ids(db, P_MANAGE), "طلب تعديل بيانات موظف", f"{emp.get('full_name', '')} يطلب تعديل: {labels}", "hr_profile", {"request_id": str(r.inserted_id)})
    return {"message": "تم إرسال طلب التعديل — سيُحفظ بعد اعتماد شؤون الموظفين", "id": str(r.inserted_id)}


@router.post("/{rid}/cancel")
async def cancel_request(rid: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    r = await _load(db, rid)
    emp = await find_my_employee(db, current_user)
    if not (emp and str(emp["_id"]) == r["employee_id"]) and not _can_view(current_user):
        raise HTTPException(status_code=403, detail="غير مصرح")
    if r["status"] != "pending":
        raise HTTPException(status_code=400, detail="لا يمكن إلغاء طلب تم البت فيه")
    await db.hr_profile_requests.update_one({"_id": r["_id"]}, {"$set": {"status": "cancelled", "decided_at": _now()}})
    return {"message": "تم إلغاء الطلب"}


@router.get("")
async def list_requests(status: Optional[str] = None, current_user: dict = Depends(get_current_user)):
    if not _can_view(current_user):
        raise HTTPException(status_code=403, detail="غير مصرح")
    db = get_db()
    q = {"status": {"$in": status.split(",")}} if status else {}
    items = [_view(r) for r in await db.hr_profile_requests.find(q).sort("created_at", -1).to_list(500)]
    await enrich_employee_refs(db, items)
    return {"items": items, "counts": {s: await db.hr_profile_requests.count_documents({"status": s}) for s in STATUSES}}


@router.post("/{rid}/approve")
async def approve_request(rid: str, data: DecisionIn, current_user: dict = Depends(get_current_user)):
    _guard(current_user, P_MANAGE)
    db = get_db()
    r = await _load(db, rid)
    if r["status"] != "pending":
        raise HTTPException(status_code=400, detail="الطلب ليس معلّقاً")
    rejected = {k: str(v or "").strip() for k, v in (data.rejected or {}).items() if k in r["changes"]}
    if any(not v for v in rejected.values()):
        raise HTTPException(status_code=400, detail="اذكر سبب الرفض لكل حقل مرفوض")
    changes = {k: str(v).strip() for k, v in (data.changes or r["changes"]).items() if k in EDITABLE_FIELDS and k not in rejected}
    if not changes:
        raise HTTPException(status_code=400, detail="لا توجد تغييرات لاعتمادها")
    emp = await db.employees.find_one({"_id": ObjectId(r["employee_id"])})
    if not emp:
        raise HTTPException(status_code=404, detail="الموظف غير موجود")
    _check(changes, emp)
    await db.employees.update_one({"_id": emp["_id"]}, {"$set": {**changes, "updated_at": _now()},
                                  "$push": {"history": {"at": _now(), "by": current_user.get("full_name", ""), "action": "profile_request", "changes": changes, "request_id": rid}}})
    if "academic_rank" in changes:
        await _push_rank(db, {"academic_rank": changes["academic_rank"], "teacher_id": emp.get("teacher_id")})
    stored = {**changes, **{k: r["changes"][k] for k in rejected}}
    await db.hr_profile_requests.update_one({"_id": r["_id"]}, {"$set": {"status": "approved", "changes": stored, "rejected_fields": rejected, "decided_by": current_user["id"], "decided_by_name": current_user.get("full_name", ""), "decided_at": _now(), "decision_note": data.note.strip()}})
    await log_activity(current_user, "hr_profile_request_approve", "employee", r["employee_id"], emp.get("full_name", ""), {"changes": changes, "rejected": rejected})
    uid = (await employee_user_ids(db, [r["employee_id"]])).get(r["employee_id"])
    if uid:
        msg = "حُدِّثت بياناتك في ملفك الإداري: " + "، ".join(EDITABLE_FIELDS[k] for k in changes)
        if rejected:
            msg += " — ولم يُعتمد: " + "؛ ".join(f"{EDITABLE_FIELDS[k]} ({v})" for k, v in rejected.items())
        await notify_users(db, [uid], "تم اعتماد تعديل بياناتك", msg, "hr_profile", {"request_id": rid})
    return {"message": "تم اعتماد التعديل وحفظه في ملف الموظف"}


@router.post("/{rid}/reject")
async def reject_request(rid: str, data: DecisionIn, current_user: dict = Depends(get_current_user)):
    _guard(current_user, P_MANAGE)
    db = get_db()
    r = await _load(db, rid)
    if r["status"] != "pending":
        raise HTTPException(status_code=400, detail="الطلب ليس معلّقاً")
    if not data.note.strip():
        raise HTTPException(status_code=400, detail="اذكر سبب الرفض")
    await db.hr_profile_requests.update_one({"_id": r["_id"]}, {"$set": {"status": "rejected", "decision_note": data.note.strip(), "decided_by": current_user["id"], "decided_by_name": current_user.get("full_name", ""), "decided_at": _now()}})
    uid = (await employee_user_ids(db, [r["employee_id"]])).get(r["employee_id"])
    if uid:
        await notify_users(db, [uid], "لم يُعتمد طلب تعديل بياناتك", data.note.strip(), "hr_profile", {"request_id": rid})
    return {"message": "تم رفض الطلب"}

"""📝 عقود الموظفين — نماذج قابلة للتعديل، اعتماد من الطرفين، وكشف حساب (له/عليه) وسندات استلام"""
from datetime import datetime
from typing import List, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from .video_production import _dl_name
from .deps import get_current_user, get_db, has_permission, log_activity
from .hr_common import (YEMEN_TZ, _oid, assert_in_scope, employee_user_ids, find_my_employee, hr_manager_user_ids, notify_users,
                        scope_employee_ids, user_id_of)

router = APIRouter(prefix="/hr/contracts", tags=["شؤون الموظفين - عقود الموظفين"])
P_CONTRACTS = "hr_manage_contracts"
STATUS = {"draft": "مسودة", "sent": "بانتظار موافقة الموظف", "returned": "أعاده الموظف بملاحظة", "employee_accepted": "وافق الموظف — بانتظار التعميد",
          "issued": "معمّد / ساري", "ended": "منتهٍ"}
KINDS = {"accrual": ("استحقاق راتب", "credit"), "bonus": ("مكافأة / بدل / عمل إضافي", "credit"), "deduction": ("خصم", "debit"),
         "advance": ("سلفة", "debit"), "payment": ("دفعة مصروفة", "debit"), "hours": ("ساعات عمل معتمدة", "credit"), "milestone": ("إنجاز مرحلة", "credit")}
AUTO_KINDS = ("hours", "milestone")
PAY_TYPES = {"monthly": "راتب شهري", "hourly": "بالساعة", "piece": "عمل مقطوع"}
CASH = ("advance", "payment")
DEFAULT_SETTINGS = {"first_party_org": "جامعة الأحقاف – كلية التعليم عن بُعد", "first_party_name": "", "first_party_title": "", "currency": "ريال يمني",
                    "letterhead_id": "", "default_pay_method": "التحويل البنكي"}
FIELD_KEYS = ("job_title", "unit_name", "manager_name", "work_place", "start_date", "duration_type", "end_date", "probation", "work_days", "work_start",
              "work_end", "salary", "pay_day", "pay_method", "first_party_name", "first_party_title", "pay_type", "hourly_rate", "max_hours_month",
              "max_hours_total", "piece_total", "work_description", "delivery_date")


def _now() -> str:
    return datetime.now(YEMEN_TZ).isoformat()


def _guard(u):
    if not has_permission(u, P_CONTRACTS):
        raise HTTPException(status_code=403, detail="ليست لديك صلاحية إدارة عقود الموظفين")


class Clause(BaseModel):
    title: str = ""
    body: str = ""


class TextIn(BaseModel):
    title: str
    intro: str = ""
    clauses: List[Clause] = []
    closing: str = ""
    signatures: List[str] = []


class TemplateIn(TextIn):
    name: str
    pay_type: str = "monthly"


class ContractIn(BaseModel):
    employee_id: str
    template_id: str = ""
    contract_date: str = ""
    fields: dict = {}
    text: Optional[TextIn] = None
    milestones: List[dict] = []


class LedgerIn(BaseModel):
    kind: str
    amount: float
    date: str
    note: str = ""
    period: str = ""


class NoteIn(BaseModel):
    note: str = ""


class SettingsIn(BaseModel):
    first_party_org: str = ""
    first_party_name: str = ""
    first_party_title: str = ""
    currency: str = "ريال يمني"
    letterhead_id: str = ""
    default_pay_method: str = ""


def _clean_text(t: dict) -> dict:
    t["title"] = (t.get("title") or "").strip()
    if not t["title"]:
        raise HTTPException(status_code=400, detail="عنوان العقد مطلوب")
    t["clauses"] = [c for c in t.get("clauses") or [] if c["title"].strip() or c["body"].strip()][:60]
    if not t["clauses"]:
        raise HTTPException(status_code=400, detail="أضف مادة واحدة على الأقل")
    t["signatures"] = [s for s in t.get("signatures") or [] if s.strip()][:6]
    return t


async def _settings(db, owner: str = "main") -> dict:
    """owner: «main» (الإعدادات العامة) أو معرّف وحدة تنظيمية لها إعدادات عقود خاصة"""
    s = await db.hr_contract_settings.find_one({"_id": owner or "main"}) or {}
    return {**DEFAULT_SETTINGS, **{k: v for k, v in s.items() if k != "_id"}}


async def owner_of_unit(db, unit_id) -> str:
    """أقرب وحدة (هي أو أحد آبائها) لها إعدادات عقود خاصة، وإلا «main»"""
    own = {str(x["_id"]) async for x in db.hr_contract_settings.find({"_id": {"$ne": "main"}}, {"_id": 1})}
    uid, seen = str(unit_id or ""), set()
    while own and uid and uid not in seen and ObjectId.is_valid(uid):
        if uid in own:
            return uid
        seen.add(uid)
        uid = str((await db.org_units.find_one({"_id": ObjectId(uid)}, {"parent_id": 1}) or {}).get("parent_id") or "")
    return "main"


async def owner_of_emp(db, employee_id) -> str:
    e = await db.employees.find_one({"_id": ObjectId(employee_id)}, {"org_unit_id": 1}) if ObjectId.is_valid(str(employee_id)) else None
    return await owner_of_unit(db, (e or {}).get("org_unit_id"))


async def _settings_c(db, c: dict) -> dict:
    """إعدادات الجهة التي يتبعها موظف العقد"""
    return await _settings(db, await owner_of_emp(db, c.get("employee_id")))


async def _owners(db, u: dict) -> tuple:
    """(الجهات التي يحق للمستخدم ضبط إعدادات عقودها، الافتراضية له) — النطاق الكامل: العامة + كل الوحدات · المقيَّد: وحدات نطاقه فقط"""
    from .hr_common import hr_scope_units
    sc = await hr_scope_units(db, u)
    units = await db.org_units.find({"is_active": {"$ne": False}}, {"name": 1, "parent_id": 1}).sort("name", 1).to_list(5000)
    if sc is None:
        return [{"id": "main", "name": "الإعدادات العامة (كل الجامعة)"}] + [{"id": str(x["_id"]), "name": x.get("name", "")} for x in units], "main"
    mine = [x for x in units if str(x["_id"]) in sc]
    mine.sort(key=lambda x: str(x.get("parent_id") or "") in sc)  # رأس النطاق أولاً
    return [{"id": str(x["_id"]), "name": x.get("name", "")} for x in mine], (str(mine[0]["_id"]) if mine else "")


async def _owner_arg(db, u: dict, unit_id: str) -> str:
    owners, default = await _owners(db, u)
    owner = unit_id or default
    if not owner or owner not in {o["id"] for o in owners}:
        raise HTTPException(status_code=403, detail="هذه الجهة خارج نطاق صلاحيتك" if owner else "لا توجد وحدة تنظيمية ضمن نطاقك لضبط إعدادات عقودها")
    return owner


async def _seq(db, key: str) -> int:
    r = await db.hr_counters.find_one_and_update({"_id": key}, {"$inc": {"n": 1}}, upsert=True, return_document=True)
    return r["n"]


async def _emp(db, eid: str) -> dict:
    e = await db.employees.find_one({"_id": _oid(eid, "الموظف")})
    if not e:
        raise HTTPException(status_code=404, detail="الموظف غير موجود")
    return e


async def _emp_info(db, e: dict) -> dict:
    unit = await db.org_units.find_one({"_id": ObjectId(e["org_unit_id"])}, {"name": 1}) if ObjectId.is_valid(e.get("org_unit_id") or "") else None
    mgr = await db.employees.find_one({"_id": ObjectId(e["manager_employee_id"])}, {"full_name": 1}) if ObjectId.is_valid(e.get("manager_employee_id") or "") else None
    return {"employee_name": e.get("full_name", ""), "employee_no": e.get("employee_no", ""), "national_id": e.get("national_id", ""), "address": e.get("address", ""),
            "phone": e.get("phone", ""), "email": e.get("email", ""), "unit_name": (unit or {}).get("name", ""), "manager_name": (mgr or {}).get("full_name", "")}


def _balance(c: dict) -> dict:
    cr = db_ = pend = 0.0
    rows = []
    for x in sorted(c.get("ledger") or [], key=lambda x: (x.get("date") or "", x.get("created_at") or "")):
        side = KINDS[x["kind"]][1]
        if x["kind"] in CASH and x.get("status") != "received":
            pend += x["amount"]
            continue
        cr += x["amount"] if side == "credit" else 0
        db_ += x["amount"] if side == "debit" else 0
        desc = KINDS[x["kind"]][0] + (f" — {x.get('period_label') or x['period']}" if x.get("period") else "") + (f" — {x['note']}" if x.get("note") else "")
        rows.append({"date": x.get("date", ""), "desc": desc, "credit": x["amount"] if side == "credit" else 0, "debit": x["amount"] if side == "debit" else 0,
                     "receipt_no": x.get("receipt_no", "")})
    return {"credit": cr, "debit": db_, "balance": cr - db_, "pending": pend, "rows": rows}


def _pkey(x: dict) -> str:
    """فترة الحركة: شهر (YYYY-MM) للراتب والساعات، أو مرحلة العمل المقطوع"""
    return f"ms:{x.get('ref_id')}" if x["kind"] == "milestone" else (x.get("period") or "")


def _periods(c: dict) -> list:
    """لكل فترة: المستحق عنها والمستلم منها والمصروف بانتظار التأكيد والمتبقي"""
    ps: dict = {}
    for x in c.get("ledger") or []:
        k = _pkey(x)
        if not k:
            continue
        p = ps.setdefault(k, {"key": k, "label": k, "due": 0.0, "paid": 0.0, "pending": 0.0})
        if x["kind"] in ("accrual", "hours", "milestone"):
            p["due"] += x["amount"]
            if x["kind"] == "milestone":
                p["label"] = f"مرحلة: {x.get('note') or ''}"
        elif x["kind"] == "payment":
            p["paid" if x.get("status") == "received" else "pending"] += x["amount"]
    out = []
    for p in sorted(ps.values(), key=lambda p: (p["key"].startswith("ms:"), p["key"])):
        left = round(p["due"] - p["paid"] - p["pending"], 2)
        st = "paid" if p["due"] > 0 and p["due"] - p["paid"] < 0.01 else ("partial" if p["paid"] + p["pending"] > 0 else "unpaid")
        out.append({**{k: round(v, 2) if isinstance(v, float) else v for k, v in p.items()}, "remaining": left, "status": st,
                    "status_ar": {"paid": "مسدَّد", "partial": "مسدَّد جزئياً", "unpaid": "غير مسدَّد"}[st]})
    return out


def _summary(c: dict, b: dict) -> dict:
    led = c.get("ledger") or []
    ent = sum(x["amount"] for x in led if KINDS[x["kind"]][1] == "credit") - sum(x["amount"] for x in led if x["kind"] == "deduction")
    rec = sum(x["amount"] for x in led if x["kind"] in CASH and x.get("status") == "received")
    return {"entitled": round(ent, 2), "received": round(rec, 2), "pending": round(b["pending"], 2), "remaining": round(ent - rec, 2),
            "percent": round(rec * 100 / ent) if ent > 0 else 0,
            "unassigned": round(sum(x["amount"] for x in led if x["kind"] == "payment" and not x.get("period") and x.get("status") == "received"), 2)}


def _out(c: dict) -> dict:
    b = _balance(c)
    d = {k: v for k, v in c.items() if k != "_id"}
    d["id"] = str(c["_id"])
    d["status_ar"] = STATUS.get(c["status"], c["status"])
    d["ledger"] = [{**x, "kind_ar": KINDS[x["kind"]][0], "side": KINDS[x["kind"]][1]} for x in c.get("ledger") or []]
    d["balance"] = {k: b[k] for k in ("credit", "debit", "balance", "pending")}
    d["ledger_rows"] = b["rows"]
    d["periods"], d["summary"] = _periods(c), _summary(c, b)
    d["pay_type_ar"] = PAY_TYPES.get((c.get("fields") or {}).get("pay_type") or "monthly", "")
    hrs = c.get("hours") or []
    d["hours"] = sorted(hrs, key=lambda h: h["date"], reverse=True)
    d["hours_sum"] = {s: round(sum(h["hours"] for h in hrs if h["status"] == s), 2) for s in ("approved", "pending")}
    ms = c.get("milestones") or []
    d["milestones"] = [{k: v for k, v in m.items() if k != "file_path"} | {"has_file": bool(m.get("file_path"))} for m in ms]
    d["milestones_done"] = round(sum(m["amount"] for m in ms if m.get("status") == "approved"), 2)
    if c.get("amendment"):
        from .hr_contracts_sign import AM_STATUS
        d["amendment"] = {**c["amendment"], "status_ar": AM_STATUS.get(c["amendment"]["status"], "")}
    return d


async def _get(db, cid: str) -> dict:
    c = await db.hr_contracts.find_one({"_id": _oid(cid, "العقد")})
    if not c:
        raise HTTPException(status_code=404, detail="العقد غير موجود")
    return c


async def _admin_get(db, u, cid: str) -> dict:
    _guard(u)
    c = await _get(db, cid)
    await assert_in_scope(db, u, employee_id=c["employee_id"])
    return c


async def _mine_get(db, u, cid: str) -> dict:
    c = await _get(db, cid)
    me = await find_my_employee(db, u)
    if not me or str(me["_id"]) != c["employee_id"] or c["status"] == "draft":
        raise HTTPException(status_code=403, detail="غير مصرح")
    return c


async def _can_read(db, u, cid: str) -> dict:
    c = await _get(db, cid)
    me = await find_my_employee(db, u)
    if me and str(me["_id"]) == c["employee_id"] and c["status"] != "draft":
        return c
    return await _admin_get(db, u, cid)


def _hist(u, action: str, note: str = "") -> dict:
    return {"at": _now(), "by": u.get("full_name") or u.get("username", ""), "action": action, "note": note}


async def _notify_emp(db, c: dict, title: str, msg: str):
    uid = (await employee_user_ids(db, [c["employee_id"]])).get(c["employee_id"])
    if uid:
        await notify_users(db, [uid], title, msg, "hr_contract", {"data": {"type": "hr_contract", "contract_id": str(c["_id"])}})


async def _notify_admins(db, c: dict, title: str, msg: str):
    await notify_users(db, await hr_manager_user_ids(db, P_CONTRACTS), title, msg, "hr_contract", {"data": {"type": "hr_contract", "contract_id": str(c["_id"])}})


async def _letterhead(db, st: dict) -> dict:
    lid = st.get("letterhead_id")
    d = await db.letterheads.find_one({"_id": ObjectId(lid)}) if lid and ObjectId.is_valid(lid) else None
    return d or await db.letterheads.find_one({"is_default": True}) or {}


def _pdf(pdf: bytes, name: str) -> Response:
    from urllib.parse import quote
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}"})


# ══════════ الإعدادات والنماذج ══════════
@router.get("/settings")
async def get_settings(unit_id: str = "", u: dict = Depends(get_current_user)):
    _guard(u)
    from services.hr_contract_pdf import HC_VARS
    db = get_db()
    owners, default = await _owners(db, u)
    owner = await _owner_arg(db, u, unit_id) if (unit_id or default) else ""
    own = bool(owner) and (owner == "main" or bool(await db.hr_contract_settings.find_one({"_id": owner}, {"_id": 1})))
    st = await _settings(db, owner if own else await owner_of_unit(db, owner))
    if not own:  # تستخدم إعدادات جهة أعلى: لا يُعرض توقيع وختم ومسؤول الجهة الأخرى
        st = {**st, "signatory_signature_id": "", "college_stamp_id": "", "first_party_name": "", "first_party_title": ""}
    lhs = [{"id": str(x["_id"]), "name": x.get("name", "")} for x in await db.letterheads.find({"is_active": {"$ne": False}}, {"name": 1}).to_list(200)]
    return {"settings": st, "owner": owner, "own": own, "owners": owners, "vars": HC_VARS, "letterheads": lhs,
            "kinds": {k: v[0] for k, v in KINDS.items() if k not in AUTO_KINDS}, "statuses": STATUS, "pay_types": PAY_TYPES}


@router.put("/settings")
async def put_settings(body: SettingsIn, unit_id: str = "", u: dict = Depends(get_current_user)):
    _guard(u)
    db = get_db()
    owner = await _owner_arg(db, u, unit_id)
    await db.hr_contract_settings.update_one({"_id": owner}, {"$set": body.dict()}, upsert=True)
    await log_activity(u, "hr_contract_settings", "hr_contract_settings", owner, "", {})
    return await _settings(db, owner)


@router.get("/templates")
async def list_templates(u: dict = Depends(get_current_user)):
    _guard(u)
    db = get_db()
    from services.hr_contract_pdf import SEED_TEMPLATES
    for key, t in SEED_TEMPLATES.items():
        flag = f"hc_seed_{key}"
        if await db.migrations.find_one({"key": flag}):
            continue
        if key == "monthly" and await db.hr_contract_templates.count_documents({}):
            await db.hr_contract_templates.update_many({"pay_type": {"$exists": False}}, {"$set": {"pay_type": "monthly"}})
        else:
            await db.hr_contract_templates.insert_one({**t, "pay_type": key, "is_active": True, "created_at": _now()})
        await db.migrations.insert_one({"key": flag, "at": _now()})
    if not await db.migrations.find_one({"key": "hc_seed_extra"}):
        await db.hr_contract_templates.insert_one({**SEED_TEMPLATES["monthly"], "name": "عقد إضافي (راتب شهري)", "title": "عقد إضافي", "pay_type": "monthly", "is_active": True, "created_at": _now()})
        await db.migrations.insert_one({"key": "hc_seed_extra", "at": _now()})
    return [{**{k: v for k, v in t.items() if k != "_id"}, "id": str(t["_id"])} for t in await db.hr_contract_templates.find().sort("created_at", 1).to_list(200)]


@router.post("/templates")
async def create_template(body: TemplateIn, u: dict = Depends(get_current_user)):
    _guard(u)
    d = _clean_text(body.dict())
    d["name"] = d["name"].strip() or d["title"]
    r = await get_db().hr_contract_templates.insert_one({**d, "is_active": True, "created_at": _now()})
    return {"id": str(r.inserted_id)}


@router.put("/templates/{tid}")
async def update_template(tid: str, body: TemplateIn, u: dict = Depends(get_current_user)):
    _guard(u)
    d = _clean_text(body.dict())
    d["name"] = d["name"].strip() or d["title"]
    r = await get_db().hr_contract_templates.update_one({"_id": _oid(tid, "النموذج")}, {"$set": {**d, "updated_at": _now()}})
    if not r.matched_count:
        raise HTTPException(status_code=404, detail="النموذج غير موجود")
    return {"ok": True}


@router.delete("/templates/{tid}")
async def delete_template(tid: str, u: dict = Depends(get_current_user)):
    _guard(u)
    db = get_db()
    if await db.hr_contract_templates.count_documents({}) <= 1:
        raise HTTPException(status_code=400, detail="لا يمكن حذف آخر نموذج")
    await db.hr_contract_templates.delete_one({"_id": _oid(tid, "النموذج")})
    return {"ok": True}


@router.get("/templates/{tid}/preview")
async def preview_template(tid: str, u: dict = Depends(get_current_user)):
    _guard(u)
    from services.hr_contract_pdf import contract_pdf
    db = get_db()
    t = await db.hr_contract_templates.find_one({"_id": _oid(tid, "النموذج")})
    if not t:
        raise HTTPException(status_code=404, detail="النموذج غير موجود")
    st = await _settings(db, (await _owners(db, u))[1] or "main")
    sample = {"ref_no": "HC-معاينة", "employee_name": "اسم الموظف", "contract_date": datetime.now(YEMEN_TZ).date().isoformat(), "text": t,
              "fields": {"job_title": "المسمى الوظيفي", "unit_name": "الوحدة", "salary": 0, "pay_method": st["default_pay_method"]}}
    return _pdf(contract_pdf(sample, st, await _letterhead(db, st)), "معاينة-نموذج.pdf")


# ══════════ العقود (الإدارة) ══════════
@router.get("/employees")
async def contract_employees(u: dict = Depends(get_current_user)):
    _guard(u)
    db = get_db()
    allowed = await scope_employee_ids(db, u)
    flt = {"status": {"$ne": "ended"}, **({"_id": {"$in": [ObjectId(i) for i in allowed]}} if allowed is not None else {})}
    return [{"id": str(e["_id"]), "full_name": e.get("full_name", ""), "employee_no": e.get("employee_no", ""), "job_title": e.get("job_title", "")}
            for e in await db.employees.find(flt, {"full_name": 1, "employee_no": 1, "job_title": 1}).sort("full_name", 1).to_list(5000)]


@router.get("/prefill/{employee_id}")
async def prefill(employee_id: str, u: dict = Depends(get_current_user)):
    _guard(u)
    db = get_db()
    await assert_in_scope(db, u, employee_id=employee_id)
    e = await _emp(db, employee_id)
    info = await _emp_info(db, e)
    st = await _settings(db, await owner_of_emp(db, employee_id))
    return {"employee": info, "fields": {"job_title": e.get("job_title", ""), "unit_name": info["unit_name"], "manager_name": info["manager_name"],
                                        "start_date": e.get("hire_date") or "", "duration_type": "fixed" if e.get("contract_end_date") else "open",
                                        "end_date": e.get("contract_end_date") or "", "pay_method": st["default_pay_method"],
                                        "first_party_name": st["first_party_name"], "first_party_title": st["first_party_title"]}}


@router.get("")
async def list_contracts(status: str = "", q: str = "", employee_id: str = "", u: dict = Depends(get_current_user)):
    _guard(u)
    db = get_db()
    flt: dict = {}
    allowed = await scope_employee_ids(db, u)
    if allowed is not None:
        flt["employee_id"] = {"$in": allowed}
    if employee_id:
        flt["employee_id"] = employee_id if allowed is None or employee_id in allowed else "__none__"
    if status:
        flt["status"] = status
    if q.strip():
        import re
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        flt["$or"] = [{"employee_name": rx}, {"ref_no": rx}, {"employee_no": rx}, {"fields.job_title": rx}]
    items = [_out(c) for c in await db.hr_contracts.find(flt).sort("created_at", -1).to_list(1000)]
    for x in items:
        x.pop("text", None); x.pop("ledger_rows", None); x.pop("history", None)
    counts = {k: 0 for k in STATUS}
    for c in await db.hr_contracts.find({k: v for k, v in flt.items() if k not in ("status",)}, {"status": 1}).to_list(5000):
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    return {"items": items, "counts": counts}


async def _apply(db, d: dict, body: ContractIn, u) -> dict:
    e = await _emp(db, body.employee_id)
    fields = {k: (body.fields or {}).get(k, "") for k in FIELD_KEYS}
    for k, label in (("salary", "الراتب"), ("hourly_rate", "سعر الساعة"), ("max_hours_month", "الحد الشهري للساعات"), ("max_hours_total", "الحد الكلي للساعات"), ("piece_total", "مبلغ العمل المقطوع")):
        try:
            fields[k] = float(fields[k] or 0)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"{label} غير صحيح")
        if fields[k] < 0:
            raise HTTPException(status_code=400, detail=f"{label} غير صحيح")
    if fields["pay_type"] not in PAY_TYPES:
        fields["pay_type"] = "monthly"
    pt = fields["pay_type"]
    if pt == "hourly" and fields["hourly_rate"] <= 0:
        raise HTTPException(status_code=400, detail="حدّد سعر الساعة")
    if pt == "monthly" and fields["salary"] <= 0 and fields["hourly_rate"] <= 0:
        raise HTTPException(status_code=400, detail="حدّد الراتب الشهري")
    ms_old = {m["id"]: m for m in d.get("milestones") or []}
    milestones = []
    if pt == "piece":
        if fields["piece_total"] <= 0:
            raise HTTPException(status_code=400, detail="حدّد المبلغ الإجمالي للعمل المقطوع")
        for i, m in enumerate(body.milestones or []):
            name = str(m.get("name") or "").strip()
            try:
                amt = round(float(m.get("amount") or 0), 2)
            except (TypeError, ValueError):
                amt = 0
            if not name or amt <= 0:
                raise HTTPException(status_code=400, detail=f"المرحلة {i + 1}: اكتب اسمها ومبلغها")
            old = ms_old.get(m.get("id") or "") or {}
            milestones.append({**old, "id": old.get("id") or str(ObjectId()), "name": name, "amount": amt, "due_date": str(m.get("due_date") or "")[:10],
                               "status": old.get("status") or "open"})
        if not milestones:
            raise HTTPException(status_code=400, detail="أضف مرحلة تسليم واحدة على الأقل")
        if abs(sum(m["amount"] for m in milestones) - fields["piece_total"]) > 0.01:
            raise HTTPException(status_code=400, detail=f"مجموع مبالغ المراحل ({sum(m['amount'] for m in milestones):,.0f}) يجب أن يساوي إجمالي العقد ({fields['piece_total']:,.0f})")
    d["milestones"] = milestones
    if fields["duration_type"] not in ("open", "fixed"):
        fields["duration_type"] = "open"
    if fields["duration_type"] == "fixed" and (not fields["start_date"] or not fields["end_date"] or fields["end_date"] < fields["start_date"]):
        raise HTTPException(status_code=400, detail="حدّد تاريخي بداية ونهاية صحيحين للعقد محدد المدة")
    d.update(await _emp_info(db, e))
    d.update({"employee_id": str(e["_id"]), "fields": fields, "contract_date": body.contract_date or datetime.now(YEMEN_TZ).date().isoformat(), "updated_at": _now()})
    if body.text:
        d["text"] = _clean_text(body.text.dict())
    return d


@router.post("")
async def create_contract(body: ContractIn, u: dict = Depends(get_current_user)):
    _guard(u)
    db = get_db()
    await assert_in_scope(db, u, employee_id=body.employee_id)
    d: dict = {}
    if not body.text:
        t = await db.hr_contract_templates.find_one({"_id": _oid(body.template_id, "النموذج")}) if body.template_id else None
        if not t:
            raise HTTPException(status_code=400, detail="اختر نموذج العقد")
        d["text"] = {k: t.get(k) for k in ("title", "intro", "clauses", "closing", "signatures")}
        d["template_id"] = body.template_id
    await _apply(db, d, body, u)
    year = datetime.now(YEMEN_TZ).year
    d.update({"ref_no": f"HC-{year}-{await _seq(db, f'hc{year}'):04d}", "status": "draft", "ledger": [], "created_at": _now(),
              "created_by": user_id_of(u), "history": [_hist(u, "إنشاء العقد")]})
    r = await db.hr_contracts.insert_one(d)
    await log_activity(u, "hr_contract_create", f"إنشاء عقد عمل {d['ref_no']} للموظف {d['employee_name']}")
    return {"id": str(r.inserted_id), "ref_no": d["ref_no"]}


@router.get("/payments-report")
async def payments_report(fmt: str = "", u: dict = Depends(get_current_user)):
    """المستلم والمدفوع والمتبقي لكل عقد معمَّد وفتراته — ضمن نطاق المستخدم"""
    _guard(u)
    db = get_db()
    allowed = await scope_employee_ids(db, u)
    flt = {"status": {"$in": ["issued", "ended"]}, **({"employee_id": {"$in": allowed}} if allowed is not None else {})}
    rows = []
    for c in await db.hr_contracts.find(flt).sort("employee_name", 1).to_list(2000):
        rows.append({"id": str(c["_id"]), "ref_no": c["ref_no"], "employee_name": c.get("employee_name", ""), "employee_no": c.get("employee_no", ""),
                     "pay_type_ar": PAY_TYPES.get((c.get("fields") or {}).get("pay_type") or "monthly", ""), **_summary(c, _balance(c)), "periods": _periods(c)})
    keys = ("entitled", "received", "pending", "remaining")
    totals = {k: round(sum(r[k] for r in rows), 2) for k in keys}
    if fmt != "xlsx":
        return {"items": rows, "totals": totals}
    import io
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title, ws.sheet_view.rightToLeft = "العقود", True
    ws.append(["رقم العقد", "الموظف", "الرقم الوظيفي", "نوع التعاقد", "إجمالي المستحق", "المستلم", "بانتظار التأكيد", "المتبقي", "نسبة المستلم %"])
    for r in rows:
        ws.append([r["ref_no"], r["employee_name"], r["employee_no"], r["pay_type_ar"], *[r[k] for k in keys], r["percent"]])
    ws.append(["الإجمالي", "", "", "", *[totals[k] for k in keys], ""])
    w2 = wb.create_sheet("الفترات")
    w2.sheet_view.rightToLeft = True
    w2.append(["رقم العقد", "الموظف", "الفترة", "المستحق", "المستلم", "بانتظار التأكيد", "المتبقي", "الحالة"])
    for r in rows:
        for p in r["periods"]:
            w2.append([r["ref_no"], r["employee_name"], p["label"], p["due"], p["paid"], p["pending"], p["remaining"], p["status_ar"]])
        if r["unassigned"]:
            w2.append([r["ref_no"], r["employee_name"], "دفعات غير محددة الفترة", "", r["unassigned"], "", "", ""])
    buf = io.BytesIO()
    wb.save(buf)
    return Response(content=buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=hr-contracts-payments.xlsx"})


@router.get("/my")
async def my_contracts(u: dict = Depends(get_current_user)):
    db = get_db()
    me = await find_my_employee(db, u)
    if not me:
        return {"items": [], "has_profile": False}
    items = [_out(c) for c in await db.hr_contracts.find({"employee_id": str(me["_id"]), "status": {"$ne": "draft"}}).sort("created_at", -1).to_list(100)]
    return {"items": items, "has_profile": True}


@router.get("/{cid}")
async def get_contract(cid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _can_read(db, u, cid)
    from services.hr_contract_pdf import contract_ctx
    from services.vp_pdf import _fill
    out = _out(c)
    out["can_manage"] = has_permission(u, P_CONTRACTS)
    ctx = contract_ctx(c, await _settings_c(db, c))
    t = c.get("text") or {}
    out["text_view"] = {"title": _fill(t.get("title"), ctx), "intro": _fill(t.get("intro"), ctx),
                        "clauses": [{"title": _fill(x.get("title"), ctx), "body": _fill(x.get("body"), ctx)} for x in t.get("clauses") or []]}
    return out


@router.put("/{cid}")
async def update_contract(cid: str, body: ContractIn, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    if c["status"] not in ("draft", "returned"):
        raise HTTPException(status_code=400, detail="لا يُعدّل العقد إلا وهو مسودة أو معاد من الموظف (استرجعه أولاً)")
    if body.employee_id != c["employee_id"]:
        await assert_in_scope(db, u, employee_id=body.employee_id)
    d = await _apply(db, {"milestones": c.get("milestones") or []}, body, u)
    await db.hr_contracts.update_one({"_id": c["_id"]}, {"$set": d, "$push": {"history": _hist(u, "تعديل العقد")}})
    return {"ok": True}


@router.delete("/{cid}")
async def delete_contract(cid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    if c["status"] != "draft":
        raise HTTPException(status_code=400, detail="يُحذف العقد وهو مسودة فقط")
    await db.hr_contracts.delete_one({"_id": c["_id"]})
    await log_activity(u, "hr_contract_delete", f"حذف مسودة عقد {c['ref_no']}")
    return {"ok": True}


async def _move(db, c, u, frm: tuple, to: str, action: str, note: str = "", extra: dict = None):
    r = await db.hr_contracts.update_one({"_id": c["_id"], "status": {"$in": list(frm)}},
                                         {"$set": {"status": to, "updated_at": _now(), **(extra or {})}, "$push": {"history": _hist(u, action, note)}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail=f"لا يمكن هذا الإجراء والعقد في حالة «{STATUS.get(c['status'], c['status'])}»")


@router.post("/{cid}/send")
async def send_contract(cid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    if not (await employee_user_ids(db, [c["employee_id"]])).get(c["employee_id"]):
        raise HTTPException(status_code=400, detail="لا يوجد حساب دخول لهذا الموظف — أنشئ له حساباً من سجل الموظفين ليتمكن من الموافقة")
    from .hr_contracts_sign import fp_snapshot
    await _move(db, c, u, ("draft", "returned"), "sent", "إرسال للموظف للموافقة",
                extra={"employee_note": "", "employee_signature": None, "first_party_signature": await fp_snapshot(db, await owner_of_emp(db, c["employee_id"]))})
    await _notify_emp(db, c, "📝 عقد عمل بانتظار موافقتك", f"وصلك عقد العمل {c['ref_no']} — راجع بنوده ووافق عليه أو أعده بملاحظة")
    return {"ok": True}


@router.post("/{cid}/recall")
async def recall_contract(cid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    await _move(db, c, u, ("sent", "employee_accepted", "returned"), "draft", "استرجاع العقد للتعديل", extra={"employee_accepted_at": None, "employee_signature": None, "first_party_signature": None})
    return {"ok": True}


@router.post("/{cid}/issue")
async def issue_contract(cid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    await _move(db, c, u, ("employee_accepted",), "issued", "تعميد العقد", extra={"issued_at": _now(), "issued_by": u.get("full_name") or u.get("username", "")})
    await _notify_emp(db, c, "✅ تم تعميد عقد عملك", f"أصبح العقد {c['ref_no']} معمّداً وسارياً")
    await log_activity(u, "hr_contract_issue", f"تعميد عقد العمل {c['ref_no']}")
    return {"ok": True}


@router.post("/{cid}/end")
async def end_contract(cid: str, body: NoteIn, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    await _move(db, c, u, ("issued",), "ended", "إنهاء العقد", body.note, extra={"ended_at": _now()})
    await _notify_emp(db, c, "عقد العمل", f"تم إنهاء العقد {c['ref_no']}" + (f": {body.note}" if body.note else ""))
    return {"ok": True}


# ══════════ الموظف ══════════
@router.post("/{cid}/accept")
async def accept_contract(cid: str, request: Request, u: dict = Depends(get_current_user)):
    """موافقة الموظف = توقيع بالإصبع (إلزامي) + تأكيد البصمة إن دعمها الجهاز · يُحفظ الوقت والجهاز وبصمة مضمون العقد"""
    from .hr_contracts_sign import AcceptIn, bio_ar, contract_hash, take_signature
    try:
        body = AcceptIn(**(await request.json()))
    except Exception:
        body = AcceptIn()
    db = get_db()
    c = await _mine_get(db, u, cid)
    if c["status"] != "sent":
        raise HTTPException(status_code=400, detail="العقد ليس بانتظار موافقتك")
    meta = await take_signature(db, request, u, body, cid, contract_hash(c), "contract")
    await _move(db, c, u, ("sent",), "employee_accepted", f"موافقة الموظف وتوقيعه إلكترونياً ({bio_ar(meta)}) — رمز التحقق {meta['code']}",
                extra={"employee_accepted_at": meta["at"], "employee_signature": meta})
    await _notify_admins(db, c, "📝 وافق موظف على عقده", f"وافق {c['employee_name']} على العقد {c['ref_no']} — بانتظار التعميد")
    return {"ok": True}


@router.post("/{cid}/return")
async def return_contract(cid: str, body: NoteIn, u: dict = Depends(get_current_user)):
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="اكتب ملاحظتك على العقد")
    db = get_db()
    c = await _mine_get(db, u, cid)
    await _move(db, c, u, ("sent",), "returned", "أعاده الموظف", body.note.strip(), extra={"employee_note": body.note.strip()})
    await _notify_admins(db, c, "↩️ أعاد موظف عقده بملاحظة", f"{c['employee_name']} — {c['ref_no']}: {body.note.strip()}")
    return {"ok": True}


# ══════════ كشف الحساب ══════════
@router.post("/{cid}/ledger")
async def add_ledger(cid: str, body: LedgerIn, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    if c["status"] not in ("issued", "ended"):
        raise HTTPException(status_code=400, detail="لا تُسجَّل المستحقات والدفعات إلا بعد تعميد العقد")
    if body.kind not in KINDS or body.kind in AUTO_KINDS:
        raise HTTPException(status_code=400, detail="نوع الحركة غير صحيح")
    if body.amount <= 0:
        raise HTTPException(status_code=400, detail="المبلغ يجب أن يكون أكبر من صفر")
    if not body.date:
        raise HTTPException(status_code=400, detail="التاريخ مطلوب")
    if body.kind == "deduction" and not body.note.strip():
        raise HTTPException(status_code=400, detail="اكتب سبب الخصم")
    if body.kind == "accrual" and not body.period:
        raise HTTPException(status_code=400, detail="حدّد الشهر الذي يُستحق عنه الراتب")
    if body.kind == "accrual" and any(x["kind"] == "accrual" and x.get("period") == body.period for x in c.get("ledger") or []):
        raise HTTPException(status_code=400, detail=f"راتب الشهر {body.period} مسجَّل مسبقاً")
    if body.kind == "payment":
        b = _balance(c)
        if body.amount > b["balance"] - b["pending"] + 0.001:
            raise HTTPException(status_code=400, detail=f"الدفعة تتجاوز الرصيد المستحق للموظف ({b['balance'] - b['pending']:,.0f}) — سجّل الاستحقاق أولاً أو اصرفها كسلفة")
    plabel = ""
    if body.kind == "payment" and body.period:  # الدفعة المربوطة بفترة لا تتجاوز المستحق عنها — وتُترك الفترة فارغة للصرف خارج هذا القيد
        p = next((p for p in _periods(c) if p["key"] == body.period), None)
        if not p or p["due"] <= 0:
            raise HTTPException(status_code=400, detail="لا يوجد استحقاق مسجَّل عن هذه الفترة — سجّل الاستحقاق أولاً أو امسح الفترة")
        if body.amount > p["remaining"] + 0.001:
            raise HTTPException(status_code=400, detail=f"صُرف عن {p['label']} {p['paid'] + p['pending']:,.0f} من {p['due']:,.0f} والمتبقي {max(p['remaining'], 0):,.0f} — خفّض المبلغ أو امسح الفترة لصرفه دون ربط")
        plabel = p["label"]
    x = {"id": str(ObjectId()), "kind": body.kind, "amount": round(body.amount, 2), "date": body.date[:10], "note": body.note.strip(),
         "period": body.period[:40] if body.kind == "payment" else (body.period[:7] if body.kind == "accrual" else ""), **({"period_label": plabel} if plabel else {}),
         "created_at": _now(), "created_by": u.get("full_name") or u.get("username", "")}
    if body.kind in CASH:
        x["status"] = "pending"
    await db.hr_contracts.update_one({"_id": c["_id"]}, {"$push": {"ledger": x}})
    st = await _settings_c(db, c)
    label = KINDS[body.kind][0]
    msg = f"{label}: {x['amount']:,.0f} {st['currency']}" + (f" — {x['note']}" if x["note"] else "")
    await _notify_emp(db, c, "💰 صرف مبلغ لك — أكّد الاستلام" if body.kind in CASH else f"كشف حسابك: {label}", msg)
    await log_activity(u, "hr_contract_ledger", f"{label} {x['amount']} على العقد {c['ref_no']}")
    return {"ok": True, "id": x["id"]}


@router.delete("/{cid}/ledger/{lid}")
async def delete_ledger(cid: str, lid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _admin_get(db, u, cid)
    x = next((x for x in c.get("ledger") or [] if x["id"] == lid), None)
    if not x:
        raise HTTPException(status_code=404, detail="الحركة غير موجودة")
    if x.get("status") == "received":
        raise HTTPException(status_code=400, detail="لا تُحذف دفعة أكّد الموظف استلامها")
    if x["kind"] in AUTO_KINDS:
        raise HTTPException(status_code=400, detail="هذه الحركة من سجل الساعات/المراحل — ألغِها من هناك")
    if KINDS[x["kind"]][1] == "credit":
        b = _balance({**c, "ledger": [y for y in c["ledger"] if y["id"] != lid]})
        if b["balance"] - b["pending"] < -0.001:
            raise HTTPException(status_code=400, detail="لا يمكن حذف هذا الاستحقاق: صُرفت مبالغ مقابله وسيصبح الرصيد سالباً")
    await db.hr_contracts.update_one({"_id": c["_id"]}, {"$pull": {"ledger": {"id": lid}}, "$push": {"history": _hist(u, f"حذف حركة: {KINDS[x['kind']][0]} {x['amount']:,.0f}")}})
    return {"ok": True}


@router.post("/{cid}/ledger/{lid}/confirm")
async def confirm_receipt(cid: str, lid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _mine_get(db, u, cid)
    x = next((x for x in c.get("ledger") or [] if x["id"] == lid and x["kind"] in CASH), None)
    if not x or x.get("status") not in ("pending", "disputed"):
        raise HTTPException(status_code=400, detail="لا توجد دفعة بانتظار التأكيد")
    year = datetime.now(YEMEN_TZ).year
    rno = f"HR-RC-{year}-{await _seq(db, f'hrrc{year}'):04d}"
    await db.hr_contracts.update_one({"_id": c["_id"], "ledger.id": lid},
                                     {"$set": {"ledger.$.status": "received", "ledger.$.received_at": _now(), "ledger.$.receipt_no": rno, "ledger.$.employee_note": "",
                                               "ledger.$.signature_id": (c.get("employee_signature") or {}).get("id")}})
    await _notify_admins(db, c, "🧾 أكّد موظف استلام مبلغ", f"{c['employee_name']} أكّد استلام {x['amount']:,.0f} — سند {rno}")
    return {"ok": True, "receipt_no": rno}


@router.post("/{cid}/ledger/{lid}/dispute")
async def dispute_receipt(cid: str, lid: str, body: NoteIn, u: dict = Depends(get_current_user)):
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="اكتب ملاحظتك")
    db = get_db()
    c = await _mine_get(db, u, cid)
    r = await db.hr_contracts.update_one({"_id": c["_id"], "ledger": {"$elemMatch": {"id": lid, "status": "pending"}}},
                                         {"$set": {"ledger.$.status": "disputed", "ledger.$.employee_note": body.note.strip()}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="لا توجد دفعة بانتظار التأكيد")
    await _notify_admins(db, c, "⚠️ اعتراض موظف على دفعة", f"{c['employee_name']} — {c['ref_no']}: {body.note.strip()}")
    return {"ok": True}


# ══════════ PDF ══════════
@router.get("/{cid}/pdf")
async def contract_pdf(cid: str, u: dict = Depends(get_current_user)):
    from services.hr_contract_pdf import contract_pdf as build
    db = get_db()
    from .hr_contracts_sign import contract_hash, fp_for_pdf, sig_for_pdf
    c = await _can_read(db, u, cid)
    st = await _settings_c(db, c)
    h = contract_hash(c)
    c["_fp"] = await fp_for_pdf(db, c.get("first_party_signature"), c.get("fields") or {})
    c["_sig"] = await sig_for_pdf(db, c.get("employee_signature"), h)
    c["_hash"] = h[:16]
    return _pdf(build(c, st, await _letterhead(db, st)), _dl_name("عقد عمل", c["ref_no"], c.get("employee_name")))


@router.get("/{cid}/statement")
async def statement(cid: str, u: dict = Depends(get_current_user)):
    from services.hr_contract_pdf import statement_pdf
    db = get_db()
    from .hr_contracts_sign import cur_fp
    c = await _can_read(db, u, cid)
    st = await _settings_c(db, c)
    return _pdf(statement_pdf({**_out(c), "_fp": await cur_fp(db, st)}, st, await _letterhead(db, st)), _dl_name("كشف حساب", c["ref_no"], c.get("employee_name")))


@router.get("/{cid}/ledger/{lid}/receipt")
async def receipt(cid: str, lid: str, u: dict = Depends(get_current_user)):
    from services.hr_contract_pdf import receipt_pdf
    db = get_db()
    c = await _can_read(db, u, cid)
    x = next((x for x in c.get("ledger") or [] if x["id"] == lid and x.get("status") == "received"), None)
    if not x:
        raise HTTPException(status_code=404, detail="لا يوجد سند لهذه الحركة")
    st = await _settings_c(db, c)
    import base64
    from .hr_contracts_sign import cur_fp
    sid = x.get("signature_id") or (c.get("employee_signature") or {}).get("id")  # توقيع الموظف المعتمد في عقده — لا يُطلب توقيع جديد
    doc = await db.hr_signatures.find_one({"_id": sid}) if sid else None
    c["_rsig"] = {"img": base64.b64decode(doc["image"]), "name": c.get("employee_name", ""), "at": (x.get("received_at") or "")[:16].replace("T", " ")} if doc else None
    c["_fp"] = await cur_fp(db, st)
    if x["kind"] == "payment" and x.get("period"):
        p = next((p for p in _periods(c) if p["key"] == x["period"]), None)
        before = sum(y["amount"] for y in c["ledger"] if y["kind"] == "payment" and y.get("period") == x["period"] and y.get("status") == "received" and (y.get("received_at") or "") <= (x.get("received_at") or ""))
        x = {**x, "_period": x.get("period_label") or x["period"], "_left": max(round((p["due"] if p else 0) - before, 2), 0)}
    return _pdf(receipt_pdf(c, x, st, await _letterhead(db, st)), _dl_name("سند استلام", x["receipt_no"], c.get("employee_name")))

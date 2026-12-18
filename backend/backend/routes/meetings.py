"""🏛️ اجتماعات ومجالس الجامعة — تعريف المجالس وأعضائها. كل مجلس مغلق: محتوى جلساته لأعضائه فقط"""
import uuid
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, HTTPException

from .deps import get_current_user, get_db, has_permission, log_activity
from models.permissions import UserRole

router = APIRouter(prefix="/meetings", tags=["اجتماعات ومجالس الجامعة"])

TYPES = {"trustees": "مجلس الأمناء", "university": "مجلس الجامعة", "faculty": "مجلس كلية", "department": "مجلس قسم", "unit": "اجتماع وحدة إدارية", "committee": "لجنة"}
OWNERS = {"university": "الجامعة", "faculty": "كلية", "department": "قسم", "org_unit": "وحدة إدارية"}
TYPE_OWNER = {"trustees": "university", "university": "university", "faculty": "faculty", "department": "department", "unit": "org_unit"}
ROLES = {"chair": "رئيس المجلس", "vice": "نائب الرئيس", "secretary": "أمين السر", "member": "عضو"}
EDIT_ROLES = ("chair", "vice", "secretary")
PERM = "manage_councils"
TOP_PERM = "manage_university_councils"  # مجلس الأمناء ومجلس الجامعة ولجان الجامعة


def now() -> datetime:
    return datetime.now(timezone.utc)


def oid(v: str, what: str = "العنصر") -> ObjectId:
    if not ObjectId.is_valid(str(v or "")):
        raise HTTPException(status_code=404, detail=f"{what} غير موجود")
    return ObjectId(v)


def uid(user: dict) -> str:
    return str(user.get("id") or user.get("_id") or "")


def is_admin(user: dict) -> bool:
    return user.get("role") == UserRole.ADMIN


def _ids(user: dict, many: str, one: str) -> set:
    return {str(x) for x in (user.get(many) or []) if x} | ({str(user[one])} if user.get(one) else set())


async def owner_ok(db, user: dict, owner_type: str, owner_id: str) -> bool:
    """هل تقع الجهة المالكة ضمن نطاق من يعرّف المجالس؟ (مستوى الجامعة لمدير النظام فقط)"""
    if is_admin(user):
        return True
    if owner_type == "university":
        return has_permission(user, TOP_PERM)
    if not has_permission(user, PERM):
        return False
    facs = _ids(user, "faculty_ids", "faculty_id")
    if owner_type == "faculty":
        return owner_id in facs
    if owner_type == "department":
        if owner_id in _ids(user, "department_ids", "department_id"):
            return True
        dep = await db.departments.find_one({"_id": ObjectId(owner_id)}, {"faculty_id": 1}) if ObjectId.is_valid(owner_id) else None
        return bool(dep and not _ids(user, "department_ids", "department_id") and str(dep.get("faculty_id") or "") in facs)
    if owner_type == "org_unit":
        return owner_id in {str(x) for x in (user.get("hr_scope_unit_ids") or [])}
    return False


def my_role(council: dict, user: dict):
    """صفة المستخدم في المجلس (None = ليس عضواً) — هي وحدها مفتاح الاطلاع على الجلسات"""
    me = uid(user)
    return next((m["role"] for m in council.get("members") or [] if m.get("active", True) and m.get("user_id") and m["user_id"] == me), None)


async def owner_name(db, owner_type: str, owner_id: str) -> str:
    if owner_type == "university":
        return "الجامعة"
    col = {"faculty": db.faculties, "department": db.departments, "org_unit": db.org_units}.get(owner_type)
    d = await col.find_one({"_id": ObjectId(owner_id)}, {"name": 1}) if col is not None and ObjectId.is_valid(owner_id) else None
    if not d:
        raise HTTPException(status_code=400, detail="الجهة المالكة غير موجودة")
    return (d.get("name") or "").strip()


def _members(raw: list) -> list:
    out, seen = [], set()
    for m in raw or []:
        name = str(m.get("name") or "").strip()
        if not name:
            continue
        role = m.get("role") if m.get("role") in ROLES else "member"
        u = str(m.get("user_id") or "")
        if u and u in seen:
            raise HTTPException(status_code=400, detail=f"العضو «{name}» مكرر")
        seen.add(u)
        out.append({"id": str(m.get("id") or uuid.uuid4().hex[:12]), "name": name[:120], "title": str(m.get("title") or "").strip()[:120], "role": role,
                    "user_id": u, "active": m.get("active", True) is not False})
    for r in ("chair", "secretary"):
        if sum(1 for m in out if m["role"] == r and m["active"]) > 1:
            raise HTTPException(status_code=400, detail=f"لا يكون للمجلس أكثر من {ROLES[r]} واحد")
    if out and not any(m["user_id"] and m["role"] in EDIT_ROLES and m["active"] for m in out):
        raise HTTPException(status_code=400, detail="اربط الرئيس أو نائبه أو أمين السر بحساب مستخدم — هم من يحرر المحاضر، والمجلس مغلق على أعضائه")
    return out


def _clean(data: dict) -> dict:
    name = str(data.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="اسم المجلس مطلوب")
    try:
        pct = float(data.get("quorum_pct") or 50)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="نسبة النصاب غير صالحة")
    if not 1 <= pct <= 100:
        raise HTTPException(status_code=400, detail="نسبة النصاب بين 1 و100")
    return {"name": name[:150], "quorum_pct": pct, "chair_casting_vote": bool(data.get("chair_casting_vote")),
            "committee_kind": data.get("committee_kind") if data.get("committee_kind") in ("permanent", "temporary") else "",
            "note": str(data.get("note") or "").strip()[:500], "members": _members(data.get("members"))}


def ser(c: dict, user: dict, can_manage: bool) -> dict:
    role = my_role(c, user)
    return {"id": str(c["_id"]), "name": c["name"], "type": c["type"], "type_ar": TYPES[c["type"]], "committee_kind": c.get("committee_kind") or "",
            "owner_type": c["owner_type"], "owner_id": c.get("owner_id") or "", "owner_name": c.get("owner_name") or "", "quorum_pct": c.get("quorum_pct", 50),
            "chair_casting_vote": bool(c.get("chair_casting_vote")), "note": c.get("note") or "", "is_active": c.get("is_active", True),
            "members": c.get("members") or [], "my_role": role, "my_role_ar": ROLES.get(role), "can_edit_sessions": role in EDIT_ROLES, "can_manage": can_manage}


async def load(db, council_id: str) -> dict:
    c = await db.councils.find_one({"_id": oid(council_id, "المجلس"), "deleted_at": None})
    if not c:
        raise HTTPException(status_code=404, detail="المجلس غير موجود")
    return c


def _definer(user: dict) -> bool:
    return is_admin(user) or has_permission(user, PERM) or has_permission(user, TOP_PERM)


@router.get("/access")
async def access(current_user: dict = Depends(get_current_user)):
    db = get_db()
    member = await db.councils.count_documents({"deleted_at": None, "members": {"$elemMatch": {"user_id": uid(current_user), "active": True}}})
    return {"can_manage": _definer(current_user), "member": member > 0}


@router.get("/meta")
async def meta(current_user: dict = Depends(get_current_user)):
    """الجهات التي يستطيع المستخدم تعريف مجالس لها (ضمن نطاقه فقط)"""
    db = get_db()
    if not _definer(current_user):
        raise HTTPException(status_code=403, detail="لا تملك صلاحية تعريف المجالس")
    out = {"types": TYPES, "roles": ROLES, "university": await owner_ok(db, current_user, "university", ""), "faculties": [], "departments": [], "org_units": []}
    for key, col, t in (("faculties", db.faculties, "faculty"), ("departments", db.departments, "department"), ("org_units", db.org_units, "org_unit")):
        async for d in col.find({}, {"name": 1}).sort("name", 1):
            if await owner_ok(db, current_user, t, str(d["_id"])):
                out[key].append({"id": str(d["_id"]), "name": (d.get("name") or "").strip()})
    return out


@router.get("/user-search")
async def user_search(q: str = "", current_user: dict = Depends(get_current_user)):
    if not _definer(current_user):
        raise HTTPException(status_code=403, detail="غير مصرح")
    q = q.strip()
    if len(q) < 2:
        return {"items": []}
    import re
    rx = {"$regex": re.escape(q), "$options": "i"}
    cur = get_db().users.find({"$or": [{"full_name": rx}, {"username": rx}], "role": {"$ne": UserRole.STUDENT}, "is_active": {"$ne": False}},
                              {"full_name": 1, "username": 1}).limit(15)
    return {"items": [{"id": str(u["_id"]), "name": u.get("full_name") or u.get("username", ""), "username": u.get("username", "")} async for u in cur]}


@router.get("/councils")
async def list_councils(current_user: dict = Depends(get_current_user)):
    """مجالسي: ما أنا عضو فيه + ما أعرّفه ضمن نطاقي"""
    db = get_db()
    out = []
    async for c in db.councils.find({"deleted_at": None}).sort("name", 1):
        manage = await owner_ok(db, current_user, c["owner_type"], c.get("owner_id") or "")
        if manage or my_role(c, current_user):
            out.append(ser(c, current_user, manage))
    return {"items": out}


@router.post("/councils")
async def create_council(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    t = data.get("type")
    if t not in TYPES:
        raise HTTPException(status_code=400, detail="نوع المجلس غير معروف")
    owner_type = TYPE_OWNER.get(t) or data.get("owner_type")
    if owner_type not in OWNERS:
        raise HTTPException(status_code=400, detail="حدد الجهة التي تتبعها اللجنة")
    owner_id = "" if owner_type == "university" else str(data.get("owner_id") or "")
    if not await owner_ok(db, current_user, owner_type, owner_id):
        raise HTTPException(status_code=403, detail="هذه الجهة خارج نطاق صلاحيتك")
    doc = {**_clean(data), "type": t, "owner_type": owner_type, "owner_id": owner_id, "owner_name": await owner_name(db, owner_type, owner_id),
           "is_active": True, "deleted_at": None, "created_at": now(), "created_by": uid(current_user), "created_by_name": current_user.get("full_name", "")}
    if t != "committee":
        doc["committee_kind"] = ""
        if await db.councils.find_one({"type": t, "owner_type": owner_type, "owner_id": owner_id, "deleted_at": None}):
            raise HTTPException(status_code=400, detail=f"يوجد {TYPES[t]} معرّف لهذه الجهة من قبل")
    res = await db.councils.insert_one(doc)
    await log_activity(current_user, "council_create", "councils", str(res.inserted_id), doc["name"])
    return ser({**doc, "_id": res.inserted_id}, current_user, True)


@router.put("/councils/{council_id}")
async def update_council(council_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    c = await load(db, council_id)
    if not await owner_ok(db, current_user, c["owner_type"], c.get("owner_id") or ""):
        raise HTTPException(status_code=403, detail="تعديل تعريف المجلس لمن يملك صلاحية المجالس ضمن نطاق جهته")
    upd = {**_clean(data), "is_active": data.get("is_active", True) is not False, "updated_at": now()}
    if c["type"] != "committee":
        upd["committee_kind"] = ""
    await db.councils.update_one({"_id": c["_id"]}, {"$set": upd})
    await log_activity(current_user, "council_update", "councils", council_id, upd["name"])
    return ser({**c, **upd}, current_user, True)


@router.delete("/councils/{council_id}")
async def delete_council(council_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    c = await load(db, council_id)
    if not await owner_ok(db, current_user, c["owner_type"], c.get("owner_id") or ""):
        raise HTTPException(status_code=403, detail="غير مصرح")
    if await db.council_sessions.count_documents({"council_id": council_id, "deleted_at": None}):
        raise HTTPException(status_code=400, detail="للمجلس جلسات موثقة — عطّله بدل حذفه حفاظاً على محاضره")
    await db.councils.update_one({"_id": c["_id"]}, {"$set": {"deleted_at": now(), "deleted_by": uid(current_user)}})
    await log_activity(current_user, "council_delete", "councils", council_id, c["name"])
    return {"message": "تم حذف المجلس"}


@router.get("/councils/{council_id}/people")
async def people(council_id: str, current_user: dict = Depends(get_current_user)):
    """أسماء محفوظة (أعضاء ومدعوون سابقون) لهذا المجلس — تُقترح في الجلسات القادمة"""
    db = get_db()
    c = await load(db, council_id)
    if not (my_role(c, current_user) or await owner_ok(db, current_user, c["owner_type"], c.get("owner_id") or "")):
        raise HTTPException(status_code=403, detail="هذا المجلس مغلق على أعضائه")
    return {"items": c.get("people") or []}

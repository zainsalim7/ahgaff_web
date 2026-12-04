"""📎 مرفقات المدرس على موعد التصوير: ملفات (PDF/Word/PowerPoint/Excel/صور ≤10MB، حتى 5) + روابط.
يضيف ويحذف حتى يؤشّر الأستوديو «استُلمت الملحقات». تصل للإدارة والأستوديو (إشعار + تفاصيل الموعد)."""
import io
import re
import uuid
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .deps import get_current_user, get_db
from .hr_common import notify_users
from .video_production import _dl_user, _hist, _notify_admin, _now, _oid, _session, _settings, _visible_tids

router = APIRouter(prefix="/video-production", tags=["video-production-files"])

MAX_FILES, MAX_LINKS, MAX_MB = 5, 5, 10
ALLOWED = {
    "application/pdf": "pdf", "application/msword": "doc", "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.ms-powerpoint": "ppt", "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.ms-excel": "xls", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "image/jpeg": "jpg", "image/png": "png",
}
EXT_TYPE = {v: k for k, v in ALLOWED.items()} | {"jpeg": "image/jpeg"}


async def _my_session(db, sid: str, u: dict) -> dict:
    s = await db.vp_sessions.find_one({"_id": _oid(sid), "teacher_id": {"$in": await _visible_tids(db, u)}})
    if not s:
        raise HTTPException(status_code=404, detail="الحجز غير موجود")
    if s["status"] in ("rejected", "cancelled"):
        raise HTTPException(status_code=400, detail="الموعد ملغى أو مرفوض")
    if s.get("materials_delivered"):
        raise HTTPException(status_code=400, detail="استلم الأستوديو الملحقات — لا يمكن التعديل الآن")
    return s


async def _notify(db, s: dict, what: str):
    c = await db.vp_contracts.find_one({"_id": _oid(s["contract_id"])})
    msg = f"{s['teacher_name']} أرفق {what} لموعد {s['date']} {s['start']} — م{s['lecture_no']} ({s['course_name']})"
    if c:
        await _notify_admin(db, c, "📎 ملحقات من المدرس", msg)
    st = await _settings(db)
    staff = next((x.get("staff_ids") or [] for x in st["studios"] if x["id"] == s.get("studio_id")), [])
    if staff:
        await notify_users(db, staff, "📎 ملحقات من المدرس", msg, "video_production", {"type": "video_session", "id": str(s["_id"]), "route": "/video-production"})


def _out(s: dict) -> list:
    return [{k: v for k, v in f.items() if k != "path"} for f in s.get("files") or []]


@router.post("/my/sessions/{sid}/files")
async def my_upload(sid: str, file: UploadFile = File(...), u: dict = Depends(get_current_user)):
    db = get_db()
    s = await _my_session(db, sid, u)
    if sum(1 for f in s.get("files") or [] if f["kind"] == "file") >= MAX_FILES:
        raise HTTPException(status_code=400, detail=f"الحد الأقصى {MAX_FILES} ملفات للموعد")
    name = (file.filename or "file").strip()
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    ctype = file.content_type if file.content_type in ALLOWED else EXT_TYPE.get(ext)
    if not ctype:
        raise HTTPException(status_code=400, detail="الصيغة غير مدعومة — PDF أو Word أو PowerPoint أو Excel أو صورة JPG/PNG")
    data = await file.read()
    if not data or len(data) > MAX_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"الملف فارغ أو يتجاوز {MAX_MB} ميجا")
    from services.storage_service import upload_file
    stored = upload_file(data, name, ctype, f"vp_materials/{s['contract_id']}")
    f = {"id": uuid.uuid4().hex[:12], "kind": "file", "name": name[:150], "type": ctype, "size": len(data), "path": stored["storage_path"],
         "at": _now().isoformat(), "by": u.get("full_name", "")}
    await db.vp_sessions.update_one({"_id": s["_id"]}, {"$push": {"files": f, "history": _hist("إرفاق ملف من المعلم", u, f["name"])}})
    await _notify(db, s, f"ملفاً «{f['name']}»")
    return {k: v for k, v in f.items() if k != "path"}


class LinkIn(BaseModel):
    url: str
    title: str = ""


@router.post("/my/sessions/{sid}/links")
async def my_link(sid: str, body: LinkIn, u: dict = Depends(get_current_user)):
    db = get_db()
    s = await _my_session(db, sid, u)
    url = body.url.strip()
    if not re.match(r"^https?://\S+\.\S+", url) or len(url) > 1000:
        raise HTTPException(status_code=400, detail="الرابط غير صحيح — يبدأ بـ http:// أو https://")
    if sum(1 for f in s.get("files") or [] if f["kind"] == "link") >= MAX_LINKS:
        raise HTTPException(status_code=400, detail=f"الحد الأقصى {MAX_LINKS} روابط للموعد")
    f = {"id": uuid.uuid4().hex[:12], "kind": "link", "url": url, "name": body.title.strip()[:150] or url[:80], "at": _now().isoformat(), "by": u.get("full_name", "")}
    await db.vp_sessions.update_one({"_id": s["_id"]}, {"$push": {"files": f, "history": _hist("إرفاق رابط من المعلم", u, url)}})
    await _notify(db, s, "رابطاً")
    return f


@router.delete("/my/sessions/{sid}/files/{fid}")
async def my_delete(sid: str, fid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    s = await _my_session(db, sid, u)
    f = next((x for x in s.get("files") or [] if x["id"] == fid), None)
    if not f:
        raise HTTPException(status_code=404, detail="المرفق غير موجود")
    await db.vp_sessions.update_one({"_id": s["_id"]}, {"$pull": {"files": {"id": fid}}, "$push": {"history": _hist("حذف مرفق من المعلم", u, f["name"])}})
    return {"ok": True}


@router.get("/sessions/{sid}/files")
async def list_files(sid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    s = await _session(db, sid, u, staff_only=False)
    return {"items": _out(s), "can_edit": not s.get("materials_delivered") and s["status"] not in ("rejected", "cancelled"),
            "limits": {"files": MAX_FILES, "links": MAX_LINKS, "mb": MAX_MB, "types": "PDF, Word, PowerPoint, Excel, JPG, PNG"}}


@router.get("/sessions/{sid}/files/{fid}")
async def get_file(sid: str, fid: str, request: Request, token: Optional[str] = None):
    """تحميل/فتح المرفق — للأستوديو والإدارة والمدرس صاحب الموعد (Bearer أو ?token=)"""
    u = await _dl_user(request, token)
    db = get_db()
    s = await _session(db, sid, u, staff_only=False)
    f = next((x for x in s.get("files") or [] if x["id"] == fid and x["kind"] == "file"), None)
    if not f:
        raise HTTPException(status_code=404, detail="المرفق غير موجود")
    from services.storage_service import get_object
    try:
        data, _ = get_object(f["path"])
    except Exception:
        raise HTTPException(status_code=404, detail="تعذّر جلب المرفق")
    return StreamingResponse(io.BytesIO(data), media_type=f["type"], headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(f['name'])}"})

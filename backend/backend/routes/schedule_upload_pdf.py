"""📄 تحويل برنامج أسبوعي PDF إلى ملف Excel بنموذج الرفع (للمراجعة البشرية ثم الرفع) — لا يكتب شيئاً في الجدول."""
import asyncio
import base64
import io
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from bson import Binary, ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from .deps import get_current_user, get_db
from .schedule_upload import _allowed_deps, _can, _norm_day, _parse_sheet, _tasks

router = APIRouter(tags=["رفع البرنامج الأسبوعي"])
MAX_PAGES, MAX_MB = 60, 30
PROMPT = """أنت تقرأ صفحة من برنامج محاضرات أسبوعي جامعي (جدول: الأيام × الفترات). أعد JSON فقط بلا أي شرح، بهذا الشكل:
{"is_schedule": true, "department": "", "level": "", "section": "", "semester": "",
 "periods": ["الأولى 8:00-9:30", "..."],
 "rows": [{"day": "السبت", "cells": [{"p": 1, "course": "", "teacher": "", "room": "", "group": "", "unsure": false}]}]}
القواعد:
- periods: عناوين أعمدة الفترات بترتيبها مع الوقت كما هو مكتوب. p هو رقم العمود في periods (يبدأ من 1).
- انسخ النص حرفياً كما هو مكتوب: اسم المقرر، اسم المدرس بلقبه، القاعة. لا تصحّح ولا تكمل ولا تخمّن.
- الخانة الفارغة لا تُذكر. إن كان في الخانة مدرسان فاكتبهما معاً في teacher مفصولين بـ « / ».
- department/level/section/semester من ترويسة الصفحة إن وُجدت، وإلا اتركها فارغة.
- إن لم تكن متأكداً من قراءة كلمة في خانة فضع unsure: true لتلك الخانة.
- إن لم تكن الصفحة جدول محاضرات فأعد {"is_schedule": false}."""


def _spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def _text_page(page) -> dict | None:
    """صفحة نصية: تُقرأ جداولها مباشرة بلا ذكاء اصطناعي"""
    from openpyxl import Workbook
    if len(page.get_text().strip()) < 80:
        return None
    try:
        tables = page.find_tables().tables
    except Exception:  # noqa: BLE001
        return None
    for tb in sorted(tables, key=lambda x: -len(x.extract())):
        data = tb.extract()
        ws = Workbook().active
        for r, row in enumerate(data, 1):
            for c, v in enumerate(row, 1):
                ws.cell(row=r, column=c, value=(v or "").strip() or None)
        p = _parse_sheet(ws)
        if p.get("error") or not p.get("cells"):
            continue
        cols = {pr["col"]: i + 1 for i, pr in enumerate(p["periods"])}
        rows = {}
        for (day, col), lines in p["cells"].items():
            rows.setdefault(day, []).append({"p": cols[col], "course": lines[0], "teacher": lines[1] if len(lines) > 1 else "", "room": lines[2] if len(lines) > 2 else "",
                                             "unsure": len(lines) != 3})
        txt = page.get_text()
        meta = {k: (m.group(1).strip() if (m := re.search(lab + r"\s*[:：/]?\s*([^\n:]{1,60})", txt)) else "") for k, lab in (("department", "القسم"), ("level", "المستوى"), ("section", "الشعبة"), ("semester", "الفصل"))}
        return {"is_schedule": True, **meta, "periods": [pr["label"] for pr in p["periods"]], "rows": [{"day": d, "cells": c} for d, c in rows.items()], "_src": "text"}
    return None


async def _vision_page(page) -> dict:
    from emergentintegrations.llm.chat import ImageContent, LlmChat, StreamDone, TextDelta, UserMessage
    from PIL import Image
    pix = page.get_pixmap(dpi=170)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    img.thumbnail((2048, 2048))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    chat = LlmChat(api_key=os.environ["EMERGENT_LLM_KEY"], session_id=str(uuid.uuid4()), system_message="تقرأ جداول المحاضرات وتعيد JSON فقط.").with_model("anthropic", "claude-sonnet-5-5").with_params(max_tokens=8000)
    out = []
    async for ev in chat.stream_message(UserMessage(text=PROMPT, file_contents=[ImageContent(image_base64=base64.b64encode(buf.getvalue()).decode())])):
        if isinstance(ev, TextDelta):
            out.append(ev.content)
        elif isinstance(ev, StreamDone):
            break
    m = re.search(r"\{.*\}", "".join(out), re.S)
    if not m:
        raise ValueError("لم يُرجع النموذج بيانات مقروءة")
    return {**json.loads(m.group()), "_src": "ai"}


def _book(pages: list, notes: list) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    wb = Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin", color="94A3B8")
    box, mid = Border(left=thin, right=thin, top=thin, bottom=thin), Alignment(horizontal="center", vertical="center", wrap_text=True)
    head, warn = PatternFill("solid", fgColor="1A2540"), PatternFill("solid", fgColor="FEF08A")
    used = set()
    for no, pg in pages:
        title = re.sub(r"[\\/*?:\[\]]", " ", f"ص{no} {pg.get('department', '')[:14]} {pg.get('level', '')[:8]} {pg.get('section', '')[:4]}".strip())[:31]
        while title in used:
            title = title[:29] + "ـ"
        used.add(title)
        ws = wb.create_sheet(title)
        ws.sheet_view.rightToLeft = True
        for r, (k, key) in enumerate((("الكلية", ""), ("القسم", "department"), ("المستوى", "level"), ("الشعبة", "section"), ("الفصل", "semester")), 1):
            ws.cell(row=r, column=1, value=k).font = Font(bold=True)
            ws.cell(row=r, column=2, value=str(pg.get(key) or "") if key else "")
        periods = [str(x) for x in pg.get("periods") or []]
        for c, v in enumerate(["اليوم"] + periods, 1):
            x = ws.cell(row=7, column=c, value=v)
            x.font, x.fill, x.alignment, x.border = Font(bold=True, color="FFFFFF"), head, mid, box
            ws.column_dimensions[x.column_letter].width = 14 if c == 1 else 30
        ws.row_dimensions[7].height = 34
        for r, row in enumerate(pg.get("rows") or [], 8):
            ws.row_dimensions[r].height = 62
            for c in range(1, len(periods) + 2):
                x = ws.cell(row=r, column=c, value=(_norm_day(str(row.get("day") or "")) or row.get("day")) if c == 1 else None)
                x.alignment, x.border = mid, box
            for cell in row.get("cells") or []:
                try:
                    c = int(cell.get("p")) + 1
                except (TypeError, ValueError):
                    continue
                if not 2 <= c <= len(periods) + 1:
                    continue
                lines = [str(cell.get(k) or "").strip() or "؟" for k in ("course", "teacher", "room")]
                if str(cell.get("group") or "").strip():
                    lines.append(f"مجموعة: {str(cell['group']).strip()}")
                x = ws.cell(row=r, column=c, value="\n".join(lines))
                if cell.get("unsure") or "؟" in lines:
                    x.fill = warn
    ws = wb.create_sheet("ملاحظات القراءة")
    ws.sheet_view.rightToLeft = True
    ws.column_dimensions["A"].width = 120
    for r, t in enumerate(["هذا الملف ناتج قراءة آلية لملف PDF — راجعه على الأصل خانة خانة قبل رفعه.",
                           "الخانات المظللة بالأصفر غير مؤكدة أو ناقصة. «؟» تعني سطراً لم يُقرأ.",
                           "تأكد من خانات (القسم/المستوى/الشعبة) في رأس كل ورقة، ومن أوقات الفترات في صف العناوين."] + notes, 1):
        ws.cell(row=r, column=1, value=t)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def _run(db, job_id, raw: bytes):
    import pymupdf
    pages, notes, cells, unsure, ai = [], [], 0, 0, 0
    try:
        doc = pymupdf.open(stream=raw, filetype="pdf")
        for i, page in enumerate(doc):
            try:
                pg = _text_page(page)
                if not pg:
                    pg = await _vision_page(page)
                    ai += 1
                if pg.get("is_schedule") and pg.get("rows"):
                    pages.append((i + 1, pg))
                    cs = [c for r in pg["rows"] for c in r.get("cells") or []]
                    cells += len(cs)
                    unsure += sum(1 for c in cs if c.get("unsure"))
                else:
                    notes.append(f"صفحة {i + 1}: ليست جدول محاضرات — تُخطّيت")
            except Exception as e:  # noqa: BLE001
                logging.warning(f"[schedule pdf] page {i + 1}: {e}")
                msg = str(e)
                if "budget" in msg.lower() or "402" in msg:
                    notes.append(f"صفحة {i + 1} وما بعدها: رصيد المفتاح الموحّد غير كافٍ — أضف رصيداً من Profile ← Manage plan ← Universal Key ثم أعد المحاولة")
                    break
                notes.append(f"صفحة {i + 1}: تعذّرت قراءتها ({msg[:120]}) — أدخلها يدوياً")
            await db.schedule_pdf_jobs.update_one({"_id": job_id}, {"$set": {"progress": {"done": i + 1, "total": len(doc)}}})
        upd = {"status": "done" if pages else "failed", "errors": notes, "summary": {"pages": len(pages), "cells": cells, "unsure": unsure, "ai_pages": ai}}
        if pages:
            upd["xlsx"] = Binary(_book(pages, notes))
        else:
            upd["errors"] = notes or ["لم يُقرأ أي جدول من الملف"]
    except Exception as e:  # noqa: BLE001
        logging.exception("[schedule pdf] job failed")
        upd = {"status": "failed", "errors": [f"تعذّرت معالجة الملف: {str(e)[:200]}"]}
    await db.schedule_pdf_jobs.update_one({"_id": job_id}, {"$set": upd})


@router.post("/schedule-upload/pdf")
async def pdf_start(faculty_id: str = Form(...), file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    _can(current_user)
    db = get_db()
    if not await _allowed_deps(db, current_user, faculty_id):
        raise HTTPException(status_code=403, detail="الكلية خارج نطاق صلاحياتك")
    raw = await file.read()
    if len(raw) > MAX_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"الملف أكبر من {MAX_MB} ميجابايت")
    import pymupdf
    try:
        n = len(pymupdf.open(stream=raw, filetype="pdf"))
    except Exception:
        raise HTTPException(status_code=400, detail="تعذر فتح الملف — تأكد أنه PDF سليم")
    if not 0 < n <= MAX_PAGES:
        raise HTTPException(status_code=400, detail=f"عدد الصفحات {n} — الحد الأقصى {MAX_PAGES} صفحة")
    if await db.schedule_pdf_jobs.find_one({"created_by": current_user["id"], "status": "running", "created_at": {"$gt": datetime.now(timezone.utc).timestamp() - 3600}}):
        raise HTTPException(status_code=409, detail="لديك ملف قيد القراءة — انتظر اكتماله")
    r = await db.schedule_pdf_jobs.insert_one({"faculty_id": faculty_id, "filename": file.filename or "schedule.pdf", "status": "running", "progress": {"done": 0, "total": n},
                                               "created_by": current_user["id"], "created_at": datetime.now(timezone.utc).timestamp()})
    _spawn(_run(db, r.inserted_id, raw))
    return {"id": str(r.inserted_id), "pages": n}


async def _job(db, user: dict, job_id: str, proj=None) -> dict:
    _can(user)
    j = await db.schedule_pdf_jobs.find_one({"_id": ObjectId(job_id)}, proj) if ObjectId.is_valid(job_id) else None
    if not j or (j.get("created_by") != user["id"] and user.get("role") != "admin"):
        raise HTTPException(status_code=404, detail="غير موجود")
    return j


@router.get("/schedule-upload/pdf/{job_id}")
async def pdf_status(job_id: str, current_user: dict = Depends(get_current_user)):
    j = await _job(get_db(), current_user, job_id, {"xlsx": 0})
    return {"id": job_id, "status": j["status"], "progress": j.get("progress"), "errors": j.get("errors") or [], "summary": j.get("summary"), "filename": j.get("filename")}


@router.get("/schedule-upload/pdf/{job_id}/download")
async def pdf_download(job_id: str, current_user: dict = Depends(get_current_user)):
    j = await _job(get_db(), current_user, job_id)
    if not j.get("xlsx"):
        raise HTTPException(status_code=400, detail="الملف غير جاهز")
    name = re.sub(r"\.pdf$", "", j.get("filename") or "schedule", flags=re.I) + " (للمراجعة).xlsx"
    return StreamingResponse(io.BytesIO(bytes(j["xlsx"])), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

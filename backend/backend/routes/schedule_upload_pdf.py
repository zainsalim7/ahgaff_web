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
PROMPT = """أنت تقرأ صفحة من برنامج محاضرات أسبوعي جامعي. أعد JSON فقط بلا أي شرح ولا مسافات زائدة، بهذا الشكل:
{"is_schedule":true,"sections":[{"department":"","level":"","section":"","semester":"","room":"","periods":["الأولى 8:00-9:30"],
"rows":[{"day":"السبت","cells":[{"p":1,"time":"","course":"","teacher":"","room":"","group":"","unsure":false}]}]}]}
القواعد:
- sections: جدول مستقل لكل مستوى/شعبة. إن كانت الصفحة تضم عدة مستويات أو شعب متجاورة (كل واحدة بأعمدتها) فأخرج كل واحدة في عنصر مستقل ولا تخلط خاناتها أبداً. الصفحة ذات الجدول الواحد = عنصر واحد.
- periods: عناوين أعمدة فترات هذه الشعبة بترتيبها الزمني. p هو رقم العمود (يبدأ من 1).
- إن كانت الأوقات مكتوبة في رأس الجدول مرة واحدة فضعها في periods («الأولى 8:00-9:30») واترك time فارغاً.
- إن كانت الأوقات مكتوبة لكل يوم على حدة (صف أوقات فوق كل يوم) فاجعل periods بلا وقت («الأولى»، «الثانية»…) وضع وقت كل خانة في time بصيغة «HH:MM-HH:MM» من البداية إلى النهاية (مثال: «9:30-8» المكتوبة من اليمين تعني 08:00-09:30).
- الخانة المدموجة على أكثر من عمود تُكتب مرة واحدة في أول أعمدتها مع وقتها الكامل في time. وإن امتدت على اليوم كله (مثل OFF أو نشاط) فاكتب في time من بداية أول فترة إلى نهاية آخر فترة.
- day: اسم اليوم بالعربية دائماً (السبت، الأحد، الاثنين، الثلاثاء، الأربعاء، الخميس، الجمعة) ولو كُتب في الملف بالإنجليزية.
- انسخ النص حرفياً: اسم المقرر، اسم المدرس بلقبه، القاعة. لا تصحّح ولا تكمل ولا تخمّن.
- room: إن كانت القاعة مكتوبة في رأس الشعبة فضعها في room للشعبة واترك room الخانات فارغاً.
- الخانة الفارغة أو التي فيها «-» لا تُذكر. إن كان في الخانة مدرسان فاكتبهما في teacher مفصولين بـ « / ». الخانة بلا مدرس (نشاط، مكتبة…) تُذكر و teacher فارغ.
- المجموعات: إن كُتب بعد اسم المقرر حرف مجموعة (A، B) أو كلمة «مجموعة/Group» مع رقمها فضعه في group لا في course (واكتب كلمة «مجموعة» كما وردت). أما الرقم المجرد بعد الاسم مثل «نحو 1» أو «فقه معاملات (2)» فهو ترقيم للمقرر: أبقه في course، إلا إذا كانت في الخانة نفسها محاضرات متوازية يميّزها ذلك الرقم. إن كان في الخانة نفسها أكثر من محاضرة في الوقت نفسه لمجموعات مختلفة فأخرج كل محاضرة عنصراً مستقلاً بنفس p، ولكل واحدة مدرسها وقاعتها ووقتها ومجموعتها. كلمات مثل Lab و Tutorial و«عملي» جزء من اسم المقرر فأبقها في course. إن كُتبت قاعات المحاضرات المتوازية في صف واحد تحتها فقابلها بالمحاضرات بالترتيب (المحاضرة العليا مع أول قاعة تلي الوقت)، ومقررات Lab/العملي تكون في قاعات Lab/المعمل.
- department/level/section/semester من الترويسة إن وُجدت، وإلا فارغة.
- إن لم تكن متأكداً من قراءة كلمة في خانة فضع unsure:true.
- إن لم تكن الصفحة جدول محاضرات فأعد {"is_schedule":false}."""


EN_DAYS = {"sat": "السبت", "sun": "الأحد", "mon": "الاثنين", "tue": "الثلاثاء", "wed": "الأربعاء", "thu": "الخميس", "fri": "الجمعة"}
ORD_AR = ["الأولى", "الثانية", "الثالثة", "الرابعة", "الخامسة", "السادسة", "السابعة", "الثامنة", "التاسعة", "العاشرة", "الحادية عشرة", "الثانية عشرة"]


def _day(v) -> str:
    """اسم اليوم كما يفهمه الرفع: العربي بصيغه، والإنجليزي (Saturday / Sat.)"""
    v = str(v or "").strip()
    return _norm_day(v) or EN_DAYS.get(re.sub(r"[^a-z]", "", v.lower())[:3], "") or v


def _period(k: int, v) -> str:
    """عنوان عمود الفترة بصيغة النموذج «الأولى 08:00-09:00» مهما كتبه الملف («8 - 9»، «1st»، «Period 2»…)"""
    v = str(v or "").strip()
    if any(o in v for o in ORD_AR):
        return v
    # بلا اسم فترة في الملف: يُكتب الوقت وحده، فتُوضع الخانة في فترة النظام التي يقع فيها وقتها لا بترتيب العمود
    return _hm_range(v) or f"{ORD_AR[k] if k < len(ORD_AR) else k + 1} {v}".strip()


def _hm_range(t) -> str:
    """«8-9:30» / «9:30-8» → «08:00-09:30» (فارغ إن لم يُفهم)"""
    m = re.findall(r"(\d{1,2})(?:\s*[:.]\s*(\d{2}))?", str(t or ""))
    if len(m) != 2:
        return ""
    a, b = (int(h) * 60 + int(mm or 0) for h, mm in m)
    a, b = (a + 720 if a < 7 * 60 else a), (b + 720 if b < 7 * 60 else b)
    a, b = min(a, b), max(a, b)
    return f"{a // 60:02d}:{a % 60:02d}-{b // 60:02d}:{b % 60:02d}" if 0 < b - a <= 420 else ""


def _spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def _text_page(page) -> dict | None:
    """صفحة نصية: تُقرأ جداولها مباشرة بلا ذكاء اصطناعي"""
    from openpyxl import Workbook
    import unicodedata
    txt0 = unicodedata.normalize("NFKC", page.get_text())
    if len(txt0.strip()) < 80 or len(re.findall("المستوى|الشعبة|شعبة", txt0)) > 2:  # عدة شعب في صفحة واحدة ← قراءة بصرية تفصلها
        return None
    try:
        return _text_table(page)
    except Exception:  # noqa: BLE001
        return None


def _text_table(page) -> dict | None:
    from openpyxl import Workbook
    tables = page.find_tables().tables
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


VISION = {"anthropic": "claude-sonnet-5-5", "gemini": "gemini-3.1-pro-preview", "openai": "gpt-5.4"}  # مزوّدون يقرؤون الصور
NO_KEY = "لا يوجد مفتاح خاص يقرأ الصور — أدخل مفتاحكم لـ Claude أو Gemini أو OpenAI من «مرشد الأحقاف (الذكاء الاصطناعي)» ثم أعد المحاولة"


async def own_vision_key(db):
    """مفتاح المؤسسة الخاص (من إعدادات المرشد) لمزوّد يقرأ الصور — لا يُستعمل المفتاح الموحّد. يعيد (المفتاح، المزوّد، النموذج، الاسم) أو None"""
    from .assistant import PROVIDERS, decrypt_key, get_settings
    st = await get_settings(db)
    keys = st.get("provider_keys") or {}
    for prov in [st.get("provider")] + list(VISION):
        if prov in VISION and prov in keys:
            try:
                return decrypt_key(keys[prov]), prov, VISION[prov], next(p["label"] for p in PROVIDERS if p["key"] == prov)
            except Exception:  # noqa: BLE001
                logging.error(f"[schedule pdf] cannot decrypt own key for {prov}")
    return None


async def _vision_page(page, kv) -> dict:
    from emergentintegrations.llm.chat import ImageContent, LlmChat, StreamDone, TextDelta, UserMessage
    from PIL import Image
    pix = page.get_pixmap(dpi=170)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    img.thumbnail((2048, 2048))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    if not kv:
        raise ValueError(NO_KEY)
    chat = LlmChat(api_key=kv[0], session_id=str(uuid.uuid4()), system_message="تقرأ جداول المحاضرات وتعيد JSON فقط.").with_model(kv[1], kv[2]).with_params(max_tokens=32000)
    out = []
    async for ev in chat.stream_message(UserMessage(text=PROMPT, file_contents=[ImageContent(image_base64=base64.b64encode(buf.getvalue()).decode())])):
        if isinstance(ev, TextDelta):
            out.append(ev.content)
        elif isinstance(ev, StreamDone):
            break
    return _parse_reply("".join(out))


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
        pg = {**pg, "section": re.sub(r"الشعبة|شعبة|[()（）:]|\b(boys?|girls?|males?|females?)\b|بنين|بنات|أولاد|اولاد|طلاب|طالبات", " ", str(pg.get("section") or ""), flags=re.I).strip()}
        short = lambda k, w: re.sub(w, "", str(pg.get(k) or "")).strip()  # noqa: E731
        title = re.sub(r"[\\/*?:\[\]]", " ", f"ص{no} {short('department', 'قسم')[:14]} {short('level', 'المستوى')[:8]} {pg['section'][:4]}".strip())[:31]
        while title in used:
            title = title[:29] + "ـ"
        used.add(title)
        ws = wb.create_sheet(title)
        ws.sheet_view.rightToLeft = True
        for r, (k, key) in enumerate((("الكلية", ""), ("القسم", "department"), ("المستوى", "level"), ("الشعبة", "section"), ("الفصل", "semester")), 1):
            ws.cell(row=r, column=1, value=k).font = Font(bold=True)
            ws.cell(row=r, column=2, value=str(pg.get(key) or "") if key else "")
        periods = [_period(k, x) for k, x in enumerate(pg.get("periods") or [])]
        for c, v in enumerate(["اليوم"] + periods, 1):
            x = ws.cell(row=7, column=c, value=v)
            x.font, x.fill, x.alignment, x.border = Font(bold=True, color="FFFFFF"), head, mid, box
            ws.column_dimensions[x.column_letter].width = 14 if c == 1 else 30
        ws.row_dimensions[7].height = 34
        for r, row in enumerate(pg.get("rows") or [], 8):
            ws.row_dimensions[r].height = 62
            for c in range(1, len(periods) + 2):
                x = ws.cell(row=r, column=c, value=_day(row.get("day")) if c == 1 else None)
                x.alignment, x.border = mid, box
            _per_p = {}
            for cell in row.get("cells") or []:
                _per_p[str(cell.get("p"))] = _per_p.get(str(cell.get("p")), 0) + 1
            for cell in row.get("cells") or []:
                # رقم بعد اسم المقرر بلا محاضرة متوازية في الخانة = ترقيم المقرر (نحو 1) لا مجموعة
                _g = str(cell.get("group") or "").strip().strip("()（）[] ")
                if _g and _per_p.get(str(cell.get("p"))) == 1 and re.fullmatch(r"[0-9٠-٩]{1,2}", _g):
                    cell["course"], _g = f"{str(cell.get('course') or '').strip()} {_g}".strip(), ""
                cell["group"] = _g
                try:
                    c = int(cell.get("p")) + 1
                except (TypeError, ValueError):
                    continue
                if not 2 <= c <= len(periods) + 1:
                    continue
                lines = [str(cell.get(k) or (pg.get("room") if k == "room" else "") or "").strip() or "؟" for k in ("course", "teacher", "room")]
                if str(cell.get("group") or "").strip():
                    lines.append(f"مجموعة: {str(cell['group']).strip()}")
                if _hm_range(cell.get("time")):
                    lines.append(f"الوقت: {_hm_range(cell['time'])}")
                elif str(cell.get("time") or "").strip():
                    lines += [f"الوقت: {cell['time']}", "؟"]
                x = ws.cell(row=r, column=c)
                if x.value:  # محاضرتان متوازيتان (مجموعات) على العمود نفسه: تُكتبان معاً بفاصل
                    lines = [str(x.value), "———"] + lines
                x.value = "\n".join(lines)
                if cell.get("unsure") or "؟" in lines or any(str(v).startswith("؟") for v in lines):
                    x.fill = warn
    ws = wb.create_sheet("ملاحظات القراءة")
    ws.sheet_view.rightToLeft = True
    ws.column_dimensions["A"].width = 120
    for r, t in enumerate(["هذا الملف ناتج قراءة آلية لملف PDF — راجعه على الأصل خانة خانة قبل رفعه.",
                           "الخانات المظللة بالأصفر غير مؤكدة أو ناقصة. «؟» تعني سطراً لم يُقرأ.",
                           "تأكد من خانات (القسم/المستوى/الشعبة) في رأس كل ورقة، ومن أوقات الفترات في صف العناوين.",
                           "سطر «الوقت: 08:00-09:30» داخل الخانة = وقت خاص بهذه الخانة يغلب وقت العمود. الخانة بلا مدرس (نشاط/مكتبة/بحث) احذفها إن لم تكن مقرراً يُدرَّس."] + notes, 1):
        ws.cell(row=r, column=1, value=t)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _parse_reply(txt: str) -> dict:
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        raise ValueError("لم يُرجع النموذج بيانات مقروءة")
    try:
        d = json.loads(m.group())
    except json.JSONDecodeError:
        raise ValueError("ردّ القراءة الآلية غير مكتمل — الجدول مزدحم؛ قسّمه إلى ملفات أصغر")
    secs = d.get("sections") if isinstance(d.get("sections"), list) else ([d] if d.get("rows") else [])
    return {"is_schedule": bool(d.get("is_schedule")) and bool(secs), "sections": [{**x, "_src": "ai"} for x in secs if isinstance(x, dict) and x.get("rows")]}


async def _run(db, job_id, raw: bytes, after=None, units=None, unit="صفحة"):
    """units: قارئات جاهزة (دوال async تعيد صفحة مقروءة) لملفات Word/Excel؛ الافتراضي صفحات PDF"""
    import pymupdf
    pages, notes, cells, unsure, ai = [], [], 0, 0, 0
    kv = await own_vision_key(db)
    try:
        doc = units if units is not None else list(pymupdf.open(stream=raw, filetype="pdf"))
        for i, page in enumerate(doc):
            try:
                if units is not None:
                    pg = await page()
                    ai += 1
                else:
                    pg = _text_page(page)
                    if not pg:
                        pg = await _vision_page(page, kv)
                        ai += 1
                secs = pg.get("sections") or ([pg] if pg.get("rows") else [])
                if pg.get("is_schedule") and secs:
                    for sec in secs:
                        pages.append((i + 1, sec))
                        cs = [c for r in sec["rows"] for c in r.get("cells") or []]
                        cells += len(cs)
                        unsure += sum(1 for c in cs if c.get("unsure") or not str(c.get("teacher") or "").strip())
                    if len(secs) > 1:
                        notes.append(f"{unit} {i + 1}: فيها {len(secs)} شعب/مستويات — وُضعت كل واحدة في ورقة مستقلة؛ تأكد أن خانات كل ورقة تخص شعبتها")
                else:
                    notes.append(f"{unit} {i + 1}: ليست جدول محاضرات — تُخطّيت")
            except Exception as e:  # noqa: BLE001
                logging.warning(f"[schedule pdf] page {i + 1}: {e}")
                msg = str(e)
                if msg == NO_KEY:
                    notes.append(f"{unit} {i + 1} وما بعدها تحتاج قراءة بالذكاء الاصطناعي: {NO_KEY}")
                    break
                from .assistant import _classify
                why = _classify(msg)
                if why != "تعذر الاتصال بالمزوّد" and "مهلة" not in why:
                    notes.append(f"{unit} {i + 1} وما بعدها: {why} — {'مفتاح المرشد' if units is not None else 'مفتاحكم الخاص لدى ' + kv[3]}. راجعه من «مرشد الأحقاف (الذكاء الاصطناعي)» ثم أعد المحاولة")
                    break
                notes.append(f"{unit} {i + 1}: تعذّرت قراءتها ({msg[:120]}) — أدخلها يدوياً")
            await db.schedule_pdf_jobs.update_one({"_id": job_id}, {"$set": {"progress": {"done": i + 1, "total": len(doc)}}})
        upd = {"status": "done" if pages else "failed", "errors": notes, "summary": {"pages": len(pages), "cells": cells, "unsure": unsure, "ai_pages": ai, "ai_key": kv[3] if kv and ai else ""}}
        if pages:
            upd["xlsx"] = Binary(_book(pages, notes))
            if after:
                await db.schedule_pdf_jobs.update_one({"_id": job_id}, {"$set": {"stage": "المطابقة مع بيانات النظام"}})
                upd.update(await after(bytes(upd["xlsx"])))
        else:
            upd["errors"] = notes or ["لم يُقرأ أي جدول من الملف"]
    except Exception as e:  # noqa: BLE001
        logging.exception("[schedule pdf] job failed")
        upd = {"status": "failed", "errors": [f"تعذّرت معالجة الملف: {str(e)[:200]}"]}
    await db.schedule_pdf_jobs.update_one({"_id": job_id}, {"$set": upd})


@router.get("/schedule-upload/pdf-key")
async def pdf_key(current_user: dict = Depends(get_current_user)):
    """أي مفتاح ستُقرأ به الصفحات الممسوحة؟ (مفتاح المؤسسة الخاص فقط)"""
    _can(current_user)
    kv = await own_vision_key(get_db())
    return {"ok": bool(kv), "provider": kv[3] if kv else "", "model": kv[2] if kv else "", "message": "" if kv else NO_KEY}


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
    return {"id": job_id, "status": j["status"], "progress": j.get("progress"), "errors": j.get("errors") or [], "summary": j.get("summary"), "filename": j.get("filename"), "batch_id": j.get("batch_id"), "stage": j.get("stage") if j["status"] == "running" else ""}


@router.get("/schedule-upload/pdf/{job_id}/download")
async def pdf_download(job_id: str, current_user: dict = Depends(get_current_user)):
    j = await _job(get_db(), current_user, job_id)
    if not j.get("xlsx"):
        raise HTTPException(status_code=400, detail="الملف غير جاهز")
    name = re.sub(r"\.pdf$", "", j.get("filename") or "schedule", flags=re.I) + " (للمراجعة).xlsx"
    return StreamingResponse(io.BytesIO(bytes(j["xlsx"])), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

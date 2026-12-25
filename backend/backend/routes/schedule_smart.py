"""🧠 البناء الذكي للجدول: PDF ← قراءة ← مطابقة تلقائية (قواعد + ذكاء اصطناعي) ← قرارات المستخدم فقط ← توليد المقررات من الخطة وبناء الجدول"""
import difflib
import io
import json
import logging
import re
import uuid
from typing import Optional
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .deps import get_current_user, get_db
from services import schedule_scope as _ss
from . import schedule_upload as U
from . import schedule_upload_pdf as P

router = APIRouter(tags=["رفع البرنامج الأسبوعي"])
GEN = "المقرر في الخطة لكنه غير مولَّد لهذا الفصل/الشعبة"
KIND = {"teacher": "مدرس", "course": "مقرر", "room": "قاعة"}
SYSTEM = "أنت تطابق أسماء من جدول محاضرات جامعي مع سجلات نظام الجامعة. تعيد JSON فقط."
MATCH = """لكل اسم في items اختر من candidates السجلّ الذي يقصده، أو null إن لم يوجد.
أعد JSON فقط: {"matches":[{"n":0,"target":"<id من candidates أو null>","confidence":"high|low","note":""}],"not_courses":[أرقام n]}
القواعد:
- high فقط إذا كنت متأكداً أنه السجل نفسه: اختلاف لقب (د. / أ. / الشيخ)، همزات، تاء مربوطة، «بن»، ترتيب، اسم مختصر لا يحتمل غيره، أو ترقيم بصيغة أخرى («فقه 2» = «فقه (2)» = «فقه -2»).
- اختلاف رقم المقرر («نحو 2» و«نحو 3») ليس تطابقاً. اسم مدرس يحتمل أكثر من مرشح = low مع أقربهم.
- لا تخترع معرّفاً غير موجود في candidates.
- not_courses: عناصر kind=course ليست مقرراً دراسياً يُدرَّس (نشاط، مكتبة، ساعات بحثية، استراحة، صلاة…). لا تضع فيها مقرراً حقيقياً ولو لم تجد له مرشحاً.
- note: سبب قصير بالعربية عند low أو null.
items:
"""


async def _ai_match(db, items: list) -> dict:
    """يعيد {n: {target, confidence, note}} و not_courses — بمفتاح المرشد (الخاص أولاً). أي فشل = لا مطابقة آلية"""
    from .assistant import _build_chat, get_settings
    from emergentintegrations.llm.chat import UserMessage
    try:
        chat = _build_chat(await get_settings(db), str(uuid.uuid4()), SYSTEM, timeout=120)
        txt = await chat.send_message(UserMessage(text=MATCH + json.dumps(items, ensure_ascii=False)))
        d = json.loads(re.search(r"\{.*\}", str(txt), re.S).group())
        return {"matches": {int(m["n"]): m for m in d.get("matches") or [] if str(m.get("n", "")).lstrip("-").isdigit()},
                "not_courses": {int(x) for x in d.get("not_courses") or [] if str(x).isdigit()}, "error": ""}
    except HTTPException as e:
        return {"matches": {}, "not_courses": set(), "error": str(e.detail)}
    except Exception as e:  # noqa: BLE001
        logging.warning(f"[schedule smart] ai match failed: {e}")
        return {"matches": {}, "not_courses": set(), "error": "تعذّرت المطابقة بالذكاء الاصطناعي — طُبّقت المطابقة بالقواعد فقط"}


TEXT_NOTE = """
الجدول أدناه مستخرج نصاً من ملف {kind}: كل سطر صف، والأعمدة مفصولة بـ « | »، والخانة الفارغة تُترك فارغة.
«⏎» فاصل سطر داخل الخانة (غالباً: المقرر ⏎ المدرس ⏎ القاعة). «←» تعني أن الخانة مدموجة مع التي قبلها في الصف نفسه (خانة واحدة ممتدة). اسم الورقة أو الفقرات التي تسبق الجدول قد تحمل القسم والمستوى والشعبة.
النص:
"""
MAXC = 9000


def _clean(v) -> str:
    return re.sub(r"\s*\n\s*", " ⏎ ", str(v if v is not None else "").strip()).replace("|", "/")


def _xlsx_blocks(wb) -> list:
    """ورقة ← نص شبكي (الخانات المدموجة أفقياً تُعلَّم بـ ←)"""
    out = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible" or ws.max_row < 2:
            continue
        cont = {(r, c) for m in ws.merged_cells.ranges for r in range(m.min_row, m.max_row + 1) for c in range(m.min_col + 1, m.max_col + 1)}
        rows = [[("←" if (r, c) in cont else _clean(ws.cell(row=r, column=c).value)) for c in range(1, min(ws.max_column, 40) + 1)] for r in range(1, min(ws.max_row, 200) + 1)]
        used = [c for c in range(len(rows[0])) if any(row[c] not in ("", "←") for row in rows)] if rows else []
        lines = [" | ".join(row[c] for c in used) for row in rows if any(row[c] not in ("", "←") for c in used)]
        if len(lines) >= 3:
            out.append((f"ورقة «{ws.title}»", f"اسم الورقة: {ws.title}\n" + "\n".join(lines)))
    return out


def _docx_blocks(raw: bytes) -> list:
    """كل جدول مع الفقرات التي تسبقه ← نص شبكي؛ الجداول الصغيرة المتتالية تُجمع في طلب واحد"""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    doc = Document(io.BytesIO(raw))
    parts, head = [], []
    W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    def boxes(el) -> list:
        """نصوص مربعات النص (ترويسة المستوى/القسم/القاعة تُكتب فيها غالباً) — python-docx لا يقرؤها"""
        out = []
        for bx in el.iter(W_NS + "txbxContent"):
            for bp in bx.iter(W_NS + "p"):
                t = _clean("".join(x.text or "" for x in bp.iter(W_NS + "t")))
                if t and t not in out:
                    out.append(t)
        return out

    for el in doc.element.body.iterchildren():
        if el.tag.endswith("}p"):
            t = Paragraph(el, doc).text.strip()
            if t:
                head.append(t)
            head += [x for x in boxes(el) if x not in head]
        elif el.tag.endswith("}tbl"):
            head += [x for x in boxes(el) if x not in head]
            lines = []
            for row in Table(el, doc).rows:
                cells, prev = [], None
                for c in row.cells:
                    cells.append("←" if c._tc is prev else _clean(c.text))
                    prev = c._tc
                if any(x not in ("", "←") for x in cells):
                    lines.append(" | ".join(cells))
            if len(lines) >= 3:
                parts.append("\n".join(head[-6:] + lines))
            head = []
    if head and len(parts) == 1 and "ترويسة" not in parts[0]:  # مربعات نص مثبتة بعد الجدول الوحيد
        parts[0] = "\n".join(head[-6:]) + "\n" + parts[0]
    out, buf = [], ""
    for ptxt in parts:
        if buf and len(buf) + len(ptxt) > MAXC:
            out.append(buf)
            buf = ""
        buf += ("\n\n" if buf else "") + ptxt
    if buf:
        out.append(buf)
    return [(f"جدول {i + 1}", t) for i, t in enumerate(out)]


async def _read_text(db, kind: str, text: str) -> dict:
    """قراءة جدول نصي بمفتاح المرشد (الخاص أولاً) — لا تحتاج مفتاحاً يقرأ الصور"""
    from .assistant import _build_chat, get_settings
    from emergentintegrations.llm.chat import StreamDone, TextDelta, UserMessage
    st = await get_settings(db)
    try:
        chat = _build_chat(st, str(uuid.uuid4()), "تقرأ جداول المحاضرات وتعيد JSON فقط.", timeout=240).with_params(timeout=240, max_tokens=8000 if st["provider"] == "deepseek" else 32000)
    except HTTPException as e:
        raise ValueError(str(e.detail))
    for attempt in range(3):  # النموذج يعيد أحياناً رداً فارغاً أو مبتوراً: تُعاد المحاولة قبل إبلاغ المستخدم
        out = []
        async for ev in chat.stream_message(UserMessage(text=P.PROMPT + TEXT_NOTE.format(kind=kind) + text[:40000])):
            if isinstance(ev, TextDelta):
                out.append(ev.content)
            elif isinstance(ev, StreamDone):
                break
        try:
            return P._parse_reply("".join(out))
        except ValueError as e:
            logging.warning(f"[schedule smart] read attempt {attempt + 1}: {e} — reply[:200]={''.join(out)[:200]!r}")
            if attempt == 2:
                raise
            chat = _build_chat(st, str(uuid.uuid4()), "تقرأ جداول المحاضرات وتعيد JSON فقط.", timeout=240).with_params(timeout=240, max_tokens=8000 if st["provider"] == "deepseek" else 32000)


async def _alias(db, fac: str, kind: str, raw: str, ctx: str, target: str, by: str):
    key = U._tkey(raw) if kind == "teacher" else U._ckey(raw)
    tgt = {"target_name": target} if kind == "course" else {"target_id": target}
    await db.schedule_upload_aliases.update_one({"faculty_id": fac, "kind": kind, "key": key, "ctx": ctx if kind == "course" else ""},
                                                {"$set": {**tgt, "raw": raw, "by": by, "at": datetime.now(timezone.utc).isoformat()}}, upsert=True)


async def _resolve(db, user: dict, batch_id: str, default_dep: str = "") -> dict:
    """المطابقة التلقائية بعد القراءة: الأقسام، ثم الأسماء (قواعد ← ذكاء)، ثم تخطّي ما ليس مقرراً"""
    b = await U._batch(db, user, batch_id)
    fac, auto, hints = b["faculty_id"], [], {}
    deps = b["_deps"]
    blank = {f"rows.{r['i']}.{k}": "" for r in b["rows"] for k in ("teacher_raw", "room_raw") if str(r.get(k) or "").strip() == "؟"}  # علامة «لم يُقرأ» ليست اسماً
    if blank:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": blank})
    for i, sh in enumerate(b["sheets"]):
        if sh.get("department_id") or sh.get("error"):
            continue
        raw = re.sub(r"قسم|كليه|كلية", "", sh.get("department_raw") or "").strip()
        best = difflib.get_close_matches(U._ckey(raw), [U._ckey(n) for n in deps.values()], n=2, cutoff=0.72) if raw else []
        did = next((k for k, n in deps.items() if len(best) == 1 and U._ckey(n) == best[0]), "") or (default_dep if default_dep in deps else "") or (next(iter(deps)) if len(deps) == 1 else "")
        if did:
            await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {f"sheets.{i}.department_id": did}})
            auto.append({"type": "sheet", "text": f"ورقة «{sh['name']}» ← قسم {deps[did]}" + ("" if best else " (القسم المختار عند الرفع)")})
    b = await U._batch(db, user, batch_id)
    an = await U._analyze(db, b)
    teachers = an["options"]["teachers"]
    items, meta = [], []
    for nm in an["names"]:
        cands = nm["candidates"]
        if nm["kind"] == "teacher" and not cands:
            toks = set(U._ttokens(nm["raw"]))
            cands = sorted((t for t in teachers if toks & set(U._ttokens(t["name"]))), key=lambda t: -len(toks & set(U._ttokens(t["name"]))))[:25]
        if nm["kind"] == "room" and not cands:
            cands = an["options"]["rooms"][:60]
        if nm["status"] == "suggest" and nm["kind"] != "course":  # مرشح وحيد بالقواعد
            await _alias(db, fac, nm["kind"], nm["raw"], nm["ctx"], nm["suggestion"]["id"], "rule")
            auto.append({"type": "name", "kind": nm["kind"], "raw": nm["raw"], "ctx": nm["ctx"], "text": f"{KIND[nm['kind']]} «{nm['raw']}» ← {nm['suggestion']['name']}"})
            continue
        items.append({"n": len(items), "kind": nm["kind"], "name": nm["raw"], "candidates": [{"id": c["id"], "name": c["name"]} for c in cands]})
        meta.append((nm, cands))
    ai = await _ai_match(db, items) if items else {"matches": {}, "not_courses": set(), "error": ""}
    for n, (nm, cands) in enumerate(meta):
        m = ai["matches"].get(n) or {}
        hit = next((c for c in cands if c["id"] == m.get("target")), None)
        if nm["kind"] == "course" and n in ai["not_courses"] and not hit:
            continue  # نشاط/مكتبة…: يقرّرها المستخدم من بطاقة «بلا مدرس» (مقرر حقيقي / حرة / ترك)
        if hit and m.get("confidence") == "high":
            await _alias(db, fac, nm["kind"], nm["raw"], nm["ctx"], hit["id"], "ai")
            auto.append({"type": "name", "kind": nm["kind"], "raw": nm["raw"], "ctx": nm["ctx"], "text": f"{KIND[nm['kind']]} «{nm['raw']}»{_lvl(nm)} ← {hit['name']}", "ai": True})
        elif hit or m.get("note"):
            hints[f"{nm['kind']}|{nm['raw']}|{nm['ctx']}"] = {"target": hit["id"] if hit else "", "note": str(m.get("note") or "")[:160]}
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"smart": {"auto": auto, "hints": hints, "ai_error": ai["error"]}}})
    return {"batch_id": batch_id}


def _lvl(nm: dict) -> str:
    return f" (م{nm['ctx'].split(':')[-1]})" if nm["kind"] == "course" and ":" in nm.get("ctx", "") else ""


def _view(b: dict, an: dict) -> dict:
    sm = b.get("smart") or {}
    rows = [r for r in an["rows"] if r["status"] != "skipped"]
    acked = {c["key"] for c in an["cases"] if c["acked"]}
    gen_only = lambda r: r["status"] == "blocked" and r["issues"] in ([GEN], [U.NEW]) and all(k in acked for k in r["cases"])  # noqa: E731
    name_issue = lambda x: "غير مطابق" in x or x in (GEN, U.NEW) or "غير معرّفة في المقرر" in x  # noqa: E731
    dec = [{"type": "sheet", "index": s["index"], "text": f"ورقة «{s['name']}»: لم يُعرف {'القسم' if not s['department_id'] else 'المستوى'}" + (f" (المكتوب: {s['department_raw']})" if s["department_raw"] and not s["department_id"] else ""),
            "department_id": s["department_id"], "level": s["level"], "section": s["section"]} for s in an["sheets"] if not s["error"] and s["rows"] and (not s["department_id"] or not s["level"])]
    with_t = {(U._ckey(r["course_raw"]), f"{b['sheets'][r['sheet']].get('department_id')}:{b['sheets'][r['sheet']].get('level')}") for r in b["rows"] if not r.get("skip") and str(r.get("teacher_raw") or "").strip()}
    for nm in an["names"]:
        if nm["kind"] == "course" and (U._ckey(nm["raw"]), nm["ctx"]) not in with_t:
            continue  # كل خاناته بلا مدرس: قرار واحد من بطاقة «بلا مدرس» أولاً، ثم تُسأل المطابقة إن صار مقرراً حقيقياً
        h = sm.get("hints", {}).get(f"{nm['kind']}|{nm['raw']}|{nm['ctx']}") or {}
        dec.append({"type": "name", "kind": nm["kind"], "raw": nm["raw"], "ctx": nm["ctx"], "count": nm["count"], "text": f"{KIND[nm['kind']]} «{nm['raw']}»{_lvl(nm)} غير موجود بهذا الاسم ({nm['count']} خانة)",
                    "suggest": h.get("target") or (nm["suggestion"] or {}).get("id") or "", "note": h.get("note", ""),
                    **({"hours": an["hours"].get(f"{U._ckey(nm['raw'])}|{nm['ctx']}", 3)} if nm["kind"] == "course" else {}),
                    "candidates": nm["candidates"] if nm["kind"] == "course" else an["options"]["teachers" if nm["kind"] == "teacher" else "rooms"]})
    dec += [{"type": "case", "key": c["key"], "text": c["text"], "count": c["rows"]} for c in an["cases"] if not c["acked"]]
    dec += [{"type": "groups", "raw": g["raw"], "ctx": g["ctx"], "names": g["names"],
             "text": f"«{g['raw']}» — {g['where']}: مقسوم في الملف إلى مجموعات ({'، '.join(g['names'])}) غير معرّفة في المقرر. أنشئها فارغة ليُبنى الجدول؟ (توزيع الطلاب عليها لاحقاً من صفحة المقرر)"} for g in an["groups"] if not g["on"]]
    need_mode = not an["mode"] and an["extra"] > 0
    if need_mode:
        dec.append({"type": "mode", "extra": an["extra"], "text": f"لشعب هذا الملف جدول قائم، وفيه {an['extra']} خانة ليست في الملف (أو تغيّرت فيه). هل تريد أن يصير الجدول مطابقاً للملف، أم تُضاف خانات الملف فقط ويبقى القديم كما هو؟"})
    for x in an["xshares"]:
        if x["choice"] is None:
            what = (f"الملف يغيّر مدرسها أو قاعتها في الموعد نفسه" if x["changed"] else f"الملف ينقلها إلى {x['moved_to']}") if x["moved_to"] else "ليست في الملف"
            dec.append({"type": "xshare", **x, "text": f"«{x['course']}» ({x['when']}) محاضرة مشتركة بين {x['where']} (في الملف) و {x['others']} (خارج الملف) — {what}."})
    ask = {i for s in an["shares"] if s["yes"] is None for i in s["rows"]}  # يُسأل عن الاشتراك أولاً بدل عرضه تعارضاً
    dec += [{"type": "share", **s, "text": f"{s['teacher']} — {s['when']}: " + " و ".join(f"«{m['course']}» ({m['where']})" for m in s["members"])
             + (f" مع خانة قائمة في الجدول «{s['existing']['course']}» ({s['existing']['where']})" if s.get("existing") else "") + " — المدرس والوقت واحد"
             + (" والقاعة واحدة" if s["same_room"] else "") + (" واسم المقرر واحد" if s["same_name"] else "") + ". هل هي محاضرة مشتركة؟"} for s in an["shares"] if s["yes"] is None]
    dec += [{"type": "conflict", "i": c["i"], "text": f"{c['label']} — {c['course']}: " + "؛ ".join(c["messages"]), "rooms": c["rooms"], "cells": c["cells"]} for c in an["conflicts"] if c["i"] not in ask]
    cf = {c["i"] for c in an["conflicts"]}
    nt = {}
    for r in rows:
        rest = [x for x in r["issues"] if not name_issue(x) and "تعارض" not in x]
        if r["status"] != "blocked" or not rest or r["i"] in cf:
            continue
        if set(rest) <= {"الخانة بلا مدرس", "الخانة بلا قاعة"}:  # ناقص في الملف: يُكمَل بالاختيار لا بالترك فقط
            g = nt.setdefault((r["sheet"], r["course"]), {"type": "noteacher", "rows": [], "where": r["label"].rsplit(" — ", 1)[0], "course": r["course"], "need_teacher": False, "need_room": False})
            g["rows"].append(r["i"])
            g["need_teacher"] = g["need_teacher"] or "الخانة بلا مدرس" in rest
            g["need_room"] = g["need_room"] or "الخانة بلا قاعة" in rest
        else:
            dec.append({"type": "row", "i": r["i"], "text": f"{r['label']} — {r['course']}: " + "؛ ".join(rest)})
    dec += [{**g, "text": f"«{g['course']}» — {g['where']}: {len(g['rows'])} خانة لم يُكتب لها في الملف " + " ولا ".join(x for x, on in (("مدرس", g["need_teacher"]), ("قاعة", g["need_room"])) if on)
             + " — أنشئها مقرراً حقيقياً، أو اجعلها خانة حرة، أو اتركها", "candidates": an["options"]["teachers"], "rooms": an["options"]["rooms"]} for g in nt.values()]
    ready = sum(1 for r in rows if r["status"] == "ok" or gen_only(r))
    return {"id": str(b["_id"]), "filename": b.get("filename", ""), "status": b.get("status"), "semester_name": an["semester_name"], "progress": b.get("progress"), "results": b.get("results"), "rollback": b.get("rollback"),
            "counts": {"total": len(rows), "ready": ready, "exists": an["counts"]["exists"], "skipped": an["counts"]["skipped"], "to_generate": len(an["missing"]), "to_create": len(an["new"]), "pending": len(rows) - ready - an["counts"]["exists"]},
            "mode": an["mode"], "need_mode": need_mode, "removals": an["removals"], "impact": an["impact"], "xdone": [x for x in an["xshares"] if x["choice"]],
            "generate": [f"{m['name']} — {m['where']}" for m in an["missing"]], "new": an["new"], "new_groups": [g for g in an["groups"] if g["on"]],
            "free": [{"i": r["i"], "text": f"{r['course_raw']}" + (f" ({r['teacher_raw']})" if r.get("teacher_raw") else "") + f" — م{sec[1]}{' ' + sec[2] if sec[2] else ''} — {d} الفترة {n}" + (f" ({r['start']}–{r['end']})" if r.get("start") and r.get("end") else "")} for sec, d, n, r in U._free_rows(b)], "shared": [s for s in an["shares"] if s["yes"]], "auto": sm.get("auto", []), "ai_error": sm.get("ai_error", ""), "read_notes": b.get("parse_errors") or [],
            "decisions": dec, "options": an["options"], "sheets": an["sheets"],
            "pending_rows": [{"i": r["i"], "text": f"{r['label']} — {r['course']}: " + "؛ ".join(r["issues"])} for r in rows if r["status"] in ("blocked", "warn") and not gen_only(r)][:60]}


@router.post("/schedule-upload/smart")
async def smart_start(faculty_id: str = Form(...), department_id: str = Form(""), mode: str = Form(""), file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    """PDF ← قراءة ومطابقة في الخلفية ← دفعة جاهزة للقرارات"""
    U._can(current_user)
    db = get_db()
    if not await U._allowed_deps(db, current_user, faculty_id):
        raise HTTPException(status_code=403, detail="الكلية خارج نطاق صلاحياتك")
    sem = _ss.current()
    if not sem:
        raise HTTPException(status_code=400, detail="لا يوجد فصل نشط")
    raw = await file.read()
    name = file.filename or "schedule"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ("pdf", "docx", "xlsx"):
        raise HTTPException(status_code=400, detail="الصيغ المقبولة: PDF و Word (.docx) و Excel (.xlsx)" + (" — ملف Word القديم (.doc) لا يُقرأ: افتحه في Word واختر «حفظ باسم» بصيغة PDF (الأدق للجداول ذات المجموعات) أو docx ثم ارفعه" if ext in ("doc", "xls") else ""))
    if len(raw) > P.MAX_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"الحد الأقصى {P.MAX_MB} ميجابايت")
    units, unit, direct = None, "صفحة", None
    try:
        if ext == "pdf":
            import pymupdf
            n = len(pymupdf.open(stream=raw, filetype="pdf"))
        else:
            if ext == "xlsx":
                from openpyxl import load_workbook
                wb = load_workbook(io.BytesIO(raw), data_only=True)
                if str(wb.worksheets[0]["A1"].value or "").strip() == "الكلية":  # نموذج الأداة نفسه: يُقرأ مباشرة بلا ذكاء
                    direct = raw
                blocks, unit = _xlsx_blocks(wb), "ورقة"
            else:
                blocks, unit = _docx_blocks(raw), "جدول"
            kind = "Excel" if ext == "xlsx" else "Word"
            units = [(lambda t=t: _read_text(db, kind, t)) for _, t in blocks]
            n = len(units)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="تعذر فتح الملف — تأكد أنه سليم وغير محمي بكلمة مرور")
    if not 0 < n <= P.MAX_PAGES:
        raise HTTPException(status_code=400, detail="لم يُعثر في الملف على جدول" if not n else f"الحد الأقصى {P.MAX_PAGES} صفحة/ورقة")
    r = await db.schedule_pdf_jobs.insert_one({"faculty_id": faculty_id, "filename": name, "status": "running", "smart": True, "progress": {"done": 0, "total": n},
                                               "created_by": current_user["id"], "created_at": datetime.now(timezone.utc).timestamp()})

    async def after(xlsx: bytes) -> dict:
        from openpyxl import load_workbook
        try:
            made = await U._make_batch(db, current_user, faculty_id, sem, load_workbook(io.BytesIO(xlsx), data_only=True), name, {"source": "smart_pdf", **({"mode": "sync"} if mode == "sync" else {})})  # المصدر: أي ملف عبر البناء الذكي
            return await _resolve(db, current_user, made["id"], department_id)
        except HTTPException as e:
            logging.warning(f"[schedule smart] {name}: {e.detail}")
            return {"status": "failed", "errors": [str(e.detail)]}

    async def run_direct():
        upd = await after(direct)
        await db.schedule_pdf_jobs.update_one({"_id": r.inserted_id}, {"$set": {"status": "done", "errors": [], **upd}})

    U._spawn(run_direct() if direct else P._run(db, r.inserted_id, raw, after, units, unit))
    return {"job_id": str(r.inserted_id), "pages": n, "unit": unit}


@router.get("/schedule-upload/smart/{batch_id}")
async def smart_get(batch_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    return _view(b, await U._analyze(db, b))


class RowsIn(BaseModel):
    rows: list
    teacher_id: str = ""
    room_id: str = ""
    skip: bool = False
    free: Optional[bool] = None  # True = خانة حرة للتصدير فقط | False = تجاهلها كلياً
    reset: bool = False  # إعادة الخانات إلى قائمة القرارات


@router.post("/schedule-upload/smart/{batch_id}/rows")
async def smart_rows(batch_id: str, data: RowsIn, current_user: dict = Depends(get_current_user)):
    """قرار لمجموعة خانات معاً: إسناد مدرس لخانات بلا مدرس في الملف، أو تركها بلا بناء"""
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    U._draft(b)
    idx = [int(i) for i in data.rows if isinstance(i, int) and 0 <= i < len(b["rows"])]
    t = await db.teachers.find_one({"_id": ObjectId(data.teacher_id)}, {"full_name": 1}) if ObjectId.is_valid(data.teacher_id) else None
    rm = await db.rooms.find_one({"_id": ObjectId(data.room_id)}, {"_id": 1}) if ObjectId.is_valid(data.room_id) else None
    if idx and data.reset:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {**{f"rows.{i}.skip": False for i in idx}, **{f"rows.{i}.free": False for i in idx}}})
        return {"message": "تم"}
    if idx and data.free is not None:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {**{f"rows.{i}.skip": True for i in idx}, **{f"rows.{i}.free": data.free for i in idx}}})
        return {"message": "تم"}
    if not idx or not (data.skip or t or rm):
        raise HTTPException(status_code=400, detail="اختر مدرساً أو قاعة، أو اترك الخانات")
    upd = {f"rows.{i}.skip": True for i in idx} if data.skip else {
        **({f"rows.{i}.teacher_raw": t["full_name"] for i in idx if not str(b["rows"][i].get("teacher_raw") or "").strip()} if t else {}),
        **({f"rows.{i}.o_room_id": data.room_id for i in idx if not str(b["rows"][i].get("room_raw") or "").strip() and not b["rows"][i].get("o_room_id")} if rm else {})}
    if upd:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": upd})
    return {"message": "تم"}


class CourseIn(BaseModel):
    raw: str
    ctx: str
    action: str  # new | undo | skip
    hours: float = 0


@router.post("/schedule-upload/smart/{batch_id}/course")
async def smart_course(batch_id: str, data: CourseIn, current_user: dict = Depends(get_current_user)):
    """قرار مقرر ليس في الخطة: إضافته كمقرر جديد (يوسم من الاستيراد) / التراجع عن ذلك / ترك خاناته"""
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    U._draft(b)
    key = U._ckey(data.raw)
    if data.action == "skip":
        idx = [r["i"] for r in b["rows"] if U._ckey(r["course_raw"]) == key and f"{b['sheets'][r['sheet']].get('department_id')}:{b['sheets'][r['sheet']].get('level')}" == data.ctx]
        if idx:
            await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {f"rows.{i}.skip": True for i in idx}})
        return {"message": f"تُركت {len(idx)} خانة"}
    if data.action not in ("new", "undo") or not key or not 0 <= data.hours <= 30:
        raise HTTPException(status_code=400, detail="بيانات غير صالحة")
    from .curriculum import _has_manage
    if data.action == "new" and not _has_manage(current_user):
        raise HTTPException(status_code=403, detail="إضافة مقرر جديد يلزمها صلاحية إدارة الخطة الدراسية أو المقررات")
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$pull": {"new_courses": {"key": key, "ctx": data.ctx}}})
    if data.action == "new":
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$push": {"new_courses": {"key": key, "ctx": data.ctx, "hours": data.hours or None}}})
    return {"message": "تم"}


class ShareIn(BaseModel):
    key: str
    yes: Optional[bool] = None  # None = إعادة السؤال
    primary: Optional[int] = None


@router.post("/schedule-upload/smart/{batch_id}/share")
async def smart_share(batch_id: str, data: ShareIn, current_user: dict = Depends(get_current_user)):
    """قرار خانات متطابقة لشعب/مستويات مختلفة: محاضرة مشتركة (وأي خانة أساسها) أم تعارض"""
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    U._draft(b)
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$pull": {"shares": {"key": data.key}}})
    if data.yes is not None:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$push": {"shares": {"key": data.key, "yes": data.yes, "primary": data.primary}}})
    return {"message": "تم"}


class GroupsIn(BaseModel):
    raw: str
    ctx: str
    on: bool = True


@router.post("/schedule-upload/smart/{batch_id}/groups")
async def smart_groups(batch_id: str, data: GroupsIn, current_user: dict = Depends(get_current_user)):
    """قرار: إنشاء مجموعات المقرر الواردة في الملف (فارغة) عند البناء"""
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    U._draft(b)
    k = {"key": U._ckey(data.raw), "ctx": data.ctx}
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$pull": {"mkgroups": k}})
    if data.on:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$push": {"mkgroups": k}})
    return {"message": "تم"}


class ModeIn(BaseModel):
    mode: str = ""  # sync = طابق الملف (يمسح ما ليس فيه) | add = أضف فقط | "" = إعادة السؤال
    key: str = ""  # قرار محاضرة مشتركة مع شعبة خارج الملف
    choice: Optional[str] = None  # all | detach | keep


@router.post("/schedule-upload/smart/{batch_id}/mode")
async def smart_mode(batch_id: str, data: ModeIn, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    U._draft(b)
    if data.key:
        if data.choice not in (None, "all", "detach", "keep"):
            raise HTTPException(status_code=400, detail="خيار غير صالح")
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$pull": {"xshares": {"key": data.key}}})
        if data.choice:
            await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$push": {"xshares": {"key": data.key, "choice": data.choice}}})
    else:
        if data.mode not in ("", "sync", "add"):
            raise HTTPException(status_code=400, detail="خيار غير صالح")
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"mode": data.mode}})
    return {"message": "تم"}


class BuildIn(BaseModel):
    skip_pending: bool = False
    confirm_remove: bool = False


@router.post("/schedule-upload/smart/{batch_id}/build")
async def smart_build(batch_id: str, data: BuildIn, current_user: dict = Depends(get_current_user)):
    """الزر الواحد: يولّد المقررات الناقصة من الخطة ثم يكتب الخانات الجاهزة"""
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    U._draft(b)
    an = await U._analyze(db, b)
    acked = {c["key"] for c in an["cases"] if c["acked"]}
    if (not an["mode"] and an["extra"]) or any(x["choice"] is None for x in an["xshares"]):
        raise HTTPException(status_code=409, detail="حدّد أولاً: مطابقة الجدول للملف أم الإضافة فقط، وقرار المحاضرات المشتركة مع شعب خارج الملف")
    if an["removals"] and data.skip_pending:
        raise HTTPException(status_code=409, detail="في وضع التحديث لا يُبنى جزء ويُترك جزء: احسم الخانات المعلّقة أو اتركها واحدة واحدة حتى لا تُمسح خانة دون بديلها")
    if an["removals"] and not data.confirm_remove:
        raise HTTPException(status_code=409, detail=f"هذا التحديث يمسح {len(an['removals'])} خانة قائمة — يلزم تأكيد صريح")
    pre = [r for r in an["rows"] if r["status"] in ("blocked", "warn") and not (r["issues"] in ([GEN], [U.NEW]) and all(k in acked for k in r["cases"]))]
    if pre and not data.skip_pending:  # لا يُولَّد شيء قبل حسم القرارات
        raise HTTPException(status_code=409, detail=f"بقيت {len(pre)} خانة تحتاج قراراً — عالجها أو اختر «ابنِ الجاهز واترك الباقي»")
    made = (await U.generate_missing(batch_id, current_user))["created"] if an["missing"] else 0
    added = await U.create_new_courses(batch_id, current_user) if an["new"] else 0
    if any(g["on"] for g in an["groups"]):
        await U.create_groups(batch_id, current_user)
    b = await U._batch(db, current_user, batch_id)
    an = await U._analyze(db, b)
    left = [r["i"] for r in an["rows"] if r["status"] in ("blocked", "warn")]
    if left and not data.skip_pending:
        raise HTTPException(status_code=409, detail=f"بقيت {len(left)} خانة تحتاج قراراً — عالجها أو اختر «ابنِ الجاهز واترك الباقي»")
    if left:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {**{f"rows.{i}.skip": True for i in left}, "smart.left": len(left)}})
    out = await U.commit_batch(batch_id, data.confirm_remove, current_user)
    return {**out, "generated": made, "left": len(left), "added": added, "message": (f"وُلّد {made} مقرراً من الخطة. " if made else "") + (f"أُضيف {added} مقرراً جديداً من الاستيراد. " if added else "") + out["message"] + (f" — تُركت {len(left)} خانة بلا بناء" if left else "")}

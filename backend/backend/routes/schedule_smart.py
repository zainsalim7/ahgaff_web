"""🧠 البناء الذكي للجدول: PDF ← قراءة ← مطابقة تلقائية (قواعد + ذكاء اصطناعي) ← قرارات المستخدم فقط ← توليد المقررات من الخطة وبناء الجدول"""
import difflib
import io
import json
import logging
import re
import uuid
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
    skip_raw = set()
    for n, (nm, cands) in enumerate(meta):
        m = ai["matches"].get(n) or {}
        hit = next((c for c in cands if c["id"] == m.get("target")), None)
        if nm["kind"] == "course" and n in ai["not_courses"] and not hit:
            skip_raw.add((nm["raw"], nm["ctx"]))
            continue
        if hit and m.get("confidence") == "high":
            await _alias(db, fac, nm["kind"], nm["raw"], nm["ctx"], hit["id"], "ai")
            auto.append({"type": "name", "kind": nm["kind"], "raw": nm["raw"], "ctx": nm["ctx"], "text": f"{KIND[nm['kind']]} «{nm['raw']}»{_lvl(nm)} ← {hit['name']}", "ai": True})
        elif hit or m.get("note"):
            hints[f"{nm['kind']}|{nm['raw']}|{nm['ctx']}"] = {"target": hit["id"] if hit else "", "note": str(m.get("note") or "")[:160]}
    if skip_raw:
        upd, names = {}, set()
        for r in b["rows"]:
            sh = b["sheets"][r["sheet"]]
            if (r["course_raw"], f"{sh.get('department_id')}:{sh.get('level')}") in skip_raw and not r.get("teacher_raw"):
                upd[f"rows.{r['i']}.skip"] = True
                names.add(r["course_raw"])
        if upd:
            await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": upd})
            auto.append({"type": "skip", "text": f"تُخطّيت {len(upd)} خانة ليست مقررات تُدرَّس: " + "، ".join(sorted(names))})
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"smart": {"auto": auto, "hints": hints, "ai_error": ai["error"]}}})
    return {"batch_id": batch_id}


def _lvl(nm: dict) -> str:
    return f" (م{nm['ctx'].split(':')[-1]})" if nm["kind"] == "course" and ":" in nm.get("ctx", "") else ""


def _view(b: dict, an: dict) -> dict:
    sm = b.get("smart") or {}
    rows = [r for r in an["rows"] if r["status"] != "skipped"]
    gen_only = lambda r: r["status"] == "blocked" and r["issues"] == [GEN]  # noqa: E731
    name_issue = lambda x: "غير مطابق" in x or x == GEN  # noqa: E731
    dec = [{"type": "sheet", "index": s["index"], "text": f"ورقة «{s['name']}»: لم يُعرف {'القسم' if not s['department_id'] else 'المستوى'}" + (f" (المكتوب: {s['department_raw']})" if s["department_raw"] and not s["department_id"] else ""),
            "department_id": s["department_id"], "level": s["level"], "section": s["section"]} for s in an["sheets"] if not s["error"] and s["rows"] and (not s["department_id"] or not s["level"])]
    for nm in an["names"]:
        h = sm.get("hints", {}).get(f"{nm['kind']}|{nm['raw']}|{nm['ctx']}") or {}
        dec.append({"type": "name", "kind": nm["kind"], "raw": nm["raw"], "ctx": nm["ctx"], "count": nm["count"], "text": f"{KIND[nm['kind']]} «{nm['raw']}»{_lvl(nm)} غير موجود بهذا الاسم ({nm['count']} خانة)",
                    "suggest": h.get("target") or (nm["suggestion"] or {}).get("id") or "", "note": h.get("note", ""),
                    "candidates": nm["candidates"] if nm["kind"] == "course" else an["options"]["teachers" if nm["kind"] == "teacher" else "rooms"]})
    dec += [{"type": "case", "key": c["key"], "text": c["text"], "count": c["rows"]} for c in an["cases"] if not c["acked"]]
    dec += [{"type": "conflict", "i": c["i"], "text": f"{c['label']} — {c['course']}: " + "؛ ".join(c["messages"]), "rooms": c["rooms"], "cells": c["cells"]} for c in an["conflicts"]]
    cf = {c["i"] for c in an["conflicts"]}
    nt = {}
    for r in rows:
        rest = [x for x in r["issues"] if not name_issue(x) and "تعارض" not in x]
        if r["status"] != "blocked" or not rest or r["i"] in cf:
            continue
        if rest == ["الخانة بلا مدرس"]:
            nt.setdefault((r["sheet"], r["course"]), {"type": "noteacher", "rows": [], "where": r["label"].rsplit(" — ", 1)[0], "course": r["course"]})["rows"].append(r["i"])
        else:
            dec.append({"type": "row", "i": r["i"], "text": f"{r['label']} — {r['course']}: " + "؛ ".join(rest)})
    dec += [{**g, "text": f"«{g['course']}» — {g['where']}: {len(g['rows'])} خانة لم يُكتب لها مدرس في الملف", "candidates": an["options"]["teachers"]} for g in nt.values()]
    ready = sum(1 for r in rows if r["status"] == "ok" or gen_only(r))
    return {"id": str(b["_id"]), "filename": b.get("filename", ""), "status": b.get("status"), "semester_name": an["semester_name"], "progress": b.get("progress"), "results": b.get("results"),
            "counts": {"total": len(rows), "ready": ready, "exists": an["counts"]["exists"], "skipped": an["counts"]["skipped"], "to_generate": len(an["missing"]), "pending": len(rows) - ready - an["counts"]["exists"]},
            "generate": [f"{m['name']} — {m['where']}" for m in an["missing"]], "auto": sm.get("auto", []), "ai_error": sm.get("ai_error", ""), "read_notes": b.get("parse_errors") or [],
            "decisions": dec, "options": an["options"], "sheets": an["sheets"],
            "pending_rows": [{"i": r["i"], "text": f"{r['label']} — {r['course']}: " + "؛ ".join(r["issues"])} for r in rows if r["status"] in ("blocked", "warn") and not gen_only(r)][:60]}


@router.post("/schedule-upload/smart")
async def smart_start(faculty_id: str = Form(...), department_id: str = Form(""), file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    """PDF ← قراءة ومطابقة في الخلفية ← دفعة جاهزة للقرارات"""
    U._can(current_user)
    db = get_db()
    if not await U._allowed_deps(db, current_user, faculty_id):
        raise HTTPException(status_code=403, detail="الكلية خارج نطاق صلاحياتك")
    sem = _ss.current()
    if not sem:
        raise HTTPException(status_code=400, detail="لا يوجد فصل نشط")
    raw = await file.read()
    import pymupdf
    try:
        n = len(pymupdf.open(stream=raw, filetype="pdf"))
    except Exception:
        raise HTTPException(status_code=400, detail="تعذر فتح الملف — تأكد أنه PDF سليم")
    if len(raw) > P.MAX_MB * 1024 * 1024 or not 0 < n <= P.MAX_PAGES:
        raise HTTPException(status_code=400, detail=f"الحد الأقصى {P.MAX_PAGES} صفحة و{P.MAX_MB} ميجابايت")
    name = file.filename or "schedule.pdf"
    r = await db.schedule_pdf_jobs.insert_one({"faculty_id": faculty_id, "filename": name, "status": "running", "smart": True, "progress": {"done": 0, "total": n},
                                               "created_by": current_user["id"], "created_at": datetime.now(timezone.utc).timestamp()})

    async def after(xlsx: bytes) -> dict:
        from openpyxl import load_workbook
        try:
            made = await U._make_batch(db, current_user, faculty_id, sem, load_workbook(io.BytesIO(xlsx), data_only=True), name, {"source": "smart_pdf"})
            return await _resolve(db, current_user, made["id"], department_id)
        except HTTPException as e:
            return {"status": "failed", "errors": [str(e.detail)]}

    U._spawn(P._run(db, r.inserted_id, raw, after))
    return {"job_id": str(r.inserted_id), "pages": n}


@router.get("/schedule-upload/smart/{batch_id}")
async def smart_get(batch_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    return _view(b, await U._analyze(db, b))


class RowsIn(BaseModel):
    rows: list
    teacher_id: str = ""
    skip: bool = False


@router.post("/schedule-upload/smart/{batch_id}/rows")
async def smart_rows(batch_id: str, data: RowsIn, current_user: dict = Depends(get_current_user)):
    """قرار لمجموعة خانات معاً: إسناد مدرس لخانات بلا مدرس في الملف، أو تركها بلا بناء"""
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    U._draft(b)
    idx = [int(i) for i in data.rows if isinstance(i, int) and 0 <= i < len(b["rows"])]
    t = await db.teachers.find_one({"_id": ObjectId(data.teacher_id)}, {"full_name": 1}) if ObjectId.is_valid(data.teacher_id) else None
    if not idx or not (data.skip or t):
        raise HTTPException(status_code=400, detail="اختر مدرساً أو اترك الخانات")
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {f"rows.{i}.skip": True for i in idx} if data.skip else {f"rows.{i}.teacher_raw": t["full_name"] for i in idx}})
    return {"message": "تم"}


class BuildIn(BaseModel):
    skip_pending: bool = False


@router.post("/schedule-upload/smart/{batch_id}/build")
async def smart_build(batch_id: str, data: BuildIn, current_user: dict = Depends(get_current_user)):
    """الزر الواحد: يولّد المقررات الناقصة من الخطة ثم يكتب الخانات الجاهزة"""
    db = get_db()
    b = await U._batch(db, current_user, batch_id)
    U._draft(b)
    an = await U._analyze(db, b)
    pre = [r for r in an["rows"] if r["status"] in ("blocked", "warn") and r["issues"] != [GEN]]
    if pre and not data.skip_pending:  # لا يُولَّد شيء قبل حسم القرارات
        raise HTTPException(status_code=409, detail=f"بقيت {len(pre)} خانة تحتاج قراراً — عالجها أو اختر «ابنِ الجاهز واترك الباقي»")
    made = (await U.generate_missing(batch_id, current_user))["created"] if an["missing"] else 0
    b = await U._batch(db, current_user, batch_id)
    an = await U._analyze(db, b)
    left = [r["i"] for r in an["rows"] if r["status"] in ("blocked", "warn")]
    if left and not data.skip_pending:
        raise HTTPException(status_code=409, detail=f"بقيت {len(left)} خانة تحتاج قراراً — عالجها أو اختر «ابنِ الجاهز واترك الباقي»")
    if left:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {**{f"rows.{i}.skip": True for i in left}, "smart.left": len(left)}})
    out = await U.commit_batch(batch_id, current_user)
    return {**out, "generated": made, "left": len(left), "message": (f"وُلّد {made} مقرراً من الخطة. " if made else "") + out["message"] + (f" — تُركت {len(left)} خانة بلا بناء" if left else "")}

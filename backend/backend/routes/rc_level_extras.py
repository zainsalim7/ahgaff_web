"""كشف المستوى — إضافات: المقررات المستثناة من النتيجة · النتائج السابقة للمقررات غير المسجّل فيها · تصدير الملخصات المصفّاة"""
import io
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from .deps import get_current_user, get_db, log_activity
from .prep_leave import _user_scope
from .results_center import _course_settings, _level_sheet, _need, _view, prior_total
from services import rc_engine as E

router = APIRouter()


def _key(dep: str, level: int, sem: str) -> str:
    return f"{dep}|{level}|{sem}"


async def _guard(db, u: dict, dep: str, level: int, sem: str, edit: bool = True):
    (_need(u, "rc_approve", "اعتماد الكشوف") if edit else _view(u))
    sc = await _user_scope(db, u)
    if sc is not None and dep not in sc["deps"]:
        raise HTTPException(status_code=403, detail="هذا القسم خارج نطاقك")
    if edit and await db.rc_level_locks.find_one({"_id": _key(dep, level, sem), "locked": True}):
        raise HTTPException(status_code=400, detail="كشوف المستوى مقفلة نهائياً — فك الإقفال أولاً")


def _base(d: dict) -> tuple:
    try:
        return d.get("department_id") or "", int(d.get("level") or 0), d.get("semester_id") or ""
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="مستوى غير صالح")


# ==================== 🚫 المقررات المستثناة من النتيجة ====================
@router.get("/rc/level-excluded")
async def get_excluded(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id, edit=False)
    doc = await db.rc_level_excluded.find_one({"_id": _key(department_id, level, semester_id)}) or {}
    courses = await db.courses.find({"department_id": department_id, "level": level, "semester_id": semester_id}, {"name": 1, "code": 1, "section": 1}).sort("name", 1).to_list(200)
    ex = set(doc.get("course_ids") or [])
    return {"courses": [{"id": str(c["_id"]), "name": c.get("name", ""), "code": c.get("code", ""), "section": c.get("section", ""), "excluded": str(c["_id"]) in ex} for c in courses],
            "by_name": doc.get("by_name", ""), "updated_at": doc["updated_at"].isoformat() if isinstance(doc.get("updated_at"), datetime) else None}


@router.put("/rc/level-excluded")
async def put_excluded(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    dep, level, sem = _base(data)
    await _guard(db, current_user, dep, level, sem)
    valid = {str(c["_id"]) async for c in db.courses.find({"department_id": dep, "level": level, "semester_id": sem}, {"_id": 1})}
    ids = sorted({x for x in (data.get("course_ids") or []) if x in valid})
    if valid and len(ids) >= len(valid):
        raise HTTPException(status_code=400, detail="لا يمكن استثناء كل مقررات المستوى")
    await db.rc_level_excluded.update_one({"_id": _key(dep, level, sem)}, {"$set": {"course_ids": ids, "department_id": dep, "level": level, "semester_id": sem,
                                          "by_name": current_user.get("full_name") or current_user.get("username", ""), "updated_at": datetime.now(timezone.utc)}}, upsert=True)
    await log_activity(current_user, "rc_level_excluded", "rc_level_excluded", _key(dep, level, sem), f"م{level}", {"count": len(ids)})
    return {"course_ids": ids, "message": f"المقررات المستثناة من النتيجة: {len(ids)}" if ids else "لا توجد مقررات مستثناة"}


# ==================== 📜 النتائج السابقة (مقرر نجح فيه سابقاً وغير مسجّل فيه الآن) ====================
async def _ctx(db, u, dep, level, sem):
    d = await _level_sheet(db, u, dep, level, sem, "first")
    studs = {r["student_db_id"]: r for r in d["rows"]}
    return d, studs


async def _check(db, course_id: str, cw, ex):
    c = await db.courses.find_one({"_id": ObjectId(course_id)}) if ObjectId.is_valid(course_id) else None
    if not c:
        raise HTTPException(status_code=404, detail="المقرر غير موجود")
    cfg = await _course_settings(db, c)
    cw_v, e1 = E.parse_mark(cw, cfg["coursework_max"], False)
    ex_v, e2 = E.parse_mark(ex, 100 - cfg["coursework_max"], False)
    if e1 or e2 or cw_v is None or ex_v is None:
        return None, f"السعي (0–{cfg['coursework_max']:g}) والامتحان (0–{100 - cfg['coursework_max']:g}) مطلوبان"
    if cw_v + ex_v < cfg["pass_mark"]:
        return None, f"المجموع {E.fmt(cw_v + ex_v)} أقل من درجة النجاح {cfg['pass_mark']:g}"
    return (cw_v, ex_v), None


@router.get("/rc/prior-results")
async def list_prior(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id, edit=False)
    out = []
    async for p in db.rc_prior_results.find({"department_id": department_id, "level": level, "semester_id": semester_id}):
        out.append({"id": str(p["_id"]), "course_id": p["course_id"], "student_db_id": p["student_db_id"], "coursework": p.get("coursework"), "exam": p.get("exam"),
                    "total": prior_total(p), "note": p.get("note", ""), "by_name": p.get("by_name", "")})
    return {"items": out}


async def _upsert(db, u, dep, level, sem, sid, cid, vals, note):
    await db.rc_prior_results.update_one({"department_id": dep, "level": level, "semester_id": sem, "course_id": cid, "student_db_id": sid},
                                         {"$set": {"coursework": vals[0], "exam": vals[1], "note": (note or "").strip()[:120],
                                                   "by_name": u.get("full_name") or u.get("username", ""), "updated_at": datetime.now(timezone.utc)}}, upsert=True)


@router.put("/rc/prior-results")
async def put_prior(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    dep, level, sem = _base(data)
    await _guard(db, current_user, dep, level, sem)
    sid, cid = data.get("student_db_id") or "", data.get("course_id") or ""
    d, studs = await _ctx(db, current_user, dep, level, sem)
    if sid not in studs:
        raise HTTPException(status_code=400, detail="الطالب ليس من طلاب هذا المستوى")
    i = next((k for k, c in enumerate(d["courses"]) if c["id"] == cid), None)
    if i is None:
        raise HTTPException(status_code=400, detail="المقرر ليس ضمن كشف المستوى (أو مستثنى)")
    cell = studs[sid]["cells"][i]
    if cell and not cell.get("prior"):
        raise HTTPException(status_code=400, detail="الطالب مسجّل في هذا المقرر هذا الفصل — النتيجة السابقة للمقرر غير المسجّل فيه فقط")
    vals, err = await _check(db, cid, data.get("coursework"), data.get("exam"))
    if err:
        raise HTTPException(status_code=400, detail=err)
    await _upsert(db, current_user, dep, level, sem, sid, cid, vals, data.get("note"))
    await log_activity(current_user, "rc_prior_result", "rc_prior_results", sid, f"م{level}", {"course_id": cid, "total": vals[0] + vals[1]})
    return {"message": f"حُفظت النتيجة السابقة: {E.fmt(vals[0] + vals[1])}"}


@router.delete("/rc/prior-results")
async def del_prior(department_id: str, level: int, semester_id: str, course_id: str, student_db_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id)
    r = await db.rc_prior_results.delete_one({"department_id": department_id, "level": level, "semester_id": semester_id, "course_id": course_id, "student_db_id": student_db_id})
    if not r.deleted_count:
        raise HTTPException(status_code=404, detail="لا توجد نتيجة سابقة")
    await log_activity(current_user, "rc_prior_result_delete", "rc_prior_results", student_db_id, f"م{level}", {"course_id": course_id})
    return {"message": "حُذفت النتيجة السابقة"}


@router.post("/rc/prior-results/import")
async def import_prior(file: UploadFile = File(...), department_id: str = Form(...), level: int = Form(...), semester_id: str = Form(...),
                       commit: str = Form("false"), current_user: dict = Depends(get_current_user)):
    """Excel: رقم القيد | رمز المقرر أو اسمه | السعي | الامتحان | ملاحظة (الفصل السابق)"""
    from .student_results import _rows, _text
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id)
    d, studs = await _ctx(db, current_user, department_id, level, semester_id)
    by_reg = {r["reg_no"]: r for r in studs.values()}
    cdocs = {str(c["_id"]): c async for c in db.courses.find({"_id": {"$in": [ObjectId(c["id"]) for c in d["courses"]]}}, {"code": 1, "name": 1})}
    find = {}
    for i, c in enumerate(d["courses"]):
        for k in (cdocs.get(c["id"], {}).get("code"), c["name"]):
            if k:
                find.setdefault(str(k).strip(), i)
    try:
        rows = _rows(await file.read(), file.filename)
    except Exception:
        raise HTTPException(status_code=400, detail="تعذّرت قراءة الملف — استخدم Excel (xlsx/xls) أو CSV")
    out, seen = [], set()
    for x in rows:
        x = list(x) + [None] * 5
        reg, cname = _text(x[0]), _text(x[1])
        if not reg or not any(ch.isdigit() for ch in reg):
            continue
        st, i = by_reg.get(reg), find.get(cname)
        it = {"reg_no": reg, "name": (st or {}).get("name", ""), "course": cname, "coursework": _text(x[2]), "exam": _text(x[3]), "note": _text(x[4])}
        if not st:
            it.update(status="rejected", reason="ليس من طلاب هذا المستوى")
        elif i is None:
            it.update(status="rejected", reason="المقرر غير موجود في كشف المستوى (أو مستثنى)")
        elif st["cells"][i] and not st["cells"][i].get("prior"):
            it.update(status="rejected", reason="مسجّل في المقرر هذا الفصل")
        elif (reg, i) in seen:
            it.update(status="rejected", reason="مكرر في الملف")
        else:
            vals, err = await _check(db, d["courses"][i]["id"], x[2], x[3])
            if err:
                it.update(status="rejected", reason=err)
            else:
                seen.add((reg, i))
                it.update(status="ok", course=d["courses"][i]["name"], total=E.fmt(vals[0] + vals[1]), _v=(st["student_db_id"], d["courses"][i]["id"], vals))
        out.append(it)
    counts = {k: sum(1 for i in out if i["status"] == k) for k in ("ok", "rejected")}
    if commit.lower() == "true":
        for it in out:
            if it["status"] == "ok":
                sid, cid, vals = it["_v"]
                await _upsert(db, current_user, department_id, level, semester_id, sid, cid, vals, it["note"])
        await log_activity(current_user, "rc_prior_results_import", "rc_prior_results", department_id, f"م{level}", counts)
    for it in out:
        it.pop("_v", None)
    if commit.lower() != "true":
        return {"preview": True, "rows": out, "counts": counts}
    return {"counts": counts, "rows": out, "message": f"حُفظت {counts['ok']} نتيجة سابقة"}


@router.get("/rc/prior-results/template")
async def prior_template(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    from .results_center import _xlsx
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id, edit=False)
    d, studs = await _ctx(db, current_user, department_id, level, semester_id)
    body = [[r["reg_no"], r["name"], c["name"], "", "", ""] for r in sorted(studs.values(), key=lambda x: x["name"])
            for i, c in enumerate(d["courses"]) if r["cells"][i] is None]
    return _xlsx("النتائج السابقة — المقررات غير المسجّل فيها", ["رقم القيد", "المقرر", "السعي", "الامتحان", "ملاحظة (الفصل السابق)", "الاسم (للمرجع فقط)"],
                 [[b[0], b[2], b[3], b[4], b[5], b[1]] for b in body], "rc_prior_results.xlsx")


# ==================== 📊 تصدير الملخصات المصفّاة ====================
def _filtered(rows: list, statuses: str, max_need: str, q: str) -> list:
    sel = [x for x in (statuses or "").split(",") if x]
    try:
        mx = float(max_need) if max_need else None
    except ValueError:
        mx = None
    return [r for r in rows if (not sel or r["status"] in sel) and (mx is None or (r["need_count"] > 0 and r["total_need"] <= mx))
            and (not q or q in r["name"] or q in str(r["reg_no"]))]


@router.get("/rc/summaries/export")
async def summaries_export(department_id: str, level: int, semester_id: str, fmt: str = "xlsx", statuses: str = "", max_need: str = "", q: str = "",
                           current_user: dict = Depends(get_current_user)):
    from .rc_summaries import STATUS_AR, _public, _students
    _view(current_user)
    db = get_db()
    _, rows = await _students(db, current_user, department_id, level, semester_id)
    rows = _filtered([_public(p) for p in rows], statuses, max_need, q)
    dep = await db.departments.find_one({"_id": ObjectId(department_id)}, {"name": 1}) if ObjectId.is_valid(department_id) else None
    sem = await db.semesters.find_one({"_id": ObjectId(semester_id)}, {"name": 1}) if ObjectId.is_valid(semester_id) else None
    scope = "، ".join(STATUS_AR.get(x, x) for x in statuses.split(",") if x) or "كل الطلاب"
    sub = " · ".join(x for x in [(dep or {}).get("name", ""), f"المستوى {level}", (sem or {}).get("name", ""), f"النطاق: {scope}",
                                 f"ينقصه ≤ {max_need}" if max_need else "", f"بحث: {q}" if q else "", f"العدد: {len(rows)}"] if x)

    def need_txt(r):
        return " · ".join(f'{c["name"]}: ' + (f'ينقصه {E.fmt(c["need"]["amount"])} ({c["need"]["field_ar"]})' if c["need"] else f'غياب {c.get("att_pct") or "—"}%')
                          for c in r["courses"] if c["need"] or c["status"] in ("repeat", "dismiss"))
    head = ["#", "الاسم", "رقم القيد", "الحالة", "ما ينقصه لكل مقرر", "مجموع النقص"]
    body = [[i + 1, r["name"], r["reg_no"], r["status_ar"], need_txt(r), E.fmt(r["total_need"]) if r["need_count"] else "—"] for i, r in enumerate(rows)]
    if fmt == "pdf":
        return StreamingResponse(_pdf("الملخصات", sub, head, body), media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=rc_summaries.pdf"})
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "الملخصات"
    ws.sheet_view.rightToLeft = True
    ws.append([sub])
    ws.append(head)
    for b in body:
        ws.append(b)
    for c in ws[2]:
        c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="E2E8F0")
    for col, w in zip("ABCDEF", (5, 32, 14, 14, 70, 12)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=3):
        row[4].alignment = Alignment(wrap_text=True, vertical="top")
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=rc_summaries.xlsx"})


def _pdf(title: str, sub: str, head: list, body: list) -> io.BytesIO:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from services.pdf_pages import _ar, _fonts
    _fonts()
    cs = ParagraphStyle("c", fontName="Amiri-Bold", fontSize=8.5, leading=11, alignment=2)
    widths = [w * cm for w in (2, 11, 3, 2.6, 6.5, 0.9)]
    grid = [[_ar(h) for h in head][::-1]] + [[Paragraph(_ar(str(v)), cs) if j == 4 else _ar(str(v)) for j, v in enumerate(b)][::-1] for b in body]
    t = Table(grid, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFAFA")])]))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=cm, rightMargin=cm, topMargin=1.2 * cm, bottomMargin=cm, title=title)
    doc.build([Paragraph(_ar(sub), ParagraphStyle("s", fontName="Amiri-Bold", fontSize=10.5, leading=15, alignment=2)),
               Paragraph(_ar(title), ParagraphStyle("t", fontName="Amiri-Bold", fontSize=17, leading=24, alignment=1)), Spacer(1, 6), t])
    buf.seek(0)
    return buf

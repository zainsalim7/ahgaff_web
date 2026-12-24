"""📝 كشف رصد المستوى: كل مقررات القسم/المستوى في صفحة واحدة (سعي · أول · ثانٍ · تصفية · مجموع) — يقرأ ويكتب نفس درجات كشف المقرر"""
import io
import re
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from .deps import get_current_user, get_db, has_permission, log_activity
from .results_center import FIELD_PERM, _allowed, _collect, _need, _save, _view, stage_block, zero_second_ok
from services import rc_engine as E

router = APIRouter()
ORDER = ("coursework", "first_exam", "second_exam", "exceptional_exam")
SUB_AR = {"coursework": "سعي", "first_exam": "دور أول", "second_exam": "دور ثان", "exceptional_exam": "دور تصفية"}


def _norm(s: str) -> str:
    s = re.sub(r"[إأآا]", "ا", str(s or "")).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"[^\w]|_", "", s)


def _v(x):
    return E.fmt(x) if isinstance(x, (int, float)) else (x or None)


def _cell(row: dict, sheet: dict, marked: frozenset = frozenset()) -> dict:
    locked = sheet["sheet"]["coursework_locked"]
    z2 = bool(sheet["settings"].get("blank_as_zero")) and row["student_db_id"] in marked and zero_second_ok(row, sheet["settings"], sheet["sheet"])
    c = _cell0(row, sheet, locked)
    if z2 and not stage_block("second_exam", sheet["sheet"]):
        c["blocks"]["second_exam"] = None
    return {**c, "z2": z2}


def _cell0(row: dict, sheet: dict, locked: bool) -> dict:
    return {"course_id": sheet["course"]["id"], **{f: row.get(f) for f in ORDER}, "final": row.get("final"), "result": row.get("result"),
            "letter": row.get("letter"), "stage_label": row.get("stage_label"), "eligibility": row.get("eligibility"), "reasons": row.get("reasons") or [],
            "att": (row.get("att") or {}).get("outcome_ar"), "blocks": {f: stage_block(f, sheet["sheet"]) or _allowed(f, row, locked) for f in ORDER},
            "hard": {f: bool(stage_block(f, sheet["sheet"]) or (f == "coursework" and locked)) for f in ORDER},
            "in": {"first": bool(row.get("eligible")), "second": bool(row.get("in_second")), "exc": bool(row.get("in_exc"))},
            "t": {"first": row.get("total1"), "second": row.get("final2"), "exc": row.get("final3")},
            "_sim": {"att": {"status": (row.get("att") or {}).get("status"), "outcome": (row.get("att") or {}).get("outcome"),
                         "eligibility_override": row.get("att_override")}, "dec": row.get("decisions") or {}, "locked": locked}}


async def _grid(db, user: dict, department_id: str, level: int, semester_id: str) -> dict:
    _, sheets = await _collect(db, user, department_id, level, semester_id, with_excluded=True)
    groups: dict = {}
    for s in sheets:
        g = groups.setdefault(_norm(s["course"]["name"]), {"key": _norm(s["course"]["name"]), "name": s["course"]["name"].strip(), "code": s["course"]["code"],
                                                          "course_ids": [], "sections": [], "locked": True, "max": {f: E.field_max(f, s["settings"]) for f in ORDER},
                                                          "_cfg": s["settings"]})
        g["course_ids"].append(s["course"]["id"])
        g["locked"] = g["locked"] and s["sheet"]["coursework_locked"]
        g.setdefault("stages", {"first": True, "second": True, "exc": True})
        g["stages"] = {k: g["stages"][k] and s["sheet"]["stages"][k] for k in g["stages"]}
    students: dict = {}
    marked = frozenset(r["student_db_id"] for s in sheets for r in s["rows"] if r.get("first_exam") is not None)
    from .results_center import dup_skips
    skips = dup_skips(sheets)
    for i, s in enumerate(sheets):
        k = _norm(s["course"]["name"])
        for r in s["rows"]:
            if (i, r["student_db_id"]) in skips:
                continue
            guest = r.get("st_department_id") != department_id or str(r.get("st_level") or "") != str(level)
            st = students.setdefault(r["student_db_id"], {"student_db_id": r["student_db_id"], "name": r["name"], "reg_no": r["reg_no"], "section": r["section"] or "",
                                                          "guest": guest, "repeat": bool(r.get("repeat")), "home_dep_id": r.get("st_department_id") or "", "home_level": r.get("st_level"), "cells": {}})
            st["cells"][k] = _cell(r, s, marked)
            if r["section"] and r["section"] not in groups[k]["sections"]:
                groups[k]["sections"].append(r["section"])
    rows = sorted(students.values(), key=lambda x: x["name"])
    dep_ids = [ObjectId(x["home_dep_id"]) for x in rows if x["guest"] and ObjectId.is_valid(x["home_dep_id"])]
    names = {str(x["_id"]): x.get("name", "") async for x in db.departments.find({"_id": {"$in": dep_ids}}, {"name": 1})} if dep_ids else {}
    for x in rows:
        x["home"] = f"{names.get(x.pop('home_dep_id'), '') or 'قسم آخر'} · م{x.pop('home_level') or '؟'}" if x["guest"] else ""
        if not x["guest"]:
            x.pop("home_dep_id", None); x.pop("home_level", None)
    from .results_center import excluded_ids
    ex = await excluded_ids(db, department_id, level, semester_id)
    for g in groups.values():
        g["excluded"] = bool(set(g["course_ids"]) & ex)
    return {"courses": list(groups.values()), "rows": rows, "sections": sorted({r["section"] for r in rows if r["section"]})}


async def _priors(db, department_id: str, level: int, semester_id: str, courses: list) -> dict:
    """{(الطالب, مفتاح المقرر): النتيجة السابقة}"""
    key = {cid: c["key"] for c in courses for cid in c["course_ids"]}
    return {(p["student_db_id"], key[p["course_id"]]): p
            async for p in db.rc_prior_results.find({"department_id": department_id, "level": level, "semester_id": semester_id, "empty": {"$ne": True}}) if p["course_id"] in key}


async def _can_prior(db, user: dict, dep: str, level: int, sem: str) -> bool:
    from .rc_level_extras import _guard
    try:
        await _guard(db, user, dep, level, sem)
        return True
    except HTTPException:
        return False


def _prior_filled(priors: dict) -> int:
    from .rc_level_extras import prior_marks
    return sum(1 for p in priors.values() for v in prior_marks(p).values() if v is not None)


def _filter(d: dict, section: str, course_key: str, guests: bool = True) -> dict:
    """مقرر واحد: كل المسجلين فيه · كل المقررات: طلاب القسم والمستوى، والضيوف عند الطلب (في آخر الكشف)"""
    if course_key:
        d["courses"] = [c for c in d["courses"] if c["key"] == course_key]
    keys = {c["key"] for c in d["courses"]}
    rows = [r for r in d["rows"] if (not section or r["section"] == section) and keys & set(r["cells"])]
    if not course_key and not guests:
        rows = [r for r in rows if not r["guest"]]
    d["rows"] = [r for r in rows if not r["guest"]] + [r for r in rows if r["guest"]]
    return d


@router.get("/rc/entry-sheet")
async def entry_sheet(department_id: str, level: int, semester_id: str, section: str = "", course_key: str = "",
                      current_user: dict = Depends(get_current_user)):
    _view(current_user)
    return _filter(await _grid(get_db(), current_user, department_id, level, semester_id), section, course_key)


@router.get("/rc/entry-sheet/r1")
async def entry_sheet_r1(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    """لافتة نسبة الرسوب (إعادة/فصل) لكل طالب — نفس قاعدة كشوف الأدوار، على كل مقرراته في المستوى"""
    _view(current_user)
    from .results_center import _level_sheet
    d = await _level_sheet(get_db(), current_user, department_id, level, semester_id)
    return {"rule": d.get("r1_rule"), "items": {r["student_db_id"]: {k: r["r1"].get(k) for k in ("decision", "label", "pct", "reason")} for r in d["rows"] if (r.get("r1") or {}).get("decision")}}


@router.get("/rc/entry-sheet/course/{course_id}")
async def entry_course_cells(course_id: str, current_user: dict = Depends(get_current_user)):
    """خانات مقرر واحد بعد الحفظ — لتحديث الكشف دون إعادة تحميله كاملاً"""
    from .results_center import _build, _course_scoped, zero_first_ids
    _view(current_user)
    db = get_db()
    course = await _course_scoped(db, current_user, course_id)
    s = await _build(db, course)
    marked = frozenset(await zero_first_ids(db, course, s["settings"]))
    return {"key": _norm(s["course"]["name"]), "cells": {r["student_db_id"]: _cell({**r, "stage_label": r.get("stage_label")}, s, marked) for r in s["rows"]}}


async def _round_export(db, d: dict, rnd: str, fmt: str, department_id: str, level: int, semester_id: str):
    from services import rc_round_export as R
    from services.level_sheet_export import LEVELS
    dep = await db.departments.find_one({"_id": ObjectId(department_id)}, {"name": 1, "faculty_id": 1}) if ObjectId.is_valid(department_id) else None
    fid = str((dep or {}).get("faculty_id") or "")
    fac = await db.faculties.find_one({"_id": ObjectId(fid)}, {"name": 1}) if ObjectId.is_valid(fid) else None
    sem = await db.semesters.find_one({"_id": ObjectId(semester_id)}, {"name": 1, "academic_year": 1}) if ObjectId.is_valid(semester_id) else None
    lv = LEVELS[level] if 0 < level < len(LEVELS) else str(level)
    title = f"كشف درجات {R.ROUNDS[rnd][0]} — المستوى {lv} · {((dep or {}).get('name') or '').strip()}"
    sn, yr = ((sem or {}).get("name") or "").strip(), str((sem or {}).get("academic_year") or "").strip()
    sub = " · ".join(x for x in [((fac or {}).get("name") or "").strip(), sn, "" if yr and yr in sn else yr] if x)
    if fmt not in ("xlsx", "pdf"):
        raise HTTPException(status_code=400, detail="صيغة غير معروفة")
    if fmt == "pdf":
        lh = (fid and await db.letterheads.find_one({"unit_faculty_ids": fid, "is_active": {"$ne": False}})) or await db.letterheads.find_one({"is_default": True}) or {}
        if not lh.get("header_image_base64") and not lh.get("office_name"):
            lh = {**lh, "office_name": ((fac or {}).get("name") or "").strip()}
        return StreamingResponse(R.to_pdf(d, rnd, title, sub, lh), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=rc_{rnd}.pdf"})
    return StreamingResponse(R.to_xlsx(d, rnd, title, sub), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename=rc_{rnd}.xlsx"})


@router.post("/rc/entry-sheet/export")
async def entry_export_selected(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    return await entry_export(str(data.get("department_id") or ""), int(data.get("level") or 0), str(data.get("semester_id") or ""), "", "", False,
                              data.get("round") or "", data.get("fmt") or "xlsx", ",".join(data.get("student_ids") or []), current_user)


@router.get("/rc/entry-sheet/export")
async def entry_export(department_id: str, level: int, semester_id: str, section: str = "", course_key: str = "", guests: bool = False,
                       round: str = "", fmt: str = "xlsx", student_ids: str = "", current_user: dict = Depends(get_current_user)):
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from services.rc_round_export import ROUNDS
    _view(current_user)
    db = get_db()
    d = _filter(await _grid(db, current_user, department_id, level, semester_id), section, course_key, guests)
    if student_ids:  # تصدير المحدد/المفلتر فقط من الصفحة
        ids = set(student_ids.split(","))
        d = {**d, "rows": [r for r in d["rows"] if r["student_db_id"] in ids]}
    priors = await _priors(db, department_id, level, semester_id, d["courses"])
    if round:
        if round not in ROUNDS:
            raise HTTPException(status_code=400, detail="دور غير معروف")
        d = {**d, "rows": [{**r, "name": r["name"] + " (معيد)"} if r.get("repeat") else r for r in d["rows"]]}
        return await _round_export(db, d, round, fmt, department_id, level, semester_id)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "السعي والأدوار"
    ws.sheet_view.rightToLeft = True
    bold, center, fill = Font(bold=True), Alignment(horizontal="center", vertical="center", wrap_text=True), PatternFill("solid", fgColor="FFF2CC")
    for i, h in enumerate(("الرقم", "رقم القيد", "الاسم", "الشعبة"), 1):
        ws.cell(1, i, h)
        ws.merge_cells(start_row=1, start_column=i, end_row=2, end_column=i)
    col = 5
    for c in d["courses"]:
        ws.cell(1, col, c["name"])
        ws.merge_cells(start_row=1, start_column=col, end_row=1, end_column=col + 4)
        for j, h in enumerate([SUB_AR[f] for f in ORDER] + ["مجموع"]):
            ws.cell(2, col + j, h)
        col += 5
    for r in ws.iter_rows(min_row=1, max_row=2):
        for x in r:
            x.font, x.alignment, x.fill = bold, center, fill
    prior_xy: set = set()
    for n, row in enumerate(d["rows"], 1):
        line = [n, row["reg_no"], row["name"] + (" (معيد)" if row.get("repeat") else "") + (f" ({row['home']})" if row["guest"] else ""), row["section"]]
        for c in d["courses"]:
            cell = row["cells"].get(c["key"])
            num = lambda x: float(x) if isinstance(x, (int, float)) and not float(x).is_integer() else (int(x) if isinstance(x, (int, float)) else (x or None))
            pr = None if cell or row["guest"] else priors.get((row["student_db_id"], c["key"]))
            if pr:
                from .rc_level_extras import prior_marks
                from .results_center import prior_total
                pm = prior_marks(pr)
                prior_xy.add((n + 2, 5 + d["courses"].index(c) * 5))
                line += [num(pm[f]) for f in ORDER] + [num(prior_total(pr)) if pr.get("ok") is not False else None]
                continue
            line += [num(cell[f]) for f in ORDER] + [num(cell["final"])] if cell else ["—"] * 5
        ws.append(line)
    palette = ("DDEBF7", "E2EFDA", "FCE4D6", "EDE2F6", "FFF2CC", "D9F2F2", "F8DDE6", "E7E6E6")
    thin, thick, gray = Side(style="thin", color="B4B4B4"), Side(style="medium", color="404040"), PatternFill("solid", fgColor="BFBFBF")
    last = ws.max_row
    green = PatternFill("solid", fgColor="A7F3D0")
    for k in range(len(d["courses"])):
        c0, light, head = 5 + k * 5, PatternFill("solid", fgColor=palette[k % len(palette)]), None
        for rr in range(1, last + 1):
            for cc in range(c0, c0 + 5):
                x = ws.cell(rr, cc)
                x.border = Border(left=thick if cc == c0 + 4 else thin, right=thick if cc == c0 else thin,
                                  top=thick if rr == 1 else thin, bottom=thick if rr in (2, last) else thin)
                x.alignment = center
                x.fill = gray if rr > 2 and x.value == "—" else green if (rr, c0) in prior_xy else light
    for rr in range(1, last + 1):
        for cc in range(1, 5):
            ws.cell(rr, cc).border = Border(left=thin, right=thin, top=thin, bottom=thick if rr in (2, last) else thin)
    ws.column_dimensions["C"].width = 34
    ws.column_dimensions["B"].width = 12
    for i in range(5, col):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 7
    ws.row_dimensions[1].height = 34
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": "attachment; filename=rc_entry_sheet.xlsx"})


def _read_book(content: bytes, filename: str) -> list:
    """يختار ورقة «السعي والأدوار» أو أول ورقة فيها رقم القيد + سعي"""
    sheets = []
    if (filename or "").lower().endswith(".xls"):
        import xlrd
        wb = xlrd.open_workbook(file_contents=content)
        sheets = [(sh.name, [sh.row_values(i) for i in range(sh.nrows)]) for sh in wb.sheets()]
    else:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        sheets = [(ws.title, [list(r) for r in ws.iter_rows(values_only=True, max_col=400)]) for ws in wb.worksheets]
    ok = [(t, rows) for t, rows in sheets if any("القيد" in str(v or "") for r in rows[:15] for v in r) and any("سعي" in str(v or "") for r in rows[:15] for v in r)]
    if not ok:
        raise HTTPException(status_code=400, detail="لم أجد ورقة فيها عمود «رقم القيد» وأعمدة «سعي» — استخدم ملف تصدير كشف الرصد")
    return next((rows for t, rows in ok if "السعي والأدوار" in t), ok[0][1])


def _sub_field(h: str) -> Optional[str]:
    h = str(h or "")
    if "سعي" in h:
        return "coursework"
    if "تصفي" in h or "استثنائ" in h:
        return "exceptional_exam"
    if "ثان" in h or "ثاني" in h:
        return "second_exam"
    if "أول" in h or "اول" in h:
        return "first_exam"
    return None


def _parse(rows: list) -> tuple:
    s = next(i for i, r in enumerate(rows[:15]) if sum("سعي" in str(v or "") for v in r) >= 1)
    sub, top = rows[s], rows[s - 1] if s else []
    reg_col = next((j for j, v in enumerate(sub) if "القيد" in str(v or "")), None)
    if reg_col is None:
        reg_col = next((j for j, v in enumerate(top) if "القيد" in str(v or "")), None)
    if reg_col is None:
        raise HTTPException(status_code=400, detail="لم أجد عمود «رقم القيد»")
    # ترويسة الأدوار قد تكون مقسومة على صفين: «دور» ثم «أول/ثان/تصفية» في الصف التالي
    nxt = rows[s + 1] if s + 1 < len(rows) else []
    split = any(str(v or "").strip() == "دور" for v in sub) and any(_sub_field(v) for v in nxt)
    cols, cur = [], ""
    for j, v in enumerate(sub):
        t = str(top[j] if j < len(top) and top[j] is not None else "").strip()
        if t and not any(w in t for w in ("القيد", "الاسم", "الرقم", "الشعبة")):
            cur = t
        f = _sub_field(f"{v or ''} {nxt[j] if j < len(nxt) and nxt[j] is not None else ''}" if split else v)
        if f and cur:
            cols.append((j, cur, f))
    return s, reg_col, cols


def _col_letter(j: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(j + 1)


def _header_warnings(rows: list, s: int, reg_col: int, cols: list, known: set) -> list:
    """أعمدة فيها درجات ولم تُقرأ (عنوان ناقص) + مقررات ينقصها عمود — تُشرح بدل أن تُتجاهل بصمت"""
    sub, top = rows[s], rows[s - 1] if s else []
    nxt = rows[s + 1] if s + 1 < len(rows) else []
    used, out, cur, seen = {j for j, _, _ in cols}, [], "", {}
    data = [list(r) for r in rows[s + 1:] if reg_col < len(r) and any(ch.isdigit() for ch in str(r[reg_col] or ""))]
    for j in range(len(sub)):
        tp = str(top[j] if j < len(top) and top[j] is not None else "").strip()
        if tp and not any(w in tp for w in ("القيد", "الاسم", "الرقم", "الشعبة")):
            cur = tp
        if not cur or _norm(cur) not in known:
            continue
        if j in used:
            seen.setdefault(cur, set()).add(next(f for jj, _, f in cols if jj == j))
            continue
        head = f"{sub[j] or ''} {nxt[j] if j < len(nxt) and nxt[j] is not None else ''}".strip()
        if j <= reg_col + 1 or any(w in head for w in ("مجموع", "ملاحظ", "تقدير", "نتيج")) or any(w in tp for w in ("ملاحظ",)):
            continue
        n = sum(1 for r in data if j < len(r) and isinstance(r[j], (int, float)) or (j < len(r) and str(r[j] or "").strip().replace(".", "", 1).isdigit()))
        if n:
            out.append({"course": cur, "text": f"العمود {_col_letter(j)} تحت «{cur}» فيه {n} درجة لكن عنوانه «{head or 'فارغ'}» غير مكتمل، فلم يُقرأ. "
                                               f"اكتب في عنوانه «أول» أو «ثان» أو «تصفية» (تحت كلمة «دور») ثم أعد الرفع."})
    for name, fs in seen.items():
        miss = [SUB_AR[f] for f in ("coursework", "first_exam") if f not in fs]
        if miss and not any(w["course"] == name for w in out):
            out.append({"course": name, "text": f"«{name}»: لا يوجد في الملف عمود {' ولا '.join(miss)} — لن تُرصد له."})
    return out


@router.post("/rc/entry-sheet/import")
async def entry_import(file: UploadFile = File(...), department_id: str = Form(...), level: int = Form(...), semester_id: str = Form(...),
                       commit: str = Form("false"), trace_reg: str = Form(""), current_user: dict = Depends(get_current_user)):
    """Excel بنفس شكل التصدير: صف أسماء المقررات + صف (سعي/دور أول/دور ثان/دور تصفية/مجموع) — الخانات الفارغة لا تمسح شيئاً، والمختلفة عن المرصود تُكتب فوقه بعد المعاينة"""
    from .student_results import _text
    db = get_db()
    _view(current_user)
    try:
        rows = _read_book(await file.read(), file.filename)
        s, reg_col, cols = _parse(rows)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="تعذّرت قراءة الملف — استخدم ملف Excel بنفس شكل تصدير كشف الرصد")
    d = await _grid(db, current_user, department_id, level, semester_id)
    by_reg = {r["reg_no"]: r for r in d["rows"]}
    groups = {c["key"]: c for c in d["courses"]}
    unknown_courses = sorted({name for _, name, _ in cols if _norm(name) not in groups})
    all_cols, trace_reg, t_rows = cols, _text(trace_reg), []
    cols = [(j, _norm(name), f) for j, name, f in cols if _norm(name) in groups]
    perms = {f: has_permission(current_user, FIELD_PERM[f]) for f in ORDER}
    can_edit = has_permission(current_user, "rc_edit_marks")
    stats = {"ok": 0, "changed": 0, "unchanged": 0, "rejected": 0, "skipped": 0}
    problems, plan, unknown_regs, diffs, skipped = [], {}, [], [], []
    warnings = _header_warnings(rows, s, reg_col, cols, set(groups))
    from .rc_level_extras import _guard, prior_marks, save_prior_cells
    try:  # النتائج السابقة (غير المسجّلين في المقرر): تحتاج صلاحية الاعتماد وكشفاً غير مقفل
        await _guard(db, current_user, department_id, level, semester_id)
        can_prior = True
    except HTTPException:
        can_prior = False
    priors, prior_plan = await _priors(db, department_id, level, semester_id, d["courses"]), []
    for raw in rows[s + 1:]:
        raw = list(raw)
        reg = _text(raw[reg_col]) if reg_col < len(raw) else ""
        if not reg or not any(ch.isdigit() for ch in reg):
            continue
        st = by_reg.get(reg)
        if trace_reg and reg == trace_reg:
            t_rows.append(raw)
        if not st:
            unknown_regs.append(reg)
            continue
        vals: dict = {}
        for j, key, f in cols:
            v = raw[j] if j < len(raw) else None
            if v is None or str(v).strip() == "":
                continue
            vals.setdefault(key, {})[f] = v
        for key, fv in vals.items():
            cell = st["cells"].get(key)
            if not cell:  # غير مسجّل في المقرر هذا الفصل: تُحفظ درجاته كنتيجة سابقة
                g = groups[key]
                if st["guest"] or g["excluded"] or not can_prior:
                    stats["skipped"] += 1
                    why = ("طالب ضيف من قسم/مستوى آخر — يُرصد له في كشف قسمه" if st["guest"] else "المقرر مستثنى من هذا المستوى" if g["excluded"]
                           else "الطالب غير مسجّل في المقرر هذا الفصل، وحفظها كنتيجة سابقة يحتاج صلاحية الاعتماد وكشفاً غير مقفل")
                    skipped.append({"reg_no": reg, "name": st["name"], "course": g["name"], "field": "", "reason": why})
                    continue
                cur, ch = prior_marks(priors.get((st["student_db_id"], key)) or {}), {}
                for f in ORDER:
                    if f not in fv:
                        continue
                    val, err = E.parse_mark(fv[f], g["max"][f], f != "coursework")
                    if err:
                        problems.append({"reg_no": reg, "name": st["name"], "course": g["name"], "field": E.FIELDS[f], "reason": err})
                        stats["rejected"] += 1
                    elif val is not None and val == cur[f]:
                        stats["unchanged"] += 1
                    elif val is not None:
                        ch[f] = val
                        stats["ok" if cur[f] is None else "changed"] += 1
                        diffs.append({"reg_no": reg, "name": st["name"], "course": g["name"], "field": f"{SUB_AR[f]} (سابق)", "old": cur[f], "new": val})
                if ch:
                    prior_plan.append((st["student_db_id"], key, ch))
                continue
            parsed = {}
            for f in ORDER:
                if f not in fv:
                    continue
                val, err = E.parse_mark(fv[f], groups[key]["max"][f], f != "coursework")
                if err or val is None:
                    if err:
                        problems.append({"reg_no": reg, "name": st["name"], "course": groups[key]["name"], "field": E.FIELDS[f], "reason": err})
                        stats["rejected"] += 1
                    continue
                if val == cell[f]:
                    stats["unchanged"] += 1
                elif not perms[f] or (cell[f] is not None and not can_edit):
                    stats["rejected"] += 1
                    problems.append({"reg_no": reg, "name": st["name"], "course": groups[key]["name"], "field": E.FIELDS[f],
                                     "reason": "لا تملك صلاحية رصد هذا الحقل" if not perms[f] else "تعديل درجة مرصودة يحتاج صلاحية «تعديل الدرجات»"})
                else:
                    parsed[f] = val
            # الأهلية بعد احتساب سعي الملف (يُحفظ السعي أولاً ثم الأدوار، ويتحقق الحفظ مرة أخرى)
            sim = cell["_sim"]
            for f in ORDER:
                if f not in parsed:
                    continue
                val = parsed[f]
                m_before = {k: (parsed[k] if k in parsed and ORDER.index(k) < ORDER.index(f) else cell[k]) for k in ORDER}
                r2 = E.compute(m_before, groups[key]["_cfg"], sim["att"], sim["dec"])
                block = (cell["blocks"][f] if cell["hard"][f] else None) or _allowed(f, {**r2, **m_before}, sim["locked"])
                if block and f == "second_exam" and cell.get("z2") and m_before["first_exam"] is None:
                    block = None  # الدور الأول غير المرصود يُسجَّل صفراً عند الحفظ
                if not block and f == "coursework" and any(cell[k] is not None for k in ORDER[1:]):
                    n = E.compute({**{k: cell[k] for k in ORDER}, "coursework": val}, groups[key]["_cfg"], sim["att"], sim["dec"])
                    if (bool(n["eligible"]), bool(n["in_second"]), bool(n["in_exc"])) != (cell["in"]["first"], cell["in"]["second"], cell["in"]["exc"]):
                        block = "تعديل السعي يغيّر أهلية الطالب وقد رُصدت له درجة دور — احذف درجة الدور أولاً"
                if block and val == 0 and f != "coursework" and cell[f] is None and not cell["hard"][f]:
                    stats["skipped"] += 1  # صفر لطالب لا يدخل هذا الدور = خانة فارغة
                    skipped.append({"reg_no": reg, "name": st["name"], "course": groups[key]["name"], "field": E.FIELDS[f], "reason": f"صفر لطالب لا يدخل هذا الدور ({block}) — عُدّت خانة فارغة"})
                elif block:
                    stats["rejected"] += 1
                    problems.append({"reg_no": reg, "name": st["name"], "course": groups[key]["name"], "field": E.FIELDS[f], "reason": block})
                else:
                    stats["ok" if cell[f] is None else "changed"] += 1
                    diffs.append({"reg_no": reg, "name": st["name"], "course": groups[key]["name"], "field": SUB_AR[f], "old": cell[f], "new": val})
                    plan.setdefault((cell["course_id"], f), []).append({"student_db_id": st["student_db_id"], "value": val})
    diffs.sort(key=lambda x: x["old"] is None)
    summary = {"stats": stats, "problems": problems[:300], "diffs": diffs[:600], "unknown_courses": unknown_courses, "unknown_regs": unknown_regs[:100], "warnings": warnings, "skipped_list": skipped[:300],
               "matched_courses": len({k for _, k, _ in cols}), "unknown_regs_count": len(unknown_regs)}
    if trace_reg:
        summary["trace"] = _trace(trace_reg, t_rows, all_cols, d, groups, priors, diffs, problems, skipped, can_prior)
    if commit.lower() != "true":
        return {"preview": True, **summary}
    from .results_center import _course_scoped
    saved, errors, op = 0, [], str(ObjectId())
    for f in ORDER:
        for (cid, ff), items in plan.items():
            if ff != f:
                continue
            res = await _save(db, current_user, await _course_scoped(db, current_user, cid), f, items, "excel_level", op)
            saved += res["saved"]
            errors += res["errors"]
    for sid, key, ch in prior_plan:
        await save_prior_cells(db, current_user, department_id, level, semester_id, sid, groups[key]["course_ids"], ch, groups[key]["_cfg"])
        saved += len(ch)
    await log_activity(current_user, "rc_entry_sheet_import", "rc_marks", department_id, f"م{level}", {"saved": saved, "errors": len(errors)})
    msg = f"تم حفظ {saved} درجة" + (f" · لم تُحفظ {len(errors)}" if errors else "")
    return {**summary, "saved": saved, "errors": errors[:200], "message": msg}


def _trace(reg: str, t_rows: list, all_cols: list, d: dict, groups: dict, priors: dict, diffs: list, problems: list, skipped: list, can_prior: bool) -> dict:
    """تتبّع طالب في ملف الاستيراد: ماذا قُرئ له في كل مقرر وماذا سيحدث لكل خانة ولماذا — للمعاينة فقط"""
    from .rc_level_extras import prior_marks
    same = [r for r in d["rows"] if r["reg_no"] == reg]
    st = same[-1] if same else None
    out = {"reg_no": reg, "file_rows": len(t_rows), "found": bool(st), "name": (st or {}).get("name", ""), "notes": [], "courses": []}
    if not t_rows:
        out["notes"].append("رقم القيد غير موجود في عمود «رقم القيد» بالملف — تأكد أنه مكتوب كما في النظام (بلا مسافات أو أصفار زائدة) وأن صف الطالب في الورقة المقروءة.")
        return out
    if len(t_rows) > 1:
        out["notes"].append(f"رقم القيد مكرر في الملف {len(t_rows)} مرات — تُقرأ كل الصفوف، والأخير يغلب عند الاختلاف.")
    if not st:
        out["notes"].append("رقم القيد موجود في الملف لكن صاحبه ليس في كشف هذا القسم والمستوى والفصل: غير مسجّل في أي مقرر من مقررات المستوى، أو رقم قيده في النظام مختلف.")
        return out
    if len(same) > 1:
        out["notes"].append("في الكشف أكثر من طالب بهذا الرقم: " + "، ".join(r["name"] for r in same) + f" — تُكتب درجات الملف للأخير ({st['name']}). صحّح رقم القيد المكرر من بيانات الطلاب.")
    if st.get("repeat"):
        out["notes"].append("الطالب معيد — يُرصد له كغيره.")
    if st["guest"]:
        out["notes"].append(f"الطالب ضيف في هذا الكشف ({st.get('home', '')}) — يُرصد له في مقرراته المسجّل فيها فقط.")
    seen: dict = {}
    for raw in t_rows:
        for j, name, f in all_cols:
            v = raw[j] if j < len(raw) else None
            if v is not None and str(v).strip() != "":
                seen.setdefault(_norm(name), {"name": name, "vals": {}})["vals"][f] = v
    hit = lambda lst, g: [x for x in lst if x["reg_no"] == reg and x["course"] == g["name"]]  # noqa: E731
    for key, e in seen.items():
        g = groups.get(key)
        txt = "، ".join(f"{SUB_AR[f]} {e['vals'][f]}" for f in ORDER if f in e["vals"])
        if not g:
            out["courses"].append({"course": e["name"], "file": txt, "state": "مقرر غير معروف", "result": ["اسم المقرر في الملف لا يطابق أي مقرر في هذا المستوى — لن يُحفظ. طابِق الاسم مع اسم المقرر في الكشف."]})
            continue
        cell = st["cells"].get(key)
        res = [f"{x['field']}: يُحفظ ({'فارغة' if x['old'] is None else x['old']} ← {x['new']})" for x in hit(diffs, g)]
        res += [f"{x['field']}: مرفوض — {x['reason']}" for x in hit(problems, g)]
        res += [f"{x['field'] or 'المقرر'}: تم تجاوزه — {x['reason']}" for x in hit(skipped, g)]
        cur = cell or prior_marks(priors.get((st["student_db_id"], key)) or {})
        for f in ORDER:
            if f in e["vals"]:
                val, err = E.parse_mark(e["vals"][f], g["max"][f], f != "coursework")
                if not err and val is None:
                    res.append(f"{SUB_AR[f]}: «{e['vals'][f]}» تُعدّ خانة فارغة")
                elif not err and val == cur.get(f):
                    res.append(f"{SUB_AR[f]}: بلا تغيير — مطابقة للمرصود ({val})")
        state = "مسجّل في المقرر" if cell else ("غير مسجّل — تُحفظ كدرجة لغير مسجّل" if can_prior and not st["guest"] and not g["excluded"] else "غير مسجّل في المقرر")
        out["courses"].append({"course": g["name"] + (" (مستثنى)" if g["excluded"] else ""), "file": txt, "state": state, "result": res or ["لم يُقرأ شيء"]})
    empty = [g["name"] for k, g in groups.items() if k not in seen and st["cells"].get(k)]
    if not seen:
        out["notes"].append("صف الطالب في الملف خالٍ من أي درجة تحت أعمدة (سعي · دور أول · دور ثان · دور تصفية). إن كانت درجاته مكتوبة فهي تحت عمود لم يُعرف — انظر التحذيرات الحمراء أعلى المعاينة.")
    elif empty:
        out["notes"].append("مقررات مسجّل فيها ولا درجة له تحتها في الملف: " + "، ".join(empty))
    return out


# ==================== 🧹 مسح كل درجات المستوى دفعة واحدة (مع تراجع) ====================
WIPE_WORD = "مسح"


def _wipe_guard(user: dict):
    for p, label in (("rc_edit_marks", "تعديل الدرجات"), (FIELD_PERM["coursework"], "رصد السعي"), (FIELD_PERM["first_exam"], "رصد درجات الأدوار")):
        _need(user, p, label)


@router.get("/rc/entry-sheet/wipe")
async def wipe_info(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    _view(current_user)
    d = await _grid(db, current_user, department_id, level, semester_id)
    filled = sum(1 for r in d["rows"] for c in r["cells"].values() for f in ORDER if c[f] is not None)
    if await _can_prior(db, current_user, department_id, level, semester_id):
        filled += _prior_filled(await _priors(db, department_id, level, semester_id, d["courses"]))
    last = await db.rc_level_wipes.find_one({"key": f"{department_id}|{level}|{semester_id}"}, sort=[("at", -1)])
    return {"filled": filled, "courses": len(d["courses"]), "students": len(d["rows"]), "word": WIPE_WORD,
            "can": all(has_permission(current_user, p) for p in ("rc_edit_marks", FIELD_PERM["coursework"], FIELD_PERM["first_exam"])),
            "last": {"id": str(last["_id"]), "cleared": last["cleared"], "by_name": last.get("by_name", ""), "at": last["at"].isoformat() if hasattr(last["at"], "isoformat") else last["at"],
                     "undone": bool(last.get("undone"))} if last else None}


@router.post("/rc/entry-sheet/wipe")
async def wipe_level(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """يفرّغ السعي وكل الأدوار لكل مقررات المستوى — كل درجة تُسجَّل في السجل ويمكن التراجع عن العملية كاملة"""
    from datetime import datetime, timezone
    from .results_center import REVERSE, _build, _course_scoped, is_shared
    db = get_db()
    _wipe_guard(current_user)
    if str(data.get("confirm") or "").strip() != WIPE_WORD:
        raise HTTPException(status_code=400, detail=f"اكتب كلمة «{WIPE_WORD}» للتأكيد")
    dep, level, sem = str(data.get("department_id") or ""), int(data.get("level") or 0), str(data.get("semester_id") or "")
    d = await _grid(db, current_user, dep, level, sem)
    cids = [cid for g in d["courses"] for cid in g["course_ids"]]
    op, total, errors = str(ObjectId()), 0, []
    for cid in cids:
        course = await _course_scoped(db, current_user, cid)
        mine = {r["student_db_id"] for r in (await _build(db, course))["rows"]} if is_shared(course) else None  # مقرر مشترك: طلاب هذا الموقع فقط
        for fld in REVERSE:
            sids = [m["student_db_id"] async for m in db.rc_marks.find({"course_id": str(course["_id"]), fld: {"$ne": None}}, {"student_db_id": 1})]
            if mine is not None:
                sids = [x for x in sids if x in mine]
            if not sids:
                continue
            res = await _save(db, current_user, course, fld, [{"student_db_id": x, "value": None} for x in sids], "reset", op)
            total += res["saved"]
            errors += [{**e, "course": course.get("name", ""), "field": SUB_AR[fld]} for e in res["errors"]]
    if await _can_prior(db, current_user, dep, level, sem):  # الدرجات السابقة (غير المسجّلين): تُخفى ولا تُحذف حتى يمكن التراجع
        priors = await _priors(db, dep, level, sem, d["courses"])
        for pr in priors.values():
            await db.rc_prior_results.update_one({"_id": pr["_id"]}, {"$set": {"empty": True, "ok": False, "wiped_op": op, "wiped_ok": pr.get("ok") is not False}})
        total += _prior_filled(priors)
    wid = None
    if total:
        wid = str((await db.rc_level_wipes.insert_one({"key": f"{dep}|{level}|{sem}", "op_id": op, "course_ids": cids, "cleared": total, "by": current_user.get("id"),
                                                       "by_name": current_user.get("full_name", ""), "at": datetime.now(timezone.utc)})).inserted_id)
    await log_activity(current_user, "rc_level_wipe", "rc_marks", dep, f"م{level}", {"cleared": total, "errors": len(errors)})
    msg = f"تم مسح {total} درجة" + (f" · لم تُمسح {len(errors)} (كشوف معتمدة أو مقفلة)" if errors else "") + (" — يمكن التراجع من نفس النافذة" if total else "")
    return {"cleared": total, "errors": errors[:200], "wipe_id": wid, "message": msg}


@router.post("/rc/entry-sheet/wipe/{wipe_id}/undo")
async def wipe_undo(wipe_id: str, current_user: dict = Depends(get_current_user)):
    """يعيد الدرجات التي مُسحت — تُتخطّى الخانة التي رُصدت فيها درجة جديدة بعد المسح"""
    from .results_center import undo_bulk
    db = get_db()
    _wipe_guard(current_user)
    w = await db.rc_level_wipes.find_one({"_id": ObjectId(wipe_id)}) if ObjectId.is_valid(wipe_id) else None
    if not w:
        raise HTTPException(status_code=404, detail="عملية المسح غير موجودة")
    if w.get("undone"):
        raise HTTPException(status_code=400, detail="تم التراجع عن هذا المسح مسبقاً")
    done, skipped = 0, []
    for cid in w["course_ids"]:
        try:
            r = await undo_bulk(cid, {"op_id": w["op_id"]}, current_user)
        except HTTPException as e:
            if e.status_code == 400:
                continue
            raise
        done += r["undone"]
        skipped += r["skipped"]
    async for pr in db.rc_prior_results.find({"wiped_op": w["op_id"], "empty": True}):
        from .rc_level_extras import prior_marks
        await db.rc_prior_results.update_one({"_id": pr["_id"]}, {"$set": {"empty": False, "ok": bool(pr.get("wiped_ok"))}, "$unset": {"wiped_op": "", "wiped_ok": ""}})
        done += sum(1 for v in prior_marks(pr).values() if v is not None)
    await db.rc_level_wipes.update_one({"_id": w["_id"]}, {"$set": {"undone": True, "undone_by_name": current_user.get("full_name", ""), "restored": done}})
    await log_activity(current_user, "rc_level_wipe_undo", "rc_marks", w["key"], "", {"restored": done, "skipped": len(skipped)})
    return {"restored": done, "skipped": skipped[:200], "message": f"تمت إعادة {done} درجة" + (f" · تُخطّيت {len(skipped)} (رُصدت فيها درجة بعد المسح أو كشفها معتمد)" if skipped else "")}

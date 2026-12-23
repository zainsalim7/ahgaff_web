"""📊 إحصائية الطلبة الحاليين: كلية × قسم × مستوى × حالة الطالب (قراءة فقط)"""
import io
from urllib.parse import quote

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from .assistant_tools import _server
from .deps import export_stamp, get_current_user, get_db, has_permission

router = APIRouter(tags=["إحصائية الطلبة"])

STATUSES = (("active", "مستمر"), ("repeat", "إعادة"), ("frozen", "مجمَّد"), ("expelled", "مفصول"))
ALIAS = {"repeater": "repeat", "suspended": "frozen", "dismissed": "expelled"}
ORD = {1: "الأول", 2: "الثاني", 3: "الثالث", 4: "الرابع", 5: "الخامس", 6: "السادس", 7: "السابع", 8: "الثامن"}


async def _build(db, user: dict, faculty_id: str = "") -> dict:
    if user.get("role") != "admin" and not any(has_permission(user, p) for p in ("view_reports", "view_students", "manage_students")):
        raise HTTPException(status_code=403, detail="غير مصرح لك")
    scope = await _server().get_user_scope_filter(user, "students")
    q = {"$and": [scope, {"faculty_id": faculty_id}]} if (scope and faculty_id) else (scope or ({"faculty_id": faculty_id} if faculty_id else {}))
    cells, other = {}, {}
    async for r in db.students.aggregate([{"$match": q}, {"$group": {"_id": {"d": "$department_id", "l": "$level", "s": "$status", "a": "$is_active", "al": "$is_alumni"}, "n": {"$sum": 1}}}]):
        k = r["_id"]
        st = ALIAS.get(k.get("s"), k.get("s")) or ("graduated" if k.get("al") else "active" if k.get("a", True) is not False else "frozen")
        if st == "graduated":
            continue
        try:
            lvl = int(k.get("l") or 0)
        except (TypeError, ValueError):
            lvl = 0
        c = cells.setdefault((k.get("d") or "", lvl), {s: 0 for s, _ in STATUSES})
        if st in c:
            c[st] += r["n"]
        else:
            other[st] = other.get(st, 0) + r["n"]
    dids = [ObjectId(d) for d, _ in cells if ObjectId.is_valid(d)]
    deps = {str(d["_id"]): d async for d in db.departments.find({"_id": {"$in": dids}}, {"name": 1, "faculty_id": 1})}
    facs = {str(f["_id"]): f.get("name", "") async for f in db.faculties.find({}, {"name": 1})}
    rows = []
    for (d, lvl), c in cells.items():
        dep = deps.get(d) or {}
        rows.append({"faculty": (facs.get(dep.get("faculty_id")) or "بلا كلية").strip(), "department": (dep.get("name") or "بلا قسم").strip(), "level": lvl,
                     "level_name": ORD.get(lvl, str(lvl) if lvl else "غير محدد"), "enrolled": c["active"] + c["repeat"] + c["frozen"], **c})
    rows.sort(key=lambda x: (x["faculty"], x["department"], x["level"]))
    keys = ["enrolled"] + [s for s, _ in STATUSES]
    return {"rows": rows, "total": {k: sum(r[k] for r in rows) for k in keys}, "columns": [{"key": "enrolled", "label": "المقيدون"}] + [{"key": s, "label": n} for s, n in STATUSES],
            "other": other, "note": "المقيدون = مستمر + إعادة + مجمَّد. المتخرجون غير محسوبين. الأعداد من حالة الطالب المسجَّلة في النظام لحظة فتح التقرير."}


@router.get("/reports/student-counts")
async def student_counts(faculty_id: str = "", current_user: dict = Depends(get_current_user)):
    return await _build(get_db(), current_user, faculty_id)


@router.get("/reports/student-counts/export")
async def student_counts_export(faculty_id: str = "", current_user: dict = Depends(get_current_user)):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    d = await _build(get_db(), current_user, faculty_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "إحصائية الطلبة"
    ws.sheet_view.rightToLeft = True
    thin = Side(style="thin", color="64748B")
    box, mid = Border(left=thin, right=thin, top=thin, bottom=thin), Alignment(horizontal="center", vertical="center", wrap_text=True)
    heads = ["الكلية", "القسم / التخصص", "المستوى"] + [c["label"] for c in d["columns"]]
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(heads))
    ws.cell(row=1, column=1, value="إحصائية الطلبة على مستوى الكليات والأقسام والمستويات").font = Font(bold=True, size=13)
    ws.cell(row=1, column=1).alignment = mid
    for c, t in enumerate(heads, 1):
        x = ws.cell(row=2, column=c, value=t)
        x.font, x.fill, x.alignment, x.border = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="475569"), mid, box
        ws.column_dimensions[x.column_letter].width = 26 if c < 3 else 13
    r0 = 3
    for i, r in enumerate(d["rows"]):
        for c, v in enumerate([r["faculty"], r["department"], r["level_name"]] + [r[k["key"]] for k in d["columns"]], 1):
            x = ws.cell(row=r0 + i, column=c, value=v)
            x.alignment, x.border = mid, box
    for col, key in ((1, "faculty"), (2, "department")):
        s = 0
        for i in range(1, len(d["rows"]) + 1):
            if i == len(d["rows"]) or (d["rows"][i]["faculty"], d["rows"][i][key]) != (d["rows"][s]["faculty"], d["rows"][s][key]):
                if i - s > 1:
                    ws.merge_cells(start_row=r0 + s, start_column=col, end_row=r0 + i - 1, end_column=col)
                s = i
    end = r0 + len(d["rows"])
    ws.merge_cells(start_row=end, start_column=1, end_row=end, end_column=3)
    for c, v in enumerate(["الإجمالي العام", None, None] + [d["total"][k["key"]] for k in d["columns"]], 1):
        x = ws.cell(row=end, column=c, value=v)
        x.font, x.fill, x.alignment, x.border = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="475569"), mid, box
    ws.cell(row=end + 2, column=1, value=d["note"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('إحصائية الطلبة ' + export_stamp())}.xlsx"})


@router.get("/reports/student-counts/export-pdf")
async def student_counts_pdf(faculty_id: str = "", current_user: dict = Depends(get_current_user)):
    from .deps import export_filename, export_headers
    from .report_pdf import build_report_pdf
    d = await _build(get_db(), current_user, faculty_id)
    cols = d["columns"]
    rows, prev = [["الكلية", "القسم / التخصص", "المستوى"] + [c["label"] for c in cols]], (None, None)
    for r in d["rows"]:
        rows.append(["" if r["faculty"] == prev[0] else r["faculty"], "" if (r["faculty"], r["department"]) == prev else r["department"], r["level_name"]] + [r[c["key"]] for c in cols])
        prev = (r["faculty"], r["department"])
    rows.append(["الإجمالي العام", "", ""] + [d["total"][c["key"]] for c in cols])
    buf = build_report_pdf("إحصائية الطلبة على مستوى الكليات والأقسام والمستويات", "الطلاب الحاليون حسب حالة الطالب المسجَّلة في النظام",
                           sections=[{"title": "", "rows": rows, "widths_mm": [62, 62, 28] + [24] * len(cols), "bold_last": True, "show_empty": True}],
                           footer=d["note"], generated_by=current_user.get("full_name", ""))
    return StreamingResponse(buf, media_type="application/pdf", headers=export_headers(export_filename("إحصائية الطلبة", ext="pdf")))

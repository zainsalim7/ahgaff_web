"""🗂 تصدير الجدول الأسبوعي بقالب «الشعب المتجاورة»: عدة شعب/مستويات من قسم واحد في ورقة واحدة (PDF و Excel) — قراءة فقط"""
import io
import os
from typing import Optional
from urllib.parse import quote

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from .deps import export_stamp, get_current_user, get_db
from .weekly_schedule import assert_view_schedule, canon_days

router = APIRouter()
LEVELS = {1: "الأول", 2: "الثاني", 3: "الثالث", 4: "الرابع", 5: "الخامس", 6: "السادس", 7: "السابع", 8: "الثامن"}
HERE = os.path.dirname(os.path.abspath(__file__))
PER_PAGE = 4
TINTS = ["E3F2FD", "E8F5E9", "FFF3E0", "F3E5F5"]  # لون خفيف مميِّز لرأس كل شعبة


def _hm(t: str) -> str:
    """08:00 ← 8:00"""
    t = str(t or "")
    return t[1:] if t.startswith("0") else t


def _mm(t) -> Optional[int]:
    try:
        h, m = str(t).split(":")[:2]
        return int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return None


async def _data(db, faculty_id: str, department_id: str, groups: str) -> dict:
    dep = await db.departments.find_one({"_id": ObjectId(department_id)}) if ObjectId.is_valid(department_id) else None
    if not dep or dep.get("faculty_id") != faculty_id:
        raise HTTPException(status_code=400, detail="اختر قسماً من الكلية")
    fac = await db.faculties.find_one({"_id": ObjectId(faculty_id)}) or {}
    st = await db.schedule_settings.find_one({"_id": f"faculty_{faculty_id}"}) or await db.schedule_settings.find_one({"_id": "global"}) or {}
    tpl = {s["slot_number"]: (s.get("start_time", ""), s.get("end_time", "")) for s in st.get("time_slots", [])}
    days = canon_days(st.get("working_days") or [])
    slots = await db.weekly_schedule.find({"faculty_id": faculty_id, "department_id": department_id}).to_list(5000)
    have = sorted({(int(s.get("level") or 0), s.get("section") or "") for s in slots})
    want = have
    if groups.strip():
        pick = {(int(g.split(":")[0]), g.split(":", 1)[1] if ":" in g else "") for g in groups.split(",") if g.split(":")[0].strip().isdigit()}
        want = [g for g in have if g in pick]
    if not want:
        raise HTTPException(status_code=400, detail="لا يوجد جدول للشعب المختارة في هذا القسم")
    slots = [s for s in slots if (int(s.get("level") or 0), s.get("section") or "") in want]
    ids = lambda k: [ObjectId(s[k]) for s in slots if ObjectId.is_valid(s.get(k) or "")]  # noqa: E731
    cn = {str(c["_id"]): c.get("name", "") async for c in db.courses.find({"_id": {"$in": ids("course_id")}}, {"name": 1})}
    tn = {str(t["_id"]): t.get("full_name", "") async for t in db.teachers.find({"_id": {"$in": ids("teacher_id")}}, {"full_name": 1})}
    rn = {str(r["_id"]): r.get("name", "") async for r in db.rooms.find({"_id": {"$in": ids("room_id")}}, {"name": 1})}
    sem = await db.semesters.find_one({"_id": ObjectId(slots[0]["semester_id"])}) if slots and ObjectId.is_valid(str(slots[0].get("semester_id") or "")) else None
    from . import schedule_free as F
    free = [f for f in await F.visible(db, {"faculty_id": faculty_id, "department_id": department_id}) if (int(f["level"]), f.get("section") or "") in want]
    cols = sorted({s.get("slot_number") for s in slots + free if s.get("slot_number") in tpl})
    secs = []
    for lv, sec in want:
        mine = [s for s in slots if (int(s.get("level") or 0), s.get("section") or "") == (lv, sec)]
        one = ""  # القاعة تُكرَّر داخل كل خانة ولا تُكتب في رأس الشعبة
        cells = {}
        for s in sorted(mine, key=lambda x: str(x.get("group") or "")):
            a, z = s.get("actual_start_time") or tpl.get(s.get("slot_number"), ("", ""))[0], s.get("actual_end_time") or tpl.get(s.get("slot_number"), ("", ""))[1]
            c = cells.setdefault((s.get("day"), s.get("slot_number")), {"a": a, "z": z, "lines": [], "odd": (a, z) != tpl.get(s.get("slot_number"))})
            name = cn.get(s.get("course_id") or "", "") + (f" ({s['group_name']})" if s.get("group_name") else "")
            c["lines"].append([name, tn.get(s.get("teacher_id") or "", ""), "" if one else rn.get(s.get("room_id") or "", "")])
        for f in free:  # 🕊 خانة حرة: نص باهت في موقع فارغ
            if (int(f["level"]), f.get("section") or "") == (lv, sec) and (f["day"], f["slot_number"]) not in cells:
                a, z = f.get("start") or tpl.get(f["slot_number"], ("", ""))[0], f.get("end") or tpl.get(f["slot_number"], ("", ""))[1]
                cells[(f["day"], f["slot_number"])] = {"a": a, "z": z, "lines": [[f["title"], f.get("note") or "", ""]], "odd": (a, z) != tpl.get(f["slot_number"]), "free": True}
        for (d, n), c in cells.items():  # محاضرة ممتدة: تأخذ الأعمدة التالية الفارغة التي يغطيها وقتها
            span, z = 1, _mm(c["z"])
            for nx in cols[cols.index(n) + 1:] if n in cols else []:
                if z is None or (d, nx) in cells or (_mm(tpl[nx][0]) or 9999) + 20 > z:
                    break
                span += 1
            c["span"] = span
        secs.append({"title": f"المستوى {LEVELS.get(lv, lv)}" + (f" شعبة ({sec})" if sec else ""), "room": one, "cells": cells})
    return {"faculty": fac.get("name", ""), "department": dep.get("name", ""), "semester": (sem or {}).get("name", "") + (f" — {sem['academic_year']}" if (sem or {}).get("academic_year") and str(sem["academic_year"]) not in (sem or {}).get("name", "") else ""),
            "days": days, "cols": cols, "tpl": tpl, "pages": [secs[i:i + PER_PAGE] for i in range(0, len(secs), PER_PAGE)]}


def _grid(page: list, d: dict) -> tuple:
    """شبكة منطقية (العمود 0 = اليوم، يمين الورقة): [(r, c, rs, cs, kind, value)] + عدد الصفوف والأعمدة"""
    P, out = len(d["cols"]), []
    rooms = any(s["room"] for s in page)
    hr = 2 if rooms else 1
    out.append((0, 0, hr, 1, "dayh", "اليوم"))
    for k, s in enumerate(page):
        c0 = 1 + k * P
        if rooms and s["room"]:
            out.append((0, c0, 1, P, "room", s["room"]))
            out.append((1, c0, 1, P, "sec", s["title"]))
        else:
            out.append((0, c0, hr, P, "sec", s["title"]))
    for di, day in enumerate(d["days"]):
        r = hr + di * 2
        out.append((r, 0, 2, 1, "day", day))
        for k, s in enumerate(page):
            skip = 0
            for j, n in enumerate(d["cols"]):
                if skip:
                    skip -= 1
                    continue
                c, col = s["cells"].get((day, n)), 1 + k * P + j
                if not c:
                    out.append((r, col, 1, 1, "time", (d["tpl"][n][0], d["tpl"][n][1])))
                    out.append((r + 1, col, 1, 1, "empty", "—"))
                    continue
                sp = min(c["span"], P - j)
                skip = sp - 1
                out.append((r, col, 1, sp, "odd" if c["odd"] else "time", (c["a"], c["z"])))
                out.append((r + 1, col, 1, sp, "free" if c.get("free") else "cell", c["lines"]))
    return out, hr + len(d["days"]) * 2, 1 + len(page) * P


@router.get("/weekly-schedule/export-combined/groups")
async def combined_groups(faculty_id: str, department_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    await assert_view_schedule(db, current_user)
    have = sorted({(int(s.get("level") or 0), s.get("section") or "") async for s in db.weekly_schedule.find({"faculty_id": faculty_id, "department_id": department_id}, {"level": 1, "section": 1})})
    return [{"key": f"{lv}:{sec}", "label": f"المستوى {LEVELS.get(lv, lv)}" + (f" شعبة ({sec})" if sec else "")} for lv, sec in have]


@router.get("/weekly-schedule/export-combined/excel")
async def combined_excel(faculty_id: str, department_id: str, groups: str = "", current_user: dict = Depends(get_current_user)):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    db = get_db()
    await assert_view_schedule(db, current_user)
    d = await _data(db, faculty_id, department_id, groups)
    wb = Workbook()
    wb.remove(wb.active)
    thin, thick = Side(style="thin", color="94A3B8"), Side(style="medium", color="1A2540")
    mid = Alignment(horizontal="center", vertical="center", wrap_text=True)
    fill = {"dayh": "1565C0", "room": "1565C0", "sec": "E3F2FD", "day": "E3F2FD", "time": "EEF2F7", "odd": "FFF3E0"}
    P = len(d["cols"])
    for pi, page in enumerate(d["pages"]):
        ws = wb.create_sheet(f"ورقة {pi + 1}")
        ws.sheet_view.rightToLeft = True
        cells, nr, nc = _grid(page, d)
        top = 4
        for r, t, f in ((1, f"جامعة الأحقاف — {d['faculty']}", Font(bold=True, size=14, color="1A2540")), (2, "جدول المحاضرات الأسبوعي" + (f" — {d['semester']}" if d["semester"] else ""), Font(bold=True, size=15, color="1565C0")),
                        (3, f"قسم {d['department']}", Font(bold=True, size=13, color="1A2540"))):
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=nc)
            x = ws.cell(row=r, column=1, value=t)
            x.font, x.alignment = f, mid
            ws.row_dimensions[r].height = 24
        for r, c, rs, cs, kind, val in cells:
            R, C = top + 1 + r, 1 + c
            if rs > 1 or cs > 1:
                ws.merge_cells(start_row=R, start_column=C, end_row=R + rs - 1, end_column=C + cs - 1)
            x = ws.cell(row=R, column=C)
            if kind in ("time", "odd"):
                x.value = f"{_hm(val[1])} - {_hm(val[0])}"  # البداية على اليمين كما في قالب الكلية
                x.font = Font(size=9, bold=kind == "odd", color="E65100" if kind == "odd" else "1A2540")
            elif kind in ("cell", "free"):
                x.value = "\n".join(" / ".join(v for v in col if v) for col in zip(*val) if any(col))
                x.font = Font(size=10, bold=kind == "cell", italic=kind == "free", color="94A3B8" if kind == "free" else "000000")
            else:
                x.value = val
                x.font = Font(bold=True, size=11, color="FFFFFF" if kind in ("dayh", "room") else "94A3B8" if kind == "empty" else "0D47A1")
            x.alignment = mid
            if kind in fill:
                x.fill = PatternFill("solid", fgColor=TINTS[((c - 1) // P) % len(TINTS)] if kind == "sec" else fill[kind])
        for r in range(top + 1, top + 1 + nr):
            for c in range(1, nc + 1):
                edge_l = c == nc or (c - 1) % P == 0 and c > 1
                edge_r = c == 1 or (c - 2) % P == 0
                ws.cell(row=r, column=c).border = Border(left=thick if edge_l else thin, right=thick if edge_r else thin, top=thick if r == top + 1 else thin, bottom=thick if r == top + nr else thin)
        hr = nr - len(d["days"]) * 2
        for r in range(nr):
            ws.row_dimensions[top + 1 + r].height = 22 if r < hr else 15 if (r - hr) % 2 == 0 else 60
        ws.column_dimensions["A"].width = 11
        for c in range(2, nc + 1):
            ws.column_dimensions[get_column_letter(c)].width = max(13, 150 // max(nc - 1, 1))
        ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 9, 1, 1
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = quote(f"جدول الشعب - {d['department']} - {export_stamp()}.xlsx")
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}", "X-Filename": name, "Access-Control-Expose-Headers": "X-Filename"})


@router.get("/weekly-schedule/export-combined/pdf")
async def combined_pdf(faculty_id: str, department_id: str, groups: str = "", current_user: dict = Depends(get_current_user)):
    import arabic_reshaper
    from bidi.algorithm import get_display
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    db = get_db()
    await assert_view_schedule(db, current_user)
    d = await _data(db, faculty_id, department_id, groups)
    for f, n in (("Amiri-Regular.ttf", "Taj"), ("Amiri-Bold.ttf", "TajB")):  # خط يحوي أشكال الحروف العربية الموصولة كاملة
        pdfmetrics.registerFont(TTFont(n, os.path.join(HERE, "..", "fonts", f)))
    ar = lambda t: get_display(arabic_reshaper.reshape(str(t or "")))  # noqa: E731

    def wrap(text: str, font: str, size: float, maxw: float) -> list:
        """تقسيم النص إلى أسطر بقياس عرضه الفعلي قبل تشكيله، حتى لا ينعكس ترتيب الأسطر عند الالتفاف"""
        lines, cur = [], ""
        for w in str(text or "").split():
            if cur and pdfmetrics.stringWidth(ar(f"{cur} {w}"), font, size) > maxw:
                lines.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        return [ar(x) for x in lines + ([cur] if cur else [])]
    navy, blue, light = colors.HexColor("#1A2540"), colors.HexColor("#1565C0"), colors.HexColor("#E3F2FD")
    W, _ = landscape(A4)
    width = W - 1.6 * cm
    st = lambda size, font="TajB", color=navy, lead=None: ParagraphStyle("x", fontName=font, fontSize=size, leading=lead or size + 3, alignment=1, textColor=color)  # noqa: E731
    story = []
    logo = os.path.join(HERE, "..", "assets", "university_logo.jpeg")
    for pi, page in enumerate(d["pages"]):
        cells, nr, nc = _grid(page, d)
        fs = 10 if nc <= 13 else 9 if nc <= 17 else 7.5
        colw = (width - 1.7 * cm) / (nc - 1)
        head = Table([[Paragraph(ar(f"قسم {d['department']}"), st(13)),
                       [Image(logo, 1.7 * cm, 1.7 * cm) if os.path.exists(logo) else Spacer(1, 1), Paragraph(ar("جدول المحاضرات الأسبوعي"), st(15, color=blue, lead=20)), Paragraph(ar(d["semester"]), st(9.5, "Taj", colors.HexColor("#475569")))],
                       Paragraph(ar("جامعة الأحقاف") + "<br/>" + ar(d["faculty"]), st(13, lead=18))]], colWidths=[width * 0.3, width * 0.4, width * 0.3])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, 0), 2, blue), ("BOTTOMPADDING", (0, 0), (-1, 0), 6)]))
        story += [head, Spacer(1, 0.25 * cm)]
        P = len(d["cols"])
        hr = nr - len(d["days"]) * 2
        head_h = 0.8 * cm
        per = (15.2 * cm - hr * head_h) / max(len(d["days"]), 1)
        cell_h = max(per - 0.42 * cm, 0.9 * cm)

        def fit(val, maxw):
            """أكبر حجم خط تدخل به كل الأسطر في الخانة عرضاً وارتفاعاً — لا قصّ ولا تداخل"""
            parts = [(i, " / ".join(v for v in col if v)) for i, col in enumerate(zip(*val)) if any(col)]
            size = fs
            while True:
                lines = [(i, ln) for i, t in parts for ln in wrap(t, "TajB" if i == 0 else "Taj", size if i == 0 else size - 1, maxw)]
                wide = max((pdfmetrics.stringWidth(ln, "TajB" if i == 0 else "Taj", size if i == 0 else size - 1) for i, ln in lines), default=0)
                if size <= 4.5 or (len(lines) * (size + 4) <= cell_h - 5 and wide <= maxw):
                    return size, lines
                size -= 0.5

        grid = [["" for _ in range(nc)] for _ in range(nr)]
        sty = [("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")), ("BOX", (0, 0), (-1, -1), 1.8, navy), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
               ("LEFTPADDING", (0, 0), (-1, -1), 1.5), ("RIGHTPADDING", (0, 0), (-1, -1), 1.5), ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
        for r, c, rs, cs, kind, val in cells:
            x0, x1 = nc - c - cs, nc - c - 1  # الورقة من اليمين لليسار: تُعكس الأعمدة
            if rs > 1 or cs > 1:
                sty.append(("SPAN", (x0, r), (x1, r + rs - 1)))
            if kind in ("time", "odd"):
                grid[r][x0] = Paragraph(f"{_hm(val[1])}  -  {_hm(val[0])}", st(fs - 0.5, "TajB" if kind == "odd" else "Taj", colors.HexColor("#E65100") if kind == "odd" else navy))
                sty.append(("BACKGROUND", (x0, r), (x1, r), colors.HexColor("#FFF3E0" if kind == "odd" else "#EEF2F7")))
            elif kind in ("cell", "free"):
                size, lines = fit(val, colw * cs - 4)
                if kind == "free":
                    grid[r][x0] = Paragraph("<br/>".join(f'<font name="Taj" color="#94A3B8" size="{size if i == 0 else size - 1}">{escape(ln)}</font>' for i, ln in lines), st(size, lead=size + 4))
                    continue
                html = "<br/>".join(f'<font name="{"TajB" if i == 0 else "Taj"}" color="{("#111827", "#475569", "#00695C")[min(i, 2)]}" size="{size if i == 0 else size - 1}">{escape(ln)}</font>' for i, ln in lines)
                grid[r][x0] = Paragraph(html, st(size, lead=size + 4))
            elif kind == "empty":
                grid[r][x0] = Paragraph("—", st(fs, "Taj", colors.HexColor("#94A3B8")))
            else:
                dark = kind in ("dayh", "room")
                grid[r][x0] = Paragraph(ar(val), st(fs + 2, color=colors.white if dark else colors.HexColor("#0D47A1")))
                sty.append(("BACKGROUND", (x0, r), (x1, r + rs - 1), blue if dark else colors.HexColor("#" + TINTS[((c - 1) // P) % len(TINTS)]) if kind == "sec" else light))
        for k in range(len(page)):  # فاصل سميك بين الشعب وبعد عمود اليوم
            sty.append(("LINEAFTER", (nc - 2 - k * P, 0), (nc - 2 - k * P, -1), 1.8, navy))
        dayw = 1.7 * cm
        t = Table(grid, colWidths=[(width - dayw) / (nc - 1)] * (nc - 1) + [dayw], rowHeights=[head_h] * hr + [0.42 * cm, cell_h] * len(d["days"]))
        t.setStyle(TableStyle(sty))
        story += [t, Spacer(1, 0.15 * cm), Paragraph(ar(f"تاريخ التصدير: {export_stamp()}"), st(7.5, "Taj", colors.HexColor("#64748B")))]
        if pi < len(d["pages"]) - 1:
            story.append(PageBreak())
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=0.8 * cm, rightMargin=0.8 * cm, topMargin=0.7 * cm, bottomMargin=0.6 * cm).build(story)
    buf.seek(0)
    name = quote(f"جدول الشعب - {d['department']} - {export_stamp()}.pdf")
    return StreamingResponse(buf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}", "X-Filename": name, "Access-Control-Expose-Headers": "X-Filename"})

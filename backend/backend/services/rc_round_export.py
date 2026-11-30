"""تصدير كشف دور واحد (السعي · الأول · الثاني · التصفية) — Excel وPDF بكليشة الكلية مع أسطر التوقيع"""
import io

ROUNDS = {"coursework": ("السعي", "coursework"), "first": ("الدور الأول", "first_exam"), "second": ("الدور الثاني", "second_exam"),
          "exc": ("دور التصفية", "exceptional_exam")}
SIGNS = ("رئيس القسم", "مسجل الكلية", "عميد الكلية")


def _num(x):
    if isinstance(x, (int, float)):
        return int(x) if float(x).is_integer() else round(float(x), 2)
    return x or None


def table(d: dict, rnd: str):
    """رؤوس + صفوف: لكل مقرر عمود (السعي) أو عمودان (درجة الدور · المجموع) · الدوران الثاني والتصفية لطلابهما فقط"""
    _, f = ROUNDS[rnd]
    sub = ["السعي"] if rnd == "coursework" else ["الدرجة", "المجموع"]
    rows = []
    for r in d["rows"]:
        cells = [r["cells"].get(c["key"]) for c in d["courses"]]
        if rnd in ("second", "exc") and not any(c and c["in"][rnd] for c in cells):
            continue
        line = [len(rows) + 1, r["reg_no"], r["name"] + (f" ({r['home']})" if r.get("guest") else "")]
        for c in cells:
            if not c or (rnd != "coursework" and not c["in"][rnd]):
                line += ["—"] * len(sub)
            else:
                line += [_num(c[f])] + ([] if rnd == "coursework" else [_num(c["t"][rnd])])
        rows.append(line)
    return sub, rows


def to_xlsx(d: dict, rnd: str, title: str, subtitle: str) -> io.BytesIO:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    sub, rows = table(d, rnd)
    k = len(sub)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = ROUNDS[rnd][0]
    ws.sheet_view.rightToLeft = True
    last = 3 + k * len(d["courses"])
    for i, t in enumerate((title, subtitle), 1):
        ws.cell(i, 1, t).font = Font(bold=True, size=14 if i == 1 else 11)
        ws.merge_cells(start_row=i, start_column=1, end_row=i, end_column=max(last, 3))
        ws.cell(i, 1).alignment = Alignment(horizontal="center")
    for i, h in enumerate(("م", "رقم القيد", "الاسم"), 1):
        ws.cell(3, i, h)
        ws.merge_cells(start_row=3, start_column=i, end_row=4, end_column=i)
    col = 4
    for c in d["courses"]:
        ws.cell(3, col, c["name"])
        if k > 1:
            ws.merge_cells(start_row=3, start_column=col, end_row=3, end_column=col + k - 1)
        for j, h in enumerate(sub):
            ws.cell(4, col + j, h)
        col += k
    bold, center, fill = Font(bold=True), Alignment(horizontal="center", vertical="center", wrap_text=True), PatternFill("solid", fgColor="FFF2CC")
    for r in ws.iter_rows(min_row=3, max_row=4):
        for x in r:
            x.font, x.alignment, x.fill = bold, center, fill
    for line in rows:
        ws.append(line)
    ws.append([])
    ws.append([f"{s}: ...................." for s in SIGNS])
    ws.column_dimensions["C"].width = 34
    ws.column_dimensions["B"].width = 12
    for i in range(4, col):
        ws.column_dimensions[L(i)].width = 9
    ws.row_dimensions[3].height = 34
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def to_pdf(d: dict, rnd: str, title: str, subtitle: str, lh: dict) -> io.BytesIO:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A3, A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm, mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from .pdf_pages import _ar, _fonts
    from .vp_pdf import _img
    _fonts()
    sub, rows = table(d, rnd)
    k, n = len(sub), len(d["courses"])
    N = 3 + k * n
    page = landscape(A3 if N > 26 else A4)
    W, H = page
    hb = 30 * mm
    avail = W - 2 * cm
    base = [0.8, 1.9, 4.6] + [1.35] * (N - 3)
    widths = [w * avail / sum(base) for w in base][::-1]
    fs = max(6, min(9, 9 * avail / (sum(base) * cm)))
    X = lambda c: N - 1 - c
    head = [[""] * N, [""] * N]
    st = [("FONTNAME", (0, 0), (-1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, -1), fs), ("LEADING", (0, 0), (-1, -1), fs * 1.2),
          ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
          ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#F1F5F9")), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
    for i, h in enumerate(("م", "رقم القيد", "الاسم")):
        head[0][X(i)] = _ar(h)
        st.append(("SPAN", (X(i), 0), (X(i), 1)))
    for i, c in enumerate(d["courses"]):
        c0 = 3 + i * k
        head[0][X(c0 + k - 1)] = _ar(c["name"])
        if k > 1:
            st.append(("SPAN", (X(c0 + k - 1), 0), (X(c0), 0)))
        for j, h in enumerate(sub):
            head[1][X(c0 + j)] = _ar(h)
        st.append(("LINEAFTER", (X(c0), 0), (X(c0), -1), 1.3, colors.black))
    body = []
    for line in rows:
        row = [""] * N
        for j, v in enumerate(line):
            row[X(j)] = "" if v is None else _ar(v) if isinstance(v, str) else str(v)
        body.append(row)
    st.append(("ALIGN", (X(2), 2), (X(2), -1), "RIGHT"))
    t = Table(head + body, colWidths=widths, repeatRows=2)
    t.setStyle(TableStyle(st + [("ROWBACKGROUNDS", (0, 2), (-1, -1), [colors.white, colors.HexColor("#FAFAFA")])]))
    hi = _img(lh, "header_image_base64")

    def deco(cv, doc):
        if hi:
            cv.drawImage(hi, 0, H - hb, W, hb, mask="auto", preserveAspectRatio=True, anchor="n")
        else:
            cv.setFont("Amiri-Bold", 14); cv.drawRightString(W - cm, H - 13 * mm, _ar(lh.get("org_name") or "جامعة الأحقاف"))
            cv.setFont("Amiri-Bold", 12); cv.drawRightString(W - cm, H - 20 * mm, _ar(lh.get("office_name") or ""))
            cv.setFont("Helvetica-Bold", 11); cv.drawString(cm, H - 13 * mm, lh.get("org_name_en") or "AL-AHGAFF UNIVERSITY")
            cv.setLineWidth(1.2); cv.line(cm, H - hb + 2 * mm, W - cm, H - hb + 2 * mm)
        cv.setFont("Amiri", 8); cv.drawString(cm, 0.6 * cm, f"{doc.page}")

    ts = ParagraphStyle("t", fontName="Amiri-Bold", fontSize=16, leading=22, alignment=1)
    ss = ParagraphStyle("s", fontName="Amiri-Bold", fontSize=10.5, leading=15, alignment=1, textColor=colors.HexColor("#334155"))
    sw = (W - 2 * cm) / len(SIGNS)
    sig = Table([[_ar(s) for s in SIGNS[::-1]], ["................................"] * len(SIGNS)], colWidths=[sw] * len(SIGNS))
    sig.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 11), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                             ("TOPPADDING", (0, 1), (-1, 1), 14)]))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=cm, rightMargin=cm, topMargin=hb + 4 * mm, bottomMargin=1.2 * cm, title=title)
    doc.build([Paragraph(_ar(title), ts), Paragraph(_ar(subtitle), ss), Spacer(1, 6), t, Spacer(1, 22), sig], onFirstPage=deco, onLaterPages=deco)
    buf.seek(0)
    return buf

"""📄 تصدير جداول مركز الإحصاء PDF بهوية الجامعة (كليشة) وخط عربي — جدول واحد أو كل جداول التبويب في ملف واحد"""
import io
import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from . import stats_center as S
from .deps import export_filename, export_headers, get_current_user, get_db

router = APIRouter(tags=["مركز الإحصاء"])
TAB_TITLE = {"students": "إحصاءات الطلبة", "staff": "إحصاءات الهيئة التدريسية والكادر", "ministry": "نماذج التقرير السنوي"}
SIGNERS = ("أعدّه", "راجعه", "اعتمده")


def _val(c):
    return c["v"] if isinstance(c, dict) else c


def build_pdf(tables: list, brand: dict, sign: bool, doc_title: str) -> io.BytesIO:
    import arabic_reshaper
    from bidi.algorithm import get_display
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")
    font, bold = "Helvetica", "Helvetica-Bold"
    for reg, bld in (("Amiri-Regular", "Amiri-Bold"),):  # Almarai تنقصه أشكال الحروف المنفصلة في reportlab
        try:
            pdfmetrics.registerFont(TTFont(reg, os.path.join(here, reg + ".ttf")))
            pdfmetrics.registerFont(TTFont(bld, os.path.join(here, bld + ".ttf")))
            font, bold = reg, bld
            break
        except Exception:  # noqa: BLE001
            continue

    def ar(t):
        try:
            return get_display(arabic_reshaper.reshape(str(t if t is not None else "")))
        except Exception:  # noqa: BLE001
            return str(t or "")

    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def para(text, width, style):
        """التفاف يدوي قبل قلب الاتجاه حتى لا ينعكس ترتيب الأسطر"""
        lines, cur = [], ""
        for w in str(text if text is not None else "").split():
            nxt = (cur + " " + w).strip()
            if cur and stringWidth(nxt, style.fontName, style.fontSize) > width - 6:
                lines.append(cur)
                cur = w
            else:
                cur = nxt
        lines.append(cur)
        return Paragraph("<br/>".join(esc(ar(x)) for x in lines), style)

    NAVY, GREY, LINE = colors.HexColor("#1a2540"), colors.HexColor("#64748b"), colors.HexColor("#94a3b8")
    W, H = landscape(A4)
    M = 12 * mm
    page_w = W - 2 * M

    def img(data_url):
        b = S._img_bytes(data_url)
        try:
            return ImageReader(io.BytesIO(b)) if b else None
        except Exception:  # noqa: BLE001
            return None

    him, fim, logo = img(brand.get("header")), img(brand.get("footer")), img(brand.get("logo"))

    def fit(im, max_h):
        iw, ih = im.getSize()
        h = min(page_w * ih / iw, max_h)
        return h * iw / ih, h

    head_h = fit(him, 36 * mm)[1] if him else 24 * mm
    foot_h = fit(fim, 22 * mm)[1] if fim else 9 * mm
    stamp = datetime.now().strftime("%Y-%m-%d")

    def on_page(c, d):
        c.saveState()
        top = H - 7 * mm
        if him:
            w, h = fit(him, 36 * mm)
            c.drawImage(him, (W - w) / 2, top - h, w, h, mask="auto")
        else:
            if logo:
                lw, lh = logo.getSize()
                hh = 19 * mm
                c.drawImage(logo, (W - hh * lw / lh) / 2, top - hh, hh * lw / lh, hh, mask="auto")
            c.setFillColor(NAVY)
            c.setFont(bold, 15)
            c.drawRightString(W - M, top - 9 * mm, ar(brand.get("org_name") or ""))
            c.setFont(font, 10)
            c.drawRightString(W - M, top - 15 * mm, ar(brand.get("office_name") or ""))
            c.setFont(bold, 11)
            c.drawString(M, top - 9 * mm, brand.get("org_name_en") or "")
            c.setStrokeColor(NAVY)
            c.setLineWidth(1.4)
            c.line(M, top - 21 * mm, W - M, top - 21 * mm)
            c.setLineWidth(0.4)
            c.line(M, top - 22 * mm, W - M, top - 22 * mm)
        y = 6 * mm
        if fim:
            w, h = fit(fim, 22 * mm)
            c.drawImage(fim, (W - w) / 2, y + 4 * mm, w, h, mask="auto")
        elif brand.get("contact"):
            c.setStrokeColor(LINE)
            c.setLineWidth(0.4)
            c.line(M, y + 8 * mm, W - M, y + 8 * mm)
            c.setFont(font, 8)
            c.setFillColor(GREY)
            c.drawCentredString(W / 2, y + 4.5 * mm, ar(brand["contact"]))
        c.setFont(font, 8)
        c.setFillColor(GREY)
        c.drawString(M, y, ar(f"صفحة {d.page}"))
        c.drawRightString(W - M, y, ar(f"تاريخ الإصدار: {stamp}"))
        c.restoreState()

    st_title = ParagraphStyle("t", fontName=bold, fontSize=13.5, leading=20, alignment=TA_CENTER, textColor=NAVY, spaceAfter=7)
    st_note = ParagraphStyle("n", fontName=font, fontSize=8, leading=12, alignment=TA_RIGHT, textColor=GREY, spaceBefore=5)

    def grid(t):
        L, head = t["labels"], t["head"]
        ncol = sum(h["cs"] for h in head[0])
        fs = 11.5 if ncol <= 9 else 10 if ncol <= 13 else 9
        lab_w = min(52 * mm, page_w * 0.6 / max(L, 1))
        num_w = (page_w - lab_w * L) / max(ncol - L, 1)
        if num_w > 34 * mm:
            num_w = 34 * mm
        widths = [lab_w] * L + [num_w] * (ncol - L)
        sh = ParagraphStyle("h", fontName=bold, fontSize=fs, leading=fs + 4, alignment=TA_CENTER, textColor=colors.white)
        sb = ParagraphStyle("b", fontName=font, fontSize=fs, leading=fs + 4, alignment=TA_CENTER, textColor=NAVY)
        sbb = ParagraphStyle("bb", fontName=bold, fontSize=fs, leading=fs + 4, alignment=TA_CENTER, textColor=NAVY)
        nh = len(head)
        data = [[""] * ncol for _ in range(nh)]
        style, taken = [], set()
        rc = lambda c: ncol - 1 - c  # noqa: E731  (قلب الأعمدة: الجدول من اليمين)
        for r, hr in enumerate(head):
            c = 0
            for h in hr:
                while (r, c) in taken:
                    c += 1
                taken.update((rr, cc) for rr in range(r, r + h["rs"]) for cc in range(c, c + h["cs"]))
                left = rc(c + h["cs"] - 1)
                data[r][left] = para(h["t"], sum(widths[c:c + h["cs"]]), sh)
                if h["cs"] > 1 or h["rs"] > 1:
                    style.append(("SPAN", (left, r), (rc(c), r + h["rs"] - 1)))
                c += h["cs"]
        prev = None
        for row in t["rows"]:
            vals = [_val(x) for x in row]
            line = [""] * ncol
            for c, v in enumerate(vals):
                rep = c < L - 1 and prev is not None and prev[:c + 1] == vals[:c + 1]
                line[rc(c)] = "" if rep else para(v, widths[c], sbb if c < L - 1 else sb)
            data.append(line)
            prev = vals
        if t.get("total"):
            line = [""] * ncol
            for c, v in enumerate(t["total"]):
                if c >= L:
                    line[rc(c)] = para(v, widths[c], sh)
            line[rc(L - 1)] = para("الإجمالي", lab_w * L, sh)
            data.append(line)
            style += [("SPAN", (rc(L - 1), len(data) - 1), (rc(0), len(data) - 1)), ("BACKGROUND", (0, len(data) - 1), (-1, len(data) - 1), colors.HexColor("#475569"))]
        tb = Table(data, colWidths=list(reversed(widths)), repeatRows=nh)
        tb.setStyle(TableStyle(style + [
            ("BACKGROUND", (0, 0), (-1, nh - 1), NAVY), ("GRID", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ROWBACKGROUNDS", (0, nh), (-1, len(data) - (2 if t.get("total") else 1)), [colors.white, colors.HexColor("#f5f7fa")]),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
        return tb

    def signatures():
        ss = ParagraphStyle("s", fontName=bold, fontSize=10, leading=17, alignment=TA_CENTER, textColor=NAVY)
        sl = ParagraphStyle("l", fontName=font, fontSize=9.5, leading=17, alignment=TA_CENTER, textColor=NAVY)
        w = page_w / len(SIGNERS)
        cell = lambda lab: [para(lab, w, ss), para("الاسم: ................................", w, sl), para("التوقيع: ................................", w, sl), para("التاريخ: ....... / ....... / ...............", w, sl)]  # noqa: E731
        tb = Table([[cell(x) for x in reversed(SIGNERS)]], colWidths=[w] * len(SIGNERS))
        tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2)]))
        return KeepTogether([Spacer(1, 9 * mm), tb])

    el = []
    for i, t in enumerate(tables):
        if i:
            el.append(PageBreak())
        el.append(para(t["title"], page_w, st_title))
        if t["rows"]:
            el.append(grid(t))
        else:
            el.append(para("لا توجد بيانات لهذا الجدول.", page_w, st_note))
        if t.get("note"):
            el.append(para(t["note"], page_w, st_note))
        if sign:
            el.append(signatures())
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=M, rightMargin=M, topMargin=head_h + 12 * mm, bottomMargin=foot_h + 12 * mm, title=doc_title).build(el, onFirstPage=on_page, onLaterPages=on_page)
    buf.seek(0)
    return buf


@router.get("/stats-center/pdf")
async def stats_pdf(tab: str, key: str = "", faculty_id: str = "", results: bool = False, letterhead_id: str = "", sign: bool = False, col: int = 0,
                    current_user: dict = Depends(get_current_user)):
    S._need(current_user)
    db = get_db()
    if tab == "students":
        tables = S._plain((await S._student_tables(db, current_user, faculty_id, results and key in ("", "s_discipline")))[0])
    elif tab == "staff":
        tables = S._staff_tables(await S._staff(db, current_user))
    elif tab == "ministry":
        tables = await S._ministry(db, current_user, key)
    elif tab == "trend":
        tables = [(await S.trend(key, col, current_user))["table"]]
        key = ""
    else:
        raise HTTPException(status_code=400, detail="تبويب غير معروف")
    tables = [t for t in tables if not key or t["key"] == key]
    if not tables:
        raise HTTPException(status_code=404, detail="الجدول غير موجود")
    title = tables[0]["title"] if len(tables) == 1 else TAB_TITLE.get(tab, "مركز الإحصاء")
    buf = build_pdf(tables, await S._brand(db, current_user, letterhead_id), sign, title)
    return StreamingResponse(buf, media_type="application/pdf", headers=export_headers(export_filename(title[:60], ext="pdf")))

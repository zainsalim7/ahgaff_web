"""PDF محضر الاجتماع بالهوية البصرية للجامعة (كليشة الجهة المالكة أو الكليشة العامة)"""
import base64

from bson import ObjectId

from .vp_pdf import _doc, _para, _pimg, _styles

ATT = {"present": "حاضر", "excused": "غائب بعذر", "absent": "غائب بدون عذر", "delegate": "أناب عنه"}
OUT = {"approved": "أُقرّ", "rejected": "رُفض", "deferred": "أُجّل", "referred": "أُحيل", "noted": "أُحيط المجلس علماً"}
KINDS = {"regular": "عادية", "extraordinary": "استثنائية", "urgent": "طارئة"}
ROLES = {"chair": "رئيس المجلس", "vice": "نائب الرئيس", "secretary": "أمين السر", "member": "عضو"}
REOPEN = {"confirm": "تأكيدٌ للقرار السابق", "amend": "يُعدِّل القرار السابق ويحلّ محلّه", "revoke": "يُلغي القرار السابق"}
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def hdate(d: str) -> str:
    """التاريخ الهجري (أم القرى) مع الميلادي"""
    from datetime import datetime
    from .corr_placeholders import hijri_str
    try:
        h = hijri_str(datetime.strptime(d, "%Y-%m-%d"))
    except (TypeError, ValueError):
        h = ""
    return f"{h} الموافق {d}م" if h else str(d or "")


async def letterhead_for(db, c: dict) -> dict:
    """كليشة الجهة المالكة للمجلس إن وُجدت، وإلا الكليشة العامة للجامعة"""
    t, i, q = c["owner_type"], c.get("owner_id") or "", None
    if t == "department" and ObjectId.is_valid(i):
        dep = await db.departments.find_one({"_id": ObjectId(i)}, {"faculty_id": 1})
        t, i = "faculty", str((dep or {}).get("faculty_id") or "")
    if t == "faculty" and i:
        q = {"unit_faculty_ids": i}
    elif t == "org_unit" and i:
        q = {"unit_org_unit_ids": i}
    lh = (q and await db.letterheads.find_one({**q, "is_active": {"$ne": False}})) or await db.letterheads.find_one({"is_default": True}) or {}
    if t != "university" and not lh.get("header_image_base64") and not lh.get("office_name"):
        lh = {**lh, "office_name": c.get("owner_name") or ""}
    return lh


def _vote(v: dict) -> str:
    if v.get("mode") == "unanimous":
        return "صدر القرار بالإجماع."
    if v.get("mode") == "majority":
        return f"صدر القرار بالأغلبية: موافق ({v.get('yes', 0)}) · معارض ({v.get('no', 0)}) · ممتنع ({v.get('abstain', 0)})."
    return ""


def minutes_pdf(s: dict, c: dict, q: dict, lh: dict) -> bytes:
    from datetime import datetime
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Spacer, Table, TableStyle
    S = _styles()
    S["s"] = ParagraphStyle("s", parent=S["p"], fontSize=9.5, leading=15)
    S["sc"] = ParagraphStyle("sc", parent=S["s"], alignment=1)
    S["hb"] = ParagraphStyle("hb", parent=S["h"], textColor=colors.HexColor("#1a3a6b"))
    NAVY, LIGHT = colors.HexColor("#1a3a6b"), colors.HexColor("#eef2f8")
    day = DAYS[datetime.strptime(s["date"], "%Y-%m-%d").weekday()]

    def grid(rows, widths, head=True):
        """جدول RTL: العمود الأول أقصى اليمين"""
        data = [[_para(str(x), S["sc" if head and r == 0 else "s"], w) for x, w in zip(reversed(row), reversed(widths))] for r, row in enumerate(rows)]
        t = Table(data, colWidths=list(reversed(widths)), repeatRows=1 if head else 0)
        st = [("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9aa7bd")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
        if head:
            st.append(("BACKGROUND", (0, 0), (-1, 0), LIGHT))
        t.setStyle(TableStyle(st))
        return t

    def story(W):
        P = lambda x, k="p": _para(x, S[k], W)
        out = [P(f"محضر اجتماع {c['name']}", "t"),
               P(f"الجلسة {KINDS.get(s['kind'], '')} رقم ({s['number']}) للعام الجامعي {s['year']}" + (" — مسودة غير معتمدة" if s["status"] != "approved" else ""), "c")]
        if s.get("title"):
            out.append(P(s["title"], "c"))
        out.append(Spacer(1, 6))
        when = f"{day} {hdate(s['date'])}" + (f" — من {s['start_time']}" if s.get("start_time") else "") + (f" إلى {s['end_time']}" if s.get("end_time") else "")
        out.append(grid([["التاريخ والوقت", when, "المكان", (s.get("place") or "—") + (" (عن بُعد)" if s.get("remote") else "")],
                         ["رئيس الجلسة", s.get("chair_name") or "—", "أمين السر", s.get("secretary_name") or "—"]], [W * .17, W * .33, W * .15, W * .35], head=False))
        out += [Spacer(1, 4), P(f"النصاب: الأعضاء {q['members']} · الحاضرون {q['present']} · المطلوب {q['required']} — " + ("النصاب مكتمل" if q["met"] else "انعقدت دون اكتمال النصاب"), "s")]

        out.append(P("أولاً: الحضور", "hb"))
        rows = [["م", "الاسم", "الصفة", "الحضور", "ملاحظات"]]
        for n, a in enumerate(s.get("attendance") or [], 1):
            who = ROLES.get(a["role"], "عضو") + (f" — {a['title']}" if a.get("title") else "")
            note = (f"أناب عنه: {a['delegate_name']}" if a["status"] == "delegate" and a.get("delegate_name") else "") + (f" {a['note']}" if a.get("note") else "")
            rows.append([n, a["name"], who, ATT.get(a["status"], ""), note.strip() or "—"])
        out.append(grid(rows, [W * .06, W * .30, W * .28, W * .16, W * .20]))
        if s.get("guests"):
            out += [Spacer(1, 4), P("المدعوون من خارج المجلس (لا يُحتسبون في النصاب): " + "، ".join(g["name"] + (f" ({g['title']})" if g.get("title") else "") for g in s["guests"]), "s")]

        items = s.get("items") or []
        out.append(P("ثانياً: جدول الأعمال", "hb"))
        out += [P(f"{i['order']}. {i['title']}" + (f" — مقدّم البند: {i['presenter']}" if i.get("presenter") else "")) for i in items]

        out.append(P("ثالثاً: المداولات والقرارات", "hb"))
        rat = s.get("ratification") or {}
        for i in items:
            blk = [P(f"البند ({i['order']}): {i['title']}", "h")]
            if i.get("carried_from"):
                blk.append(P(f"مرحَّل من الجلسة رقم ({i['carried_from']['number']}) بتاريخ {hdate(i['carried_from']['date'])}.", "s"))
            if i.get("referred_from"):
                rf = i["referred_from"]
                blk.append(P(f"مُحال من {rf['council_name']} (الجلسة رقم {rf['number']} بتاريخ {hdate(rf['date'])}) ونصّه:\n{rf.get('text', '')}", "s"))
            if i.get("reopens"):
                ro = i["reopens"]
                blk.append(P(f"إعادة نظر في القرار" + (f" رقم ({ro['decision_no']})" if ro.get("decision_no") else "") + f" الصادر في الجلسة رقم ({ro.get('number')}) بتاريخ {hdate(ro.get('date'))}، ونصّه:\n{ro.get('text', '')}", "s"))
            if i["kind"] == "ratify" and rat.get("status"):
                blk.append(P("صادق المجلس على محضر الجلسة السابقة كما هو." if rat["status"] == "as_is" else f"صادق المجلس على محضر الجلسة السابقة مع التعديلات الآتية:\n{rat.get('amendments', '')}"))
            if i.get("discussion"):
                blk += [P("المداولات:", "s"), P(i["discussion"])]
            if i.get("decision"):
                no = f" رقم ({i['decision_no']}) لسنة {s['year']}" if i.get("decision_no") else ""
                extra = [x for x in [REOPEN.get(i.get("reopen_effect")) if i.get("reopens") else "", OUT.get(i.get("outcome")), _vote(i.get("vote") or {}), f"الجهة المكلّفة بالتنفيذ: {i['assignee']}" if i.get("assignee") else "",
                                     f"موعد التنفيذ: {i['due_date']}" if i.get("due_date") else "", f"أُحيل إلى: {i['referred_to']}" if i.get("referred_to") else ""] if x]
                box = Table([[[_para(f"القرار{no}:", S["h"], W - 16), _para(i["decision"], S["p"], W - 16)] + ([_para(" · ".join(extra), S["s"], W - 16)] if extra else [])]], colWidths=[W])
                box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, NAVY), ("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
                blk += [Spacer(1, 3), box]
                for r in (i.get("vote") or {}).get("reservations") or []:
                    blk.append(P(f"تحفّظ — {r['name']}: {r['text']}", "s"))
            elif i.get("outcome"):
                blk.append(P(f"النتيجة: {OUT.get(i['outcome'], '')}" + (f" — إلى: {i['referred_to']}" if i.get("referred_to") else ""), "s"))
            out += [KeepTogether(blk[:2]), *blk[2:], Spacer(1, 5)]

        dec = [i for i in items if i.get("decision")]
        if dec or s.get("general_decisions"):
            out.append(P("رابعاً: خلاصة القرارات", "hb"))
            if dec:
                out.append(grid([["رقم القرار", "البند", "نص القرار", "جهة التنفيذ"]] + [[i.get("decision_no") or "—", i["order"], i["decision"], i.get("assignee") or "—"] for i in dec],
                                [W * .16, W * .08, W * .54, W * .22]))
            if s.get("general_decisions"):
                out += [Spacer(1, 4), P("قرارات وتوصيات عامة:", "h"), P(s["general_decisions"])]

        if s.get("ratified"):
            r = s["ratified"]
            out += [Spacer(1, 4), P(f"صُودق على هذا المحضر في الجلسة رقم ({r['number']}) بتاريخ {hdate(r['date'])}" + (" مع تعديلات." if r["status"] == "amended" else "."), "s")]

        sg, cw = s.get("signatures") or {}, W / 2 - 12
        def cell(role, label, name):
            x = sg.get(role) or {}
            body = [_para(label, S["c"], cw)]
            try:
                body.append(_pimg(base64.b64decode(x["image"]), 18 * mm, cw) if x.get("image") else Spacer(1, 18 * mm))
            except Exception:
                body.append(Spacer(1, 18 * mm))
            body += [_para("______________________", S["c"], cw), _para(x.get("name") or name or "", S["c"], cw)]
            if x:
                body.append(_para(f"وُقّع إلكترونياً في {x['at'][:10]}", S["sc"], cw))
            return body
        t = Table([[cell("chair", "رئيس المجلس", s.get("chair_name")), cell("secretary", "أمين السر", s.get("secretary_name"))]], colWidths=[W / 2, W / 2])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
        out += [Spacer(1, 14), KeepTogether([t])]
        if s["status"] == "approved":
            out.append(P(f"اعتُمد المحضر بتاريخ {str(s.get('approved_at') or '')[:10]}" + (" — النسخة الورقية الموقّعة محفوظة في النظام." if s.get("approval_mode") == "paper" else " — بتوقيع إلكتروني."), "sc"))
        for a in s.get("addenda") or []:
            out += [Spacer(1, 10), P(f"ملحق رقم ({a['no']}) بمحضر الجلسة" + (f": {a['title']}" if a.get("title") else ""), "hb"), P(a["text"]),
                    P(f"أضافه رئيس المجلس {a['by']} ووقّعه إلكترونياً بتاريخ {a['at'][:10]} — لا يغيّر نص المحضر الأصلي.", "s")]
        return out

    return _doc(story, f"محضر {c['name']} — جلسة {s['number']}", lh)


def extract_pdf(s: dict, c: dict, i: dict, lh: dict) -> bytes:
    """مستخرج قرار منفرد من محضر معتمد — يُرسل للجهة المكلّفة بالتنفيذ"""
    from reportlab.lib import colors
    from reportlab.platypus import Spacer, Table, TableStyle
    S = _styles()

    def story(W):
        P = lambda x, k="p": _para(x, S[k], W)
        out = [P("مستخرج قرار", "t"), P(f"{c['name']} — الجلسة {KINDS.get(s['kind'], '')} رقم ({s['number']}) للعام الجامعي {s['year']} المنعقدة بتاريخ {hdate(s['date'])}", "c"), Spacer(1, 10)]
        if i.get("assignee"):
            out += [P(f"إلى: {i['assignee']}", "h"), Spacer(1, 4)]
        out += [P(f"الموضوع: {i['title']}", "h"), Spacer(1, 4),
                P(f"اطّلع {c['name']} في جلسته المشار إليها على البند رقم ({i['order']}) من جدول الأعمال، وبعد المداولة قرر الآتي:"), Spacer(1, 6)]
        box = Table([[[_para(f"القرار رقم ({i.get('decision_no') or '—'}) لسنة {s['year']}", S["h"], W - 16), _para(i["decision"], S["p"], W - 16)]]], colWidths=[W])
        box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#1a3a6b")), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef2f8")),
                                 ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
        out += [box, Spacer(1, 6)]
        v = _vote(i.get("vote") or {})
        if v:
            out.append(P(v, "p"))
        if i.get("due_date"):
            out.append(P(f"موعد التنفيذ: {i['due_date']}"))
        out += [Spacer(1, 6), P("للتكرم بالاطلاع واتخاذ ما يلزم لتنفيذ القرار، وإفادة أمانة سر المجلس بما تم."), Spacer(1, 26)]
        cw = W / 2
        t = Table([[[_para("رئيس المجلس", S["c"], cw), Spacer(1, 30), _para(s.get("chair_name") or "", S["c"], cw)],
                    [_para("أمين السر", S["c"], cw), Spacer(1, 30), _para(s.get("secretary_name") or "", S["c"], cw)]]], colWidths=[cw, cw])
        out.append(t)
        return out

    return _doc(story, f"مستخرج قرار — {c['name']}", lh)

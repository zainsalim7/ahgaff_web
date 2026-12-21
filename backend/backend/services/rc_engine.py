"""🎓 محرّك مركز النتائج — السعي ← الأهلية ← الدور الأول ← الثاني ← الاستثنائي (دوال خالصة بلا قاعدة بيانات)"""
from typing import Optional

ABSENT = "غ"
DEFAULT_SCALE = [{"min": 90, "label": "ممتاز"}, {"min": 80, "label": "جيد جداً"}, {"min": 65, "label": "جيد"},
                 {"min": 50, "label": "مقبول"}, {"min": 0, "label": "راسب"}]
DEFAULTS = {"coursework_max": 40, "coursework_pass_pct": 40, "exam_pass_pct": 50, "pass_mark": 50, "second_cap": 50, "exceptional_cap": 50, "second_full_deduct_pct": 10,
            "r1_repeat_pct": 50, "r1_dismiss_pct": 75, "blank_as_zero": False, "grade_scale": DEFAULT_SCALE}
FIELDS = {"coursework": "السعي", "first_exam": "الدور الأول", "second_exam": "الدور الثاني", "exceptional_exam": "الدور الاستثنائي"}
ATT_BLOCK = ("candidate", "deprived")


def field_max(field: str, cfg: dict) -> float:
    return {"coursework": cfg["coursework_max"], "first_exam": 100 - cfg["coursework_max"]}.get(field, 100)


def parse_mark(v, mx: float, allow_absent: bool):
    """→ (القيمة, خطأ) · فارغ = None · «غ» = غائب عن الامتحان"""
    if v is None or str(v).strip() in ("", "-", "—", "–", "ـ"):
        return None, None
    s = str(v).strip().replace("٫", ".").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if s in (ABSENT, "غائب", "غ."):
        return (ABSENT, None) if allow_absent else (None, "السعي لا يقبل «غ»")
    try:
        n = float(s)
    except ValueError:
        return None, "قيمة غير رقمية"
    if n < 0 or n > mx:
        return None, f"الدرجة خارج المدى (0 – {mx:g})"
    return (int(n) if n.is_integer() else round(n, 2)), None


def letter(v, cfg: dict) -> Optional[str]:
    if not isinstance(v, (int, float)):
        return None
    for g in sorted(cfg.get("grade_scale") or DEFAULT_SCALE, key=lambda x: -x["min"]):
        if v >= g["min"]:
            return g["label"]
    return None


def _num(v):
    return v if isinstance(v, (int, float)) else None


def fmt(v) -> Optional[str]:
    if not isinstance(v, (int, float)):
        return None
    return str(int(v)) if float(v).is_integer() else f"{v:.2f}".rstrip("0").rstrip(".")


def no_cw(m: dict, cfg: dict) -> dict:
    """مقرر بلا سعي (درجة السعي 0 والامتحان من 100): السعي صفر حكماً فلا يُنتظر رصده"""
    return {**m, "coursework": 0} if cfg.get("coursework_max") == 0 and m.get("coursework") is None else m


def compute(m: dict, cfg: dict, att: dict, decs: dict) -> dict:
    """m: درجات الطالب · att: ملف الغياب من absence_engine · decs: {second_uncapped, exceptional}"""
    pm, cwm = cfg["pass_mark"], cfg["coursework_max"]
    g = {k: v for k, v in (m.get("grace") or {}).items() if k in FIELDS and isinstance(v, (int, float)) and v}
    if g:
        m = {**m, **{k: round(min(m[k] + v, field_max(k, cfg)), 2) for k, v in g.items() if _num(m.get(k)) is not None}}
    cw, f1, s2, x3 = (m.get(k) for k in ("coursework", "first_exam", "second_exam", "exceptional_exam"))
    cw_need = round(cwm * cfg["coursework_pass_pct"] / 100, 2)
    cw_ok = _num(cw) is not None and cw >= cw_need
    att_status = (att or {}).get("status", "excellent")
    outcome = (att or {}).get("outcome") or "first"
    # استثناء الأهلية (دور أول) يغلب حالة الحضور (مرشح/محروم) — وإلا يبقى الحكم بالحضور كما هو
    att_ok = outcome == "first" and (bool((att or {}).get("eligibility_override")) or att_status not in ATT_BLOCK)
    blocked = outcome in ("repeat", "dismiss")
    reasons = []
    if cw is None:
        if att_ok:
            reasons.append("لم يُرصد السعي")
    elif not cw_ok:
        reasons.append(f"السعي أقل من {fmt(cw_need)}")
    if not att_ok:
        reasons.append({"repeat": "إعادة المقرر (تجاوز حد الإعادة للغياب)", "dismiss": "فصل (تجاوز حد الفصل للغياب)"}.get(outcome)
                       or ("محروم بقرار المجلس — دور ثانٍ" if att_status == "deprived" else "دور ثانٍ (تجاوز حد الغياب)"))
    eligible = cw_ok and att_ok
    r = {"cw_need": cw_need, "cw_ok": cw_ok, "att_ok": att_ok, "att_status": att_status, "eligible": eligible,
         "att_eligibility": "مؤهل بالحضور" if att_ok else {"repeat": "إعادة بالغياب", "dismiss": "فصل بالغياب"}.get(outcome, "دور ثانٍ بالغياب"),
         "att_outcome": outcome,
         "eligibility": "مؤهل" if eligible else ("بانتظار السعي" if cw is None and att_ok else "غير مؤهل"), "reasons": reasons,
         "need_first": None, "total1": None, "pass1": None,
         "in_second": False, "pass2": None, "final2": None, "in_exc": False, "pass3": None, "final3": None, "grace": g}
    if eligible:
        # النجاح في الأول: نصف درجة الامتحان + تعويض ما نقص السعي عن نصف درجته
        p = cfg.get("exam_pass_pct", 50) / 100
        r["need_first"] = round((100 - cwm) * p + max(0, cwm * p - cw), 2)
    if eligible and f1 is not None:
        r["total1"] = round(cw + (_num(f1) or 0), 2)
        r["pass1"] = _num(f1) is not None and f1 >= r["need_first"]
    r["in_second"] = not blocked and (not att_ok or (cw is not None and not cw_ok) or r["pass1"] is False)
    unc = decs.get("second_uncapped")
    if r["in_second"] and s2 is not None:
        r["pass2"] = _num(s2) is not None and s2 >= pm
        # قرار المجلس: درجة كاملة (مع خصم النسبة المقررة إن وُجد)
        ded = float(unc.get("deduct_pct") or 0) if isinstance(unc, dict) else 0
        r["final2"] = (round(s2 * (1 - ded / 100), 2) if unc else min(s2, cfg["second_cap"])) if r["pass2"] else 0
    exc = decs.get("exceptional")
    r["in_exc"] = bool(exc) and r["pass2"] is False
    if r["in_exc"] and x3 is not None:
        r["pass3"] = _num(x3) is not None and x3 >= pm
        capped = exc.get("capped", True)
        r["final3"] = (min(x3, cfg["exceptional_cap"]) if capped else x3) if _num(x3) is not None else 0
    if blocked:
        r.update(final=0, stage="failed", result="راسب", letter={"repeat": "إعادة المقرر", "dismiss": "فصل"}[outcome])
        return r
    if r["pass1"]:
        r.update(final=r["total1"], stage="first", result="ناجح")
    elif r["pass2"]:
        r.update(final=r["final2"], stage="second", result="ناجح")
    elif r["pass3"]:
        r.update(final=r["final3"], stage="tasfiya", result="ناجح")
    elif cw is None and att_ok:
        r.update(final=None, stage="pending", result="بانتظار السعي")
    elif eligible and f1 is None:
        r.update(final=None, stage="pending", result="بانتظار الدور الأول")
    elif r["in_second"] and s2 is None:
        r.update(final=None, stage="pending", result="بانتظار الدور الثاني")
    elif r["in_exc"] and x3 is None:
        r.update(final=None, stage="pending", result="بانتظار الدور الاستثنائي")
    else:
        last = r["final3"] if r["in_exc"] else r["final2"]
        r.update(final=last if last is not None else r["total1"], stage="failed", result="راسب")
    r["letter"] = letter(r["final"], cfg) if r["stage"] != "pending" else None
    return r


POINT_SCALE = [(4.5, "أ"), (4.0, "ب"), (3.25, "ج"), (2.5, "د")]


def points(total) -> Optional[float]:
    return round(total / 20, 2) if isinstance(total, (int, float)) else None


def points_letter(p) -> Optional[str]:
    if not isinstance(p, (int, float)):
        return None
    return next((l for m, l in POINT_SCALE if p >= m), "هـ")


def need(m: dict, cfg: dict, r: dict):
    """ما ينقص المقرر الراسب لينجح في آخر دور رُصد: (الخانة, المقدار) أو None — الغياب لا تعالجه الدرجات"""
    if r.get("att_outcome") in ("repeat", "dismiss") or r.get("result") == "ناجح":
        return None
    g = m.get("grace") or {}
    eff = lambda k: (_num(m.get(k)) or 0) + (g.get(k) or 0) if _num(m.get(k)) is not None else None
    cw, f1, s2, x3 = (eff(k) for k in ("coursework", "first_exam", "second_exam", "exceptional_exam"))
    if r["in_exc"] and x3 is not None and r["pass3"] is False:
        k, n = "exceptional_exam", cfg["pass_mark"] - x3
    elif r["in_second"] and s2 is not None and r["pass2"] is False and not (r["in_exc"] and x3 is None):
        k, n = "second_exam", cfg["pass_mark"] - s2
    elif r["pass1"] is False and s2 is None and f1 is not None:
        k, n = "first_exam", r["need_first"] - f1
    elif r["att_ok"] and cw is not None and not r["cw_ok"] and f1 is None and s2 is None:
        k, n = "coursework", r["cw_need"] - cw
    else:
        return None
    n = round(n, 2)
    base = eff(k) or 0
    if n <= 0 or base + n > field_max(k, cfg):
        return None
    return k, n

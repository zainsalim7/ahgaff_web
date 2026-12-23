"""📊 مركز الإحصاء: جداول إحصائية من واقع بيانات النظام (قراءة فقط) + بطاقة بيانات أكاديمية إضافية للكادر تُحفظ في مجموعة المركز.
لا يعدّل الطلاب ولا سجل الموظفين ولا مركز النتائج."""
import io
from datetime import datetime, timezone
from urllib.parse import quote

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import StreamingResponse

from .assistant_tools import _server
from .deps import export_stamp, get_current_user, get_db, has_permission, log_activity

router = APIRouter(tags=["مركز الإحصاء"])
VIEW, MANAGE = "view_stats_center", "manage_stats_center"
ORD = {1: "الأول", 2: "الثاني", 3: "الثالث", 4: "الرابع", 5: "الخامس", 6: "السادس", 7: "السابع", 8: "الثامن"}
ST_AR = {"active": "مستمر", "repeat": "إعادة", "frozen": "مجمَّد", "expelled": "مفصول", "withdrawn": "منسحب", "graduated": "متخرج"}
ST_ALIAS = {"repeater": "repeat", "suspended": "frozen", "dismissed": "expelled"}
ENROLLED, REGULAR, DROPPED = ("active", "repeat", "frozen"), ("active", "repeat"), ("expelled", "withdrawn")
QUALS = ["دكتوراه", "ماجستير", "دبلوم عالي", "بكالوريوس / ليسانس", "دبلوم", "ثانوية", "أخرى"]
TITLES = ["أستاذ", "أستاذ مشارك", "أستاذ مساعد", "مدرس", "معيد", "فني"]
AFFIL = ["منتمٍ للجامعة", "منتدب من جهة أخرى", "متعاون"]
JOB = ["مستمر", "منتدب", "متفرغ علمياً", "منقطع", "متقاعد", "متوفى", "إنهاء خدمة"]
CONTRACT = {"permanent": "ثابت", "part_time": "متفرغ جزئي", "contract": "متعاقد", "hourly": "متعاقد", "visiting": "متعاقد"}
CAT = {"academic": "أكاديمي", "administrative": "إداري", "technical": "فني", "service": "خدمات مساندة"}
PROFILE = (("qualification_level", "المؤهل", QUALS), ("academic_title", "اللقب العلمي", TITLES), ("affiliation", "صفة الانتماء", AFFIL), ("job_status", "الحالة الوظيفية", JOB),
           ("exact_specialization", "التخصص الدقيق", None), ("qualification_date", "تاريخ الحصول على المؤهل", None), ("qualification_university", "الجامعة المتخرج منها", None),
           ("qualification_country", "بلد التخرج", None), ("birth_place", "محل الميلاد", None), ("home_institution", "جهة الانتداب / الجامعة الأم", None))
NA = "غير محدد"


def _need(user: dict, perm: str = VIEW):
    if user.get("role") != "admin" and not has_permission(user, perm) and not (perm == VIEW and has_permission(user, MANAGE)):
        raise HTTPException(status_code=403, detail="غير مصرح لك — يلزم صلاحية مركز الإحصاء")


def _g(v) -> str:
    v = str(v or "").strip().lower()
    return "m" if v in ("male", "m", "ذكر", "ذ") else "f" if v in ("female", "f", "أنثى", "انثى", "إ") else ""


def _foreign(n) -> bool:
    n = str(n or "").strip()
    return bool(n) and not n.startswith("يمن")


def _status(s: dict) -> str:
    return ST_ALIAS.get(s.get("status"), s.get("status")) or ("graduated" if s.get("is_alumni") else "active" if s.get("is_active", True) is not False else "frozen")


def _lvl(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _h(t, cs=1, rs=1):
    return {"t": t, "cs": cs, "rs": rs}


def _leaves(head: list) -> list:
    if len(head) == 1:
        return [h["t"] for h in head[0]]
    out, sub = [], iter(head[1])
    for h in head[0]:
        out += [h["t"]] if h["rs"] > 1 else [f"{h['t']} — {next(sub)['t']}" for _ in range(h["cs"])]
    return out


def _table(key, title, head, rows, labels, note="", total=True):
    tot = None
    if total and rows:
        tot = ["الإجمالي"] + [""] * (labels - 1) + [sum((r[i]["v"] if isinstance(r[i], dict) else r[i]) or 0 for r in rows if isinstance(r[i] if not isinstance(r[i], dict) else r[i]["v"], (int, float)))
                                                    if any(isinstance(r[i]["v"] if isinstance(r[i], dict) else r[i], (int, float)) for r in rows) else "" for i in range(labels, len(rows[0]))]
    return {"key": key, "title": title, "head": head, "rows": rows, "labels": labels, "total": tot, "note": note, "cols": _leaves(head)[labels:]}


# ───────────────────────── الطلبة ─────────────────────────
async def _student_ctx(db, user, faculty_id: str = ""):
    scope = await _server().get_user_scope_filter(user, "students")
    q = {"$and": [scope, {"faculty_id": faculty_id}]} if (scope and faculty_id) else (scope or ({"faculty_id": faculty_id} if faculty_id else {}))
    studs = await db.students.find(q, {"full_name": 1, "student_id": 1, "department_id": 1, "faculty_id": 1, "level": 1, "status": 1, "is_active": 1, "is_alumni": 1,
                                       "gender": 1, "nationality": 1, "enrollment_year": 1, "graduation_date": 1}).to_list(200000)
    deps = {str(d["_id"]): d async for d in db.departments.find({}, {"name": 1, "faculty_id": 1})}
    facs = {str(f["_id"]): (f.get("name") or "").strip() async for f in db.faculties.find({}, {"name": 1})}
    for s in studs:
        d = deps.get(s.get("department_id")) or {}
        s["_st"], s["_lvl"], s["_g"] = _status(s), _lvl(s.get("level")), _g(s.get("gender"))
        s["_dep"], s["_fac"] = (d.get("name") or "بلا قسم").strip(), facs.get(d.get("faculty_id") or s.get("faculty_id")) or "بلا كلية"
    return studs


BUCKETS = {"enrolled": lambda s: s["_st"] in ENROLLED, "regular": lambda s: s["_st"] in REGULAR, "dropped": lambda s: s["_st"] in DROPPED, "frozen": lambda s: s["_st"] == "frozen",
           "st_active": lambda s: s["_st"] == "active", "st_repeat": lambda s: s["_st"] == "repeat", "st_expelled": lambda s: s["_st"] == "expelled", "st_withdrawn": lambda s: s["_st"] == "withdrawn",
           "male": lambda s: s["_st"] in ENROLLED and s["_g"] == "m", "female": lambda s: s["_st"] in ENROLLED and s["_g"] == "f",
           "nogender": lambda s: s["_st"] in ENROLLED and not s["_g"], "foreign": lambda s: s["_st"] in ENROLLED and _foreign(s.get("nationality")),
           "yemeni": lambda s: s["_st"] in ENROLLED and not _foreign(s.get("nationality"))}


async def _results(db, user, pairs: list) -> dict:
    """(قسم، مستوى) → ناجحون/راسبون/لم تكتمل من مركز النتائج للفصل النشط"""
    from services import schedule_scope as _ss
    from .rc_summaries import _students
    sem, out = _ss.current(), {}
    if not sem:
        return out
    for dep, lvl in pairs:
        try:
            _, rows = await _students(db, user, dep, lvl, sem)
        except Exception:  # noqa: BLE001
            continue
        if rows:
            out[(dep, lvl)] = {"pass": sum(1 for r in rows if r["status"] == "pass"), "fail": sum(1 for r in rows if r["status"] in ("failed", "repeat", "dismiss")),
                               "pending": sum(1 for r in rows if r["status"] not in ("pass", "failed", "repeat", "dismiss"))}
    return out


def _cell(n, **f):
    return {"v": n, "f": f} if n else 0


async def _student_tables(db, user, faculty_id: str, with_results: bool) -> list:
    studs = await _student_ctx(db, user, faculty_id)
    live = [s for s in studs if s["_st"] != "graduated"]
    out = []
    # 1) الانضباط
    grp = {}
    for s in live:
        grp.setdefault((s["_fac"], s["_dep"], s["_lvl"], s.get("department_id") or ""), []).append(s)
    res = await _results(db, user, sorted({(k[3], k[2]) for k in grp if k[3] and k[2]})) if with_results else {}
    rows = []
    for (fac, dep, lvl, did), lst in sorted(grp.items(), key=lambda x: x[0][:3]):
        r = res.get((did, lvl))
        rows.append([fac, dep, ORD.get(lvl, str(lvl) if lvl else NA)] + [_cell(sum(1 for s in lst if BUCKETS[b](s)), department_id=did, level=lvl, bucket=b) for b in ("enrolled", "regular", "dropped", "frozen")]
                    + ([r["pass"], r["fail"], r["pending"]] if r else ["—", "—", "—"] if with_results else []))
    head = [[_h("الكلية"), _h("القسم / التخصص"), _h("المستوى"), _h("المقيدون"), _h("منتظمون"), _h("منقطعون"), _h("موقفو قيد")] + ([_h("ناجحون"), _h("راسبون"), _h("لم تكتمل نتيجته")] if with_results else [])]
    out.append(_table("s_discipline", "انضباط الطلبة على مستوى الكليات والأقسام والمستويات", head, rows, 3,
                      "المقيدون = مستمر + إعادة + مجمَّد · منتظمون = مستمر + إعادة · منقطعون = مفصول (ومنسحب إن وُجد) · موقفو قيد = مجمَّد."
                      + (" الناجحون والراسبون من مركز النتائج للفصل النشط؛ «—» = لا نتائج لهذا المستوى." if with_results else "")))
    # 1ب) حسب الحالة المسجَّلة
    rows = [[fac, dep, ORD.get(lvl, str(lvl) if lvl else NA)] + [_cell(sum(1 for s in lst if BUCKETS[b](s)), department_id=did, level=lvl, bucket=b) for b in ("enrolled", "st_active", "st_repeat", "frozen", "st_expelled", "st_withdrawn")]
            for (fac, dep, lvl, did), lst in sorted(grp.items(), key=lambda x: x[0][:3])]
    out.append(_table("s_status", "الطلبة حسب الحالة على مستوى الكليات والأقسام والمستويات", [[_h("الكلية"), _h("القسم / التخصص"), _h("المستوى"), _h("المقيدون"), _h("مستمر"), _h("إعادة"), _h("مجمَّد"), _h("مفصول"), _h("منسحب")]], rows, 3,
                      "المقيدون = مستمر + إعادة + مجمَّد. المتخرجون غير محسوبين. الأعداد من حالة الطالب المسجَّلة في النظام لحظة فتح الجدول."))
    # 2) المقيدون حسب الجنس والجنسية
    grp = {}
    for s in live:
        if s["_st"] in ENROLLED:
            grp.setdefault((s["_fac"], s["_dep"], s.get("department_id") or ""), []).append(s)
    rows = [[fac, dep] + [_cell(sum(1 for s in lst if BUCKETS[b](s)), department_id=did, bucket=b) for b in ("male", "female", "nogender", "enrolled", "yemeni", "foreign")]
            for (fac, dep, did), lst in sorted(grp.items())]
    out.append(_table("s_gender", "الطلبة المقيدون حسب الجنس والجنسية", [[_h("الكلية"), _h("القسم / التخصص"), _h("ذكور"), _h("إناث"), _h("الجنس غير مسجَّل"), _h("الإجمالي"), _h("يمنيون"), _h("وافدون")]], rows, 2,
                      "«يمنيون» يشمل من لم تُسجَّل جنسيته."))
    # 3) الوافدون حسب الجنسية
    grp = {}
    for s in live:
        if BUCKETS["foreign"](s):
            k = (s["_fac"], s["_dep"], str(s.get("nationality")).strip())
            g = grp.setdefault(k, [0, 0, 0])
            g[0 if s["_g"] == "m" else 1 if s["_g"] == "f" else 2] += 1
    rows = [[fac, dep, nat, g[0], g[1], g[2], sum(g)] for (fac, dep, nat), g in sorted(grp.items())]
    out.append(_table("s_foreign", "الطلبة الوافدون المقيدون حسب الجنسية", [[_h("الكلية"), _h("القسم / التخصص"), _h("الجنسية"), _h("ذكور"), _h("إناث"), _h("الجنس غير مسجَّل"), _h("الإجمالي")]], rows, 3))
    # 4) المقبولون حسب سنة الالتحاق
    years = sorted({str(s.get("enrollment_year")).strip() for s in studs if str(s.get("enrollment_year") or "").strip()})[-4:]
    grp = {}
    for s in studs:
        y = str(s.get("enrollment_year") or "").strip()
        if y in years:
            grp.setdefault((s["_fac"], s["_dep"]), {}).setdefault(y, 0)
            grp[(s["_fac"], s["_dep"])][y] += 1
    rows = [[fac, dep] + [g.get(y, 0) for y in years] + [sum(g.values())] for (fac, dep), g in sorted(grp.items())]
    out.append(_table("s_accepted", "الطلبة حسب سنة الالتحاق (آخر أربع سنوات مسجَّلة)", [[_h("الكلية"), _h("القسم / التخصص")] + [_h(y) for y in years] + [_h("الإجمالي")]], rows, 2,
                      "يشمل كل من له سجل في النظام بسنة الالتحاق تلك (بمن فيهم المتخرجون والمفصولون). من لم يُسجَّل في النظام لا يظهر."))
    # 5) المتخرجون
    grp = {}
    for s in studs:
        if s["_st"] == "graduated":
            y = str(s.get("graduation_date") or "")[:4] or NA
            grp.setdefault((s["_fac"], s["_dep"], y), [0, 0, 0])[0 if s["_g"] == "m" else 1 if s["_g"] == "f" else 2] += 1
    rows = [[fac, dep, y, g[0], g[1], g[2], sum(g)] for (fac, dep, y), g in sorted(grp.items())]
    out.append(_table("s_graduates", "الطلبة المتخرجون حسب سنة التخرج", [[_h("الكلية"), _h("القسم / التخصص"), _h("سنة التخرج"), _h("ذكور"), _h("إناث"), _h("الجنس غير مسجَّل"), _h("الإجمالي")]], rows, 3,
                      "من سُجّل تخرجه في النظام فقط."))
    n = len([s for s in live if s["_st"] in ENROLLED])
    miss = {"الجنس": sum(1 for s in live if s["_st"] in ENROLLED and not s["_g"]), "الجنسية": sum(1 for s in live if s["_st"] in ENROLLED and not str(s.get("nationality") or "").strip())}
    return out, {"total": n, "missing": miss}


@router.get("/stats-center/students")
async def students_tables(faculty_id: str = "", results: bool = False, key: str = "", current_user: dict = Depends(get_current_user)):
    _need(current_user)
    tables, comp = await _student_tables(get_db(), current_user, faculty_id, results and key in ("", "s_discipline"))
    return {"tables": [t for t in tables if not key or t["key"] == key], "completeness": comp}


@router.get("/stats-center/students/names")
async def student_names(bucket: str, department_id: str = "", level: int = 0, current_user: dict = Depends(get_current_user)):
    _need(current_user)
    if bucket not in BUCKETS:
        raise HTTPException(status_code=400, detail="تصنيف غير معروف")
    studs = await _student_ctx(get_db(), current_user)
    rows = [s for s in studs if (s.get("department_id") or "") == department_id and (not level or s["_lvl"] == level) and BUCKETS[bucket](s)]
    return [{"name": s.get("full_name", ""), "reg_no": s.get("student_id", ""), "level": s["_lvl"], "status": ST_AR.get(s["_st"], s["_st"]), "nationality": s.get("nationality") or ""}
            for s in sorted(rows, key=lambda x: x.get("full_name", ""))]


# ───────────────────────── الكادر ─────────────────────────
async def _staff(db, user) -> list:
    scope = await _server().get_user_scope_filter(user, "departments")
    allowed = {str(d["_id"]) async for d in db.departments.find(scope, {"_id": 1})} if scope else None
    deps = {str(d["_id"]): d async for d in db.departments.find({}, {"name": 1, "faculty_id": 1})}
    facs = {str(f["_id"]): (f.get("name") or "").strip() async for f in db.faculties.find({}, {"name": 1})}
    units = {str(u["_id"]): u.get("name", "") async for u in db.org_units.find({}, {"name": 1})}
    teachers = {str(t["_id"]): t async for t in db.teachers.find({}, {"department_id": 1, "faculty_id": 1, "academic_title": 1})}
    out = []
    async for e in db.employees.find({"is_deleted": {"$ne": True}}):
        eid = str(e["_id"])
        t = teachers.get(str(e.get("teacher_id") or "")) or {}
        if allowed is not None and t.get("department_id") not in allowed:
            continue
        d = deps.get(t.get("department_id")) or {}
        out.append({"id": eid, "employee_no": e.get("employee_no", ""), "full_name": e.get("full_name", ""), "category": e.get("category") or "", "category_ar": CAT.get(e.get("category"), e.get("category") or NA),
                    "faculty": facs.get(d.get("faculty_id") or t.get("faculty_id")) or units.get(str(e.get("org_unit_id") or "")) or "بلا وحدة", "department": (d.get("name") or "").strip(),
                    "gender": _g(e.get("gender")), "nationality": e.get("nationality") or "", "birth_date": e.get("birth_date") or "", "hire_date": e.get("hire_date") or "",
                    "contract": CONTRACT.get(e.get("contract_type"), NA), "hr_status": e.get("status") or "", "phone": e.get("phone") or "", "specialization": e.get("specialization") or "",
                    "job_title": e.get("job_title") or "", "qualification_text": e.get("qualification") or "",
                    "qualification_level": e.get("qualification_level") or "", "academic_title": e.get("academic_rank") or "", "affiliation": e.get("affiliation") or "", "job_status": _job_status(e),
                    **{k: e.get(k) or "" for k in ("exact_specialization", "qualification_date", "qualification_university", "qualification_country", "birth_place", "home_institution")}})
    return sorted(out, key=lambda x: (x["category"] != "academic", x["faculty"], x["department"], x["full_name"]))


def _job_status(e: dict) -> str:
    """الحالة الوظيفية في تقرير الوزارة مشتقة من حالة الموظف في الشؤون الإدارية (لا إدخال ثانٍ)"""
    s = e.get("status")
    if s == "ended":
        return {"retirement": "متقاعد", "death": "متوفى"}.get(e.get("end_reason"), "إنهاء خدمة")
    return {"seconded": "منتدب", "sabbatical": "متفرغ علمياً", "suspended": "منقطع"}.get(s, "مستمر")


def _gcols(lst, pred):
    m, f = sum(1 for e in lst if pred(e) and e["gender"] == "m"), sum(1 for e in lst if pred(e) and e["gender"] == "f")
    return [m, f, sum(1 for e in lst if pred(e))]


def _staff_tables(staff: list) -> list:
    ac = [e for e in staff if e["category"] == "academic" and e["job_status"] not in ("متقاعد", "متوفى", "إنهاء خدمة")]
    ac_all = [e for e in staff if e["category"] == "academic"]
    grp = {}
    for e in ac:
        grp.setdefault((e["faculty"], e["department"] or "—"), []).append(e)
    keys = sorted(grp)
    sub = [_h(x) for _ in range(3) for x in ("ذ", "إ", "مج")]
    out = []
    q3 = (("دكتوراه", lambda e: e["qualification_level"] == "دكتوراه"), ("ماجستير", lambda e: e["qualification_level"] == "ماجستير"),
          ("بكالوريوس / ليسانس / فني", lambda e: e["qualification_level"] in ("بكالوريوس / ليسانس", "دبلوم عالي", "دبلوم", "ثانوية", "أخرى")))
    rows = [[f, d] + [x for _, p in q3 for x in _gcols(grp[(f, d)], p)] + [sum(1 for e in grp[(f, d)] if not e["qualification_level"]), len(grp[(f, d)])] for f, d in keys]
    out.append(_table("t_qual", "الكادر الأكاديمي حسب المؤهل والجنس", [[_h("الكلية", rs=2), _h("القسم", rs=2)] + [_h(n, cs=3) for n, _ in q3] + [_h("المؤهل غير مسجَّل", rs=2), _h("الإجمالي", rs=2)], sub], rows, 2,
                      "«مج» يشمل من لم يُسجَّل جنسه. لا يشمل المتقاعدين والمتوفين ومن أُنهيت خدمتهم."))
    c3 = [(n, (lambda e, n=n: e["contract"] == n)) for n in ("ثابت", "متفرغ جزئي", "متعاقد")]
    rows = [[f, d] + [x for _, p in c3 for x in _gcols(grp[(f, d)], p)] + [len(grp[(f, d)])] for f, d in keys]
    out.append(_table("t_contract", "الكادر الأكاديمي حسب نوع عقد العمل", [[_h("الكلية", rs=2), _h("القسم", rs=2)] + [_h(n, cs=3) for n, _ in c3] + [_h("الإجمالي", rs=2)], sub], rows, 2,
                      "نوع العقد من سجل الموظفين: دائم = ثابت · جزئي = متفرغ جزئي · متعاقد/بالساعة/متعاون = متعاقد."))
    rows = [[f, d] + [sum(1 for e in grp[(f, d)] if e["academic_title"] == t) for t in TITLES] + [sum(1 for e in grp[(f, d)] if not e["academic_title"]), len(grp[(f, d)])] for f, d in keys]
    out.append(_table("t_title", "الكادر الأكاديمي حسب اللقب العلمي", [[_h("الكلية"), _h("القسم")] + [_h(t) for t in TITLES] + [_h("اللقب غير مسجَّل"), _h("الإجمالي")]], rows, 2))
    rows = [[f, d] + [sum(1 for e in grp[(f, d)] if e["affiliation"] == t) for t in AFFIL] + [sum(1 for e in grp[(f, d)] if not e["affiliation"]), len(grp[(f, d)])] for f, d in keys]
    out.append(_table("t_affil", "الكادر الأكاديمي حسب صفة الانتماء", [[_h("الكلية"), _h("القسم")] + [_h(t) for t in AFFIL] + [_h("غير مسجَّل"), _h("الإجمالي")]], rows, 2))
    g2 = {}
    for e in ac_all:
        g2.setdefault((e["faculty"], e["department"] or "—"), []).append(e)
    rows = [[f, d, len(g2[(f, d)])] + [sum(1 for e in g2[(f, d)] if e["job_status"] == t) for t in JOB[::-1]] + [sum(1 for e in g2[(f, d)] if not e["job_status"])] for f, d in sorted(g2)]
    out.append(_table("t_job", "الحالات الوظيفية لأعضاء هيئة التدريس", [[_h("الكلية"), _h("القسم"), _h("الإجمالي")] + [_h(t) for t in JOB[::-1]] + [_h("غير مسجَّل")]], rows, 2))
    nat = {}
    for e in ac:
        if _foreign(e["nationality"]):
            nat.setdefault((e["faculty"], e["nationality"].strip()), []).append(e)
    rows = [[f, n] + _gcols(lst, lambda e: True) for (f, n), lst in sorted(nat.items())]
    out.append(_table("t_foreign", "الكادر الأكاديمي غير اليمني حسب الجنسية", [[_h("الكلية"), _h("الجنسية"), _h("ذكور"), _h("إناث"), _h("الإجمالي")]], rows, 2))
    ad = [e for e in staff if e["category"] != "academic"]
    g3 = {}
    for e in ad:
        g3.setdefault((e["category_ar"], e["qualification_level"] or NA), []).append(e)
    order = {q: i for i, q in enumerate(QUALS + [NA])}
    rows = [[c, q] + _gcols(g3[(c, q)], lambda e: e["contract"] == "ثابت") + _gcols(g3[(c, q)], lambda e: e["contract"] != "ثابت") + [len(g3[(c, q)])] for c, q in sorted(g3, key=lambda k: (k[0], order.get(k[1], 99)))]
    out.append(_table("t_admin", "الكادر الإداري والفني والخدمي حسب المؤهل ونوع العقد والجنس", [[_h("الفئة", rs=2), _h("المؤهل", rs=2), _h("ثابت", cs=3), _h("متعاقد", cs=3), _h("الإجمالي", rs=2)], sub[:6]], rows, 2))
    return out


@router.get("/stats-center/staff")
async def staff_tables(key: str = "", current_user: dict = Depends(get_current_user)):
    _need(current_user)
    staff = await _staff(get_db(), current_user)
    ac = [e for e in staff if e["category"] == "academic"]
    miss = {lab: sum(1 for e in ac if not e[k]) for k, lab, lst in PROFILE if lst and k != "job_status"}
    miss["الجنس"] = sum(1 for e in ac if not e["gender"])
    return {"tables": [t for t in _staff_tables(staff) if not key or t["key"] == key], "completeness": {"total": len(ac), "missing": miss}}


@router.get("/stats-center/staff/list")
async def staff_list(current_user: dict = Depends(get_current_user)):
    _need(current_user)
    return {"rows": await _staff(get_db(), current_user), "can_manage": current_user.get("role") == "admin" or has_permission(current_user, MANAGE)}


@router.post("/stats-center/staff/remind")
async def staff_remind(dry: bool = False, current_user: dict = Depends(get_current_user)):
    """تذكير من تنقصه بيانات إحصائية بإكمالها من تطبيقه (طلب تعديل بيانات تعتمده الشؤون الإدارية)"""
    _need(current_user, MANAGE)
    from datetime import datetime, timedelta, timezone
    from .hr_common import employee_user_ids, notify_users
    from .hr_profile_requests import EDITABLE_FIELDS, missing_fields
    db = get_db()
    now = datetime.now(timezone.utc)
    last = await db.hr_profile_reminders.find_one(sort=[("at", -1)])
    if not dry and last and last["at"] > (now - timedelta(hours=12)).isoformat():
        raise HTTPException(status_code=400, detail="أُرسل تذكير خلال آخر 12 ساعة — انتظر قبل إعادة الإرسال")
    ids = {e["id"] for e in await _staff(db, current_user)}
    pending = {r["employee_id"] async for r in db.hr_profile_requests.find({"status": "pending"}, {"employee_id": 1})}
    lacking = {}
    async for e in db.employees.find({"is_deleted": {"$ne": True}, "status": {"$ne": "ended"}}):
        m = missing_fields(e)
        if m and str(e["_id"]) in ids and str(e["_id"]) not in pending:
            lacking[str(e["_id"])] = m
    users = await employee_user_ids(db, list(lacking))
    if dry:
        return {"reminded": len(users), "no_account": len(lacking) - len(users)}
    for eid, uid in users.items():
        await notify_users(db, [uid], "أكمل بياناتك", "ينقص ملفك الإداري: " + "، ".join(EDITABLE_FIELDS[k] for k in lacking[eid]) + ". عبّئها من «طلب تعديل بياناتي».",
                           "hr_profile", {"data": {"route": "/hr-profile-requests", "kind": "profile_incomplete"}})
    await db.hr_profile_reminders.insert_one({"at": now.isoformat(), "by": current_user.get("full_name", ""), "reminded": len(users), "no_account": len(lacking) - len(users)})
    return {"reminded": len(users), "no_account": len(lacking) - len(users), "message": f"أُرسل التذكير إلى {len(users)} موظفاً" + (f" — {len(lacking) - len(users)} بلا حساب دخول لم يصلهم" if len(lacking) > len(users) else "")}


# ───────────────────────── التصدير ─────────────────────────
@router.get("/stats-center/export")
async def export_table(key: str, faculty_id: str = "", results: bool = False, letterhead_id: str = "", current_user: dict = Depends(get_current_user)):
    _need(current_user)
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    db = get_db()
    tables = (await _ministry(db, current_user, key)) if key.startswith("m_") else (await _student_tables(db, current_user, faculty_id, results))[0] if key.startswith("s_") else _staff_tables(await _staff(db, current_user))
    t = next((x for x in tables if x["key"] == key), None)
    if not t:
        raise HTTPException(status_code=404, detail="الجدول غير موجود")
    wb = Workbook()
    ws = wb.active
    ws.sheet_view.rightToLeft = True
    thin = Side(style="thin", color="64748B")
    box, mid, dark = Border(left=thin, right=thin, top=thin, bottom=thin), Alignment(horizontal="center", vertical="center", wrap_text=True), PatternFill("solid", fgColor="475569")
    ncol = len(t["rows"][0]) if t["rows"] else sum(h["cs"] for h in t["head"][0])
    b = await _brand(db, current_user, letterhead_id)
    off = 0
    for txt, size in ((b["org_name"], 14), (" — ".join(x for x in (b["org_name_en"], b["office_name"]) if x), 11)):
        if txt:
            off += 1
            ws.merge_cells(start_row=off, start_column=1, end_row=off, end_column=ncol)
            ws.cell(row=off, column=1, value=txt).font = Font(bold=True, size=size)
            ws.cell(row=off, column=1).alignment = mid
            ws.row_dimensions[off].height = 26
    img = _img_bytes(b["logo"])
    if img and off:
        try:
            from openpyxl.drawing.image import Image as XImg
            pic = XImg(io.BytesIO(img))
            pic.width, pic.height = 64, 64
            ws.add_image(pic, "A1")
        except Exception:  # noqa: BLE001
            pass
    off += 1
    ws.merge_cells(start_row=off, start_column=1, end_row=off, end_column=ncol)
    ws.cell(row=off, column=1, value=t["title"]).font = Font(bold=True, size=13)
    ws.cell(row=off, column=1).alignment = mid
    taken, r = set(), off + 1
    head_row = r
    for hr in t["head"]:
        c = 1
        for h in hr:
            while (r, c) in taken:
                c += 1
            ws.cell(row=r, column=c, value=h["t"])
            if h["cs"] > 1 or h["rs"] > 1:
                ws.merge_cells(start_row=r, start_column=c, end_row=r + h["rs"] - 1, end_column=c + h["cs"] - 1)
            for rr in range(r, r + h["rs"]):
                for cc in range(c, c + h["cs"]):
                    taken.add((rr, cc))
                    x = ws.cell(row=rr, column=cc)
                    x.font, x.fill, x.alignment, x.border = Font(bold=True, color="FFFFFF"), dark, mid, box
            c += h["cs"]
        r += 1
    for row in t["rows"] + ([t["total"]] if t["total"] else []):
        for c, v in enumerate(row, 1):
            x = ws.cell(row=r, column=c, value=v["v"] if isinstance(v, dict) else v)
            x.alignment, x.border = mid, box
            if row is t["total"]:
                x.font, x.fill = Font(bold=True, color="FFFFFF"), dark
        r += 1
    for c in range(1, ncol + 1):
        ws.column_dimensions[ws.cell(row=head_row + len(t["head"]), column=c).column_letter].width = 24 if c <= t["labels"] else 12
    if t["note"]:
        ws.cell(row=r + 1, column=1, value=t["note"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(t['title'] + ' ' + export_stamp())}.xlsx"})


# ───────────────────────── اللقطات الدورية والمقارنة ─────────────────────────
def _plain(tables: list) -> list:
    return [{**t, "rows": [[c["v"] if isinstance(c, dict) else c for c in r] for r in t["rows"]]} for t in tables]


async def _unscoped(user: dict):
    if await _server().get_user_scope_filter(user, "students"):
        raise HTTPException(status_code=403, detail="اللقطات والمقارنة على مستوى الجامعة كلها — متاحة لمن ليس مقيَّداً بكلية أو قسم")


async def _take(db, user: dict, label: str, kind: str) -> str:
    from services import schedule_scope as _ss
    sem = _ss.current()
    semdoc = await db.semesters.find_one({"_id": ObjectId(sem)}) if sem and ObjectId.is_valid(sem) else {}
    now = datetime.now(timezone.utc)
    students, _ = await _student_tables(db, user, "", kind == "manual")
    doc = {"label": label or f"{(semdoc or {}).get('name', '')} — {now.strftime('%Y-%m-%d')}".strip(" —"), "kind": kind, "month": now.strftime("%Y-%m"), "semester_id": sem,
           "semester_name": (semdoc or {}).get("name", ""), "created_at": now.isoformat(), "created_by": user.get("full_name") or user.get("username") or "",
           "tables": _plain(students) + _staff_tables(await _staff(db, user))}
    return str((await db.stats_snapshots.insert_one(doc)).inserted_id)


@router.get("/stats-center/snapshots")
async def snapshots(current_user: dict = Depends(get_current_user)):
    _need(current_user)
    await _unscoped(current_user)
    db = get_db()
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    if not await db.stats_snapshots.find_one({"month": month, "is_deleted": {"$ne": True}}, {"_id": 1}):
        await _take(db, current_user, "", "auto")  # لقطة شهرية تلقائية عند أول فتح في الشهر
    rows = [{"id": str(s["_id"]), "label": s["label"], "kind": s["kind"], "created_at": s["created_at"], "by": s.get("created_by", "")}
            async for s in db.stats_snapshots.find({"is_deleted": {"$ne": True}}, {"tables": 0}).sort("created_at", -1)]
    return {"rows": rows, "can_manage": current_user.get("role") == "admin" or has_permission(current_user, MANAGE)}


@router.post("/stats-center/snapshots")
async def snapshot_create(data: dict = Body(default={}), current_user: dict = Depends(get_current_user)):
    _need(current_user, MANAGE)
    await _unscoped(current_user)
    sid = await _take(get_db(), current_user, str(data.get("label") or "").strip()[:80], "manual")
    await log_activity(current_user, "stats_snapshot_create", "stats_snapshots", sid, "")
    return {"id": sid, "message": "حُفظت اللقطة"}


@router.delete("/stats-center/snapshots/{snap_id}")
async def snapshot_delete(snap_id: str, current_user: dict = Depends(get_current_user)):
    _need(current_user, MANAGE)
    await _unscoped(current_user)
    r = await get_db().stats_snapshots.update_one({"_id": ObjectId(snap_id)}, {"$set": {"is_deleted": True}}) if ObjectId.is_valid(snap_id) else None
    if not r or not r.matched_count:
        raise HTTPException(status_code=404, detail="اللقطة غير موجودة")
    await log_activity(current_user, "stats_snapshot_delete", "stats_snapshots", snap_id, "")
    return {"message": "حُذفت اللقطة"}


@router.get("/stats-center/snapshots/{snap_id}")
async def snapshot_get(snap_id: str, current_user: dict = Depends(get_current_user)):
    _need(current_user)
    await _unscoped(current_user)
    s = await get_db().stats_snapshots.find_one({"_id": ObjectId(snap_id), "is_deleted": {"$ne": True}}) if ObjectId.is_valid(snap_id) else None
    if not s:
        raise HTTPException(status_code=404, detail="اللقطة غير موجودة")
    return {"label": s["label"], "created_at": s["created_at"], "tables": s["tables"]}


@router.get("/stats-center/trend")
async def trend(key: str = "", col: int = 0, current_user: dict = Depends(get_current_user)):
    """تطور عمود واحد من جدول عبر اللقطات المحفوظة (آخر 6) والوضع الحالي"""
    _need(current_user)
    await _unscoped(current_user)
    db = get_db()
    now = _plain((await _student_tables(db, current_user, "", False))[0]) + _staff_tables(await _staff(db, current_user))
    if not key:
        return {"tables": [{"key": t["key"], "title": t["title"], "cols": t["cols"]} for t in now]}
    cur = next((t for t in now if t["key"] == key), None)
    if not cur or not 0 <= col < len(cur["cols"]):
        raise HTTPException(status_code=404, detail="الجدول أو العمود غير موجود")
    snaps = (await db.stats_snapshots.find({"is_deleted": {"$ne": True}}).sort("created_at", -1).to_list(6))[::-1]
    L, name = cur["labels"], cur["cols"][col]
    series, keys = [], []
    for label, tables in [(s["label"], s["tables"]) for s in snaps] + [("الحالي", now)]:
        t = next((x for x in tables if x["key"] == key), None)
        vals = {}
        if t and name in (t.get("cols") or _leaves(t["head"])[t["labels"]:]):
            i = t["labels"] + (t.get("cols") or _leaves(t["head"])[t["labels"]:]).index(name)
            vals = {tuple(r[:L]): r[i] for r in t["rows"]}
        series.append((label, vals))
        keys += [k for k in vals if k not in keys]
    rows = []
    for k in sorted(keys, key=lambda x: tuple(str(v) for v in x)):
        vs = [v.get(k, "—") for _, v in series]
        nums = [v for v in vs if isinstance(v, (int, float))]
        d = (nums[-1] - nums[0]) if len(nums) > 1 and isinstance(vs[-1], (int, float)) else None
        rows.append(list(k) + vs + ["—" if d is None else d, "—" if d is None else ("ثبات" if d == 0 else ("نمو" if d > 0 else "تراجع") + (f" {abs(d) * 100 / nums[0]:.0f}%" if nums[0] else ""))])
    head = [[_h(h["t"]) for h in cur["head"][0][:L]] + [_h(lab) for lab, _ in series] + [_h("التغير"), _h("الاتجاه")]]
    t = _table("trend", f"تطور «{name}» — {cur['title']}", head, rows, L, "التغير = الحالي ناقص أقدم لقطة معروضة. «—» = لا قيمة في تلك اللقطة.", total=False)
    return {"table": t, "snapshots": len(snaps)}


# ───────────────────────── نماذج التقرير السنوي للوزارة ─────────────────────────
GS = ("ذ", "إ", "مج")
DOC_Q = "دكتوراه"
ASSIST_Q = ("ماجستير", "دبلوم عالي", "بكالوريوس / ليسانس", "دبلوم", "ثانوية", "أخرى")


def _g3(lst, pred=lambda e: True):
    return [sum(1 for e in lst if pred(e) and e["gender"] == "m"), sum(1 for e in lst if pred(e) and e["gender"] == "f"), sum(1 for e in lst if pred(e))]


async def _ministry(db, user, want: str = "") -> list:
    staff = await _staff(db, user)
    ac_all = [e for e in staff if e["category"] == "academic"]
    ac = [e for e in ac_all if e["job_status"] not in ("متقاعد", "متوفى", "إنهاء خدمة")]
    grp = {}
    for e in ac:
        grp.setdefault((e["faculty"], e["department"] or "—"), []).append(e)
    keys, sub4 = sorted(grp), [_h(x) for _ in range(4) for x in GS]
    F, D = "الكلية / المركز", "القسم العلمي / التخصص"
    out = []
    q3 = (("دكتوراه", lambda e: e["qualification_level"] == DOC_Q), ("ماجستير", lambda e: e["qualification_level"] == "ماجستير"),
          ("بكالوريوس / ليسانس / فني", lambda e: e["qualification_level"] in ASSIST_Q[1:]))
    rows = [[f, d] + [x for _, p in q3 for x in _g3(grp[(f, d)], p)] + _g3(grp[(f, d)]) for f, d in keys]
    out.append(_table("m_36", "إحصائية بالكادر الأكاديمي على مستوى الكليات والأقسام العلمية والجنس والمؤهل", [[_h(F, rs=2), _h(D, rs=2)] + [_h(n, cs=3) for n, _ in q3] + [_h("الإجمالي", cs=3)], sub4], rows, 2,
                      "الإجمالي يشمل من لم يُسجَّل مؤهله؛ «مج» يشمل من لم يُسجَّل جنسه."))
    c3 = (("ثابت", lambda e: e["contract"] == "ثابت"), ("متفرغ جزئي", lambda e: e["contract"] == "متفرغ جزئي"), ("متعاقد بالساعات", lambda e: e["contract"] == "متعاقد"))
    for key, title, pick in (("m_37", "إحصائية بالكادر الأكاديمي من حملة الدكتوراه حسب عقد العمل", lambda e: e["qualification_level"] == DOC_Q),
                             ("m_38", "إحصائية بهيئة التدريس المساعدة حسب عقد العمل", lambda e: e["qualification_level"] in ASSIST_Q)):
        rows = [[f, d] + [x for _, p in c3 for x in _g3([e for e in grp[(f, d)] if pick(e)], p)] + _g3([e for e in grp[(f, d)] if pick(e)]) for f, d in keys if any(pick(e) for e in grp[(f, d)])]
        out.append(_table(key, title, [[_h(F, rs=2), _h(D, rs=2)] + [_h(n, cs=3) for n, _ in c3] + [_h("الإجمالي", cs=3)], sub4], rows, 2, "«متعاقد بالساعات» يشمل المتعاقد وبالساعة والمتعاون من سجل الموظفين."))
    rows = []
    for f, d in keys:
        lst = grp[(f, d)]
        doc = [sum(1 for e in lst if e["qualification_level"] == DOC_Q and e["academic_title"] == t) for t in ("أستاذ", "أستاذ مشارك", "أستاذ مساعد")]
        nd = sum(1 for e in lst if e["qualification_level"] == DOC_Q)
        asst = [sum(1 for e in lst if e["qualification_level"] == "ماجستير" and e["academic_title"] != "فني"), sum(1 for e in lst if e["qualification_level"] in ASSIST_Q[1:] and e["academic_title"] != "فني"),
                sum(1 for e in lst if e["qualification_level"] != DOC_Q and e["academic_title"] == "فني")]
        rows.append([f, d] + doc + [nd] + asst + [sum(asst), len(lst)])
    out.append(_table("m_39", "إحصائية بالكادر الأكاديمي بحسب الدرجة العلمية واللقب العلمي", [[_h(F, rs=2), _h(D, rs=2), _h("الدكتوراه", cs=4), _h("الهيئة التدريسية المساعدة", cs=4), _h("الإجمالي الكلي", rs=2)],
                      [_h("أ"), _h("أ.م"), _h("أ.مساعد"), _h("مج"), _h("م"), _h("ب/ل"), _h("فني"), _h("مج")]], rows, 2,
                      "أ = أستاذ · أ.م = أستاذ مشارك · أ.مساعد = أستاذ مساعد · م = ماجستير · ب/ل = بكالوريوس/ليسانس. «مج» الدكتوراه يشمل من لم يُسجَّل لقبه؛ الإجمالي الكلي يشمل من لم يُسجَّل مؤهله."))
    g2 = {}
    for e in ac_all:
        g2.setdefault((e["faculty"], e["department"] or "—"), []).append(e)
    order = ("إنهاء خدمة", "متقاعد", "متوفى", "منقطع", "منتدب", "متفرغ علمياً", "مستمر")
    names = ("إنهاء خدمة", "متقاعدون", "متوفون", "منقطعون", "منتدبون", "متفرغون علمياً", "مستمرون")
    rows = []
    for f, d in sorted(g2):
        lst, r = g2[(f, d)], []
        for s in order:
            n = sum(1 for e in lst if e["job_status"] == s)
            r += [n, f"{n * 100 / len(lst):.0f}%" if lst else "0%"]
        rows.append([f, d, len(lst)] + r)
    out.append(_table("m_41", "إحصائية بالحالات الوظيفية لأعضاء هيئة التدريس", [[_h(F, rs=2), _h(D, rs=2), _h("إجمالي عدد أعضاء هيئة التدريس", rs=2)] + [_h(n, cs=2) for n in names],
                      [_h(x) for _ in names for x in ("عدد", "%")]], rows, 2, "الحالة مشتقة من حالة الموظف في الشؤون الإدارية: موقوف = منقطع · منتهية خدمته بلا سبب محدَّد = إنهاء خدمة · غير ذلك = مستمر."))
    stud = (await _student_tables(db, user, "", want in ("", "m_51")))[0][0]
    rows = [[r[0], r[1], r[2]] + [c["v"] if isinstance(c, dict) else c for c in r[3:7]] + (r[7:9] if len(r) > 8 else ["—", "—"]) for r in stud["rows"]]
    out.append(_table("m_51", "انضباط الطلبة على مستوى الكليات والأقسام والتخصصات خلال العام الجامعي", [[_h(F, rs=2), _h("البرنامج / التخصص", rs=2), _h("المستوى الدراسي", rs=2), _h("عدد الطلبة المقيدين", rs=2), _h("خلال العام الدراسي", cs=5)],
                      [_h("منتظمون"), _h("منقطعون"), _h("موقفو قيد"), _h("ناجحون"), _h("راسبون")]], rows, 3, "الناجحون والراسبون من مركز النتائج للفصل النشط؛ «—» = لا نتائج. منقطعون = مفصولون."))
    ad, g3 = [e for e in staff if e["category"] != "academic"], {}
    for e in ad:
        g3.setdefault((e["category_ar"], e["qualification_level"] or NA), []).append(e)
    qo = {q: i for i, q in enumerate(QUALS + [NA])}
    rows = [[c, q] + _g3(g3[(c, q)], lambda e: e["contract"] == "ثابت") + _g3(g3[(c, q)], lambda e: e["contract"] != "ثابت") + _g3(g3[(c, q)]) for c, q in sorted(g3, key=lambda k: (k[0], qo.get(k[1], 99)))]
    out.append(_table("m_74", "إحصائية إجمالية بالكادر الإداري والعمالي بحسب المؤهلات والجنس", [[_h("الكادر", rs=2), _h("المؤهل", rs=2), _h("ثابت", cs=3), _h("متعاقد", cs=3), _h("الإجمالي", cs=3)], sub4[:9]], rows, 2))
    return out


@router.get("/stats-center/ministry")
async def ministry(key: str = "", current_user: dict = Depends(get_current_user)):
    _need(current_user)
    return {"tables": [t for t in await _ministry(get_db(), current_user, key) if not key or t["key"] == key]}


@router.get("/stats-center/ministry/docx")
async def ministry_docx(letterhead_id: str = "", current_user: dict = Depends(get_current_user)):
    """ملف Word أفقي بجداول الوزارة — يُنسخ منه إلى التقرير السنوي"""
    _need(current_user)
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt
    tables = await _ministry(get_db(), current_user)
    doc = Document()
    sec = doc.sections[0]
    sec.orientation, sec.page_width, sec.page_height = WD_ORIENT.LANDSCAPE, sec.page_height, sec.page_width

    def rtl(par, bold=False, size=10):
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format._element.get_or_add_pPr().append(OxmlElement("w:bidi"))
        for run in par.runs:
            run.font.size, run.font.bold = Pt(size), bold
            rpr = run._element.get_or_add_rPr()
            rpr.append(OxmlElement("w:rtl"))
            for tag in ("w:bCs",) if bold else ():
                rpr.append(OxmlElement(tag))
            sz = OxmlElement("w:szCs")
            sz.set(qn("w:val"), str(size * 2))
            rpr.append(sz)

    b = await _brand(get_db(), current_user, letterhead_id)
    from docx.shared import Cm
    width = sec.page_width - sec.left_margin - sec.right_margin
    hp = sec.header.paragraphs[0]
    himg, logo = _img_bytes(b["header"]), _img_bytes(b["logo"])
    try:
        if himg:
            hp.add_run().add_picture(io.BytesIO(himg), width=width)
        elif logo:
            hp.add_run().add_picture(io.BytesIO(logo), height=Cm(1.6))
    except Exception:  # noqa: BLE001
        pass
    if not himg and b["org_name"]:
        hp.add_run(("   " if logo else "") + b["org_name"] + (f"  |  {b['org_name_en']}" if b["org_name_en"] else ""))
    rtl(hp, True, 13)
    fimg = _img_bytes(b["footer"])
    fp = sec.footer.paragraphs[0]
    try:
        if fimg:
            fp.add_run().add_picture(io.BytesIO(fimg), width=width)
    except Exception:  # noqa: BLE001
        pass
    if not fimg and b["contact"]:
        fp.add_run(b["contact"])
    rtl(fp, False, 8)
    for t in tables:
        rtl(doc.add_paragraph(t["title"]), True, 13)
        ncol = sum(h["cs"] for h in t["head"][0])
        body = t["rows"] + ([t["total"]] if t["total"] else [])
        tb = doc.add_table(rows=len(t["head"]) + len(body), cols=ncol)
        tb.style, tb.alignment = "Table Grid", WD_TABLE_ALIGNMENT.CENTER
        tb._tbl.tblPr.append(OxmlElement("w:bidiVisual"))
        taken = set()
        for r, hr in enumerate(t["head"]):
            c = 0
            for h in hr:
                while (r, c) in taken:
                    c += 1
                cell = tb.cell(r, c)
                if h["cs"] > 1 or h["rs"] > 1:
                    cell = cell.merge(tb.cell(r + h["rs"] - 1, c + h["cs"] - 1))
                cell.text = h["t"]
                rtl(cell.paragraphs[0], True)
                taken.update((rr, cc) for rr in range(r, r + h["rs"]) for cc in range(c, c + h["cs"]))
                c += h["cs"]
        for i, row in enumerate(body, len(t["head"])):
            for c, v in enumerate(row):
                cell = tb.cell(i, c)
                cell.text = str(v["v"] if isinstance(v, dict) else v)
                rtl(cell.paragraphs[0], row is t["total"])
        if t["note"]:
            rtl(doc.add_paragraph(t["note"]), False, 9)
        doc.add_paragraph()
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('نماذج التقرير السنوي ' + export_stamp())}.docx"})


# ───────────────────────── الهوية البصرية (الكليشات) والفهرس ─────────────────────────
def _data_url(v) -> str:
    v = str(v or "").strip()
    return "" if not v else v if v.startswith("data:") else "data:image/png;base64," + v


def _img_bytes(data_url: str) -> bytes:
    import base64
    try:
        return base64.b64decode(data_url.split(",", 1)[1]) if data_url else b""
    except Exception:  # noqa: BLE001
        return b""


async def _brand(db, user: dict, lid: str = "") -> dict:
    from .letterheads import resolve_letterhead
    lh = await resolve_letterhead(db, user, lid or None)
    logo = _data_url(lh.get("logo_base64"))
    if not logo and not lh.get("header_image_base64"):  # شعار الجامعة الافتراضي إن خلت الكليشة من شعار وترويسة
        import base64
        import os
        fp = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "university_logo.jpeg")
        if os.path.exists(fp):
            logo = "data:image/jpeg;base64," + base64.b64encode(open(fp, "rb").read()).decode()
    return {"id": str(lh.get("_id") or ""), "name": lh.get("name") or "", "org_name": lh.get("org_name") or "", "org_name_en": lh.get("org_name_en") or "", "office_name": lh.get("office_name") or "",
            "logo": logo, "header": _data_url(lh.get("header_image_base64")), "footer": _data_url(lh.get("footer_image_base64")),
            "contact": " · ".join(str(x) for x in (lh.get("address"), lh.get("phones") and f"هاتف: {lh['phones']}", lh.get("website")) if x)}


@router.get("/stats-center/letterheads")
async def brand_list(current_user: dict = Depends(get_current_user)):
    _need(current_user)
    from .letterheads import visible_filter
    db = get_db()
    q = {**(await visible_filter(db, current_user)), "is_active": {"$ne": False}}
    return [{"id": str(d["_id"]), "name": d.get("name", ""), "is_default": bool(d.get("is_default"))} async for d in db.letterheads.find(q, {"name": 1, "is_default": 1}).sort([("is_default", -1), ("name", 1)])]


@router.get("/stats-center/letterheads/{lid}")
async def brand_get(lid: str, current_user: dict = Depends(get_current_user)):
    _need(current_user)
    return await _brand(get_db(), current_user, "" if lid == "default" else lid)


CATALOG = {
    "students": [("s_discipline", "انضباط الطلبة على مستوى الكليات والأقسام والمستويات"), ("s_status", "الطلبة حسب الحالة على مستوى الكليات والأقسام والمستويات"), ("s_gender", "الطلبة المقيدون حسب الجنس والجنسية"), ("s_foreign", "الطلبة الوافدون المقيدون حسب الجنسية"),
                 ("s_accepted", "الطلبة حسب سنة الالتحاق (آخر أربع سنوات مسجَّلة)"), ("s_graduates", "الطلبة المتخرجون حسب سنة التخرج")],
    "staff": [("t_qual", "الكادر الأكاديمي حسب المؤهل والجنس"), ("t_contract", "الكادر الأكاديمي حسب نوع عقد العمل"), ("t_title", "الكادر الأكاديمي حسب اللقب العلمي"), ("t_affil", "الكادر الأكاديمي حسب صفة الانتماء"),
              ("t_job", "الحالات الوظيفية لأعضاء هيئة التدريس"), ("t_foreign", "الكادر الأكاديمي غير اليمني حسب الجنسية"), ("t_admin", "الكادر الإداري والفني والخدمي حسب المؤهل ونوع العقد والجنس")],
    "ministry": [("m_36", "إحصائية بالكادر الأكاديمي على مستوى الكليات والأقسام العلمية والجنس والمؤهل"), ("m_37", "إحصائية بالكادر الأكاديمي من حملة الدكتوراه حسب عقد العمل"), ("m_38", "إحصائية بهيئة التدريس المساعدة حسب عقد العمل"),
                 ("m_39", "إحصائية بالكادر الأكاديمي بحسب الدرجة العلمية واللقب العلمي"), ("m_41", "إحصائية بالحالات الوظيفية لأعضاء هيئة التدريس"),
                 ("m_51", "انضباط الطلبة على مستوى الكليات والأقسام والتخصصات خلال العام الجامعي"), ("m_74", "إحصائية إجمالية بالكادر الإداري والعمالي بحسب المؤهلات والجنس")],
}


@router.get("/stats-center/catalog")
async def catalog(current_user: dict = Depends(get_current_user)):
    _need(current_user)
    return {k: [{"key": a, "title": b} for a, b in v] for k, v in CATALOG.items()}


# ───────────────────────── توحيد المصدر: نقل ما عُبّئ في المركز إلى سجل الموظفين (مرة واحدة، يملأ الفارغ فقط) ─────────────────────────
_Q_TEXT = (("دكتوراه", "دكتوراه"), ("دكتوراة", "دكتوراه"), ("ماجستير", "ماجستير"), ("دبلوم عالي", "دبلوم عالي"), ("بكالوريوس", "بكالوريوس / ليسانس"), ("ليسانس", "بكالوريوس / ليسانس"))
_JOB_TO_HR = {"منتدب": ("seconded", ""), "متفرغ علمياً": ("sabbatical", ""), "منقطع": ("suspended", ""), "متقاعد": ("ended", "retirement"), "متوفى": ("ended", "death"), "إنهاء خدمة": ("ended", "termination")}


async def unify_staff_source(db) -> dict:
    moved = filled = 0
    async for p in db.stats_staff_profiles.find({"migrated": {"$ne": True}}):
        e = await db.employees.find_one({"_id": ObjectId(p["employee_id"])}) if ObjectId.is_valid(str(p.get("employee_id"))) else None
        if e:
            s = {dst: p[src] for src, dst in (("qualification_level", "qualification_level"), ("academic_title", "academic_rank"), ("affiliation", "affiliation"), ("exact_specialization", "exact_specialization"),
                                              ("qualification_date", "qualification_date"), ("qualification_university", "qualification_university"), ("qualification_country", "qualification_country"),
                                              ("birth_place", "birth_place"), ("home_institution", "home_institution")) if p.get(src) and not e.get(dst)}
            hr = _JOB_TO_HR.get(p.get("job_status"))
            if hr and e.get("status") in (None, "", "active"):
                s["status"] = hr[0]
                if hr[1]:
                    s["end_reason"] = hr[1]
            if s:
                await db.employees.update_one({"_id": e["_id"]}, {"$set": s})
                moved += 1
        await db.stats_staff_profiles.update_one({"_id": p["_id"]}, {"$set": {"migrated": True}})
    teachers = {str(x["_id"]): x.get("academic_title") async for x in db.teachers.find({"academic_title": {"$in": TITLES}}, {"academic_title": 1})}
    async for e in db.employees.find({"$or": [{"qualification_level": {"$in": [None, ""]}}, {"academic_rank": {"$in": [None, ""]}}]}, {"qualification": 1, "qualification_level": 1, "academic_rank": 1, "teacher_id": 1}):
        s, q = {}, str(e.get("qualification") or "").strip()
        hits = {lvl for word, lvl in _Q_TEXT if word in q}
        if not e.get("qualification_level") and len(hits) == 1:  # الواضح فقط — غير الواضح يبقى فارغاً ويظهر في تقرير الاكتمال
            s["qualification_level"] = hits.pop()
        if not e.get("academic_rank") and teachers.get(str(e.get("teacher_id") or "")):
            s["academic_rank"] = teachers[str(e["teacher_id"])]
        if s:
            await db.employees.update_one({"_id": e["_id"]}, {"$set": s})
            filled += 1
    return {"moved": moved, "filled": filled}

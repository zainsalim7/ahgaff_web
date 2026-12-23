"""📊 مركز الإحصاء: جداول إحصائية من واقع بيانات النظام (قراءة فقط) + بطاقة بيانات أكاديمية إضافية للكادر تُحفظ في مجموعة المركز.
لا يعدّل الطلاب ولا سجل الموظفين ولا مركز النتائج."""
import io
from datetime import datetime, timezone
from urllib.parse import quote

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile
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


def _table(key, title, head, rows, labels, note="", total=True):
    tot = None
    if total and rows:
        tot = ["الإجمالي"] + [""] * (labels - 1) + [sum((r[i]["v"] if isinstance(r[i], dict) else r[i]) or 0 for r in rows if isinstance(r[i] if not isinstance(r[i], dict) else r[i]["v"], (int, float)))
                                                    if any(isinstance(r[i]["v"] if isinstance(r[i], dict) else r[i], (int, float)) for r in rows) else "" for i in range(labels, len(rows[0]))]
    return {"key": key, "title": title, "head": head, "rows": rows, "labels": labels, "total": tot, "note": note}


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
async def students_tables(faculty_id: str = "", results: bool = False, current_user: dict = Depends(get_current_user)):
    _need(current_user)
    tables, comp = await _student_tables(get_db(), current_user, faculty_id, results)
    return {"tables": tables, "completeness": comp}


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
    prof = {p["employee_id"]: p async for p in db.stats_staff_profiles.find({})}
    out = []
    async for e in db.employees.find({"is_deleted": {"$ne": True}}):
        eid = str(e["_id"])
        t = teachers.get(str(e.get("teacher_id") or "")) or {}
        if allowed is not None and t.get("department_id") not in allowed:
            continue
        d = deps.get(t.get("department_id")) or {}
        p = prof.get(eid) or {}
        out.append({"id": eid, "employee_no": e.get("employee_no", ""), "full_name": e.get("full_name", ""), "category": e.get("category") or "", "category_ar": CAT.get(e.get("category"), e.get("category") or NA),
                    "faculty": facs.get(d.get("faculty_id") or t.get("faculty_id")) or units.get(str(e.get("org_unit_id") or "")) or "بلا وحدة", "department": (d.get("name") or "").strip(),
                    "gender": _g(e.get("gender")), "nationality": e.get("nationality") or "", "birth_date": e.get("birth_date") or "", "hire_date": e.get("hire_date") or "",
                    "contract": CONTRACT.get(e.get("contract_type"), NA), "hr_status": e.get("status") or "", "phone": e.get("phone") or "", "specialization": e.get("specialization") or "",
                    "job_title": e.get("job_title") or "", **{k: p.get(k) or "" for k, _, _ in PROFILE}})
    return sorted(out, key=lambda x: (x["category"] != "academic", x["faculty"], x["department"], x["full_name"]))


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
async def staff_tables(current_user: dict = Depends(get_current_user)):
    _need(current_user)
    staff = await _staff(get_db(), current_user)
    ac = [e for e in staff if e["category"] == "academic"]
    miss = {lab: sum(1 for e in ac if not e[k]) for k, lab, lst in PROFILE if lst}
    miss["الجنس"] = sum(1 for e in ac if not e["gender"])
    return {"tables": _staff_tables(staff), "completeness": {"total": len(ac), "missing": miss}}


@router.get("/stats-center/staff/list")
async def staff_list(current_user: dict = Depends(get_current_user)):
    _need(current_user)
    return {"rows": await _staff(get_db(), current_user), "can_manage": current_user.get("role") == "admin" or has_permission(current_user, MANAGE),
            "fields": [{"key": k, "label": lab, "options": lst} for k, lab, lst in PROFILE]}


def _clean(data: dict) -> dict:
    out = {}
    for k, lab, lst in PROFILE:
        if k not in data:
            continue
        v = str(data.get(k) or "").strip()
        if v and lst and v not in lst:
            raise HTTPException(status_code=400, detail=f"«{lab}»: القيمة «{v}» ليست من القائمة ({'، '.join(lst)})")
        out[k] = v
    return out


async def _save_profile(db, user, eid: str, upd: dict):
    await db.stats_staff_profiles.update_one({"employee_id": eid}, {"$set": {**upd, "updated_at": datetime.now(timezone.utc).isoformat(), "updated_by": user.get("full_name") or user.get("username") or ""}}, upsert=True)


@router.put("/stats-center/staff/{employee_id}")
async def staff_update(employee_id: str, data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    _need(current_user, MANAGE)
    db = get_db()
    if employee_id not in {e["id"] for e in await _staff(db, current_user)}:
        raise HTTPException(status_code=404, detail="الموظف غير موجود ضمن نطاقك")
    upd = _clean(data)
    await _save_profile(db, current_user, employee_id, upd)
    await log_activity(current_user, "stats_staff_profile_update", "stats_staff_profiles", employee_id, "", {"fields": list(upd)})
    return {"message": "تم الحفظ"}


SHEET_FIXED = (("employee_no", "الرقم الوظيفي"), ("full_name", "الاسم"), ("category_ar", "الفئة"), ("faculty", "الكلية / الوحدة"), ("department", "القسم"), ("contract", "نوع العقد"))


@router.get("/stats-center/staff/sheet")
async def staff_sheet(current_user: dict = Depends(get_current_user)):
    _need(current_user, MANAGE)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    staff = await _staff(get_db(), current_user)
    wb = Workbook()
    ws = wb.active
    ws.title = "بيانات الكادر"
    ws.sheet_view.rightToLeft = True
    heads = [lab for _, lab in SHEET_FIXED] + [lab for _, lab, _ in PROFILE]
    for c, t in enumerate(heads, 1):
        x = ws.cell(row=1, column=c, value=t)
        x.font = Font(bold=True, color="FFFFFF")
        x.fill = PatternFill("solid", fgColor="64748B" if c <= len(SHEET_FIXED) else "0F766E")
        ws.column_dimensions[x.column_letter].width = 26 if c == 2 else 18
    for r, e in enumerate(staff, 2):
        for c, v in enumerate([e[k] for k, _ in SHEET_FIXED] + [e[k] for k, _, _ in PROFILE], 1):
            ws.cell(row=r, column=c, value=v)
    for i, (_, _, lst) in enumerate(PROFILE):
        if lst:
            dv = DataValidation(type="list", formula1='"' + ",".join(lst) + '"', allow_blank=True)
            ws.add_data_validation(dv)
            col = ws.cell(row=1, column=len(SHEET_FIXED) + i + 1).column_letter
            dv.add(f"{col}2:{col}{max(len(staff) + 1, 2)}")
    w2 = wb.create_sheet("تعليمات")
    w2.sheet_view.rightToLeft = True
    for r, t in enumerate(["الأعمدة الرمادية من سجل الموظفين للقراءة فقط — تعديلها هنا لا يغيّر شيئاً.", "عبّئ الأعمدة الخضراء فقط ثم ارفع الملف من مركز الإحصاء. الخانة الفارغة لا تمسح قيمة محفوظة.",
                           "المطابقة بالرقم الوظيفي — لا تغيّره."] + [f"{lab}: {'، '.join(lst)}" for _, lab, lst in PROFILE if lst], 1):
        w2.cell(row=r, column=1, value=t)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('بيانات الكادر ' + export_stamp())}.xlsx"})


@router.post("/stats-center/staff/sheet")
async def staff_sheet_import(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    _need(current_user, MANAGE)
    from openpyxl import load_workbook
    db = get_db()
    try:
        ws = load_workbook(io.BytesIO(await file.read()), data_only=True).worksheets[0]
    except Exception:
        raise HTTPException(status_code=400, detail="تعذر قراءة الملف — استخدم الكشف المنزَّل من المركز")
    head = {str(ws.cell(row=1, column=c).value or "").strip(): c for c in range(1, ws.max_column + 1)}
    if "الرقم الوظيفي" not in head:
        raise HTTPException(status_code=400, detail="لم أجد عمود «الرقم الوظيفي»")
    by_no = {str(e["employee_no"]).strip(): e for e in await _staff(db, current_user)}
    saved, errors = 0, []
    for r in range(2, ws.max_row + 1):
        raw = ws.cell(row=r, column=head["الرقم الوظيفي"]).value
        no = str(int(raw) if isinstance(raw, float) and raw.is_integer() else raw or "").strip()
        if not no:
            continue
        e = by_no.get(no)
        if not e:
            errors.append(f"صف {r}: الرقم الوظيفي «{no}» غير موجود ضمن نطاقك")
            continue
        data = {}
        for k, lab, _ in PROFILE:
            v = ws.cell(row=r, column=head[lab]).value if lab in head else None
            if v is not None and str(v).strip():
                data[k] = str(v.date() if isinstance(v, datetime) else v).strip()
        try:
            upd = {k: v for k, v in _clean(data).items() if v != e[k]}
        except HTTPException as x:
            errors.append(f"صف {r} ({e['full_name']}): {x.detail}")
            continue
        if upd:
            await _save_profile(db, current_user, e["id"], upd)
            saved += 1
    await log_activity(current_user, "stats_staff_sheet_import", "stats_staff_profiles", "", file.filename or "", {"saved": saved, "errors": len(errors)})
    return {"message": f"حُدّثت بيانات {saved} موظفاً" + (f" · {len(errors)} صف لم يُحفظ" if errors else ""), "saved": saved, "errors": errors[:100]}


# ───────────────────────── التصدير ─────────────────────────
@router.get("/stats-center/export")
async def export_table(key: str, faculty_id: str = "", results: bool = False, current_user: dict = Depends(get_current_user)):
    _need(current_user)
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    db = get_db()
    tables = (await _student_tables(db, current_user, faculty_id, results))[0] if key.startswith("s_") else _staff_tables(await _staff(db, current_user))
    t = next((x for x in tables if x["key"] == key), None)
    if not t:
        raise HTTPException(status_code=404, detail="الجدول غير موجود")
    wb = Workbook()
    ws = wb.active
    ws.sheet_view.rightToLeft = True
    thin = Side(style="thin", color="64748B")
    box, mid, dark = Border(left=thin, right=thin, top=thin, bottom=thin), Alignment(horizontal="center", vertical="center", wrap_text=True), PatternFill("solid", fgColor="475569")
    ncol = len(t["rows"][0]) if t["rows"] else sum(h["cs"] for h in t["head"][0])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    ws.cell(row=1, column=1, value=t["title"]).font = Font(bold=True, size=13)
    ws.cell(row=1, column=1).alignment = mid
    taken, r = set(), 2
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
        ws.column_dimensions[ws.cell(row=2 + len(t["head"]), column=c).column_letter].width = 24 if c <= t["labels"] else 12
    if t["note"]:
        ws.cell(row=r + 1, column=1, value=t["note"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(t['title'] + ' ' + export_stamp())}.xlsx"})

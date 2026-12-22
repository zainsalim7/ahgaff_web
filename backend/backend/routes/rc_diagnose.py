"""🩺 فحص سلامة بيانات المستوى في مركز النتائج — قراءة فقط، بقواعد ثابتة، وكل ملاحظة معها دليلها والإجراء المقترح"""
from bson import ObjectId
from fastapi import APIRouter, Depends

from services import rc_engine as E
from .deps import get_db, get_current_user
from .rc_level_entry import _norm
from .results_center import _collect, _view, excluded_ids, is_shared, rid

router = APIRouter(tags=["results-center"])
CAP = 25
SEV = {"high": "خطأ يؤثر على النتيجة", "medium": "يحتاج مراجعة", "info": "للعلم"}


def _f(code, sev, title, why, fix, items, nav=""):
    return {"code": code, "severity": sev, "severity_ar": SEV[sev], "title": title, "why": why, "fix": fix, "nav": nav, "count": len(items), "items": items[:CAP]}


def _marked(r: dict) -> bool:
    return any(r.get(k) is not None for k in E.FIELDS)


async def level_check(db, user: dict, dep: str, level: int, sem: str) -> dict:
    _view(user)
    courses, sheets = await _collect(db, user, dep, level, sem)
    out = []
    by_name: dict = {}
    for i, s in enumerate(sheets):
        by_name.setdefault(_norm(s["course"]["name"]), []).append(i)
    label = lambda i: sheets[i]["course"]["name"] + (f" (شعبة {sheets[i]['course']['section']})" if sheets[i]["course"].get("section") else "")  # noqa: E731

    # 1) تسجيل مزدوج في شعبتين لمقرر واحد
    conflict, dup = [], []
    for ix in by_name.values():
        seen: dict = {}
        for i in ix:
            for r in sheets[i]["rows"]:
                seen.setdefault(r["student_db_id"], []).append((i, r))
        for lst in seen.values():
            if len(lst) > 1:
                both = sum(1 for _, r in lst if _marked(r)) > 1
                (conflict if both else dup).append(f"{lst[0][1]['name']} ({lst[0][1]['reg_no']}) — {sheets[lst[0][0]]['course']['name']}: الشعب "
                                                   + "، ".join(sheets[i]["course"].get("section") or "—" for i, _ in lst))
    if conflict:
        out.append(_f("double_marks", "high", "طلاب لهم درجات مرصودة في شعبتين للمقرر نفسه",
                      "الطالب مسجّل في شعبتين ورُصدت له درجة في كل منهما، فيظهر المقرر في الملخص عمودين ولا يُعرف أي الدرجتين تُعتمد.",
                      "احذف تسجيل الطالب من الشعبة الخطأ من صفحة طلاب المقرر، بعد تفريغ درجته فيها.", conflict, "/(tabs)/courses"))
    if dup:
        out.append(_f("double_enrol", "medium", "طلاب مسجّلون في شعبتين للمقرر نفسه",
                      "التسجيل مكرر في شعبتين والدرجة مرصودة في واحدة فقط. النتيجة تُحسب من الشعبة المرصودة، لكن التكرار يظهر في كشوف الحضور وأعداد الطلاب.",
                      "احذف التسجيل الزائد من صفحة طلاب المقرر (الشعبة التي لا يدرس فيها الطالب).", dup, "/(tabs)/courses"))

    # 2) ساعات معتمدة مختلفة بين شعب المقرر · 3) مقرر بلا ساعات
    diff = [f"{sheets[ix[0]]['course']['name']}: " + "، ".join(f"شعبة {sheets[i]['course'].get('section') or '—'} = {sheets[i]['credits'] if sheets[i]['credits'] != '' else 'غير محددة'}" for i in ix)
            for ix in by_name.values() if len({str(sheets[i]["credits"]) for i in ix}) > 1]
    if diff:
        out.append(_f("credits_mismatch", "high", "ساعات معتمدة مختلفة بين شعب المقرر نفسه",
                      "شعب المقرر الواحد يجب أن تتطابق ساعاتها؛ الاختلاف يغيّر النقاط ونسبة الرسوب بين طلاب الشعب وقد يفصل المقرر إلى عمودين في الملخص.",
                      "وحّد الساعات المعتمدة لكل شعب المقرر من صفحة المقررات (⋮ ← تعديل).", diff, "/(tabs)/courses"))
    nocred = [label(i) for i, s in enumerate(sheets) if s["credits"] in ("", None)]
    if nocred:
        out.append(_f("credits_missing", "high", "مقررات بلا ساعات معتمدة",
                      "المقرر بلا ساعات لا يدخل في المعدل ولا في نسبة الرسوب.", "حدّد الساعات المعتمدة من صفحة المقررات. إن كان المقرر فعلاً بلا ساعات فاكتب 0.", nocred, "/(tabs)/courses"))
    zero = [label(i) for i, s in enumerate(sheets) if s["credits"] == 0]
    if zero:
        out.append(_f("credits_zero", "info", "مقررات ساعاتها المعتمدة صفر", "لا تدخل في المعدل ولا في نسبة الرسوب (مقصود إن كانت متطلباً بلا ساعات).",
                      "لا إجراء إن كان ذلك مقصوداً.", zero))

    # 4) درجات فوق السقف
    over = []
    for i, s in enumerate(sheets):
        cfg = s["settings"]
        for r in s["rows"]:
            for k, mx in (("coursework", cfg["coursework_max"]), ("first_exam", cfg["final_max"])):
                v = r.get(k)
                if isinstance(v, (int, float)) and v > mx:
                    over.append(f"{r['name']} ({r['reg_no']}) — {label(i)}: {E.FIELDS[k]} {v} والحد {mx}")
    if over:
        out.append(_f("over_max", "high", "درجات مرصودة أعلى من الدرجة العظمى",
                      "غالباً غُيّرت درجة السعي في اللائحة بعد الرصد، أو خُصّص للمقرر سقف مختلف.",
                      "صحّح الدرجة من صفحة السعي والأدوار، أو راجع سقف السعي للمقرر في إعدادات اللائحة.", over))

    # 5) سعي مرصود صفراً · 6) غير مؤهل بسبب السعي · 7) ناقص الرصد
    z, low, miss = [], [], []
    for i, s in enumerate(sheets):
        cfg, rows = s["settings"], s["rows"]
        if cfg["coursework_max"] > 0:
            n = sum(1 for r in rows if r.get("coursework") == 0)
            if n:
                z.append(f"{label(i)}: {n} طالب سعيهم 0")
            need = round(cfg["coursework_max"] * cfg["coursework_pass_pct"] / 100, 2)
            n = sum(1 for r in rows if isinstance(r.get("coursework"), (int, float)) and r["coursework"] < need and r.get("att_ok"))
            if n and need > 0:
                low.append(f"{label(i)}: {n} طالب سعيهم أقل من {need:g} (من {cfg['coursework_max']})")
            n = sum(1 for r in rows if r.get("coursework") is None and r.get("att_ok"))
            if n:
                miss.append(f"{label(i)}: {n} طالب بلا سعي مرصود")
    if z:
        out.append(_f("cw_zero", "medium", "سعي مرصود بقيمة صفر",
                      "الصفر درجة حقيقية: يجعل الطالب غير مؤهل للدور الأول إن كانت اللائحة تشترط حداً أدنى للسعي. قد يكون كُتب صفراً بدل ترك الخانة فارغة.",
                      "إن كان الصفر خطأ إدخال فافرغ الخانة من صفحة السعي والأدوار. إن كان المقرر بلا سعي أصلاً فاجعل «الدرجة العظمى لأعمال السعي» = 0 للمقرر من إعدادات اللائحة.", z))
    if low:
        out.append(_f("cw_below_pass", "info", "طلاب غير مؤهلين للدور الأول بسبب السعي",
                      "اللائحة تشترط حداً أدنى للسعي لدخول الدور الأول. استثناء الأهلية (الغياب) لا يرفع هذا الشرط.",
                      "إن كنتم لا تشترطون حداً للسعي فخفّضوا «نسبة النجاح في السعي» للمستوى أو المقرر من إعدادات اللائحة.", low))
    if miss:
        out.append(_f("cw_missing", "info", "سعي غير مرصود", "الطالب يبقى «بانتظار السعي» ولا يُفتح له الدور الأول حتى يُرصد سعيه.", "ارصد السعي من صفحة السعي والأدوار.", miss))

    # 8) طلاب حالتهم «إعادة» مسجّلون في مقررات المستوى (خارج الكشوف)
    real = list({rid(s["course"]["id"]) for s in sheets})
    sids = list({e["student_id"] async for e in db.enrollments.find({"course_id": {"$in": real}}, {"student_id": 1}) if ObjectId.is_valid(e.get("student_id") or "")})
    rep = [f"{x.get('full_name', '')} ({x.get('student_id', '')})" async for x in db.students.find({"_id": {"$in": [ObjectId(x) for x in sids]}, "status": "repeat"}, {"full_name": 1, "student_id": 1})]
    if rep:
        out.append(_f("repeat_excluded", "medium", "طلاب حالتهم «إعادة» مسجّلون في مقررات المستوى",
                      "الطالب الذي حالته «إعادة» لا يدخل كشوف مركز النتائج، فلا تُرصد له درجات ولا يظهر في الملخصات.",
                      "إن كان يدرس فعلاً هذا الفصل فغيّر حالته إلى «مستمر» من بيانات الطالب؛ يُعرف كمعيد من نتيجته السابقة في المستوى.", rep, "/(tabs)/students"))

    # 9) طلاب من قسم/مستوى آخر في مقرر غير مشترك · 10) مقررات بلا طلاب · 11) مستثناة
    cmap = {str(c.get("_vid") or c["_id"]): c for c in courses}
    guests = []
    for i, s in enumerate(sheets):
        c = cmap.get(s["course"]["id"])
        n = sum(1 for r in s["rows"] if str(r.get("st_level") or "") != str(level) or (r.get("st_department_id") and r["st_department_id"] != dep))
        if n and c is not None and not is_shared(c):
            guests.append(f"{label(i)}: {n} طالب من قسم أو مستوى آخر")
    if guests:
        out.append(_f("guests", "medium", "طلاب من قسم أو مستوى آخر مسجّلون في مقرر غير مشترك",
                      "هؤلاء لا يدخلون ملخصات هذا المستوى ولا ملخصات مستواهم، لأن المقرر غير مربوط بقسمهم ومستواهم.",
                      "إن كان المقرر مشتركاً فاربطه بقسمهم ومستواهم من نموذج تعديل المقرر (المقررات المشتركة)، ليظهر في كشوفهم. وإن كانوا حاملي مادة فاستخدم «النتائج السابقة».", guests, "/(tabs)/courses"))
    empty = [label(i) for i, s in enumerate(sheets) if not s["rows"]]
    if empty:
        out.append(_f("no_students", "info", "مقررات بلا طلاب في هذا الكشف", "قد تكون شعبة فارغة أو شعبة طلابها من قسم آخر.", "احذف الشعبة الفارغة أو سجّل طلابها.", empty, "/(tabs)/courses"))
    ex = await excluded_ids(db, dep, level, sem)
    if ex:
        names = sorted({c.get("name", "") async for c in db.courses.find({"_id": {"$in": [ObjectId(rid(x)) for x in ex if ObjectId.is_valid(rid(x))]}}, {"name": 1})})
        out.append(_f("excluded", "info", "مقررات مستثناة من النتيجة", "لا تدخل في المعدل ولا نسبة الرسوب ولا الملخصات.", "تُعاد من زر «المقررات المستثناة».", names))

    order = {"high": 0, "medium": 1, "info": 2}
    out.sort(key=lambda f: order[f["severity"]])
    return {"courses": len(by_name), "sections": len(sheets), "students": len({r["student_db_id"] for s in sheets for r in s["rows"]}),
            "summary": {k: sum(1 for f in out if f["severity"] == k) for k in order}, "findings": out,
            "note": "فحص آلي بقواعد ثابتة على بيانات الكشف الحالية. ما لا يظهر هنا لم يُفحص، وليس بالضرورة سليماً."}


@router.get("/rc/level-check")
async def get_level_check(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    return await level_check(get_db(), current_user, department_id, level, semester_id)

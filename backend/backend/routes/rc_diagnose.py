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


# ==================== 🔬 تشخيص حالة طالب: لماذا نتيجته هكذا؟ ====================
MARKS = ("coursework", "first_exam", "second_exam", "exceptional_exam")
WAIT = {"بانتظار السعي": "السعي", "بانتظار الدور الأول": "الدور الأول", "بانتظار الدور الثاني": "الدور الثاني", "بانتظار الدور الاستثنائي": "الدور الاستثنائي"}


async def _published(db, dep: str, level: int, sem: str, sid: str, now: dict) -> list:
    """يقارن ما اعتُمد/نُشر للطالب بالرصد الحالي — now: {اسم مطبَّع: (الاسم، الدرجة)}"""
    imp = await db.grade_imports.find_one({"source": "results_center", "department_id": dep, "level": level, "semester_id": sem}, sort=[("_id", -1)])
    if not imp:
        return [_f("not_approved", "info", "نتيجة هذا المستوى لم تُعتمد بعد", "الطالب لا يرى في تطبيقه شيئاً من هذا الفصل حتى تُعتمد الكشوف وتُنشر.",
                   "بعد اكتمال الرصد: «اعتماد الكشوف» ثم النشر للطلاب.", [])]
    out, iid = [], str(imp["_id"])
    g = await db.student_grades.find_one({"import_id": iid, "student_db_id": sid})
    b = await db.result_batches.find_one({"grade_import_id": iid}) or {}
    when = str(imp.get("imported_at") or "")[:16].replace("T", " ")
    if b.get("undone"):
        out.append(_f("pub_undone", "medium", "آخر اعتماد لهذا المستوى أُلغي", "النتيجة المعتمدة سُحبت، فلا يراها الطالب.", "أعد «اعتماد الكشوف» ثم انشر.", [f"الاعتماد: {when}"]))
    elif b.get("draft"):
        out.append(_f("pub_draft", "medium", "النتيجة معتمدة لكنها مسودة لم تُنشر للطلاب", "الاعتماد حُفظ في «النتائج» كمسودة مخفية.", "انشرها من «النتائج» ← «سجل العمليات».", [f"الاعتماد: {when}"], "/results"))
    if not g:
        out.append(_f("pub_missing", "high", "اعتُمدت نتيجة المستوى وليس للطالب بيان فيها",
                      "وقت الاعتماد لم يكن الطالب ضمن كشوف المستوى (لم يكن مسجّلاً، أو كانت حالته «إعادة»، أو كان في مستوى آخر).", "بعد تصحيح وضعه أعد «اعتماد الكشوف» ثم انشر.", [f"الاعتماد: {when}"]))
        return out
    pub = {_norm(x.get("course_name") or ""): x for x in g.get("grades") or []}
    diff = [f"{nm}: المنشور «{(pub[k].get('total') or pub[k].get('letter') or '—')}» والرصد الحالي «{tot or '—'}»" for k, (nm, tot) in now.items() if k in pub and str(pub[k].get("total") or "") != tot]
    diff += [f"{nm}: في الرصد الحالي وليس في المنشور" for k, (nm, _) in now.items() if k not in pub]
    diff += [f"{x.get('course_name')}: في المنشور وليس في الرصد الحالي" for k, x in pub.items() if k not in now]
    if diff:
        out.append(_f("pub_stale", "high", "ما اعتُمد للطالب يختلف عن الرصد الحالي",
                      "عُدّلت درجات أو تسجيلات بعد آخر اعتماد. بيان الطالب لا يتغير تلقائياً: يبقى على ما كان وقت الاعتماد.", "أعد «اعتماد الكشوف» لهذا المستوى ثم انشر ليصل التعديل للطالب.", [f"آخر اعتماد: {when}"] + diff))
    return out


async def student_explain(db, user: dict, sid: str, sem: str) -> dict:
    from fastapi import HTTPException
    from .prep_leave import _user_scope
    from .rc_level_entry import _grid, _priors
    from .rc_level_extras import prior_marks
    from .results_center import _level_sheet, prior_row, prior_total
    from .result_blocks import student_block
    _view(user)
    sc = await _user_scope(db, user)
    st = await db.students.find_one({"_id": ObjectId(sid)}) if ObjectId.is_valid(sid) else None
    dep = str((st or {}).get("department_id") or "")
    if not st or (sc is not None and dep not in sc["deps"]):
        raise HTTPException(status_code=404, detail="الطالب غير موجود ضمن نطاقك")
    try:
        level = int(st.get("level"))
    except (TypeError, ValueError):
        level = 0
    dname = ((await db.departments.find_one({"_id": ObjectId(dep)}, {"name": 1}) if ObjectId.is_valid(dep) else None) or {}).get("name", "")
    sname = ((await db.semesters.find_one({"_id": ObjectId(sem)}, {"name": 1}) if ObjectId.is_valid(sem) else None) or {}).get("name", "")
    head = {"id": sid, "name": st.get("full_name", ""), "reg_no": str(st.get("student_id") or ""), "level": level, "department": dname, "semester": sname, "status": st.get("status") or "active"}
    out, table, now = [], [], {}
    if head["status"] == "repeat":
        out.append(_f("st_repeat", "high", "حالة الطالب «إعادة» — لا يدخل كشوف مركز النتائج", "الطالب الذي حالته «إعادة» في بياناته لا تُرصد له درجات ولا يظهر في كشوف الأدوار ولا الملخصات.",
                      "إن كان يدرس فعلاً هذا الفصل فغيّر حالته إلى «مستمر» من بيانات الطالب.", [], "/(tabs)/students"))
    try:
        grid = await _grid(db, user, dep, level, sem)
    except HTTPException as e:
        out.append(_f("no_level_courses", "high", "لا توجد مقررات لقسم الطالب ومستواه في هذا الفصل", str(e.detail),
                      "تأكد من مستوى الطالب وقسمه في بياناته، ومن أن مقررات المستوى مُنشأة لهذا الفصل.", [f"القسم: {dname} · المستوى: {level}"], "/(tabs)/students"))
        grid = None
    row = next((r for r in (grid or {}).get("rows", []) if r["student_db_id"] == sid), None)
    lists: dict = {k: [] for k in ("prior_incomplete", "prior_fail", "prior_ok", "not_reg", "not_elig", "wait", "excluded", "failed")}
    in1 = False
    if grid:
        priors = await _priors(db, dep, level, sem, grid["courses"])
        for c in grid["courses"]:
            cell, pr = (row or {}).get("cells", {}).get(c["key"]), priors.get((sid, c["key"]))
            e = {"name": c["name"], "registered": bool(cell), "excluded": c["excluded"], **{k: None for k in MARKS}, "final": None, "result": "", "counted": False, "note": ""}
            if cell:
                e.update({k: cell.get(k) for k in MARKS}, final=cell.get("final"), result=cell.get("result") or "", counted=not c["excluded"])
                if c["excluded"]:
                    e["note"] = "مستثنى من النتيجة"
                    lists["excluded"].append(c["name"])
                else:
                    in1 = in1 or cell["in"]["first"]
                    now[_norm(c["name"])] = (c["name"], E.fmt(cell.get("final")) or "")
                    if e["result"] in WAIT:
                        lists["wait"].append(f"{c['name']}: لم يُرصد {WAIT[e['result']]}")
                    if cell.get("eligibility") == "غير مؤهل":
                        lists["not_elig"].append(f"{c['name']}: " + ("؛ ".join(cell.get("reasons") or []) or "غير مؤهل"))
                    if e["result"] == "راسب":
                        lists["failed"].append(f"{c['name']}: {cell.get('letter') or 'راسب'}")
            elif pr and not c["excluded"]:
                e.update(prior_marks(pr))
                fr = None if pr.get("ok") is not False else prior_row(pr, c["_cfg"])
                if pr.get("ok") is not False:
                    e.update(final=prior_total(pr), result="ناجح", counted=True, note="غير مسجّل — نتيجة مرصودة ناجحة")
                    in1 = True
                    now[_norm(c["name"])] = (c["name"], E.fmt(prior_total(pr)) or "")
                    lists["prior_ok"].append(f"{c['name']}: {E.fmt(prior_total(pr))}")
                elif fr:
                    e.update(final=fr.get("final"), result=fr["result"], counted=True, note="غير مسجّل — درجة مرصودة لم ينجح بها (تُحتسب)")
                    in1 = in1 or bool(fr.get("eligible"))
                    now[_norm(c["name"])] = (c["name"], E.fmt(fr.get("final")) or "")
                    lists["prior_fail"].append(f"{c['name']}: {fr['result']}" + (f" — {'؛ '.join(fr.get('reasons') or [])}" if fr.get("reasons") else ""))
                else:
                    e.update(result="غير مكتملة", note="غير مسجّل — درجة ناقصة لا تُحتسب")
                    got = "، ".join(f"{E.FIELDS[k]} {E.fmt(e[k])}" for k in MARKS if e[k] is not None)
                    lists["prior_incomplete"].append(f"{c['name']}: المرصود ({got or 'لا شيء'})")
            else:
                e["note"] = "مستثنى من النتيجة" if c["excluded"] else "غير مسجّل في المقرر"
                if not c["excluded"]:
                    lists["not_reg"].append(c["name"])
            table.append(e)
        level_ids = {rid(x) for c in grid["courses"] for x in c["course_ids"]}
        mine = [e["course_id"] async for e in db.enrollments.find({"student_id": sid}, {"course_id": 1}) if ObjectId.is_valid(e.get("course_id") or "") and e["course_id"] not in level_ids]
        other = [f"{c.get('name', '')} (المستوى {c.get('level')})" async for c in db.courses.find({"_id": {"$in": [ObjectId(x) for x in mine]}, "semester_id": sem}, {"name": 1, "level": 1})]
        if not row and head["status"] != "repeat":
            out.append(_f("no_enrol", "high", "الطالب غير مسجّل في أي مقرر من مقررات مستواه هذا الفصل",
                          f"كشوف المركز تُبنى من تسجيل الطالب في مقررات قسمه ومستواه. المسجَّل في بياناته: {dname} · المستوى {level}.",
                          "سجّله في مقرراته من صفحة المقررات، أو صحّح قسمه ومستواه في بيانات الطالب إن كانا خطأ.", other and ["مسجّل في: " + "، ".join(other)] or [], "/(tabs)/courses"))
        elif other:
            out.append(_f("other_courses", "medium", "مسجّل في مقررات خارج قسمه أو مستواه", "درجات هذه المقررات لا تدخل كشوف مستواه ولا ملخصاته ما لم يكن المقرر مشتركاً مربوطاً بقسمه ومستواه.",
                          "إن كان المقرر مشتركاً فاربطه بقسمه ومستواه من تعديل المقرر. وإن كان حامل مادة فارصد درجته في خانة المقرر بكشف مستواه (السعي والأدوار).", other, "/(tabs)/courses"))
    if lists["prior_incomplete"]:
        out.append(_f("prior_incomplete", "high", "درجات مرصودة في مقرر غير مسجّل فيه — ناقصة فلا تُحتسب ولا تظهر في الكشوف",
                      "الطالب غير مسجّل في المقرر هذا الفصل، ورُصدت له درجة فيه من كشف «السعي والأدوار». هذه الدرجة لا تدخل نتيجته حتى يكتمل سعيها ودورها الأول.",
                      "أكمل رصد السعي والدور الأول في خانته. وإن كان يدرس المقرر فعلاً هذا الفصل فسجّله فيه من صفحة المقررات. وإن أُدخلت خطأً فافرغ الخانات.", lists["prior_incomplete"]))
    if lists["prior_fail"]:
        out.append(_f("prior_fail", "medium", "مقرر غير مسجّل فيه، ورُصدت له درجة لم ينجح بها",
                      "تُحتسب عليه كأي مقرر: يظهر في كشف الدور الأول بعلامة «هـ» وينتقل إلى الدور التالي، وساعاته تدخل في نسبة الرسوب.",
                      "ارصد له الدور الثاني في الخانة نفسها عند انعقاده. وإن كانت الدرجة أُدخلت خطأً فافرغ خاناتها.", lists["prior_fail"]))
    if lists["wait"]:
        out.append(_f("wait", "medium", "درجات لم تُرصد — نتيجته «غير مكتمل»", "ما دام في مقرراته خانة منتظرة فلا يُحسب له معدل ولا تصدر له نتيجة نهائية.",
                      "ارصد الخانات الناقصة من «السعي والأدوار». إن كان غائباً عن الامتحان فارصد صفراً أو فعّل «الفارغ = صفر» من إعدادات اللائحة.", lists["wait"]))
    if lists["not_elig"]:
        out.append(_f("not_elig", "medium", "غير مؤهل للدور الأول في بعض مقرراته", "لا يظهر في كشف الدور الأول لهذه المقررات، وينتقل فيها إلى الدور الثاني مباشرة.",
                      "راجع سعيه أو غيابه. إن كان مستثنى بقرار فأضف «استثناء الأهلية» من صفحة الاستثناءات.", lists["not_elig"]))
    if row and not in1 and not lists["wait"]:
        out.append(_f("not_in_first", "medium", "لا يظهر في كشف الدور الأول إطلاقاً", "ليس مؤهلاً للدور الأول في أي من مقرراته (بالسعي أو بالغياب)، فيظهر في كشف الدور الثاني فقط.",
                      "انظر أسباب عدم الأهلية أعلاه.", []))
    lrow = None
    if grid and row:
        try:
            lrow = next((r for r in (await _level_sheet(db, user, dep, level, sem, "first", all_students=True))["rows"] if r["student_db_id"] == sid), None)
        except HTTPException:
            lrow = None
    r1 = (lrow or {}).get("r1") or {}
    if r1.get("decision"):
        out.append(_f("r1", "medium", f"لافتة «{r1.get('label')}» بنسبة الرسوب بعد الدور الأول",
                      r1.get("reason") or f"ساعاته الراسبة بعد الدور الأول {r1.get('failed_units')} من {r1.get('units')} = {r1.get('pct')}%. حد الإعادة {r1.get('repeat_pct')}% وحد الفصل {r1.get('dismiss_pct')}%.",
                      "قاعدة من اللائحة. إن كانت النسبة ناتجة عن مقرر لا يخصه فصحّح تسجيله؛ وإن لزم تعديل الحدود فمن إعدادات اللائحة.", lists["failed"] + lists["prior_fail"]))
    if lists["prior_ok"]:
        out.append(_f("prior_ok", "info", "مقررات غير مسجّل فيها ومحتسبة له بنتيجة ناجحة", "تدخل معدله وتظهر في الكشف بعلامة «س».", "لا إجراء.", lists["prior_ok"]))
    if lists["not_reg"]:
        out.append(_f("not_reg", "info", "مقررات في مستواه غير مسجّل فيها", "لا تظهر له في الكشوف ولا تُحسب عليه.",
                      "إن كان يدرسها فسجّله فيها. إن نجح فيها سابقاً فأدخلها من «النتائج السابقة». إن كانت لا تخصه فلا إجراء.", lists["not_reg"], "/(tabs)/courses"))
    if lists["excluded"]:
        out.append(_f("st_excluded", "info", "مقررات مستثناة من النتيجة", "لا تدخل معدله ولا نسبة رسوبه.", "تُعاد من زر «المقررات المستثناة» في السعي والأدوار.", lists["excluded"]))
    if grid and row:
        out += await _published(db, dep, level, sem, sid, now)
    blk = await student_block(db, st)
    if blk:
        out.append(_f("blocked", "medium", "نتيجة الطالب محجوبة عنه في التطبيق", blk, "يُرفع من صفحة «حجب النتائج».", [], "/result-blocks"))
    order = {"high": 0, "medium": 1, "info": 2}
    out.sort(key=lambda f: order[f["severity"]])
    label = ((lrow or {}).get("sem") or {}).get("label")
    verdict = "ليس في كشوف المستوى" if not lrow else f"نتيجته الحالية في كشف المستوى: {r1.get('label') or label or 'ناجح'}"
    mk = lambda e: " · ".join(f"{E.FIELDS[k]}={E.fmt(e[k])}" for k in MARKS if e[k] is not None) or "لا درجات"  # noqa: E731
    rep = [f"تشخيص حالة طالب — {head['name']} ({head['reg_no']})", f"{dname} · المستوى {level} · {sname} · الحالة: {head['status']}", verdict, "",
           "المقررات:"] + [f"- {e['name']}: {'مسجّل' if e['registered'] else 'غير مسجّل'} · {mk(e)} · النتيجة: {e['result'] or '—'} · {'محتسب' if e['counted'] else 'غير محتسب'}" + (f" · {e['note']}" if e["note"] else "") for e in table]
    rep += ["", "الملاحظات:"] + ([f"- [{f['severity_ar']}] {f['title']}" + "".join(f"\n    • {x}" for x in f["items"]) for f in out] or ["- لا ملاحظات"])
    rep += ["", f"معرّفات للمبرمج: student={sid} department={dep} level={level} semester={sem}"]
    return {"student": head, "verdict": verdict, "courses": table, "findings": out, "summary": {k: sum(1 for f in out if f["severity"] == k) for k in order},
            "report": "\n".join(rep), "note": "تشخيص آلي بقواعد ثابتة، قراءة فقط. إن لم يظهر هنا سبب مشكلتك فانسخ التقرير وأرسله للمبرمج."}


@router.get("/rc/student-explain")
async def get_student_explain(student_db_id: str, semester_id: str, current_user: dict = Depends(get_current_user)):
    return await student_explain(get_db(), current_user, student_db_id, semester_id)

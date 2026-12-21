"""كشف المستوى — إضافات: المقررات المستثناة من النتيجة · النتائج السابقة للمقررات غير المسجّل فيها · تصدير الملخصات المصفّاة"""
import io
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from .deps import get_current_user, get_db, log_activity
from .prep_leave import _user_scope
from .results_center import _course_settings, _decisions, _level_sheet, _need, _view, prior_total, excluded_ids, rid, scope_courses, vid, view_course
from services import rc_engine as E

router = APIRouter()


def _same(courses: list, i: int) -> list:
    """شعب نفس المقرر (نفس الاسم بعد التطبيع كما في كشف الرصد) — أول عنصر هو المقرر المعتمد للنتيجة السابقة"""
    from .rc_level_entry import _norm
    n = _norm(courses[i]["name"])
    return [k for k, c in enumerate(courses) if _norm(c["name"]) == n]


def _key(dep: str, level: int, sem: str) -> str:
    return f"{dep}|{level}|{sem}"


async def _guard(db, u: dict, dep: str, level: int, sem: str, edit: bool = True):
    (_need(u, "rc_approve", "اعتماد الكشوف") if edit else _view(u))
    sc = await _user_scope(db, u)
    if sc is not None and dep not in sc["deps"]:
        raise HTTPException(status_code=403, detail="هذا القسم خارج نطاقك")
    if edit and await db.rc_level_locks.find_one({"_id": _key(dep, level, sem), "locked": True}):
        raise HTTPException(status_code=400, detail="كشوف المستوى مقفلة نهائياً — فك الإقفال أولاً")


def _base(d: dict) -> tuple:
    try:
        return d.get("department_id") or "", int(d.get("level") or 0), d.get("semester_id") or ""
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="مستوى غير صالح")


# ==================== 🚫 المقررات المستثناة من النتيجة ====================
async def _groups(db, dep: str, level: int, sem: str) -> list:
    """مقررات المستوى مجمّعة بالاسم: المقرر متعدد الشُعب سطر واحد"""
    from .rc_level_entry import _norm
    out: dict = {}
    for c in sorted(await scope_courses(db, dep, level, sem), key=lambda c: (c.get("name") or "", str(c.get("section") or ""))):
        g = out.setdefault(_norm(c.get("name", "")), {"id": vid(c), "ids": [], "name": (c.get("name") or "").strip(), "code": c.get("code", ""), "sections": []})
        g["ids"].append(vid(c))
        if c.get("section"):
            g["sections"].append(c["section"])
    return list(out.values())



@router.get("/rc/level-excluded")
async def get_excluded(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id, edit=False)
    doc = await db.rc_level_excluded.find_one({"_id": _key(department_id, level, semester_id)}) or {}
    ex = await excluded_ids(db, department_id, level, semester_id)
    return {"courses": [{**g, "excluded": bool(set(g["ids"]) & ex)} for g in await _groups(db, department_id, level, semester_id)],
            "by_name": doc.get("by_name", ""), "updated_at": doc["updated_at"].isoformat() if isinstance(doc.get("updated_at"), datetime) else None}


@router.put("/rc/level-excluded")
async def put_excluded(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    dep, level, sem = _base(data)
    await _guard(db, current_user, dep, level, sem)
    want, groups = set(data.get("course_ids") or []), await _groups(db, dep, level, sem)
    hit = [g for g in groups if set(g["ids"]) & want]  # استثناء أي شعبة = استثناء المقرر بكل شُعبه
    ids = sorted({i for g in hit for i in g["ids"]})
    if groups and len(hit) >= len(groups):
        raise HTTPException(status_code=400, detail="لا يمكن استثناء كل مقررات المستوى")
    await db.rc_level_excluded.update_one({"_id": _key(dep, level, sem)}, {"$set": {"course_ids": ids, "department_id": dep, "level": level, "semester_id": sem,
                                          "by_name": current_user.get("full_name") or current_user.get("username", ""), "updated_at": datetime.now(timezone.utc)}}, upsert=True)
    await log_activity(current_user, "rc_level_excluded", "rc_level_excluded", _key(dep, level, sem), f"م{level}", {"count": len(ids)})
    return {"course_ids": ids, "message": f"المقررات المستثناة من النتيجة: {len(hit)}" if ids else "لا توجد مقررات مستثناة"}


# ==================== 📜 النتائج السابقة (مقرر نجح فيه سابقاً وغير مسجّل فيه الآن) ====================
async def _ctx(db, u, dep, level, sem):
    d = await _level_sheet(db, u, dep, level, sem, "first", all_students=True)
    studs = {r["student_db_id"]: r for r in d["rows"]}
    return d, studs


async def _check(db, course_id: str, cw, ex):
    c = await view_course(db, course_id)
    if not c:
        raise HTTPException(status_code=404, detail="المقرر غير موجود")
    cfg = await _course_settings(db, c)
    cw_v, e1 = E.parse_mark(cw, cfg["coursework_max"], False)
    ex_v, e2 = E.parse_mark(ex, 100 - cfg["coursework_max"], False)
    if e1 or e2 or cw_v is None or ex_v is None:
        return None, f"السعي (0–{cfg['coursework_max']:g}) والامتحان (0–{100 - cfg['coursework_max']:g}) مطلوبان"
    if cw_v + ex_v < cfg["pass_mark"]:
        return None, f"المجموع {E.fmt(cw_v + ex_v)} أقل من درجة النجاح {cfg['pass_mark']:g}"
    return (cw_v, ex_v), None


@router.get("/rc/prior-results")
async def list_prior(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id, edit=False)
    out = []
    async for p in db.rc_prior_results.find({"department_id": department_id, "level": level, "semester_id": semester_id, "empty": {"$ne": True}}):
        out.append({"id": str(p["_id"]), "course_id": p["course_id"], "student_db_id": p["student_db_id"], "coursework": p.get("coursework"), "exam": p.get("exam"),
                    **prior_marks(p), "ok": p.get("ok") is not False, "result": p.get("result") or "ناجح",
                    "total": prior_total(p), "note": p.get("note", ""), "by_name": p.get("by_name", "")})
    return {"items": out}


PF = ("coursework", "first_exam", "second_exam", "exceptional_exam")


def prior_marks(p: dict) -> dict:
    """درجات النتيجة السابقة بنفس خانات الكشف — السجلات القديمة (سعي + امتحان) يظهر امتحانها في الدور الأول"""
    m = {f: p.get(f) for f in PF}
    if p.get("exam") is not None and all(m[f] is None for f in PF[1:]):
        m["first_exam"] = p["exam"]
    return m


async def save_prior_cells(db, u, dep: str, level: int, sem: str, sid: str, course_ids: list, changes: dict, cfg: dict):
    """يحفظ خانات نتيجة سابقة (None = تفريغ) ويحسب المجموع بنفس قواعد الكشف — تُحتسب في النتيجة عند النجاح فقط"""
    q = {"department_id": dep, "level": level, "semester_id": sem, "student_db_id": sid}
    cur = await db.rc_prior_results.find_one({**q, "course_id": {"$in": course_ids}}) or {}
    m = {**prior_marks({} if cur.get("empty") else cur), **changes}
    empty = all(v is None for v in m.values())
    if empty and not cur:
        return None
    r = E.compute(m, cfg, {}, {"exceptional": {"capped": True}})
    ok = not empty and r.get("result") == "ناجح"
    doc = {**m, "empty": empty, "total": None if empty else r.get("final"), "ok": ok, "result": r.get("result") or "", "exam": round(r["final"] - (m["coursework"] or 0), 2) if ok else None,
           "by_name": u.get("full_name") or u.get("username", ""), "updated_at": datetime.now(timezone.utc)}
    await db.rc_prior_results.update_one({**q, "course_id": cur.get("course_id") or course_ids[0]}, {"$set": doc, "$setOnInsert": {"note": ""}}, upsert=True)
    return None if empty else doc


@router.put("/rc/prior-results/cell")
async def put_prior_cell(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """رصد خانة واحدة (سعي/دور) لطالب غير مسجّل في المقرر هذا الفصل — من كشف السعي والأدوار مباشرة"""
    from .rc_level_entry import _grid
    db = get_db()
    dep, level, sem = _base(data)
    await _guard(db, current_user, dep, level, sem)
    sid, key, f = data.get("student_db_id") or "", data.get("course_key") or "", data.get("field") or ""
    d = await _grid(db, current_user, dep, level, sem)
    st = next((r for r in d["rows"] if r["student_db_id"] == sid), None)
    g = next((c for c in d["courses"] if c["key"] == key), None)
    if f not in PF or not st or st["guest"] or not g or g["excluded"]:
        raise HTTPException(status_code=400, detail="الطالب أو المقرر ليس ضمن كشف هذا المستوى")
    if st["cells"].get(key):
        raise HTTPException(status_code=400, detail="الطالب مسجّل في هذا المقرر هذا الفصل")
    val, err = E.parse_mark(data.get("value"), g["max"][f], f != "coursework")
    if err:
        raise HTTPException(status_code=400, detail=err)
    doc = await save_prior_cells(db, current_user, dep, level, sem, sid, g["course_ids"], {f: val}, g["_cfg"])
    await log_activity(current_user, "rc_prior_result", "rc_prior_results", sid, f"م{level}", {"course": g["name"], "field": f, "value": val})
    return {"message": "تم الحفظ", "total": (doc or {}).get("total"), "ok": (doc or {}).get("ok")}


async def _upsert(db, u, dep, level, sem, sid, cid, vals, note):
    await db.rc_prior_results.update_one({"department_id": dep, "level": level, "semester_id": sem, "course_id": cid, "student_db_id": sid},
                                         {"$set": {"coursework": vals[0], "exam": vals[1], "first_exam": vals[1], "second_exam": None, "exceptional_exam": None,
                                                   "total": round(vals[0] + vals[1], 2), "ok": True, "empty": False, "result": "ناجح", "note": (note or "").strip()[:120],
                                                   "by_name": u.get("full_name") or u.get("username", ""), "updated_at": datetime.now(timezone.utc)}}, upsert=True)


@router.put("/rc/prior-results")
async def put_prior(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    db = get_db()
    dep, level, sem = _base(data)
    await _guard(db, current_user, dep, level, sem)
    sid, cid = data.get("student_db_id") or "", data.get("course_id") or ""
    d, studs = await _ctx(db, current_user, dep, level, sem)
    if sid not in studs:
        raise HTTPException(status_code=400, detail="الطالب ليس من طلاب هذا المستوى")
    i = next((k for k, c in enumerate(d["courses"]) if c["id"] == cid), None)
    if i is None:
        raise HTTPException(status_code=400, detail="المقرر ليس ضمن كشف المستوى (أو مستثنى)")
    same = _same(d["courses"], i)
    i, cid = same[0], d["courses"][same[0]]["id"]  # نتيجة واحدة لكل مقرر مهما تعددت شعبه
    await db.rc_prior_results.delete_many({"department_id": dep, "level": level, "semester_id": sem, "student_db_id": sid,
                                           "course_id": {"$in": [d["courses"][k]["id"] for k in same[1:]]}}) if len(same) > 1 else None
    if any(studs[sid]["cells"][k] and not studs[sid]["cells"][k].get("prior") for k in same):
        raise HTTPException(status_code=400, detail="الطالب مسجّل في هذا المقرر هذا الفصل — النتيجة السابقة للمقرر غير المسجّل فيه فقط")
    vals, err = await _check(db, cid, data.get("coursework"), data.get("exam"))
    if err:
        raise HTTPException(status_code=400, detail=err)
    await _upsert(db, current_user, dep, level, sem, sid, cid, vals, data.get("note"))
    await log_activity(current_user, "rc_prior_result", "rc_prior_results", sid, f"م{level}", {"course_id": cid, "total": vals[0] + vals[1]})
    return {"message": f"حُفظت النتيجة السابقة: {E.fmt(vals[0] + vals[1])}"}


@router.delete("/rc/prior-results")
async def del_prior(department_id: str, level: int, semester_id: str, course_id: str, student_db_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id)
    r = await db.rc_prior_results.delete_one({"department_id": department_id, "level": level, "semester_id": semester_id, "course_id": course_id, "student_db_id": student_db_id})
    if not r.deleted_count:
        raise HTTPException(status_code=404, detail="لا توجد نتيجة سابقة")
    await log_activity(current_user, "rc_prior_result_delete", "rc_prior_results", student_db_id, f"م{level}", {"course_id": course_id})
    return {"message": "حُذفت النتيجة السابقة"}


@router.post("/rc/prior-results/import")
async def import_prior(file: UploadFile = File(...), department_id: str = Form(...), level: int = Form(...), semester_id: str = Form(...),
                       commit: str = Form("false"), current_user: dict = Depends(get_current_user)):
    """Excel: رقم القيد | رمز المقرر أو اسمه | السعي | الامتحان | ملاحظة (الفصل السابق)"""
    from .student_results import _rows, _text
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id)
    d, studs = await _ctx(db, current_user, department_id, level, semester_id)
    by_reg = {r["reg_no"]: r for r in studs.values()}
    _cd = {str(c["_id"]): c async for c in db.courses.find({"_id": {"$in": [ObjectId(rid(c["id"])) for c in d["courses"]]}}, {"code": 1, "name": 1})}
    cdocs = {c["id"]: _cd[rid(c["id"])] for c in d["courses"] if rid(c["id"]) in _cd}
    find = {}
    for i, c in enumerate(d["courses"]):
        for k in (cdocs.get(c["id"], {}).get("code"), c["name"]):
            if k:
                find.setdefault(str(k).strip(), i)
    try:
        rows = _rows(await file.read(), file.filename)
    except Exception:
        raise HTTPException(status_code=400, detail="تعذّرت قراءة الملف — استخدم Excel (xlsx/xls) أو CSV")
    out, seen = [], set()
    for x in rows:
        x = list(x) + [None] * 5
        reg, cname = _text(x[0]), _text(x[1])
        if not reg or not any(ch.isdigit() for ch in reg):
            continue
        st, i = by_reg.get(reg), find.get(cname)
        it = {"reg_no": reg, "name": (st or {}).get("name", ""), "course": cname, "coursework": _text(x[2]), "exam": _text(x[3]), "note": _text(x[4])}
        if not st:
            it.update(status="rejected", reason="ليس من طلاب هذا المستوى")
        elif i is None:
            it.update(status="rejected", reason="المقرر غير موجود في كشف المستوى (أو مستثنى)")
        elif (i := _same(d["courses"], i)[0]) is not None and any(st["cells"][k] and not st["cells"][k].get("prior") for k in _same(d["courses"], i)):
            it.update(status="rejected", reason="مسجّل في المقرر هذا الفصل")
        elif (reg, i) in seen:
            it.update(status="rejected", reason="مكرر في الملف")
        else:
            vals, err = await _check(db, d["courses"][i]["id"], x[2], x[3])
            if err:
                it.update(status="rejected", reason=err)
            else:
                seen.add((reg, i))
                it.update(status="ok", course=d["courses"][i]["name"], total=E.fmt(vals[0] + vals[1]), _v=(st["student_db_id"], d["courses"][i]["id"], vals))
        out.append(it)
    counts = {k: sum(1 for i in out if i["status"] == k) for k in ("ok", "rejected")}
    if commit.lower() == "true":
        for it in out:
            if it["status"] == "ok":
                sid, cid, vals = it["_v"]
                await _upsert(db, current_user, department_id, level, semester_id, sid, cid, vals, it["note"])
        await log_activity(current_user, "rc_prior_results_import", "rc_prior_results", department_id, f"م{level}", counts)
    for it in out:
        it.pop("_v", None)
    if commit.lower() != "true":
        return {"preview": True, "rows": out, "counts": counts}
    return {"counts": counts, "rows": out, "message": f"حُفظت {counts['ok']} نتيجة سابقة"}


def _ckeys(c: dict) -> list:
    return [k for k in (f'cc:{c.get("curriculum_course_id") or ""}', f'code:{(c.get("code") or "").strip()}', f'name:{(c.get("name") or "").strip()}') if not k.endswith(":")]


@router.post("/rc/prior-results/auto")
async def auto_prior(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """بحث تلقائي: لكل خانة غير مسجّل فيها — نفس المقرر في فصل سابق معتمد ومنشور ونجح فيه الطالب ← السعي والامتحان من كشفه"""
    db = get_db()
    dep, level, sem = _base(data)
    await _guard(db, current_user, dep, level, sem)
    d, studs = await _ctx(db, current_user, dep, level, sem)
    _cd = {str(c["_id"]): c async for c in db.courses.find({"_id": {"$in": [ObjectId(rid(c["id"])) for c in d["courses"]]}})}
    cur = {c["id"]: _cd[rid(c["id"])] for c in d["courses"] if rid(c["id"]) in _cd}
    want: dict = {}
    for sid, row in studs.items():
        for i, c in enumerate(d["courses"]):
            same = _same(d["courses"], i)
            if c["id"] in cur and same[0] == i and all(row["cells"][k] is None or row["cells"][k].get("prior") for k in same):
                for k in _ckeys(cur[c["id"]]):
                    want.setdefault(k, set()).add((sid, c["id"]))
    pub = {b["grade_import_id"] async for b in db.result_batches.find({"grade_import_id": {"$exists": True, "$ne": None}, "draft": {"$ne": True}, "undone": {"$ne": True}}, {"grade_import_id": 1})}
    pcids = set()
    async for i in db.grade_imports.find({"source": "results_center", "_id": {"$in": [ObjectId(x) for x in pub if ObjectId.is_valid(x)]}, "semester_id": {"$ne": sem}}, {"course_ids": 1}):
        pcids |= set(i.get("course_ids") or [])
    from ._active_semester import normalize_sem_date
    olds = [c for c in [await view_course(db, x) for x in pcids] if c]
    sdocs = {str(x["_id"]): x async for x in db.semesters.find({"_id": {"$in": [ObjectId(o["semester_id"]) for o in olds if ObjectId.is_valid(str(o.get("semester_id") or ""))]
                                                                                 + ([ObjectId(sem)] if ObjectId.is_valid(sem) else [])}}, {"name": 1, "start_date": 1})}
    sems = {k: v.get("name", "") for k, v in sdocs.items()}
    cur_start = normalize_sem_date((sdocs.get(sem) or {}).get("start_date"))
    if cur_start:  # الفصول السابقة فقط (التي تبدأ قبل الفصل الحالي)
        olds = [o for o in olds if (normalize_sem_date((sdocs.get(str(o.get("semester_id") or "")) or {}).get("start_date")) or "9999") < cur_start]
    found: dict = {}
    for oc in olds:
        pairs = set().union(*[want.get(k, set()) for k in _ckeys(oc)])
        if not pairs:
            continue
        ocid = str(oc["_id"])
        cfg = await _course_settings(db, oc)
        marks = {m["student_db_id"]: m async for m in db.rc_marks.find({"course_id": ocid, "student_db_id": {"$in": [p[0] for p in pairs]}})}
        decs = await _decisions(db, ocid)
        for sid, cid in pairs:
            m = marks.get(sid)
            if not m:
                continue
            res = E.compute(m, cfg, {}, decs.get(sid) or {})
            if res.get("result") != "ناجح" or not isinstance(res.get("final"), (int, float)):
                continue
            cw = min(round((m.get("coursework") or 0) + ((m.get("grace") or {}).get("coursework") or 0), 2), cfg["coursework_max"])
            prev = found.get((sid, cid))
            if not prev or res["final"] > prev["total"]:
                found[(sid, cid)] = {"cw": cw, "exam": round(res["final"] - cw, 2), "total": res["final"], "from": sems.get(str(oc.get("semester_id") or ""), "") or oc.get("name", "")}
    have = {(p["student_db_id"], p["course_id"]) async for p in db.rc_prior_results.find({"department_id": dep, "level": level, "semester_id": sem, "empty": {"$ne": True}}, {"student_db_id": 1, "course_id": 1})}
    cname = {c["id"]: c["name"] for c in d["courses"]}
    out = []
    for (sid, cid), f in found.items():
        it = {"student_db_id": sid, "name": studs[sid]["name"], "reg_no": studs[sid]["reg_no"], "course_id": cid, "course": cname[cid],
              "coursework": f["cw"], "exam": f["exam"], "total": E.fmt(f["total"]), "from": f["from"]}
        if (sid, cid) in have:
            it.update(status="exists", reason="مُدخلة سابقاً — لا تُستبدل")
        else:
            _, err = await _check(db, cid, f["cw"], f["exam"])
            it.update(status="rejected", reason=err) if err else it.update(status="ok")
        out.append(it)
    out.sort(key=lambda x: (x["name"], x["course"]))
    counts = {k: sum(1 for i in out if i["status"] == k) for k in ("ok", "exists", "rejected")}
    missing = len(set().union(*want.values()) if want else set()) - len(found)
    if not data.get("commit"):
        return {"preview": True, "rows": out, "counts": counts, "not_found": missing}
    for it in out:
        if it["status"] == "ok":
            await _upsert(db, current_user, dep, level, sem, it["student_db_id"], it["course_id"], (it["coursework"], it["exam"]), f'تلقائي: {it["from"]}')
    await log_activity(current_user, "rc_prior_results_auto", "rc_prior_results", dep, f"م{level}", counts)
    return {"counts": counts, "message": f"حُفظت {counts['ok']} نتيجة سابقة تلقائياً"}


@router.get("/rc/prior-results/export")
async def prior_export(department_id: str, level: int, semester_id: str, fmt: str = "xlsx", current_user: dict = Depends(get_current_user)):
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id, edit=False)
    items = [p async for p in db.rc_prior_results.find({"department_id": department_id, "level": level, "semester_id": semester_id, "empty": {"$ne": True}})]
    st = {str(x["_id"]): x async for x in db.students.find({"_id": {"$in": [ObjectId(p["student_db_id"]) for p in items if ObjectId.is_valid(p["student_db_id"])]}}, {"full_name": 1, "student_id": 1})}
    _cn = {str(x["_id"]): x.get("name", "") async for x in db.courses.find({"_id": {"$in": [ObjectId(rid(p["course_id"])) for p in items if ObjectId.is_valid(rid(p["course_id"]))]}}, {"name": 1})}
    cs = {p["course_id"]: _cn[rid(p["course_id"])] for p in items if rid(p["course_id"]) in _cn}
    items.sort(key=lambda p: ((st.get(p["student_db_id"]) or {}).get("full_name", ""), cs.get(p["course_id"], "")))
    head = ["#", "الاسم", "رقم القيد", "المقرر", "السعي", "الامتحان", "المجموع", "ملاحظة", "أدخلها", "التاريخ"]
    body = [[i + 1, (st.get(p["student_db_id"]) or {}).get("full_name", ""), str((st.get(p["student_db_id"]) or {}).get("student_id") or ""), cs.get(p["course_id"], "—"),
             E.fmt(p.get("coursework")), E.fmt(p.get("exam")), E.fmt(prior_total(p)), p.get("note", ""), p.get("by_name", ""),
             p["updated_at"].strftime("%Y-%m-%d") if isinstance(p.get("updated_at"), datetime) else ""] for i, p in enumerate(items)]
    sub = await _sub(db, department_id, level, semester_id, f"العدد: {len(body)}")
    return _out("النتائج السابقة المدخلة", sub, head, body, fmt, "rc_prior_results_list", (0.8, 5, 2.2, 4, 1.4, 1.4, 1.4, 4, 3, 2.2))


async def _sub(db, dep, level, sem, *extra) -> str:
    d = await db.departments.find_one({"_id": ObjectId(dep)}, {"name": 1}) if ObjectId.is_valid(dep) else None
    s = await db.semesters.find_one({"_id": ObjectId(sem)}, {"name": 1}) if ObjectId.is_valid(sem) else None
    return " · ".join(x for x in [(d or {}).get("name", ""), f"المستوى {level}", (s or {}).get("name", ""), *extra] if x)


def _out(title, sub, head, body, fmt, fname, widths, groups=None):
    if fmt == "pdf":
        return StreamingResponse(_pdf(title, sub, head, body, widths, groups), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename={fname}.pdf"})
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = title[:30]
    ws.sheet_view.rightToLeft = True
    ws.append([title])
    ws.append([sub])
    ws["A1"].font = Font(bold=True, size=14)
    for g, rows in (groups or [(None, body)]):
        if g:
            ws.append([])
            ws.append([g])
            ws.cell(ws.max_row, 1).font, ws.cell(ws.max_row, 1).fill = Font(bold=True, size=12, color="FFFFFF"), PatternFill("solid", fgColor="1E3A8A")
        ws.append(head)
        for c in ws[ws.max_row]:
            c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="E2E8F0")
        for b in rows:
            ws.append(b)
            for c in ws[ws.max_row]:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = max(5, w * 3.2)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename={fname}.xlsx"})


@router.get("/rc/prior-results/template")
async def prior_template(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    from .results_center import _xlsx
    db = get_db()
    await _guard(db, current_user, department_id, level, semester_id, edit=False)
    d, studs = await _ctx(db, current_user, department_id, level, semester_id)
    body = [[r["reg_no"], r["name"], c["name"], "", "", ""] for r in sorted(studs.values(), key=lambda x: x["name"])
            for i, c in enumerate(d["courses"]) if _same(d["courses"], i)[0] == i and all(r["cells"][k] is None for k in _same(d["courses"], i))]
    return _xlsx("النتائج السابقة — المقررات غير المسجّل فيها", ["رقم القيد", "المقرر", "السعي", "الامتحان", "ملاحظة (الفصل السابق)", "الاسم (للمرجع فقط)"],
                 [[b[0], b[2], b[3], b[4], b[5], b[1]] for b in body], "rc_prior_results.xlsx")


# ==================== 📊 تصدير الملخصات المصفّاة ====================
def _filtered(rows: list, statuses: str, max_need: str, q: str) -> list:
    sel = [x for x in (statuses or "").split(",") if x]
    try:
        mx = float(max_need) if max_need else None
    except ValueError:
        mx = None
    return [r for r in rows if (not sel or r["status"] in sel) and (mx is None or (r["need_count"] > 0 and r["total_need"] <= mx))
            and (not q or q in r["name"] or q in str(r["reg_no"]))]


@router.get("/rc/summaries/export")
async def summaries_export(department_id: str, level: int, semester_id: str, fmt: str = "xlsx", statuses: str = "", max_need: str = "", q: str = "", group: str = "",
                           current_user: dict = Depends(get_current_user)):
    from .rc_summaries import STATUS_AR, _public, _students
    _view(current_user)
    db = get_db()
    _, rows = await _students(db, current_user, department_id, level, semester_id)
    rows = _filtered([_public(p) for p in rows], statuses, max_need, q)
    dep = await db.departments.find_one({"_id": ObjectId(department_id)}, {"name": 1}) if ObjectId.is_valid(department_id) else None
    sem = await db.semesters.find_one({"_id": ObjectId(semester_id)}, {"name": 1}) if ObjectId.is_valid(semester_id) else None
    scope = "، ".join(STATUS_AR.get(x, x) for x in statuses.split(",") if x) or "كل الطلاب"
    sub = " · ".join(x for x in [(dep or {}).get("name", ""), f"المستوى {level}", (sem or {}).get("name", ""), f"النطاق: {scope}",
                                 f"ينقصه ≤ {max_need}" if max_need else "", f"بحث: {q}" if q else "", f"العدد: {len(rows)}"] if x)

    def need_txt(r):
        return " · ".join(f'{c["name"]}: ' + (f'ينقصه {E.fmt(c["need"]["amount"])} ({c["need"]["field_ar"]})' if c["need"] else f'غياب {c.get("att_pct") or "—"}%')
                          for c in r["courses"] if c["need"] or c["status"] in ("repeat", "dismiss"))
    if group in ("course", "council"):
        by: dict = {}
        for r in rows:
            for c in r["courses"]:
                if c["need"]:
                    by.setdefault(c["name"], []).append((r, c))
        head = ["#", "الاسم", "رقم القيد", "حالة الطالب", "الخانة", "ينقصه"]
        groups = [(f"المقرر: {name} · عدد الطلاب: {len(lst)} · مجموع النقص: {E.fmt(round(sum(c['need']['amount'] for _, c in lst), 2))}",
                   [[i + 1, r["name"], r["reg_no"], r["status_ar"], c["need"]["field_ar"], c["need"]["amount"]]
                    for i, (r, c) in enumerate(sorted(lst, key=lambda x: (x[1]["need"]["amount"], x[0]["name"])))]) for name, lst in sorted(by.items())]
        groups = groups or [("لا يوجد من ينقصه درجات في هذا النطاق", [])]
        if group == "council":
            from .rc_summaries import _counts
            cn = _counts([{"status": x["status"]} for x in rows])
            pdf = _pdf("تقرير المجلس — حالات الطلاب ودرجات الرأفة المقترحة", sub, head, [], (0.9, 7, 2.6, 2.6, 2.6, 1.8), groups,
                       counts=[(STATUS_AR[k], cn[k]) for k in STATUS_AR] + [("الإجمالي", len(rows))], sigs=["مقرر اللجنة", "رئيس القسم", "عميد الكلية"])
            return StreamingResponse(pdf, media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=rc_council_report.pdf"})
        return _out("الملخصات حسب المقرر", sub, head, [], fmt, "rc_summaries_by_course", (0.9, 7, 2.6, 2.6, 2.6, 1.8), groups)
    head = ["#", "الاسم", "رقم القيد", "الحالة", "ما ينقصه لكل مقرر", "مجموع النقص"]
    body = [[i + 1, r["name"], r["reg_no"], r["status_ar"], need_txt(r), E.fmt(r["total_need"]) if r["need_count"] else "—"] for i, r in enumerate(rows)]
    return _out("الملخصات", sub, head, body, fmt, "rc_summaries", (0.9, 6.5, 2.6, 3, 11, 2))


def _pdf(title: str, sub: str, head: list, body: list, widths, groups=None, counts=None, sigs=None) -> io.BytesIO:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from services.pdf_pages import _ar, _fonts
    _fonts()
    page = landscape(A4)
    k = (page[0] - 2 * cm) / (sum(widths) * cm)
    ws = [w * cm * k for w in widths][::-1]
    cs = ParagraphStyle("c", fontName="Amiri-Bold", fontSize=8.5, leading=11, alignment=2)
    gs = ParagraphStyle("g", fontName="Amiri-Bold", fontSize=12, leading=16, alignment=2, textColor=colors.HexColor("#1E3A8A"))

    def table(rows):
        grid = [[_ar(h) for h in head][::-1]] + [[Paragraph(_ar(str(v)), cs) if isinstance(v, str) and len(v) > 25 else _ar(E.fmt(v) if isinstance(v, float) else str(v if v is not None else "-")) for v in b][::-1] for b in rows]
        t = Table(grid, colWidths=ws, repeatRows=1)
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFAFA")])]))
        return t
    story = [Paragraph(_ar(sub), ParagraphStyle("s", fontName="Amiri-Bold", fontSize=10.5, leading=15, alignment=2)),
             Paragraph(_ar(title), ParagraphStyle("t", fontName="Amiri-Bold", fontSize=17, leading=24, alignment=1)), Spacer(1, 6)]
    if counts:
        ct = Table([[_ar(str(n)) for _, n in counts][::-1], [_ar(lb) for lb, _ in counts][::-1]], colWidths=[(page[0] - 2 * cm) / len(counts)] * len(counts))
        ct.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, 0), 14), ("FONTSIZE", (0, 1), (-1, 1), 9),
                                ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")), ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F1F5F9"))]))
        story += [Paragraph(_ar("أولاً: ملخص حالات الطلاب"), gs), Spacer(1, 3), ct, Spacer(1, 6), Paragraph(_ar("ثانياً: من ينقصه درجات — حسب المقرر"), gs)]
    for g, rows in (groups or [(None, body)]):
        if g:
            story += [Spacer(1, 8), Paragraph(_ar(g), gs), Spacer(1, 3)]
        story.append(table(rows))
    if sigs:
        ps = ParagraphStyle("p", fontName="Amiri-Bold", fontSize=11, leading=20, alignment=2)
        dec = [Spacer(1, 14), Paragraph(_ar("ثالثاً: قرار المجلس"), gs)] + [Paragraph(_ar("." * 140), ps) for _ in range(3)] + [Spacer(1, 16)]
        sw = (page[0] - 2 * cm) / len(sigs)
        st = Table([[_ar(x) for x in sigs][::-1], [_ar("الاسم: ....................")] * len(sigs), [_ar("التوقيع: ..................")] * len(sigs),
                    [_ar("التاريخ: ...... / ...... / ............")] * len(sigs)], colWidths=[sw] * len(sigs), rowHeights=[22, 26, 30, 24])
        st.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, 0), 12), ("FONTSIZE", (0, 1), (-1, -1), 10), ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
        from reportlab.platypus import KeepTogether
        story.append(KeepTogether(dec + [st]))
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=page, leftMargin=cm, rightMargin=cm, topMargin=1.2 * cm, bottomMargin=cm, title=title).build(story)
    buf.seek(0)
    return buf


# ==================== 📋 ملخص الدور الأول (نموذج الكلية الورقي) ====================
R1S_ORANGE = "F8CBAD"


SUM_KINDS = {"first": ("first", "ملخص الدور الأول", ["سعي", "فصلي"]), "second": ("second", "ملخص الدور الثاني", ["سعي", "دور ثانٍ"]), "final": ("exc", "الملخص النهائي العام", ["الدرجة"])}
POS_KEY = {"فصل": "dismiss", "إعادة": "repeat", "دور ثانٍ": "second", "تصفية": "exc", "راسب": "failed", "غير مكتمل": "pending"}


async def _summary_sheet(db, user: dict, department_id: str, level: int, semester_id: str, kind: str = "first") -> dict:
    """ملخص المستوى بنموذج الكلية: الدوران = درجات المقررات غير الناجحة فقط · النهائي = كل المقررات. مع نسبة الرسوب بالساعات والموقف (المعدل للناجح)"""
    from .rc_level_entry import _norm
    from .results_center import _collect, _level_sheet, _units
    if kind not in SUM_KINDS:
        raise HTTPException(status_code=400, detail="نوع ملخص غير معروف")
    rnd, title, subs = SUM_KINDS[kind]
    _, sheets = await _collect(db, user, department_id, level, semester_id)
    lv = await _level_sheet(db, user, department_id, level, semester_id, rnd, all_students=True)
    keys, courses = [], []
    for s in sheets:
        k = _norm(s["course"]["name"])
        if k not in keys:
            keys.append(k)
            courses.append({"key": k, "name": s["course"]["name"].strip(), "units": _units(s["credits"])})
    raw: dict = {}
    for s in sheets:
        for r in s["rows"]:
            raw[(r["student_db_id"], _norm(s["course"]["name"]))] = r
    grace = {sid for (sid, _), r in raw.items() if any((v or 0) > 0 for v in (r.get("grace") or {}).values())}
    rows = []
    for p in lv["rows"]:
        cells, units, failed, pending = [], 0.0, 0.0, False
        for c in courses:
            lc = next((x for i, x in enumerate(p["cells"]) if x and _norm(lv["courses"][i]["name"]) == c["key"]), None)
            if not lc:
                cells.append(None)
                continue
            units += lc["units"]
            ok = lc["state"] == "pass"
            r = raw.get((p["student_db_id"], c["key"])) or {}
            if not ok:
                pending = pending or lc["state"] == "pending"
                failed += lc["units"]
            code = ""
            if r and not r.get("eligible"):
                code = "م" + (" س" if r.get("coursework") is not None and not r.get("cw_ok") else "") + \
                    ("" if r.get("att_ok") else " غ" + {"repeat": " إعادة", "dismiss": " فصل"}.get(r.get("att_outcome"), ""))
            if kind == "final":
                v = lc.get("prior_total") if lc.get("prior") else r.get("final")
                cells.append({"v": [v if ok or v is not None else (code or None)], "fail": not ok, "state": lc["state"]})
            elif ok:
                cells.append(None)
            else:
                ex = (code if (kind == "first" and code) else r.get("first_exam")) if kind == "first" else (r.get("second_exam") if r.get("in_second") else (code or None))
                cells.append({"v": [r.get("coursework"), ex], "fail": True, "state": lc["state"]})
        label = (p.get("sem") or {}).get("label")
        pos = (E.fmt((p.get("sem") or {}).get("gpa")) or "") if not failed else ("غير مكتمل" if pending and label not in ("فصل", "إعادة") else (label or "دور ثانٍ"))
        rows.append({"student_db_id": p["student_db_id"], "name": p["name"], "reg_no": p["reg_no"], "cells": cells, "units": round(units, 2),
                     "pct": round(failed * 100 / units, 2) if failed and units else None, "position": pos, "pos_key": POS_KEY.get(pos, "pass"), "grace": p["student_db_id"] in grace,
                     "reason": (p.get("r1") or {}).get("reason") if pos == "فصل" else None})
    counts = {k: sum(1 for r in rows if r["pos_key"] == k) for k in ("pass", *POS_KEY.values())}
    return {"kind": kind, "title": title, "subs": subs, "courses": courses, "rows": rows, "rule": lv.get("r1_rule") or {}, "counts": counts}


@router.get("/rc/summaries/sheet")
async def summary_sheet(department_id: str, level: int, semester_id: str, kind: str = "first", fmt: str = "", pos: str = "", current_user: dict = Depends(get_current_user)):
    _view(current_user)
    db = get_db()
    d = await _summary_sheet(db, current_user, department_id, level, semester_id, kind)
    if pos:
        d["rows"] = [r for r in d["rows"] if r["pos_key"] in pos.split(",")]
    if fmt != "xlsx":
        return d
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L
    dep = await db.departments.find_one({"_id": ObjectId(department_id)}, {"name": 1, "faculty_id": 1}) if ObjectId.is_valid(department_id) else None
    fac = await db.faculties.find_one({"_id": ObjectId(dep["faculty_id"])}, {"name": 1}) if dep and ObjectId.is_valid(str(dep.get("faculty_id"))) else None
    sem = await db.semesters.find_one({"_id": ObjectId(semester_id)}, {"name": 1, "academic_year": 1}) if ObjectId.is_valid(semester_id) else None
    wb = Workbook()
    ws = wb.active
    ws.title, ws.sheet_view.rightToLeft = d["title"], True
    n, w = len(d["courses"]), len(d["subs"])
    last = 2 + n * w + 4
    thin = Side(style="thin", color="000000")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    mid = Alignment(horizontal="center", vertical="center", wrap_text=True)
    title = f"{d['title']} — {(sem or {}).get('name', '')} — المستوى {level} — للعام الجامعي {(sem or {}).get('academic_year', '')}"
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
    ws.cell(1, 1, f"جامعة الأحقاف        {title}        {(fac or {}).get('name', '').strip()} — {(dep or {}).get('name', '').strip()}").font = Font(bold=True, size=15)
    ws.cell(1, 1).alignment = mid
    ws.row_dimensions[1].height = 42
    head = ["م", "الاسم"]
    for c in (1, 2):
        ws.merge_cells(start_row=2, start_column=c, end_row=3, end_column=c)
        ws.cell(2, c, head[c - 1])
    for i, c in enumerate(d["courses"]):
        col = 3 + i * w
        if w > 1:
            ws.merge_cells(start_row=2, start_column=col, end_row=2, end_column=col + w - 1)
        ws.cell(2, col, f"{c['name']} ({E.fmt(c['units'])})")
        for k, sb in enumerate(d["subs"]):
            ws.cell(3, col + k, sb)
    tail = 3 + n * w
    total_units = E.fmt(round(sum(c["units"] for c in d["courses"]), 2))
    for j, (a, b) in enumerate(((f"الساعات ({total_units})", "ساعات الطالب"), ("نسبة الرسوب", "%"), ("موقف الطالب", ""), ("توصية مجلس الكلية لمجلس الجامعة", ""))):
        if b:
            ws.cell(2, tail + j, a)
            ws.cell(3, tail + j, b)
        else:
            ws.merge_cells(start_row=2, start_column=tail + j, end_row=3, end_column=tail + j)
            ws.cell(2, tail + j, a)
    fill = PatternFill("solid", fgColor=R1S_ORANGE)
    for ri, r in enumerate(d["rows"]):
        row = 4 + ri
        ws.cell(row, 1, ri + 1)
        ws.cell(row, 2, r["name"]).alignment = Alignment(horizontal="right", vertical="center")
        for i, c in enumerate(r["cells"]):
            if not c:
                continue
            for k, v in enumerate(c["v"]):
                x = ws.cell(row, 3 + i * w + k, "" if v is None else v)
                if c["fail"]:
                    x.fill = fill
        ws.cell(row, tail, r["units"])
        ws.cell(row, tail + 1, r["pct"] if r["pct"] is not None else "-")
        ws.cell(row, tail + 2, r["position"])
    for row in ws.iter_rows(min_row=2, max_row=3 + len(d["rows"]), min_col=1, max_col=last):
        for x in row:
            x.border = box
            x.font = Font(bold=True, size=11 if x.row > 3 else 10)
            if x.column != 2 or x.row < 4:
                x.alignment = mid
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 34
    for c in range(3, tail):
        ws.column_dimensions[L(c)].width = 9 if w > 1 else 14
    for c, w in ((tail, 9), (tail + 1, 10), (tail + 2, 11), (tail + 3, 44)):
        ws.column_dimensions[L(c)].width = w
    ws.row_dimensions[2].height = 34
    ws.freeze_panes = "C4"
    ws.print_title_rows = "1:3"
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 9, 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename=rc_summary_{kind}.xlsx"})

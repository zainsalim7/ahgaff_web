"""📊 الملخصات ومختبر الرأفة: حالات طلاب المستوى · ما ينقص كل مقرر · محاكاة درجات الرأفة ثم اعتمادها/التراجع عنها"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException

from .deps import get_current_user, get_db, has_permission, log_activity
from .results_center import _collect, _need, _view, rid
from services import rc_engine as E

router = APIRouter()
STATUS_AR = {"pass": "ناجح", "second": "دور ثانٍ", "exc": "تصفية", "failed": "راسب", "incomplete": "غير مكتمل", "repeat": "إعادة (غياب)", "dismiss": "فصل (غياب)"}
ORDER = ("dismiss", "repeat", "incomplete", "failed", "exc", "second", "pass")
FIELD_AR = {"coursework": "السعي", "first_exam": "الدور الأول", "second_exam": "الدور الثاني", "exceptional_exam": "التصفية"}


def _cstatus(r: dict) -> str:
    if r.get("att_outcome") in ("repeat", "dismiss") and not r.get("att_ok"):
        return r["att_outcome"]
    if r.get("result") == "ناجح":
        return "pass"
    if r.get("stage") == "failed":
        return "failed"
    if r.get("result") == "بانتظار الدور الثاني" or (r.get("in_second") and r.get("pass2") is None):
        return "second"
    if r.get("result") == "بانتظار الدور الاستثنائي":
        return "exc"
    return "incomplete"


def _sstatus(sts: list) -> str:
    return next((k for k in ORDER if k in sts), "incomplete") if sts else "incomplete"


def _marks(row: dict, extra: dict = None) -> dict:
    g = dict(row.get("grace") or {})
    for k, v in (extra or {}).items():
        g[k] = round((g.get(k) or 0) + v, 2)
    return {**{k: row.get(k) for k in E.FIELDS}, "grace": g}


async def _students(db, user, dep: str, level: int, sem: str) -> tuple:
    """طلاب القسم/المستوى (بلا الضيوف) ← لكل طالب مقرراته: الحالة · ما ينقصه · سياق إعادة الحساب"""
    _, sheets = await _collect(db, user, dep, level, sem)
    per: dict = {}
    from .results_center import dup_skips
    skips = dup_skips(sheets)
    for i, s in enumerate(sheets):
        cfg = s["settings"]
        for r in s["rows"]:
            if (i, r["student_db_id"]) in skips:
                continue
            if str(r.get("st_level") or "") != str(level) or (r.get("st_department_id") and r["st_department_id"] != dep):
                continue
            p = per.setdefault(r["student_db_id"], {"student_db_id": r["student_db_id"], "name": r["name"], "reg_no": r["reg_no"], "courses": []})
            nd = E.need(_marks(r), cfg, r)
            p["courses"].append({"course_id": s["course"]["id"], "name": s["course"]["name"], "status": _cstatus(r), "final": r.get("final"),
                                 "grace": r.get("grace") or {}, "att_pct": (r.get("att") or {}).get("pct_total"),
                                 "need": {"field": nd[0], "field_ar": FIELD_AR[nd[0]], "amount": nd[1]} if nd else None,
                                 "_ctx": (cfg, r)})
    for p in per.values():
        p["status"] = _sstatus([c["status"] for c in p["courses"]])
    return sheets, sorted(per.values(), key=lambda x: x["name"])


def _base(data: dict) -> tuple:
    try:
        return data.get("department_id") or "", data.get("semester_id") or "", int(data.get("level") or 0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="مستوى غير صالح")


def _public(p: dict) -> dict:
    return {**{k: v for k, v in p.items() if k != "courses"}, "status_ar": STATUS_AR[p["status"]],
            "courses": [{k: v for k, v in c.items() if k != "_ctx"} for c in p["courses"]],
            "total_need": round(sum(c["need"]["amount"] for c in p["courses"] if c["need"]), 2),
            "need_count": sum(1 for c in p["courses"] if c["need"]),
            "fixable": all(c["need"] for c in p["courses"] if c["status"] in ("failed", "second", "exc"))}


def _counts(rows: list) -> dict:
    return {k: sum(1 for r in rows if r["status"] == k) for k in STATUS_AR}


@router.get("/rc/summaries")
async def summaries(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    _view(current_user)
    _, rows = await _students(get_db(), current_user, department_id, level, semester_id)
    out = [_public(p) for p in rows]
    return {"rows": out, "counts": _counts(rows), "status_ar": STATUS_AR,
            "note": "الفصل الأكاديمي بسبب المعدل غير مفعّل بعد — بانتظار القاعدة الرسمية"}


def _simulate(rows: list, data: dict) -> list:
    statuses = set(data.get("statuses") or [])
    try:
        grace, max_courses = float(data.get("grace") or 0), int(data.get("max_courses") or 0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="قيمة غير صالحة")
    if grace <= 0 or max_courses <= 0:
        raise HTTPException(status_code=400, detail="حدد الدرجة المقترحة وأقصى عدد مقررات")
    only = data.get("only_changing", True)
    ov = data.get("overrides") or {}
    out = []
    for p in rows:
        if statuses and p["status"] not in statuses:
            continue
        cands = sorted([c for c in p["courses"] if c["need"]], key=lambda c: c["need"]["amount"])
        picks, skipped = [], []
        for c in cands:
            key = f'{p["student_db_id"]}|{c["course_id"]}'
            amt = ov.get(key, c["need"]["amount"])
            try:
                amt = round(float(amt), 2)
            except (TypeError, ValueError):
                amt = c["need"]["amount"]
            cfg_c, r_c = c["_ctx"]
            room = E.field_max(c["need"]["field"], cfg_c) - ((r_c.get(c["need"]["field"]) or 0) + (c["grace"].get(c["need"]["field"]) or 0))
            amt = min(amt, round(room, 2))
            if amt <= 0:
                skipped.append({"name": c["name"], "reason": "مستبعد يدوياً"})
            elif c["need"]["amount"] > grace and key not in ov:
                skipped.append({"name": c["name"], "reason": f'ينقصه {E.fmt(c["need"]["amount"])} والحد {E.fmt(grace)}'})
            elif len(picks) >= max_courses:
                skipped.append({"name": c["name"], "reason": f"تجاوز أقصى عدد مقررات ({max_courses})"})
            else:
                picks.append((c, amt))
        after = {c["course_id"]: c["status"] for c in p["courses"]}
        items = []
        for c, amt in picks:
            cfg, r = c["_ctx"]
            nr = E.compute(_marks(r, {c["need"]["field"]: amt}), cfg, r.get("att") or {}, r.get("decisions") or {})
            after[c["course_id"]] = _cstatus(nr)
            items.append({"course_id": c["course_id"], "name": c["name"], "field": c["need"]["field"], "field_ar": c["need"]["field_ar"],
                          "suggested": c["need"]["amount"], "amount": amt, "passes": nr.get("result") == "ناجح", "final_after": nr.get("final")})
        new = _sstatus(list(after.values()))
        changed = new != p["status"]
        if only and not changed:
            for it in items:
                skipped.append({"name": it["name"], "reason": "لا يغيّر حالة الطالب"})
            items = []
            new = p["status"]
        if not items and not skipped and not cands:
            skipped = [{"name": "—", "reason": "لا يوجد مقرر تعالجه الدرجات" if p["status"] in ("dismiss", "repeat") else "لا يحتاج"}]
        out.append({"student_db_id": p["student_db_id"], "name": p["name"], "reg_no": p["reg_no"], "before": p["status"], "after": new,
                    "before_ar": STATUS_AR[p["status"]], "after_ar": STATUS_AR[new], "changed": bool(items) and changed, "items": items, "skipped": skipped,
                    "used": round(sum(i["amount"] for i in items), 2)})
    return out


@router.post("/rc/summaries/simulate")
async def simulate(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """معاينة فقط — لا تغيّر أي درجة"""
    _view(current_user)
    dep, sem, level = _base(data)
    _, rows = await _students(get_db(), current_user, dep, level, sem)
    sim = _simulate(rows, data)
    before = _counts(rows)
    after = dict(before)
    for x in sim:
        if x["changed"]:
            after[x["before"]] -= 1
            after[x["after"]] += 1
    return {"rows": sim, "before": before, "after": after, "status_ar": STATUS_AR,
            "beneficiaries": sum(1 for x in sim if x["changed"]), "marks_used": round(sum(x["used"] for x in sim), 2)}


async def _locked(db, dep, level, sem) -> bool:
    return bool(await db.rc_level_locks.find_one({"_id": f"{dep}|{level}|{sem}", "locked": True}))


@router.post("/rc/summaries/grace")
async def apply_grace(data: dict = Body(...), current_user: dict = Depends(get_current_user)):
    """اعتماد درجات الرأفة: تُضاف في خانة مستقلة (grace) ولا تمس الدرجة الأصلية — قابلة للتراجع"""
    _need(current_user, "rc_grace", "اعتماد درجات الرأفة")
    db = get_db()
    dep, sem, level = _base(data)
    if await _locked(db, dep, level, sem):
        raise HTTPException(status_code=400, detail="كشوف المستوى مقفلة نهائياً — فك الإقفال أولاً")
    _, rows = await _students(db, current_user, dep, level, sem)
    sim = [x for x in _simulate(rows, data) if x["changed"]]
    if not sim:
        raise HTTPException(status_code=400, detail="لا يوجد مستفيد في هذه المحاكاة")
    bid, now = uuid.uuid4().hex, datetime.now(timezone.utc)
    items = []
    for x in sim:
        for it in x["items"]:
            await db.rc_marks.update_one({"course_id": rid(it["course_id"]), "student_db_id": x["student_db_id"]},
                                         {"$inc": {f"grace.{it['field']}": it["amount"]}, "$setOnInsert": {"course_id": rid(it["course_id"]), "student_db_id": x["student_db_id"]}}, upsert=True)
            items.append({"course_id": it["course_id"], "course_name": it["name"], "student_db_id": x["student_db_id"], "student_name": x["name"],
                          "field": it["field"], "amount": it["amount"], "before": x["before"], "after": x["after"]})
    await db.rc_grace.insert_one({"_id": bid, "department_id": dep, "level": level, "semester_id": sem, "items": items, "note": (data.get("note") or "").strip(),
                                  "params": {k: data.get(k) for k in ("statuses", "grace", "max_courses", "only_changing")},
                                  "by_id": current_user.get("id"), "by_name": current_user.get("full_name") or current_user.get("username", ""), "created_at": now, "undone": False})
    await log_activity(current_user, "rc_grace_apply", "rc_grace", bid, f"م{level}", {"students": len(sim), "items": len(items)})
    return {"id": bid, "students": len(sim), "items": len(items),
            "message": f"اعتُمدت درجات الرأفة لـ {len(sim)} طالب ({len(items)} مقرر) — أعد «نشر للطلاب» ليظهر التغيير"}


@router.get("/rc/summaries/grace")
async def grace_batches(department_id: str, level: int, semester_id: str, current_user: dict = Depends(get_current_user)):
    _view(current_user)
    out = []
    async for b in get_db().rc_grace.find({"department_id": department_id, "level": level, "semester_id": semester_id}).sort("created_at", -1):
        out.append({"id": b["_id"], "note": b.get("note", ""), "by_name": b.get("by_name", ""), "undone": b.get("undone", False), "items": b.get("items", []),
                    "students": len({i["student_db_id"] for i in b.get("items", [])}), "params": b.get("params") or {},
                    "created_at": b["created_at"].isoformat() if isinstance(b.get("created_at"), datetime) else b.get("created_at")})
    return {"items": out}


@router.post("/rc/summaries/grace/{batch_id}/undo")
async def undo_grace(batch_id: str, current_user: dict = Depends(get_current_user)):
    _need(current_user, "rc_grace", "التراجع عن درجات الرأفة")
    db = get_db()
    b = await db.rc_grace.find_one({"_id": batch_id})
    if not b or b.get("undone"):
        raise HTTPException(status_code=404, detail="العملية غير موجودة أو مُتراجع عنها")
    if await _locked(db, b["department_id"], b["level"], b["semester_id"]):
        raise HTTPException(status_code=400, detail="كشوف المستوى مقفلة نهائياً — فك الإقفال أولاً")
    for it in b["items"]:
        await db.rc_marks.update_one({"course_id": rid(it["course_id"]), "student_db_id": it["student_db_id"]}, {"$inc": {f"grace.{it['field']}": -it["amount"]}})
    await db.rc_grace.update_one({"_id": batch_id}, {"$set": {"undone": True, "undone_at": datetime.now(timezone.utc),
                                                              "undone_by_name": current_user.get("full_name") or current_user.get("username", "")}})
    await log_activity(current_user, "rc_grace_undo", "rc_grace", batch_id, f"م{b['level']}")
    return {"message": "تم التراجع عن درجات الرأفة — أعد «نشر للطلاب» ليظهر التغيير"}

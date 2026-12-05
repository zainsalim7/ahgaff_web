"""🗓️ برنامج التصوير: حصص تصوير أسبوعية/مفردة ضمن فترات حرة لعقد إنتاج مرئي (وافق عليه المدرس) — تُنشأ منها مواعيد تصوير عادية.
تنظيمي فقط: لا يمسّ برنامج المحاضرات ولا التحضير ولا الغياب ولا النصاب. يمنع التعارض مع محاضرات المدرس ومع الأستوديو ومع تصوير آخر للمدرس."""
import uuid
from datetime import date as Date, timedelta
from typing import List, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .deps import get_current_user, get_db, has_permission, log_activity
from .video_production import (TZ, UserRole, _end, _flow, _hhmm, _hist, _in_scope, _mins, _my_tids, _next_ref, _now, _oid, _settings,
                               _sess_out, _teacher_user_ids, _visible_tids, notify_users)

router = APIRouter(prefix="/video-production", tags=["الإنتاج المرئي - برنامج التصوير"])
PERM = "vp_manage_plan"
PLAN_OK = ("teacher_accepted", "issued")
OPEN = ("requested", "confirmed")
DAYS = ["الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
MAX_OCC = 400


def _can(u) -> bool:
    return u.get("role") == UserRole.ADMIN or has_permission(u, PERM)


def _guard(u):
    if not _can(u):
        raise HTTPException(status_code=403, detail="ليس لديك صلاحية «إدارة برنامج التصوير»")


async def _plan_contract(db, cid: str, u) -> dict:
    _guard(u)
    c = await db.vp_contracts.find_one({"_id": _oid(cid)})
    if not c:
        raise HTTPException(status_code=404, detail="العقد غير موجود")
    if not _in_scope(u, c):
        raise HTTPException(status_code=403, detail="العقد خارج نطاقك")
    return c


class Slot(BaseModel):
    id: str = ""
    weekday: int = 0
    start: str
    minutes: int = 60
    studio_id: str


class Single(BaseModel):
    id: str = ""
    date: str
    start: str
    minutes: int = 60
    studio_id: str


class Period(BaseModel):
    id: str = ""
    name: str = ""
    date_from: str
    date_to: str
    slots: List[Slot] = []
    singles: List[Single] = []
    skip: List[str] = []


class PlanIn(BaseModel):
    periods: List[Period] = []
    template: List[Slot] = []  # الحصص الأسبوعية الثابتة (شبكة الأسبوع) — تُولَّد منها الفترات


def _d(s: str, label: str) -> Date:
    try:
        return Date.fromisoformat(s)
    except Exception:
        raise HTTPException(status_code=400, detail=f"{label}: تاريخ غير صالح")


def _expand(plan: PlanIn, st: dict) -> List[dict]:
    """قائمة المواعيد (تاريخ، بداية، نهاية، أستوديو) من الفترات — دون العطل أو أي قيد آخر"""
    studios = {s["id"] for s in st["studios"]}
    out = []
    for p in plan.periods:
        p.id = p.id or uuid.uuid4().hex[:10]
        a, b = _d(p.date_from, "بداية الفترة"), _d(p.date_to, "نهاية الفترة")
        if b < a:
            raise HTTPException(status_code=400, detail="نهاية الفترة قبل بدايتها")
        if (b - a).days > 370:
            raise HTTPException(status_code=400, detail="الفترة الواحدة لا تتجاوز سنة")
        items = []
        for s in p.slots:
            s.id = s.id or uuid.uuid4().hex[:10]
            if not 0 <= s.weekday <= 6:
                raise HTTPException(status_code=400, detail="اليوم غير صالح")
            first = a + timedelta(days=(s.weekday - a.weekday()) % 7)
            items += [(first + timedelta(days=7 * k), s, s.id) for k in range(((b - first).days // 7) + 1) if first <= b]
        for s in p.singles:
            s.id = s.id or uuid.uuid4().hex[:10]
            items.append((_d(s.date, "الموعد المفرد"), s, s.id))
        for day, s, sid in items:
            if s.studio_id not in studios:
                raise HTTPException(status_code=400, detail="اختر أستوديو صحيحاً لكل حصة")
            if not 1 <= s.minutes <= st["max_part_minutes"]:
                raise HTTPException(status_code=400, detail=f"مدة الحصة بين 1 و{st['max_part_minutes']} دقيقة (حد الجزء في الإعدادات)")
            start = _hhmm(_mins(s.start))
            key = f"{day.isoformat()} {start}"
            out.append({"date": day.isoformat(), "start": start, "end": _end(start, s.minutes), "minutes": s.minutes, "studio_id": s.studio_id,
                        "period_id": p.id, "slot_id": sid, "key": key, "skipped": key in p.skip})
    out.sort(key=lambda x: (x["date"], x["start"], x["skipped"]))
    seen, same, res = set(), set(), []
    for o in out:
        k = (o["date"], o["start"], o["end"], o["studio_id"])
        if k in same and not o["skipped"]:
            continue  # نفس الموعد من توليدين متداخلين — يُحتسب مرة واحدة
        if (o["date"], o["start"]) in seen and not o["skipped"]:
            o["dup"] = True
        if not o["skipped"]:
            seen.add((o["date"], o["start"]))
            same.add(k)
        res.append(o)
    return res


async def _teacher_ids(db, tid: str) -> List[str]:
    ids = {tid}
    async for x in db.users.find({"teacher_record_id": tid}, {"_id": 1}):
        ids.add(str(x["_id"]))
    if ObjectId.is_valid(tid):
        d = await db.users.find_one({"_id": ObjectId(tid)}, {"teacher_record_id": 1})
        if d and d.get("teacher_record_id"):
            ids.add(str(d["teacher_record_id"]))
    return list(ids)


async def _lectures_by_date(db, tid: str, dates: List[str]) -> dict:
    """محاضرات المدرس (قراءة فقط) في التواريخ المطلوبة"""
    ids = await _teacher_ids(db, tid)
    cids = [str(c["_id"]) async for c in db.courses.find({"teacher_id": {"$in": ids}}, {"_id": 1})]
    names = {str(c["_id"]): c.get("name", "") async for c in db.courses.find({"_id": {"$in": [ObjectId(x) for x in cids]}}, {"name": 1})}
    q = {"date": {"$in": dates}, "status": {"$ne": "cancelled"},
         "$or": [{"course_id": {"$in": cids}}, {"teacher_id": {"$in": ids}, "swap_id": {"$exists": True, "$ne": None}},
                 {"teacher_id": {"$in": ids}, "group": {"$exists": True, "$nin": [None, ""]}}]}
    out = {}
    async for l in db.lectures.find(q, {"date": 1, "start_time": 1, "end_time": 1, "course_id": 1}):
        out.setdefault(l["date"], []).append((l.get("start_time") or "", l.get("end_time") or "", names.get(l.get("course_id"), "محاضرة")))
    return out


async def _check(db, c: dict, occ: List[dict], keep_ids: List[ObjectId]) -> List[dict]:
    """يملأ conflict لكل موعد: محاضرة للمدرس / أستوديو محجوز / تصوير آخر للمدرس.
    الموعد المطابق لموعد من البرنامج نفسه بدأت مراحله (تم التصوير…) يُعدّ «منفَّذاً» — لا يتعارض مع نفسه ولا يُنشأ ثانية"""
    today = _now().date().isoformat()
    fixed = await db.vp_sessions.find({"contract_id": str(c["_id"]), "source": "plan", "status": {"$nin": [*OPEN, "rejected", "cancelled"]}},
                                      {"date": 1, "start": 1, "end": 1, "studio_id": 1}).to_list(2000)
    for o in occ:
        if not o["skipped"] and any(_same(x, o) for x in fixed):
            o["past"], o["done"] = True, True
    live = [o for o in occ if not o["skipped"] and o["date"] >= today]
    lec = await _lectures_by_date(db, c["teacher_id"], list({o["date"] for o in live}))
    busy = list((await _flow(db)).busy)
    st = {s["id"]: s["name"] for s in (await _settings(db))["studios"]}
    for o in occ:
        o["studio_name"] = st.get(o["studio_id"], "")
        o["weekday_ar"] = DAYS[Date.fromisoformat(o["date"]).weekday()]
        if o["skipped"]:
            o["conflict"] = ""
            continue
        if o["date"] < today or o.get("done"):
            o["conflict"], o["past"] = "", True
            continue
        hit = next((x for x in lec.get(o["date"], []) if x[0] < o["end"] and x[1] > o["start"]), None)
        if o.get("dup"):
            o["conflict"] = "موعد مكرر في نفس الوقت"
        elif hit:
            o["conflict"] = f"تعارض مع محاضرة المدرس «{hit[2]}» {hit[0]}–{hit[1]}"
        else:
            base = {"date": o["date"], "status": {"$in": busy}, "start": {"$lt": o["end"]}, "end": {"$gt": o["start"]}, "_id": {"$nin": keep_ids}}
            s2 = await db.vp_sessions.find_one({**base, "studio_id": o["studio_id"]}, {"teacher_name": 1})
            t2 = await db.vp_sessions.find_one({**base, "teacher_id": c["teacher_id"]}, {"_id": 1})
            o["conflict"] = "الأستوديو محجوز في هذا الوقت" if s2 else "للمدرس تصوير آخر في هذا الوقت" if t2 else ""
    return occ


async def _existing(db, cid: str) -> List[dict]:
    today = _now().date().isoformat()
    return await db.vp_sessions.find({"contract_id": cid, "source": "plan", "status": {"$in": list(OPEN)}, "date": {"$gte": today}}).to_list(2000)


def _same(s: dict, o: dict) -> bool:
    return (s["date"], s["start"], s["end"], s.get("studio_id")) == (o["date"], o["start"], o["end"], o["studio_id"])


@router.get("/plan/contracts")
async def plan_contracts(q: str = "", u: dict = Depends(get_current_user)):
    """عقود يمكن وضع برنامجها (وافق المدرس) — بلا أي مبالغ"""
    _guard(u)
    db = get_db()
    from .video_production import _scope_q
    query = {**_scope_q(u), "status": {"$in": [*PLAN_OK, "completed"]}}
    items = []
    async for c in db.vp_contracts.find(query, {"ref_no": 1, "teacher_id": 1, "teacher_name": 1, "course_name": 1, "department_name": 1, "status": 1, "plan": 1}).sort("updated_at", -1):
        if q.strip() and q.strip() not in f"{c.get('teacher_name', '')} {c.get('course_name', '')} {c.get('ref_no', '')}":
            continue
        items.append({"id": str(c["_id"]), "ref_no": c.get("ref_no"), "teacher_id": c.get("teacher_id"), "teacher_name": c.get("teacher_name"), "course_name": c.get("course_name"),
                      "department_name": c.get("department_name", ""), "status": c["status"], "can_plan": c["status"] in PLAN_OK,
                      "periods": len((c.get("plan") or {}).get("periods") or [])})
    return {"items": items}


@router.get("/contracts/{cid}/plan")
async def get_plan(cid: str, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _plan_contract(db, cid, u)
    fl = await _flow(db)
    sess = [_sess_out(s, fl) for s in await db.vp_sessions.find({"contract_id": cid, "source": "plan"}).sort([("date", 1), ("start", 1)]).to_list(2000)]
    return {"contract": {"id": cid, "ref_no": c.get("ref_no"), "teacher_id": c.get("teacher_id"), "teacher_name": c.get("teacher_name"), "course_name": c.get("course_name"), "status": c["status"],
                         "lecture_titles": c.get("lecture_titles") or []},
            "plan": c.get("plan") or {"periods": []}, "sessions": sess, "can_plan": c["status"] in PLAN_OK}


@router.post("/contracts/{cid}/plan/preview")
async def preview_plan(cid: str, body: PlanIn, u: dict = Depends(get_current_user)):
    db = get_db()
    c = await _plan_contract(db, cid, u)
    occ = _expand(body, await _settings(db))
    if len(occ) > MAX_OCC:
        raise HTTPException(status_code=400, detail=f"عدد المواعيد كبير ({len(occ)}) — الحد {MAX_OCC}")
    ex = await _existing(db, cid)
    occ = await _check(db, c, occ, [s["_id"] for s in ex])
    live = [o for o in occ if not o["skipped"] and not o.get("past")]
    return {"items": occ, "summary": {"total": len(live), "conflicts": sum(1 for o in live if o["conflict"]), "done": sum(1 for o in occ if o.get("done")), "skipped": sum(1 for o in occ if o["skipped"]),
                                      "keep": sum(1 for o in live if any(_same(s, o) for s in ex)), "remove": sum(1 for s in ex if not any(_same(s, o) for o in live))}}


def _next_numbers(used: set, n: int) -> List[int]:
    out, k = [], 1
    while len(out) < n:
        if k not in used:
            out.append(k)
        k += 1
    return out


@router.put("/contracts/{cid}/plan")
async def save_plan(cid: str, body: PlanIn, u: dict = Depends(get_current_user)):
    """حفظ البرنامج: تُنشأ المواعيد القادمة الجديدة، وتبقى المطابقة كما هي (بتفاصيلها)، ويُلغى ما حُذف — المنفذ والماضي لا يُمسّ"""
    db = get_db()
    c = await _plan_contract(db, cid, u)
    if c["status"] not in PLAN_OK:
        raise HTTPException(status_code=400, detail="برنامج التصوير بعد موافقة المدرس على العقد فقط")
    st = await _settings(db)
    occ = _expand(body, st)
    if len(occ) > MAX_OCC:
        raise HTTPException(status_code=400, detail=f"عدد المواعيد كبير ({len(occ)}) — الحد {MAX_OCC}")
    ex = await _existing(db, cid)
    occ = await _check(db, c, occ, [s["_id"] for s in ex])
    live = [o for o in occ if not o["skipped"] and not o.get("past")]
    bad = [o for o in live if o["conflict"]]
    if bad:
        raise HTTPException(status_code=400, detail=f"{len(bad)} موعد متعارض — عدّل الوقت/الأستوديو أو استبعده (أولها {bad[0]['date']} {bad[0]['start']}: {bad[0]['conflict']})")
    keep = [s for s in ex if any(_same(s, o) for o in live)]
    drop = [s for s in ex if s not in keep]
    new = [o for o in live if not any(_same(s, o) for s in keep)]
    now = _now().isoformat()
    for s in drop:
        await db.vp_sessions.update_one({"_id": s["_id"]}, {"$set": {"status": "cancelled", "updated_at": now}, "$push": {"history": _hist("إلغاء بتعديل برنامج التصوير", u)}})
    used = {s["lecture_no"] async for s in db.vp_sessions.find({"contract_id": cid, "status": {"$nin": ["rejected", "cancelled"]}}, {"lecture_no": 1})}
    titles = c.get("lecture_titles") or []
    for o, n in zip(new, _next_numbers(used, len(new))):
        d = {"contract_id": cid, "lecture_no": n, "lecture_title": titles[n - 1] if n <= len(titles) else "", "title_auto": True, "topic": "", "parts_count": 1, "part_no": 1,
             "est_minutes": o["minutes"], "summary": "", "attachment_note": "", "teacher_notes": "", "studio_id": o["studio_id"], "date": o["date"], "start": o["start"],
             "end": o["end"], "ref_no": await _next_ref(db, "VS", 5), "teacher_id": c["teacher_id"], "teacher_name": c["teacher_name"], "course_name": c["course_name"],
             "faculty_id": c.get("faculty_id", ""), "department_id": c.get("department_id", ""), "department_name": c.get("department_name", ""), "status": "confirmed",
             "materials_delivered": False, "materials_note": "", "photographer_notes": "", "links": {}, "stalled": None, "source": "plan",
             "plan_period_id": o["period_id"], "plan_slot_id": o["slot_id"], "teacher_ready": False, "details_done": False, "created_at": now, "updated_at": now,
             "history": [_hist("موعد من برنامج التصوير", u)]}
        await db.vp_sessions.insert_one(d)
    await db.vp_contracts.update_one({"_id": c["_id"]}, {"$set": {"plan": {**body.dict(), "updated_at": now, "updated_by": u.get("full_name") or u.get("username", "")}},
                                                         "$push": {"history": _hist(f"برنامج التصوير: +{len(new)} موعد، إلغاء {len(drop)}، بقاء {len(keep)}", u)}})
    if new or drop:
        msg = f"{'تم إعداد' if not keep and not drop else 'تم تحديث'} برنامج تصوير لك — {c['course_name']}: {len(new)} موعد جديد" + (f"، وإلغاء {len(drop)}" if drop else "")
        await notify_users(db, await _teacher_user_ids(db, c["teacher_id"]), "🎬 برنامج التصوير", msg, "video_production",
                           {"type": "video_plan", "id": cid, "route": "/video-production"})
    await log_activity(u, "vp_plan_save", "vp_contracts", cid, f"+{len(new)} / -{len(drop)}")
    return {"ok": True, "created": len(new), "cancelled": len(drop), "kept": len(keep), "message": f"تم حفظ البرنامج — {len(new)} موعد جديد، {len(drop)} أُلغي، {len(keep)} باقٍ"}


# ---------------- التفاصيل: المدرس يملأ متى شاء حتى يؤشّر الأستوديو «مكتملة» ----------------
class DetailsIn(BaseModel):
    lecture_no: Optional[int] = None
    lecture_title: Optional[str] = None
    teacher_notes: Optional[str] = None
    done: Optional[bool] = None


async def _apply_details(db, s: dict, body: DetailsIn, u, who: str) -> dict:
    sets = {}
    if body.lecture_no is not None and body.lecture_no != s["lecture_no"]:
        if not 1 <= body.lecture_no <= 500:
            raise HTTPException(status_code=400, detail="رقم المحاضرة غير صالح")
        if await db.vp_sessions.find_one({"contract_id": s["contract_id"], "lecture_no": body.lecture_no, "part_no": s.get("part_no", 1),
                                          "status": {"$nin": ["rejected", "cancelled"]}, "_id": {"$ne": s["_id"]}}):
            raise HTTPException(status_code=400, detail=f"المحاضرة {body.lecture_no} مسجلة في موعد آخر")
        sets["lecture_no"] = body.lecture_no
    if body.lecture_title is not None:
        sets.update(lecture_title=body.lecture_title.strip()[:200], title_auto=False)
    if body.teacher_notes is not None:
        sets["teacher_notes"] = body.teacher_notes.strip()[:1000]
    if not sets and body.done is None:
        return {"ok": True}
    if body.done is not None:
        sets["details_done"] = body.done
    sets["updated_at"] = _now().isoformat()
    label = "تأشير: البيانات مكتملة" if body.done else "إلغاء تأشير اكتمال البيانات" if body.done is False else f"تحديث تفاصيل المحاضرة ({who})"
    await db.vp_sessions.update_one({"_id": s["_id"]}, {"$set": sets, "$push": {"history": _hist(label, u)}})
    return {"ok": True}


@router.put("/sessions/{sid}/details")
async def staff_details(sid: str, body: DetailsIn, u: dict = Depends(get_current_user)):
    from .video_production import Permission, _need, _session
    _need(u, Permission.VP_STUDIO)
    db = get_db()
    return await _apply_details(db, await _session(db, sid, u), body, u, "الأستوديو")


async def _my_session(db, sid: str, u) -> dict:
    s = await db.vp_sessions.find_one({"_id": _oid(sid), "teacher_id": {"$in": await _visible_tids(db, u)}})
    if not s:
        raise HTTPException(status_code=404, detail="الموعد غير موجود")
    return s


@router.put("/my/sessions/{sid}/details")
async def my_details(sid: str, body: DetailsIn, u: dict = Depends(get_current_user)):
    """قبل التصوير أو بعده — ما لم يؤشّر الأستوديو «البيانات مكتملة»"""
    db = get_db()
    s = await _my_session(db, sid, u)
    if s.get("details_done"):
        raise HTTPException(status_code=400, detail="أكمل الأستوديو بيانات هذا الموعد — للتصحيح أرسل ملاحظة للأستوديو")
    if s["status"] in ("rejected", "cancelled"):
        raise HTTPException(status_code=400, detail="الموعد ملغى")
    return await _apply_details(db, s, DetailsIn(lecture_no=body.lecture_no, lecture_title=body.lecture_title, teacher_notes=body.teacher_notes), u, "المدرس")


@router.post("/my/sessions/{sid}/ready")
async def my_ready(sid: str, u: dict = Depends(get_current_user)):
    """اختياري: «جاهز» — إشارة للأستوديو فقط"""
    db = get_db()
    s = await _my_session(db, sid, u)
    if s["status"] not in OPEN:
        raise HTTPException(status_code=400, detail="الموعد ليس قادماً")
    ready = not s.get("teacher_ready")
    await db.vp_sessions.update_one({"_id": s["_id"]}, {"$set": {"teacher_ready": ready, "updated_at": _now().isoformat()},
                                                        "$push": {"history": _hist("أكّد المدرس حضوره" if ready else "ألغى المدرس تأكيد الحضور", u)}})
    return {"ok": True, "teacher_ready": ready}


class TitlesIn(BaseModel):
    titles: List[str] = []


@router.put("/my/contracts/{cid}/lecture-titles")
async def my_titles(cid: str, body: TitlesIn, u: dict = Depends(get_current_user)):
    """قائمة عناوين المحاضرات مرة واحدة — تُطبَّق تلقائياً على المواعيد التي لم يُكتب عنوانها يدوياً ولم تُؤشَّر مكتملة"""
    db = get_db()
    c = await db.vp_contracts.find_one({"_id": _oid(cid), "teacher_id": {"$in": await _my_tids(db, u)}})
    if not c:
        raise HTTPException(status_code=404, detail="العقد غير موجود")
    titles = [" ".join(t.split())[:200] for t in body.titles][:500]
    while titles and not titles[-1]:
        titles.pop()
    await db.vp_contracts.update_one({"_id": c["_id"]}, {"$set": {"lecture_titles": titles}})
    n = 0
    async for s in db.vp_sessions.find({"contract_id": cid, "source": "plan", "title_auto": True, "details_done": {"$ne": True}, "status": {"$nin": ["rejected", "cancelled"]}}):
        t = titles[s["lecture_no"] - 1] if s["lecture_no"] <= len(titles) else ""
        if t != s.get("lecture_title"):
            await db.vp_sessions.update_one({"_id": s["_id"]}, {"$set": {"lecture_title": t}})
            n += 1
    return {"ok": True, "count": len(titles), "applied": n}


@router.get("/my/agenda")
async def my_agenda(date: str = "", u: dict = Depends(get_current_user)):
    """مواعيد التصوير ليوم واحد — لبطاقة «🎬 تصوير مرئي» في الجدول اليومي للمدرس (بجانب محاضراته، دون المساس بها)"""
    db = get_db()
    day = date or _now().astimezone(TZ).date().isoformat()
    st = {s["id"]: s["name"] for s in (await _settings(db))["studios"]}
    fl = await _flow(db)
    items = []
    for s in await db.vp_sessions.find({"teacher_id": {"$in": await _visible_tids(db, u)}, "date": day, "status": {"$nin": ["rejected", "cancelled"]}}).sort("start", 1).to_list(50):
        o = _sess_out(s, fl)
        items.append({"kind": "video_filming", "id": o["id"], "ref_no": o["ref_no"], "date": o["date"], "start": o["start"], "end": o["end"], "studio_name": st.get(o.get("studio_id"), ""),
                      "course_name": o.get("course_name", ""), "lecture_no": o["lecture_no"], "lecture_title": o.get("lecture_title", ""), "status": o["status"],
                      "status_ar": o["status_ar"], "teacher_ready": bool(o.get("teacher_ready")), "details_done": bool(o.get("details_done")), "from_plan": o.get("source") == "plan"})
    return {"date": day, "items": items}


@router.get("/my/agenda/days")
async def my_agenda_days(date_from: str = Query(..., alias="from"), date_to: str = Query(..., alias="to"), u: dict = Depends(get_current_user)):
    """الأيام التي فيها تصوير ضمن فترة — لشارة 🎬 فوق اليوم في شريط الأيام (بجانب شارة المحاضرات)"""
    try:
        a, b = Date.fromisoformat(date_from), Date.fromisoformat(date_to)
    except ValueError:
        raise HTTPException(status_code=400, detail="صيغة التاريخ YYYY-MM-DD")
    if b < a or (b - a).days > 62:
        raise HTTPException(status_code=400, detail="الفترة لا تتجاوز 62 يوماً")
    db = get_db()
    days: dict = {}
    q = {"teacher_id": {"$in": await _visible_tids(db, u)}, "date": {"$gte": a.isoformat(), "$lte": b.isoformat()}, "status": {"$nin": ["rejected", "cancelled"]}}
    async for s in db.vp_sessions.find(q, {"date": 1, "start": 1, "end": 1}).sort([("date", 1), ("start", 1)]):
        d = days.setdefault(s["date"], {"count": 0, "times": []})
        d["count"] += 1
        d["times"].append(f"{s['start']}–{s.get('end', '')}")
    return {"from": a.isoformat(), "to": b.isoformat(), "days": days}


# ---------------- إعدادات البرنامج + التذكير الواحد بعد التصوير ----------------
async def plan_settings(db) -> dict:
    d = await db.vp_plan_settings.find_one({"_id": "main"}) or {}
    return {"title_reminder": bool(d.get("title_reminder", False))}


@router.get("/plan/settings")
async def get_plan_settings(u: dict = Depends(get_current_user)):
    """إعداد التذكير + الأستوديوهات ومراحل المسيرة (بلا أي مبالغ) لصفحة البرنامج"""
    _guard(u)
    db = get_db()
    st = await _settings(db)
    return {**await plan_settings(db), "studios": st["studios"], "max_part_minutes": st["max_part_minutes"], "pipeline_steps": st.get("pipeline_steps", [])}


class PlanSettingsIn(BaseModel):
    title_reminder: bool = False


@router.put("/plan/settings")
async def put_plan_settings(body: PlanSettingsIn, u: dict = Depends(get_current_user)):
    _guard(u)
    await get_db().vp_plan_settings.update_one({"_id": "main"}, {"$set": {"title_reminder": body.title_reminder}}, upsert=True)
    return {"ok": True, **body.dict()}


async def after_filming(db, s: dict):
    """إشعار واحد للمدرس إن بقي عنوان المحاضرة فارغاً بعد التصوير (إن كان مفعّلاً)"""
    if s.get("lecture_title") or s.get("details_done") or s.get("title_reminded") or not (await plan_settings(db))["title_reminder"]:
        return
    await db.vp_sessions.update_one({"_id": s["_id"]}, {"$set": {"title_reminded": True}})
    await notify_users(db, await _teacher_user_ids(db, s["teacher_id"]), "🎬 تفاصيل المحاضرة", f"أكمل عنوان محاضرة تصوير {s['date']} ({s['course_name']}) إن رغبت",
                       "video_production", {"type": "video_session", "id": str(s["_id"]), "route": "/video-production"})


async def notify_cancel(db, s: dict, u):
    """اعتذار المدرس عن موعد من البرنامج ← إلغاء فوري + إشعار للمسؤولين"""
    if s.get("source") != "plan":
        return
    from .video_production import _notify_admin
    c = await db.vp_contracts.find_one({"_id": _oid(s["contract_id"])})
    if c:
        await _notify_admin(db, c, "🎬 اعتذار عن موعد تصوير", f"{s['teacher_name']} اعتذر عن موعد {s['date']} {s['start']} ({s['course_name']})")


@router.get("/plan/week")
async def plan_week(start: str, studio_id: str = "", u: dict = Depends(get_current_user)):
    """🗓️ روزنامة الأسبوع: كل مواعيد التصوير لكل المدرسين (7 أيام من start) — بلا مبالغ"""
    _guard(u)
    db = get_db()
    a = _d(start, "بداية الأسبوع")
    from .video_production import _scope_q, my_studios
    q = {**_scope_q(u), "date": {"$gte": a.isoformat(), "$lte": (a + timedelta(days=6)).isoformat()}, "status": {"$ne": "rejected"}}
    ids = await my_studios(db, u)
    if ids is not None:
        q["studio_id"] = {"$in": [*ids, "", None]}
    if studio_id:
        q["studio_id"] = studio_id if ids is None or studio_id in ids else "__none__"
    fl = await _flow(db)
    keys = ("id", "date", "start", "end", "teacher_id", "teacher_name", "course_name", "studio_id", "status", "status_ar", "contract_id", "source",
            "plan_period_id", "plan_slot_id", "lecture_no", "lecture_title", "ref_no", "reshoot_of_ref", "teacher_ready")
    items = []
    async for x in db.vp_sessions.find(q).sort([("date", 1), ("start", 1)]):
        o = _sess_out(x, fl)
        items.append({k: o.get(k) for k in keys} | {"by_teacher_cancel": x["status"] == "cancelled" and any((h.get("action") or "") == "إلغاء من المعلم" for h in x.get("history", []))})
    return {"start": a.isoformat(), "items": items}


@router.get("/contracts/{cid}/plan/lectures")
async def plan_lectures(cid: str, start: str, u: dict = Depends(get_current_user)):
    """محاضرات المدرس في الأسبوع (من نظام الحضور، للعرض فقط)"""
    db = get_db()
    c = await _plan_contract(db, cid, u)
    a = _d(start, "بداية الأسبوع")
    days = [(a + timedelta(days=k)).isoformat() for k in range(7)]
    lec = await _lectures_by_date(db, c["teacher_id"], days)
    return {"days": {d: [{"start": x[0], "end": x[1], "name": x[2]} for x in sorted(lec.get(d, []))] for d in days}}

"""📥 رفع البرنامج الأسبوعي (ورقة لكل شعبة: أيام × فترات، كل خانة: مقرر/مدرس/قاعة) → معاينة → حل المشكلات → اعتماد → تراجع.
أداة مستقلة: لا تكتب إلا عبر مسارات الجدول القائمة (create/update/delete) فتسري عليها كل قواعده."""
import asyncio
import difflib
import io
import re
from datetime import datetime, timezone
from typing import Optional, List

from bson import ObjectId
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .deps import get_db, get_current_user, log_activity, export_stamp
from .schedule_import import _norm, _norm_day, AR_ORDINALS
from .assistant_tools import _server
from . import weekly_schedule as W
from services import schedule_scope as _ss

NEW = "مقرر جديد من الملف (خارج الخطة) — يُنشأ عند البناء"
router = APIRouter(tags=["رفع البرنامج الأسبوعي"])

FEM = {"الأولى": 1, "الثانية": 2, "الثالثة": 3, "الرابعة": 4, "الخامسة": 5, "السادسة": 6, "السابعة": 7, "الثامنة": 8, "التاسعة": 9, "العاشرة": 10}
ORD = {**{_norm(k): v for k, v in AR_ORDINALS.items()}, **{_norm(k): v for k, v in FEM.items()}}
FEM_NAME = {v: k for k, v in FEM.items()}
META = (("faculty", "الكلية"), ("department", "القسم"), ("level", "المستوى"), ("section", "الشعبة"), ("semester", "الفصل"))
TITLES = {"د", "ا", "م", "اد", "ام", "امد", "الدكتور", "الاستاذ", "الشيخ", "بن", "ابن"}
_tasks: set = set()


def _digits(s) -> str:
    return str(s or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))


def _m(v) -> Optional[int]:
    return _ss._m(v)


def _ckey(s) -> str:
    return re.sub(r"[\s\-–—_()./،,]+", "", _digits(_norm(s)))


def _ttokens(s) -> list:
    n = re.sub(r"[./،,\-–()]+", " ", _norm(s))
    n = re.sub(r"\bعبد\s+", "عبد", n)
    return [t for t in n.split() if t not in TITLES]


def _tkey(s) -> str:
    return " ".join(_ttokens(s))


def _subseq(a: list, b: list) -> bool:
    it = iter(b)
    return all(x in it for x in a)


def _times(txt):
    m = re.findall(r"(\d{1,2})\s*[:.]\s*(\d{2})", _digits(txt))
    if len(m) < 2:
        return None, None
    raw = [int(m[0][0]) * 60 + int(m[0][1]), int(m[1][0]) * 60 + int(m[1][1])]
    for s, e in (raw, raw[::-1]):  # النص العربي المستخرج من PDF قد يعكس ترتيب الوقتين
        if s < 7 * 60:
            s += 720
        while e <= s:
            e += 720
        if e - s <= 420:  # حتى يوم كامل (OFF 08:00-14:00) أو محاضرة ممتدة على ثلاث فترات
            return _ss._hm(s), _ss._hm(e)
    return None, None


def _level(txt) -> Optional[int]:
    d = re.search(r"\d+", _digits(txt))
    if d:
        return int(d.group())
    return next((v for k, v in ORD.items() if k in _norm(txt).split()), None)


def _cell(ws, r, c) -> str:
    v = ws.cell(row=r, column=c).value
    return "" if v is None else str(v).strip()


def _parse_sheet(ws) -> dict:
    """يعيد {meta, periods, cells, error}"""
    maxr, maxc = min(ws.max_row, 300), min(ws.max_column, 40)
    meta, hdr, daycol = {}, None, None
    for r in range(1, min(maxr, 30) + 1):
        vals = [_cell(ws, r, c) for c in range(1, maxc + 1)]
        dc = next((i for i, v in enumerate(vals) if _norm(v) in ("اليوم", "الايام", "اليوم / الفتره", "اليوم/الفتره")), None)
        if dc is not None:
            hdr, daycol = r, dc + 1
            break
        dd = next((i for i, v in enumerate(vals) if _norm_day(v.replace("يوم", "").strip())), None)
        if dd is not None and r > 1:
            hdr, daycol = r - 1, dd + 1
            break
        for i, v in enumerate(vals):
            head, _, rest = v.partition(":")
            for key, lab in META:
                if _norm(head).strip() == _norm(lab) and key not in meta:
                    meta[key] = rest.strip() or next((x for x in vals[i + 1:] if x), "")
    if not hdr:
        return {"meta": meta, "error": "لم يُعثر على صف الأيام والفترات"}
    periods = []
    for c in range(1, maxc + 1):
        t = _cell(ws, hdr, c)
        if c == daycol or not t:
            continue
        s, e = _times(t)
        n = next((v for k, v in ORD.items() if k in _norm(t).split()), None)
        periods.append({"col": c, "label": " ".join(t.split()), "start": s, "end": e, "ordinal": n})
    if not periods:
        return {"meta": meta, "error": "لا توجد أعمدة فترات في صف العناوين"}
    order = sorted(periods, key=lambda x: x["ordinal"]) if all(x["ordinal"] for x in periods) else (periods[::-1] if daycol > periods[-1]["col"] else periods)
    last = 0
    for x in order:  # الفترات المسائية تُكتب بلا «م»: 7:30 بعد فترة تنتهي 7:15 مساءً = 19:30
        a0, a1 = _m(x["start"]), _m(x["end"])
        if a0 is not None and a0 < last and a0 + 720 >= last:
            x["start"], x["end"] = _ss._hm(a0 + 720), _ss._hm(a1 + 720)
        last = _m(x["end"]) or last
    cells, day, spans = {}, "", {}
    merged = {}
    for mr in ws.merged_cells.ranges:  # خانة مدموجة على عدة فترات: وقتها من أول فترة إلى آخرها
        cov = [x for x in periods if mr.min_col <= x["col"] <= mr.max_col and _m(x["start"]) is not None and _m(x["end"]) is not None]
        if len(cov) > 1:
            se = (min((x["start"] for x in cov), key=_m), max((x["end"] for x in cov), key=_m))
            for x in cov:
                merged[(mr.min_row, x["col"])] = se
    for r in range(hdr + 1, maxr + 1):
        d = _norm_day(_cell(ws, r, daycol).replace("يوم", "").strip())
        if d:
            day = d
        if not day:
            continue
        for p in periods:
            lines = [x.strip() for x in _cell(ws, r, p["col"]).splitlines() if x.strip()]
            if lines:
                cells.setdefault((day, p["col"]), []).extend(lines)
                if (r, p["col"]) in merged:
                    spans[(day, p["col"])] = merged[(r, p["col"])]
    return {"meta": meta, "periods": periods, "cells": cells, "spans": spans}


def _can(user: dict):
    if not W.can_manage_schedule(user):
        raise HTTPException(status_code=403, detail="غير مصرح لك — يلزم صلاحية إدارة الجدول")


async def _allowed_deps(db, user: dict, faculty_id: str) -> dict:
    scope = await _server().get_user_scope_filter(user, "departments")
    q = {"$and": [{"faculty_id": faculty_id}, scope]} if scope else {"faculty_id": faculty_id}
    return {str(d["_id"]): d.get("name", "") async for d in db.departments.find(q, {"name": 1})}


async def _batch(db, user: dict, batch_id: str) -> dict:
    _can(user)
    b = await db.schedule_upload_batches.find_one({"_id": ObjectId(batch_id)}) if ObjectId.is_valid(batch_id) else None
    if not b:
        raise HTTPException(status_code=404, detail="الدفعة غير موجودة")
    b["_deps"] = await _allowed_deps(db, user, b["faculty_id"])
    if not b["_deps"]:
        raise HTTPException(status_code=403, detail="الكلية خارج نطاق صلاحياتك")
    if b.get("status") in ("committing", "rolling_back") and _stale(b):
        b = {**(await _heal(db, b, user)), "_deps": b["_deps"]}
    return b


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stale(b: dict) -> bool:
    """مهمة البناء تعمل في خلفية الخادم؛ إن أُعيد تشغيله أثناءها تبقى الدفعة «قيد التنفيذ» إلى الأبد — نبضة أقدم من 3 دقائق تعني أنها ماتت"""
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(b["beat"])).total_seconds() > 180
    except Exception:  # noqa: BLE001
        return True


async def _heal(db, b: dict, user: dict) -> dict:
    """🩹 دفعة انقطع تنفيذها: يُثبَّت ما كُتب فعلاً (فيصير التراجع وإعادة الرفع متاحين) بدل بقائها معلّقة"""
    got = await db.schedule_upload_batches.update_one({"_id": b["_id"], "status": b["status"], "beat": b.get("beat")}, {"$set": {"beat": _now()}})
    if not got.modified_count:
        return await db.schedule_upload_batches.find_one({"_id": b["_id"]})
    if b["status"] == "rolling_back":
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"status": "committed", "progress": {**(b.get("progress") or {}), "stage": "انقطع التراجع — أعد المحاولة"}}})
        return await db.schedule_upload_batches.find_one({"_id": b["_id"]})
    ids = list(b.get("created_slot_ids") or [])
    if not ids:  # دفعة قديمة لم تُسجَّل خاناتها أولاً بأول: تُستنتج من خانات الملف الموجودة الآن والمنشأة بعد رفعه
        an = await _analyze(db, {**b, "status": "draft"})
        cand = [an["eff"][r["i"]].get("exists") for r in an["rows"] if r["status"] == "exists"]
        t0 = str(b.get("created_at") or "")[:19]
        async for s in db.weekly_schedule.find({"_id": {"$in": [ObjectId(x) for x in cand if x and ObjectId.is_valid(str(x))]}}, {"created_at": 1}):
            c = s.get("created_at")
            if (c.isoformat() if hasattr(c, "isoformat") else str(c or ""))[:19] >= t0:
                ids.append(str(s["_id"]))
    free_ids, free_gone = await _write_free(db, b, user)
    note = "انقطع التنفيذ قبل اكتماله (أُعيد تشغيل الخادم أثناء البناء) — ثُبِّت ما كُتب. أعد رفع الملف نفسه لإضافة ما لم يُكتب؛ الموجود لا يتكرر"
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {
        "status": "committed", "created_slot_ids": ids, "created_free_ids": free_ids, "removed_free": free_gone, "committed_at": _now(), "healed": True,
        "results": {"created": len(ids), "removed": 0, "free": len(free_ids), "failed": [], "notes": [{"i": -1, "ok": True, "slot_id": None, "error": note}]},
        "progress": {"done": len(ids), "total": (b.get("progress") or {}).get("total") or len(ids), "ok": len(ids), "stage": "اكتمل (بعد انقطاع)"}}})
    return await db.schedule_upload_batches.find_one({"_id": b["_id"]})


def _draft(b: dict):
    if b.get("status") != "draft":
        raise HTTPException(status_code=400, detail="الدفعة لم تعد مسودة — لا يمكن تعديلها")


async def _tpl(db, faculty_id: str):
    st = await db.schedule_settings.find_one({"_id": f"faculty_{faculty_id}"}) or await db.schedule_settings.find_one({"_id": "global"}) or {}
    return {s["slot_number"]: (s.get("start_time", ""), s.get("end_time", "")) for s in st.get("time_slots", [])}, W.canon_days(st.get("working_days") or [])


async def _impact(db, fac: str, ids: list) -> dict:
    """أثر مسح الخانات على المحاضرات المولّدة — بقاعدة الجدول القائمة نفسها: الماضية وذات الحضور والمعاد جدولتها لا تُمس"""
    from datetime import timedelta
    if not ids:
        return {"delete": 0, "keep": 0}
    times = await W._faculty_slot_times(db, fac)
    today = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%d")
    seen, dele, keep = set(), 0, 0
    async for s in db.weekly_schedule.find({"_id": {"$in": [ObjectId(i) for i in ids]}}):
        wd, st = W._ARABIC_DAY_TO_WEEKDAY.get(s.get("day", "")), s.get("actual_start_time") or times.get(s.get("slot_number"), ("", ""))[0]
        k = (s.get("course_id"), wd, st)
        if wd is None or not st or k in seen:
            continue
        seen.add(k)
        lecs = []
        async for x in db.lectures.find({"course_id": s.get("course_id", ""), "date": {"$gte": today}, "status": "scheduled", "start_time": st}, {"date": 1, "original_date": 1, "last_rescheduled_from": 1}):
            try:
                if datetime.strptime(x.get("date", ""), "%Y-%m-%d").weekday() == wd:
                    lecs.append(x)
            except (ValueError, TypeError):
                continue
        free = [str(x["_id"]) for x in lecs if not (x.get("original_date") or x.get("last_rescheduled_from"))]
        att = {a["lecture_id"] async for a in db.attendance.find({"lecture_id": {"$in": free}}, {"lecture_id": 1})} if free else set()
        dele += len(free) - len(att)
        keep += len(lecs) - (len(free) - len(att))
    return {"delete": dele, "keep": keep}


# ───────────────────────── التحليل (قراءة فقط) ─────────────────────────
async def _analyze(db, b: dict) -> dict:
    fac, sem = b["faculty_id"], b.get("semester_id")
    tpl, wdays = await _tpl(db, fac)
    deps = {str(d["_id"]): d.get("name", "") async for d in db.departments.find({"faculty_id": fac}, {"name": 1})}
    semdoc = await db.semesters.find_one({"_id": ObjectId(sem)}) if sem and ObjectId.is_valid(sem) else None
    semq = {"$or": [{"semester_id": sem}, {"semester_id": {"$in": [None, ""]}}]} if sem else {}
    courses = await db.courses.find({"department_id": {"$in": list(deps)}, "is_active": {"$ne": False}, "is_deleted": {"$ne": True}, **semq},
                                    {"name": 1, "department_id": 1, "level": 1, "section": 1, "teacher_id": 1, "groups": 1, "curriculum_course_id": 1}).to_list(20000)
    cq = {"department_id": {"$in": list(deps)}, "is_active": {"$ne": False}}
    if (semdoc or {}).get("term") in (1, 2, 3):
        cq["term"] = semdoc["term"]
    curr = await db.curriculum_courses.find(cq, {"name": 1, "department_id": 1, "level": 1}).to_list(20000)
    teachers = {str(t["_id"]): t.get("full_name", "") async for t in db.teachers.find({"is_active": {"$ne": False}}, {"full_name": 1})}
    rooms = {str(r["_id"]): r.get("name", "") async for r in db.rooms.find({"faculty_id": fac, "is_active": {"$ne": False}}, {"name": 1})}
    prefs = {p["teacher_id"]: p async for p in db.teacher_preferences.find({})}
    offs = {e["teacher_id"]: e["off_days"] async for e in db.employees.find({"teacher_id": {"$nin": [None, ""]}, "off_days.0": {"$exists": True}}, {"teacher_id": 1, "off_days": 1})}
    alias = {(a["kind"], a["key"], a.get("ctx", "")): a async for a in db.schedule_upload_aliases.find({"faculty_id": fac})}
    existing = await db.weekly_schedule.find({}).to_list(50000)
    acks = set(b.get("acks") or [])
    newc = {(x["key"], x["ctx"]): x for x in b.get("new_courses") or []}
    gdec, gneed = {(x["key"], x["ctx"]) for x in b.get("mkgroups") or []}, {}
    mins = {}
    t_by, r_by = {}, {}
    for i, n in teachers.items():
        t_by.setdefault(_tkey(n), []).append(i)
    for i, n in rooms.items():
        r_by.setdefault(_ckey(n), []).append(i)
    c_pool = {}
    for c in courses:
        c_pool.setdefault((c.get("department_id"), int(c.get("level") or 0), _norm(c.get("section") or "")), []).append(c)
    cc_pool = {}
    for c in curr:
        cc_pool.setdefault((c.get("department_id"), int(c.get("level") or 0)), []).append(c)

    names = {}

    def _name(kind, raw, ctx, status, sug=None, cands=()):
        k = (kind, raw, ctx)
        it = names.setdefault(k, {"kind": kind, "raw": raw, "ctx": ctx, "status": status, "count": 0, "suggestion": sug, "candidates": list(cands)[:80]})
        it["count"] += 1

    def _teacher(raw):
        key = _tkey(raw)
        a = alias.get(("teacher", key, ""))
        if a and a.get("target_id") in teachers:
            return a["target_id"]
        hit = t_by.get(key) or []
        if len(hit) == 1:
            return hit[0]
        ft = key.split()
        cand = hit or [i for k2, ids in t_by.items() for i in ids
                       if ft and (st := k2.split()) and st[0] == ft[0] and st[-1] == ft[-1] and (_subseq(ft, st) or _subseq(st, ft))]
        cl = [{"id": i, "name": teachers[i]} for i in cand]
        _name("teacher", raw, "", "suggest" if len(cand) == 1 else "unmatched", cl[0] if len(cand) == 1 else None, cl)
        return None

    def _room(raw):
        key = _ckey(raw)
        a = alias.get(("room", key, ""))
        if a and a.get("target_id") in rooms:
            return a["target_id"]
        hit = r_by.get(key) or []
        if len(hit) == 1:
            return hit[0]
        dg = re.findall(r"\d+", key)
        cand = hit or ([i for i, n in rooms.items() if re.findall(r"\d+", _ckey(n)) == dg] if dg else [])
        cl = [{"id": i, "name": rooms[i]} for i in cand]
        _name("room", raw, "", "suggest" if len(cand) == 1 else "unmatched", cl[0] if len(cand) == 1 else None, cl)
        return None

    def _course(raw, dep, lvl, sec):
        """يعيد (course_doc | None, cc_id | None)"""
        ctx = f"{dep}:{lvl}"
        a = alias.get(("course", _ckey(raw), ctx))
        key = _ckey(a["target_name"]) if a else _ckey(raw)
        pool = c_pool.get((dep, lvl, _norm(sec)), [])
        hit = [c for c in pool if _ckey(c.get("name")) == key]
        if len(hit) == 1:
            return hit[0], None
        cc = [c for c in cc_pool.get((dep, lvl), []) if _ckey(c.get("name")) == key]
        if not hit and len(cc) == 1:
            return None, str(cc[0]["_id"])
        if not hit and not cc and (_ckey(raw), ctx) in newc:
            return None, "new"
        allnames = sorted({c.get("name", "") for c in pool} | {c.get("name", "") for c in cc_pool.get((dep, lvl), [])})
        best = difflib.get_close_matches(key, [_ckey(n) for n in allnames], n=2, cutoff=0.8)
        sug = next(({"id": n, "name": n} for n in allnames if len(best) == 1 and _ckey(n) == best[0]), None)
        _name("course", raw, ctx, "suggest" if sug else "unmatched", sug, [{"id": n, "name": n} for n in allnames])
        return None, None

    # إشغال قائم
    occ = {}
    for s in existing:
        a0, a1 = _m(s.get("actual_start_time")), _m(s.get("actual_end_time"))
        if a0 is None:
            t = tpl.get(s.get("slot_number")) or ("", "")
            a0, a1 = _m(t[0]), _m(t[1])
        occ.setdefault(s.get("day"), []).append({"src": "db", "id": str(s["_id"]), "t": s.get("teacher_id"), "r": s.get("room_id"), "c": s.get("course_id"),
                                                 "sec": (s.get("department_id"), int(s.get("level") or 0), _norm(s.get("section") or "")),
                                                 "g": s.get("group") or "", "n": s.get("slot_number"), "a": a0, "z": a1, "mg": s.get("merge_group_id") or "",
                                                 "day": s.get("day"), "secraw": s.get("section") or ""})

    sheets = b.get("sheets") or []
    out_rows, eff = [], {}
    for row in b.get("rows") or []:
        sh = sheets[row["sheet"]]
        dep, lvl, sec = sh.get("department_id"), sh.get("level"), sh.get("section") or ""
        day, n = row.get("o_day") or row["day"], row.get("o_slot") or row["slot_number"]
        moved = bool(row.get("o_day") or row.get("o_slot"))
        base = tpl.get(n) or ("", "")
        st, en = (base if moved or not row.get("start") else (row["start"], row["end"]))
        e = {"i": row["i"], "dep": dep, "level": lvl, "section": sec, "day": day, "n": n, "a": _m(st), "z": _m(en), "start": st, "end": en,
             "issues": [], "cases": [], "notes": [], "skip": bool(row.get("skip")), "t": None, "r": None, "c": None, "g": ""}
        eff[row["i"]] = e
        if e["skip"]:
            continue
        if not dep or not lvl:
            e["issues"].append("الورقة بلا قسم أو مستوى محدَّد")
            continue
        if dep not in b["_deps"]:
            e["issues"].append("القسم خارج نطاق صلاحياتك")
            continue
        if n not in tpl:
            e["issues"].append(f"الفترة {n} غير معرّفة في إعدادات الكلية")
        if wdays and day not in wdays:
            e["issues"].append(f"يوم {day} ليس من أيام العمل")
        cdoc, ccid = _course(row["course_raw"], dep, lvl, sec)
        mk = (_ckey(row["course_raw"]), f"{dep}:{lvl}", sec)
        mins[mk] = mins.get(mk, 0) + max((e["z"] or 0) - (e["a"] or 0), 0)
        graw = str(row.get("group_raw") or "").strip()
        e["graw"] = graw
        gfound = next((x for x in (cdoc or {}).get("groups") or [] if _ckey(x.get("name")) == _ckey(graw) or str(x.get("key")) == graw or str(x.get("key")) == _digits(graw).strip()), None) if graw else None
        if graw and not gfound:  # 👥 مجموعة في الملف غير معرّفة في المقرر: تُنشأ فارغة بقرار، ولا تُرفض
            gk = mk[:2]
            gn = gneed.setdefault(gk, {"raw": row["course_raw"], "ctx": gk[1], "names": [], "on": gk in gdec, "where": f"{deps.get(dep, '')} م{lvl}"})
            if graw not in gn["names"]:
                gn["names"].append(graw)
            if gk in gdec:
                e["g"], e["mkg"] = graw[:10], graw
            else:
                e["issues"].append(f"المجموعة «{graw}» غير معرّفة في المقرر")
        if cdoc:
            e["c"], e["section"], e["cname"] = str(cdoc["_id"]), cdoc.get("section") or "", cdoc.get("name", "")
            if gfound:
                e["g"] = gfound["key"]
        elif ccid == "new":
            e["new"] = mk
            e["issues"].append(NEW)
        elif ccid:
            e["cc"] = ccid
            e["issues"].append("المقرر في الخطة لكنه غير مولَّد لهذا الفصل/الشعبة")
        else:
            e["issues"].append(f"المقرر «{row['course_raw']}» غير مطابق")
        if row.get("teacher_raw"):
            e["t"] = _teacher(row["teacher_raw"])
            if not e["t"]:
                e["issues"].append(f"المدرس «{row['teacher_raw']}» غير مطابق")
        else:
            e["issues"].append("الخانة بلا مدرس")
        rr = row.get("o_room_id") if row.get("o_room_id") in rooms else (_room(row["room_raw"]) if row.get("room_raw") else None)
        e["r"] = rr
        if not rr:
            e["issues"].append(f"القاعة «{row.get('room_raw')}» غير مطابقة" if row.get("room_raw") else "الخانة بلا قاعة")
        if base[0] and (st, en) != base:
            e["notes"].append(f"وقت الملف {st}–{en} يخالف وقت الفترة {base[0]}–{base[1]} — سيُثبَّت وقت الملف")
            e["pin"] = st if st != base[0] else None
            d0, d1 = (e["z"] - e["a"]), (_m(base[1]) - _m(base[0]))
            e["dur"] = d0 if d0 != d1 else None

    def _hit(x, y):
        if None in (x["a"], x["z"], y["a"], y["z"]):
            return x["n"] == y["n"]
        return x["a"] < y["z"] and y["a"] < x["z"]  # ⏱ التعارض بالوقت الفعلي لا برقم الفترة

    live = [e for e in eff.values() if not e["skip"]]
    # 🔗 محاضرة مشتركة محتملة: خانات الملف بالمدرس والوقت نفسه لشعب/مستويات مختلفة، بالقاعة نفسها أو اسم المقرر نفسه
    raw_of = {r["i"]: r for r in b.get("rows") or []}
    decided = {x["key"]: x for x in b.get("shares") or []}
    grp, shares = {}, []
    cmap = {str(c["_id"]): c for c in courses}
    _sec = lambda m: (m["dep"], int(m["level"] or 0), _norm(m["section"]))  # noqa: E731
    def _follow(m, c, cname, r, room=True):
        """شعبة تابعة في محاضرة مشتركة: مقررها مقرر الأساس، فلا قرار اسم ولا توليد لمقررها"""
        nk = ("course", raw_of[m["i"]]["course_raw"], f"{m['dep']}:{m['level']}")
        if not m["c"] and nk in names:
            names[nk]["count"] -= 1
            if names[nk]["count"] <= 0:
                del names[nk]
        m["issues"] = [x for x in m["issues"] if "المقرر" not in x and "مقرر جديد" not in x and not (room and "قاعة" in x)]
        m.pop("cc", None)
        m.pop("new", None)
        m.update({"c": c, "cname": cname, "r": r})

    for e in live:
        # خانة مكتوبة أصلاً: نفسها، أو شعبتها عضو في محاضرة مشتركة قائمة بالمدرس والقاعة نفسيهما
        hit = next((o for o in occ.get(e["day"], []) if o["sec"] == _sec(e) and o["n"] == e["n"] and e["t"] and o["t"] == e["t"] and o["r"] == e["r"]
                    and (o["g"] or "") == e["g"] and (o["c"] == e["c"] or o["mg"])), None)
        if hit:
            e["exists"] = hit["id"]
            if hit["c"] != e["c"]:
                _follow(e, hit["c"], (cmap.get(hit["c"]) or {}).get("name", ""), hit["r"])
        elif e["t"] and not e["g"] and e["n"] in tpl:
            grp.setdefault(f"{e['t']}|{e['day']}|{e['n']}", []).append(e)
    # 🔄 وضع التحديث: خانات قائمة لشعب الملف وليست فيه ← تُمسح (على قدر الملف فقط؛ خانات المجموعات الطلابية لا تُمس)
    scope = {(s.get("department_id"), int(s.get("level") or 0), _norm(s.get("section") or "")) for s in sheets if s.get("department_id") in b["_deps"] and s.get("level") and not s.get("error")}
    flat = [o for lst in occ.values() for o in lst]
    kept = {e.get("exists") for e in live}
    extra = [o for o in flat if o["sec"] in scope and o["id"] not in kept and not o["g"]]
    _lab = lambda sec: f"{deps.get(sec[0], '')} م{sec[1]}{' شعبة ' + sec[2] if sec[2] else ''}"  # noqa: E731
    gone, xshares = {}, []
    if b.get("mode") == "sync":
        xdec = {x["key"]: x["choice"] for x in b.get("xshares") or []}
        bymg = {}
        for o in flat:
            if o["mg"]:
                bymg.setdefault(o["mg"], []).append(o)
        for o in extra:
            if o["id"] in gone:
                continue
            mates = bymg.get(o["mg"], []) if o["mg"] else []
            out = [m for m in mates if m["sec"] not in scope]
            if not out:
                gone[o["id"]] = "delete"
                continue
            # محاضرة مشتركة مع شعبة خارج الملف: لا يُحسم إلا بقرار
            pair = [e for e in live if not e.get("exists") and not e["g"] and _sec(e) == o["sec"] and e["t"] and (e["t"] == o["t"] or (e["day"] == o["day"] and e["n"] == o["n"]))]
            pair = pair[0] if len(pair) == 1 else None
            oc = cmap.get(o["c"]) or {}
            hsec = (oc.get("department_id"), int(oc.get("level") or 0), _norm(oc.get("section") or ""))
            blocked = ""
            if pair:
                busy = next((x for x in occ.get(pair["day"], []) if x["sec"] in {m["sec"] for m in out} and x["mg"] != o["mg"] and _hit(pair, x)), None)
                if busy:
                    blocked = f"{_lab(busy['sec'])} مشغولة في الموعد الجديد بمقرر «{(cmap.get(busy['c']) or {}).get('name', '')}»"
                elif hsec not in {m["sec"] for m in mates}:
                    blocked = "تعذّر تحديد الشعبة الأساسية للمقرر المشترك"
            key = f"x:{o['id']}"
            ch = xdec.get(key)
            ch = None if ch == "all" and blocked else ch
            xshares.append({"key": key, "choice": ch, "course": oc.get("name", ""), "where": _lab(o["sec"]), "when": f"{o['day']} الفترة {o['n']}", "others": " + ".join(_lab(m["sec"]) for m in out),
                            "moved_to": f"{pair['day']} الفترة {pair['n']}" if pair else "", "changed": bool(pair and pair["day"] == o["day"] and pair["n"] == o["n"]), "all_blocked": blocked})
            if ch == "detach":
                gone[o["id"]] = "unjoin"
            elif ch == "all":
                for m in mates:
                    gone[m["id"]] = "group"
                if pair:  # الخانة الجديدة تُكتب مشتركة لكل شعب المجموعة، وأساسها شعبة المقرر
                    hm = next(m for m in mates if m["sec"] == hsec)
                    _follow(pair, o["c"], oc.get("name", ""), pair["r"], room=False)
                    pair.update({"xall": True, "home": (hm["sec"][0], hm["sec"][1], hm["secraw"]), "merge": [(m["sec"][0], m["sec"][1], m["secraw"]) for m in mates if m["sec"] != hsec]})
                    pair["notes"].append(f"محاضرة مشتركة — تنتقل معها {' + '.join(_lab(m['sec']) for m in out)}")
        for o in flat:  # عضو مجموعة مشتركة يبقى بعض أعضائها: يُخرج وحده ولا تُحذف المجموعة
            if gone.get(o["id"]) == "delete" and o["mg"] and any(m["id"] not in gone for m in bymg[o["mg"]]):
                gone[o["id"]] = "unjoin"
        occ = {d: [o for o in lst if o["id"] not in gone] for d, lst in occ.items()}
    removals = [{"id": o["id"], "how": gone[o["id"]], "label": f"{_lab(o['sec'])} — {o['day']} الفترة {o['n']}", "course": (cmap.get(o["c"]) or {}).get("name", ""),
                 "teacher": teachers.get(o["t"], ""), "outside": o["sec"] not in scope} for o in flat if o["id"] in gone]
    for key, mem in grp.items():
        secs = {_sec(m) for m in mem}
        old = [o for o in occ.get(mem[0]["day"], []) if o["t"] == mem[0]["t"] and o["n"] == mem[0]["n"] and not o["g"]
               and (None in (o["a"], mem[0]["a"]) or (o["a"], o["z"]) == (mem[0]["a"], mem[0]["z"]))]  # المشتركة وقتها واحد بالدقيقة
        if old:  # 🔗 الانضمام إلى خانة قائمة في الجدول: هي الأساس دائماً
            oc = cmap.get(old[0]["c"]) or {}
            if len(secs) != len(mem) or secs & {o["sec"] for o in old} or len({o["c"] for o in old}) > 1:
                continue
            j_room = all(m["r"] and m["r"] == old[0]["r"] for m in mem)
            j_name = all(_ckey(raw_of[m["i"]]["course_raw"]) == _ckey(oc.get("name")) for m in mem)
            if not (j_room or j_name):
                continue
            d = decided.get(key) or {}
            shares.append({"key": key, "yes": d.get("yes"), "primary": None, "same_room": j_room, "same_name": j_name, "teacher": teachers.get(mem[0]["t"], ""),
                           "when": f"{mem[0]['day']} الفترة {mem[0]['n']}", "rows": [m["i"] for m in mem],
                           "existing": {"course": oc.get("name", ""), "where": " + ".join(f"{deps.get(o['sec'][0], '')} م{o['sec'][1]}{' شعبة ' + o['sec'][2] if o['sec'][2] else ''}" for o in old)},
                           "members": [{"i": m["i"], "course": raw_of[m["i"]]["course_raw"], "where": f"{deps.get(m['dep'], '')} م{m['level']}{' شعبة ' + m['section'] if m['section'] else ''}"} for m in mem]})
            if d.get("yes") is not True:
                continue
            for m in mem:
                _follow(m, old[0]["c"], oc.get("name", ""), old[0]["r"])
                m.update({"sg": key, "join": old[0]["id"], "join_ids": {o["id"] for o in old}})
                m["notes"].append("محاضرة مشتركة — تنضم هذه الشعبة إلى الخانة القائمة في الجدول على مقررها")
            continue
        if len(mem) < 2 or len(secs) != len(mem) or len({(m["a"], m["z"]) for m in mem}) > 1:
            continue
        same_room = len({m["r"] or _norm(raw_of[m["i"]].get("room_raw") or "") for m in mem}) == 1 and bool(mem[0]["r"] or raw_of[mem[0]["i"]].get("room_raw"))
        same_name = len({_ckey(raw_of[m["i"]]["course_raw"]) for m in mem}) == 1
        if not (same_room or same_name):
            continue
        d = decided.get(key) or {}
        prim = next((m for m in mem if m["i"] == d.get("primary")), mem[0])
        shares.append({"key": key, "yes": d.get("yes"), "primary": prim["i"], "same_room": same_room, "same_name": same_name, "teacher": teachers.get(mem[0]["t"], ""),
                       "when": f"{mem[0]['day']} الفترة {mem[0]['n']}", "rows": [m["i"] for m in mem],
                       "members": [{"i": m["i"], "course": raw_of[m["i"]]["course_raw"], "where": f"{deps.get(m['dep'], '')} م{m['level']}{' شعبة ' + m['section'] if m['section'] else ''}"} for m in mem]})
        if d.get("yes") is not True:
            continue
        prim["merge"] = []
        for m in mem:
            m["sg"] = key
            if m is prim:
                m["notes"].append("محاضرة مشتركة — هذه الخانة هي الأساس ومقررها هو المقرر المشترك")
                continue
            _follow(m, prim["c"], prim.get("cname") or raw_of[prim["i"]]["course_raw"], prim["r"])
            m["share_of"] = prim["i"]
            m["notes"].append("محاضرة مشتركة — تُكتب مع الخانة الأساسية على مقررها")
            prim["merge"].append((m["dep"], int(m["level"]), m["section"]))
    file_occ = {}
    for e in live:
        file_occ.setdefault(e["day"], []).append({"src": "file", "id": e["i"], "t": e["t"], "r": e["r"], "c": e["c"], "g": e["g"] or e.get("graw") or "",
                                                 "sec": (e["dep"], int(e["level"] or 0), _norm(e["section"])), "n": e["n"], "a": e["a"], "z": e["z"]})
    cteach = {}
    for e in live:
        if e["c"] and e["t"] and not e["g"]:
            cteach.setdefault(e["c"], set()).add(e["t"])
    tday = {}
    for d, lst in list(occ.items()) + list(file_occ.items()):
        for o in lst:
            if o["t"]:
                tday[(o["t"], d)] = tday.get((o["t"], d), 0) + 1

    def _where(o):
        if o["src"] == "file":
            x = eff[o["id"]]
            return f"خانة أخرى في الملف ({deps.get(x['dep'], '')} م{x['level']}{' ' + x['section'] if x['section'] else ''} — {x.get('cname', '')})"
        tm = f" {_ss._hm(o['a'])}–{_ss._hm(o['z'])}" if o["a"] is not None and o["z"] is not None else f" الفترة {o['n']}"
        return f"الجدول القائم ({(cmap.get(o['c']) or {}).get('name', 'مقرر')} — م{o['sec'][1]}{' ' + o['secraw'] if o.get('secraw') else ''}{tm})"

    for e in live:
        me = {"n": e["n"], "a": e["a"], "z": e["z"]}
        sec = (e["dep"], int(e["level"] or 0), _norm(e["section"]))
        for o in occ.get(e["day"], []) + file_occ.get(e["day"], []):
            if (o["src"] == "file" and o["id"] == e["i"]) or not _hit(me, o):
                continue
            if o["src"] == "file" and e.get("sg") and eff[o["id"]].get("sg") == e["sg"]:
                continue
            if e.get("join") and (o["id"] if o["src"] == "db" else eff[o["id"]].get("exists")) in e["join_ids"]:
                continue
            same_cell = o["sec"] == sec and o["n"] == e["n"]
            if o["src"] == "db" and same_cell and o["c"] == e["c"] and o["t"] == e["t"] and o["r"] == e["r"] and (o["g"] or "") == e["g"]:
                e["exists"] = o["id"]
                continue
            if e["t"] and o["t"] == e["t"]:
                e["issues"].append(f"تعارض مدرس مع {_where(o)}")
            if e["r"] and o["r"] == e["r"]:
                e["issues"].append(f"تعارض قاعة مع {_where(o)}")
            if o["sec"] == sec and not ((e["g"] or e.get("graw")) and o["g"]):  # مجموعتان متوازيتان (ولو لم تُعرَّفا بعد) ليستا تعارضاً
                e["issues"].append(f"تعارض شعبة مع {_where(o)}")
        if e["c"] and len(cteach.get(e["c"], ())) > 1:
            e["issues"].append("المقرر نفسه له أكثر من مدرس في الملف لهذه الشعبة")
        if e.get("exists"):
            e["issues"] = [x for x in e["issues"] if "تعارض" not in x]
            continue
        if e["t"]:
            p = prefs.get(e["t"])
            if p and W._is_period_unavailable(p, e["day"], e["n"]):
                e["cases"].append({"key": f"unavail:{e['t']}:{e['day']}:{e['n']}", "text": f"{teachers[e['t']]} مسجَّل «غير متاح» يوم {e['day']} الفترة {e['n']}"})
            if e["day"] in offs.get(e["t"], []):
                e["cases"].append({"key": f"off:{e['t']}:{e['day']}", "text": f"{teachers[e['t']]}: يوم {e['day']} يوم راحته الأسبوعي (OFF) في الشؤون الإدارية"})
            mx = int((p or {}).get("max_daily_lectures") or 3)
            if p and tday.get((e["t"], e["day"]), 0) > mx:
                e["cases"].append({"key": f"max:{e['t']}:{e['day']}", "text": f"{teachers[e['t']]} سيصل إلى {tday[(e['t'], e['day'])]} محاضرات يوم {e['day']} وحدّه اليومي {mx}"})
            cur_t = (cmap.get(e["c"]) or {}).get("teacher_id") if e["c"] and not e["g"] else None
            if cur_t and cur_t != e["t"]:
                e["cases"].append({"key": f"reassign:{e['c']}", "text": f"«{e.get('cname', '')}» مسند في النظام إلى {teachers.get(cur_t, 'مدرس آخر')} والملف يضع {teachers[e['t']]} — الموافقة تعيد إسناد المقرر"})
                e["reassign"] = True
            elif e["c"] and not e["g"] and not cur_t:
                e["assign"] = True

    # بدائل لخانات التعارض
    def _free(e, day, n, a, z, room):
        me = {"n": n, "a": a, "z": z}
        sec = (e["dep"], int(e["level"] or 0), _norm(e["section"]))
        for o in occ.get(day, []) + file_occ.get(day, []):
            if (o["src"] == "file" and o["id"] == e["i"]) or not _hit(me, o):
                continue
            if (e["t"] and o["t"] == e["t"]) or (room and o["r"] == room) or (o["sec"] == sec and not (e["g"] and o["g"])):
                return False
        p = prefs.get(e["t"]) if e["t"] else None
        return not (p and W._is_period_unavailable(p, day, n))

    hrs = lambda k: round(mins.get(k, 0) / 30) / 2 or 3  # noqa: E731
    conflicts, cases, missing, new = [], {}, {}, {}
    for e in live:  # التابع في المحاضرة المشتركة يتبع حال أساسه
        if e.get("share_of") is not None:
            pi = eff[e["share_of"]]["issues"]
            e["issues"] += [x for x in pi if "تعارض" not in x and x not in e["issues"]] + (["الخانة الأساسية للمحاضرة المشتركة عليها تعارض لم يُحسم"] if any("تعارض" in x for x in pi) else [])
            e["issues"] = [x.replace("عليها تعارض", "تنتظر قراراً") for x in e["issues"]]
            e["cases"] = eff[e["share_of"]]["cases"]
    for row in b.get("rows") or []:
        e = eff[row["i"]]
        sh = sheets[row["sheet"]]
        lab = f"{deps.get(e['dep'], sh.get('department_raw') or sh['name'])} — م{e['level'] or '؟'}{' شعبة ' + e['section'] if e['section'] else ''} — {e['day']} الفترة {e['n']}"
        blocked = bool(e["issues"])
        pend = [c for c in e["cases"] if c["key"] not in acks]
        status = "skipped" if e["skip"] else "exists" if e.get("exists") and not blocked else "blocked" if blocked else "warn" if pend else "ok"
        e["status"] = status
        for c in e["cases"]:
            it = cases.setdefault(c["key"], {"key": c["key"], "text": c["text"], "acked": c["key"] in acks, "rows": 0})
            it["rows"] += 1
        if e.get("cc") and not e["skip"]:
            missing.setdefault((e["cc"], e["section"]), {"cc_id": e["cc"], "section": e["section"], "name": row["course_raw"],
                                                         "where": f"{deps.get(e['dep'], '')} م{e['level']}{' ' + e['section'] if e['section'] else ''}"})
        if e.get("new") and not e["skip"]:
            k = e["new"]
            new.setdefault(k, {"key": k[0], "ctx": k[1], "section": k[2], "name": row["course_raw"], "department_id": e["dep"], "level": e["level"],
                               "hours": newc[k[:2]].get("hours") or hrs(k), "where": f"{deps.get(e['dep'], '')} م{e['level']}{' ' + k[2] if k[2] else ''}"})
        conf = [x for x in e["issues"] if "تعارض" in x]
        if conf and not e["skip"]:
            alt_rooms = [{"id": i, "name": nm} for i, nm in rooms.items() if i != e["r"] and _free({**e, "t": None, "dep": None}, e["day"], e["n"], e["a"], e["z"], i)][:10] \
                if any("قاعة" in x for x in conf) else []
            alt_cells = []
            for d in wdays:
                for n2, (s2, e2) in sorted(tpl.items()):
                    if (d, n2) != (e["day"], e["n"]) and _free(e, d, n2, _m(s2), _m(e2), e["r"]):
                        alt_cells.append({"day": d, "slot_number": n2, "label": f"{d} {FEM_NAME.get(n2, n2)}"})
            conflicts.append({"i": row["i"], "label": lab, "course": row["course_raw"], "teacher": row.get("teacher_raw"), "room": row.get("room_raw"),
                              "messages": conf, "rooms": alt_rooms, "cells": alt_cells[:14]})
        out_rows.append({"i": row["i"], "sheet": row["sheet"], "label": lab, "day": e["day"], "slot_number": e["n"], "time": f"{e['start']}–{e['end']}" if e["start"] else "",
                         "course": e.get("cname") or row["course_raw"], "teacher": teachers.get(e["t"]) or row.get("teacher_raw") or "",
                         "room": rooms.get(e["r"]) or row.get("room_raw") or "", "group": row.get("group_raw") or "", "status": status,
                         "issues": e["issues"], "notes": e["notes"], "cases": [c["key"] for c in e["cases"]], "moved": bool(row.get("o_day") or row.get("o_slot") or row.get("o_room_id"))})
    cnt = {k: sum(1 for r in out_rows if r["status"] == k) for k in ("ok", "exists", "blocked", "warn", "skipped")}
    return {"rows": out_rows, "eff": eff, "counts": {**cnt, "total": len(out_rows)}, "names": sorted(names.values(), key=lambda x: (x["kind"], x["raw"])),
            "conflicts": conflicts, "cases": list(cases.values()), "missing": list(missing.values()), "new": list(new.values()), "shares": shares, "groups": list(gneed.values()),
            "mode": b.get("mode") or "", "extra": len(extra), "removals": removals, "xshares": xshares, "impact": await _impact(db, fac, [r["id"] for r in removals if r["how"] != "unjoin"]),
            "hours": {f"{k[0]}|{k[1]}": max(hrs(x) for x in mins if x[:2] == k[:2]) for k in mins},
            "sheets": [{"index": i, "name": s["name"], "department_raw": s.get("department_raw", ""), "department_id": s.get("department_id") or "",
                        "department_name": deps.get(s.get("department_id"), ""), "level": s.get("level"), "section": s.get("section") or "", "rows": s.get("rows", 0),
                        "error": s.get("error", "")} for i, s in enumerate(sheets)],
            "options": {"departments": [{"id": k, "name": v} for k, v in b["_deps"].items()], "teachers": [{"id": k, "name": v} for k, v in sorted(teachers.items(), key=lambda x: x[1])],
                        "rooms": [{"id": k, "name": v} for k, v in sorted(rooms.items(), key=lambda x: x[1])]},
            "semester_name": (semdoc or {}).get("name", "")}


def _public(b: dict, an: dict) -> dict:
    return {"id": str(b["_id"]), "filename": b.get("filename", ""), "status": b.get("status"), "created_at": b.get("created_at"), "progress": b.get("progress"),
            "results": b.get("results"), "parse_errors": b.get("parse_errors") or [], "can_commit": b.get("status") == "draft" and an["counts"]["blocked"] == 0 and an["counts"]["warn"] == 0 and an["counts"]["ok"] > 0,
            **{k: v for k, v in an.items() if k != "eff"}}


# ───────────────────────── القالب ─────────────────────────
@router.get("/schedule-upload/template")
async def upload_template(faculty_id: str, department_id: str = "", with_schedule: bool = False, current_user: dict = Depends(get_current_user)):
    _can(current_user)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    db = get_db()
    deps = await _allowed_deps(db, current_user, faculty_id)
    if department_id:
        deps = {k: v for k, v in deps.items() if k == department_id}
    if not deps:
        raise HTTPException(status_code=403, detail="لا أقسام ضمن نطاق صلاحياتك في هذه الكلية")
    tpl, wdays = await _tpl(db, faculty_id)
    if not tpl or not wdays:
        raise HTTPException(status_code=400, detail="عرّف الفترات وأيام العمل للكلية أولاً")
    fac = await db.faculties.find_one({"_id": ObjectId(faculty_id)}) or {}
    sem = _ss.current()
    semdoc = await db.semesters.find_one({"_id": ObjectId(sem)}) if sem and ObjectId.is_valid(sem) else {}
    groups = set()
    async for c in db.courses.find({"department_id": {"$in": list(deps)}, "is_active": {"$ne": False}, **({"semester_id": sem} if sem else {})}, {"department_id": 1, "level": 1, "section": 1}):
        groups.add((c["department_id"], int(c.get("level") or 1), c.get("section") or ""))
    if not groups:
        q = {"department_id": {"$in": list(deps)}, "is_active": {"$ne": False}, **({"term": semdoc["term"]} if (semdoc or {}).get("term") else {})}
        async for c in db.curriculum_courses.find(q, {"department_id": 1, "level": 1}):
            groups.add((c["department_id"], int(c.get("level") or 1), ""))
    filled = {}
    if with_schedule:  # 🔄 «طلب تحديث»: النموذج نفسه معبأً بالجدول القائم ليُعدَّل ويُرفع في خانة التحديث
        tn = {str(t["_id"]): t.get("full_name", "") async for t in db.teachers.find({}, {"full_name": 1})}
        rn = {str(r["_id"]): r.get("name", "") async for r in db.rooms.find({}, {"name": 1})}
        groups = set()
        async for s in db.weekly_schedule.find({"department_id": {"$in": list(deps)}}):
            if s.get("group"):
                continue
            c = await db.courses.find_one({"_id": ObjectId(s["course_id"])}, {"name": 1}) if ObjectId.is_valid(s.get("course_id") or "") else None
            g = (s["department_id"], int(s.get("level") or 1), s.get("section") or "")
            groups.add(g)
            a0, a1 = s.get("actual_start_time"), s.get("actual_end_time")
            own = f"الوقت: {a0}-{a1}" if a0 and a1 and (a0, a1) != tpl.get(s.get("slot_number")) else ""  # وقت يخالف رأس العمود يُكتب في الخانة
            filled[(g, s.get("day"), s.get("slot_number"))] = "\n".join(x for x in ((c or {}).get("name", ""), tn.get(s.get("teacher_id") or "", ""), rn.get(s.get("room_id") or "", ""), own) if x)
        from . import schedule_free as F
        for f in await F.visible(db, {"faculty_id": faculty_id}):
            g = F.sec_of(f)
            if f["department_id"] in deps and (g, f["day"], f["slot_number"]) not in filled:
                groups.add(g)
                filled[(g, f["day"], f["slot_number"])] = "\n".join(x for x in (f["title"], f.get("note") or "", F.MARK) if x)
        if not groups:
            raise HTTPException(status_code=400, detail="لا يوجد جدول قائم لهذا النطاق")
    groups = sorted(groups, key=lambda g: (deps[g[0]], g[1], g[2])) or [(k, 1, "") for k in deps]
    wb = Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin", color="94A3B8")
    box, mid = Border(left=thin, right=thin, top=thin, bottom=thin), Alignment(horizontal="center", vertical="center", wrap_text=True)
    head = PatternFill("solid", fgColor="1A2540")
    used = set()
    for dep, lvl, sec in groups:
        title = re.sub(r"[\\/*?:\[\]]", " ", f"{deps[dep][:18]} م{lvl}{' ' + sec if sec else ''}")[:31]
        while title in used:
            title = title[:29] + "ـ"
        used.add(title)
        ws = wb.create_sheet(title)
        ws.sheet_view.rightToLeft = True
        for r, (k, v) in enumerate((("الكلية", fac.get("name", "")), ("القسم", deps[dep]), ("المستوى", lvl), ("الشعبة", sec), ("الفصل", (semdoc or {}).get("name", ""))), 1):
            ws.cell(row=r, column=1, value=k).font = Font(bold=True)
            ws.cell(row=r, column=2, value=v)
        cols = ["اليوم"] + [f"{FEM_NAME.get(n, n)}\n{s}–{e}" for n, (s, e) in sorted(tpl.items())]
        for c, v in enumerate(cols, 1):
            x = ws.cell(row=7, column=c, value=v)
            x.font, x.fill, x.alignment, x.border = Font(bold=True, color="FFFFFF"), head, mid, box
            ws.column_dimensions[x.column_letter].width = 14 if c == 1 else 30
        ws.row_dimensions[7].height = 34
        for r, d in enumerate(wdays, 8):
            ws.row_dimensions[r].height = 62
            for c in range(1, len(cols) + 1):
                x = ws.cell(row=r, column=c, value=d if c == 1 else filled.get(((dep, lvl, sec), d, sorted(tpl)[c - 2])))
                x.alignment, x.border = mid, box
                if c == 1:
                    x.font = Font(bold=True)
    ws = wb.create_sheet("تعليمات")
    ws.sheet_view.rightToLeft = True
    for r, t in enumerate(("كل ورقة = شعبة واحدة. لا تغيّر خانات (القسم/المستوى/الشعبة) إلا عند نسخ الورقة لشعبة أخرى.",
                           "كل خانة ثلاثة أسطر بهذا الترتيب: المقرر ثم المدرس ثم القاعة (Alt+Enter لسطر جديد). الخانة الفارغة = لا محاضرة.",
                           "محاضرة وقتها يخالف وقت الفترة في رأس العمود: أضف سطراً «الوقت: 10:00-11:30».",
                           "الأوقات في رأس الأعمدة تُعتمد كما تكتبونها حتى لو خالفت إعدادات النظام.",
                           "مقرر لمجموعة من الشعبة: أضف سطراً رابعاً «مجموعة: الاسم».",
                           "خانة حرة (نشاط، مكتبة…) تظهر في التصدير فقط: اكتب عنوانها ثم سطراً «خانة حرة».",
                           "محاضرتان لمجموعتين في الفترة نفسها: اكتبهما في الخانة نفسها ويفصل بينهما سطر «———».",
                           "الأسماء المختلفة عن النظام تظهر في المعاينة لتختاروا مطابقها مرة واحدة ثم تُحفظ."), 1):
        ws.cell(row=r, column=1, value=t)
    ws.column_dimensions["A"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{__import__('urllib.parse').parse.quote(('تحديث الجدول الأسبوعي ' if with_schedule else 'نموذج البرنامج الأسبوعي ') + export_stamp())}.xlsx"})


# ───────────────────────── الرفع والمعاينة ─────────────────────────
@router.post("/schedule-upload/batches")
async def create_batch(faculty_id: str = Form(...), file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    _can(current_user)
    db = get_db()
    allowed = await _allowed_deps(db, current_user, faculty_id)
    if not allowed:
        raise HTTPException(status_code=403, detail="الكلية خارج نطاق صلاحياتك")
    sem = _ss.current()
    if not sem:
        raise HTTPException(status_code=400, detail="لا يوجد فصل نشط")
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(await file.read()), data_only=True)
    except Exception:
        raise HTTPException(status_code=400, detail="تعذر قراءة الملف — تأكد أنه ملف Excel (.xlsx) سليم")
    return await _make_batch(db, current_user, faculty_id, sem, wb, file.filename or "")


def _file_level(filename: str) -> Optional[int]:
    """المستوى من اسم الملف («… المستوى الثالث.docx») حين لا تذكره ترويسة الجدول — يُهمل إن ذُكرت عدة مستويات"""
    m = re.findall(r"(?:المستوى|مستوى|level)\s*[:\-_]?\s*([^\s._()]+)", filename or "", re.I)
    lv = {_level(x) for x in m if len(re.findall(r"\d+", _digits(x))) <= 1}
    return lv.pop() if len(lv) == 1 and None not in lv else None


async def _make_batch(db, current_user: dict, faculty_id: str, sem: str, wb, filename: str, extra: Optional[dict] = None) -> dict:
    tpl, _ = await _tpl(db, faculty_id)
    nums = sorted(tpl)
    dn = {_ckey(v): k for k, v in {str(d["_id"]): d.get("name", "") async for d in db.departments.find({"faculty_id": faculty_id}, {"name": 1})}.items()}
    da = {a["key"]: a["target_id"] async for a in db.schedule_upload_aliases.find({"faculty_id": faculty_id, "kind": "department"})}
    sheets, rows, errors = [], [], []
    for ws in wb.worksheets:
        if _norm(ws.title) in (_norm("تعليمات"), _norm("ملاحظات القراءة")):
            continue
        p = _parse_sheet(ws)
        meta = p.get("meta") or {}
        draw = meta.get("department", "")
        sh = {"name": ws.title, "department_raw": draw, "department_id": dn.get(_ckey(draw)) or da.get(_ckey(draw)) or "",
              "level": _level(meta.get("level") or "") or _file_level(filename) or (None if re.fullmatch(r"(ص|جدول|ورقه|ورقة|sheet)\s*\d+", ws.title.strip(), re.I) else _level(ws.title)), "section": (meta.get("section") or "").strip(), "rows": 0}
        if p.get("error"):
            sh["error"] = p["error"]
            errors.append(f"ورقة «{ws.title}»: {p['error']} — تُخطّيت")
            sheets.append(sh)
            continue
        col_slot = {}
        for k, pr in enumerate(p["periods"]):
            col_slot[pr["col"]] = pr["ordinal"] or (nums[k] if k < len(nums) else k + 1)
        pmap = {pr["col"]: pr for pr in p["periods"]}
        used = set()

        def _by_time(day, col, st, en):
            """الفترة = فترة النظام الأكثر تقاطعاً مع وقت الخانة (لا ترتيب العمود ولا اسمه)، حتى يطابق رأس الجدول وقت المحاضرة"""
            a, z = _m(st), _m(en)
            rng = {k: (_m(v[0]), _m(v[1])) for k, v in tpl.items() if _m(v[0]) is not None and _m(v[1]) is not None}
            if a is None or not rng:
                return col_slot[col]
            z = z if z is not None and z > a else a + 1
            ov = lambda k: min(z, rng[k][1]) - max(a, rng[k][0])  # noqa: E731
            best = sorted(rng, key=lambda k: (-ov(k), k))
            if ov(best[0]) <= 0:
                return min(rng, key=lambda k: abs(rng[k][0] - a))
            return next((k for k in best if ov(k) >= 30 and (day, k) not in used), best[0])  # المشغولة بخانة سابقة تُتجاوز إلى التالية تقاطعاً

        blocks = []
        for (day, col), lines in p["cells"].items():  # خانة فيها عدة محاضرات متوازية (مجموعات): يفصل بينها سطر «———»
            cur = []
            for x in lines + ["———"]:
                if re.fullmatch(r"[—\-–_=]{3,}", x.strip()):
                    if cur:
                        blocks.append((day, col, cur))
                    cur = []
                else:
                    cur.append(x)
        for day, col, lines in blocks:
            c_st, c_en = p["spans"].get((day, col)) or (pmap[col]["start"], pmap[col]["end"])
            is_free = any(_norm(x) == _norm("خانة حرة") for x in lines)  # 🕊 خانة للتصدير فقط
            lines = [x for x in lines if _norm(x) != _norm("خانة حرة")]
            if not lines:
                continue
            grp = next((x for x in lines if _norm(x).startswith("مجموعه")), None)
            tln = next((x for x in lines if _norm(x).startswith("الوقت")), None)  # وقت خاص بالخانة يغلب وقت العمود
            ts, te = _times(tln) if tln else (None, None)
            if tln and not ts:
                errors.append(f"ورقة «{ws.title}» {day} {pmap[col]['label']}: سطر الوقت «{tln}» غير مفهوم — اكتبه هكذا: الوقت: 08:00-09:30. اعتُمد وقت العمود")
            rest = [x for x in lines if x is not grp and x is not tln]
            if len(rest) > 3:
                errors.append(f"ورقة «{ws.title}» {day} {pmap[col]['label']}: أكثر من ثلاثة أسطر — أُخذت الثلاثة الأولى ({' / '.join(rest[3:])} أُهملت)")
            num = _by_time(day, col, ts or c_st, te or c_en)
            if not grp:
                used.add((day, num))
            rows.append({**({"free": True, "skip": True} if is_free else {}), "i": len(rows), "sheet": len(sheets), "day": day, "slot_number": num, "start": ts or c_st, "end": te or c_en,
                         "course_raw": rest[0], "teacher_raw": rest[1] if len(rest) > 1 else "", "room_raw": rest[2] if len(rest) > 2 else "",
                         "group_raw": grp.partition(":")[2].strip() or re.sub(r"^\S+\s*", "", grp) if grp else ""})
            sh["rows"] += 1
        sheets.append(sh)
    if not rows:
        raise HTTPException(status_code=400, detail="لم تُقرأ أي خانة من الملف. " + " ".join(errors[:3]))
    doc = {**(extra or {}), "faculty_id": faculty_id, "semester_id": sem, "filename": filename, "status": "draft", "sheets": sheets, "rows": rows, "parse_errors": errors,
           "acks": [], "created_by": current_user["id"], "created_by_name": current_user.get("full_name") or current_user.get("username") or "", "created_at": datetime.now(timezone.utc).isoformat()}
    r = await db.schedule_upload_batches.insert_one(doc)
    return {"id": str(r.inserted_id), "rows": len(rows), "sheets": len(sheets)}


@router.get("/schedule-upload/batches")
async def list_batches(faculty_id: str, current_user: dict = Depends(get_current_user)):
    _can(current_user)
    db = get_db()
    if not await _allowed_deps(db, current_user, faculty_id):
        raise HTTPException(status_code=403, detail="الكلية خارج نطاق صلاحياتك")
    out = []
    async for b in db.schedule_upload_batches.find({"faculty_id": faculty_id, "status": {"$ne": "discarded"}}, {"filename": 1, "status": 1, "created_at": 1, "created_by_name": 1, "progress": 1, "source": 1}).sort("_id", -1).limit(15):
        out.append({"id": str(b["_id"]), "filename": b.get("filename", ""), "status": b.get("status"), "created_at": b.get("created_at"), "by": b.get("created_by_name", ""), "smart": b.get("source") == "smart_pdf",
                    "created": (b.get("progress") or {}).get("ok", 0)})
    return out


@router.get("/schedule-upload/batches/{batch_id}")
async def get_batch(batch_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    return _public(b, await _analyze(db, b))


class SheetPatch(BaseModel):
    department_id: Optional[str] = None
    level: Optional[int] = None
    section: Optional[str] = None


@router.put("/schedule-upload/batches/{batch_id}/sheets/{index}")
async def patch_sheet(batch_id: str, index: int, data: SheetPatch, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    _draft(b)
    if not 0 <= index < len(b["sheets"]):
        raise HTTPException(status_code=404, detail="الورقة غير موجودة")
    upd = {f"sheets.{index}.{k}": v for k, v in data.dict().items() if v is not None}
    if data.department_id:
        if data.department_id not in b["_deps"]:
            raise HTTPException(status_code=403, detail="القسم خارج نطاق صلاحياتك")
        raw = b["sheets"][index].get("department_raw")
        if raw:
            await db.schedule_upload_aliases.update_one({"faculty_id": b["faculty_id"], "kind": "department", "key": _ckey(raw), "ctx": ""},
                                                        {"$set": {"target_id": data.department_id, "raw": raw}}, upsert=True)
    if upd:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": upd})
    return {"message": "تم"}


class NameItem(BaseModel):
    kind: str  # course | teacher | room
    raw: str
    ctx: str = ""
    target: str  # معرّف المدرس/القاعة أو اسم المقرر في النظام


class NamesBody(BaseModel):
    items: List[NameItem]


@router.post("/schedule-upload/batches/{batch_id}/names")
async def resolve_names(batch_id: str, data: NamesBody, current_user: dict = Depends(get_current_user)):
    """تأكيد مطابقة اسم من الملف باسم في النظام — يُحفظ للكلية فلا يُسأل عنه مرة أخرى"""
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    _draft(b)
    for it in data.items:
        if it.kind not in ("course", "teacher", "room") or not it.target.strip():
            raise HTTPException(status_code=400, detail="بيانات المطابقة غير صالحة")
        key = _tkey(it.raw) if it.kind == "teacher" else _ckey(it.raw)
        tgt = {"target_name": it.target} if it.kind == "course" else {"target_id": it.target}
        await db.schedule_upload_aliases.update_one({"faculty_id": b["faculty_id"], "kind": it.kind, "key": key, "ctx": it.ctx if it.kind == "course" else ""},
                                                    {"$set": {**tgt, "raw": it.raw, "by": current_user["id"], "at": datetime.now(timezone.utc).isoformat()}}, upsert=True)
    return {"message": f"حُفظت {len(data.items)} مطابقة"}


class RowPatch(BaseModel):
    skip: Optional[bool] = None
    day: Optional[str] = None
    slot_number: Optional[int] = None
    room_id: Optional[str] = None
    reset: Optional[bool] = None


@router.put("/schedule-upload/batches/{batch_id}/rows/{i}")
async def patch_row(batch_id: str, i: int, data: RowPatch, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    _draft(b)
    if not 0 <= i < len(b["rows"]):
        raise HTTPException(status_code=404, detail="الخانة غير موجودة")
    s, u = {}, {}
    if data.reset:
        u = {f"rows.{i}.{k}": "" for k in ("o_day", "o_slot", "o_room_id", "skip")}
    if data.skip is not None:
        s[f"rows.{i}.skip"] = data.skip
    if data.day and data.slot_number:
        if not _norm_day(data.day):
            raise HTTPException(status_code=400, detail="اليوم غير صالح")
        s[f"rows.{i}.o_day"], s[f"rows.{i}.o_slot"] = _norm_day(data.day), data.slot_number
    if data.room_id:
        s[f"rows.{i}.o_room_id"] = data.room_id
    if s or u:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {**({"$set": s} if s else {}), **({"$unset": u} if u else {})})
    return {"message": "تم"}


class AckBody(BaseModel):
    key: str
    on: bool = True


@router.post("/schedule-upload/batches/{batch_id}/ack")
async def ack_case(batch_id: str, data: AckBody, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    _draft(b)
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$addToSet" if data.on else "$pull": {"acks": data.key}})
    return {"message": "تم"}


@router.post("/schedule-upload/batches/{batch_id}/generate-offerings")
async def generate_missing(batch_id: str, current_user: dict = Depends(get_current_user)):
    """توليد مقررات الفصل الناقصة من الخطة — فقط لما ورد في الملف، لشعبته"""
    from .curriculum import _has_manage
    if not _has_manage(current_user):
        raise HTTPException(status_code=403, detail="توليد المقررات من الخطة يلزمه صلاحية إدارة الخطة الدراسية أو المقررات")
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    _draft(b)
    an = await _analyze(db, b)
    sem = await db.semesters.find_one({"_id": ObjectId(b["semester_id"])})
    made = []
    for m in an["missing"]:
        cc = await db.curriculum_courses.find_one({"_id": ObjectId(m["cc_id"])})
        if not cc or cc.get("department_id") not in b["_deps"]:
            continue
        if await db.courses.find_one({"semester_id": b["semester_id"], "curriculum_course_id": m["cc_id"], "section": m["section"], "is_deleted": {"$ne": True}, "is_active": {"$ne": False}}):
            continue  # المحذوف بتراجع/حذف مسودة سابقة لا يمنع التوليد من جديد
        r = await db.courses.insert_one({
            "curriculum_course_id": m["cc_id"], "semester_id": b["semester_id"], "code": cc.get("code"), "name": cc.get("name"), "credit_hours": cc.get("credit_hours", 3),
            "weekly_hours": cc.get("weekly_hours"), "department_id": cc.get("department_id"), "faculty_id": cc.get("faculty_id"), "level": cc.get("level"), "term": cc.get("term"),
            "section": m["section"], "room": "", "teacher_id": None, "is_active": True, "academic_year": (sem or {}).get("academic_year") or "",
            "created_at": datetime.now(timezone.utc), "created_by": current_user.get("id"), "auto_generated": True, "upload_batch_id": str(b["_id"])})
        made.append(str(r.inserted_id))
    if made:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$push": {"created_course_ids": {"$each": made}}})
        await log_activity(current_user, "generate_offerings", "courses", str(b["_id"]), b.get("filename", ""), {"summary": f"توليد {len(made)} مقرراً من الخطة عبر رفع البرنامج الأسبوعي"})
    return {"message": f"وُلّد {len(made)} مقرراً من الخطة", "created": len(made)}


async def create_groups(batch_id: str, current_user: dict) -> int:
    """مجموعات وردت في الملف وقرّر المستخدم إنشاءها: تُضاف للمقرر فارغة (قائدها مدرس خانتها) ويوزَّع الطلاب لاحقاً من صفحة المقرر"""
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    _draft(b)
    an = await _analyze(db, b)
    n, seen = 0, set()
    for e in an["eff"].values():
        key = e.get("mkg") and (e["c"], e["g"])
        if not key or not e["c"] or e["skip"] or key in seen:
            continue
        seen.add(key)
        r = await db.courses.update_one({"_id": ObjectId(e["c"]), "groups.key": {"$ne": e["g"]}}, {"$push": {"groups": {"key": e["g"], "name": e["mkg"], "teacher_id": e["t"] or None}}})
        n += r.modified_count
    try:  # 👥 الطلاب المسجَّلون يأخذون مجموعاتهم من مقرر الفصل السابق ذي المجموعات نفسها
        from .course_groups import inherit_groups
        await inherit_groups(db, [k[0] for k in seen])
    except Exception:  # noqa: BLE001
        pass
    if n:
        await log_activity(current_user, "create_import_groups", "courses", str(b["_id"]), b.get("filename", ""), {"summary": f"إنشاء {n} مجموعة (فارغة) من ملف الجدول عبر البناء الذكي"})
    return n


async def create_new_courses(batch_id: str, current_user: dict) -> int:
    """مقررات وردت في الملف وليست في الخطة وقرّر المستخدم إضافتها: تُنشأ لشعبتها وتوسم «من الاستيراد» ولا تُضاف للخطة"""
    from .curriculum import _has_manage
    if not _has_manage(current_user):
        raise HTTPException(status_code=403, detail="إضافة مقرر جديد يلزمها صلاحية إدارة الخطة الدراسية أو المقررات")
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    _draft(b)
    an = await _analyze(db, b)
    sem = await db.semesters.find_one({"_id": ObjectId(b["semester_id"])}) or {}
    made = []
    for m in an["new"]:
        if m["department_id"] not in b["_deps"]:
            continue
        dep = await db.departments.find_one({"_id": ObjectId(m["department_id"])}, {"faculty_id": 1}) or {}
        n = await db.courses.count_documents({"department_id": m["department_id"], "created_from_import": True}) + 1
        while await db.courses.find_one({"department_id": m["department_id"], "code": f"IMP-{m['level']}{n:02d}"}, {"_id": 1}):
            n += 1
        r = await db.courses.insert_one({
            "semester_id": b["semester_id"], "code": f"IMP-{m['level']}{n:02d}", "name": m["name"], "credit_hours": m["hours"], "weekly_hours": m["hours"],
            "department_id": m["department_id"], "faculty_id": dep.get("faculty_id") or b["faculty_id"], "level": m["level"], "term": sem.get("term"),
            "section": m["section"], "room": "", "teacher_id": None, "is_active": True, "academic_year": sem.get("academic_year") or "",
            "created_at": datetime.now(timezone.utc), "created_by": current_user.get("id"), "created_from_import": True, "upload_batch_id": str(b["_id"])})
        made.append(str(r.inserted_id))
    if made:
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$push": {"created_course_ids": {"$each": made}}})
        await log_activity(current_user, "create_import_courses", "courses", str(b["_id"]), b.get("filename", ""), {"summary": f"إنشاء {len(made)} مقرراً من الاستيراد (خارج الخطة) عبر البناء الذكي للجدول"})
    return len(made)


# ───────────────────────── الاعتماد والتراجع ─────────────────────────
def _free_rows(b: dict) -> list:
    """خانات الملف المختارة «حرة»: (الشعبة، اليوم، الفترة، الصف)"""
    out = []
    for r in b.get("rows") or []:
        sh = b["sheets"][r["sheet"]]
        if r.get("free") and sh.get("department_id") and sh.get("level"):
            out.append(((sh["department_id"], int(sh["level"]), sh.get("section") or ""), r["day"], r["slot_number"], r))
    return out


async def _write_free(db, b: dict, user: dict) -> tuple:
    """🕊 تُحفظ الخانات الحرة في سجلها المستقل (لا في الجدول). في وضع التحديث يطابق السجل الملف لشعبه"""
    from . import schedule_free as F
    tpl, _ = await _tpl(db, b["faculty_id"])
    rows = []
    for sec, d, n, r in _free_rows(b):  # الخانة الممتدة على عدة فترات (يوم كامل OFF…) تُحفظ في كل فترة تغطيها
        a, z = _m(r.get("start")), _m(r.get("end"))
        cov = [k for k, v in tpl.items() if a is not None and z is not None and _m(v[0]) is not None and _m(v[1]) is not None and min(z, _m(v[1])) - max(a, _m(v[0])) >= 30]
        rows += [(sec, d, k, {**r, "start": tpl[k][0], "end": tpl[k][1]} if len(cov) > 1 else r) for k in (sorted(cov) if n in cov else [n])]
    gone = []
    if b.get("mode") == "sync":
        keep = {(sec, d, n) for sec, d, n, _ in rows}
        for sh in b["sheets"]:
            if sh.get("department_id") and sh.get("level"):
                async for f in db[F.COL].find({"department_id": sh["department_id"], "level": int(sh["level"]), "section": sh.get("section") or "", **F.LIVE}):
                    if (F.sec_of(f), f["day"], f["slot_number"]) not in keep:
                        gone.append(str(f["_id"]))
        if gone:
            await db[F.COL].update_many({"_id": {"$in": [ObjectId(x) for x in gone]}}, {"$set": {"deleted": True}})
    ids = []
    for sec, d, n, r in rows:
        q = {"department_id": sec[0], "level": sec[1], "section": sec[2], "day": d, "slot_number": n}
        if await db[F.COL].find_one({**q, **F.LIVE}, {"_id": 1}) or await db.weekly_schedule.find_one(q, {"_id": 1}):
            continue
        x = await db[F.COL].insert_one(F.doc_of(b["faculty_id"], sec, d, n, r["course_raw"], r.get("teacher_raw") or "", r.get("start") or "", r.get("end") or "", user, str(b["_id"])))
        ids.append(str(x.inserted_id))
    return ids, gone


async def _join_existing(db, e: dict, user: dict) -> str:
    """ضم شعبة من الملف إلى خانة قائمة كمحاضرة مشتركة — الخانة القائمة لا تتغير سوى حملها معرّف المجموعة"""
    import uuid
    s = await db.weekly_schedule.find_one({"_id": ObjectId(e["join"])})
    if not s:
        raise HTTPException(status_code=404, detail="الخانة القائمة لم تعد موجودة")
    gid = s.get("merge_group_id") or uuid.uuid4().hex
    mk = lambda d: f"{gid}:{d.get('department_id', '')}:{d.get('level')}:{d.get('section', '') or ''}"  # noqa: E731
    doc = {**{k: v for k, v in s.items() if k != "_id"}, "department_id": e["dep"], "level": int(e["level"]), "section": e["section"], "merge_group_id": gid,
           "created_at": datetime.now(timezone.utc), "created_by": user.get("id"), "joined_slot_id": str(s["_id"]), "joined_fresh_group": not s.get("merge_group_id")}
    doc["merge_key"] = mk(doc)
    if not s.get("merge_group_id"):
        await db.weekly_schedule.update_one({"_id": s["_id"]}, {"$set": {"merge_group_id": gid, "merge_key": mk(s)}})
    try:
        r = await db.weekly_schedule.insert_one(doc)
    except Exception:
        if not s.get("merge_group_id"):
            await db.weekly_schedule.update_one({"_id": s["_id"]}, {"$unset": {"merge_group_id": "", "merge_key": ""}})
        raise
    await W._sync_course_shared_links(db, s.get("course_id"))
    return str(r.inserted_id)


async def _unjoin(db, sid: str, always: bool = False) -> int:
    """التراجع عن الضم: تُحذف خانة الشعبة المضمومة وحدها، والخانة القائمة تبقى (وتعود منفردة إن لم يبق معها غيرها)"""
    s = await db.weekly_schedule.find_one({"_id": ObjectId(sid)})
    if not s:
        return 0
    await db.weekly_schedule.delete_one({"_id": s["_id"]})
    rest = await db.weekly_schedule.find({"merge_group_id": s.get("merge_group_id")}).to_list(50)
    if len(rest) == 1 and (always or s.get("joined_fresh_group")):
        await db.weekly_schedule.update_one({"_id": rest[0]["_id"]}, {"$unset": {"merge_group_id": "", "merge_key": ""}})
    await W._sync_course_shared_links(db, s.get("course_id"))
    return 1


async def _run_commit(db, b: dict, todo: list, user: dict, removals: tuple = ()):
    srv, res, ok, ids = _server(), [], 0, []
    wiped = 0
    if removals:  # 🔄 وضع التحديث: تُحفظ نسخة ثم تُمسح الخانات القائمة التي ليست في الملف
        docs = await db.weekly_schedule.find({"_id": {"$in": [ObjectId(r["id"]) for r in removals]}}).to_list(5000)
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"removed_slots": docs}})
        for r in removals:
            try:
                if r["how"] == "unjoin":
                    wiped += await _unjoin(db, r["id"], always=True)
                elif await db.weekly_schedule.find_one({"_id": ObjectId(r["id"])}):
                    await W.delete_schedule_slot(r["id"], user)
                    wiped += 1
                elif r["how"] == "group":
                    wiped += 1
            except Exception as x:  # noqa: BLE001
                res.append({"i": -1, "ok": False, "slot_id": None, "error": f"تعذّر مسح «{r['course']}» ({r['label']}): {getattr(x, 'detail', x)}"})
    done_course = set()
    subs = [e for e in todo if e.get("share_of") is not None or e.get("join")]
    todo = [e for e in todo if e.get("share_of") is None and not e.get("join")]
    joined = []
    live_subs = {(e.get("share_of"), e["dep"], int(e["level"]), e["section"]) for e in subs}
    for k, e in enumerate(todo):
        err, sid = "", None
        try:
            if (e.get("reassign") or e.get("assign")) and e["c"] not in done_course:
                done_course.add(e["c"])
                try:
                    await srv.update_course(e["c"], srv.CourseUpdate(teacher_id=e["t"]), user)
                except HTTPException as x:
                    if e.get("reassign"):
                        raise
                    err = f"لم يُسند المدرس للمقرر ({x.detail}) — الخانة أُضيفت"
            tok = W._PREF_ACK.set(any(c["key"].split(":")[0] in ("unavail", "max") for c in e["cases"]))
            try:
                hd, hl, hs = e.get("home") or (e["dep"], e["level"], e["section"])
                r = await W.create_schedule_slot(W.ScheduleSlotCreate(
                    faculty_id=b["faculty_id"], department_id=hd, level=int(hl), section=hs, day=e["day"], slot_number=e["n"],
                    course_id=e["c"], teacher_id=e["t"], room_id=e["r"], group=e["g"] or None, pinned_start_time=e.get("pin") or None, duration_minutes=e.get("dur") or None,
                    merge_with=[W.MergeTarget(department_id=d, level=lv, section=sc) for d, lv, sc in e.get("merge") or [] if e.get("xall") or (e["i"], d, lv, sc) in live_subs] or None), user)
            finally:
                W._PREF_ACK.reset(tok)
            sid = r["id"]
            ids.append(sid)
            ok += 1
            await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$push": {"created_slot_ids": sid}, "$set": {"beat": _now()}})  # يُسجَّل أولاً بأول: ينجو من انقطاع الخادم
        except HTTPException as x:
            d = x.detail
            err = "؛ ".join(d.get("conflicts") or [d.get("message", "")]) if isinstance(d, dict) else str(d)
        except Exception as x:  # noqa: BLE001
            err = f"خطأ غير متوقع: {x}"
        res.append({"i": e["i"], "ok": bool(sid), "slot_id": sid, "error": err})
        if k % 5 == 4 or k == len(todo) - 1:
            await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"progress": {"done": k + 1, "total": len(todo), "ok": ok, "stage": "إضافة الخانات"}}})
    by_i = {r["i"]: r for r in res if r["i"] >= 0}
    for e in subs:  # خانات الشعب المشاركة كُتبت مع أساسها
        if e.get("join"):
            try:
                joined.append(await _join_existing(db, e, user))
                p = {"ok": True}
            except Exception as x:  # noqa: BLE001
                p = {"ok": False, "error": f"تعذّر ضم الشعبة إلى المحاضرة القائمة: {getattr(x, 'detail', x)}"}
            res.append({"i": e["i"], "ok": p["ok"], "slot_id": None, "error": p.get("error", "")})
            ok += 1 if p["ok"] else 0
            continue
        p = by_i.get(e["share_of"]) or {"ok": False, "error": "الخانة الأساسية للمحاضرة المشتركة لم تُكتب"}
        res.append({"i": e["i"], "ok": p["ok"], "slot_id": None, "error": "" if p["ok"] else p.get("error") or "تعذّرت كتابة الخانة الأساسية"})
        ok += 1 if p["ok"] else 0
    pins = sorted([e for e in todo if by_i[e["i"]]["ok"] and (e.get("pin") or e.get("dur"))], key=lambda e: (e["day"], -(e["a"] or 0)))
    for k, e in enumerate(pins):
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"beat": _now(), "progress": {"done": k, "total": len(pins), "ok": ok, "stage": "تثبيت الأوقات"}}})
        cur = await db.weekly_schedule.find_one({"_id": ObjectId(by_i[e["i"]]["slot_id"])}, {"actual_start_time": 1, "actual_end_time": 1}) or {}
        if (cur.get("actual_start_time"), cur.get("actual_end_time")) == (e.get("start"), e.get("end")):
            continue  # ثُبِّت وقت الملف عند الإنشاء
        try:
            await W.update_schedule_slot(by_i[e["i"]]["slot_id"], W.ScheduleSlotUpdate(pinned_start_time=e.get("pin"), duration_minutes=e.get("dur")), user)
        except HTTPException as x:
            d = x.detail
            by_i[e["i"]]["error"] = "أُضيفت بوقت الفترة — تعذّر تثبيت وقت الملف: " + ("؛ ".join(d.get("conflicts") or [d.get("message", "")]) if isinstance(d, dict) else str(d))
        except Exception as x:  # noqa: BLE001
            by_i[e["i"]]["error"] = f"أُضيفت بوقت الفترة — تعذّر تثبيت وقت الملف: {x}"
    free_ids, free_gone = await _write_free(db, b, user)
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {
        "created_free_ids": free_ids, "removed_free": free_gone,
        "status": "committed", "created_slot_ids": ids, "joined_slot_ids": joined, "results": {"created": ok, "removed": wiped, "free": len(free_ids), "failed": [r for r in res if not r["ok"]], "notes": [r for r in res if r["ok"] and r["error"]]},
        "progress": {"done": len(todo), "total": len(todo), "ok": ok, "stage": "اكتمل"}, "committed_at": datetime.now(timezone.utc).isoformat()}})
    await log_activity(user, "schedule_upload_commit", "weekly_schedule", str(b["_id"]), b.get("filename", ""),
                       {"summary": f"اعتماد رفع البرنامج الأسبوعي «{b.get('filename', '')}»: {ok} خانة من {len(todo)}"})


def _spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


@router.post("/schedule-upload/batches/{batch_id}/commit")
async def commit_batch(batch_id: str, confirm_remove: bool = False, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    _draft(b)
    if b.get("semester_id") != _ss.current():
        raise HTTPException(status_code=400, detail="فصل الجدول تغيّر منذ رفع الملف — ارفع الملف من جديد")
    an = await _analyze(db, b)
    c = an["counts"]
    if c["blocked"] or c["warn"]:
        raise HTTPException(status_code=409, detail=f"لا يمكن الاعتماد: {c['blocked']} خانة بها مشكلة و{c['warn']} تنتظر موافقة. عالجها أو تخطَّها أولاً.")
    todo = [an["eff"][r["i"]] for r in an["rows"] if r["status"] == "ok"]
    rem = an["removals"]
    if any(x["choice"] is None for x in an["xshares"]):
        raise HTTPException(status_code=409, detail="بقيت محاضرات مشتركة مع شعب خارج الملف تنتظر قراراً")
    if rem and not confirm_remove:
        raise HTTPException(status_code=409, detail=f"هذا التحديث يمسح {len(rem)} خانة قائمة — يلزم تأكيد صريح")
    if not todo and not rem and not _free_rows(b):
        raise HTTPException(status_code=400, detail="لا توجد خانات جديدة للإضافة")
    got = await db.schedule_upload_batches.update_one({"_id": b["_id"], "status": "draft"},
                                                      {"$set": {"status": "committing", "beat": _now(), "created_slot_ids": [], "progress": {"done": 0, "total": len(todo), "ok": 0, "stage": "إضافة الخانات"}}})
    if not got.modified_count:
        raise HTTPException(status_code=409, detail="الدفعة قيد التنفيذ")
    _spawn(_run_commit(db, b, todo, current_user, tuple(rem)))
    return {"message": (f"تُمسح {len(rem)} خانة قائمة ثم " if rem else "") + f"بدأ إضافة {len(todo)} خانة", "total": len(todo)}


async def _run_rollback(db, b: dict, user: dict):
    ids, n = b.get("created_slot_ids") or [], 0
    from . import schedule_free as F
    await db[F.COL].update_many({"_id": {"$in": [ObjectId(x) for x in b.get("created_free_ids") or []]}}, {"$set": {"deleted": True}})
    await db[F.COL].update_many({"_id": {"$in": [ObjectId(x) for x in b.get("removed_free") or []]}}, {"$set": {"deleted": False}})
    for sid in b.get("joined_slot_ids") or []:
        n += await _unjoin(db, sid)
    for k, sid in enumerate(ids):
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"beat": _now()}})
        try:
            if await db.weekly_schedule.find_one({"_id": ObjectId(sid)}):
                await W.delete_schedule_slot(sid, user)
                n += 1
        except Exception:  # noqa: BLE001
            pass
        if k % 5 == 4:
            await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"progress": {"done": k + 1, "total": len(ids), "ok": n, "stage": "حذف الخانات"}}})
    back = lost = 0
    for d in b.get("removed_slots") or []:  # ↩️ إعادة الخانات التي مسحها التحديث (المحاضرات المحذوفة تُعاد بالتوليد)
        if await db.weekly_schedule.find_one({"_id": d["_id"]}):
            continue
        try:
            solo = []
            if d.get("merge_group_id"):  # شريك صار منفرداً عند الإخراج: يُعاد ربطه أولاً ليُقبل الإدراج
                solo = await db.weekly_schedule.find({"course_id": d.get("course_id"), "teacher_id": d.get("teacher_id"), "day": d.get("day"), "slot_number": d.get("slot_number"),
                                                      "merge_group_id": {"$in": [None, ""]}}).to_list(20)
                for m in solo:
                    await db.weekly_schedule.update_one({"_id": m["_id"]}, {"$set": {
                        "merge_group_id": d["merge_group_id"], "merge_key": f"{d['merge_group_id']}:{m.get('department_id', '')}:{m.get('level')}:{m.get('section', '') or ''}"}})
            try:
                await db.weekly_schedule.insert_one(d)
            except Exception:
                for m in solo:
                    await db.weekly_schedule.update_one({"_id": m["_id"]}, {"$unset": {"merge_group_id": "", "merge_key": ""}})
                raise
            back += 1
            if d.get("course_id"):
                await W._sync_course_shared_links(db, d["course_id"])
        except Exception:  # noqa: BLE001
            lost += 1
    gone = 0
    for cid in b.get("created_course_ids") or []:
        if await db.weekly_schedule.find_one({"course_id": cid}) or await db.enrollments.find_one({"course_id": cid}) or await db.lectures.find_one({"course_id": cid}):
            continue
        gone += (await db.courses.update_one({"_id": ObjectId(cid), "upload_batch_id": str(b["_id"]), "is_deleted": {"$ne": True}},
                                             {"$set": {"is_deleted": True, "is_active": False, "deleted_at": datetime.now(timezone.utc)}})).modified_count
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"status": "rolled_back", "rollback": {"slots": n, "courses": gone, "restored": back, "restore_failed": lost},
                                                                              "progress": {"done": len(ids), "total": len(ids), "ok": n, "stage": "اكتمل التراجع"}}})
    await log_activity(user, "schedule_upload_rollback", "weekly_schedule", str(b["_id"]), b.get("filename", ""),
                       {"summary": f"تراجع عن رفع «{b.get('filename', '')}»: حُذفت {n} خانة و{gone} مقرراً مولَّداً"})


@router.post("/schedule-upload/batches/{batch_id}/rollback")
async def rollback_batch(batch_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    if b.get("status") != "committed":
        raise HTTPException(status_code=400, detail="التراجع متاح للدفعات المعتمدة فقط")
    got = await db.schedule_upload_batches.update_one({"_id": b["_id"], "status": "committed"}, {"$set": {"status": "rolling_back", "beat": _now()}})
    if not got.modified_count:
        raise HTTPException(status_code=409, detail="الدفعة قيد التنفيذ")
    _spawn(_run_rollback(db, b, current_user))
    return {"message": "بدأ التراجع"}


@router.delete("/schedule-upload/batches/{batch_id}")
async def discard_batch(batch_id: str, current_user: dict = Depends(get_current_user)):
    db = get_db()
    b = await _batch(db, current_user, batch_id)
    if b.get("status") == "rolled_back":  # دفعة تراجعتم عنها: لا أثر لها في الجدول، تُزال من القائمة فقط
        await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"status": "discarded"}})
        return {"message": "حُذف الملف من القائمة"}
    _draft(b)
    for cid in b.get("created_course_ids") or []:
        if not (await db.weekly_schedule.find_one({"course_id": cid}) or await db.enrollments.find_one({"course_id": cid})):
            await db.courses.update_one({"_id": ObjectId(cid), "upload_batch_id": str(b["_id"])}, {"$set": {"is_deleted": True, "is_active": False, "deleted_at": datetime.now(timezone.utc)}})
    await db.schedule_upload_batches.update_one({"_id": b["_id"]}, {"$set": {"status": "discarded"}})
    return {"message": "حُذفت المسودة"}

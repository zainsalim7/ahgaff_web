"""🛡 سجل مراقبة التعديلات (للمدير فقط): التعديلات المؤثرة مجمّعة حسب المستخدم + فحص أثرها الفعلي + شرح بالذكاء الاصطناعي — قراءة فقط"""
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .deps import get_db, get_current_user

router = APIRouter(tags=["change-watch"])

AREAS = {
    "schedule": ("الجدول الأسبوعي", {"weekly_schedule", "schedule"}),
    "courses": ("المقررات والإسناد والمجموعات", {"course", "courses", "teaching_load", "enrollment", "enrollments"}),
    "lectures": ("المحاضرات", {"lecture", "lectures"}),
    "attendance": ("الحضور", {"attendance", "attendance_change_request"}),
    "grades": ("الدرجات والنتائج", {"rc", "rc_marks", "rc_sheets", "rc_decisions", "rc_prior_results", "rc_elig_overrides", "rc_level_excluded", "rc_absence_freeze",
                                   "rc_settings_scoped", "result_batches", "result_entries", "result_blocks", "results_pauses", "grade_imports"}),
    "access": ("المستخدمون والصلاحيات", {"user", "users", "role", "advanced_access"}),
    "students": ("الطلاب", {"student", "students"}),
}
AREA_OF = {e: k for k, (_, es) in AREAS.items() for e in es}
SENSITIVE = re.compile(r"delete|wipe|unlock|reopen|rollback|unapprove|hide|undo|reassign|role|advanced_access")
HEX = re.compile(r"[0-9a-f]{24}")


def _admin(user: dict):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="هذا السجل للمدير فقط")


def _since(days: int) -> datetime:
    return datetime.utcnow() - timedelta(days=max(1, min(days, 90)))


def _iso(ts) -> str:
    if isinstance(ts, datetime):
        return (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)).astimezone(timezone(timedelta(hours=3))).strftime("%Y-%m-%d %H:%M")
    return str(ts or "")[:16]


def _text(log: dict) -> str:
    d = log.get("details") or {}
    return str(d.get("summary") or log.get("entity_name") or d.get("path") or "")[:160]


SKIP_ACTIONS = ["login", "logout", "login_failed", "refresh_token", "change_password", "reset_password"]
NO_EDIT_ROLES = ["student", "parent"]
OPS = {"post": "إضافة", "put": "تعديل", "patch": "تعديل", "delete": "حذف"}
FIELD_AR = {"name": "الاسم", "full_name": "الاسم", "teacher_id": "المدرس", "room_id": "القاعة", "course_id": "المقرر", "department_id": "القسم", "faculty_id": "الكلية", "student_id": "الطالب",
            "day": "اليوم", "slot_number": "الفترة", "level": "المستوى", "section": "الشعبة", "group": "المجموعة", "date": "التاريخ", "start_time": "البداية", "end_time": "النهاية",
            "status": "الحالة", "title": "العنوان", "note": "ملاحظة", "notes": "ملاحظات", "role": "الدور", "permissions": "الصلاحيات", "is_active": "نشط", "credit_hours": "الساعات",
            "duration_minutes": "المدة (د)", "pinned_start_time": "وقت البداية", "student_ids": "الطلاب", "code": "الرمز", "reason": "السبب", "count": "العدد", "field": "الحقل", "saved": "حُفظ",
            "semester_id": "الفصل", "username": "اسم الدخول", "slot_type": "النوع", "target_day": "إلى يوم", "target_slot": "إلى فترة", "mode": "الوضع"}
HIDE = {"path", "method", "summary", "body", "shifted", "via"}


def _base_q(days: int) -> dict:
    return {"timestamp": {"$gte": _since(days)}, "entity_type": {"$in": list(AREA_OF)}, "action": {"$nin": SKIP_ACTIONS}, "user_role": {"$nin": NO_EDIT_ROLES}}


def _ids(log: dict) -> set:
    d = log.get("details") or {}
    return set(HEX.findall(f"{log.get('entity_id') or ''} {d.get('path') or ''} {json.dumps(d.get('body') or {}, ensure_ascii=False, default=str)}"))


async def _labels(db, ids: set) -> dict:
    """معرّف ← وصف مقروء (مقرر، خانة، محاضرة، طالب، مستخدم، مدرس، قاعة، قسم)"""
    oids = [ObjectId(x) for x in ids]
    q = {"_id": {"$in": oids}}
    out, deps = {}, {str(d["_id"]): d.get("name", "") async for d in db.departments.find({}, {"name": 1})}
    out.update({k: f"قسم {v}" for k, v in deps.items() if k in ids})
    slots = await db.weekly_schedule.find(q).to_list(None)
    lects = await db.lectures.find(q, {"course_id": 1, "date": 1, "start_time": 1}).to_list(None)
    cids = {str(x.get("course_id")) for x in slots + lects if x.get("course_id")} | ids
    cn = {}
    async for c in db.courses.find({"_id": {"$in": [ObjectId(x) for x in cids if ObjectId.is_valid(x)]}}, {"name": 1, "department_id": 1, "level": 1, "section": 1}):
        cn[str(c["_id"])] = f"«{(c.get('name') or '').strip()}» ({deps.get(c.get('department_id'), '')} م{c.get('level')}{' ' + c['section'] if c.get('section') else ''})"
    out.update({k: f"المقرر {v}" for k, v in cn.items() if k in ids})
    for s in slots:
        out[str(s["_id"])] = f"خانة {cn.get(str(s.get('course_id')), 'مقرر')} — {s.get('day')} {s.get('actual_start_time') or 'ف' + str(s.get('slot_number'))}"
    for x in lects:
        out[str(x["_id"])] = f"محاضرة {cn.get(str(x.get('course_id')), 'مقرر')} — {x.get('date')} {x.get('start_time') or ''}"
    for col, lab, f in (("students", "الطالب", "full_name"), ("users", "المستخدم", "full_name"), ("teachers", "المدرس", "full_name"), ("rooms", "القاعة", "name"), ("faculties", "", "name"),
                        ("schedule_free_slots", "خانة حرة", "title"), ("roles", "الدور", "name")):
        async for x in db[col].find(q, {f: 1, "name": 1}):
            out.setdefault(str(x["_id"]), f"{lab} {x.get(f) or x.get('name') or ''}".strip())
    return out


def _val(v, names: dict) -> str:
    if isinstance(v, bool):
        return "نعم" if v else "لا"
    if isinstance(v, str) and HEX.fullmatch(v):
        return names.get(v, "عنصر محذوف")
    if isinstance(v, list):
        return "، ".join(_val(x, names) for x in v[:6]) + ("…" if len(v) > 6 else "")
    return str(v)[:80]


def _describe(log: dict, names: dict) -> dict:
    d = log.get("details") or {}
    act = str(log.get("action") or "")
    ar = str(log.get("action_ar") or "")
    path_ids = HEX.findall(f"{log.get('entity_id') or ''} {d.get('path') or ''}")
    target = (log.get("entity_name") or "").strip() or next((names[x] for x in path_ids if x in names), "") or ("عنصر حُذف لاحقاً" if path_ids else "")
    tail = [p for p in str(d.get("path") or "").split("/")[3:] if p and not HEX.fullmatch(p)]
    op = OPS.get(act.split("_")[0], "") if log.get("auto") else ""
    what = ar if ar and ar != act else act.replace("_", " ")
    fields = {**{k: v for k, v in d.items() if k not in HIDE and not isinstance(v, (dict, list))}, **(d.get("body") or {})}
    parts = [f"{FIELD_AR.get(k, k)}: {_val(v, names)}" for k, v in list(fields.items())[:10]]
    return {"at": _iso(log.get("timestamp")), "area": AREAS[AREA_OF[log["entity_type"]]][0], "op": op, "what": what + (f" ({'/'.join(tail)})" if log.get("auto") and tail else ""),
            "target": target, "detail": str(d.get("summary") or "")[:300], "fields": parts, "sensitive": bool(SENSITIVE.search(act))}


@router.get("/admin/change-watch")
async def change_watch(days: int = 7, min_ops: int = 5, current_user: dict = Depends(get_current_user)):
    """أصحاب صلاحيات التعديل النشطون خلال الفترة — بلا دخول/خروج وبلا الطلاب"""
    _admin(current_user)
    db = get_db()
    users: dict = {}
    async for log in db.activity_logs.find(_base_q(days), {"details": 0}).sort("timestamp", -1).limit(30000):
        key = str(log.get("user_id") or log.get("username") or "")
        if not key:
            continue
        u = users.setdefault(key, {"user_id": str(log.get("user_id") or ""), "username": log.get("username") or "", "role": log.get("user_role") or "",
                                   "count": 0, "sensitive": 0, "last": _iso(log.get("timestamp")), "areas": {}, "ops": {"إضافة": 0, "تعديل": 0, "حذف": 0}})
        area = AREA_OF[log["entity_type"]]
        act = str(log.get("action") or "")
        u["count"] += 1
        u["areas"][area] = u["areas"].get(area, 0) + 1
        u["sensitive"] += bool(SENSITIVE.search(act))
        kind = "حذف" if "delete" in act or "wipe" in act else "إضافة" if re.match(r"post_|create|add|import|generate|issue", act) else "تعديل"
        u["ops"][kind] += 1
    ids = [ObjectId(k) for k in users if ObjectId.is_valid(k)]
    names = {str(x["_id"]): x async for x in db.users.find({"_id": {"$in": ids}}, {"full_name": 1})}
    out = []
    for k, u in users.items():
        if u["count"] < min_ops:
            continue
        u["full_name"] = (names.get(k) or {}).get("full_name") or u["username"]
        u["areas"] = [{"key": a, "label": AREAS[a][0], "count": n} for a, n in sorted(u["areas"].items(), key=lambda x: -x[1])]
        out.append(u)
    out.sort(key=lambda u: -u["count"])
    return {"days": days, "users": out}


@router.get("/admin/change-watch/user")
async def change_watch_user(user_id: str = "", username: str = "", days: int = 7, area: str = "", current_user: dict = Depends(get_current_user)):
    """تفصيل عمليات مستخدم واحد: ماذا فعل، على أي عنصر، وما القيم التي أرسلها"""
    _admin(current_user)
    db = get_db()
    q = {**_base_q(days), **({"user_id": user_id} if user_id else {"username": username})}
    if area in AREAS:
        q["entity_type"] = {"$in": list(AREAS[area][1])}
    logs = await db.activity_logs.find(q).sort("timestamp", -1).to_list(600)
    names = await _labels(db, set().union(*[_ids(x) for x in logs]) if logs else set())
    return {"items": [_describe(x, names) for x in logs], "truncated": len(logs) == 600}


async def _checks(db, logs: list) -> tuple:
    """فحص الحالة الفعلية الآن لما مسّه المستخدم — كل ملاحظة معها حل ثابت"""
    from services import schedule_scope as _ss
    from . import weekly_schedule as W
    touched = set()
    for log in logs:
        touched.update(HEX.findall(f"{log.get('entity_id') or ''} {(log.get('details') or {}).get('path') or ''}"))
    oids = [ObjectId(x) for x in touched]
    slots = await db.weekly_schedule.find({"_id": {"$in": oids}}).to_list(None)
    lect_c = {x["course_id"] async for x in db.lectures.find({"_id": {"$in": oids}}, {"course_id": 1}) if x.get("course_id")}
    cids = {x for x in touched | lect_c | {s.get("course_id") for s in slots} if x and ObjectId.is_valid(str(x))}
    cq = {"_id": {"$in": [ObjectId(x) for x in cids]}, "is_deleted": {"$ne": True}}
    if _ss.current():
        cq["semester_id"] = _ss.current()
    courses = await db.courses.find(cq).to_list(None)
    deps = {s.get("department_id") for s in slots} | {c.get("department_id") for c in courses}
    deps.discard(None)
    dn = {str(d["_id"]): d.get("name", "") async for d in db.departments.find({"_id": {"$in": [ObjectId(x) for x in deps if ObjectId.is_valid(str(x))]}}, {"name": 1})}
    out = []

    def add(sev, area, text, fix):
        out.append({"severity": sev, "area": area, "text": text, "fix": fix})

    for dep in deps:
        try:
            c = await W.get_schedule_conflicts(faculty_id=None, department_id=dep, level=None, section=None, teacher_id=None, semester_id=None, current_user={"role": "admin", "id": ""})
        except Exception:  # noqa: BLE001
            continue
        for k, lab in (("section_conflicts", "شعبة"), ("teacher_conflicts", "مدرس"), ("room_conflicts", "قاعة")):
            if c.get(k):
                days = "، ".join(sorted({f"{x.get('day')} ف{x.get('slot_number')}" for x in c[k]})[:6])
                add("high", "الجدول الأسبوعي", f"قسم {dn.get(dep, '')}: {len(c[k])} تعارض {lab} قائم الآن ({days})",
                    "افتح الجدول الأسبوعي للقسم، فلافتة التعارضات تعرضها؛ انقل إحدى المحاضرتين أو غيّر القاعة/المدرس")
    today = datetime.now(timezone(timedelta(hours=3))).strftime("%Y-%m-%d")
    none = {"$or": [{"group": {"$exists": False}}, {"group": None}, {"group": ""}]}
    for c in courses:
        cid, nm = str(c["_id"]), f"«{c.get('name', '')}» ({dn.get(c.get('department_id'), '')} م{c.get('level')}{' ' + c['section'] if c.get('section') else ''})"
        groups = c.get("groups") or []
        if not c.get("teacher_id") and not (groups and all(g.get("teacher_id") for g in groups)):
            add("high", "المقررات", f"{nm} بلا مدرس", "أسند مدرساً من صفحة المقررات (زر «إسناد معلم») أو عيّن قائداً لكل مجموعة")
        n_slots = await db.weekly_schedule.count_documents({"course_id": cid})
        if n_slots and not await db.lectures.count_documents({"course_id": cid, "date": {"$gte": today}}):
            add("high", "المحاضرات", f"{nm} له {n_slots} خانة في الجدول الأسبوعي ولا محاضرات قادمة مولَّدة", "ولّد المحاضرات من صفحة المقرر أو من زر التوليد في الجدول الأسبوعي")
        n_en = await db.enrollments.count_documents({"course_id": cid})
        if not n_en:
            add("medium", "التسجيل", f"{nm} بلا طلاب مسجَّلين", "من صفحة المقررات: القائمة ← «تسجيل تلقائي للكل» للقسم")
        elif groups:
            n_free = await db.enrollments.count_documents({"course_id": cid, **none})
            if n_free:
                add("medium", "المجموعات", f"{nm}: {n_free} طالب من {n_en} بلا مجموعة", "من صفحة المقررات: القائمة ← «توزيع الطلاب على المجموعات (من الفصل السابق)»، أو وزّعهم من صفحة طلاب المقرر")
    gone = [log for log in logs if "delete" in str(log.get("action") or "") and AREA_OF.get(log.get("entity_type")) in ("courses", "schedule", "lectures", "students", "access")]
    if gone:
        add("info", "حذف", f"{len(gone)} عملية حذف (مقررات/خانات/محاضرات/طلاب/مستخدمون) — آخرها: {_text(gone[0]) or gone[0].get('action_ar', '')}",
            "راجع قائمة العمليات أدناه؛ ما حُذف من رفع الجدول يُستعاد بـ«تراجع» الدفعة، وغيره يُعاد إنشاؤه يدوياً")
    hot = [log for log in logs if AREA_OF.get(log.get("entity_type")) == "grades" and SENSITIVE.search(str(log.get("action") or ""))]
    if hot:
        add("medium", "الدرجات والنتائج", f"{len(hot)} عملية حساسة على الدرجات (فتح/إعادة فتح/مسح/إخفاء/حذف)", "تحقق أن كل كشف أُعيد قفله واعتماده بعد التعديل من شاشة رصد الدرجات")
    acc = [log for log in logs if AREA_OF.get(log.get("entity_type")) == "access"]
    if acc:
        add("info", "الصلاحيات", f"{len(acc)} تعديل على المستخدمين أو الأدوار أو الصلاحيات المتقدمة", "راجع من صفحة المستخدمين أن الصلاحيات الممنوحة مقصودة")
    out.sort(key=lambda x: {"high": 0, "medium": 1, "info": 2}[x["severity"]])
    return out, {"courses": len(courses), "slots": len(slots), "departments": len(deps)}


async def _explain(db, name: str, summary: dict, findings: list) -> tuple:
    """شرح بالذكاء الاصطناعي مبني على نتائج الفحص فقط — إن تعذّر تبقى النتائج كما هي"""
    try:
        from .assistant import _build_chat, get_settings
        from emergentintegrations.llm.chat import UserMessage
        st = await get_settings(db)
        chat = _build_chat(st, str(uuid.uuid4()), "أنت مراجع لنظام إدارة جامعي. تكتب للمدير بالعربية بإيجاز ووضوح. لا تذكر أي شيء غير موجود في البيانات المعطاة ولا تخمّن.", timeout=90)
        prompt = ("هذه تعديلات مستخدم خلال فترة ونتائج فحص النظام لأثرها الآن. اكتب: (1) حكماً من جملة واحدة: هل عمله سليم أم يحتاج تصحيحاً، "
                  "(2) أهم المشاكل مرتبة بالخطورة، (3) خطوات الحل بالترتيب مستخدماً الحلول المعطاة فقط. إن لم توجد ملاحظات فقل ذلك في جملة. بلا مقدمات.\n"
                  + json.dumps({"user": name, "activity": summary, "findings": findings[:25]}, ensure_ascii=False))
        return str(await chat.send_message(UserMessage(text=prompt))).strip(), ""
    except HTTPException as e:
        return "", str(e.detail)
    except Exception as e:  # noqa: BLE001
        return "", f"تعذّر شرح الذكاء الاصطناعي: {str(e)[:150]}"


class AnalyzeIn(BaseModel):
    user_id: str = ""
    username: str = ""
    days: int = 7
    explain: bool = True


@router.post("/admin/change-watch/analyze")
async def change_watch_analyze(data: AnalyzeIn, current_user: dict = Depends(get_current_user)):
    _admin(current_user)
    db = get_db()
    who = {"user_id": data.user_id} if data.user_id else {"username": data.username}
    logs = await db.activity_logs.find({**who, **_base_q(data.days)}).sort("timestamp", -1).to_list(5000)
    if not logs:
        raise HTTPException(status_code=404, detail="لا تعديلات مؤثرة لهذا المستخدم في الفترة")
    findings, scope = await _checks(db, logs)
    areas: dict = {}
    for log in logs:
        a = AREAS[AREA_OF[log["entity_type"]]][0]
        areas[a] = areas.get(a, 0) + 1
    u = await db.users.find_one({"_id": ObjectId(data.user_id)}, {"full_name": 1}) if ObjectId.is_valid(data.user_id) else None
    name = (u or {}).get("full_name") or logs[0].get("username") or ""
    summary = {"days": data.days, "total": len(logs), "by_area": areas, "checked": scope}
    ai, ai_error = await _explain(db, name, summary, findings) if data.explain else ("", "")
    verdict = "high" if any(f["severity"] == "high" for f in findings) else "medium" if any(f["severity"] == "medium" for f in findings) else "ok"
    return {"user": name, "summary": summary, "verdict": verdict, "findings": findings, "ai": ai, "ai_error": ai_error}

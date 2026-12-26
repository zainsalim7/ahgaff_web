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


@router.get("/admin/change-watch")
async def change_watch(days: int = 7, current_user: dict = Depends(get_current_user)):
    """المستخدمون النشطون خلال الفترة وتعديلاتهم المؤثرة مجمّعة حسب المجال"""
    _admin(current_user)
    db = get_db()
    q = {"timestamp": {"$gte": _since(days)}, "entity_type": {"$in": list(AREA_OF)}}
    users: dict = {}
    async for log in db.activity_logs.find(q).sort("timestamp", -1).limit(20000):
        key = str(log.get("user_id") or log.get("username") or "")
        if not key:
            continue
        u = users.setdefault(key, {"user_id": str(log.get("user_id") or ""), "username": log.get("username") or "", "role": log.get("user_role") or "",
                                   "count": 0, "sensitive": 0, "last": _iso(log.get("timestamp")), "areas": {}, "items": []})
        area = AREA_OF[log["entity_type"]]
        u["count"] += 1
        u["areas"][area] = u["areas"].get(area, 0) + 1
        hot = bool(SENSITIVE.search(str(log.get("action") or "")))
        u["sensitive"] += hot
        if len(u["items"]) < 40:
            u["items"].append({"at": _iso(log.get("timestamp")), "area": AREAS[area][0], "action": log.get("action_ar") or log.get("action") or "", "text": _text(log), "sensitive": hot})
    ids = [ObjectId(k) for k in users if ObjectId.is_valid(k)]
    names = {str(x["_id"]): x async for x in db.users.find({"_id": {"$in": ids}}, {"full_name": 1, "is_active": 1})}
    out = []
    for k, u in users.items():
        u["full_name"] = (names.get(k) or {}).get("full_name") or u["username"]
        u["areas"] = [{"key": a, "label": AREAS[a][0], "count": n} for a, n in sorted(u["areas"].items(), key=lambda x: -x[1])]
        out.append(u)
    out.sort(key=lambda u: (-u["sensitive"], -u["count"]))
    return {"days": days, "users": out}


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
    logs = await db.activity_logs.find({**who, "timestamp": {"$gte": _since(data.days)}, "entity_type": {"$in": list(AREA_OF)}}).sort("timestamp", -1).to_list(5000)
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

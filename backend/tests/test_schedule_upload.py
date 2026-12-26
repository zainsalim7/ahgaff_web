"""رفع البرنامج الأسبوعي: قراءة → مطابقة → تعارضات وبدائل → تفضيلات بموافقة → اعتماد → تراجع (بيانات معزولة تُنظَّف)"""
import io
import os
import time

import pytest
import requests
from bson import ObjectId
from openpyxl import Workbook
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
TAG = "SUPTEST"


def _clean():
    deps = [str(d["_id"]) for d in db.departments.find({"code": TAG})]
    cids = [str(c["_id"]) for c in db.courses.find({"department_id": {"$in": deps}})]
    tids = [str(t["_id"]) for t in db.teachers.find({"seed_tag": TAG})]
    db.weekly_schedule.delete_many({"department_id": {"$in": deps}})
    db.teaching_loads.delete_many({"course_id": {"$in": cids}})
    db.courses.delete_many({"department_id": {"$in": deps}})
    db.curriculum_courses.delete_many({"department_id": {"$in": deps}})
    db.teacher_preferences.delete_many({"teacher_id": {"$in": tids}})
    db.teachers.delete_many({"seed_tag": TAG})
    db.rooms.delete_many({"seed_tag": TAG})
    db.schedule_upload_aliases.delete_many({"seed_tag": TAG})
    for b in db.schedule_upload_batches.find({"filename": {"$regex": TAG}}):
        db.schedule_upload_aliases.delete_many({"faculty_id": b["faculty_id"], "raw": {"$regex": TAG}})
    db.schedule_upload_batches.delete_many({"filename": {"$regex": TAG}})
    db.departments.delete_many({"code": TAG})


@pytest.fixture(scope="module")
def ctx():
    _clean()
    sem = db.semesters.find_one({"status": "active"})
    fac = str(db.faculties.find_one({})["_id"])
    dep = str(db.departments.insert_one({"name": f"قسم {TAG}", "code": TAG, "faculty_id": fac}).inserted_id)
    t = {n: str(db.teachers.insert_one({"full_name": n, "is_active": True, "seed_tag": TAG, "faculty_id": fac}).inserted_id)
         for n in (f"د/ علي صالح عبدالقادر {TAG}", f"أ/ عمر محمد {TAG}", f"أ/ حسن سالم {TAG}")}
    r = {n: str(db.rooms.insert_one({"name": n, "faculty_id": fac, "is_active": True, "seed_tag": TAG}).inserted_id) for n in (f"قاعة {TAG} 901", f"قاعة {TAG} 902")}
    c = {}
    for name, sec in ((f"فقه {TAG} - 1", "أ"), (f"نحو {TAG}", "أ"), (f"فقه {TAG} - 1", "ب"), (f"نحو {TAG}", "ب")):
        c[(name, sec)] = str(db.courses.insert_one({"name": name, "code": TAG, "department_id": dep, "faculty_id": fac, "level": 1, "section": sec, "semester_id": str(sem["_id"]),
                                                    "is_active": True, "credit_hours": 3, "teacher_id": None}).inserted_id)
    db.curriculum_courses.insert_one({"name": f"أصول {TAG}", "code": TAG + "C", "department_id": dep, "faculty_id": fac, "level": 1, "term": sem.get("term"), "is_active": True, "credit_hours": 2})
    tok = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()
    h = {"Authorization": "Bearer " + (tok.get("access_token") or tok.get("token"))}
    yield {"fac": fac, "dep": dep, "t": t, "r": r, "c": c, "h": h, "sem": str(sem["_id"])}
    _clean()


def _book(sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for title, sec, cells in sheets:
        ws = wb.create_sheet(title)
        for i, (k, v) in enumerate((("القسم", f"قسم {TAG}"), ("المستوى", "الأول"), ("الشعبة", sec)), 1):
            ws.cell(row=i, column=1, value=k)
            ws.cell(row=i, column=2, value=v)
        for j, v in enumerate(("اليوم", "الأولى 8:00–9:30", "الثانية 9:45–11:15", "الثالثة 11:40–1:10"), 1):
            ws.cell(row=5, column=j, value=v)
        for i, d in enumerate(("السبت", "الأحد", "الاثنين"), 6):
            ws.cell(row=i, column=1, value=d)
            for j in (2, 3, 4):
                if (d, j - 1) in cells:
                    ws.cell(row=i, column=j, value="\n".join(cells[(d, j - 1)]))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _get(ctx, bid):
    r = requests.get(f"{API}/schedule-upload/batches/{bid}", headers=ctx["h"])
    assert r.status_code == 200, r.text
    return r.json()


def _wait(ctx, bid, status):
    for _ in range(60):
        d = _get(ctx, bid)
        if d["status"] == status:
            return d
        time.sleep(1)
    raise AssertionError(d["status"])


def test_template(ctx):
    r = requests.get(f"{API}/schedule-upload/template", headers=ctx["h"], params={"faculty_id": ctx["fac"], "department_id": ctx["dep"]})
    assert r.status_code == 200 and len(r.content) > 3000


def test_full_flow(ctx):
    T1, T2, T3 = f"د/ علي صالح {TAG}", f"أ/ عمر محمد {TAG}", f"أ/ حسن سالم {TAG}"  # T1 اسم ثلاثي والنظام رباعي
    R1, R2 = f"قاعة {TAG} 901", f"قاعة {TAG} 902"
    a = {("السبت", 1): [f"فقه {TAG} -1", T1, R1],            # اختلاف مسافة في اسم المقرر → مطابقة تلقائية
         ("السبت", 3): [f"نحو {TAG}", T2, R1],               # وقت يخالف وقت الفترة → تثبيت
         ("الأحد", 1): [f"أصول {TAG}", T3, R2],              # في الخطة وغير مولَّد
         ("الاثنين", 2): [f"النحو {TAG}", T2, R2]}            # اسم مقرر غير مطابق
    b = {("السبت", 1): [f"نحو {TAG}", T1, R2],               # تعارض مدرس مع شعبة أ
         ("الأحد", 2): [f"فقه {TAG} - 1", T3, R1]}
    db.teacher_preferences.insert_one({"teacher_id": ctx["t"][T3], "max_daily_lectures": 3, "unavailable_periods": [{"day": "الأحد", "slot_number": 2}], "unavailable_days": [], "unavailable_slots": []})
    f = {"file": (f"{TAG}.xlsx", _book([("م1 أ", "أ", a), ("م1 ب", "ب", b)]), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    r = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files=f)
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    assert r.json()["rows"] == 6
    d = _get(ctx, bid)
    assert [s["department_id"] for s in d["sheets"]] == [ctx["dep"]] * 2 and [s["section"] for s in d["sheets"]] == ["أ", "ب"]
    names = {(n["kind"], n["raw"]): n for n in d["names"]}
    assert names[("teacher", T1)]["status"] == "suggest" and names[("teacher", T1)]["suggestion"]["id"] == ctx["t"][f"د/ علي صالح عبدالقادر {TAG}"]
    assert ("course", f"النحو {TAG}") in names and ("course", f"فقه {TAG} -1") not in names
    assert len(d["missing"]) == 1 and not d["can_commit"]
    third = next(x for x in d["rows"] if x["day"] == "السبت" and x["slot_number"] == 3)
    assert third["time"] == "11:40–13:10" and third["notes"]
    # تأكيد الأسماء
    cn = names[("course", f"النحو {TAG}")]
    r = requests.post(f"{API}/schedule-upload/batches/{bid}/names", headers=ctx["h"], json={"items": [
        {"kind": "teacher", "raw": T1, "target": names[("teacher", T1)]["suggestion"]["id"]},
        {"kind": "course", "raw": cn["raw"], "ctx": cn["ctx"], "target": f"نحو {TAG}"}]})
    assert r.status_code == 200, r.text
    # توليد المقرر الناقص من الخطة
    r = requests.post(f"{API}/schedule-upload/batches/{bid}/generate-offerings", headers=ctx["h"])
    assert r.status_code == 200 and r.json()["created"] == 1, r.text
    d = _get(ctx, bid)
    assert not d["names"] and not d["missing"]
    # تعارض المدرس بين الشعبتين مع بدائل
    assert len(d["conflicts"]) == 2 and all(any("مدرس" in m for m in c["messages"]) for c in d["conflicts"])
    cb = next(c for c in d["conflicts"] if "شعبة ب" in c["label"])
    assert cb["cells"] and {"day": "السبت", "slot_number": 2} == {k: cb["cells"][0][k] for k in ("day", "slot_number")}
    r = requests.post(f"{API}/schedule-upload/batches/{bid}/commit", headers=ctx["h"])
    assert r.status_code == 409
    r = requests.put(f"{API}/schedule-upload/batches/{bid}/rows/{cb['i']}", headers=ctx["h"], json={"day": "السبت", "slot_number": 2})
    assert r.status_code == 200
    d = _get(ctx, bid)
    assert not d["conflicts"] and d["counts"]["blocked"] == 0
    # تفضيل المدرس: حالة تنتظر موافقة منفردة
    assert d["counts"]["warn"] == 1 and len(d["cases"]) == 1 and d["cases"][0]["key"].startswith("unavail:")
    assert requests.post(f"{API}/schedule-upload/batches/{bid}/commit", headers=ctx["h"]).status_code == 409
    assert requests.post(f"{API}/schedule-upload/batches/{bid}/ack", headers=ctx["h"], json={"key": d["cases"][0]["key"]}).status_code == 200
    d = _get(ctx, bid)
    assert d["can_commit"] and d["counts"]["ok"] == 6
    r = requests.post(f"{API}/schedule-upload/batches/{bid}/commit", headers=ctx["h"])
    assert r.status_code == 200, r.text
    d = _wait(ctx, bid, "committed")
    assert d["results"]["created"] == 6 and not d["results"]["failed"], d["results"]
    slots = list(db.weekly_schedule.find({"department_id": ctx["dep"]}))
    assert len(slots) == 6 and all(s.get("semester_id") == ctx["sem"] for s in slots)
    s3 = next(s for s in slots if s["day"] == "السبت" and s["slot_number"] == 3)
    assert (s3["actual_start_time"], s3["actual_end_time"]) == ("11:40", "13:10")
    assert db.courses.find_one({"_id": ObjectId(ctx["c"][(f"فقه {TAG} - 1", "أ")])})["teacher_id"] == ctx["t"][f"د/ علي صالح عبدالقادر {TAG}"]
    assert d["counts"]["exists"] == 6
    # إعادة رفع الملف نفسه: الأسماء محفوظة ولا شيء جديد
    r = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files=f)
    d2 = _get(ctx, r.json()["id"])
    assert not d2["names"] and d2["counts"]["exists"] == 5 and not d2["can_commit"]
    # تراجع
    assert requests.post(f"{API}/schedule-upload/batches/{bid}/rollback", headers=ctx["h"]).status_code == 200
    d = _wait(ctx, bid, "rolled_back")
    assert db.weekly_schedule.count_documents({"department_id": ctx["dep"]}) == 0
    assert db.courses.count_documents({"department_id": ctx["dep"], "upload_batch_id": bid, "is_deleted": True}) == 1


def test_permission(ctx):
    r = requests.get(f"{API}/schedule-upload/batches", params={"faculty_id": ctx["fac"]})
    assert r.status_code in (401, 403)


def test_new_course_from_file(ctx):
    """مقرر ليس في الخطة: قرار «أضفه كمقرر جديد» ← يُنشأ موسوماً من الاستيراد بساعات الجدول ← التراجع يحذفه"""
    tn, rn, name = f"أ/ حسن سالم {TAG}", f"قاعة {TAG} 902", f"مقرر مستجد {TAG}"
    xl = _book([(f"ج {TAG}", "ج", {("الأحد", 3): [name, tn, rn], ("الاثنين", 3): [name, tn, rn]})])
    r = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-new.xlsx", xl)})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    S = f"{API}/schedule-upload/smart/{bid}"
    v = requests.get(S, headers=ctx["h"]).json()
    d = next(x for x in v["decisions"] if x["type"] == "name" and x["kind"] == "course")
    assert d["hours"] == 3 and v["counts"]["ready"] == 0  # 2 × 90 دقيقة
    assert requests.post(f"{S}/build", headers=ctx["h"], json={}).status_code == 409
    assert requests.post(f"{S}/course", headers=ctx["h"], json={"raw": d["raw"], "ctx": d["ctx"], "action": "new", "hours": 2}).status_code == 200
    v = requests.get(S, headers=ctx["h"]).json()
    assert v["counts"]["to_create"] == 1 and v["counts"]["ready"] == 2 and v["new"][0]["hours"] == 2
    assert not [x for x in v["decisions"] if x["type"] == "name" and x["kind"] == "course"]
    assert db.courses.count_documents({"department_id": ctx["dep"], "name": name}) == 0  # لا كتابة قبل البناء
    requests.post(f"{S}/course", headers=ctx["h"], json={"raw": d["raw"], "ctx": d["ctx"], "action": "undo"})
    assert requests.get(S, headers=ctx["h"]).json()["counts"]["to_create"] == 0
    requests.post(f"{S}/course", headers=ctx["h"], json={"raw": d["raw"], "ctx": d["ctx"], "action": "new", "hours": 2})
    r = requests.post(f"{S}/build", headers=ctx["h"], json={})
    assert r.status_code == 200 and r.json()["added"] == 1, r.text
    assert _wait(ctx, bid, "committed")["results"]["created"] == 2
    c = db.courses.find_one({"department_id": ctx["dep"], "name": name})
    assert c["created_from_import"] and not c.get("curriculum_course_id") and c["credit_hours"] == 2 and c["section"] == "ج" and c["code"].startswith("IMP-") and c["teacher_id"] == ctx["t"][tn]
    assert db.curriculum_courses.count_documents({"department_id": ctx["dep"], "name": name}) == 0
    lst = requests.get(f"{API}/courses", headers=ctx["h"], params={"department_id": ctx["dep"]}).json()
    assert next(x for x in (lst if isinstance(lst, list) else lst.get("courses") or lst.get("items")) if x["id"] == str(c["_id"]))["source"] == "import"
    requests.post(f"{API}/schedule-upload/batches/{bid}/rollback", headers=ctx["h"])
    _wait(ctx, bid, "rolled_back")
    assert db.courses.find_one({"_id": c["_id"]})["is_deleted"] and db.weekly_schedule.count_documents({"course_id": str(c["_id"])}) == 0


def test_shared_lecture_from_file(ctx):
    """خانتان لشعبتين بالمدرس والقاعة والوقت نفسه: يُسأل «مشتركة؟» بدل التعارض ← نعم = خانة مشتركة على مقرر الأساس"""
    T1, R1, name = f"د/ علي صالح {TAG}", f"قاعة {TAG} 901", f"فقه {TAG} - 1"
    cell = {("الاثنين", 1): [name, T1, R1]}
    xl = _book([("م1 أ", "أ", cell), ("م1 ب", "ب", cell)])
    r = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-share.xlsx", xl)})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    S = f"{API}/schedule-upload/smart/{bid}"
    v = requests.get(S, headers=ctx["h"]).json()
    sh = [x for x in v["decisions"] if x["type"] == "share"]
    assert len(sh) == 1 and len(sh[0]["members"]) == 2 and sh[0]["same_room"] and sh[0]["same_name"], v["decisions"]
    assert not [x for x in v["decisions"] if x["type"] == "conflict"] and v["counts"]["ready"] == 0
    prim = sh[0]["members"][0]["i"]
    requests.post(f"{S}/share", headers=ctx["h"], json={"key": sh[0]["key"], "yes": False})
    v = requests.get(S, headers=ctx["h"]).json()
    assert len([x for x in v["decisions"] if x["type"] == "conflict"]) == 2 and not v["shared"]  # «لا» = التعارض كما كان
    requests.post(f"{S}/share", headers=ctx["h"], json={"key": sh[0]["key"], "yes": True, "primary": prim})
    v = requests.get(S, headers=ctx["h"]).json()
    for d in [x for x in v["decisions"] if x["type"] == "case"]:
        requests.post(f"{API}/schedule-upload/batches/{bid}/ack", headers=ctx["h"], json={"key": d["key"], "on": True})
    v = requests.get(S, headers=ctx["h"]).json()
    assert len(v["shared"]) == 1 and v["counts"]["ready"] == 2 and not [x for x in v["decisions"] if x["type"] in ("conflict", "share")], v["decisions"]
    r = requests.post(f"{S}/build", headers=ctx["h"], json={})
    assert r.status_code == 200, r.text
    res = _wait(ctx, bid, "committed")["results"]
    assert res["created"] == 2 and not res["failed"], res
    cid = ctx["c"][(name, "أ")]
    slots = list(db.weekly_schedule.find({"department_id": ctx["dep"], "day": "الاثنين", "slot_number": 1}))
    assert len(slots) == 2 and {s["course_id"] for s in slots} == {cid} and len({s["merge_group_id"] for s in slots}) == 1 and {s["section"] for s in slots} == {"أ", "ب"}
    assert [l["section"] for l in db.courses.find_one({"_id": ObjectId(cid)})["shared_links"]] == ["ب"]
    # إعادة رفع الملف نفسه بلا تعديل: كل الخانات «موجودة» ولا قرار ولا كتابة
    r2 = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-share2.xlsx", xl)}).json()["id"]
    v2 = requests.get(f"{API}/schedule-upload/smart/{r2}", headers=ctx["h"]).json()
    assert v2["counts"]["exists"] == 2 and v2["counts"]["ready"] == 0 and not v2["decisions"], v2
    assert requests.post(f"{API}/schedule-upload/smart/{r2}/build", headers=ctx["h"], json={}).status_code == 400
    requests.post(f"{API}/schedule-upload/batches/{bid}/rollback", headers=ctx["h"])
    _wait(ctx, bid, "rolled_back")
    assert db.weekly_schedule.count_documents({"department_id": ctx["dep"], "day": "الاثنين", "slot_number": 1}) == 0


def test_join_existing_shared(ctx):
    """ملف لشعبة ب يطابق خانة قائمة لشعبة أ: «نعم» = تنضم ب للخانة القائمة؛ التراجع يحذف ب فقط"""
    T1, R1, name = f"د/ علي صالح {TAG}", f"قاعة {TAG} 901", f"فقه {TAG} - 1"
    cell = {("الاثنين", 1): [name, T1, R1]}
    q = {"department_id": ctx["dep"], "day": "الاثنين", "slot_number": 1}

    def up(sec, fn):
        bid = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-{fn}.xlsx", _book([(f"م1 {sec}", sec, cell)]))}).json()["id"]
        S = f"{API}/schedule-upload/smart/{bid}"
        for d in [x for x in requests.get(S, headers=ctx["h"]).json()["decisions"] if x["type"] == "case"]:
            requests.post(f"{API}/schedule-upload/batches/{bid}/ack", headers=ctx["h"], json={"key": d["key"], "on": True})
        return bid, S

    b1, S1 = up("أ", "j1")
    assert requests.post(f"{S1}/build", headers=ctx["h"], json={}).status_code == 200
    _wait(ctx, b1, "committed")
    old = db.weekly_schedule.find_one(q)
    b2, S2 = up("ب", "j2")
    v = requests.get(S2, headers=ctx["h"]).json()
    sh = [x for x in v["decisions"] if x["type"] == "share"]
    assert len(sh) == 1 and sh[0]["existing"]["course"] == name and not [x for x in v["decisions"] if x["type"] == "conflict"], v["decisions"]
    requests.post(f"{S2}/share", headers=ctx["h"], json={"key": sh[0]["key"], "yes": True})
    for d in [x for x in requests.get(S2, headers=ctx["h"]).json()["decisions"] if x["type"] == "case"]:
        requests.post(f"{API}/schedule-upload/batches/{b2}/ack", headers=ctx["h"], json={"key": d["key"], "on": True})
    r = requests.post(f"{S2}/build", headers=ctx["h"], json={})
    assert r.status_code == 200, r.text
    assert _wait(ctx, b2, "committed")["results"]["created"] == 1
    slots = list(db.weekly_schedule.find(q))
    assert len(slots) == 2 and len({s["merge_group_id"] for s in slots}) == 1 and {s["course_id"] for s in slots} == {old["course_id"]} and {s["section"] for s in slots} == {"أ", "ب"}
    requests.post(f"{API}/schedule-upload/batches/{b2}/rollback", headers=ctx["h"])
    _wait(ctx, b2, "rolled_back")
    left = list(db.weekly_schedule.find(q))
    assert len(left) == 1 and left[0]["_id"] == old["_id"] and not left[0].get("merge_group_id") and left[0]["section"] == "أ"
    assert not db.courses.find_one({"_id": ObjectId(old["course_id"])}).get("shared_links")
    requests.post(f"{API}/schedule-upload/batches/{b1}/rollback", headers=ctx["h"])
    _wait(ctx, b1, "rolled_back")


def _smart(ctx, sheets, fn, mode=None):
    bid = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-{fn}.xlsx", _book(sheets))}).json()["id"]
    S = f"{API}/schedule-upload/smart/{bid}"
    if mode:
        assert requests.post(f"{S}/mode", headers=ctx["h"], json={"mode": mode}).status_code == 200
    return bid, S


def _view(ctx, bid, S):
    for d in [x for x in requests.get(S, headers=ctx["h"]).json()["decisions"] if x["type"] == "case"]:
        requests.post(f"{API}/schedule-upload/batches/{bid}/ack", headers=ctx["h"], json={"key": d["key"], "on": True})
    return requests.get(S, headers=ctx["h"]).json()


def _cells(ctx, sec=None):
    q = {"department_id": ctx["dep"], **({"section": sec} if sec else {})}
    return sorted((s["section"], s["day"], s["slot_number"]) for s in db.weekly_schedule.find(q))


def test_update_mode(ctx):
    """تحديث جدول قائم: سؤال الوضع ← الفروقات ← تأكيد المسح ← المحاضرات المستقبلية تُحذف ← التراجع يعيد الممسوح"""
    from datetime import date, timedelta
    T1, T2, R1, R2 = f"د/ علي صالح {TAG}", f"أ/ عمر محمد {TAG}", f"قاعة {TAG} 901", f"قاعة {TAG} 902"
    fq, nh = f"فقه {TAG} - 1", f"نحو {TAG}"
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})
    b1, S1 = _smart(ctx, [("م1 أ", "أ", {("السبت", 1): [fq, T1, R1], ("الأحد", 1): [nh, T2, R2]})], "u1")
    v = _view(ctx, b1, S1)
    assert not [d for d in v["decisions"] if d["type"] == "mode"]  # لا جدول قائم ← لا سؤال
    assert requests.post(f"{S1}/build", headers=ctx["h"], json={}).status_code == 200
    _wait(ctx, b1, "committed")
    assert _cells(ctx) == [("أ", "الأحد", 1), ("أ", "السبت", 1)]
    # «طلب تحديث»: الجدول القائم يُصدَّر في نموذج الأداة
    from openpyxl import load_workbook
    x = requests.get(f"{API}/schedule-upload/template", headers=ctx["h"], params={"faculty_id": ctx["fac"], "department_id": ctx["dep"], "with_schedule": True})
    assert x.status_code == 200
    txt = " ".join(str(c.value) for ws in load_workbook(io.BytesIO(x.content)).worksheets for row in ws.iter_rows() for c in row if c.value)
    assert fq in txt and nh in txt and R2 in txt
    old = db.weekly_schedule.find_one({"department_id": ctx["dep"], "day": "الأحد"})
    st = db.schedule_settings.find_one({"_id": f"faculty_{ctx['fac']}"}) or db.schedule_settings.find_one({"_id": "global"})
    start = old.get("actual_start_time") or next(s["start_time"] for s in st["time_slots"] if s["slot_number"] == 1)
    d0 = date.today() + timedelta(days=7)
    while d0.weekday() != 6:  # الأحد
        d0 += timedelta(days=1)
    lec = db.lectures.insert_one({"course_id": old["course_id"], "date": str(d0), "start_time": start, "end_time": "23:00", "status": "scheduled", "room": R2, "semester_id": ctx["sem"]}).inserted_id
    # الملف المعدَّل: النحو نُقل من الأحد إلى الاثنين
    b2, S2 = _smart(ctx, [("م1 أ", "أ", {("السبت", 1): [fq, T1, R1], ("الاثنين", 2): [nh, T2, R2]})], "u2")
    v = _view(ctx, b2, S2)
    assert [d["extra"] for d in v["decisions"] if d["type"] == "mode"] == [1] and not v["removals"]
    assert requests.post(f"{S2}/build", headers=ctx["h"], json={}).status_code == 409
    requests.post(f"{S2}/mode", headers=ctx["h"], json={"mode": "sync"})
    v = _view(ctx, b2, S2)
    assert len(v["removals"]) == 1 and v["removals"][0]["how"] == "delete" and v["impact"] == {"delete": 1, "keep": 0} and v["counts"]["exists"] == 1 and v["counts"]["ready"] == 1, v
    assert requests.post(f"{S2}/build", headers=ctx["h"], json={}).status_code == 409  # بلا تأكيد
    assert _cells(ctx) == [("أ", "الأحد", 1), ("أ", "السبت", 1)]
    r = requests.post(f"{S2}/build", headers=ctx["h"], json={"confirm_remove": True})
    assert r.status_code == 200, r.text
    res = _wait(ctx, b2, "committed")["results"]
    assert res["created"] == 1 and res["removed"] == 1 and not res["failed"], res
    assert _cells(ctx) == [("أ", "الاثنين", 2), ("أ", "السبت", 1)] and db.lectures.find_one({"_id": lec}) is None
    requests.post(f"{API}/schedule-upload/batches/{b2}/rollback", headers=ctx["h"])
    assert _wait(ctx, b2, "rolled_back")["status"] == "rolled_back"
    assert db.schedule_upload_batches.find_one({"_id": ObjectId(b2)})["rollback"]["restored"] == 1
    assert _cells(ctx) == [("أ", "الأحد", 1), ("أ", "السبت", 1)] and db.weekly_schedule.find_one({"_id": old["_id"]})
    # «أضف فقط» يبقى كما كان: لا مسح
    b3, S3 = _smart(ctx, [("م1 أ", "أ", {("الاثنين", 3): [nh, T2, R2]})], "u3", "add")
    v = _view(ctx, b3, S3)
    assert not v["removals"] and not [d for d in v["decisions"] if d["type"] == "mode"]
    requests.post(f"{API}/schedule-upload/batches/{b1}/rollback", headers=ctx["h"])
    _wait(ctx, b1, "rolled_back")


def test_update_shared_outside_file(ctx):
    """تحديث يصيب محاضرة مشتركة مع شعبة خارج الملف: يُسأل ← «افصل» يبقي الأخرى، «انقل الكل» ينقل الشعبتين"""
    T1, R1, fq = f"د/ علي صالح {TAG}", f"قاعة {TAG} 901", f"فقه {TAG} - 1"
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})
    cell = {("الاثنين", 1): [fq, T1, R1]}
    b0, S0 = _smart(ctx, [("م1 أ", "أ", cell), ("م1 ب", "ب", cell)], "x0")
    sh = next(d for d in _view(ctx, b0, S0)["decisions"] if d["type"] == "share")
    requests.post(f"{S0}/share", headers=ctx["h"], json={"key": sh["key"], "yes": True, "primary": sh["members"][0]["i"]})
    _view(ctx, b0, S0)
    assert requests.post(f"{S0}/build", headers=ctx["h"], json={}).status_code == 200
    _wait(ctx, b0, "committed")
    home = ctx["c"][(fq, "أ")]
    moved = [("م1 ب", "ب", {("الاثنين", 3): [fq, T1, R1]})]
    # (1) افصل ب فقط
    b1, S1 = _smart(ctx, moved, "x1", "sync")
    v = _view(ctx, b1, S1)
    xs = [d for d in v["decisions"] if d["type"] == "xshare"]
    assert len(xs) == 1 and xs[0]["moved_to"] == "الاثنين الفترة 3" and not xs[0]["all_blocked"] and not v["removals"], v["decisions"]
    assert requests.post(f"{S1}/build", headers=ctx["h"], json={"confirm_remove": True}).status_code == 409  # القرار أولاً
    requests.post(f"{S1}/mode", headers=ctx["h"], json={"key": xs[0]["key"], "choice": "detach"})
    v = _view(ctx, b1, S1)
    assert [r["how"] for r in v["removals"]] == ["unjoin"] and v["counts"]["ready"] == 1, v
    assert requests.post(f"{S1}/build", headers=ctx["h"], json={"confirm_remove": True}).status_code == 200
    _wait(ctx, b1, "committed")
    assert _cells(ctx) == [("أ", "الاثنين", 1), ("ب", "الاثنين", 3)]
    a = db.weekly_schedule.find_one({"department_id": ctx["dep"], "section": "أ"})
    bb = db.weekly_schedule.find_one({"department_id": ctx["dep"], "section": "ب"})
    assert not a.get("merge_group_id") and a["course_id"] == home and bb["course_id"] == ctx["c"][(fq, "ب")] and not bb.get("merge_group_id")
    requests.post(f"{API}/schedule-upload/batches/{b1}/rollback", headers=ctx["h"])
    _wait(ctx, b1, "rolled_back")
    two = list(db.weekly_schedule.find({"department_id": ctx["dep"]}))
    assert _cells(ctx) == [("أ", "الاثنين", 1), ("ب", "الاثنين", 1)] and len({s["merge_group_id"] for s in two}) == 1 and two[0]["merge_group_id"]
    # (2) انقل المحاضرة المشتركة كلها
    b2, S2 = _smart(ctx, moved, "x2", "sync")
    xs = [d for d in _view(ctx, b2, S2)["decisions"] if d["type"] == "xshare"]
    requests.post(f"{S2}/mode", headers=ctx["h"], json={"key": xs[0]["key"], "choice": "all"})
    v = _view(ctx, b2, S2)
    assert sorted(r["how"] for r in v["removals"]) == ["group", "group"] and v["counts"]["ready"] == 1, v
    assert requests.post(f"{S2}/build", headers=ctx["h"], json={"confirm_remove": True}).status_code == 200
    res = _wait(ctx, b2, "committed")["results"]
    assert not res["failed"], res
    two = list(db.weekly_schedule.find({"department_id": ctx["dep"]}))
    assert _cells(ctx) == [("أ", "الاثنين", 3), ("ب", "الاثنين", 3)] and {s["course_id"] for s in two} == {home} and len({s["merge_group_id"] for s in two}) == 1
    # (3) اتركها كما هي
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})


def test_slot_by_time_and_time_line_export(ctx):
    """ملف أعمدته ساعات بلا أسماء فترات: الخانة توضع في فترة النظام التي يبدأ فيها وقتها؛ وملف التحديث يكتب الوقت المخالف لرأس العمود"""
    st = db.schedule_settings.find_one({"_id": f"faculty_{ctx['fac']}"}) or db.schedule_settings.find_one({"_id": "global"})
    sl = sorted(st["time_slots"], key=lambda s: s["slot_number"])
    assert len(sl) >= 2
    mm = lambda t: int(t[:2]) * 60 + int(t[3:5])  # noqa: E731
    hm = lambda m: f"{m // 60:02d}:{m % 60:02d}"  # noqa: E731
    a2 = mm(sl[1]["start_time"])
    own = f"{hm(a2)}-{hm(a2 + 60)}"  # يبدأ مع الفترة الثانية وينتهي قبلها
    wb = Workbook()
    ws = wb.active
    for i, (k, v) in enumerate((("القسم", f"قسم {TAG}"), ("المستوى", "الأول"), ("الشعبة", "أ")), 1):
        ws.cell(row=i, column=1, value=k)
        ws.cell(row=i, column=2, value=v)
    hours = [mm(sl[0]["start_time"]) + 30 * k for k in range(8)]  # ثمانية أعمدة نصف ساعية بلا أسماء فترات
    ws.cell(row=5, column=1, value="اليوم")
    for j, h in enumerate(hours, 2):
        ws.cell(row=5, column=j, value=f"{hm(h)}-{hm(h + 30)}")
    ws.cell(row=6, column=1, value="الاثنين")
    col = next(j for j, h in enumerate(hours, 2) if h >= a2) if hours[-1] >= a2 else 9
    ws.cell(row=6, column=col, value=f"فقه {TAG} - 1\nد/ علي صالح {TAG}\nقاعة {TAG} 901\nالوقت: {own}")
    buf = io.BytesIO()
    wb.save(buf)
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})
    bid = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-time.xlsx", buf.getvalue())}).json()["id"]
    row = db.schedule_upload_batches.find_one({"_id": ObjectId(bid)})["rows"][0]
    assert row["slot_number"] == sl[1]["slot_number"] and col - 1 != sl[1]["slot_number"], (row, col)  # بالوقت لا بترتيب العمود
    S = f"{API}/schedule-upload/smart/{bid}"
    _view(ctx, bid, S)
    assert requests.post(f"{S}/build", headers=ctx["h"], json={}).status_code == 200
    assert not _wait(ctx, bid, "committed")["results"]["failed"]
    s = db.weekly_schedule.find_one({"department_id": ctx["dep"]})
    assert s["slot_number"] == sl[1]["slot_number"] and s["actual_start_time"] == hm(a2) and s["actual_end_time"] == hm(a2 + 60), s
    from openpyxl import load_workbook
    x = requests.get(f"{API}/schedule-upload/template", headers=ctx["h"], params={"faculty_id": ctx["fac"], "department_id": ctx["dep"], "with_schedule": True})
    out = load_workbook(io.BytesIO(x.content)).worksheets[0]
    assert out.sheet_view.rightToLeft
    txt = [str(c.value) for r in out.iter_rows() for c in r if c.value and f"فقه {TAG}" in str(c.value)]
    assert len(txt) == 1 and f"الوقت: {own}" in txt[0], txt
    # إعادة رفع ملف التحديث كما هو: لا فروقات
    b2 = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-time2.xlsx", x.content)}).json()["id"]
    requests.post(f"{API}/schedule-upload/smart/{b2}/mode", headers=ctx["h"], json={"mode": "sync"})
    v = requests.get(f"{API}/schedule-upload/smart/{b2}", headers=ctx["h"]).json()
    assert v["counts"]["exists"] == 1 and v["counts"]["ready"] == 0 and not v["removals"], v
    requests.post(f"{API}/schedule-upload/batches/{bid}/rollback", headers=ctx["h"])
    _wait(ctx, bid, "rolled_back")


def test_parallel_groups_in_one_cell(ctx):
    """خانة واحدة فيها محاضرتان متوازيتان لمجموعتين غير معرّفتين: قرار إنشاء المجموعات ← تُبنى خانتا مجموعات"""
    T1, T2, R1, R2 = f"د/ علي صالح {TAG}", f"أ/ عمر محمد {TAG}", f"قاعة {TAG} 901", f"قاعة {TAG} 902"
    fq, nh = f"فقه {TAG} - 1", f"نحو {TAG}"
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})
    cell = [fq, T1, R1, "مجموعة: A", "———", nh, T2, R2, "مجموعة: B"]
    bid, S = _smart(ctx, [("م1 أ", "أ", {("السبت", 2): cell})], "grp")
    rows = db.schedule_upload_batches.find_one({"_id": ObjectId(bid)})["rows"]
    assert [(r["course_raw"], r["group_raw"]) for r in rows] == [(fq, "A"), (nh, "B")]
    v = _view(ctx, bid, S)
    gs = [d for d in v["decisions"] if d["type"] == "groups"]
    assert len(gs) == 2 and v["counts"]["ready"] == 0, v["decisions"]
    for g in gs:
        assert requests.post(f"{S}/groups", headers=ctx["h"], json={"raw": g["raw"], "ctx": g["ctx"], "on": True}).status_code == 200
    v = _view(ctx, bid, S)
    assert not [d for d in v["decisions"] if d["type"] in ("groups", "conflict")] and len(v["new_groups"]) == 2 and v["counts"]["ready"] == 2, v
    assert not db.courses.find_one({"_id": ObjectId(ctx["c"][(fq, "أ")])}).get("groups")  # لا كتابة قبل البناء
    r = requests.post(f"{S}/build", headers=ctx["h"], json={})
    assert r.status_code == 200, r.text
    res = _wait(ctx, bid, "committed")["results"]
    assert res["created"] == 2 and not res["failed"], res
    slots = {s["course_id"]: s for s in db.weekly_schedule.find({"department_id": ctx["dep"], "day": "السبت", "slot_number": 2})}
    assert len(slots) == 2 and slots[ctx["c"][(fq, "أ")]]["group"] == "A" and slots[ctx["c"][(nh, "أ")]]["group"] == "B"
    g = db.courses.find_one({"_id": ObjectId(ctx["c"][(fq, "أ")])})["groups"]
    assert [(x["key"], x["name"], x["teacher_id"]) for x in g] == [("A", "A", slots[ctx["c"][(fq, "أ")]]["teacher_id"])]
    requests.post(f"{API}/schedule-upload/batches/{bid}/rollback", headers=ctx["h"])
    _wait(ctx, bid, "rolled_back")
    db.courses.update_many({"department_id": ctx["dep"]}, {"$unset": {"groups": ""}})


def test_free_slot_export_only(ctx):
    """خانة بلا مدرس ولا قاعة ← «خانة حرة»: لا تدخل الجدول الأسبوعي، وتظهر في التصدير وملف التحديث، والتراجع يزيلها"""
    from openpyxl import load_workbook
    T1, R1, fq, act = f"د/ علي صالح {TAG}", f"قاعة {TAG} 901", f"فقه {TAG} - 1", f"نشاط حر {TAG}"
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})
    db.schedule_free_slots.delete_many({"department_id": ctx["dep"]})
    bid, S = _smart(ctx, [("م1 أ", "أ", {("السبت", 1): [fq, T1, R1], ("الأحد", 2): [act]})], "free")
    v = _view(ctx, bid, S)
    nt = [d for d in v["decisions"] if d["type"] == "noteacher"]
    assert len(nt) == 1 and nt[0]["need_teacher"] and nt[0]["need_room"], v["decisions"]
    assert requests.post(f"{S}/rows", headers=ctx["h"], json={"rows": nt[0]["rows"], "free": True}).status_code == 200
    v = _view(ctx, bid, S)
    assert len(v["free"]) == 1 and v["counts"]["pending"] == 0 and v["counts"]["ready"] == 1, v
    assert requests.post(f"{S}/build", headers=ctx["h"], json={}).status_code == 200
    res = _wait(ctx, bid, "committed")["results"]
    assert res["created"] == 1 and res["free"] == 1
    assert _cells(ctx) == [("أ", "السبت", 1)]  # الجدول الأسبوعي لا يحويها
    assert db.courses.count_documents({"name": act}) == 0 and db.teachers.count_documents({"full_name": act}) == 0
    p = {"faculty_id": ctx["fac"], "department_id": ctx["dep"]}
    fl = requests.get(f"{API}/weekly-schedule/free-slots", headers=ctx["h"], params=p).json()
    assert [(f["title"], f["day"], f["slot_number"]) for f in fl] == [(act, "الأحد", 2)]
    txt = lambda r: " ".join(str(c.value) for ws in load_workbook(io.BytesIO(r.content)).worksheets for row in ws.iter_rows() for c in row if c.value)  # noqa: E731
    for url in ("export-combined/excel", "export-visual/excel"):
        r = requests.get(f"{API}/weekly-schedule/{url}", headers=ctx["h"], params=p)
        assert r.status_code == 200 and act in txt(r), url
    assert requests.get(f"{API}/weekly-schedule/export-visual/pdf", headers=ctx["h"], params=p).status_code == 200
    up = requests.get(f"{API}/schedule-upload/template", headers=ctx["h"], params={**p, "with_schedule": True})
    assert act in txt(up) and "خانة حرة" in txt(up)
    b2 = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-free2.xlsx", up.content)}).json()["id"]
    requests.post(f"{API}/schedule-upload/smart/{b2}/mode", headers=ctx["h"], json={"mode": "sync"})
    v2 = requests.get(f"{API}/schedule-upload/smart/{b2}", headers=ctx["h"]).json()
    assert v2["counts"]["exists"] == 1 and len(v2["free"]) == 1 and not v2["removals"] and not v2["decisions"], v2
    # محاضرة حقيقية في موقع الخانة الحرة ← الحرة كأنها لم تكن
    real = db.weekly_schedule.find_one({"department_id": ctx["dep"]})
    db.weekly_schedule.insert_one({**{k: v for k, v in real.items() if k not in ("_id", "merge_key")}, "day": "الأحد", "slot_number": 2, "teacher_id": None, "room_id": None})
    assert requests.get(f"{API}/weekly-schedule/free-slots", headers=ctx["h"], params=p).json() == []
    db.weekly_schedule.delete_one({"department_id": ctx["dep"], "day": "الأحد", "slot_number": 2})
    # إدارة يدوية
    r = requests.post(f"{API}/weekly-schedule/free-slots", headers=ctx["h"], json={**p, "level": 1, "section": "أ", "day": "الاثنين", "slot_number": 1, "title": "مكتبة", "note": "أمينة المكتبة"})
    assert r.status_code == 200 and requests.delete(f"{API}/weekly-schedule/free-slots/{r.json()['id']}", headers=ctx["h"]).status_code == 200
    assert requests.post(f"{API}/weekly-schedule/free-slots", headers=ctx["h"], json={**p, "level": 1, "section": "أ", "day": "السبت", "slot_number": 1, "title": "x"}).status_code == 400
    requests.post(f"{API}/schedule-upload/batches/{bid}/rollback", headers=ctx["h"])
    _wait(ctx, bid, "rolled_back")
    assert requests.get(f"{API}/weekly-schedule/free-slots", headers=ctx["h"], params=p).json() == []
    db.schedule_free_slots.delete_many({"department_id": ctx["dep"]})


def test_same_period_actual_time(ctx):
    """⏱ التعارض بالوقت الفعلي: محاضرتان في رقم الفترة نفسه بوقتين غير متداخلين مسموحتان، والمتداخلتان مرفوضتان"""
    tpl = requests.get(f"{API}/schedule-upload/template", headers=ctx["h"], params={"faculty_id": ctx["fac"]})
    st = db.schedule_settings.find_one({"_id": f"faculty_{ctx['fac']}"}) or db.schedule_settings.find_one({"_id": "global"})
    ts = sorted(st["time_slots"], key=lambda x: x["slot_number"])[0]
    h0, m0 = map(int, ts["start_time"].split(":"))
    hm = lambda d: f"{(h0 * 60 + m0 + d) // 60:02d}:{(h0 * 60 + m0 + d) % 60:02d}"  # noqa: E731
    t, r = list(ctx["t"].values())[0], list(ctx["r"].values())[0]
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})
    base = {"faculty_id": ctx["fac"], "department_id": ctx["dep"], "level": 1, "day": "الاثنين", "slot_number": ts["slot_number"], "teacher_id": t, "room_id": r}
    a = requests.post(f"{API}/weekly-schedule", headers=ctx["h"], json={**base, "section": "أ", "course_id": ctx["c"][(f"فقه {TAG} - 1", "أ")], "duration_minutes": 40})
    assert a.status_code == 200, a.text
    b = requests.post(f"{API}/weekly-schedule", headers=ctx["h"], json={**base, "section": "ب", "course_id": ctx["c"][(f"فقه {TAG} - 1", "ب")], "pinned_start_time": hm(40), "duration_minutes": 40})
    assert b.status_code == 200, b.text  # المدرس والقاعة نفسيهما، الفترة نفسها، بلا تداخل زمني
    c = requests.post(f"{API}/weekly-schedule", headers=ctx["h"], json={**base, "section": "أ", "course_id": ctx["c"][(f"نحو {TAG}", "أ")], "pinned_start_time": hm(40), "duration_minutes": 40,
                                                                    "teacher_id": list(ctx["t"].values())[1], "room_id": list(ctx["r"].values())[1]})
    assert c.status_code == 200, c.text  # الشعبة نفسها في الفترة نفسها بوقت لاحق
    d = requests.post(f"{API}/weekly-schedule", headers=ctx["h"], json={**base, "section": "ب", "course_id": ctx["c"][(f"نحو {TAG}", "ب")], "pinned_start_time": hm(20), "duration_minutes": 40})
    assert d.status_code == 409, d.text  # تداخل فعلي
    assert tpl.status_code == 200
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})


def _timed_book(sec, cell, slot):
    wb = Workbook()
    ws = wb.active
    for i, (k, v) in enumerate((("القسم", f"قسم {TAG}"), ("المستوى", "الأول"), ("الشعبة", sec)), 1):
        ws.cell(row=i, column=1, value=k)
        ws.cell(row=i, column=2, value=v)
    ws.cell(row=5, column=1, value="اليوم")
    ws.cell(row=5, column=2, value=f"{slot['start_time']}-{slot['end_time']}")
    ws.cell(row=6, column=1, value="الاثنين")
    ws.cell(row=6, column=2, value=cell)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_smart_same_period_disjoint_times(ctx):
    """⏱ حالة IT: محاضرة قائمة ومحاضرة من الملف في رقم الفترة نفسه والقاعة والمدرس نفسيهما بوقتين متتاليين — لا بطاقة تعارض وتُبنى؛ والمتداخلة فعلاً تُعرض تعارضاً بوقتها"""
    st = db.schedule_settings.find_one({"_id": f"faculty_{ctx['fac']}"}) or db.schedule_settings.find_one({"_id": "global"})
    sl = sorted(st["time_slots"], key=lambda s: s["slot_number"])[1]
    mm = lambda t: int(t[:2]) * 60 + int(t[3:5])  # noqa: E731
    hm = lambda m: f"{m // 60:02d}:{m % 60:02d}"  # noqa: E731
    a = mm(sl["start_time"])
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})

    def up(sec, course, t0, t1, fn):
        cell = f"{course}\nد/ علي صالح {TAG}\nقاعة {TAG} 901\nالوقت: {hm(t0)}-{hm(t1)}"
        bid = requests.post(f"{API}/schedule-upload/batches", headers=ctx["h"], data={"faculty_id": ctx["fac"]}, files={"file": (f"{TAG}-{fn}.xlsx", _timed_book(sec, cell, sl))}).json()["id"]
        S = f"{API}/schedule-upload/smart/{bid}"
        return bid, S, _view(ctx, bid, S)

    b1, S1, _ = up("أ", f"فقه {TAG} - 1", a, a + 40, "p1")
    assert requests.post(f"{S1}/build", headers=ctx["h"], json={}).status_code == 200
    assert not _wait(ctx, b1, "committed")["results"]["failed"]
    b2, S2, v2 = up("ب", f"فقه {TAG} - 1", a + 40, a + 80, "p2")
    assert not [d for d in v2["decisions"] if d["type"] in ("conflict", "share")], v2["decisions"]
    assert requests.post(f"{S2}/build", headers=ctx["h"], json={}).status_code == 200
    assert not _wait(ctx, b2, "committed")["results"]["failed"]
    got = sorted((s["section"], s["slot_number"], s["actual_start_time"], s["actual_end_time"]) for s in db.weekly_schedule.find({"department_id": ctx["dep"]}))
    assert got == [("أ", sl["slot_number"], hm(a), hm(a + 40)), ("ب", sl["slot_number"], hm(a + 40), hm(a + 80))], got
    for b in (b2,):
        requests.post(f"{API}/schedule-upload/batches/{b}/rollback", headers=ctx["h"])
        _wait(ctx, b, "rolled_back")
    b3, S3, v3 = up("ب", f"فقه {TAG} - 1", a + 20, a + 60, "p3")
    c = [d for d in v3["decisions"] if d["type"] == "conflict"]
    assert c and f"{hm(a)}–{hm(a + 40)}" in c[0]["text"], v3["decisions"]
    requests.post(f"{API}/schedule-upload/batches/{b1}/rollback", headers=ctx["h"])
    _wait(ctx, b1, "rolled_back")


def test_regenerate_after_discard(ctx):
    """مقرر وُلّد من الخطة ثم حُذف بحذف مسودته: رفع الملف من جديد يولّده مرة أخرى ويبني الجدول (كان يبقى «غير مولَّد» إلى الأبد)"""
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})
    db.courses.delete_many({"department_id": ctx["dep"], "name": f"أصول {TAG}"})
    cell = {("الأحد", 1): [f"أصول {TAG}", f"أ/ عمر محمد {TAG}", f"قاعة {TAG} 902"]}
    b1, S1 = _smart(ctx, [("م1 أ", "أ", cell)], "regen1")
    assert requests.post(f"{API}/schedule-upload/batches/{b1}/generate-offerings", headers=ctx["h"]).json()["created"] == 1
    assert requests.delete(f"{API}/schedule-upload/batches/{b1}", headers=ctx["h"]).status_code == 200
    assert db.courses.find_one({"department_id": ctx["dep"], "name": f"أصول {TAG}"})["is_deleted"] is True
    b2, S2 = _smart(ctx, [("م1 أ", "أ", cell)], "regen2")
    v = _view(ctx, b2, S2)
    assert v["counts"]["to_generate"] == 1 and v["counts"]["pending"] == 0, v["counts"]
    r = requests.post(f"{S2}/build", headers=ctx["h"], json={})
    assert r.status_code == 200 and r.json()["generated"] == 1, r.text
    assert not _wait(ctx, b2, "committed")["results"]["failed"]
    assert db.weekly_schedule.count_documents({"department_id": ctx["dep"]}) == 1
    requests.post(f"{API}/schedule-upload/batches/{b2}/rollback", headers=ctx["h"])
    _wait(ctx, b2, "rolled_back")


def test_heal_stuck_commit(ctx):
    """🩹 دفعة ماتت مهمتها الخلفية (إعادة تشغيل الخادم): فتحها يثبّت ما كُتب ويتيح التراجع بدل بقائها «قيد التنفيذ»"""
    from bson import ObjectId
    db.weekly_schedule.delete_many({"department_id": ctx["dep"]})
    T1, R1 = f"د/ علي صالح عبدالقادر {TAG}", f"قاعة {TAG} 901"
    cells = {("السبت", 1): [f"فقه {TAG} - 1", T1, R1, "الوقت: 08:00-11:00"], ("الأحد", 2): [f"نحو {TAG}", T1, R1], ("الاثنين", 1): ["OFF", "الوقت: 08:00-14:00", "خانة حرة"]}
    bid, S = _smart(ctx, [("م1 أ", "أ", cells)], "heal")
    _view(ctx, bid, S)
    assert requests.post(f"{S}/build", headers=ctx["h"], json={"skip_pending": True}).status_code == 200
    res = _wait(ctx, bid, "committed")["results"]
    assert res["created"] == 2 and not res["notes"], res
    made = db.schedule_upload_batches.find_one({"_id": ObjectId(bid)})["created_slot_ids"]
    assert len(made) == 2
    for legacy in (True, False):  # دفعة ماتت مهمتها: قديمة بلا سجل خانات، وجديدة بسجل
        db.schedule_upload_batches.update_one({"_id": ObjectId(bid)}, {"$set": {"status": "committing", "results": None, **({"created_slot_ids": []} if legacy else {})}, "$unset": {"beat": ""}})
        b = requests.get(f"{API}/schedule-upload/batches/{bid}", headers=ctx["h"]).json()
        assert b["status"] == "committed" and b["results"]["created"] == 2 and "انقطع" in b["results"]["notes"][0]["error"], b["results"]
        assert sorted(db.schedule_upload_batches.find_one({"_id": ObjectId(bid)})["created_slot_ids"]) == sorted(made)
    db.schedule_upload_batches.update_one({"_id": ObjectId(bid)}, {"$set": {"status": "rolling_back"}, "$unset": {"beat": ""}})
    assert requests.get(f"{API}/schedule-upload/batches/{bid}", headers=ctx["h"]).json()["status"] == "committed"
    requests.post(f"{API}/schedule-upload/batches/{bid}/rollback", headers=ctx["h"])
    _wait(ctx, bid, "rolled_back")
    assert db.weekly_schedule.count_documents({"department_id": ctx["dep"]}) == 0


def test_inherit_groups_from_previous_semester(ctx):
    """👥 طالب مسجَّل بلا مجموعة يأخذ مجموعته من مقرر فصل سابق له المجموعات نفسها؛ الموزَّع يدوياً والمقرر السابق لا يُمسّان"""
    from bson import ObjectId
    new_id = ctx["c"][(f"فقه {TAG} - 1", "أ")]
    new = db.courses.find_one({"_id": ObjectId(new_id)})
    grp = [{"key": "A", "name": "A", "teacher_id": None}, {"key": "B", "name": "B", "teacher_id": None}]
    old = db.courses.insert_one({**{k: v for k, v in new.items() if k != "_id"}, "name": f"قديم {TAG}", "semester_id": "prev-" + TAG, "groups": grp}).inserted_id
    db.courses.update_one({"_id": new["_id"]}, {"$set": {"groups": grp}})
    st = [f"s{i}-{TAG}" for i in range(4)]
    db.enrollments.insert_many([{"course_id": str(old), "student_id": s, "group": g} for s, g in zip(st, "AABB")])
    db.enrollments.insert_many([{"course_id": new_id, "student_id": st[0]}, {"course_id": new_id, "student_id": st[2], "group": ""},
                                {"course_id": new_id, "student_id": st[3], "group": "A"}, {"course_id": new_id, "student_id": f"x-{TAG}"}])
    try:
        r = requests.post(f"{API}/courses/groups/inherit", headers=ctx["h"])
        assert r.status_code == 200, r.text
        mine = [x for x in r.json()["results"] if x["course_id"] == new_id]
        assert mine and mine[0]["assigned"] == 2 and mine[0]["left"] == 1 and mine[0]["source"] == f"قديم {TAG}", r.json()
        got = {e["student_id"]: e.get("group") for e in db.enrollments.find({"course_id": new_id})}
        assert got == {st[0]: "A", st[2]: "B", st[3]: "A", f"x-{TAG}": None}, got
        assert [e["group"] for e in db.enrollments.find({"course_id": str(old)}).sort("student_id", 1)] == list("AABB")
        assert not [x for x in requests.post(f"{API}/courses/groups/inherit", headers=ctx["h"]).json()["results"] if x["course_id"] == new_id]
    finally:
        db.enrollments.delete_many({"course_id": {"$in": [str(old), new_id]}})
        db.courses.delete_one({"_id": old})
        db.courses.update_one({"_id": new["_id"]}, {"$unset": {"groups": ""}})


def test_group_template_apply_many(ctx):
    """تعميم قالب المجموعات على عدة مقررات: لغير الموزَّعين فقط وبلا مدرسين افتراضياً، ولا يمسّ مقرراً خارج القسم/المستوى"""
    from bson import ObjectId
    src, t1, t2 = ctx["c"][(f"فقه {TAG} - 1", "أ")], ctx["c"][(f"نحو {TAG}", "أ")], ctx["c"][(f"فقه {TAG} - 1", "ب")]
    tch = list(ctx["t"].values())[0]
    st = [f"g{i}-{TAG}" for i in range(3)]
    db.courses.update_one({"_id": ObjectId(src)}, {"$set": {"groups": [{"key": "A", "name": "A", "teacher_id": tch}, {"key": "B", "name": "B", "teacher_id": None}]}})
    db.enrollments.insert_many([{"course_id": src, "student_id": s, "group": g} for s, g in zip(st, "ABB")] +
                               [{"course_id": t1, "student_id": st[0]}, {"course_id": t1, "student_id": st[1], "group": "A"}, {"course_id": t2, "student_id": st[2]}])
    tid = None
    try:
        assert requests.post(f"{API}/courses/{src}/groups/save-template", headers=ctx["h"], json={"name": f"قالب {TAG}"}).status_code == 200
        tid = str(db.group_templates.find_one({"name": f"قالب {TAG}"})["_id"])
        tg = {c["id"]: c for c in requests.get(f"{API}/group-templates/{tid}/targets", headers=ctx["h"], params={"course_id": src}).json()["courses"]}
        assert src not in tg and tg[t1]["match"] == 2 and tg[t1]["grouped"] == 1 and tg[t2]["match"] == 1, tg
        r = requests.post(f"{API}/group-templates/{tid}/apply-many", headers=ctx["h"], json={"course_id": src, "course_ids": [t1, t2, str(ObjectId())]})
        assert r.status_code == 200 and {x["id"]: x["applied"] for x in r.json()["results"]} == {t1: 1, t2: 1}, r.text
        assert {e["student_id"]: e.get("group") for e in db.enrollments.find({"course_id": t1})} == {st[0]: "A", st[1]: "A"}
        assert db.enrollments.find_one({"course_id": t2})["group"] == "B"
        assert [g["teacher_id"] for g in db.courses.find_one({"_id": ObjectId(t1)})["groups"]] == [None, None]
    finally:
        db.enrollments.delete_many({"student_id": {"$in": st}})
        db.courses.update_many({"_id": {"$in": [ObjectId(x) for x in (src, t1, t2)]}}, {"$unset": {"groups": ""}})
        if tid:
            db.group_templates.delete_one({"_id": ObjectId(tid)})

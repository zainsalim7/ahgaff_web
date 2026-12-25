"""تنبيه الاشتراك عند توليد المحاضرات (صفحة المقرر + الجدول الأسبوعي) ثم الدمج بالأداة القائمة — بيانات معزولة"""
import os
from datetime import date, timedelta

import pytest
import requests
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
TAG = "SHRTEST"


def _clean():
    deps = [str(d["_id"]) for d in db.departments.find({"code": TAG})]
    cids = [str(c["_id"]) for c in db.courses.find({"department_id": {"$in": deps}})] + [x["course_id"] for x in db.lectures.find({"notes": TAG}, {"course_id": 1})]
    db.weekly_schedule.delete_many({"department_id": {"$in": deps}})
    db.lectures.delete_many({"$or": [{"course_id": {"$in": cids}}, {"notes": TAG}]})
    db.teaching_loads.delete_many({"course_id": {"$in": cids}})
    db.courses.delete_many({"department_id": {"$in": deps}})
    db.teachers.delete_many({"seed_tag": TAG})
    db.rooms.delete_many({"seed_tag": TAG})
    db.departments.delete_many({"code": TAG})


@pytest.fixture(scope="module")
def ctx():
    _clean()
    sem = db.semesters.find_one({"status": "active"})
    fac = str(db.faculties.find_one({})["_id"])
    dep = str(db.departments.insert_one({"name": f"قسم {TAG}", "code": TAG, "faculty_id": fac}).inserted_id)
    t = str(db.teachers.insert_one({"full_name": f"مدرس {TAG}", "is_active": True, "seed_tag": TAG, "faculty_id": fac}).inserted_id)
    rm = str(db.rooms.insert_one({"name": f"قاعة {TAG}", "faculty_id": fac, "is_active": True, "seed_tag": TAG}).inserted_id)
    base = {"code": TAG, "department_id": dep, "faculty_id": fac, "semester_id": str(sem["_id"]), "is_active": True, "credit_hours": 3, "teacher_id": t}
    c = {k: str(db.courses.insert_one({**base, "name": n, "level": lv, "section": sec}).inserted_id)
         for k, n, lv, sec in (("a", f"فقه {TAG}", 1, "أ"), ("b", f"فقه {TAG}", 1, "ب"), ("x", f"نحو {TAG}", 2, ""))}
    st = db.schedule_settings.find_one({"_id": f"faculty_{fac}"}) or db.schedule_settings.find_one({"_id": "global"})
    s1 = sorted(st["time_slots"], key=lambda s: s["slot_number"])[0]
    d0 = date.today() + timedelta(days=7)
    while d0.weekday() != 5:  # السبت
        d0 += timedelta(days=1)
    tok = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()
    h = {"Authorization": "Bearer " + (tok.get("access_token") or tok.get("token"))}
    yield {"fac": fac, "dep": dep, "t": t, "rm": rm, "c": c, "h": h, "s1": s1, "d0": d0, "sem": str(sem["_id"])}
    _clean()


def _gen(ctx, cid, room, day="saturday"):
    r = requests.post(f"{API}/lectures/generate-semester", headers=ctx["h"], json={
        "course_id": cid, "room": room, "dry_run": True, "start_date": str(ctx["d0"]), "end_date": str(ctx["d0"] + timedelta(days=21)),
        "schedule": [{"day": day, "slots": [{"start_time": ctx["s1"]["start_time"], "end_time": ctx["s1"]["end_time"]}]}]})
    assert r.status_code == 200, r.text
    return r.json()


def test_course_page_asks_instead_of_rejecting(ctx):
    c, s1 = ctx["c"], ctx["s1"]
    for k in range(3):  # محاضرات الشعبة ب قائمة في الموعد نفسه والقاعة نفسها
        db.lectures.insert_one({"course_id": c["b"], "date": str(ctx["d0"] + timedelta(days=7 * k)), "start_time": s1["start_time"], "end_time": s1["end_time"],
                                "room": f"قاعة {TAG}", "status": "scheduled", "notes": TAG, "semester_id": ctx["sem"]})
    d = _gen(ctx, c["a"], f"قاعة {TAG}")
    assert len(d["share_candidates"]) == 1
    x = d["share_candidates"][0]
    assert x["a"]["id"] == c["a"] and x["b"]["id"] == c["b"] and x["same_room"] and x["same_name"] and x["primary_id"] == c["b"] and not x["blocked"]
    assert "conflicts_skipped" in d and "skip_details" in d  # الحقول القديمة كما هي
    assert _gen(ctx, c["x"], "قاعة أخرى")["share_candidates"] == []  # مقرر مختلف وقاعة مختلفة = تعارض حقيقي لا يُسأل عنه
    assert len(_gen(ctx, c["x"], f"قاعة {TAG}")["share_candidates"]) == 1  # القاعة نفسها تكفي
    assert _gen(ctx, c["a"], f"قاعة {TAG}", "sunday")["share_candidates"] == []  # يوم آخر


def test_weekly_preview_and_merge(ctx):
    c, s1 = ctx["c"], ctx["s1"]
    # الفهرس الفريد يمنع خانتين للمدرس في الفترة نفسها؛ التطابق غير المدموج يقع بوقت حر متداخل
    for k, sec, n in (("a", "أ", s1["slot_number"] + 1), ("b", "ب", s1["slot_number"])):
        db.weekly_schedule.insert_one({"faculty_id": ctx["fac"], "department_id": ctx["dep"], "level": 1, "section": sec, "day": "السبت", "slot_number": n, "semester_id": ctx["sem"],
                                       "actual_start_time": s1["start_time"], "actual_end_time": s1["end_time"], "course_id": c[k], "teacher_id": ctx["t"], "room_id": ctx["rm"]})
    body = {"faculty_id": ctx["fac"], "department_id": ctx["dep"], "start_date": str(ctx["d0"]), "end_date": str(ctx["d0"] + timedelta(days=14)), "dry_run": True}
    d = requests.post(f"{API}/weekly-schedule/generate-lectures", headers=ctx["h"], json=body).json()
    assert len(d["share_candidates"]) == 1 and "to_create" in d, d
    x = d["share_candidates"][0]
    assert {x["a"]["id"], x["b"]["id"]} == {c["a"], c["b"]} and x["primary_id"] == c["b"]
    r = requests.post(f"{API}/courses-tools/merge-shared", headers=ctx["h"], json={"course_ids": [x["a"]["id"], x["b"]["id"]], "primary_id": x["primary_id"], "dry_run": False})
    assert r.status_code == 200, r.text
    assert db.courses.find_one({"name": f"فقه {TAG}", "section": "أ"}) is None
    assert db.weekly_schedule.count_documents({"course_id": c["b"]}) == 2
    d = requests.post(f"{API}/weekly-schedule/generate-lectures", headers=ctx["h"], json=body).json()
    assert d["share_candidates"] == [] and d["to_create"] == 0 and d["already_exist"] >= 3  # محاضرة واحدة للشعبتين، وهي قائمة

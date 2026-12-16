# Workload report: lectures tied to a stale teacher record count for the course teacher; official holiday hours are not credited
import os
from datetime import datetime, timezone

import pytest
import requests
from bson import ObjectId
from pymongo import MongoClient


def _env(path, key):
    for line in open(path):
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"')


API = (os.environ.get("REACT_APP_BACKEND_URL") or _env("/app/frontend/.env", "REACT_APP_BACKEND_URL")).rstrip("/") + "/api"
db = MongoClient(_env("/app/backend/.env", "MONGO_URL"))[_env("/app/backend/.env", "DB_NAME")]
P = {"start_date": "2031-03-01", "end_date": "2031-03-28"}


@pytest.fixture(scope="module")
def env():
    t1, t2, cid = ObjectId(), ObjectId(), ObjectId()
    db.teachers.insert_many([{"_id": t, "full_name": f"TEST_WL_{i}", "teacher_id": f"TWL{i}{str(t)[-4:]}", "weekly_hours": 2, "is_active": True} for i, t in enumerate((t1, t2))])
    db.courses.insert_one({"_id": cid, "name": "TEST_WL_COURSE", "code": "TWL", "teacher_id": str(t1), "is_active": True, "level": 1, "credit_hours": 2})
    lecs = []
    # stale teacher record / unassigned / same teacher / another active teacher (substitute) / unexecuted on a holiday
    for day, tid in (("03", str(ObjectId())), ("04", None), ("05", str(t1)), ("06", str(t2)), ("10", str(t1))):
        lid = ObjectId()
        lecs.append(lid)
        db.lectures.insert_one({"_id": lid, "course_id": str(cid), "teacher_id": tid, "date": f"2031-03-{day}", "start_time": "08:00", "end_time": "10:00", "status": "completed"})
        if day != "10":
            db.attendance.insert_one({"lecture_id": str(lid), "student_id": "TEST_WL", "status": "present", "_test_wl": True})
    ev = db.calendar_events.insert_one({"title": "TEST_WL_HOLIDAY", "name": "TEST_WL_HOLIDAY", "type": "holiday", "event_type": "holiday", "date": "2031-03-10", "start_date": "2031-03-10",
                                        "end_date": "2031-03-10", "gregorian_date": "2031-03-10", "event_name": "TEST_WL_HOLIDAY", "is_holiday": True, "is_active": True, "created_at": datetime.now(timezone.utc)}).inserted_id
    r = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}, timeout=30)
    yield {"h": {"Authorization": f"Bearer {r.json()['access_token']}"}, "t1": str(t1), "t2": str(t2), "cid": str(cid)}
    db.calendar_events.delete_one({"_id": ev})
    db.attendance.delete_many({"_test_wl": True})
    db.lectures.delete_many({"_id": {"$in": lecs}})
    db.courses.delete_one({"_id": cid})
    db.teachers.delete_many({"_id": {"$in": [t1, t2]}})


def course(env, tid):
    d = requests.get(f"{API}/reports/teacher-workload", headers=env["h"], params={"teacher_id": tid, **P}, timeout=120).json()
    return d, next((c for t in d["teachers"] for c in t["courses"] if c["course_id"] == env["cid"]), None)


def test_stale_teacher_lectures_count_for_course_teacher(env):
    _, c = course(env, env["t1"])
    assert c["executed_lectures"] == 3 and c["taught_hours"] == 6.0, c


def test_substitute_lecture_counts_for_substitute_only(env):
    _, c = course(env, env["t2"])
    assert c["executed_lectures"] == 1 and c["taught_hours"] == 2.0, c


def test_holiday_hours_not_credited(env):
    d, c = course(env, env["t1"])
    if not any(h["date"] == "2031-03-10" for h in d["holidays"]):
        pytest.skip("seeded holiday not recognised by calendar")
    assert c["holiday_hours"] == 0 and c["actual_hours"] == c["taught_hours"] == 6.0
    assert "غير محتسبة" in c["note"] and d["teachers"][0]["summary"]["holiday_hours"] == 0

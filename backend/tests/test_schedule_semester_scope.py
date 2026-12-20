# الجدول الأسبوعي تابع للفصل: النشط افتراضياً، وغير النشط للعرض فقط، والخانة تُنسب لفصل مقررها
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API, db = SD.API, SD.db


def test_scope():
    h = SD.login()
    act = str(db.semesters.find_one({"status": "active"})["_id"])
    other = next(str(s["_id"]) for s in db.semesters.find() if str(s["_id"]) != act)
    n_act = db.weekly_schedule.count_documents({"semester_id": act})
    n_oth = db.weekly_schedule.count_documents({"semester_id": other})
    n_none = db.weekly_schedule.count_documents({"semester_id": {"$in": [None, ""]}})  # يشمل الحقل الغائب
    assert len(requests.get(f"{API}/weekly-schedule", headers=h, timeout=30).json()) == n_act + n_none
    ho = {**h, "X-Schedule-Semester": other}
    assert len(requests.get(f"{API}/weekly-schedule", headers=ho, timeout=30).json()) == n_oth + n_none
    r = requests.delete(f"{API}/weekly-schedule/clear/all", params={"faculty_id": "0" * 24}, headers=ho, timeout=30)
    assert r.status_code == 400 and "للعرض فقط" in r.json()["detail"]
    assert db.weekly_schedule.count_documents({}) == n_act + n_oth + n_none
    # خانة مقرر محدد تُقرأ دائماً بفصل مقررها
    s = db.weekly_schedule.find_one({"semester_id": other})
    if s:
        got = requests.get(f"{API}/weekly-schedule", params={"course_id": s["course_id"]}, headers=h, timeout=30).json()
        assert any(x.get("id") == str(s["_id"]) or x.get("_id") == str(s["_id"]) for x in got)

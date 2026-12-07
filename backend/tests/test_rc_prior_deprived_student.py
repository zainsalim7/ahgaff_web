import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API


def test_prior_for_student_deprived_in_all_courses():
    st = SD.seed()
    extra = []
    try:
        h = SD.login()
        sid = st["studs"]["D"]
        last = st["cids"][-1]
        SD.db.enrollments.delete_one({"course_id": last, "student_id": sid})
        extra = [str(x) for x in SD.db.faculty_board_decisions.insert_many(
            [{"student_id": sid, "scope": "course", "course_id": c, "decision": "deprived", "reason": "TEST_R1"} for c in st["cids"][:-1]]).inserted_ids]
        r = requests.put(f"{API}/rc/prior-results", headers=h, timeout=60, json={
            "department_id": st["dep"], "level": 1, "semester_id": st["sem"], "student_db_id": sid, "course_id": last,
            "coursework": 30, "exam": 40, "note": "TEST"})
        assert r.status_code == 200, r.text
    finally:
        from bson import ObjectId
        SD.db.faculty_board_decisions.delete_many({"_id": {"$in": [ObjectId(x) for x in extra]}})
        SD.db.rc_prior_results.delete_many({"semester_id": st["sem"]})
        SD.cleanup(st)

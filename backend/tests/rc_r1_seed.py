# Seed/cleanup helpers for Results Center round-1 hours-% decision tests (TEST_ data only, deleted by id).
# CLI: python rc_r1_seed.py seed  -> writes /tmp/rc_r1_state.json ; python rc_r1_seed.py cleanup
import json
import os
import sys

import requests
from datetime import datetime, timezone
from bson import ObjectId
from pymongo import MongoClient

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
if not BASE_URL:
    for ln in open("/app/frontend/.env"):
        if ln.startswith("REACT_APP_BACKEND_URL="):
            BASE_URL = ln.split("=", 1)[1].strip().strip('"').rstrip("/")
API = f"{BASE_URL}/api"
db = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[os.environ.get("DB_NAME", "test_database")]
FAC = "698e4f9297fef774e66e93a4"
CREDITS = [3, 3, 2, 2]  # total 10 units
# per student: exam score per course (None = not entered → pending). pass=40 (cw30+40=70) fail=5 (35 → second)
PLAN = {
    "A": [5, 5, 5, 40],     # failed 8/10 = 80% → dismiss
    "B": [5, 5, 40, 40],    # 6/10 = 60% → repeat
    "C": [5, 40, 5, 40],    # 5/10 = 50% → none (second round)
    "D": [40, 40, 40, 40],  # 0% → none, passes
    "E": ["DEP", 5, 40, 40],  # deprived (absence) course1 + fail course2 = 60% → repeat
    "F": [5, 40, None, 40],  # pending → r1 None
    "G": [5, "ABS", 40, 40],  # absence-blocked course2 (all lectures absent) + fail course1 = 60% → repeat
}
STATE_FILE = "/tmp/rc_r1_state.json"


def login():
    r = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}, timeout=30)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def marks(h, cid, field, items):
    r = requests.put(f"{API}/rc/courses/{cid}/marks", headers=h, json={"field": field, "marks": [{"student_db_id": s, "value": v} for s, v in items]}, timeout=60)
    assert r.status_code == 200, r.text
    return r.json()


def seed():
    h = login()
    sem = str(ObjectId())
    dep = db.departments.insert_one({"name": "TEST_R1_DEP", "code": "TR1", "description": "", "faculty_id": FAC, "created_at": datetime.now(timezone.utc)}).inserted_id
    DEP = str(dep)
    studs = {}
    for i, k in enumerate(PLAN):
        studs[k] = str(db.students.insert_one({"full_name": f"TEST_R1_{k}", "student_id": f"TR1{900+i}", "level": 1, "department_id": DEP, "status": "active"}).inserted_id)
    cids = []
    for i, cr in enumerate(CREDITS):
        cids.append(str(db.courses.insert_one({"name": f"TEST_R1_C{i+1}", "code": f"TR1C{i+1}", "level": 1, "department_id": DEP, "faculty_id": FAC,
                                               "semester_id": sem, "credit_hours": cr}).inserted_id))
    enr = [str(x) for x in db.enrollments.insert_many([{"course_id": c, "student_id": s} for c in cids for s in studs.values()]).inserted_ids]
    bd = str(db.faculty_board_decisions.insert_one({"student_id": studs["E"], "scope": "course", "course_id": cids[0], "decision": "deprived", "reason": "TEST_R1"}).inserted_id)
    lecs = [str(x) for x in db.lectures.insert_many([{"course_id": cids[1], "date": f"2026-10-{i+1:02d}", "start_time": "08:00", "end_time": "09:00", "status": "completed"} for i in range(10)]).inserted_ids]
    att = [str(x) for x in db.attendance.insert_many([{"course_id": cids[1], "lecture_id": l, "student_id": s, "status": "absent" if k == "G" else "present"}
                                                      for l in lecs for k, s in studs.items()]).inserted_ids]
    st = {"sem": sem, "dep": DEP, "studs": studs, "cids": cids, "enr": enr, "bd": bd, "lecs": lecs, "att": att}
    json.dump(st, open(STATE_FILE, "w"))
    for ci, cid in enumerate(cids):
        cw = [(s, 30) for k, s in studs.items() if PLAN[k][ci] not in ("DEP", "ABS")]
        r = marks(h, cid, "coursework", cw)
        assert r["saved"] == len(cw), r
        ex = [(studs[k], PLAN[k][ci]) for k in PLAN if PLAN[k][ci] not in (None, "DEP", "ABS")]
        r = marks(h, cid, "first_exam", ex)
        assert r["saved"] == len(ex), r
        rr = requests.post(f"{API}/rc/courses/{cid}/lock", headers=h, json={"locked": True}, timeout=60)
        assert rr.status_code == 200, rr.text
    return st


def cleanup(st=None):
    st = st or json.load(open(STATE_FILE))
    cids = st["cids"]
    for c in cids:
        for col in ("rc_marks", "rc_sheets", "rc_decisions", "rc_log"):
            db[col].delete_many({"course_id": c})
    db.courses.delete_many({"_id": {"$in": [ObjectId(c) for c in cids]}})
    db.enrollments.delete_many({"_id": {"$in": [ObjectId(e) for e in st["enr"]]}})
    db.lectures.delete_many({"_id": {"$in": [ObjectId(x) for x in st.get("lecs", [])]}})
    db.attendance.delete_many({"_id": {"$in": [ObjectId(x) for x in st.get("att", [])]}})
    db.faculty_board_decisions.delete_many({"_id": ObjectId(st["bd"])})
    db.students.delete_many({"_id": {"$in": [ObjectId(s) for s in st["studs"].values()]}})
    db.rc_settings_scoped.delete_many({"department_id": st["dep"]})
    db.rc_prev_totals.delete_many({"semester_id": st["sem"]})
    db.departments.delete_one({"_id": ObjectId(st["dep"])})
    if os.path.exists(STATE_FILE):
        os.remove(STATE_FILE)


if __name__ == "__main__":
    if sys.argv[1] == "seed":
        print(json.dumps(seed()))
    else:
        cleanup()
        print("cleaned")

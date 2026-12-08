import os
import sys

import requests
from bson import ObjectId

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API


def _cell(h, st, sid):
    d = requests.get(f"{API}/rc/entry-sheet", headers=h, timeout=60, params={"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}).json()
    row = next(r for r in d["rows"] if r["student_db_id"] == sid)
    return next(c for c in row["cells"].values() if c["course_id"] == st["cids"][0])


def test_first_round_override_opens_first_round_for_deprived():
    st = SD.seed()
    ids = []
    try:
        h = SD.login()
        sid = st["studs"]["D"]
        ids.append(("faculty_board_decisions", SD.db.faculty_board_decisions.insert_one(
            {"student_id": sid, "scope": "course", "course_id": st["cids"][0], "decision": "deprived", "reason": "TEST_R1"}).inserted_id))
        c = _cell(h, st, sid)
        assert c["in"]["first"] is False  # محروم ← الدور الأول مغلق
        ids.append(("rc_elig_overrides", SD.db.rc_elig_overrides.insert_one(
            {"active": True, "semester_id": st["sem"], "scope": "student", "student_id": sid, "outcome": "first", "reason": "TEST_R1"}).inserted_id))
        c = _cell(h, st, sid)
        assert c["in"]["first"] is True, c  # استثناء «دور أول» يفتح رصد الدور الأول
        assert not c["blocks"]["first_exam"], c["blocks"]
    finally:
        for col, i in ids:
            SD.db[col].delete_one({"_id": ObjectId(i)})
        SD.cleanup(st)

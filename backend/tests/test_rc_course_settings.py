# تخصيص لائحة مقرر بعينه (سقف سعي خاص) داخل المستوى
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402


def test_course_coursework_max():
    st = SD.seed()
    try:
        h = SD.login()
        fid = SD.db.departments.find_one({"_id": __import__("bson").ObjectId(st["dep"])})["faculty_id"]
        base = {"faculty_id": fid, "department_id": st["dep"], "level": 1}
        g = requests.get(f"{SD.API}/rc/settings", params={**base, "course": "TEST_R1_C2"}, headers=h, timeout=30).json()
        assert "TEST_R1_C2" in g["courses"] and g["custom_keys"] == [] and g["coursework_max"] == 40
        # درجات مرصودة (سعي 30) تمنع سقفاً أدنى منها
        r = requests.put(f"{SD.API}/rc/settings", headers=h, timeout=30, json={**base, "course": "TEST_R1_C2", "custom_keys": ["coursework_max"], "coursework_max": 20})
        assert r.status_code == 400
        r = requests.put(f"{SD.API}/rc/settings", headers=h, timeout=30, json={**base, "course": "TEST_R1_C2", "custom_keys": ["coursework_max", "r1_repeat_pct"], "coursework_max": 50, "r1_repeat_pct": 10})
        assert r.status_code == 200 and r.json()["custom_keys"] == ["coursework_max"], r.text  # بنود المستوى لا تُخصَّص لمقرر
        d = requests.get(f"{SD.API}/rc/entry-sheet", params={"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}, headers=h, timeout=60).json()
        mx = {c["name"]: (c["max"]["coursework"], c["max"]["first_exam"]) for c in d["courses"]}
        assert mx["TEST_R1_C2"] == (50, 50) and mx["TEST_R1_C1"] == (40, 60)
        cs = requests.get(f"{SD.API}/rc/settings", params={"faculty_id": fid}, headers=h, timeout=30).json()["customs"]
        assert any(c.get("course") == "TEST_R1_C2" and c["keys"] == ["coursework_max"] for c in cs)
        # مقرر بلا سعي: السعي 0 والامتحان من 100 — لا يُنتظر رصد السعي
        SD.db.rc_marks.delete_many({"course_id": {"$in": [str(c["_id"]) for c in SD.db.courses.find({"name": "TEST_R1_C2", "department_id": st["dep"]})]}})
        r = requests.put(f"{SD.API}/rc/settings", headers=h, timeout=30, json={**base, "course": "TEST_R1_C2", "custom_keys": ["coursework_max"], "coursework_max": 0})
        assert r.status_code == 200 and r.json()["final_max"] == 100, r.text
        d = requests.get(f"{SD.API}/rc/entry-sheet", params={"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}, headers=h, timeout=60).json()
        c2 = next(c for c in d["courses"] if c["name"] == "TEST_R1_C2")
        assert (c2["max"]["coursework"], c2["max"]["first_exam"]) == (0, 100)
        row = d["rows"][0]
        cell = row["cells"][c2["key"]]
        assert cell["coursework"] == 0 and cell["blocks"]["first_exam"] is None
        for val, ok in ((70, True), (40, False)):
            r = requests.put(f"{SD.API}/rc/courses/{cell['course_id']}/marks", headers=h, timeout=30, json={"field": "first_exam", "marks": [{"student_db_id": row["student_db_id"], "value": val}]})
            assert r.json()["saved"] == 1, r.text
            sh = requests.get(f"{SD.API}/rc/courses/{cell['course_id']}/sheet", headers=h, timeout=30).json()
            sr = next(x for x in sh["rows"] if x["student_db_id"] == row["student_db_id"])
            assert sr["total1"] == val and sr["pass1"] is ok and sr["need_first"] == 50, sr
        SD.db.rc_marks.delete_many({"course_id": cell["course_id"]})
        r = requests.put(f"{SD.API}/rc/settings", headers=h, timeout=30, json={**base, "course": "TEST_R1_C2", "custom_keys": []})
        assert r.status_code == 200
        d = requests.get(f"{SD.API}/rc/entry-sheet", params={"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}, headers=h, timeout=60).json()
        assert {c["name"]: c["max"]["coursework"] for c in d["courses"]}["TEST_R1_C2"] == 40
    finally:
        SD.cleanup(st)

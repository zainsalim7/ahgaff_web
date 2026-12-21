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
        r = requests.put(f"{SD.API}/rc/settings", headers=h, timeout=30, json={**base, "course": "TEST_R1_C2", "custom_keys": []})
        assert r.status_code == 200
        d = requests.get(f"{SD.API}/rc/entry-sheet", params={"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}, headers=h, timeout=60).json()
        assert {c["name"]: c["max"]["coursework"] for c in d["courses"]}["TEST_R1_C2"] == 40
    finally:
        SD.cleanup(st)

# Results Center: optional "blank cell in a graded course = zero" on the level sheet (off by default)
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API


@pytest.fixture(scope="module")
def env():
    st = SD.seed()
    st["h"] = SD.login()
    yield st
    SD.db.rc_settings_scoped.delete_one({"_id": f"{st['dep']}|1"})
    SD.cleanup(st)


def sheet(env, rnd="first"):
    r = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={"department_id": env["dep"], "level": 1, "semester_id": env["sem"], "round": rnd}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    inv = {v: k for k, v in env["studs"].items()}
    return d, {inv[x["student_db_id"]]: x for x in d["rows"]}


def toggle(env, on):
    r = requests.put(f"{API}/rc/settings", headers=env["h"], timeout=60, json={"faculty_id": SD.FAC, "department_id": env["dep"], "level": 1,
                                                                             "custom_keys": ["blank_as_zero"] if on else [], "blank_as_zero": on})
    assert r.status_code == 200, r.text
    return r.json()


def test_off_by_default(env):
    d, rows = sheet(env)
    assert d["blank_as_zero"] is False and d["zero_cells"] == 0 and len(d["pending_courses"]) == 1
    assert rows["F"]["sem"]["label"] == "غير مكتمل" and rows["F"]["cells"][2]["state"] == "pending"


def test_on_blank_counts_zero(env):
    assert toggle(env, True)["blank_as_zero"] is True
    d, rows = sheet(env)
    assert d["blank_as_zero"] is True and d["zero_cells"] == 1 and d["pending_courses"] == [] and d["unmarked_zero_courses"] == []
    c = rows["F"]["cells"][2]
    assert c["state"] == "second" and c["zero"] is True
    assert rows["F"]["sem"]["label"] == "دور ثانٍ" and rows["F"]["r1"]["pct"] == 50
    assert [x["state"] for x in rows["A"]["cells"]] == ["second", "second", "second", "pass"] and rows["D"]["sem"]["gpa"] == 3.5
    _, r2 = sheet(env, "second")
    assert "F" in r2


def test_ungraded_course_zero_with_warning(env):
    cid = env["cids"][2]
    saved = list(SD.db.rc_marks.find({"course_id": cid}))
    SD.db.rc_marks.update_many({"course_id": cid}, {"$set": {"first_exam": None}})
    try:
        d, rows = sheet(env)
        assert d["unmarked_zero_courses"] == ["TEST_R1_C3"] and d["pending_courses"] == []
        assert rows["D"]["sem"]["label"] == "دور ثانٍ" and rows["D"]["cells"][2]["zero"] is True
    finally:
        for m in saved:
            SD.db.rc_marks.update_one({"_id": m["_id"]}, {"$set": {"first_exam": m.get("first_exam")}})


def test_student_without_any_exam_stays_incomplete(env):
    q = {"student_db_id": env["studs"]["D"], "course_id": {"$in": env["cids"]}}
    saved = list(SD.db.rc_marks.find(q))
    SD.db.rc_marks.update_many(q, {"$set": {"first_exam": None}})
    try:
        d, rows = sheet(env)
        assert rows["D"]["sem"]["label"] == "غير مكتمل" and all(c["state"] == "pending" for c in rows["D"]["cells"])
        assert len(d["pending_courses"]) == 4 and rows["F"]["sem"]["label"] == "دور ثانٍ"
    finally:
        for m in saved:
            SD.db.rc_marks.update_one({"_id": m["_id"]}, {"$set": {"first_exam": m.get("first_exam")}})


def test_off_again(env):
    toggle(env, False)
    d, rows = sheet(env)
    assert d["blank_as_zero"] is False and rows["F"]["sem"]["label"] == "غير مكتمل"


def test_entry_sheet_opens_second_and_saves_zero(env):
    p = {"department_id": env["dep"], "level": 1, "semester_id": env["sem"]}
    cid, sid = env["cids"][2], env["studs"]["F"]

    def cell():
        g = requests.get(f"{API}/rc/entry-sheet", headers=env["h"], params=p, timeout=60).json()
        return next(c for r in g["rows"] if r["student_db_id"] == sid for c in r["cells"].values() if c["course_id"] == cid)
    put = lambda v: requests.put(f"{API}/rc/courses/{cid}/marks", headers=env["h"], json={"field": "second_exam", "marks": [{"student_db_id": sid, "value": v}]}, timeout=60).json()
    c = cell()
    assert c["first_exam"] is None and c["blocks"]["second_exam"] and c["z2"] is False
    assert put(60)["saved"] == 0  # الخيار مطفأ: مرفوض كما كان
    toggle(env, True)
    try:
        c = cell()
        assert c["z2"] is True and c["blocks"]["second_exam"] is None
        r = put(60)
        assert r["saved"] == 1, r
        c = cell()
        assert c["first_exam"] == 0 and c["second_exam"] == 60
        assert SD.db.rc_log.count_documents({"course_id": cid, "student_db_id": sid, "via": "auto_zero", "op_id": r["op_id"]}) == 1
    finally:
        SD.db.rc_marks.update_one({"course_id": cid, "student_db_id": sid}, {"$set": {"first_exam": None, "second_exam": None}})
        toggle(env, False)

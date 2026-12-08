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
    assert d["blank_as_zero"] is True and d["zero_cells"] == 1 and d["pending_courses"] == []
    c = rows["F"]["cells"][2]
    assert c["state"] == "second" and c["zero"] is True
    assert rows["F"]["sem"]["label"] == "دور ثانٍ" and rows["F"]["r1"]["pct"] == 50
    assert [x["state"] for x in rows["A"]["cells"]] == ["second", "second", "second", "pass"] and rows["D"]["sem"]["gpa"] == 3.5
    _, r2 = sheet(env, "second")
    assert "F" in r2


def test_ungraded_course_stays_incomplete(env):
    cid = env["cids"][2]
    saved = list(SD.db.rc_marks.find({"course_id": cid}))
    SD.db.rc_marks.update_many({"course_id": cid}, {"$set": {"first_exam": None}})
    try:
        d, rows = sheet(env)
        assert len(d["pending_courses"]) == 1 and rows["D"]["sem"]["label"] == "غير مكتمل" and d["zero_cells"] == 0
    finally:
        for m in saved:
            SD.db.rc_marks.update_one({"_id": m["_id"]}, {"$set": {"first_exam": m.get("first_exam")}})


def test_off_again(env):
    toggle(env, False)
    d, rows = sheet(env)
    assert d["blank_as_zero"] is False and rows["F"]["sem"]["label"] == "غير مكتمل"

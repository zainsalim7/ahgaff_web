# Results Center: prior results guard for multi-section courses (same name, different course docs) + sem.label decision in level sheet / xlsx.
# Seeds TEST_R1_* data (rc_r1_seed) + one extra section doc "TEST_R1_C4" (C4b); cleans everything by id.
import io
import os
import sys

import openpyxl
import pytest
import requests
from bson import ObjectId

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API
db = SD.db


@pytest.fixture(scope="module")
def env():
    st = SD.seed()
    st["h"] = SD.login()
    c4 = st["cids"][3]
    # section B of C4 (same name, different doc)
    c4b = str(db.courses.insert_one({"name": "TEST_R1_C4", "code": "TR1C4B", "level": 1, "department_id": st["dep"], "faculty_id": SD.FAC,
                                     "semester_id": st["sem"], "credit_hours": 2, "section": "B"}).inserted_id)
    st["cids"].append(c4b)
    # D: moved from C4(A) → C4b(B) (enrolled in section B only). B: removed from C4 → enrolled in neither section.
    for k in ("D", "B"):
        e = db.enrollments.find_one({"course_id": c4, "student_id": st["studs"][k]})
        db.enrollments.delete_one({"_id": e["_id"]})
        st["enr"].remove(str(e["_id"]))
    st["enr"].append(str(db.enrollments.insert_one({"course_id": c4b, "student_id": st["studs"]["D"]}).inserted_id))
    r = requests.put(f"{API}/rc/courses/{c4b}/marks", headers=st["h"], json={"field": "coursework", "marks": [{"student_db_id": st["studs"]["D"], "value": 30}]}, timeout=60)
    assert r.status_code == 200, r.text
    r = requests.put(f"{API}/rc/courses/{c4b}/marks", headers=st["h"], json={"field": "first_exam", "marks": [{"student_db_id": st["studs"]["D"], "value": 40}]}, timeout=60)
    assert r.status_code == 200, r.text
    requests.post(f"{API}/rc/courses/{c4b}/lock", headers=st["h"], json={"locked": True}, timeout=60)
    st["c4"], st["c4b"] = c4, c4b
    st["P"] = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
    yield st
    db.rc_prior_results.delete_many({"department_id": st["dep"], "semester_id": st["sem"]})
    SD.cleanup(st)


def sheet(env, rnd="first"):
    r = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": rnd}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    inv = {v: k for k, v in env["studs"].items()}
    return d, {inv[x["student_db_id"]]: x for x in d["rows"] if x["student_db_id"] in inv}


def put(env, k, cid, cw=30, ex=40):
    return requests.put(f"{API}/rc/prior-results", headers=env["h"], timeout=60,
                        json={**env["P"], "student_db_id": env["studs"][k], "course_id": cid, "coursework": cw, "exam": ex, "note": "TEST_prev"})


def test_01_sheet_has_two_sections(env):
    d, rows = sheet(env)
    # الشعبتان تُعرضان في عمود واحد للمقرر
    j = next(i for i, c in enumerate(d["courses"]) if env["c4"] in c.get("ids", [c["id"]]))
    assert set(d["courses"][j]["ids"]) == {env["c4"], env["c4b"]} and d["courses"][j]["sections"] == 2
    assert rows["D"]["cells"][j] is not None and not rows["D"]["cells"][j].get("prior")


def test_02_prior_on_other_section_rejected(env):
    r = put(env, "D", env["c4"])
    assert r.status_code == 400, r.text
    assert "مسجّل" in r.json()["detail"]


def test_03_template_skips_other_section(env):
    r = requests.get(f"{API}/rc/prior-results/template", headers=env["h"], params=env["P"], timeout=60)
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    d_rows = [x for x in rows if x and x[0] == "TR1903" and x[1] == "TEST_R1_C4"]
    b_rows = [x for x in rows if x and x[0] == "TR1901" and x[1] == "TEST_R1_C4"]
    assert d_rows == [], d_rows
    assert len(b_rows) == 1, b_rows  # one row per course name, not per section


def test_04_auto_preview_ok(env):
    r = requests.post(f"{API}/rc/prior-results/auto", headers=env["h"], json={**env["P"], "commit": False}, timeout=120)
    assert r.status_code == 200, r.text
    assert not [x for x in r.json()["rows"] if x["student_db_id"] == env["studs"]["D"] and x["course"] == "TEST_R1_C4"]


def test_05_level_sheet_ignores_injected_prior(env):
    db.rc_prior_results.insert_one({**env["P"], "student_db_id": env["studs"]["D"], "course_id": env["c4"], "coursework": 30, "exam": 40, "note": "TEST_inj"})
    d, rows = sheet(env)
    j = next(i for i, c in enumerate(d["courses"]) if env["c4"] in c.get("ids", [c["id"]]))
    assert not rows["D"]["cells"][j].get("prior")
    assert rows["D"]["sem"]["units"] == 10, rows["D"]["sem"]
    db.rc_prior_results.delete_one({**env["P"], "student_db_id": env["studs"]["D"], "course_id": env["c4"]})


def test_06_prior_unenrolled_counts(env):
    d0, rows0 = sheet(env)
    u0 = rows0["B"]["sem"]["units"]
    assert put(env, "B", env["c4"]).status_code == 200
    d, rows = sheet(env)
    j = [c["id"] for c in d["courses"]].index(env["c4"])
    assert rows["B"]["cells"][j]["prior"] is True
    assert rows["B"]["sem"]["units"] == u0 + 2


def test_07_second_section_prior_not_double_counted(env):
    d0, rows0 = sheet(env)
    u0 = rows0["B"]["sem"]["units"]
    r = put(env, "B", env["c4b"])
    print("PUT prior on section B after section A prior:", r.status_code, r.text[:200])
    d, rows = sheet(env)
    assert rows["B"]["sem"]["units"] == u0, "prior counted twice for same course name"
    db.rc_prior_results.delete_many({**env["P"], "student_db_id": env["studs"]["B"], "course_id": env["c4b"]})


def test_08_sem_label_decision(env):
    d, rows = sheet(env)
    lab = {k: v["sem"]["label"] for k, v in rows.items()}
    print(lab)
    assert lab["A"] == "فصل"
    assert lab["C"] == "دور ثانٍ"
    assert lab["D"] is None and rows["D"]["sem"]["gpa"] is not None
    for k, v in rows.items():
        if v.get("r1") and v["r1"].get("label"):
            assert v["sem"]["label"] == v["r1"]["label"], k
    assert rows["A"]["cum"]["label"] == "فصل"
    for rnd in ("second", "exc"):
        sheet(env, rnd)


def test_09_xlsx_names_plain(env):
    r = requests.get(f"{API}/rc/level-sheet/export", headers=env["h"], params={**env["P"], "round": "first", "fmt": "xlsx"}, timeout=90)
    assert r.status_code == 200
    vals = [str(c.value) for row in openpyxl.load_workbook(io.BytesIO(r.content)).active.iter_rows() for c in row if c.value is not None]
    assert "TEST_R1_A" in vals and not [v for v in vals if "TEST_R1_A (" in v]
    assert "فصل" in vals

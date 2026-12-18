# Results Center: sections of one course act as a single course (card, sheet, approval counters and stage approval)
import os
import sys

import pytest
import requests
from bson import ObjectId

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API, db = SD.API, SD.db


@pytest.fixture(scope="module")
def env():
    st = SD.seed()
    st["h"] = SD.login()
    c3, c4 = st["cids"][2], st["cids"][3]
    name = db.courses.find_one({"_id": ObjectId(c3)})["name"]
    db.courses.update_one({"_id": ObjectId(c3)}, {"$set": {"section": "أ"}})
    db.courses.update_one({"_id": ObjectId(c4)}, {"$set": {"name": name, "section": "ب"}})
    st["pair"], st["P"] = [c3, c4], {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
    yield st
    SD.cleanup(st)


def test_one_card_per_course(env):
    d = requests.get(f"{API}/rc/courses", headers=env["h"], params=env["P"], timeout=60).json()
    assert len(d["items"]) == 3 and d["sheet_count"] == 4
    g = next(x for x in d["items"] if len(x["ids"]) == 2)
    assert g["ids"] == env["pair"] and g["sections"] == ["أ", "ب"]


def test_sheet_merges_sections_from_either_id(env):
    parts = [requests.get(f"{API}/rc/courses/{c}/sheet", headers=env["h"], timeout=60).json() for c in env["pair"]]
    assert parts[0]["course"]["ids"] == parts[1]["course"]["ids"] == env["pair"]
    rows = parts[0]["rows"]
    assert {r["course_section"] for r in rows} == {"أ", "ب"} and {r["course_id"] for r in rows} == set(env["pair"])
    assert parts[0]["counts"]["students"] == len(rows) == len(parts[1]["rows"])


def test_workflow_counts_and_approves_course_as_one(env):
    s = requests.post(f"{API}/rc/workflow/status", headers=env["h"], json=env["P"], timeout=90).json()
    assert s["total"] == 3
    body = {**env["P"], "stage": "coursework", "course_ids": [env["pair"][1]]}
    db.rc_sheets.update_many({"course_id": {"$in": env["pair"]}}, {"$set": {"coursework_locked": False, "stages": {}}})
    pv = requests.post(f"{API}/rc/workflow/stage", headers=env["h"], json={**body, "action": "approve", "preview": True}, timeout=90).json()
    assert len(pv["items"]) == 1 and pv["items"][0]["ids"] == env["pair"]
    if pv["ok"]:
        r = requests.post(f"{API}/rc/workflow/stage", headers=env["h"], json={**body, "action": "approve"}, timeout=90)
        assert r.status_code == 200 and r.json()["ok"] == 1
        assert db.rc_sheets.count_documents({"course_id": {"$in": env["pair"]}, "coursework_locked": True}) == 2
    # partial legacy approval: one section only → shown as not approved, and can be reopened as a whole
    db.rc_sheets.update_one({"course_id": env["pair"][0]}, {"$set": {"coursework_locked": True}}, upsert=True)
    db.rc_sheets.update_one({"course_id": env["pair"][1]}, {"$set": {"coursework_locked": False}}, upsert=True)
    s = requests.post(f"{API}/rc/workflow/status", headers=env["h"], json=env["P"], timeout=90).json()
    assert next(c for c in s["courses"] if len(c["ids"]) == 2)["stages"]["coursework"]["approved"] is False
    r = requests.post(f"{API}/rc/workflow/stage", headers=env["h"], json={**body, "action": "reopen"}, timeout=90)
    assert r.status_code == 200 and r.json().get("ok") == 1, r.text
    assert db.rc_sheets.count_documents({"course_id": {"$in": env["pair"]}, "coursework_locked": True}) == 0


def test_exports_limited_to_selected_students(env):
    import io
    import openpyxl
    d = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": "first"}, timeout=90).json()
    ids = [r["student_db_id"] for r in d["rows"]][:2]
    regs = {str(r["reg_no"]) for r in d["rows"]}
    for url in ("level-sheet", "entry-sheet"):
        r = requests.post(f"{API}/rc/{url}/export", headers=env["h"], json={**env["P"], "round": "first", "fmt": "xlsx", "student_ids": ids}, timeout=120)
        assert r.status_code == 200, r.text
        ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
        found = {str(c.value) for row in ws.iter_rows() for c in row if c.value is not None} & regs
        assert len(found) == 2, (url, found)


def test_excluding_one_section_excludes_whole_course(env):
    key = f"{env['dep']}|1|{env['sem']}"
    db.rc_level_excluded.update_one({"_id": key}, {"$set": {"course_ids": [env["pair"][0]]}}, upsert=True)  # legacy partial exclusion
    try:
        g = requests.get(f"{API}/rc/level-excluded", headers=env["h"], params=env["P"], timeout=60).json()["courses"]
        assert len(g) == 3 and next(c for c in g if len(c["ids"]) == 2)["excluded"] is True
        d = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": "first"}, timeout=90).json()
        assert len(d["courses"]) == 2 and not any(set(env["pair"]) & set(c.get("ids", [c["id"]])) for c in d["courses"])
        assert requests.post(f"{API}/rc/workflow/status", headers=env["h"], json=env["P"], timeout=90).json()["total"] == 2
        r = requests.put(f"{API}/rc/level-excluded", headers=env["h"], json={**env["P"], "course_ids": [env["pair"][1]]}, timeout=60)
        assert r.status_code == 200 and r.json()["course_ids"] == sorted(env["pair"])
        assert requests.put(f"{API}/rc/level-excluded", headers=env["h"], json={**env["P"], "course_ids": []}, timeout=60).json()["course_ids"] == []
    finally:
        db.rc_level_excluded.delete_one({"_id": key})

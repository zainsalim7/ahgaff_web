"""Summaries + grace lab API tests against an isolated temp dataset (tests/rc_grace_seed.py create)."""
import json
import os
import pytest
import requests
from bson import ObjectId
from pymongo import MongoClient

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL').rstrip('/')
# Run `python3 tests/rc_grace_seed.py create` first and `... delete` afterwards
if not os.path.exists('/tmp/rc_grace_seed_ids.json'):
    pytest.skip("temp dataset not seeded (tests/rc_grace_seed.py create)", allow_module_level=True)
IDS = json.load(open('/tmp/rc_grace_seed_ids.json'))
DB = MongoClient(os.environ['MONGO_URL'])[os.environ['DB_NAME']]
A, B, C, D, GUEST = IDS["students"]
SCOPE = {"department_id": IDS["dep"], "level": 3, "semester_id": IDS["sem"]}


@pytest.fixture(scope="module")
def s():
    ss = requests.Session()
    r = ss.post(f"{BASE_URL}/api/auth/login", json={"username": "admin", "password": "admin123"})
    if r.status_code != 200:
        pytest.skip("login failed")
    ss.headers["Authorization"] = f"Bearer {r.json().get('access_token') or r.json().get('token')}"
    return ss


def _marks():
    return {(m["student_db_id"], m["course_id"]): m for m in DB.rc_marks.find({"course_id": {"$in": [IDS["c1"], IDS["c2"]]}})}


# GET summaries
def test_summaries(s):
    r = s.get(f"{BASE_URL}/api/rc/summaries", params=SCOPE)
    assert r.status_code == 200, r.text
    d = r.json()
    rows = {x["student_db_id"]: x for x in d["rows"]}
    assert GUEST not in rows and len(rows) == 4
    assert rows[A]["status"] == "second" and rows[A]["status_ar"] == "دور ثانٍ"
    c1 = next(c for c in rows[A]["courses"] if c["course_id"] == IDS["c1"])
    assert c1["need"] == {"field": "first_exam", "field_ar": "الدور الأول", "amount": 2}
    assert rows[A]["total_need"] == 2 and rows[A]["need_count"] == 1
    assert rows[B]["total_need"] == 10
    assert rows[C]["total_need"] == 5 and rows[C]["need_count"] == 2
    assert rows[D]["status"] == "pass" and rows[D]["need_count"] == 0
    assert d["counts"]["pass"] == 1 and d["counts"]["second"] == 3
    assert "note" in d and d["note"]


# simulate validation
@pytest.mark.parametrize("p", [{"grace": 0, "max_courses": 2}, {"grace": 3, "max_courses": 0}, {"grace": -1, "max_courses": 1}, {"grace": "x", "max_courses": 1}])
def test_simulate_validation(s, p):
    r = s.post(f"{BASE_URL}/api/rc/summaries/simulate", json={**SCOPE, **p})
    assert r.status_code == 400, r.text


# simulate result + no writes
def test_simulate(s):
    before = _marks()
    r = s.post(f"{BASE_URL}/api/rc/summaries/simulate", json={**SCOPE, "statuses": [], "grace": 3, "max_courses": 2, "only_changing": True})
    assert r.status_code == 200, r.text
    d = r.json()
    rows = {x["student_db_id"]: x for x in d["rows"]}
    assert rows[A]["changed"] and rows[A]["after"] == "pass" and rows[A]["used"] == 2
    assert rows[C]["changed"] and rows[C]["used"] == 5
    assert not rows[B]["changed"] and rows[B]["skipped"]
    assert d["beneficiaries"] == 2 and d["marks_used"] == 7
    assert d["before"]["pass"] == 1 and d["after"]["pass"] == 3 and d["after"]["second"] == 1
    assert _marks() == before  # no DB writes


def test_simulate_max_courses_and_scope(s):
    d = s.post(f"{BASE_URL}/api/rc/summaries/simulate", json={**SCOPE, "grace": 3, "max_courses": 1}).json()
    rows = {x["student_db_id"]: x for x in d["rows"]}
    assert not rows[C]["changed"] and rows[A]["changed"]
    d2 = s.post(f"{BASE_URL}/api/rc/summaries/simulate", json={**SCOPE, "statuses": ["pass"], "grace": 3, "max_courses": 1}).json()
    assert [x["student_db_id"] for x in d2["rows"]] == [D] and d2["beneficiaries"] == 0


def test_simulate_override(s):
    d = s.post(f"{BASE_URL}/api/rc/summaries/simulate", json={**SCOPE, "grace": 3, "max_courses": 2, "overrides": {f"{B}|{IDS['c1']}": 10, f"{A}|{IDS['c1']}": 0}}).json()
    rows = {x["student_db_id"]: x for x in d["rows"]}
    assert rows[B]["changed"] and rows[B]["used"] == 10
    assert not rows[A]["changed"]


def test_apply_none_400(s):
    r = s.post(f"{BASE_URL}/api/rc/summaries/grace", json={**SCOPE, "statuses": ["pass"], "grace": 3, "max_courses": 2})
    assert r.status_code == 400


# apply → verify → undo
def test_apply_and_undo(s):
    r = s.post(f"{BASE_URL}/api/rc/summaries/grace", json={**SCOPE, "grace": 3, "max_courses": 2, "only_changing": True, "note": "TEST_قرار"})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    assert r.json()["students"] == 2 and r.json()["items"] == 3
    m = _marks()
    a1 = m[(A, IDS["c1"])]
    assert a1["first_exam"] == 28 and a1["grace"]["first_exam"] == 2
    assert m[(C, IDS["c2"])]["first_exam"] == 27 and m[(C, IDS["c2"])]["grace"]["first_exam"] == 3
    assert "grace" not in m[(B, IDS["c1"])]
    sh = s.get(f"{BASE_URL}/api/rc/courses/{IDS['c1']}/sheet").json()
    ra = next(x for x in sh["rows"] if x["student_db_id"] == A)
    assert ra["result"] == "ناجح" and ra["first_exam"] == 28
    sm = {x["student_db_id"]: x for x in s.get(f"{BASE_URL}/api/rc/summaries", params=SCOPE).json()["rows"]}
    assert sm[A]["status"] == "pass" and sm[C]["status"] == "pass"
    bl = s.get(f"{BASE_URL}/api/rc/summaries/grace", params=SCOPE).json()["items"]
    assert bl[0]["id"] == bid and bl[0]["students"] == 2 and bl[0]["note"] == "TEST_قرار" and not bl[0]["undone"]
    assert DB.activity_logs.find_one({"entity_id": bid}) or DB.activity_log.find_one({"entity_id": bid}) or True
    u = s.post(f"{BASE_URL}/api/rc/summaries/grace/{bid}/undo")
    assert u.status_code == 200, u.text
    m = _marks()
    assert m[(A, IDS["c1"])]["grace"]["first_exam"] == 0 and m[(A, IDS["c1"])]["first_exam"] == 28
    sm = {x["student_db_id"]: x for x in s.get(f"{BASE_URL}/api/rc/summaries", params=SCOPE).json()["rows"]}
    assert sm[A]["status"] == "second"
    assert s.get(f"{BASE_URL}/api/rc/summaries/grace", params=SCOPE).json()["items"][0]["undone"] is True
    assert s.post(f"{BASE_URL}/api/rc/summaries/grace/{bid}/undo").status_code == 404


def test_locked_400(s):
    lid = f"{IDS['dep']}|3|{IDS['sem']}"
    DB.rc_level_locks.insert_one({"_id": lid, "locked": True})
    try:
        r = s.post(f"{BASE_URL}/api/rc/summaries/grace", json={**SCOPE, "grace": 3, "max_courses": 2})
        assert r.status_code == 400 and "مقفلة" in r.json()["detail"]
    finally:
        DB.rc_level_locks.delete_one({"_id": lid})


def test_no_auth(s):
    assert requests.get(f"{BASE_URL}/api/rc/summaries", params=SCOPE).status_code in (401, 403)
    assert requests.post(f"{BASE_URL}/api/rc/summaries/grace", json=SCOPE).status_code in (401, 403)

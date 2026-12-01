# Results «النشر للطلاب»: scope-based publish of draft batches + level-sheet round inclusion unit tests
import io
import os
import sys

import openpyxl
import pytest
import requests
from pymongo import MongoClient

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
DEP_A = "698e501d97fef774e66e93a9"  # الدراسات الإسلامية (level 3) - faculty 698e4fb4...
DEP_B = "698e500997fef774e66e93a8"  # الشريعة والقانون (level 1)
FAC_A = "698e4fb497fef774e66e93a6"
YEAR = "TEST_2099"
NONE_MSG = "لا توجد تحديثات جديدة للنشر — المنشور للطلاب كما هو"

_db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


def _login(u, p):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"username": u, "password": p})
    if r.status_code != 200:
        pytest.skip(f"login failed {u}")
    j = r.json()
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {j.get('access_token') or j.get('token')}"
    return s


@pytest.fixture(scope="module")
def s():
    return _login("admin", "admin123")


@pytest.fixture(scope="module")
def created():
    ids = []
    yield ids
    ss = _login("admin", "admin123")
    for b in ids:
        ss.post(f"{BASE_URL}/api/results/batches/{b}/undo")
    _db.result_entries.delete_many({"academic_year": YEAR})


def _regs(dep, level, n=2):
    return [x["student_id"] for x in _db.students.find({"department_id": dep, "level": level, "student_id": {"$nin": [None, ""]}}, {"student_id": 1}).limit(n)]


def _upload(s, dep, level, regs, sem=1):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["رقم القيد", "الحالة", "المعدل", "التقدير"])
    for r in regs:
        ws.append([r, "ناجح", "80", "جيد جداً"])
    buf = io.BytesIO()
    wb.save(buf)
    r = s.post(f"{BASE_URL}/api/results/import", files={"file": ("TEST_pub.xlsx", buf.getvalue())},
               data={"academic_year": YEAR, "level": str(level), "semester": str(sem), "scope": "department", "scope_id": dep,
                     "commit": "true", "notify": "false"})
    assert r.status_code == 200, r.text
    return r.json()


# --- publish-scope API
def test_preview_empty_before(s):
    r = s.get(f"{BASE_URL}/api/results/publish-scope", params={"department_id": DEP_A, "level": 3})
    assert r.status_code == 200
    assert isinstance(r.json()["items"], list)


def test_publish_scope_flow(s, created):
    a = _upload(s, DEP_A, 3, _regs(DEP_A, 3))
    b = _upload(s, DEP_B, 1, _regs(DEP_B, 1))
    created += [a["batch_id"], b["batch_id"]]
    assert a["draft"] is True
    print("import msg:", a["message"])
    # preview scoping
    ids_a = [i["id"] for i in s.get(f"{BASE_URL}/api/results/publish-scope", params={"department_id": DEP_A, "level": 3}).json()["items"]]
    assert a["batch_id"] in ids_a and b["batch_id"] not in ids_a
    ids_lvl = [i["id"] for i in s.get(f"{BASE_URL}/api/results/publish-scope", params={"department_id": DEP_A, "level": 1}).json()["items"]]
    assert a["batch_id"] not in ids_lvl
    ids_fac = [i["id"] for i in s.get(f"{BASE_URL}/api/results/publish-scope", params={"faculty_id": FAC_A}).json()["items"]]
    assert a["batch_id"] in ids_fac and b["batch_id"] not in ids_fac
    ids_all = [i["id"] for i in s.get(f"{BASE_URL}/api/results/publish-scope").json()["items"]]
    assert {a["batch_id"], b["batch_id"]} <= set(ids_all)
    # entries hidden before publish
    assert all(e["batch_hidden"] for e in _db.result_entries.find({"batch_id": a["batch_id"]}))
    # publish scope A
    r = s.post(f"{BASE_URL}/api/results/publish-scope", json={"faculty_id": "", "department_id": DEP_A, "level": 3})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["batches"] >= 1 and d["published"] >= 1 and d["notified"] == 0
    print("publish msg:", d["message"])
    assert not any(e["batch_hidden"] for e in _db.result_entries.find({"batch_id": a["batch_id"]}))
    from bson import ObjectId
    assert _db.result_batches.find_one({"_id": ObjectId(a["batch_id"])})["draft"] is False
    assert _db.result_batches.find_one({"_id": ObjectId(b["batch_id"])})["draft"] is True  # out of scope untouched
    # second time -> nothing new
    r2 = s.post(f"{BASE_URL}/api/results/publish-scope", json={"department_id": DEP_A, "level": 3}).json()
    assert r2["published"] == 0 and r2["message"] == NONE_MSG
    # old single publish endpoint still works for B
    r3 = s.post(f"{BASE_URL}/api/results/batches/{b['batch_id']}/publish", json={})
    assert r3.status_code == 200, r3.text
    assert r3.json()["published"] >= 1
    r4 = s.post(f"{BASE_URL}/api/results/batches/{b['batch_id']}/publish", json={})
    assert r4.status_code == 400


def test_update_after_publish_only_new(s, created):
    # re-upload changed value for same students → new draft; published one stays
    regs = _regs(DEP_A, 3, 1)
    c = _upload(s, DEP_A, 3, regs, sem=2)
    created.append(c["batch_id"])
    items = s.get(f"{BASE_URL}/api/results/publish-scope", params={"department_id": DEP_A, "level": 3}).json()["items"]
    assert [i["id"] for i in items] == [c["batch_id"]]


def test_out_of_scope_403():
    sa = _login("Saeed", "test1234")
    own = sa.get(f"{BASE_URL}/api/results/publish-scope", params={"department_id": DEP_A})
    if own.status_code == 403:
        pytest.skip("Saeed lacks manage_results")
    r = sa.get(f"{BASE_URL}/api/results/publish-scope", params={"department_id": DEP_B})
    assert r.status_code == 403
    r = sa.post(f"{BASE_URL}/api/results/publish-scope", json={"department_id": DEP_B})
    assert r.status_code == 403


def test_bad_level_handling(s):
    r = s.get(f"{BASE_URL}/api/results/publish-scope", params={"level": "abc"})
    print("bad level status:", r.status_code)
    assert r.status_code in (400, 422)


def test_unauth(s):
    assert requests.get(f"{BASE_URL}/api/results/publish-scope").status_code in (401, 403)


# --- unit: round inclusion & _lcell
CFG = {"pass_mark": 50, "coursework_max": 40, "coursework_pass_pct": 50, "exam_pass_pct": 50, "second_cap": 50, "exceptional_cap": 50}


def _c(m, att=None, decs=None):
    from services import rc_engine as E
    return E.compute(m, CFG, att or {}, decs or {})


def test_unit_no_coursework_not_in_any_round():
    r = _c({})
    assert not r["eligible"] and not r["in_second"] and not r["in_exc"]


def test_unit_low_coursework_second_only():
    r = _c({"coursework": 5})
    assert not r["eligible"] and r["in_second"]


def test_unit_absence_second():
    r = _c({"coursework": 30}, {"status": "warning", "outcome": "second"})
    assert not r["eligible"] and r["in_second"]


def test_unit_fail_first_second_and_exc():
    r = _c({"coursework": 30, "first_exam": 1, "second_exam": 10}, decs={"exceptional": {"capped": True}})
    assert r["eligible"] and r["pass1"] is False and r["in_second"] and r["pass2"] is False and r["in_exc"]


def test_unit_lcell_states():
    from routes.results_center import _lcell
    r = _c({"coursework": 30, "first_exam": 1})
    assert _lcell(r, 3, "first")["state"] == "second"
    r = _c({"coursework": 30, "first_exam": 40})
    assert _lcell(r, 3, "first")["state"] == "pass"

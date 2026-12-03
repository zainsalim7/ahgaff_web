"""استثناءات الأهلية: النطاقات، الأسبقية، السبب الإلزامي، الصلاحية، وحارس الاعتماد"""
import os

import pytest
import requests

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
BASE = {"department_id": "698e501d97fef774e66e93a9", "level": 3, "semester_id": "698e5cc524745fb79482e099"}


def _login(u, p):
    return {"Authorization": f"Bearer {requests.post(f'{API}/auth/login', json={'username': u, 'password': p}).json()['access_token']}"}


@pytest.fixture(scope="module")
def ctx():
    A = _login("admin", "admin123")
    d = requests.get(f"{API}/reports/absence-summary", params=BASE, headers=A).json()
    bad = [r for r in d["rows"] if "dismiss" in r["outcomes"]]
    if len(bad) < 2:
        pytest.skip("لا يوجد طلاب مفصولون بالغياب في بيانات الاختبار")
    ids = []
    yield {"A": A, "d": d, "bad": bad, "ids": ids}
    for i in ids:
        requests.post(f"{API}/rc/eligibility-overrides/{i}/cancel", headers=A)


def _summary(A):
    return requests.get(f"{API}/reports/absence-summary", params=BASE, headers=A).json()


def _add(ctx, **kw):
    r = requests.post(f"{API}/rc/eligibility-overrides", json={**BASE, **kw}, headers=ctx["A"])
    if r.status_code == 200:
        ctx["ids"].append(r.json()["id"])
    return r


def test_validation(ctx):
    sid = ctx["bad"][0]["student_db_id"]
    assert _add(ctx, scope="student", student_id=sid, outcome="first", reason="x").status_code == 400
    assert _add(ctx, scope="student", student_id=sid, outcome="bad", reason="قرار رقم 1").status_code == 400
    assert _add(ctx, scope="x", outcome="first", reason="قرار رقم 1").status_code == 400
    assert _add(ctx, scope="course", course_id="000000000000000000000000", outcome="first", reason="قرار رقم 1").status_code == 400


def test_permission(ctx):
    S = _login("Saeed", "test1234")
    r = requests.post(f"{API}/rc/eligibility-overrides", json={**BASE, "scope": "level", "outcome": "first", "reason": "قرار رقم 1"}, headers=S)
    assert r.status_code == 403


def test_student_then_level_precedence(ctx):
    A, b0, b1 = ctx["A"], ctx["bad"][0], ctx["bad"][1]
    before = _summary(A)["counts"]
    r = _add(ctx, scope="student", student_id=b0["student_db_id"], outcome="takmili", reason="قرار العميد رقم 12")
    assert r.status_code == 200, r.text
    d = _summary(A)
    row = next(x for x in d["rows"] if x["student_db_id"] == b0["student_db_id"])
    cell = next(c for c in row["cells"] if c)
    assert cell["outcome"] == "takmili" and cell["override"] and cell["override_from"] == "فصل"
    assert cell["unexcused"] == next(c for c in b0["cells"] if c)["unexcused"]  # الساعات لا تُمسّ
    assert d["counts"]["dismiss"] == before["dismiss"] - 1
    # مستوى كامل ← الجميع دور أول إلا من له استثناء خاص
    assert _add(ctx, scope="level", outcome="first", reason="تعطل الدراسة للمستوى").status_code == 200
    d = _summary(A)
    assert d["counts"]["dismiss"] == 0 and d["counts"]["takmili"] >= 1
    row1 = next(x for x in d["rows"] if x["student_db_id"] == b1["student_db_id"])
    assert row1["outcomes"] == ["first"]
    lst = requests.get(f"{API}/rc/eligibility-overrides", params=BASE, headers=A).json()
    assert len(lst["items"]) >= 2 and "frozen" in lst
    # استبدال: استثناء جديد لنفس الطالب يُلغي القديم
    assert _add(ctx, scope="student", student_id=b0["student_db_id"], outcome="repeat", reason="قرار العميد رقم 13").status_code == 200
    lst = requests.get(f"{API}/rc/eligibility-overrides", params=BASE, headers=A).json()["items"]
    assert sum(1 for o in lst if o["student_id"] == b0["student_db_id"]) == 1
    # الإلغاء يعيد الحساب الحازم
    for i in list(ctx["ids"]):
        requests.post(f"{API}/rc/eligibility-overrides/{i}/cancel", headers=A)
    ctx["ids"].clear()
    assert _summary(A)["counts"] == before


def test_frozen_guard(ctx):
    from pymongo import MongoClient
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    k = f"{BASE['department_id']}|{BASE['level']}|{BASE['semester_id']}"
    prev = db.rc_absence_freeze.find_one({"_id": k})
    db.rc_absence_freeze.update_one({"_id": k}, {"$set": {"frozen": True}}, upsert=True)
    try:
        r = _add(ctx, scope="level", outcome="first", reason="قرار رقم 1")
        assert r.status_code == 400 and "فك اعتمادها" in r.json()["detail"]
    finally:
        if prev:
            db.rc_absence_freeze.replace_one({"_id": k}, prev)
        else:
            db.rc_absence_freeze.delete_one({"_id": k})

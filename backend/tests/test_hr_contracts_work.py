"""عقود بالساعة والعمل المقطوع: الساعات (إدارة/موظف/بصمة) ومراحل التسليم والاعتماد"""
import os

import pytest
import requests
from vp_sig import sig_payload

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api/hr/contracts"


def _login(u, p):
    r = requests.post(API.replace("/hr/contracts", "/auth/login"), json={"username": u, "password": p})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def ctx():
    A, E = _login("admin", "admin123"), _login("EMP-100", "EMP-100")
    me = requests.get(API.replace("/hr/contracts", "/hr/employees/me"), headers=E).json()
    tpls = {t.get("pay_type"): t["id"] for t in requests.get(f"{API}/templates", headers=A).json()}
    yield {"A": A, "E": E, "eid": me["profile"]["id"], "tpls": tpls}
    from bson import ObjectId
    from pymongo import MongoClient
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    db.hr_contracts.delete_many({"fields.job_title": {"$regex": "^TEST_HW"}})


def _issue(ctx, fields, milestones=None, pay_type="monthly"):
    A, E = ctx["A"], ctx["E"]
    r = requests.post(API, json={"employee_id": ctx["eid"], "template_id": ctx["tpls"][pay_type], "fields": {**fields, "pay_type": pay_type}, "milestones": milestones or []}, headers=A)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert requests.post(f"{API}/{cid}/send", headers=A).status_code == 200
    assert requests.post(f"{API}/{cid}/accept", json=sig_payload(), headers=E).status_code == 200
    assert requests.post(f"{API}/{cid}/issue", headers=A).status_code == 200
    return cid


def test_seeded_templates(ctx):
    assert {"monthly", "hourly", "piece"} <= set(ctx["tpls"])


def test_hourly(ctx):
    A, E = ctx["A"], ctx["E"]
    assert requests.post(API, json={"employee_id": ctx["eid"], "template_id": ctx["tpls"]["hourly"], "fields": {"job_title": "TEST_HW x", "pay_type": "hourly"}}, headers=A).status_code == 400
    cid = _issue(ctx, {"job_title": "TEST_HW ساعات", "hourly_rate": 1000, "max_hours_month": 10}, pay_type="hourly")
    H = lambda h, **b: requests.post(f"{API}/{cid}/hours", json=b, headers=h)
    assert H(A, date="2026-11-02", hours=4, note="تصوير").status_code == 200
    r = H(E, date="2026-11-03", hours=3)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    pid = r.json()["id"]
    assert H(E, date="2026-11-03", hours=2).status_code == 400  # same day
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert c["balance"]["credit"] == 4000 and c["hours_sum"] == {"approved": 4, "pending": 3}
    assert requests.post(f"{API}/{cid}/hours/{pid}/approve", headers=E).status_code == 403
    assert requests.post(f"{API}/{cid}/hours/{pid}/approve", headers=A).status_code == 200
    r = H(E, date="2026-11-04", hours=5)
    assert requests.post(f"{API}/{cid}/hours/{r.json()['id']}/approve", headers=A).status_code == 400  # cap 10
    assert requests.post(f"{API}/{cid}/hours/{r.json()['id']}/reject", json={"note": "يتجاوز"}, headers=A).status_code == 200
    r = requests.post(f"{API}/{cid}/hours/from-attendance", json={"date_from": "2026-11-01", "date_to": "2026-11-30"}, headers=A)
    assert r.status_code == 200 and "added" in r.json()
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert c["balance"]["credit"] == round(c["hours_sum"]["approved"] * 1000, 2)
    assert requests.post(f"{API}/{cid}/ledger", json={"kind": "hours", "amount": 1, "date": "2026-11-05"}, headers=A).status_code == 400
    h1 = next(h for h in c["hours"] if h["date"] == "2026-11-02")
    assert requests.delete(f"{API}/{cid}/hours/{h1['id']}", headers=E).status_code == 400
    assert requests.delete(f"{API}/{cid}/hours/{h1['id']}", headers=A).status_code == 200
    c2 = requests.get(f"{API}/{cid}", headers=A).json()
    assert c2["balance"]["credit"] == c["balance"]["credit"] - 4000
    assert requests.get(f"{API}/{cid}/pdf", headers=E).status_code == 200


def test_monthly_plus_hours(ctx):
    A = ctx["A"]
    cid = _issue(ctx, {"job_title": "TEST_HW شهري+ساعات", "salary": 50000, "hourly_rate": 500})
    assert requests.post(f"{API}/{cid}/ledger", json={"kind": "accrual", "amount": 50000, "date": "2026-11-30", "period": "2026-11"}, headers=A).status_code == 200
    assert requests.post(f"{API}/{cid}/hours", json={"date": "2026-11-10", "hours": 2}, headers=A).status_code == 200
    assert requests.get(f"{API}/{cid}", headers=A).json()["balance"]["credit"] == 51000


def test_piece(ctx):
    A, E = ctx["A"], ctx["E"]
    bad = requests.post(API, json={"employee_id": ctx["eid"], "template_id": ctx["tpls"]["piece"], "fields": {"job_title": "TEST_HW x", "pay_type": "piece", "piece_total": 100000},
                                   "milestones": [{"name": "مسودة", "amount": 30000}]}, headers=A)
    assert bad.status_code == 400
    cid = _issue(ctx, {"job_title": "TEST_HW مقطوع", "piece_total": 100000, "work_description": "تصميم دليل"}, pay_type="piece",
                 milestones=[{"name": "المسودة", "amount": 30000, "due_date": "2026-12-01"}, {"name": "النهائي", "amount": 70000}])
    c = requests.get(f"{API}/{cid}", headers=A).json()
    m1, m2 = c["milestones"]
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/submit", data={"note": ""}, headers=E).status_code == 400
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/submit", data={"note": "أرسلت المسودة"}, headers=E).status_code == 200
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/reject", json={"note": "عدّل الفصل الثاني"}, headers=A).status_code == 200
    r = requests.post(f"{API}/{cid}/milestones/{m1['id']}/submit", data={"note": "بعد التعديل"}, files={"file": ("d.pdf", b"%PDF-1.4 test", "application/pdf")}, headers=E)
    assert r.status_code == 200, r.text
    assert requests.get(f"{API}/{cid}/milestones/{m1['id']}/file", headers=A).status_code == 200
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/approve", headers=E).status_code == 403
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/approve", headers=A).status_code == 200
    assert requests.post(f"{API}/{cid}/milestones/{m2['id']}/approve", headers=A).status_code == 200  # direct approval
    c = requests.get(f"{API}/{cid}", headers=E).json()
    assert c["balance"]["credit"] == 100000 and c["milestones_done"] == 100000
    assert requests.post(f"{API}/{cid}/ledger", json={"kind": "payment", "amount": 100000, "date": "2026-11-30"}, headers=A).status_code == 200
    assert requests.post(f"{API}/{cid}/milestones/{m2['id']}/reopen", headers=A).status_code == 400  # paid against
    for p in ("pdf", "statement"):
        assert requests.get(f"{API}/{cid}/{p}", headers=E).status_code == 200

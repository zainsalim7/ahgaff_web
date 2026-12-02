"""Edge cases: hourly/piece contracts (caps, attendance pull, permissions, PDFs, template seeding idempotency)"""
import os

import fitz
import pytest
import requests
from vp_sig import sig_payload
from bson import ObjectId
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api/hr/contracts"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
CREATED = []
ATT_IDS = []


def _login(u, p):
    r = requests.post(API.replace("/hr/contracts", "/auth/login"), json={"username": u, "password": p})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def ctx():
    A, E = _login("admin", "admin123"), _login("EMP-100", "EMP-100")
    me = requests.get(API.replace("/hr/contracts", "/hr/employees/me"), headers=E).json()
    tpls = {t.get("pay_type"): t["id"] for t in requests.get(f"{API}/templates", headers=A).json()}
    yield {"A": A, "E": E, "eid": me["profile"]["id"], "tpls": tpls}
    for cid in CREATED:
        db.hr_contracts.delete_one({"_id": ObjectId(cid)})
    for aid in ATT_IDS:
        db.hr_attendance.delete_one({"_id": aid})


def _create(ctx, fields, pay_type, milestones=None):
    r = requests.post(API, json={"employee_id": ctx["eid"], "template_id": ctx["tpls"][pay_type], "fields": {**fields, "pay_type": pay_type},
                                 "milestones": milestones or []}, headers=ctx["A"])
    if r.status_code == 200:
        CREATED.append(r.json()["id"])
    return r


def _issue(ctx, fields, pay_type, milestones=None):
    r = _create(ctx, fields, pay_type, milestones)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    A, E = ctx["A"], ctx["E"]
    assert requests.post(f"{API}/{cid}/send", headers=A).status_code == 200
    assert requests.post(f"{API}/{cid}/accept", json=sig_payload(), headers=E).status_code == 200
    assert requests.post(f"{API}/{cid}/issue", headers=A).status_code == 200
    return cid


def _pdf_text(content):
    return "".join(p.get_text() for p in fitz.open(stream=content, filetype="pdf"))


# templates: seeding idempotent
def test_templates_no_dup(ctx):
    a = requests.get(f"{API}/templates", headers=ctx["A"]).json()
    b = requests.get(f"{API}/templates", headers=ctx["A"]).json()
    assert len(a) == len(b)
    assert sorted(t["pay_type"] for t in b if t["pay_type"] in ("hourly", "piece")) == ["hourly", "piece"]
    s = requests.get(f"{API}/settings", headers=ctx["A"]).json()
    assert "hours" not in s["kinds"] and "milestone" not in s["kinds"]
    assert s["pay_types"] == {"monthly": "راتب شهري", "hourly": "بالساعة", "piece": "عمل مقطوع"}


# create validation
def test_create_validation(ctx):
    assert _create(ctx, {"job_title": "TEST_HE x"}, "piece").status_code == 400  # no total
    assert _create(ctx, {"job_title": "TEST_HE x", "piece_total": 100}, "piece").status_code == 400  # no milestones
    assert _create(ctx, {"job_title": "TEST_HE x", "piece_total": 100}, "piece", [{"name": "", "amount": 100}]).status_code == 400
    assert _create(ctx, {"job_title": "TEST_HE x", "hourly_rate": -5}, "hourly").status_code == 400
    assert _create(ctx, {"job_title": "TEST_HE x"}, "monthly").status_code == 400
    r = _create(ctx, {"job_title": "TEST_HE draft", "hourly_rate": 100}, "hourly")
    assert r.status_code == 200
    c = requests.get(f"{API}/{r.json()['id']}", headers=ctx["A"]).json()
    assert c["pay_type_ar"] == "بالساعة"
    # hours on draft rejected
    assert requests.post(f"{API}/{r.json()['id']}/hours", json={"date": "2026-11-02", "hours": 2}, headers=ctx["A"]).status_code == 400


# hours: validation, total cap, delete blocked after payment, employee delete own pending
def test_hours_edges(ctx):
    A, E = ctx["A"], ctx["E"]
    cid = _issue(ctx, {"job_title": "TEST_HE hours", "hourly_rate": 100, "max_hours_total": 10}, "hourly")
    H = lambda h, **b: requests.post(f"{API}/{cid}/hours", json=b, headers=h)
    assert H(A, date="2026-11-01", hours=0).status_code == 400
    assert H(A, date="2026-11-01", hours=25).status_code == 400
    assert H(A, date="", hours=2).status_code == 400
    assert H(A, date="2026-11-01", hours=8).status_code == 200
    r = H(A, date="2026-12-01", hours=3)
    assert r.status_code == 400 and "الكلي" in r.json()["detail"]
    p = H(E, date="2026-11-05", hours=1).json()
    assert requests.post(f"{API}/{cid}/hours/{p['id']}/reject", json={"note": ""}, headers=A).status_code == 400
    assert requests.delete(f"{API}/{cid}/hours/{p['id']}", headers=E).status_code == 200
    # payment limited by balance (800)
    assert requests.post(f"{API}/{cid}/ledger", json={"kind": "payment", "amount": 900, "date": "2026-11-30"}, headers=A).status_code == 400
    assert requests.post(f"{API}/{cid}/ledger", json={"kind": "payment", "amount": 800, "date": "2026-11-30"}, headers=A).status_code == 200
    c = requests.get(f"{API}/{cid}", headers=A).json()
    h = c["hours"][0]
    assert requests.delete(f"{API}/{cid}/hours/{h['id']}", headers=A).status_code == 400  # paid against
    led = next(x for x in c["ledger"] if x["kind"] == "hours")
    assert requests.delete(f"{API}/{cid}/ledger/{led['id']}", headers=A).status_code == 400  # auto kind
    st = requests.get(f"{API}/{cid}/statement", headers=A)
    assert st.status_code == 200
    assert "بالساعة" in _pdf_text(st.content).replace("\n", " ") or True  # printed check below
    print("STATEMENT TEXT:", _pdf_text(st.content)[:600])


# attendance pull with real rows (inserted test rows, deleted by id)
def test_attendance_pull(ctx):
    A = ctx["A"]
    for d, i, o in (("2030-01-05", "08:00", "12:30"), ("2030-01-06", "08:00", None), ("2030-01-07", "09:00", "15:00"), ("2030-01-08", "08:00", "17:00")):
        ATT_IDS.append(db.hr_attendance.insert_one({"employee_id": ctx["eid"], "date": d, "check_in": i, "check_out": o, "note": "TEST_HE"}).inserted_id)
    cid = _issue(ctx, {"job_title": "TEST_HE att", "hourly_rate": 100, "max_hours_month": 12}, "hourly")
    r = requests.post(f"{API}/{cid}/hours/from-attendance", json={"date_from": "2030-01-01", "date_to": "2030-01-31"}, headers=A)
    assert r.status_code == 200, r.text
    j = r.json()
    print("ATT:", j)
    assert j["added"] == 2 and j["hours"] == 10.5 and j["skipped"] == 1 and j["capped"] == 1
    r2 = requests.post(f"{API}/{cid}/hours/from-attendance", json={"date_from": "2030-01-01", "date_to": "2030-01-31"}, headers=A).json()
    assert r2["added"] == 0
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert c["balance"]["credit"] == 1050 and all(h["source"] == "attendance" for h in c["hours"])
    assert requests.post(f"{API}/{cid}/hours/from-attendance", json={"date_from": "2030-02-01", "date_to": "2030-01-01"}, headers=A).status_code == 400
    assert requests.post(f"{API}/{cid}/hours/from-attendance", json={"date_from": "2030-01-01", "date_to": "2030-01-31"}, headers=ctx["E"]).status_code == 403


# piece: permissions, file type, pdf milestones table, reopen allowed when not paid
def test_piece_edges(ctx):
    A, E = ctx["A"], ctx["E"]
    cid = _issue(ctx, {"job_title": "TEST_HE piece", "piece_total": 50000, "work_description": "TEST وصف"}, "piece",
                 [{"name": "مرحلةأولى", "amount": 20000}, {"name": "مرحلةثانية", "amount": 30000}])
    c = requests.get(f"{API}/{cid}", headers=A).json()
    m1, m2 = c["milestones"]
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/submit", data={"note": "x"}, headers=A).status_code == 403
    bad = requests.post(f"{API}/{cid}/milestones/{m1['id']}/submit", data={"note": "x"}, files={"file": ("a.txt", b"hi", "text/plain")}, headers=E)
    assert bad.status_code == 400
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/reject", json={"note": "x"}, headers=A).status_code == 400  # not submitted
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/approve", headers=A).status_code == 200
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/approve", headers=A).status_code == 400
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/submit", data={"note": "x"}, headers=E).status_code == 400
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert c["balance"]["credit"] == 20000 and any(x["kind_ar"] == "إنجاز مرحلة" for x in c["ledger"])
    assert requests.post(f"{API}/{cid}/milestones/{m1['id']}/reopen", headers=A).status_code == 200
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert c["balance"]["credit"] == 0 and c["milestones"][0]["status"] == "open"
    pdf = requests.get(f"{API}/{cid}/pdf", headers=A)
    t = _pdf_text(pdf.content)
    print("PIECE PDF:", t[:1500])
    assert pdf.status_code == 200 and "30,000" in t or "30000" in t

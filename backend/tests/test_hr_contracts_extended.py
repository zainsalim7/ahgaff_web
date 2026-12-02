"""عقود الموظفين — اختبارات موسّعة: الصلاحيات بين الموظفين، الحالات الحدّية، النماذج، كشف الحساب"""
import os

import pytest
import requests
from vp_sig import sig_payload

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
H = "/hr/contracts"


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def ctx():
    A, E, E2 = _login("admin", "admin123"), _login("EMP-100", "EMP-100"), _login("EMP-200", "EMP-200")
    eid = (requests.get(f"{API}/hr/employees/me", headers=E).json().get("profile") or {}).get("id")
    assert eid
    tid = requests.get(f"{API}{H}/templates", headers=A).json()[0]["id"]
    created = {"contracts": [], "templates": []}
    yield {"A": A, "E": E, "E2": E2, "eid": eid, "tid": tid, "created": created}
    from bson import ObjectId
    from pymongo import MongoClient
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    for cid in created["contracts"]:
        db.hr_contracts.delete_one({"_id": ObjectId(cid)})
    for t in created["templates"]:
        db.hr_contract_templates.delete_one({"_id": ObjectId(t)})


def _new(ctx, **fields):
    pre = requests.get(f"{API}{H}/prefill/{ctx['eid']}", headers=ctx["A"]).json()
    f = {**pre["fields"], "job_title": "TEST_HCX", "salary": 50000, **fields}
    r = requests.post(f"{API}{H}", json={"employee_id": ctx["eid"], "template_id": ctx["tid"], "fields": f}, headers=ctx["A"])
    assert r.status_code == 200, r.text
    ctx["created"]["contracts"].append(r.json()["id"])
    assert r.json()["ref_no"].startswith("HC-")
    return r.json()["id"], f


# Prefill + list/kpi
def test_prefill_and_list(ctx):
    pre = requests.get(f"{API}{H}/prefill/{ctx['eid']}", headers=ctx["A"]).json()
    assert pre["employee"]["employee_no"] == "EMP-100"
    cid, _ = _new(ctx)
    d = requests.get(f"{API}{H}", params={"q": "EMP-100"}, headers=ctx["A"]).json()
    assert any(x["id"] == cid and x["status"] == "draft" for x in d["items"])
    assert d["counts"]["draft"] >= 1
    assert all(x["id"] != cid for x in requests.get(f"{API}{H}/my", headers=ctx["E"]).json()["items"])


# Validation
def test_fixed_duration_validation(ctx):
    pre = requests.get(f"{API}{H}/prefill/{ctx['eid']}", headers=ctx["A"]).json()
    f = {**pre["fields"], "job_title": "TEST_HCX", "duration_type": "fixed", "start_date": "2026-12-01", "end_date": "2026-01-01"}
    r = requests.post(f"{API}{H}", json={"employee_id": ctx["eid"], "template_id": ctx["tid"], "fields": f}, headers=ctx["A"])
    assert r.status_code == 400
    r = requests.post(f"{API}{H}", json={"employee_id": ctx["eid"], "template_id": ctx["tid"], "fields": {**f, "salary": -5}}, headers=ctx["A"])
    assert r.status_code == 400
    r = requests.post(f"{API}{H}", json={"employee_id": ctx["eid"], "fields": f}, headers=ctx["A"])
    assert r.status_code == 400  # no template


# Permissions: employees on admin endpoints, cross-employee isolation
def test_permissions(ctx):
    cid, f = _new(ctx)
    E, E2, A = ctx["E"], ctx["E2"], ctx["A"]
    for m, p in (("get", "/settings"), ("get", "/templates"), ("get", ""), ("get", "/employees"), ("get", f"/prefill/{ctx['eid']}")):
        assert getattr(requests, m)(f"{API}{H}{p}", headers=E).status_code == 403, p
    assert requests.post(f"{API}{H}/{cid}/send", headers=E).status_code == 403
    assert requests.post(f"{API}{H}/{cid}/send", headers=A).status_code == 200
    assert requests.get(f"{API}{H}/{cid}", headers=E).status_code == 200
    for p in ("", "/pdf", "/statement"):
        assert requests.get(f"{API}{H}/{cid}{p}", headers=E2).status_code == 403, p
    assert requests.post(f"{API}{H}/{cid}/accept", json=sig_payload(), headers=E2).status_code == 403
    assert requests.post(f"{API}{H}/{cid}/return", json={"note": "x"}, headers=E2).status_code == 403
    assert requests.post(f"{API}{H}/{cid}/return", json={"note": "  "}, headers=E).status_code == 400
    assert requests.post(f"{API}{H}/{cid}/issue", headers=E).status_code == 403
    # only draft deletable
    assert requests.delete(f"{API}{H}/{cid}", headers=A).status_code == 400
    # recall → draft → delete → 404
    assert requests.post(f"{API}{H}/{cid}/recall", headers=A).status_code == 200
    assert requests.get(f"{API}{H}/{cid}", headers=E).status_code == 403
    assert requests.delete(f"{API}{H}/{cid}", headers=A).status_code == 200
    assert requests.get(f"{API}{H}/{cid}", headers=A).status_code == 404


# Ledger edge cases
def test_ledger_edges(ctx):
    A, E, E2 = ctx["A"], ctx["E"], ctx["E2"]
    cid, _ = _new(ctx)
    requests.post(f"{API}{H}/{cid}/send", headers=A)
    assert requests.put(f"{API}{H}/{cid}", json={"employee_id": ctx["eid"], "fields": {"salary": 1}}, headers=A).status_code == 400  # not editable when sent
    assert requests.post(f"{API}{H}/{cid}/accept", json=sig_payload(), headers=E).status_code == 200
    assert requests.post(f"{API}{H}/{cid}/accept", json=sig_payload(), headers=E).status_code == 400
    assert requests.post(f"{API}{H}/{cid}/issue", headers=A).status_code == 200
    L = lambda h=A, **b: requests.post(f"{API}{H}/{cid}/ledger", json=b, headers=h)
    assert L(h=E, kind="bonus", amount=10, date="2026-11-01").status_code == 403
    assert L(kind="xxx", amount=10, date="2026-11-01").status_code == 400
    assert L(kind="bonus", amount=0, date="2026-11-01").status_code == 400
    assert L(kind="bonus", amount=10, date="").status_code == 400
    assert L(kind="accrual", amount=50000, date="2026-10-31", period="2026-10").status_code == 200
    p1 = L(kind="payment", amount=30000, date="2026-11-01").json()["id"]
    # pending 30000 reduces available to 20000
    assert L(kind="payment", amount=25000, date="2026-11-01").status_code == 400
    p2 = L(kind="payment", amount=20000, date="2026-11-01").json()["id"]
    c = requests.get(f"{API}{H}/{cid}", headers=A).json()
    assert c["balance"] == {"credit": 50000, "debit": 0, "balance": 50000, "pending": 50000}
    # other employee cannot confirm
    assert requests.post(f"{API}{H}/{cid}/ledger/{p1}/confirm", headers=E2).status_code == 403
    # dispute then confirm a disputed entry
    assert requests.post(f"{API}{H}/{cid}/ledger/{p1}/dispute", json={"note": ""}, headers=E).status_code == 400
    assert requests.post(f"{API}{H}/{cid}/ledger/{p1}/dispute", json={"note": "TEST لم يصل"}, headers=E).status_code == 200
    r = requests.post(f"{API}{H}/{cid}/ledger/{p1}/confirm", headers=E)
    assert r.status_code == 200 and r.json()["receipt_no"].startswith("HR-RC-2026-")
    assert requests.post(f"{API}{H}/{cid}/ledger/{p1}/confirm", headers=E).status_code == 400  # double confirm
    # admin can delete pending entry, not received
    assert requests.delete(f"{API}{H}/{cid}/ledger/{p2}", headers=A).status_code == 200
    assert requests.delete(f"{API}{H}/{cid}/ledger/{p1}", headers=A).status_code == 400
    c = requests.get(f"{API}{H}/{cid}", headers=E).json()
    assert c["balance"]["balance"] == 20000 and c["balance"]["debit"] == 30000 and c["balance"]["pending"] == 0
    assert any(r["receipt_no"] for r in c["ledger_rows"])
    # receipts: none for non-received
    assert requests.get(f"{API}{H}/{cid}/ledger/{p2}/receipt", headers=E).status_code == 404
    r = requests.get(f"{API}{H}/{cid}/ledger/{p1}/receipt", headers=A)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert requests.get(f"{API}{H}/{cid}/ledger/{p1}/receipt", headers=E2).status_code == 403
    # end contract
    assert requests.post(f"{API}{H}/{cid}/end", json={"note": "TEST"}, headers=A).status_code == 200
    assert requests.get(f"{API}{H}/{cid}", headers=A).json()["status"] == "ended"


# Templates CRUD + copy
def test_templates_crud(ctx):
    A = ctx["A"]
    base = requests.get(f"{API}{H}/templates", headers=A).json()
    assert any(t["name"] == "عقد عمل موظف" for t in base)
    src = base[0]
    body = {k: src.get(k) for k in ("title", "intro", "clauses", "closing", "signatures")}
    r = requests.post(f"{API}{H}/templates", json={**body, "name": "TEST_نسخة"}, headers=A)
    assert r.status_code == 200
    tid = r.json()["id"]; ctx["created"]["templates"].append(tid)
    body["clauses"] = body["clauses"] + [{"title": "TEST مادة", "body": "{employee_name}"}]
    assert requests.put(f"{API}{H}/templates/{tid}", json={**body, "name": "TEST_نسخة2"}, headers=A).status_code == 200
    t = next(x for x in requests.get(f"{API}{H}/templates", headers=A).json() if x["id"] == tid)
    assert t["name"] == "TEST_نسخة2" and t["clauses"][-1]["title"] == "TEST مادة"
    assert requests.put(f"{API}{H}/templates/{tid}", json={**body, "name": "x", "title": ""}, headers=A).status_code == 400
    r = requests.get(f"{API}{H}/templates/{tid}/preview", headers=A)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert requests.delete(f"{API}{H}/templates/{tid}", headers=A).status_code == 200
    assert requests.get(f"{API}{H}/templates/{tid}/preview", headers=A).status_code == 404


# Settings roundtrip (restore original)
def test_settings_roundtrip(ctx):
    A = ctx["A"]
    st = requests.get(f"{API}{H}/settings", headers=A).json()
    orig = st["settings"]
    assert set(st["kinds"]) == {"accrual", "bonus", "deduction", "advance", "payment"}
    r = requests.put(f"{API}{H}/settings", json={**orig, "first_party_title": "TEST_عميد"}, headers=A)
    assert r.status_code == 200 and r.json()["first_party_title"] == "TEST_عميد"
    requests.put(f"{API}{H}/settings", json=orig, headers=A)
    assert requests.put(f"{API}{H}/settings", json=orig, headers=ctx["E"]).status_code == 403

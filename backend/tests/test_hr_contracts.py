"""عقود الموظفين: الاعتماد من الطرفين، كشف الحساب، السندات، والصلاحيات"""
import os

import pytest
import requests
from vp_sig import sig_payload

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def ctx():
    A, E = _login("admin", "admin123"), _login("EMP-100", "EMP-100")
    me = requests.get(f"{API}/hr/employees/me", headers=E).json()
    eid = (me.get("profile") or {}).get("id")
    assert eid, me
    tpls = requests.get(f"{API}/hr/contracts/templates", headers=A).json()
    st = requests.get(f"{API}/hr/contracts/settings", headers=A).json()
    yield {"A": A, "E": E, "eid": eid, "tid": tpls[0]["id"], "settings": st}
    for c in requests.get(f"{API}/hr/contracts", params={"q": "TEST_HC"}, headers=A).json()["items"]:
        from pymongo import MongoClient
        db = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[os.environ.get("DB_NAME", "test_database")]
        from bson import ObjectId
        db.hr_contracts.delete_one({"_id": ObjectId(c["id"])})


def test_flow(ctx):
    A, E = ctx["A"], ctx["E"]
    pre = requests.get(f"{API}/hr/contracts/prefill/{ctx['eid']}", headers=A).json()
    f = {**pre["fields"], "job_title": "TEST_HC موظف", "salary": 100000, "pay_day": "5", "work_days": "السبت – الخميس"}
    r = requests.post(f"{API}/hr/contracts", json={"employee_id": ctx["eid"], "template_id": ctx["tid"], "fields": f}, headers=A)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert requests.get(f"{API}/hr/contracts/{cid}", headers=E).status_code == 403  # draft hidden
    assert requests.post(f"{API}/hr/contracts", json={"employee_id": ctx["eid"], "template_id": ctx["tid"], "fields": f}, headers=E).status_code == 403
    assert requests.post(f"{API}/hr/contracts/{cid}/send", headers=A).status_code == 200
    assert any(x["id"] == cid for x in requests.get(f"{API}/hr/contracts/my", headers=E).json()["items"])
    assert requests.post(f"{API}/hr/contracts/{cid}/issue", headers=A).status_code == 400
    assert requests.post(f"{API}/hr/contracts/{cid}/return", json={"note": "عدّلوا الراتب"}, headers=E).status_code == 200
    c = requests.get(f"{API}/hr/contracts/{cid}", headers=A).json()
    assert c["status"] == "returned" and c["employee_note"] == "عدّلوا الراتب"
    c["text"]["clauses"].append({"title": "المادة (12): بند إضافي", "body": "TEST نص"})
    r = requests.put(f"{API}/hr/contracts/{cid}", json={"employee_id": ctx["eid"], "fields": {**f, "salary": 120000}, "text": c["text"]}, headers=A)
    assert r.status_code == 200, r.text
    assert requests.post(f"{API}/hr/contracts/{cid}/send", headers=A).status_code == 200
    assert requests.post(f"{API}/hr/contracts/{cid}/ledger", json={"kind": "accrual", "amount": 1, "date": "2026-11-01"}, headers=A).status_code == 400
    assert requests.post(f"{API}/hr/contracts/{cid}/accept", json=sig_payload(), headers=E).status_code == 200
    assert requests.post(f"{API}/hr/contracts/{cid}/issue", headers=A).status_code == 200
    ctx["cid"] = cid


def test_ledger(ctx):
    A, E, cid = ctx["A"], ctx["E"], ctx["cid"]
    L = lambda **b: requests.post(f"{API}/hr/contracts/{cid}/ledger", json=b, headers=A)
    assert L(kind="accrual", amount=120000, date="2026-11-30", period="2026-11").status_code == 200
    assert L(kind="accrual", amount=120000, date="2026-11-30", period="2026-11").status_code == 400  # duplicate month
    assert L(kind="bonus", amount=10000, date="2026-11-30", note="عمل إضافي").status_code == 200
    assert L(kind="deduction", amount=5000, date="2026-11-30").status_code == 400  # reason required
    assert L(kind="deduction", amount=5000, date="2026-11-30", note="تأخير").status_code == 200
    assert L(kind="payment", amount=999999, date="2026-11-30").status_code == 400  # over balance
    pid = L(kind="payment", amount=100000, date="2026-11-30").json()["id"]
    aid = L(kind="advance", amount=20000, date="2026-11-30", note="سلفة").json()["id"]
    c = requests.get(f"{API}/hr/contracts/{cid}", headers=A).json()
    assert c["balance"]["balance"] == 125000 and c["balance"]["pending"] == 120000
    assert requests.post(f"{API}/hr/contracts/{cid}/ledger/{pid}/confirm", headers=A).status_code == 403
    r = requests.post(f"{API}/hr/contracts/{cid}/ledger/{pid}/confirm", headers=E)
    assert r.status_code == 200 and r.json()["receipt_no"].startswith("HR-RC-")
    assert requests.post(f"{API}/hr/contracts/{cid}/ledger/{aid}/dispute", json={"note": "لم أستلم"}, headers=E).status_code == 200
    assert requests.delete(f"{API}/hr/contracts/{cid}/ledger/{pid}", headers=A).status_code == 400
    c = requests.get(f"{API}/hr/contracts/{cid}", headers=E).json()
    assert c["balance"]["balance"] == 25000
    for path in ("pdf", "statement", f"ledger/{pid}/receipt"):
        r = requests.get(f"{API}/hr/contracts/{cid}/{path}", headers=E)
        assert r.status_code == 200 and r.headers["content-type"] == "application/pdf", path


def test_periods_and_signed_receipt(ctx):
    """الدفعة المربوطة بفترة لا تتجاوز مستحقها، ومسح الفترة يسمح بالصرف، والسند يحمل توقيع العقد"""
    A, E, cid = ctx["A"], ctx["E"], ctx["cid"]
    L = lambda **b: requests.post(f"{API}/hr/contracts/{cid}/ledger", json=b, headers=A)
    assert L(kind="accrual", amount=120000, date="2026-12-31", period="2026-12").status_code == 200
    assert L(kind="bonus", amount=100000, date="2026-12-31", note="مكافأة").status_code == 200
    assert L(kind="payment", amount=10, date="2026-12-31", period="2027-05").status_code == 400  # لا استحقاق للفترة
    pid = L(kind="payment", amount=70000, date="2026-12-31", period="2026-12").json()["id"]
    r = L(kind="payment", amount=60000, date="2026-12-31", period="2026-12")
    assert r.status_code == 400 and "50,000" in r.json()["detail"]
    assert L(kind="payment", amount=50000, date="2026-12-31", period="2026-12").status_code == 200
    assert L(kind="payment", amount=1000, date="2026-12-31", period="2026-12").status_code == 400  # الفترة مكتملة
    assert L(kind="payment", amount=1000, date="2026-12-31").status_code == 200  # بلا فترة: مسموح ضمن الرصيد
    assert requests.post(f"{API}/hr/contracts/{cid}/ledger/{pid}/confirm", headers=E).status_code == 200
    c = requests.get(f"{API}/hr/contracts/{cid}", headers=A).json()
    p = next(x for x in c["periods"] if x["key"] == "2026-12")
    assert (p["due"], p["paid"], p["pending"], p["remaining"], p["status"]) == (120000, 70000, 50000, 0, "partial")
    x = next(x for x in c["ledger"] if x["id"] == pid)
    assert x["signature_id"] == c["employee_signature"]["id"]
    assert c["summary"]["received"] == 170000 and c["summary"]["entitled"] == 345000 and c["summary"]["unassigned"] == 100000
    r = requests.get(f"{API}/hr/contracts/{cid}/ledger/{pid}/receipt", headers=E)
    assert r.status_code == 200 and len(r.content) > 5000
    open("/tmp/hr_receipt.pdf", "wb").write(r.content)
    rep = requests.get(f"{API}/hr/contracts/payments-report", headers=A).json()
    assert any(i["id"] == cid and i["received"] == 170000 for i in rep["items"])
    assert requests.get(f"{API}/hr/contracts/payments-report", headers=E).status_code == 403
    x = requests.get(f"{API}/hr/contracts/payments-report", params={"fmt": "xlsx"}, headers=A)
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_templates(ctx):
    A, E = ctx["A"], ctx["E"]
    assert requests.get(f"{API}/hr/contracts/templates", headers=E).status_code == 403
    r = requests.post(f"{API}/hr/contracts/templates", json={"name": "TEST نموذج", "title": "عقد", "clauses": [{"title": "م1", "body": "{employee_name}"}]}, headers=A)
    tid = r.json()["id"]
    assert requests.get(f"{API}/hr/contracts/templates/{tid}/preview", headers=A).status_code == 200
    assert requests.post(f"{API}/hr/contracts/templates", json={"name": "x", "title": "عقد", "clauses": []}, headers=A).status_code == 400
    assert requests.delete(f"{API}/hr/contracts/templates/{tid}", headers=A).status_code == 200

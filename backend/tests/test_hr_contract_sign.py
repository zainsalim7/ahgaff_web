"""توقيع عقود الموظفين: توقيع الطرف الأول وختمه، توقيع الموظف، PDF، وملاحق التعديل"""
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
    yield {"A": A, "E": E, "eid": me["profile"]["id"], "tid": tpls["monthly"]}
    from pymongo import MongoClient
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    ids = [str(c["_id"]) for c in db.hr_contracts.find({"fields.job_title": {"$regex": "^TEST_SIG"}}, {"_id": 1})]
    db.hr_signatures.delete_many({"contract_id": {"$in": ids}})
    db.hr_contracts.delete_many({"fields.job_title": {"$regex": "^TEST_SIG"}})


def _pdf_text(r):
    import fitz
    assert r.status_code == 200, r.text
    import unicodedata
    return unicodedata.normalize("NFKC", "".join(p.get_text() for p in fitz.open(stream=r.content, filetype="pdf")))


def test_full_sign_and_amend(ctx):
    A, E, eid = ctx["A"], ctx["E"], ctx["eid"]
    f = {"job_title": "TEST_SIG محاسب", "salary": 90000, "pay_type": "monthly", "first_party_name": "مدير الشؤون"}
    cid = requests.post(API, json={"employee_id": eid, "template_id": ctx["tid"], "fields": f}, headers=A).json()["id"]
    assert requests.post(f"{API}/{cid}/send", headers=A).status_code == 200
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert c["first_party_signature"]["signature_image_id"] and c["first_party_signature"]["stamp_image_id"]
    # بدون توقيع ← مرفوض
    assert requests.post(f"{API}/{cid}/accept", json={}, headers=E).status_code == 400
    r = requests.post(f"{API}/{cid}/accept", json=sig_payload("verified"), headers=E)
    assert r.status_code == 200, r.text
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert c["status"] == "employee_accepted" and c["employee_signature"]["biometric"] == "verified" and len(c["employee_signature"]["code"]) == 10
    # استرجاع يمسح التوقيعين
    assert requests.post(f"{API}/{cid}/recall", headers=A).status_code == 200
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert c["employee_signature"] is None and c["first_party_signature"] is None
    assert requests.post(f"{API}/{cid}/send", headers=A).status_code == 200
    assert requests.post(f"{API}/{cid}/accept", json=sig_payload("unavailable"), headers=E).status_code == 200
    assert requests.post(f"{API}/{cid}/issue", headers=A).status_code == 200
    t = _pdf_text(requests.get(f"{API}/{cid}/pdf", headers=E))
    assert "تحقق بصمة" in t and "بصمة الوثيقة" in t
    # كشف الحساب
    assert requests.get(f"{API}/{cid}/statement", headers=A).status_code == 200
    # ملحق تعديل
    c = requests.get(f"{API}/{cid}", headers=A).json()
    body = {"employee_id": eid, "fields": {**c["fields"], "salary": 110000}, "text": c["text"], "contract_date": c["contract_date"]}
    assert requests.post(f"{API}/{cid}/amendment", json={**body, "note": ""}, headers=A).status_code == 400
    assert requests.post(f"{API}/{cid}/amendment", json={**body, "fields": c["fields"], "note": "x"}, headers=A).status_code == 400
    r = requests.post(f"{API}/{cid}/amendment", json={**body, "note": "زيادة الراتب"}, headers=A)
    assert r.status_code == 200, r.text
    assert any("الراتب" in x for x in r.json()["changes"])
    c = requests.get(f"{API}/{cid}", headers=E).json()
    assert c["status"] == "issued" and c["amendment"]["status"] == "sent" and float(c["fields"]["salary"]) == 90000
    assert requests.post(f"{API}/{cid}/amendment/issue", headers=A).status_code == 400
    assert requests.post(f"{API}/{cid}/amendment/return", json={"note": "راجعوا"}, headers=E).status_code == 200
    r = requests.post(f"{API}/{cid}/amendment", json={**body, "note": "زيادة الراتب"}, headers=A)
    assert r.status_code == 200 and r.json()["no"] == 1
    assert requests.post(f"{API}/{cid}/amendment/accept", json={}, headers=E).status_code == 400
    assert requests.post(f"{API}/{cid}/amendment/accept", json=sig_payload(), headers=E).status_code == 200
    assert "ملحق تعديل" in _pdf_text(requests.get(f"{API}/{cid}/amendment/pdf", headers=A))
    assert requests.post(f"{API}/{cid}/amendment/issue", headers=A).status_code == 200
    c = requests.get(f"{API}/{cid}", headers=A).json()
    assert "amendment" not in c and float(c["fields"]["salary"]) == 110000 and c["amendments"][0]["no"] == 1
    assert c["amendments"][0]["employee_signature"]["code"]
    assert requests.get(f"{API}/{cid}/amendment/pdf", params={"no": 1}, headers=E).status_code == 200
    assert "ملحقات معمدة" in _pdf_text(requests.get(f"{API}/{cid}/pdf", headers=A))


def test_assets_guard(ctx):
    assert requests.post(f"{API}/settings/first-party/signature", json={"image": sig_payload()["signature"]}, headers=ctx["E"]).status_code == 403
    assert requests.post(f"{API}/settings/first-party/signature", json={"image": "data:image/jpeg;base64,AAA"}, headers=ctx["A"]).status_code == 400
    assert requests.post(f"{API}/settings/first-party/bad", json={"image": ""}, headers=ctx["A"]).status_code == 404

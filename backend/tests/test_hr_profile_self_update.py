"""إكمال الموظف لبياناته من التطبيق: طلب تعديل (قوائم + مرفق) → اعتماد جزئي من الشؤون الإدارية → يُحفظ في سجل الموظفين ويصل اللقب لملف المعلم"""
import os

import pytest
import requests
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
TAG = "PSELF-TEST"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}).json()
    return {"Authorization": "Bearer " + r["access_token"]}, r["user"]


def _clean():
    ids = [str(e["_id"]) for e in db.employees.find({"employee_no": {"$regex": TAG}})]
    db.hr_profile_requests.delete_many({"employee_id": {"$in": ids}})
    db.hr_profile_attachments.delete_many({"employee_id": {"$in": ids}})
    db.notifications.delete_many({"type": "hr_profile", "message": {"$regex": TAG}})
    db.employees.delete_many({"employee_no": {"$regex": TAG}})
    db.teachers.delete_many({"teacher_id": {"$regex": TAG}})


@pytest.fixture(scope="module")
def ctx():
    _clean()
    admin, _ = _login("admin", "admin123")
    me, user = _login("Saeed", "test1234")
    tid = db.teachers.insert_one({"teacher_id": f"{TAG}-T", "full_name": f"{TAG} معلم", "academic_title": ""}).inserted_id
    eid = db.employees.insert_one({"employee_no": f"{TAG}-1", "full_name": f"{TAG} موظف", "category": "academic", "status": "active", "contract_type": "permanent",
                                   "user_id": user["id"], "teacher_id": str(tid), "phone": "777000111", "nationality": "يمني"}).inserted_id
    yield {"admin": admin, "me": me, "eid": eid, "tid": tid}
    _clean()


def test_meta_and_my(ctx):
    m = requests.get(f"{API}/hr/profile-requests/meta", headers=ctx["me"]).json()
    assert "دكتوراه" in m["options"]["qualification_level"] and m["attachment_required"] == ["academic_rank"]
    assert "phone" in m["fields"] and "qualification_level" in m["fields"]
    d = requests.get(f"{API}/hr/profile-requests/my", headers=ctx["me"]).json()
    assert d["profile"]["category"] == "academic"
    assert set(d["missing"]) == {"gender", "qualification_level", "academic_rank"}
    assert "birth_place" in d["recommended_missing"] and any(x["label"] == "الحالة الوظيفية" for x in d["readonly"])


def test_validation(ctx):
    post = lambda body: requests.post(f"{API}/hr/profile-requests/my", headers=ctx["me"], json=body)
    assert post({"changes": {"qualification_level": "عالِم"}}).status_code == 400
    assert post({"changes": {"qualification_date": "2020"}}).status_code == 400
    r = post({"changes": {"academic_rank": "أستاذ مساعد"}})
    assert r.status_code == 400 and "أرفق" in r.json()["detail"]
    assert post({"changes": {"status": "ended", "affiliation": "متعاون"}}).status_code == 400  # حقول للعرض فقط
    assert requests.post(f"{API}/hr/profile-requests/my/attachment", headers=ctx["me"], files={"file": ("a.txt", b"x", "text/plain")}).status_code == 400


def test_request_partial_approve(ctx):
    a = requests.post(f"{API}/hr/profile-requests/my/attachment", headers=ctx["me"], files={"file": ("cert.png", PNG, "image/png")})
    assert a.status_code == 200, a.text
    aid = a.json()["id"]
    r = requests.post(f"{API}/hr/profile-requests/my", headers=ctx["me"], json={"changes": {"qualification_level": "دكتوراه", "academic_rank": "أستاذ مساعد", "gender": "ذكر", "birth_place": "تريم"}, "attachment_ids": [aid]})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    d = requests.get(f"{API}/hr/profile-requests/my", headers=ctx["me"]).json()
    assert d["has_pending"] and "gender" in d["pending_fields"] and d["field_status"]["gender"]["decision"] == "pending"
    assert requests.post(f"{API}/hr/profile-requests/my", headers=ctx["me"], json={"changes": {"address": "x"}}).status_code == 400  # طلب معلّق
    assert db.employees.find_one({"_id": ctx["eid"]}).get("qualification_level") is None  # لا كتابة قبل الاعتماد
    assert requests.get(f"{API}/hr/profile-requests/attachment/{aid}", headers=ctx["admin"]).content == PNG
    assert requests.post(f"{API}/hr/profile-requests/{rid}/approve", headers=ctx["me"], json={}).status_code == 403
    bad = requests.post(f"{API}/hr/profile-requests/{rid}/approve", headers=ctx["admin"], json={"rejected": {"birth_place": ""}})
    assert bad.status_code == 400
    ok = requests.post(f"{API}/hr/profile-requests/{rid}/approve", headers=ctx["admin"], json={"rejected": {"birth_place": "غير مطابق للهوية"}})
    assert ok.status_code == 200, ok.text
    e = db.employees.find_one({"_id": ctx["eid"]})
    assert (e["qualification_level"], e["academic_rank"], e["gender"]) == ("دكتوراه", "أستاذ مساعد", "ذكر") and not e.get("birth_place")
    assert e["phone"] == "777000111" and e["status"] == "active"
    assert db.teachers.find_one({"_id": ctx["tid"]})["academic_title"] == "أستاذ مساعد"
    d = requests.get(f"{API}/hr/profile-requests/my", headers=ctx["me"]).json()
    assert d["missing"] == [] and not d["has_pending"] and d["items"][0]["status_label"] == "معتمد جزئياً"
    assert d["field_status"]["birth_place"] == {"decision": "rejected", "reason": "غير مطابق للهوية", "value": "تريم", "request_id": rid}
    assert d["field_status"]["gender"]["decision"] == "approved"


def test_legacy_flow_still_works(ctx):
    r = requests.post(f"{API}/hr/profile-requests/my", headers=ctx["me"], json={"changes": {"phone": "777000222"}})
    assert r.status_code == 200
    rid = r.json()["id"]
    assert requests.post(f"{API}/hr/profile-requests/{rid}/reject", headers=ctx["admin"], json={"note": ""}).status_code == 400
    assert requests.post(f"{API}/hr/profile-requests/{rid}/approve", headers=ctx["admin"], json={"note": "", "changes": {"phone": "777000333"}}).status_code == 200
    assert db.employees.find_one({"_id": ctx["eid"]})["phone"] == "777000333"

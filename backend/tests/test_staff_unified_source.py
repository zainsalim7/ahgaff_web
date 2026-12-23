"""توحيد مصدر بيانات الكادر: الحقول الإحصائية في سجل الموظفين، والمركز يقرأ منه؛ المزامنة مع ملف المعلم لا تمحو حالة الشؤون الإدارية"""
import asyncio
import os
import sys

import pytest
import requests
from bson import ObjectId
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
TAG = "USRC-TEST"


def _clean():
    ids = [str(e["_id"]) for e in db.employees.find({"employee_no": {"$regex": TAG}})]
    db.stats_staff_profiles.delete_many({"employee_id": {"$in": ids}})
    db.employee_history.delete_many({"employee_id": {"$in": ids}})
    db.employees.delete_many({"employee_no": {"$regex": TAG}})
    db.teachers.delete_many({"teacher_id": {"$regex": TAG}})


@pytest.fixture(scope="module")
def h():
    _clean()
    tok = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()
    yield {"Authorization": "Bearer " + (tok.get("access_token") or tok.get("token"))}
    _clean()


BASE = {"employee_no": f"{TAG}-1", "full_name": f"موظف {TAG}", "category": "administrative", "contract_type": "permanent", "status": "active"}


def _staff(h, eid):
    return next(e for e in requests.get(f"{API}/stats-center/staff/list", headers=h).json()["rows"] if e["id"] == eid)


def test_hr_fields_feed_stats_and_old_form_keeps_them(h):
    assert {"qual_levels", "academic_ranks", "affiliations", "end_reasons"} <= set(requests.get(f"{API}/hr/employees/meta", headers=h).json())
    r = requests.post(f"{API}/hr/employees", headers=h, json={**BASE, "qualification_level": "ماجستير", "affiliation": "منتمٍ للجامعة", "birth_place": "تريم"})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    s = _staff(h, eid)
    assert (s["qualification_level"], s["affiliation"], s["job_status"], s["birth_place"]) == ("ماجستير", "منتمٍ للجامعة", "مستمر", "تريم")
    assert requests.put(f"{API}/hr/employees/{eid}", headers=h, json={**BASE, "job_title": "كاتب"}).status_code == 200  # نموذج قديم بلا الحقول الجديدة
    assert db.employees.find_one({"_id": ObjectId(eid)})["qualification_level"] == "ماجستير"
    assert requests.put(f"{API}/hr/employees/{eid}", headers=h, json={**BASE, "qualification_level": "xyz"}).status_code == 400
    for st, reason, want in (("seconded", None, "منتدب"), ("sabbatical", None, "متفرغ علمياً"), ("suspended", None, "منقطع"), ("ended", "retirement", "متقاعد"), ("ended", "death", "متوفى"), ("ended", "", "إنهاء خدمة"), ("leave", "", "مستمر")):
        assert requests.put(f"{API}/hr/employees/{eid}", headers=h, json={**BASE, "status": st, "end_reason": reason}).status_code == 200
        assert _staff(h, eid)["job_status"] == want
    assert requests.put(f"{API}/stats-center/staff/{eid}", headers=h, json={"qualification_level": "دكتوراه"}).status_code in (404, 405)  # لا إدخال في المركز


def test_teacher_sync_respects_hr(h):
    dep = db.departments.find_one({})
    tid = str(db.teachers.insert_one({"teacher_id": f"{TAG}-T", "full_name": f"معلم {TAG}", "department_id": str(dep["_id"]), "faculty_id": dep.get("faculty_id"), "is_active": True, "academic_title": "أستاذ مساعد"}).inserted_id)
    r = requests.put(f"{API}/teachers/{tid}", headers=h, json={"full_name": f"معلم {TAG}", "is_active": True})
    assert r.status_code == 200, r.text
    emp = db.employees.find_one({"teacher_id": tid})
    assert emp and emp.get("academic_rank") == "أستاذ مساعد"
    body = {"employee_no": emp["employee_no"], "full_name": emp["full_name"], "category": "academic", "contract_type": "permanent", "teacher_id": tid}
    assert requests.put(f"{API}/hr/employees/{emp['_id']}", headers=h, json={**body, "status": "seconded", "academic_rank": "أستاذ مشارك"}).status_code == 200
    assert db.teachers.find_one({"_id": ObjectId(tid)})["academic_title"] == "أستاذ مشارك"  # اللقب من الشؤون الإدارية يظهر في ملف المعلم
    assert requests.put(f"{API}/teachers/{tid}", headers=h, json={"full_name": f"معلم {TAG} معدل", "is_active": True}).status_code == 200
    emp = db.employees.find_one({"teacher_id": tid})
    assert emp["status"] == "seconded" and emp["full_name"].endswith("معدل") and emp["academic_rank"] == "أستاذ مشارك"


def test_migration_fills_empty_only(h):
    a = db.employees.insert_one({"employee_no": f"{TAG}-M1", "full_name": "م1", "category": "academic", "status": "active", "qualification": "دكتوراه في الفقه", "qualification_level": "", "contract_type": "permanent"}).inserted_id
    b = db.employees.insert_one({"employee_no": f"{TAG}-M2", "full_name": "م2", "category": "academic", "status": "leave", "qualification": "ماجستير ثم دكتوراه", "qualification_level": "ماجستير", "contract_type": "permanent"}).inserted_id
    db.stats_staff_profiles.insert_many([{"employee_id": str(a), "academic_title": "أستاذ", "affiliation": "متعاون", "job_status": "متقاعد"},
                                         {"employee_id": str(b), "qualification_level": "دكتوراه", "job_status": "منتدب"}])
    sys.path.insert(0, "/app/backend/backend")
    from motor.motor_asyncio import AsyncIOMotorClient
    from routes.stats_center import unify_staff_source
    adb = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    asyncio.get_event_loop_policy().new_event_loop().run_until_complete(unify_staff_source(adb))
    ea, eb = db.employees.find_one({"_id": a}), db.employees.find_one({"_id": b})
    assert (ea["qualification_level"], ea["academic_rank"], ea["affiliation"], ea["status"], ea["end_reason"]) == ("دكتوراه", "أستاذ", "متعاون", "ended", "retirement")
    assert eb["qualification_level"] == "ماجستير" and eb["status"] == "leave"  # ما أدخلته الشؤون الإدارية لا يُمس

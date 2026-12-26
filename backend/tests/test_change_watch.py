"""🛡 سجل مراقبة التعديلات: للمدير فقط، يجمع حسب المستخدم ويفحص الأثر الفعلي"""
import os
import uuid
from datetime import datetime

import requests
from bson import ObjectId
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
TAG = "cw" + uuid.uuid4().hex[:6]


def test_change_watch():
    h = {"Authorization": "Bearer " + requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()["access_token"]}
    sem = (db.semesters.find_one({"status": "active"}) or db.semesters.find_one({"is_active": True}))
    dep = db.departments.find_one({})
    cid = db.courses.insert_one({"name": f"مقرر {TAG}", "code": TAG, "department_id": str(dep["_id"]), "faculty_id": str(dep.get("faculty_id") or ""), "level": 1, "section": "",
                                 "semester_id": str(sem["_id"]), "is_active": True, "groups": [{"key": "A", "name": "A", "teacher_id": None}]}).inserted_id
    db.enrollments.insert_one({"course_id": str(cid), "student_id": f"s-{TAG}"})
    db.activity_logs.insert_many([
        {"user_id": "", "username": TAG, "user_role": "employee", "action": "put_course", "action_ar": "تعديل مقرر", "entity_type": "course", "entity_id": str(cid), "timestamp": datetime.utcnow()},
        {"user_id": "", "username": TAG, "user_role": "employee", "action": "delete_weekly_schedule", "action_ar": "حذف خانة", "entity_type": "weekly_schedule", "details": {"path": f"/api/weekly-schedule/{ObjectId()}"}, "timestamp": datetime.utcnow()},
        {"user_id": "", "username": TAG, "user_role": "employee", "action": "login", "entity_type": "auth", "timestamp": datetime.utcnow()}])
    try:
        u = next(x for x in requests.get(f"{API}/admin/change-watch?days=1", headers=h).json()["users"] if x["username"] == TAG)
        assert u["count"] == 2 and u["sensitive"] == 1 and {a["key"] for a in u["areas"]} == {"courses", "schedule"}, u
        r = requests.post(f"{API}/admin/change-watch/analyze", headers=h, json={"username": TAG, "days": 1, "explain": False}).json()
        txt = " | ".join(f["text"] for f in r["findings"])
        assert r["verdict"] == "high" and "بلا مدرس" in txt and "1 طالب من 1 بلا مجموعة" in txt and "عملية حذف" in txt, r
        assert all(f["fix"] for f in r["findings"])
    finally:
        db.activity_logs.delete_many({"username": TAG})
        db.enrollments.delete_many({"course_id": str(cid)})
        db.courses.delete_one({"_id": cid})
    assert requests.get(f"{API}/admin/change-watch").status_code in (401, 403)

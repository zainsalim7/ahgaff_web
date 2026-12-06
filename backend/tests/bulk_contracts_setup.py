# Setup/cleanup TEST_ contracts for bulk-actions UI testing (VP + HR). Usage: python3 bulk_contracts_setup.py setup|cleanup
import json, os, sys, requests
from pymongo import MongoClient
from bson import ObjectId

B = "https://schedule-hub-272.preview.emergentagent.com"  # from frontend/.env REACT_APP_BACKEND_URL
STATE = "/tmp/bulk_test_ids.json"
db = MongoClient("mongodb://localhost:27017")["test_database"]


def tok():
    r = requests.post(f"{B}/api/auth/login", json={"username": "admin", "password": "admin123"})
    d = r.json()
    return d.get("access_token") or d.get("token")


def setup():
    h = {"Authorization": f"Bearer {tok()}"}
    vp, hc = [str(c["_id"]) for c in db.vp_contracts.find({"course_name": {"$regex": "^TEST_BULK_"}, "created_by_test": None}).sort("course_name", 1)], []
    if not vp:
      # VP: 2 drafts, 1 teacher_accepted, 1 issued, 2 completed (one collapsed)
      states = ["draft", "draft", "teacher_accepted", "issued", "completed", "completed"]
      for i, s in enumerate(states):
        r = requests.post(f"{B}/api/video-production/contracts", headers=h, json={
            "teacher_id": "698f671431cfba92c49a550e", "course_name": f"TEST_BULK_{i}_{s}", "start_date": "2026-12-01", "weekly_hours": 2})
        assert r.status_code == 200, r.text
        cid = r.json()["id"]; vp.append(cid)
        if s != "draft":
            db.vp_contracts.update_one({"_id": ObjectId(cid)}, {"$set": {"status": s, "app_collapsed": i == 5}})
    for i, s in enumerate(["draft", "draft", "employee_accepted", "issued"]):
        r = requests.post(f"{B}/api/hr/contracts", headers=h, json={
            "employee_id": "6ad35974ff98190a2664a627", "template_id": "6b0b4439ac8fa89c9f80ecf6", "fields": {"job_title": f"TEST_BULK_{i}", "salary": 1000, "pay_type": "monthly", "duration_type": "open"}})
        assert r.status_code == 200, r.text
        cid = r.json()["id"]; hc.append(cid)
        if s != "draft":
            db.hr_contracts.update_one({"_id": ObjectId(cid)}, {"$set": {"status": s}})
    json.dump({"vp": vp, "hc": hc}, open(STATE, "w"))
    print(json.dumps({"vp": vp, "hc": hc}))


def cleanup():
    d = json.load(open(STATE))
    a = db.vp_contracts.delete_many({"_id": {"$in": [ObjectId(x) for x in d["vp"]]}, "course_name": {"$regex": "^TEST_BULK_"}}).deleted_count
    b = db.hr_contracts.delete_many({"_id": {"$in": [ObjectId(x) for x in d["hc"]]}}).deleted_count
    n = db.notifications.delete_many({"id": {"$in": d["vp"] + d["hc"]}, "message": {"$regex": "TEST_BULK_|HC-"}}).deleted_count
    print("deleted notifications", n)
    print("deleted vp", a, "hc", b)


{"setup": setup, "cleanup": cleanup}[sys.argv[1]]()

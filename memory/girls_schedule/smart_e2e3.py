import os, sys, time, json, requests
from pymongo import MongoClient
from bson import ObjectId
API=open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0]+'/api'
db=MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
h={"Authorization":"Bearer "+requests.post(API+"/auth/login",json={"username":"admin","password":"admin123"}).json()["access_token"]}
bid,fid=open("/tmp/smart_bid").read().split()
V=lambda: requests.get(f"{API}/schedule-upload/smart/{bid}",headers=h).json()
r=requests.post(f"{API}/schedule-upload/smart/{bid}/build",headers=h,json={}); print("build:",r.status_code,r.json().get("message") or r.json())
for _ in range(60):
    v=V()
    if v["status"]!="committing": break
    time.sleep(2)
print("status",v["status"],"created",v["results"]["created"],"failed",[(f["error"]) for f in v["results"]["failed"]][:6],"notes",[n["error"] for n in v["results"].get("notes",[])][:4])
slots=list(db.weekly_schedule.find({"faculty_id":fid}))
C={str(c["_id"]):c for c in db.courses.find({"_id":{"$in":[ObjectId(s["course_id"]) for s in slots]}})}
Tn={str(t["_id"]):t["full_name"] for t in db.teachers.find({"teacher_note":"TEST_SMART"})}
print("slots",len(slots),"courses generated",db.courses.count_documents({"upload_batch_id":bid}),"with teacher",sum(1 for c in C.values() if c.get("teacher_id")))
for s in sorted(slots,key=lambda s:(s["level"],s.get("section") or "",s["day"],s["slot_number"]))[:6]+[s for s in slots if s["day"]=="الخميس" and s["level"]==2]:
    print("  ",s["level"],s.get("section"),s["day"],s["slot_number"],s.get("pinned_start_time"),s.get("actual_start_time"),s.get("actual_end_time"),C[s["course_id"]]["name"],"|",Tn.get(s["teacher_id"]))
# مقارنة بالملف المقروء: عدد الخانات لكل شعبة (عدا المتروكة)
if "rollback" in sys.argv:
    print("rollback",requests.post(f"{API}/schedule-upload/batches/{bid}/rollback",headers=h).status_code); time.sleep(6)
    print("after rollback slots",db.weekly_schedule.count_documents({"faculty_id":fid}),"active courses",db.courses.count_documents({"upload_batch_id":bid,"is_active":{"$ne":False}}), V()["status"])

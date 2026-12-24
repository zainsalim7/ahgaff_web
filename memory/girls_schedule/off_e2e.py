import os, sys, time, requests
from pymongo import MongoClient
from bson import ObjectId
API=open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0]+'/api'
db=MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
h={"Authorization":"Bearer "+requests.post(API+"/auth/login",json={"username":"admin","password":"admin123"}).json()["access_token"]}
bid,fid=open("/tmp/smart_bid").read().split()
t=db.teachers.find_one({"full_name":"سعيد عمر البطاطي","teacher_note":"TEST_SMART"}); tid=str(t["_id"])
db.employees.insert_one({"employee_no":"TEST_SMART-OFF","full_name":"سعيد عمر البطاطي","category":"academic","status":"active","teacher_id":tid,"off_days":["الأربعاء"]})
try:
    V=lambda: requests.get(f"{API}/schedule-upload/smart/{bid}",headers=h).json()
    v=V(); off=[d for d in v["decisions"] if d["type"]=="case" and "راحته" in d["text"]]
    print("off cases:",[(d["text"],d["count"]) for d in off], "pending",v["counts"]["pending"])
    print("ack",requests.post(f"{API}/schedule-upload/batches/{bid}/ack",headers=h,json={"key":off[0]["key"],"on":True}).status_code, "pending now",V()["counts"]["pending"])
    r=requests.post(f"{API}/schedule-upload/smart/{bid}/build",headers=h,json={"skip_pending":True}); print("build",r.status_code,r.json().get("message"))
    for _ in range(40):
        v=V()
        if v["status"]!="committing": break
        time.sleep(2)
    print(v["status"], v["results"]["created"], [f["error"] for f in v["results"]["failed"]][:3])
    c=db.courses.find_one({"upload_batch_id":bid,"teacher_id":tid})
    used={s["slot_number"] for s in db.weekly_schedule.find({"faculty_id":fid,"day":"الأربعاء"})}
    free=next(n for n in range(1,9) if n not in used)
    room=str(db.rooms.find_one({"faculty_id":fid,"name":"زينب"})["_id"])
    body={"faculty_id":fid,"department_id":c["department_id"],"level":c["level"],"section":c.get("section") or "","course_id":str(c["_id"]),"teacher_id":tid,"room_id":room,"slot_type":"theory"}
    r=requests.post(API+"/weekly-schedule",headers=h,json={**body,"day":"الأربعاء","slot_number":free}); print("manual off-day:",r.status_code,r.json().get("warning") or r.json())
    r=requests.post(API+"/weekly-schedule",headers=h,json={**body,"day":"السبت","slot_number":next(n for n in range(1,9) if n not in {s["slot_number"] for s in db.weekly_schedule.find({"faculty_id":fid,"day":"السبت"})})}); print("manual other day:",r.status_code,repr(r.json().get("warning")) if r.status_code==200 else r.json())
finally:
    db.employees.delete_many({"employee_no":"TEST_SMART-OFF"})

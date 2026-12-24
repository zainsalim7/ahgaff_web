import os, sys, time, json, requests
sys.path.insert(0,'/app/backend/backend')
from pymongo import MongoClient
from bson import ObjectId
API=open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0]+'/api'
db=MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
h={"Authorization":"Bearer "+requests.post(API+"/auth/login",json={"username":"admin","password":"admin123"}).json()["access_token"]}
T="TEST_SMART"
FILE=next((a for a in sys.argv[1:] if a.startswith("/")),"/tmp/sched.pdf")
def clean():
    f=db.faculties.find_one({"name":T})
    if not f: return
    fid=str(f["_id"]); deps=[str(d["_id"]) for d in db.departments.find({"faculty_id":fid})]
    bids=[b["_id"] for b in db.schedule_upload_batches.find({"faculty_id":fid})]
    cids=[str(c["_id"]) for c in db.courses.find({"department_id":{"$in":deps}})]
    db.weekly_schedule.delete_many({"faculty_id":fid}); db.courses.delete_many({"department_id":{"$in":deps}})
    db.curriculum_courses.delete_many({"department_id":{"$in":deps}}); db.rooms.delete_many({"faculty_id":fid})
    db.teachers.delete_many({"teacher_note":T}); db.schedule_upload_aliases.delete_many({"faculty_id":fid})
    db.schedule_upload_batches.delete_many({"faculty_id":fid}); db.schedule_pdf_jobs.delete_many({"faculty_id":fid})
    db.departments.delete_many({"faculty_id":fid}); db.faculties.delete_one({"_id":f["_id"]})
if sys.argv[1:]==["clean"]:
    clean(); print("cleaned"); sys.exit()
clean()
fid=str(db.faculties.insert_one({"name":T,"is_active":True,"code":"TSMART","description":"","dean_id":None,"created_at":__import__("datetime").datetime.now(__import__("datetime").timezone.utc)}).inserted_id)
dep=str(db.departments.insert_one({"name":"الدراسات الاسلامية","faculty_id":fid,"is_active":True}).inserted_id)
for r in ("سمية","خديجة","الخنساء","زينب"): db.rooms.insert_one({"name":r,"faculty_id":fid,"is_active":True,"capacity":60})
for t in ("آمنة عبدالله باهارون","زكريا سالم بادباه","صوفيا أحمد المحمدي","صوفيا عمر باموسى","عائشة محمد بافضل","عائشة أحمد بافضل","عائشة سالم خريص","فاطمة علي بافضل","مريم حسن باهارون","حسين عبدالله شيخ","حسين أحمد علي","سعيد عمر البطاطي","محمد سالم باجبار"):
    db.teachers.insert_one({"full_name":t,"is_active":True,"teacher_note":T,"teacher_id":T+t[:6]})
CC={2:["بناء المناهج","أصول الفقه (2)","فقه المعاملات -1","أحاديث الأحكام","علوم القرآن","العقيدة الإسلامية 2","النحو","القرآن الكريم"],
    3:["طرق التدريس","البلاغة (2)","الصرف","أصول الفقه 3","فقه النكاح 1","تفسير آيات الأحكام","القرآن الكريم","بحث التخرج"],
    4:["القرآن الكريم","الفقه المقارن","تحديات معاصرة","مقاصد الشريعة","فقه الجنايات"]}
k=0
for lvl,names in CC.items():
    for n in names:
        k+=1; db.curriculum_courses.insert_one({"code":f"TS{k}","name":n,"department_id":dep,"faculty_id":fid,"level":lvl,"term":3,"credit_hours":3,"is_active":True})
from routes.assistant import encrypt_key
st=db.settings.find_one({"type":"assistant"}) or {}; orig=st.get("provider_keys")
db.settings.update_one({"type":"assistant"},{"$set":{"provider_keys":{"anthropic":encrypt_key(os.environ["EMERGENT_LLM_KEY"])}}},upsert=True)
try:
    t0=time.time()
    r=requests.post(API+"/schedule-upload/smart",headers=h,data={"faculty_id":fid},files={"file":("جدول الدراسات."+FILE.rsplit(".",1)[1],open(FILE,"rb"),"application/octet-stream")}); print(r.status_code,r.text[:200])
    jid=r.json()["job_id"]
    while True:
        j=requests.get(f"{API}/schedule-upload/pdf/{jid}",headers=h).json()
        if j["status"]!="running": break
        time.sleep(4)
    print("job",j["status"],j.get("errors"),j.get("batch_id"),round(time.time()-t0),"s")
finally:
    db.settings.update_one({"type":"assistant"},{"$set":{"provider_keys":orig or {}}})
bid=j["batch_id"]; open("/tmp/smart_bid","w").write(bid+" "+fid)
v=requests.get(f"{API}/schedule-upload/smart/{bid}",headers=h).json()
print("counts",v["counts"],"ai_error:",v["ai_error"])
print("AUTO:"); [print("  ",a["text"],"[AI]" if a.get("ai") else "") for a in v["auto"]]
print("GENERATE:",len(v["generate"]), v["generate"][:4])
print("DECISIONS:"); [print("  ",d["type"],"|",d["text"],"| suggest:",next((c["name"] for c in d.get("candidates",[]) if c["id"]==d.get("suggest")),""),"|",d.get("note","")) for d in v["decisions"]]

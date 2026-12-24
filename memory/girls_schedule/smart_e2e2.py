import os, sys, time, requests
from pymongo import MongoClient
API=open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0]+'/api'
db=MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
h={"Authorization":"Bearer "+requests.post(API+"/auth/login",json={"username":"admin","password":"admin123"}).json()["access_token"]}
bid,fid=open("/tmp/smart_bid").read().split()
V=lambda: requests.get(f"{API}/schedule-upload/smart/{bid}",headers=h).json()
v=V(); print("before",v["counts"],[d["type"] for d in v["decisions"]])
r=requests.post(f"{API}/schedule-upload/smart/{bid}/build",headers=h,json={}); print("build w/ pending:",r.status_code,r.json().get("detail"))
for d in v["decisions"]:
    if d["type"]=="name":
        tgt=d["suggest"] or d["candidates"][0]["id"]
        print(" name",d["raw"],requests.post(f"{API}/schedule-upload/batches/{bid}/names",headers=h,json={"items":[{"kind":d["kind"],"raw":d["raw"],"ctx":d["ctx"],"target":tgt}]}).status_code)
nts=[d for d in V()["decisions"] if d["type"]=="noteacher"]
print(" noteacher groups:",[(d["text"]) for d in nts])
tid=next(c["id"] for c in nts[0]["candidates"] if "باجبار" in c["name"])
print(" assign",requests.post(f"{API}/schedule-upload/smart/{bid}/rows",headers=h,json={"rows":nts[0]["rows"],"teacher_id":tid}).status_code, "skip",requests.post(f"{API}/schedule-upload/smart/{bid}/rows",headers=h,json={"rows":nts[1]["rows"],"skip":True}).status_code)
v=V(); print("after",v["counts"]); [print("   left:",d["type"],d["text"][:150]) for d in v["decisions"]]

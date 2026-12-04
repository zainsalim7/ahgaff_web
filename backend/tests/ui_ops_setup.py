# إعداد/تنظيف بيانات اختبار واجهة مدير الأستوديو/المسجّل/المونتاج (TEST_UI_OPS)
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests
from pymongo import MongoClient

sys.path.insert(0, os.path.dirname(__file__))
from vp_sig import sig_payload  # noqa: E402

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
VP = f"{BASE_URL}/api/video-production"
TRID = "698ad3da31ab437a06176e2a"
STATE = "/tmp/ui_ops_state.json"


def db():
    return MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


def login(u, p):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"username": u, "password": p}).json()
    return {"Authorization": f"Bearer {r['access_token']}"}, r["access_token"]


def setup():
    A, atok = login("admin", "admin123")
    T, _ = login("222222", "teacher123")
    st = requests.get(f"{VP}/settings", headers=A).json()
    prev = {k: st.get(k) or "" for k in ("signatory_signature_id", "college_stamp_id")}
    if not all(prev.values()):
        for kind in ("signature", "stamp"):
            requests.post(f"{VP}/settings/first-party/{kind}", json={"image": sig_payload()["signature"]}, headers=A)
    flags = requests.get(f"{VP}/teachers/{TRID}/flags", headers=A).json()
    requests.put(f"{VP}/teachers/{TRID}/flags", json={**flags, "app_visible": True}, headers=A)
    today = datetime.now(timezone(timedelta(hours=3))).date().isoformat()
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_UI_OPS", "weekly_hours": 2, "start_date": today}, headers=A).json()["id"]
    print("send", requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A).status_code)
    print("accept", requests.post(f"{VP}/my/contracts/{cid}/accept", json={"signature": sig_payload()["signature"], "biometric": "unavailable"}, headers=T).status_code)
    print("issue", requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A).status_code)
    r = requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": 1, "lecture_title": "TEST", "studio_id": st["studios"][0]["id"],
                                            "date": today, "start": "23:00", "est_minutes": 30}, headers=A)
    print("session", r.status_code, r.text[:200])
    ops = requests.get(f"{VP}/ops/settings", headers=A).json()
    s = {"cid": cid, "sid": r.json().get("id"), "studio": st["studios"][0]["id"], "prev_fp": prev, "flags": flags, "token": atok, "today": today, "ops": ops}
    json.dump(s, open(STATE, "w"), ensure_ascii=False)
    print(json.dumps({k: s[k] for k in ("cid", "sid", "studio", "today")}), "ops", ops)


def cleanup():
    s = json.load(open(STATE))
    A, _ = login("admin", "admin123")
    requests.put(f"{VP}/teachers/{TRID}/flags", json=s["flags"], headers=A)
    ops = {**s["ops"], "rewind_sec": 10}
    print("ops restore", requests.put(f"{VP}/ops/settings", json=ops, headers=A).status_code)
    d = db()
    d.vp_settings.update_one({"_id": "main"}, {"$set": s["prev_fp"]})
    ss = [str(x["_id"]) for x in d.vp_sessions.find({"contract_id": s["cid"]}, {"_id": 1})]
    print("ops del", d.vp_session_ops.delete_many({"_id": {"$in": ss}}).deleted_count)
    print("notes del", d.vp_studio_notes.delete_many({"contract_id": s["cid"]}).deleted_count)
    print("sess del", d.vp_sessions.delete_many({"contract_id": s["cid"]}).deleted_count)
    from bson import ObjectId
    q = {"_id": ObjectId(s["cid"])} if ObjectId.is_valid(s["cid"]) else {"_id": s["cid"]}
    print("contract del", d.vp_contracts.delete_one(q).deleted_count, d.vp_contracts.delete_one({"_id": s["cid"]}).deleted_count)


if __name__ == "__main__":
    cleanup() if sys.argv[1:] == ["cleanup"] else setup()

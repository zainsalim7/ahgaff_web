# إعداد/تنظيف عقود TEST_UI_PLAN لاختبار واجهة برنامج التصوير
import json
import os
import sys
from datetime import date

import requests

sys.path.insert(0, os.path.dirname(__file__))
from vp_sig import sig_payload  # noqa: E402

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
VP = f"{BASE_URL}/api/video-production"
TRID = "698ad3da31ab437a06176e2a"
STATE = "/tmp/ui_plan_state.json"


def login(u, p):
    return {"Authorization": f"Bearer {requests.post(f'{BASE_URL}/api/auth/login', json={'username': u, 'password': p}).json()['access_token']}"}


def setup():
    A, T = login("admin", "admin123"), login("222222", "teacher123")
    st = requests.get(f"{VP}/settings", headers=A).json()
    prev_set = {k: st.get(k) or "" for k in ("signatory_signature_id", "college_stamp_id")}
    prev_flags = requests.get(f"{VP}/teachers/{TRID}/flags", headers=A).json()
    uploaded = False
    if not all(prev_set.values()):
        uploaded = True
        for kind in ("signature", "stamp"):
            requests.post(f"{VP}/settings/first-party/{kind}", json={"image": sig_payload()["signature"]}, headers=A)
    if prev_flags.get("app_visible") is False:
        requests.put(f"{VP}/teachers/{TRID}/flags", json={**prev_flags, "app_visible": True}, headers=A)
    ids = []
    for name in ("TEST_UI_PLAN", "TEST_UI_PLAN2"):
        r = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": name, "weekly_hours": 2, "start_date": date.today().isoformat()}, headers=A)
        cid = r.json()["id"]
        ids.append(cid)
        print(requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A).status_code,
              requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T).status_code)
    json.dump({"ids": ids, "prev_set": prev_set, "uploaded": uploaded, "prev_flags": prev_flags}, open(STATE, "w"))
    print("state", ids, prev_set, uploaded, prev_flags)


def cleanup():
    from conftest_vp import cleanup_ids
    from pymongo import MongoClient
    s = json.load(open(STATE))
    A = login("admin", "admin123")
    requests.put(f"{VP}/teachers/{TRID}/flags", json=s["prev_flags"], headers=A)
    if s["uploaded"]:
        MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]].vp_settings.update_one({"_id": "main"}, {"$set": s["prev_set"]})
    cleanup_ids(s["ids"])


if __name__ == "__main__":
    setup() if sys.argv[1] == "setup" else cleanup()

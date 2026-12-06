# UI test helper for teacher screen (/vp-screen) + recorder: setup|cleanup a TEST_ contract with 2 confirmed sessions
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

sys.path.insert(0, os.path.dirname(__file__))
from conftest_vp import _db, cleanup_ids  # noqa: E402
from vp_sig import sig_payload  # noqa: E402

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
VP = f"{BASE_URL}/api/video-production"
TRID = "698ad3da31ab437a06176e2a"
STATE = "/tmp/vp_screen_ui_state.json"


def _login(u, p):
    return {"Authorization": f"Bearer {requests.post(f'{BASE_URL}/api/auth/login', json={'username': u, 'password': p}).json()['access_token']}"}


def setup():
    A, T = _login("admin", "admin123"), _login("222222", "teacher123")
    st = requests.get(f"{VP}/settings", headers=A).json()
    fp_prev = {k: st.get(k) or "" for k in ("signatory_signature_id", "college_stamp_id")}
    if not all(fp_prev.values()):
        for kind in ("signature", "stamp"):
            requests.post(f"{VP}/settings/first-party/{kind}", json={"image": sig_payload()["signature"]}, headers=A)
    flags_prev = requests.get(f"{VP}/teachers/{TRID}/flags", headers=A).json()
    requests.put(f"{VP}/teachers/{TRID}/flags", json={**flags_prev, "app_visible": True}, headers=A)
    s1 = st["studios"][0]["id"]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_SCREEN_UI", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A)
    d = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=985)).isoformat()
    sids = []
    for no, (title, start) in enumerate([("TEST_LEC_ONE", "05:00"), ("TEST_LEC_TWO", "06:00"), ("TEST_LEC_THREE", "07:00")], 1):
        r = requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": no, "lecture_title": title, "studio_id": s1, "date": d, "start": start, "est_minutes": 30}, headers=A)
        assert r.status_code == 200, r.text
        sid = r.json()["id"]
        print("confirm", requests.post(f"{VP}/sessions/{sid}/action", json={"action": "confirm"}, headers=A).status_code)
        sids.append(sid)
    json.dump({"cid": cid, "sids": sids, "fp_prev": fp_prev, "flags_prev": flags_prev}, open(STATE, "w"))
    print(json.dumps({"cid": cid, "sids": sids}))


def cleanup():
    s = json.load(open(STATE))
    A = _login("admin", "admin123")
    requests.put(f"{VP}/teachers/{TRID}/flags", json=s["flags_prev"], headers=A)
    if not all(s["fp_prev"].values()):
        _db().vp_settings.update_one({"_id": "main"}, {"$set": s["fp_prev"]})
    cleanup_ids([s["cid"]], sessions=s["sids"])
    _db().vp_session_ops.delete_many({"_id": {"$in": s["sids"]}})


def extra():
    s = json.load(open(STATE))
    A = _login("admin", "admin123")
    s1 = requests.get(f"{VP}/settings", headers=A).json()["studios"][0]["id"]
    d = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=985)).isoformat()
    r = requests.post(f"{VP}/sessions", json={"contract_id": s["cid"], "lecture_no": 4, "lecture_title": "TEST_LEC_FOUR", "studio_id": s1, "date": d, "start": "08:00", "est_minutes": 30}, headers=A)
    sid = r.json()["id"]
    requests.post(f"{VP}/sessions/{sid}/action", json={"action": "confirm"}, headers=A)
    s["sids"].append(sid)
    json.dump(s, open(STATE, "w"))
    print(sid)


if __name__ == "__main__":
    {"setup": setup, "cleanup": cleanup, "extra": extra}[sys.argv[1]]()

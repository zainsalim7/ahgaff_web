# A teacher account is app-only on the web, except when he is chair/vice/secretary of a council
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API, db = SD.API, SD.db
UA = {"User-Agent": "Mozilla/5.0 Chrome/120 Safari/537"}


def test_teacher_web_login_only_for_council_editors():
    h = SD.login()
    role = next(r for r in requests.get(f"{API}/roles", headers=h, timeout=30).json() if r.get("system_key") == "employee")
    u = requests.post(f"{API}/users", headers=h, timeout=30, json={"username": "TEST_teacher_web", "password": "Test@12345", "full_name": "TEST مدرس", "role_id": role["id"]})
    assert u.status_code == 200, u.text
    uid = u.json()["id"]
    from bson import ObjectId
    db.users.update_one({"_id": ObjectId(uid), "username": "TEST_teacher_web"}, {"$set": {"role": "teacher"}})  # teacher accounts are created from the teachers screen
    login = lambda hd: requests.post(f"{API}/auth/login", json={"username": "TEST_teacher_web", "password": "Test@12345"}, headers=hd, timeout=30)
    me = requests.get(f"{API}/auth/me", headers=h, timeout=30).json()
    body = lambda r: {"name": "TEST_مجلس مدرس", "type": "committee", "owner_type": "university", "members": [
        {"name": "أمين", "role": "secretary", "user_id": str(me.get("id") or me.get("_id"))}, {"name": "مدرس", "role": r, "user_id": uid}]}
    try:
        assert db.users.find_one({"username": "TEST_teacher_web"})["role"] == "teacher"
        assert login(UA).status_code == 403
        assert login({"User-Agent": "okhttp/4", "X-Platform": "android"}).status_code == 200
        c = requests.post(f"{API}/meetings/councils", headers=h, json=body("member"), timeout=30).json()
        assert login(UA).status_code == 403  # plain member: app only
        assert requests.put(f"{API}/meetings/councils/{c['id']}", headers=h, json={**body("chair"), "members": [
            {**m, "role": "chair" if m["user_id"] == uid else m["role"]} for m in c["members"]]}, timeout=30).status_code == 200
        r = login(UA)
        assert r.status_code == 200, r.text
        ht = {"Authorization": f"Bearer {r.json().get('access_token') or r.json().get('token')}"}
        assert requests.post(f"{API}/meetings/councils/{c['id']}/sessions", headers=ht, json={"date": "2026-12-01"}, timeout=30).status_code == 200
        assert requests.get(f"{API}/rc/courses", headers=ht, timeout=30).status_code == 403  # no new powers elsewhere
    finally:
        ids = [str(x["_id"]) for x in db.councils.find({"name": "TEST_مجلس مدرس"})]
        db.council_sessions.delete_many({"council_id": {"$in": ids}})
        db.councils.delete_many({"name": "TEST_مجلس مدرس"})
        requests.delete(f"{API}/users/{uid}", headers=h, timeout=30)

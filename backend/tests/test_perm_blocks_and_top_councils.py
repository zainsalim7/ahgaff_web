# Dedicated permissions: manage_result_blocks (blocks page only) and manage_university_councils (define trustees/university councils)
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API, db = SD.API, SD.db


@pytest.fixture(scope="module")
def env():
    h = SD.login()
    made = {"roles": [], "users": []}

    def user(name, perms):
        r = requests.post(f"{API}/roles", headers=h, timeout=30, json={"name": f"TEST_role_{name}", "description": "t", "permissions": perms})
        assert r.status_code == 200, r.text
        made["roles"].append(r.json()["id"])
        u = requests.post(f"{API}/users", headers=h, timeout=30, json={"username": f"TEST_{name}", "password": "Test@12345", "full_name": f"TEST_{name}", "role_id": r.json()["id"]})
        assert u.status_code == 200, u.text
        made["users"].append(u.json()["id"])
        t = requests.post(f"{API}/auth/login", json={"username": f"TEST_{name}", "password": "Test@12345"}, timeout=30).json()
        return u.json()["id"], {"Authorization": f"Bearer {t.get('access_token') or t.get('token')}"}

    yield {"h": h, "user": user}
    db.councils.delete_many({"name": {"$regex": "^TEST_"}})
    for u in made["users"]:
        requests.delete(f"{API}/users/{u}", headers=h, timeout=30)
    for r in made["roles"]:
        requests.delete(f"{API}/roles/{r}", headers=h, timeout=30)


def test_blocks_only_employee(env):
    _, hb = env["user"]("blocks_clerk", ["manage_result_blocks"])
    _, hn = env["user"]("no_perm", ["view_courses"])
    r = requests.get(f"{API}/results/blocks", headers=hb, timeout=60)
    assert r.status_code == 200, r.text
    assert r.json()["can_manage"] and r.json()["can_settings"] and not r.json()["can_key"]
    assert requests.get(f"{API}/results/blocks", headers=hn, timeout=60).status_code == 403
    cur = r.json()
    body = {"enabled": cur["enabled"], "months": cur["months"], "message": cur["message"], "manual_message": cur["manual_message"], "notify_message": cur["notify_message"]}
    assert requests.put(f"{API}/results/blocks/settings", headers=hb, json=body, timeout=30).status_code == 200  # same values: no real change
    assert requests.put(f"{API}/results/blocks/settings", headers=hn, json=body, timeout=30).status_code == 403
    assert requests.put(f"{API}/results/blocks/key", headers=hb, json={"key": "x" * 40}, timeout=30).status_code == 403  # admin only
    # no access to marks / results center
    assert requests.get(f"{API}/rc/courses", headers=hb, timeout=30).status_code == 403


def test_top_councils_definer(env):
    uid, ht = env["user"]("top_councils", ["manage_university_councils"])
    _, hc = env["user"]("fac_councils", ["manage_councils"])
    M = f"{API}/meetings"
    body = {"name": "TEST_مجلس الأمناء", "type": "trustees", "members": [{"name": "أمين", "role": "secretary", "user_id": uid}]}
    assert requests.post(f"{M}/councils", headers=hc, json=body, timeout=30).status_code == 403
    r = requests.post(f"{M}/councils", headers=ht, json=body, timeout=30)
    assert r.status_code == 200, r.text
    assert requests.get(f"{M}/meta", headers=ht, timeout=30).json()["university"] is True
    assert requests.get(f"{M}/meta", headers=hc, timeout=30).json()["university"] is False
    # the definer is secretary here → can create sessions; system admin (not a member) still cannot see inside
    assert requests.post(f"{M}/councils/{r.json()['id']}/sessions", headers=ht, json={"date": "2026-12-01"}, timeout=30).status_code == 200
    assert requests.get(f"{M}/councils/{r.json()['id']}/sessions", headers=env["h"], timeout=30).status_code == 403
    db.council_sessions.delete_many({"council_id": r.json()["id"]})

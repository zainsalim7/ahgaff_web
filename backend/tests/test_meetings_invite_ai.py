# Meetings: new invite-text GET + AI assist endpoint validation (new in iteration 247)
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API, db = SD.API, SD.db
M = f"{API}/meetings"


def _login(username, password):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=30).json()
    return {"Authorization": f"Bearer {r.get('access_token') or r.get('token')}"}


def _mk_user(h, name):
    role = next(r for r in requests.get(f"{API}/roles", headers=h, timeout=30).json() if r.get("system_key") == "dean" or "عميد" in r.get("name", ""))
    fac = requests.get(f"{API}/faculties", headers=h, timeout=30).json()[0]
    r = requests.post(f"{API}/users", headers=h, timeout=30, json={"username": name, "password": "Test@12345", "full_name": name, "role_id": role["id"],
                                                                  "faculty_id": fac["id"], "faculty_ids": [fac["id"]]})
    assert r.status_code == 200, r.text
    return r.json()["id"], _login(name, "Test@12345"), fac["id"]


@pytest.fixture(scope="module")
def env():
    h = SD.login()
    me = requests.get(f"{API}/auth/me", headers=h, timeout=30).json()
    st = {"h": h, "admin": str(me.get("id") or me.get("_id"))}
    st["chair"], st["hc"], st["fac"] = _mk_user(h, "TEST_mia_chair")
    st["out"], st["ho"], _ = _mk_user(h, "TEST_mia_outsider")

    members = [
        {"name": "رئيس", "role": "chair", "user_id": st["chair"]},
        {"name": "أمين", "role": "secretary", "user_id": st["admin"]},
        {"name": "عضو بلا حساب", "role": "member"},
        {"name": "عضو بلا حساب 2", "role": "member"},
    ]
    r = requests.post(f"{M}/councils", headers=h, timeout=30, json={
        "name": "TEST_mia_council", "type": "committee", "owner_type": "faculty",
        "owner_id": st["fac"], "committee_kind": "temporary", "members": members
    })
    assert r.status_code == 200, r.text
    st["cid"] = r.json()["id"]

    s = requests.post(f"{M}/councils/{st['cid']}/sessions", headers=h,
                      json={"date": "2026-12-25", "start_time": "10:00", "place": "قاعة الاختبار"}, timeout=30).json()
    st["sid"] = s["id"]
    # add one item with title
    body = {**s, "items": [{"title": "بند أول", "presenter": "أ. فلان", "discussion": "", "decision": "", "outcome": "", "kind": "normal"}, *s["items"]]}
    requests.put(f"{M}/sessions/{st['sid']}", headers=h, json=body, timeout=30)
    yield st
    # cleanup
    ids = [str(c["_id"]) for c in db.councils.find({"name": {"$regex": "^TEST_mia_"}})]
    db.council_sessions.delete_many({"council_id": {"$in": ids}})
    db.councils.delete_many({"_id": {"$in": [c for c in db.councils.distinct("_id", {"name": {"$regex": "^TEST_mia_"}})]}})
    db.notifications.delete_many({"user_id": {"$in": [st["chair"], st["admin"], st["out"]]}, "type": "council"})
    for u in (st["chair"], st["out"]):
        requests.delete(f"{API}/users/{u}", headers=h, timeout=30)


def test_invite_text_shape(env):
    """GET /sessions/{id}/invite-text returns text, with_account, without_account"""
    r = requests.get(f"{M}/sessions/{env['sid']}/invite-text", headers=env["h"], timeout=30)
    assert r.status_code == 200, r.text
    j = r.json()
    assert isinstance(j.get("text"), str) and len(j["text"]) > 10
    assert j["with_account"] == 2  # chair + admin(secretary)
    assert isinstance(j["without_account"], list) and len(j["without_account"]) == 2
    assert "عضو بلا حساب" in j["without_account"]
    # text should contain council name, session number, place, agenda title, hijri date
    assert "TEST_mia_council" in j["text"]
    assert "بند أول" in j["text"]
    assert "قاعة الاختبار" in j["text"]
    assert "2026-12-25" in j["text"] or "هـ" in j["text"]  # hijri rendering present


def test_invite_text_isolation(env):
    assert requests.get(f"{M}/sessions/{env['sid']}/invite-text", headers=env["ho"], timeout=30).status_code == 403


def test_ai_empty_text_400(env):
    r = requests.post(f"{M}/sessions/{env['sid']}/ai", headers=env["h"],
                      json={"mode": "rewrite_discussion", "discussion": ""}, timeout=30)
    assert r.status_code == 400


def test_ai_empty_discussion_for_draft_decision_400(env):
    r = requests.post(f"{M}/sessions/{env['sid']}/ai", headers=env["h"],
                      json={"mode": "draft_decision", "discussion": "   "}, timeout=30)
    assert r.status_code == 400


def test_ai_empty_decision_for_rewrite_decision_400(env):
    r = requests.post(f"{M}/sessions/{env['sid']}/ai", headers=env["h"],
                      json={"mode": "rewrite_decision", "decision": ""}, timeout=30)
    assert r.status_code == 400


def test_ai_unknown_mode_400(env):
    r = requests.post(f"{M}/sessions/{env['sid']}/ai", headers=env["h"],
                      json={"mode": "foobar", "discussion": "اي نص"}, timeout=30)
    assert r.status_code == 400


def test_ai_outsider_403(env):
    r = requests.post(f"{M}/sessions/{env['sid']}/ai", headers=env["ho"],
                      json={"mode": "rewrite_discussion", "discussion": "نص"}, timeout=30)
    assert r.status_code == 403


def test_ai_happy_path_returns_text(env):
    """Live call to EMERGENT_LLM_KEY (may take up to 60s)."""
    r = requests.post(f"{M}/sessions/{env['sid']}/ai", headers=env["h"],
                      json={"mode": "rewrite_discussion", "title": "بند أول",
                            "discussion": "ناقش المجلس الموضوع واتفق الأعضاء على المضي قدما بالخطة"},
                      timeout=90)
    # Allow 503 if key missing, 502 if LLM transient fail — but in this env key is configured.
    assert r.status_code in (200, 502, 503), r.text
    if r.status_code == 200:
        assert isinstance(r.json().get("text"), str) and len(r.json()["text"].strip()) > 0


def test_resend_invite_only_when_invited(env):
    # before status=invited, resending should 400
    r = requests.post(f"{M}/sessions/{env['sid']}/invite", headers=env["h"], json={"text": "نص اختبار"}, timeout=30)
    assert r.status_code == 400
    # push to invited
    assert requests.post(f"{M}/sessions/{env['sid']}/status", headers=env["h"], json={"to": "invited"}, timeout=30).status_code == 200
    r = requests.post(f"{M}/sessions/{env['sid']}/invite", headers=env["h"], json={"text": "نص اختبار معاد"}, timeout=30)
    assert r.status_code == 200, r.text
    assert r.json()["count"] >= 1


def test_ai_real_suggestion(env):
    r = requests.post(f"{M}/sessions/{env['sid']}/ai", headers=env["h"], timeout=90,
                      json={"mode": "draft_decision", "title": "التقرير المؤسسي", "discussion": "نظر المجلس في التقرير السنوي وأوصى بزيادة الجهد في تنفيذ الخطة."})
    assert r.status_code == 200 and len(r.json()["text"]) > 15

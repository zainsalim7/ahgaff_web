# إعادة النظر في قرار سابق: بند مستقل يسجّل أثره على القرار القديم عند الاعتماد
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402
from test_meetings_invite_ai import _mk_user  # noqa: E402

API, db = SD.API, SD.db
M = f"{API}/meetings"


def _approve(sid, h, hs, body):
    assert requests.put(f"{M}/sessions/{sid}", headers=h, json=body, timeout=30).status_code == 200
    for to in ("invited", "held"):
        assert requests.post(f"{M}/sessions/{sid}/status", headers=h, json={"to": to, "force": True}, timeout=30).status_code == 200
    r = requests.post(f"{M}/sessions/{sid}/status", headers=h, json={"to": "pending_sign"}, timeout=30)
    if r.status_code != 200:
        return r
    for x in (h, hs):
        assert requests.post(f"{M}/sessions/{sid}/sign", headers=x, json={}, timeout=30).status_code == 200
    return requests.post(f"{M}/sessions/{sid}/approve", headers=h, json={}, timeout=30)


@pytest.fixture(scope="module")
def env():
    h = SD.login()
    me = requests.get(f"{API}/auth/me", headers=h, timeout=30).json()
    sec, hs, fac = _mk_user(h, "TEST_mro_sec")
    c = requests.post(f"{M}/councils", headers=h, timeout=30, json={"name": "TEST_mro_council", "type": "committee", "owner_type": "faculty", "owner_id": fac, "committee_kind": "temporary",
                                                                   "members": [{"name": "رئيس", "role": "chair", "user_id": str(me.get("id") or me.get("_id"))}, {"name": "أمين", "role": "secretary", "user_id": sec}]}).json()
    yield {"h": h, "hs": hs, "cid": c["id"]}
    ids = [str(x["_id"]) for x in db.councils.find({"name": {"$regex": "^TEST_mro_"}})]
    db.council_sessions.delete_many({"council_id": {"$in": ids}})
    db.councils.delete_many({"name": {"$regex": "^TEST_mro_"}})
    db.users.delete_many({"username": {"$regex": "^TEST_mro_"}})


def test_reopen_flow(env):
    h, hs, cid = env["h"], env["hs"], env["cid"]
    s1 = requests.post(f"{M}/councils/{cid}/sessions", headers=h, json={"date": "2026-01-10"}, timeout=30).json()
    item = {"kind": "normal", "title": "شراء أجهزة", "discussion": "نوقش", "decision": "قرر المجلس الشراء", "outcome": "approved", "due_date": "2026-02-01"}
    assert _approve(s1["id"], h, hs, {**s1, "items": [item, *s1["items"]]}).status_code == 200

    s2 = requests.post(f"{M}/councils/{cid}/sessions", headers=h, json={"date": "2026-03-10"}, timeout=30).json()
    prev = requests.get(f"{M}/sessions/{s2['id']}/prev-items", headers=h, timeout=30).json()
    old = next(i for i in prev["items"] if i["title"] == "شراء أجهزة")
    assert old["decision_no"] and prev["session_id"] == s1["id"]
    dec = lambda: next(d for d in requests.get(f"{M}/councils/{cid}/decisions", headers=h, timeout=30).json()["items"] if d["item_id"] == old["id"])
    assert dec()["overdue"] is True

    new = {"kind": "normal", "title": "إعادة النظر: شراء أجهزة", "discussion": "أعيد النقاش", "decision": "قرر المجلس إلغاء الشراء", "outcome": "approved",
           "reopens": {"session_id": prev["session_id"], "item_id": old["id"], "number": prev["number"], "date": prev["date"], "decision_no": old["decision_no"], "title": old["title"], "text": old["decision"]}}
    body = {**s2, "items": [s2["items"][0], new, *s2["items"][1:]], "ratification": {"status": "as_is", "amendments": ""}}
    r = _approve(s2["id"], h, hs, body)
    assert r.status_code == 400 and "أثر" in r.json()["detail"]
    for to in ("invited", "draft"):  # رجوع للتحرير ثم تحديد الأثر
        requests.post(f"{M}/sessions/{s2['id']}/status", headers=h, json={"to": to}, timeout=30)
    body["items"][1]["reopen_effect"] = "revoke"
    assert _approve(s2["id"], h, hs, body).status_code == 200

    d = dec()
    assert d["superseded"]["effect"] == "revoke" and d["superseded"]["number"] == s2["number"] and d["overdue"] is False
    assert d["decision"] == "قرر المجلس الشراء"  # نص المحضر القديم لا يُمسّ
    assert requests.get(f"{M}/sessions/{s2['id']}/pdf", headers=h, timeout=60).status_code == 200

    assert requests.post(f"{M}/sessions/{s2['id']}/unapprove", headers=h, json={"reason": "اختبار إلغاء الاعتماد"}, timeout=30).status_code == 200
    d = dec()
    assert d["superseded"] is None and d["overdue"] is True

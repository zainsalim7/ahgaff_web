# University councils & meeting minutes: closed-per-council isolation, quorum, decisions numbering, sign/approve, ratify previous minutes, PDF
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API, db = SD.API, SD.db
M = f"{API}/meetings"


def _user(h, name, perms=None):
    role = next(r for r in requests.get(f"{API}/roles", headers=h, timeout=30).json() if r.get("system_key") == "dean" or "عميد" in r.get("name", ""))
    fac = requests.get(f"{API}/faculties", headers=h, timeout=30).json()[0]
    r = requests.post(f"{API}/users", headers=h, timeout=30, json={"username": name, "password": "Test@12345", "full_name": name, "role_id": role["id"],
                                                                 "faculty_id": fac["id"], "faculty_ids": [fac["id"]]})
    assert r.status_code == 200, r.text
    t = requests.post(f"{API}/auth/login", json={"username": name, "password": "Test@12345"}, timeout=30).json()
    return r.json()["id"], {"Authorization": f"Bearer {t.get('access_token') or t.get('token')}"}, fac["id"]


@pytest.fixture(scope="module")
def env():
    h = SD.login()
    me = requests.get(f"{API}/auth/me", headers=h, timeout=30).json()
    st = {"h": h, "admin": str(me.get("id") or me.get("_id"))}
    st["chair"], st["hc"], st["fac"] = _user(h, "TEST_council_chair")
    st["out"], st["ho"], _ = _user(h, "TEST_council_outsider")
    yield st
    ids = [str(c["_id"]) for c in db.councils.find({"name": {"$regex": "^TEST_"}})]
    db.council_sessions.delete_many({"council_id": {"$in": ids}})
    db.councils.delete_many({"name": {"$regex": "^TEST_"}})
    for u in (st["chair"], st["out"]):
        requests.delete(f"{API}/users/{u}", headers=h, timeout=30)


def test_full_flow(env):
    h, hc, ho = env["h"], env["hc"], env["ho"]
    members = [{"name": "رئيس", "role": "chair", "user_id": env["chair"]}, {"name": "أمين", "role": "secretary", "user_id": env["admin"]},
               {"name": "عضو خارجي 1", "role": "member"}, {"name": "عضو خارجي 2", "role": "member"}]
    # outsider without the permission cannot define councils; dean-level user cannot own a faculty council without the permission
    assert requests.post(f"{M}/councils", headers=ho, json={"name": "TEST_X", "type": "faculty", "owner_id": env["fac"], "members": members}, timeout=30).status_code == 403
    # a council needs an account-linked chair/vice/secretary
    r = requests.post(f"{M}/councils", headers=h, json={"name": "TEST_مجلس", "type": "committee", "owner_type": "faculty", "owner_id": env["fac"], "members": [{"name": "x", "role": "chair"}]}, timeout=30)
    assert r.status_code == 400
    r = requests.post(f"{M}/councils", headers=h, json={"name": "TEST_لجنة", "type": "committee", "owner_type": "faculty", "owner_id": env["fac"], "committee_kind": "temporary", "members": members}, timeout=30)
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert r.json()["my_role"] == "secretary" and r.json()["can_edit_sessions"]
    # isolation: outsider sees neither the council nor its sessions
    assert all(c["id"] != cid for c in requests.get(f"{M}/councils", headers=ho, timeout=30).json()["items"])
    assert requests.get(f"{M}/councils/{cid}/sessions", headers=ho, timeout=30).status_code == 403

    s1 = requests.post(f"{M}/councils/{cid}/sessions", headers=h, json={"date": "2026-10-05", "place": "قاعة المجلس"}, timeout=30).json()
    assert s1["number"] == 1 and s1["year"] == "2026/2027" and [i["kind"] for i in s1["items"]] == ["aob"]
    sid = s1["id"]
    assert requests.get(f"{M}/sessions/{sid}", headers=ho, timeout=30).status_code == 403
    assert requests.get(f"{M}/sessions/{sid}/pdf", headers=ho, timeout=30).status_code == 403

    att = [{**a, "status": "absent" if a["name"].startswith("عضو") else "present"} for a in s1["attendance"]]
    items = [{"title": "اعتماد الخطة", "discussion": "ناقش المجلس الخطة", "decision": "إقرار الخطة", "outcome": "approved", "assignee": "الشؤون الأكاديمية",
              "vote": {"mode": "majority", "yes": 2, "no": 1, "abstain": 0, "reservations": [{"name": "عضو", "text": "تحفظ على البند"}]}},
             {"title": "بند مؤجل", "outcome": "deferred"}, *s1["items"]]
    r = requests.put(f"{M}/sessions/{sid}", headers=h, json={**s1, "attendance": att, "items": items, "guests": [{"name": "ضيف دائم", "title": "مستشار"}]}, timeout=30)
    assert r.status_code == 200, r.text
    assert r.json()["quorum"] == {"members": 4, "present": 2, "required": 3, "met": False}
    assert requests.get(f"{M}/councils/{cid}/people", headers=h, timeout=30).json()["items"] == [{"name": "ضيف دائم", "title": "مستشار"}]
    st = lambda to, **k: requests.post(f"{M}/sessions/{sid}/status", headers=h, json={"to": to, **k}, timeout=30)
    assert st("invited").status_code == 200
    assert st("held").status_code == 409  # no quorum
    att[2]["status"] = "present"
    cur = requests.get(f"{M}/sessions/{sid}", headers=h, timeout=30).json()
    assert requests.put(f"{M}/sessions/{sid}", headers=h, json={**cur, "attendance": att}, timeout=30).json()["quorum"]["met"]
    assert st("held").status_code == 200
    r = st("pending_sign")
    assert r.status_code == 200 and r.json()["items"][0]["decision_no"] == "1"
    assert requests.put(f"{M}/sessions/{sid}", headers=h, json=cur, timeout=30).status_code == 400  # locked
    ap = lambda hh: requests.post(f"{M}/sessions/{sid}/approve", headers=hh, timeout=30)
    assert ap(h).status_code == 400  # nothing signed yet
    assert requests.post(f"{M}/sessions/{sid}/sign", headers=ho, json={}, timeout=30).status_code == 403
    assert requests.post(f"{M}/sessions/{sid}/sign", headers=h, json={}, timeout=30).status_code == 200
    assert ap(h).status_code == 400  # chair has not signed
    assert requests.post(f"{M}/sessions/{sid}/sign", headers=hc, json={}, timeout=30).status_code == 200
    r = ap(hc)
    assert r.status_code == 200 and r.json()["status"] == "approved" and not r.json()["can_edit"]
    pdf = requests.get(f"{M}/sessions/{sid}/pdf", headers=hc, timeout=60)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

    # next session: ratify item + carried-over deferred item; approval by signed paper copy marks the previous minutes ratified
    s2 = requests.post(f"{M}/councils/{cid}/sessions", headers=h, json={"date": "2026-11-02"}, timeout=30).json()
    assert s2["number"] == 2 and [i["kind"] for i in s2["items"]] == ["ratify", "normal", "aob"] and s2["items"][1]["carried_from"]["number"] == 1
    assert all(x["id"] != s2["id"] for x in requests.get(f"{M}/councils/{cid}/sessions", headers=hc, timeout=30).json()["items"]) is False  # chair is an editor: sees drafts
    sid2 = s2["id"]
    s2["items"][1].update({"discussion": "نوقش", "decision": "الموافقة", "outcome": "approved"})
    requests.put(f"{M}/sessions/{sid2}", headers=h, json={**s2, "ratification": {"status": "amended", "amendments": "تصويب اسم"}}, timeout=30)
    for to in ("invited", "held", "pending_sign"):
        r = requests.post(f"{M}/sessions/{sid2}/status", headers=h, json={"to": to}, timeout=30)
        assert r.status_code == 200, r.text
    assert r.json()["items"][1]["decision_no"] == "2"
    r = requests.post(f"{M}/sessions/{sid2}/signed-copy", headers=h, files={"file": ("signed.pdf", b"%PDF-1.4 signed", "application/pdf")}, timeout=60)
    assert r.status_code == 200, r.text
    fid = r.json()["signed_copy"]["id"]
    assert requests.get(f"{M}/sessions/{sid2}/files/{fid}", headers=ho, timeout=30).status_code == 403
    assert requests.get(f"{M}/sessions/{sid2}/files/{fid}", headers=hc, timeout=30).content == b"%PDF-1.4 signed"
    assert requests.post(f"{M}/sessions/{sid2}/approve", headers=h, timeout=30).status_code == 200
    one = requests.get(f"{M}/sessions/{sid}", headers=h, timeout=30).json()
    assert one["ratified"]["number"] == 2 and one["ratified"]["status"] == "amended" and not one["can_unapprove"]
    assert requests.post(f"{M}/sessions/{sid}/unapprove", headers=hc, json={"reason": "خطأ في النص"}, timeout=30).status_code == 400
    assert requests.post(f"{M}/sessions/{sid2}/unapprove", headers=h, json={"reason": "خطأ في النص"}, timeout=30).status_code == 403  # chair only
    assert requests.post(f"{M}/sessions/{sid2}/unapprove", headers=hc, json={"reason": "خطأ في النص"}, timeout=30).status_code == 200
    assert requests.get(f"{M}/sessions/{sid}", headers=h, timeout=30).json()["ratified"] is None
    assert requests.delete(f"{M}/councils/{cid}", headers=h, timeout=30).status_code == 400  # has documented sessions

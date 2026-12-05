# الأستوديو والمونتاج: الصلاحيات، ملاحظات للمدرس (اطلاع/حذف)، التقييم الداخلي لا يصل للمدرس، سجل الانقطاعات، التسليم، المونتاج، ملف العلامات
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
from conftest_vp import _db, cleanup_ids  # noqa: E402
from vp_sig import ensure_first_party, sig_payload  # noqa: E402

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
VP = f"{BASE_URL}/api/video-production"
TRID = "698ad3da31ab437a06176e2a"
S = {"contracts": []}


def _login(u, p):
    return {"Authorization": f"Bearer {requests.post(f'{BASE_URL}/api/auth/login', json={'username': u, 'password': p}).json()['access_token']}"}


@pytest.fixture(scope="module")
def H():
    h = {"admin": _login("admin", "admin123"), "teacher": _login("222222", "teacher123"), "reg": _login("test_registrar", "test1234")}
    restore = ensure_first_party(VP, h["admin"])
    prev = requests.get(f"{VP}/teachers/{TRID}/flags", headers=h["admin"]).json()
    requests.put(f"{VP}/teachers/{TRID}/flags", json={**prev, "app_visible": True}, headers=h["admin"])
    yield h
    requests.put(f"{VP}/teachers/{TRID}/flags", json=prev, headers=h["admin"])
    restore()
    db = _db()
    ss = [str(s["_id"]) for s in db.vp_sessions.find({"contract_id": {"$in": S["contracts"]}}, {"_id": 1})]
    db.vp_session_ops.delete_many({"_id": {"$in": ss}})
    db.vp_studio_notes.delete_many({"contract_id": {"$in": S["contracts"]}})
    cleanup_ids(S["contracts"])


def test_ops_flow(H):
    A, T = H["admin"], H["teacher"]
    assert requests.get(f"{VP}/studio/board", headers=H["reg"]).status_code == 403
    assert requests.get(f"{VP}/editing/queue", headers=H["reg"]).status_code == 403
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_OPS نحو", "weekly_hours": 2,
                                                 "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A)
    st = requests.get(f"{VP}/settings", headers=A).json()
    d = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=900)).isoformat()
    r = requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": 1, "lecture_title": "TEST", "studio_id": st["studios"][0]["id"], "date": d, "start": "05:00",
                                             "est_minutes": 30}, headers=A)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    # التسليم قبل التصوير مرفوض
    assert requests.post(f"{VP}/sessions/{sid}/handoff", json={}, headers=A).status_code == 400
    requests.post(f"{VP}/sessions/{sid}/action", json={"action": "confirm"}, headers=A)
    assert requests.post(f"{VP}/sessions/{sid}/action", json={"action": "advance", "actual_minutes": 30}, headers=A).status_code == 200
    # سجل الانقطاعات
    rec = {"files": [{"no": 1, "dur": 1800, "events": [{"type": "cut", "press": 750, "at": 740, "end": 785, "reason": "توقف المدرس"}, {"type": "mark", "press": 900, "at": 890}]},
                     {"no": 2, "events": [{"type": "cut", "press": 60, "at": 50, "end": 70}]}], "offset": 2}
    assert requests.put(f"{VP}/sessions/{sid}/rec", json=rec, headers=A).status_code == 200
    assert requests.put(f"{VP}/sessions/{sid}/rec", json={"files": [{"no": 1, "events": [{"type": "cut", "at": 10, "end": 5}]}]}, headers=A).status_code == 400
    g = requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()
    assert len(g["rec"]["files"]) == 2 and g["settings"]["rewind_sec"] == 10
    assert g["net"] == {"total_sec": 1800, "cuts_sec": 65, "net_sec": 1735, "net_minutes": 29}
    csv = requests.get(f"{VP}/sessions/{sid}/markers", params={"fmt": "csv"}, headers=A)
    assert csv.status_code == 200 and "00:12:22:00" in csv.text and "توقف المدرس" in csv.text
    edl = requests.get(f"{VP}/sessions/{sid}/markers", params={"fmt": "edl"}, headers=A)
    assert "|M:" in edl.text and "ResolveColorRed" in edl.text
    # تسليم ومونتاج
    assert requests.post(f"{VP}/sessions/{sid}/handoff", json={"link": "ftp://x"}, headers=A).status_code == 400
    assert requests.post(f"{VP}/sessions/{sid}/handoff", json={"mode": "x"}, headers=A).status_code == 400
    assert requests.post(f"{VP}/sessions/{sid}/handoff", json={"mode": "direct", "link": "", "files_count": 2, "note": "TEST"}, headers=A).status_code == 200
    assert requests.post(f"{VP}/sessions/{sid}/handoff", json={"mode": "direct"}, headers=A).status_code == 400  # سُلِّم مسبقاً
    assert requests.get(f"{VP}/sessions/{sid}", headers=A).json()["status"] == "raw"
    q = requests.get(f"{VP}/editing/queue", headers=A).json()["items"]
    row = next(x for x in q if x["id"] == sid)
    assert row["handoff"]["status"] == "sent" and row["rec_events"] == 3
    assert requests.post(f"{VP}/sessions/{sid}/editing", json={"action": "done"}, headers=A).status_code == 400
    assert requests.post(f"{VP}/sessions/{sid}/editing", json={"action": "return"}, headers=A).status_code == 400
    for a, want in (("receive", "editing"), ("start", "editing"), ("done", "edited")):
        assert requests.post(f"{VP}/sessions/{sid}/editing", json={"action": a}, headers=A).status_code == 200
        assert requests.get(f"{VP}/sessions/{sid}", headers=A).json()["status"] == want  # المرحلة تتبع المونتاج
    # تقييم داخلي + ملاحظات للمدرس
    assert requests.put(f"{VP}/sessions/{sid}/review", json={"rating": "redo", "reason": "TEST", "internal_note": "سري"}, headers=A).status_code == 200
    n = requests.post(f"{VP}/studio/notes", json={"contract_id": cid, "session_id": sid, "kind": "alert", "text": "TEST الصوت منخفض"}, headers=A).json()["id"]
    requests.post(f"{VP}/studio/notes", json={"contract_id": cid, "kind": "thanks", "text": "TEST شكراً"}, headers=A)
    mine = requests.get(f"{VP}/my/studio-notes", params={"contract_id": cid}, headers=T).json()
    assert mine["unseen"] == 2 and all("by" not in x for x in mine["items"])
    requests.post(f"{VP}/my/studio-notes/{n}/seen", headers=T)
    assert next(x for x in requests.get(f"{VP}/studio/notes", params={"contract_id": cid}, headers=A).json()["items"] if x["id"] == n)["seen_at"]
    assert requests.delete(f"{VP}/studio/notes/{n}", headers=A).status_code == 200
    assert requests.get(f"{VP}/my/studio-notes", params={"contract_id": cid}, headers=T).json()["items"].__len__() == 1
    # البيانات الداخلية لا تصل للمدرس
    my = next(x for x in requests.get(f"{VP}/my/sessions", headers=T).json()["items"] if x["id"] == sid)
    assert not any(k in my for k in ("review", "internal_note", "rec", "handoff"))
    pr = requests.get(f"{VP}/studio/progress", headers=A).json()
    assert any(x["id"] == cid and x["filmed"] == 1 and x["edited"] == 1 for x in pr["items"])
    assert requests.get(f"{VP}/studio/delays", headers=A).status_code == 200

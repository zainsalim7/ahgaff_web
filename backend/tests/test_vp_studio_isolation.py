# عزل الأستوديوهات + صفحة موظف الأستوديو: لا عقود (إلا السارية للحجز) ولا إعدادات، ويرى أستوديوهاته فقط
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
from conftest_vp import cleanup_ids  # noqa: E402
from vp_sig import ensure_first_party, sig_payload  # noqa: E402

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
VP = f"{BASE_URL}/api/video-production"
TRID = "698ad3da31ab437a06176e2a"
S = {"contracts": [], "users": []}


def _login(u, p):
    return {"Authorization": f"Bearer {requests.post(f'{BASE_URL}/api/auth/login', json={'username': u, 'password': p}).json()['access_token']}"}


def _user(h, perms):
    un = f"TEST_iso_{uuid.uuid4().hex[:6]}"
    r = requests.post(f"{BASE_URL}/api/users", json={"username": un, "full_name": f"TEST_ {un}", "password": "test1234", "role": "employee", "permissions": perms}, headers=h)
    assert r.status_code == 200, r.text
    S["users"].append(r.json()["id"])
    return r.json()["id"], _login(un, "test1234")


@pytest.fixture(scope="module")
def H():
    h = {"admin": _login("admin", "admin123"), "teacher": _login("222222", "teacher123")}
    restore = ensure_first_party(VP, h["admin"])
    prev = requests.get(f"{VP}/teachers/{TRID}/flags", headers=h["admin"]).json()
    requests.put(f"{VP}/teachers/{TRID}/flags", json={**prev, "app_visible": True}, headers=h["admin"])
    st0 = requests.get(f"{VP}/settings", headers=h["admin"]).json()
    yield h
    requests.put(f"{VP}/settings", json=st0, headers=h["admin"])
    requests.put(f"{VP}/teachers/{TRID}/flags", json=prev, headers=h["admin"])
    restore()
    cleanup_ids(S["contracts"], users=S["users"])


def test_isolation(H):
    A = H["admin"]
    st = requests.get(f"{VP}/settings", headers=A).json()
    added = len(st["studios"]) < 2
    if added:
        st["studios"].append({"name": "TEST_أستوديو ب", "location": "", "is_active": True})
        st = requests.put(f"{VP}/settings", json=st, headers=A).json()
    s1, s2 = st["studios"][0]["id"], st["studios"][1]["id"]
    uid, U = _user(A, ["vp_studio"])
    _, M = _user(A, ["vp_studio_manager"])
    cu, _ = _user(A, [])
    requests.put(f"{BASE_URL}/api/users/{cu}/custom-permissions", json={"custom_permissions": ["vp_studio"]}, headers=A)
    assert any(x["id"] == cu for x in requests.get(f"{VP}/studio-staff", headers=A).json())
    # موظف الأستوديو لا يعدّل الإعدادات؛ مدير الأستوديو يعدّلها
    assert requests.put(f"{VP}/settings", json=st, headers=U).status_code == 403
    assert any(x["id"] == uid for x in requests.get(f"{VP}/studio-staff", headers=M).json())
    vid, V = _user(A, ["vp_studio", "vp_view", "vp_manage_plan"])
    st["studios"][0]["staff_ids"] = [uid, vid]
    r = requests.put(f"{VP}/settings", json=st, headers=M)
    assert r.status_code == 200, r.text
    assert requests.get(f"{VP}/settings", headers=A).json()["studios"][0]["staff_ids"] == [uid, vid]
    # موظف الأستوديو يرى أستوديوهه فقط
    assert [x["id"] for x in requests.get(f"{VP}/settings", headers=U).json()["studios"]] == [s1]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_ISO", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=H["teacher"])
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A)
    d = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=910)).isoformat()
    mk = lambda sid_, no, start, h: requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": no, "lecture_title": "TEST", "studio_id": sid_, "date": d, "start": start, "est_minutes": 30}, headers=h)
    a = mk(s1, 1, "05:00", A).json()["id"]
    b = mk(s2, 2, "06:00", A).json()["id"]
    ids = [x["id"] for x in requests.get(f"{VP}/sessions", params={"date_from": d, "date_to": d}, headers=U).json()["items"]]
    assert a in ids and b not in ids
    vids = [x["id"] for x in requests.get(f"{VP}/sessions", params={"date_from": d, "date_to": d}, headers=V).json()["items"]]
    assert a in vids and b not in vids  # الإسناد يعزل حتى مع صلاحيات أخرى
    assert requests.get(f"{VP}/sessions/{b}", headers=U).status_code == 403
    assert requests.post(f"{VP}/sessions/{b}/action", json={"action": "confirm"}, headers=U).status_code == 403
    assert requests.get(f"{VP}/sessions/{b}/rec", headers=U).status_code == 404
    assert mk(s2, 3, "07:00", U).status_code == 403
    assert mk(s1, 3, "07:00", U).status_code == 200
    assert requests.post(f"{VP}/sessions/{a}/action", json={"action": "confirm", "studio_id": s2}, headers=U).status_code == 403
    assert requests.post(f"{VP}/sessions/{a}/action", json={"action": "confirm"}, headers=U).status_code == 200
    assert [x["id"] for x in requests.get(f"{VP}/availability", params={"date": d, "start": "10:00"}, headers=U).json()["studios"]] == [s1]
    # العقود: السارية فقط (لاختيار العقد عند الحجز) وبلا مبالغ
    cs = requests.get(f"{VP}/contracts", params={"status": "draft"}, headers=U).json()
    assert all(c["status"] == "issued" for c in cs["items"]) and not cs["can_finance"]
    # المدير يرى الكل
    ids = [x["id"] for x in requests.get(f"{VP}/sessions", params={"date_from": d, "date_to": d}, headers=M).json()["items"]]
    assert a in ids and b in ids


def test_app_collapse(H):
    A, T = H["admin"], H["teacher"]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_COLLAPSE", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A)
    assert requests.post(f"{VP}/contracts/{cid}/app-collapse", json={"collapsed": True}, headers=A).status_code == 400
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "complete"}, headers=A)
    _, U = _user(A, ["vp_studio"])
    assert requests.post(f"{VP}/contracts/{cid}/app-collapse", json={"collapsed": True}, headers=U).status_code == 403
    assert requests.post(f"{VP}/contracts/{cid}/app-collapse", json={"collapsed": True}, headers=A).status_code == 200
    items = requests.get(f"{VP}/my/contracts", headers=T).json()["items"]
    card = next(x for x in items if x["id"] == cid)
    assert card["collapsed"] and "summary" in card and "items" not in card and "payments" not in card and card["completed_at"]
    assert [bool(x.get("collapsed")) for x in items] == sorted(bool(x.get("collapsed")) for x in items)
    assert requests.get(f"{VP}/contracts/{cid}", headers=T).status_code == 403
    assert requests.get(f"{VP}/contracts/{cid}/pdf", headers=T).status_code == 200
    assert requests.get(f"{VP}/contracts/{cid}", headers=A).json()["app_collapsed"] is True
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "reopen"}, headers=A)
    full = next(x for x in requests.get(f"{VP}/my/contracts", headers=T).json()["items"] if x["id"] == cid)
    assert not full.get("collapsed") and "items" in full


def test_rec_lock_and_reshoot(H):
    A, T = H["admin"], H["teacher"]
    st = requests.get(f"{VP}/settings", headers=A).json()
    s1 = st["studios"][0]["id"]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_RESHOOT", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A)
    d = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=920)).isoformat()
    sid = requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": 1, "lecture_title": "TEST", "studio_id": s1, "date": d, "start": "05:00", "est_minutes": 30}, headers=A).json()["id"]
    assert requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()["lock"]["recording"] is True  # requested
    requests.post(f"{VP}/sessions/{sid}/action", json={"action": "confirm"}, headers=A)
    lk = requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()["lock"]
    assert lk == {"recording": False, "editing": False, "reason": ""}
    ev = {"id": "e1", "type": "cut", "press": 20, "at": 10, "end": 15, "reason": "", "note": ""}
    assert requests.put(f"{VP}/sessions/{sid}/rec", json={"files": [{"no": 1, "events": [ev]}]}, headers=A).status_code == 200
    assert requests.post(f"{VP}/sessions/{sid}/rec/end", headers=A).status_code == 200
    assert requests.post(f"{VP}/sessions/{sid}/rec/end", headers=A).status_code == 400
    g = requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()
    assert g["lock"]["recording"] and not g["lock"]["editing"] and g["rec"]["ended_at"]
    assert requests.get(f"{VP}/sessions/{sid}", headers=A).json()["rec_ended"] is True
    assert requests.put(f"{VP}/sessions/{sid}/rec", json={"files": [{"no": 1, "events": [{**ev, "at": 8}]}]}, headers=A).status_code == 200
    assert requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()["rec"]["ended_at"]  # التصحيح لا يفتح القفل
    # إعادة التصوير قبل التصوير مرفوضة
    assert requests.post(f"{VP}/sessions/{sid}/reshoot", json={"reason": "x", "studio_id": s1, "date": d, "start": "08:00"}, headers=A).status_code == 400
    assert requests.post(f"{VP}/sessions/{sid}/filmed", json={"actual_minutes": 25}, headers=A).status_code == 200
    assert requests.get(f"{VP}/sessions/{sid}", headers=A).json()["actual_minutes"] == 25
    assert requests.post(f"{VP}/sessions/{sid}/filmed", json={"actual_minutes": 25}, headers=A).status_code == 400
    assert requests.post(f"{VP}/sessions/{sid}/handoff", json={"note": "t"}, headers=A).status_code == 200
    assert requests.get(f"{VP}/sessions/{sid}", headers=A).json()["status"] == "raw"
    requests.post(f"{VP}/sessions/{sid}/editing", json={"action": "return", "note": "ناقص"}, headers=A)
    assert requests.get(f"{VP}/sessions/{sid}", headers=A).json()["status"] == "filmed"
    assert requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()["lock"]["editing"] is False
    assert requests.post(f"{VP}/sessions/{sid}/handoff", json={"mode": "cloud", "link": "https://drive.x/y"}, headers=A).status_code == 200
    assert requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()["lock"]["editing"] is True
    assert requests.put(f"{VP}/sessions/{sid}/rec", json={"files": [{"no": 1, "events": []}]}, headers=A).status_code == 400
    h0 = requests.get(f"{VP}/contracts/{cid}", headers=A).json()["progress"]["recorded_hours"]
    assert requests.post(f"{VP}/sessions/{sid}/reshoot", json={"reason": "", "studio_id": s1, "date": d, "start": "08:00"}, headers=A).status_code == 400
    r = requests.post(f"{VP}/sessions/{sid}/reshoot", json={"reason": "مشكلة صوت", "studio_id": s1, "date": d, "start": "08:00"}, headers=A)
    assert r.status_code == 200, r.text
    nid = r.json()["id"]
    n = requests.get(f"{VP}/sessions/{nid}", headers=A).json()
    assert n["status"] == "confirmed" and n["reshoot_of"] == sid and n["lecture_no"] == 1
    assert requests.get(f"{VP}/sessions/{nid}/rec", headers=A).json()["lock"]["recording"] is False
    o = requests.get(f"{VP}/sessions/{sid}", headers=A).json()
    assert o["reshoots"][0]["id"] == nid and o["status"] != "confirmed"
    requests.post(f"{VP}/sessions/{nid}/action", json={"action": "advance", "actual_minutes": 25}, headers=A)
    assert requests.get(f"{VP}/contracts/{cid}", headers=A).json()["progress"]["recorded_hours"] == h0
    assert requests.post(f"{VP}/sessions/{nid}/reshoot", json={"reason": "x", "studio_id": s1, "date": d, "start": "09:00"}, headers=A).status_code == 400
    # الحجز العادي للجزء نفسه ما زال ممنوعاً
    assert requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": 1, "lecture_title": "TEST", "studio_id": s1, "date": d, "start": "10:00", "est_minutes": 30}, headers=A).status_code == 400


def test_plan_with_filmed_sessions(H):
    A, T = H["admin"], H["teacher"]
    s1 = requests.get(f"{VP}/settings", headers=A).json()["studios"][0]["id"]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_PLANFIX", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T)
    d1 = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=930)).isoformat()
    d2 = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=931)).isoformat()
    plan = {"periods": [{"name": "", "date_from": d1, "date_to": d1, "slots": [], "singles": [{"date": d1, "start": "04:00", "minutes": 30, "studio_id": s1}]}]}
    r = requests.put(f"{VP}/contracts/{cid}/plan", json=plan, headers=A)
    assert r.status_code == 200 and r.json()["created"] == 1, r.text
    sid = requests.get(f"{VP}/contracts/{cid}/plan", headers=A).json()["sessions"][0]["id"]
    requests.post(f"{VP}/sessions/{sid}/action", json={"action": "advance", "actual_minutes": 30}, headers=A)
    plan = requests.get(f"{VP}/contracts/{cid}/plan", headers=A).json()["plan"]
    pv = requests.post(f"{VP}/contracts/{cid}/plan/preview", json=plan, headers=A).json()
    assert pv["summary"]["conflicts"] == 0 and pv["items"][0]["done"], pv
    plan["periods"].append({"name": "مفردة", "date_from": d2, "date_to": d2, "slots": [], "singles": [{"date": d2, "start": "04:00", "minutes": 30, "studio_id": s1}]})
    r = requests.put(f"{VP}/contracts/{cid}/plan", json=plan, headers=A)
    assert r.status_code == 200 and r.json()["created"] == 1, r.text
    g = requests.get(f"{VP}/contracts/{cid}/plan", headers=A).json()
    assert len(g["plan"]["periods"]) == 2 and len([s for s in g["sessions"] if s["status"] != "cancelled"]) == 2


def test_teacher_files(H):
    A, T = H["admin"], H["teacher"]
    s1 = requests.get(f"{VP}/settings", headers=A).json()["studios"][0]["id"]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_FILES", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A)
    d = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=940)).isoformat()
    sid = requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": 1, "lecture_title": "TEST", "studio_id": s1, "date": d, "start": "05:00", "est_minutes": 30}, headers=A).json()["id"]
    up = lambda name, data, ct: requests.post(f"{VP}/my/sessions/{sid}/files", files={"file": (name, data, ct)}, headers=T)
    r = up("شرح.pdf", b"%PDF-1.4 test", "application/pdf")
    assert r.status_code == 200 and "path" not in r.json(), r.text
    fid = r.json()["id"]
    assert up("x.exe", b"MZ", "application/octet-stream").status_code == 400
    assert up("big.pdf", b"0" * (10 * 1024 * 1024 + 1), "application/pdf").status_code == 400
    assert up("s.pptx", b"PK..", "application/octet-stream").status_code == 200  # من الامتداد
    for i in range(3):
        up(f"p{i}.png", b"\x89PNG", "image/png")
    assert up("6.pdf", b"%PDF", "application/pdf").status_code == 400  # 5 حد أقصى
    assert requests.post(f"{VP}/my/sessions/{sid}/links", json={"url": "notalink"}, headers=T).status_code == 400
    lk = requests.post(f"{VP}/my/sessions/{sid}/links", json={"url": "https://drive.google.com/x", "title": "مصادر"}, headers=T)
    assert lk.status_code == 200
    g = requests.get(f"{VP}/sessions/{sid}", headers=A).json()
    assert len(g["files"]) == 6 and all("path" not in f for f in g["files"])
    dl = requests.get(f"{VP}/sessions/{sid}/files/{fid}", headers=A)
    assert dl.status_code == 200 and dl.content == b"%PDF-1.4 test"
    tok = T["Authorization"][7:]
    assert requests.get(f"{VP}/sessions/{sid}/files/{fid}", params={"token": tok}).status_code == 200
    _, O = _user(A, [])
    assert requests.get(f"{VP}/sessions/{sid}/files/{fid}", headers=O).status_code == 403
    assert requests.delete(f"{VP}/my/sessions/{sid}/files/{fid}", headers=T).status_code == 200
    requests.put(f"{VP}/sessions/{sid}", json={"materials_delivered": True}, headers=A)
    assert up("late.pdf", b"%PDF", "application/pdf").status_code == 400
    assert requests.delete(f"{VP}/my/sessions/{sid}/files/{lk.json()['id']}", headers=T).status_code == 400
    assert requests.get(f"{VP}/sessions/{sid}/files", headers=T).json()["can_edit"] is False


def test_week_planner(H):
    A, T = H["admin"], H["teacher"]
    s1 = requests.get(f"{VP}/settings", headers=A).json()["studios"][0]["id"]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_WEEK", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T)
    base = datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=950)
    sat = base - timedelta(days=(base.weekday() - 5) % 7)
    tpl = [{"id": "t1", "weekday": 5, "start": "04:00", "minutes": 30, "studio_id": s1}]
    r = requests.put(f"{VP}/contracts/{cid}/plan", json={"periods": [], "template": tpl}, headers=A)
    assert r.status_code == 200 and r.json()["created"] == 0, r.text
    g = requests.get(f"{VP}/contracts/{cid}/plan", headers=A).json()
    assert g["plan"]["template"][0]["start"] == "04:00" and g["contract"]["teacher_id"] == TRID
    per = lambda a, b: {"name": "g", "date_from": a.isoformat(), "date_to": b.isoformat(), "slots": [{**tpl[0], "id": ""}], "singles": [], "skip": []}
    p1 = per(sat, sat + timedelta(days=13))
    r = requests.put(f"{VP}/contracts/{cid}/plan", json={"periods": [p1], "template": tpl}, headers=A)
    assert r.json()["created"] == 2, r.text
    # توليد متداخل لا يكرّر ولا يُعدّ تعارضاً
    plan = requests.get(f"{VP}/contracts/{cid}/plan", headers=A).json()["plan"]
    plan["periods"].append(per(sat + timedelta(days=7), sat + timedelta(days=20)))
    pv = requests.post(f"{VP}/contracts/{cid}/plan/preview", json=plan, headers=A).json()
    assert pv["summary"]["conflicts"] == 0 and pv["summary"]["total"] == 3, pv["summary"]
    assert requests.put(f"{VP}/contracts/{cid}/plan", json=plan, headers=A).json()["created"] == 1
    wk = requests.get(f"{VP}/plan/week", params={"start": sat.isoformat()}, headers=A).json()["items"]
    assert any(x["contract_id"] == cid and x["date"] == sat.isoformat() and x["status"] == "confirmed" for x in wk)
    assert "amount" not in str(wk)
    lec = requests.get(f"{VP}/contracts/{cid}/plan/lectures", params={"start": sat.isoformat()}, headers=A).json()["days"]
    assert len(lec) == 7
    # حذف موعد بالتخطي في كل الفترات
    k = f"{(sat + timedelta(days=7)).isoformat()} 04:00"
    plan = requests.get(f"{VP}/contracts/{cid}/plan", headers=A).json()["plan"]
    for p in plan["periods"]:
        p["skip"].append(k)
    assert requests.put(f"{VP}/contracts/{cid}/plan", json=plan, headers=A).json()["cancelled"] == 1
    wk = requests.get(f"{VP}/plan/week", params={"start": (sat + timedelta(days=7)).isoformat()}, headers=A).json()["items"]
    assert [x["status"] for x in wk if x["contract_id"] == cid] == ["cancelled"]


def test_studio_delete_rename(H):
    A = H["admin"]
    st = requests.get(f"{VP}/settings", headers=A).json()
    blank = {**st, "studios": st["studios"] + [{"name": " ", "location": "", "is_active": True}]}
    assert requests.put(f"{VP}/settings", json=blank, headers=A).status_code == 400
    st2 = requests.put(f"{VP}/settings", json={**st, "studios": st["studios"] + [{"name": "TEST_مؤقت", "location": "", "is_active": True}]}, headers=A).json()
    new = next(x for x in st2["studios"] if x["name"] == "TEST_مؤقت")
    new["name"] = "TEST_مؤقت2"
    st3 = requests.put(f"{VP}/settings", json=st2, headers=A).json()
    assert any(x["name"] == "TEST_مؤقت2" for x in st3["studios"])
    st3["studios"] = [x for x in st3["studios"] if x["id"] != new["id"]]
    assert requests.put(f"{VP}/settings", json=st3, headers=A).status_code == 200  # بلا مواعيد يُحذف
    used = st["studios"][0]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_DELST", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=H["teacher"])
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A)
    d = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=960)).isoformat()
    requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": 1, "lecture_title": "TEST", "studio_id": used["id"], "date": d, "start": "05:00", "est_minutes": 30}, headers=A)
    r = requests.put(f"{VP}/settings", json={**st, "studios": [x for x in st["studios"] if x["id"] != used["id"]]}, headers=A)
    assert r.status_code == 400 and "عليه مواعيد" in r.json()["detail"]


def test_teacher_screen(H):
    A, T = H["admin"], H["teacher"]
    s1 = requests.get(f"{VP}/settings", headers=A).json()["studios"][0]["id"]
    cid = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_SCREEN", "weekly_hours": 2, "start_date": datetime.now().date().isoformat()}, headers=A).json()["id"]
    S["contracts"].append(cid)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=A)
    requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=T)
    requests.post(f"{VP}/contracts/{cid}/status", json={"action": "issue"}, headers=A)
    d = (datetime.now(timezone(timedelta(hours=3))).date() + timedelta(days=970)).isoformat()
    sid = requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": 1, "lecture_title": "TEST", "studio_id": s1, "date": d, "start": "05:00", "est_minutes": 30}, headers=A).json()["id"]
    requests.post(f"{VP}/sessions/{sid}/action", json={"action": "confirm"}, headers=A)
    code = requests.post(f"{VP}/sessions/{sid}/screen", headers=A).json()["code"]
    assert len(code) == 6 and requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()["screen_code"] == code
    assert requests.get(f"{VP}/screen/000000x").status_code == 404
    g = requests.get(f"{VP}/screen/{code}").json()  # بلا تسجيل دخول
    assert g["state"] == "idle" and g["teacher_name"] and "amount" not in str(g)
    assert g["connected"] is False and requests.post(f"{VP}/screen/{code}/cmd", json={"action": "start"}).status_code == 400
    requests.put(f"{VP}/sessions/{sid}/live", json={"state": "idle"}, headers=A)
    assert requests.post(f"{VP}/screen/{code}/cmd", json={"action": "end"}).status_code == 400
    assert requests.post(f"{VP}/screen/{code}/cmd", json={"action": "start"}).status_code == 200
    assert requests.put(f"{VP}/sessions/{sid}/live", json={"state": "idle"}, headers=A).json()["cmd"]["action"] == "start"
    assert requests.put(f"{VP}/sessions/{sid}/live", json={"state": "running", "elapsed": 30, "file_no": 1}, headers=A).json()["cmd"] is None
    g = requests.get(f"{VP}/screen/{code}").json()
    assert g["state"] == "running" and g["elapsed"] >= 30
    assert requests.post(f"{VP}/screen/{code}/cmd", json={"action": "jump"}).status_code == 400
    assert requests.post(f"{VP}/screen/{code}/cmd", json={"action": "pause"}).status_code == 200
    assert requests.post(f"{VP}/screen/{code}/cmd", json={"action": "resume", "by": "remote"}).status_code == 200
    c1 = requests.put(f"{VP}/sessions/{sid}/live", json={"state": "running", "elapsed": 32}, headers=A).json()["cmd"]
    c2 = requests.put(f"{VP}/sessions/{sid}/live", json={"state": "paused", "elapsed": 33}, headers=A).json()["cmd"]
    assert c1["action"] == "pause" and c1["by"] == "teacher" and c1["age_ms"] >= 0 and c2["action"] == "resume" and c2["by"] == "remote"
    assert requests.put(f"{VP}/sessions/{sid}/live", json={"state": "running", "elapsed": 34}, headers=A).json()["cmd"] is None
    ev = {"id": "e1", "type": "cut", "press": 20, "at": 10, "end": 15, "reason": "", "note": "", "by": "teacher"}
    requests.put(f"{VP}/sessions/{sid}/rec", json={"files": [{"no": 1, "events": [ev], "dur": 40}]}, headers=A)
    assert requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()["rec"]["files"][0]["events"][0]["by"] == "teacher"
    _r = requests.post(f"{VP}/screen/{code}/cmd", json={"action": "end"}); assert _r.status_code == 200, _r.text
    assert requests.put(f"{VP}/sessions/{sid}/live", json={"state": "running", "elapsed": 35}, headers=A).json()["cmd"]["action"] == "end"
    requests.post(f"{VP}/sessions/{sid}/rec/end", headers=A)
    assert requests.get(f"{VP}/screen/{code}").json()["state"] == "ended"  # الشاشة تبقى مربوطة
    assert requests.post(f"{VP}/screen/{code}/cmd", json={"action": "pause"}).status_code == 400
    assert requests.post(f"{VP}/sessions/{sid}/screen", headers=A).status_code == 400
    sid2 = requests.post(f"{VP}/sessions", json={"contract_id": cid, "lecture_no": 2, "lecture_title": "TEST2", "studio_id": s1, "date": d, "start": "06:00", "est_minutes": 30}, headers=A).json()["id"]
    requests.post(f"{VP}/sessions/{sid2}/action", json={"action": "confirm"}, headers=A)
    r = requests.post(f"{VP}/sessions/{sid2}/screen", json={"reuse": code}, headers=A).json()
    assert r["code"] == code and r.get("reused")  # نفس الاتصال للجلسة التالية
    g = requests.get(f"{VP}/screen/{code}").json()
    assert g["state"] == "idle" and g["lecture_no"] == 2
    assert requests.get(f"{VP}/sessions/{sid}/rec", headers=A).json()["screen_code"] == ""

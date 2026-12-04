# برنامج التصوير: موافقة المدرس شرط، التوليد من فترات حرة، منع التعارض (أستوديو/محاضرة/تصوير آخر)، الإبقاء/الإلغاء عند التعديل،
# التفاصيل الاختيارية للمدرس حتى تأشير «مكتملة»، قائمة العناوين، «جاهز»، الاعتذار يلغي فوراً، أجندة اليوم
import os
import random
import sys
from datetime import date, datetime, timedelta, timezone

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
from conftest_vp import _db, cleanup_ids  # noqa: E402
from vp_sig import ensure_first_party, sig_payload  # noqa: E402

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
VP = f"{BASE_URL}/api/video-production"
TRID = "698ad3da31ab437a06176e2a"
TZ = timezone(timedelta(hours=3))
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
    cleanup_ids(S["contracts"])


def _contract(H, accept=True):
    r = requests.post(f"{VP}/contracts", json={"teacher_id": TRID, "course_name": "TEST_PLAN فقه", "weekly_hours": 2, "start_date": date.today().isoformat()}, headers=H["admin"])
    cid = r.json()["id"]
    S["contracts"].append(cid)
    if accept:
        requests.post(f"{VP}/contracts/{cid}/status", json={"action": "send"}, headers=H["admin"])
        assert requests.post(f"{VP}/my/contracts/{cid}/accept", json=sig_payload(), headers=H["teacher"]).status_code == 200
    return cid


def _far(days):
    d = datetime.now(TZ).date() + timedelta(days=days)
    return d


def test_plan_full(H):
    st = requests.get(f"{VP}/settings", headers=H["admin"]).json()
    studio = st["studios"][0]["id"]
    draft = _contract(H, accept=False)
    base = _far(random.randint(400, 600))
    a, b = base, base + timedelta(days=20)
    plan = {"periods": [{"name": "TEST", "date_from": a.isoformat(), "date_to": b.isoformat(),
                         "slots": [{"weekday": a.weekday(), "start": "06:10", "minutes": 30, "studio_id": studio}],
                         "singles": [{"date": (a + timedelta(days=1)).isoformat(), "start": "06:50", "minutes": 20, "studio_id": studio}]}]}
    assert requests.put(f"{VP}/contracts/{draft}/plan", json=plan, headers=H["admin"]).status_code == 400  # لم يوافق المدرس
    assert requests.get(f"{VP}/plan/contracts", headers=H["reg"]).status_code == 403
    cid = _contract(H)
    pv = requests.post(f"{VP}/contracts/{cid}/plan/preview", json=plan, headers=H["admin"]).json()
    assert pv["summary"]["total"] == 4 and pv["summary"]["conflicts"] == 0, pv
    r = requests.put(f"{VP}/contracts/{cid}/plan", json=plan, headers=H["admin"])
    assert r.status_code == 200 and r.json()["created"] == 4, r.text
    g = requests.get(f"{VP}/contracts/{cid}/plan", headers=H["admin"]).json()
    ss = [s for s in g["sessions"] if s["status"] == "confirmed"]
    assert sorted(s["lecture_no"] for s in ss) == [1, 2, 3, 4] and all(s["source"] == "plan" for s in ss)
    # عقد آخر لنفس المدرس في نفس الوقت ← تعارض «تصوير آخر للمدرس» أو «الأستوديو محجوز»
    cid2 = _contract(H)
    pv2 = requests.post(f"{VP}/contracts/{cid2}/plan/preview", json=plan, headers=H["admin"]).json()
    assert pv2["summary"]["conflicts"] == 4
    assert requests.put(f"{VP}/contracts/{cid2}/plan", json=plan, headers=H["admin"]).status_code == 400
    # استبعاد موعد ← يُقبل الباقي (يتعارض) — نستبعد الكل
    skip = [o["key"] for o in pv2["items"]]
    ok = requests.put(f"{VP}/contracts/{cid2}/plan", json={"periods": [{**plan["periods"][0], "skip": skip}]}, headers=H["admin"])
    assert ok.status_code == 200 and ok.json()["created"] == 0
    # تعارض مع محاضرة للمدرس (قراءة فقط من lectures)
    db = _db()
    crs = db.courses.find_one({"teacher_id": TRID}) or db.courses.find_one({"teacher_id": {"$in": [str(x["_id"]) for x in db.users.find({"teacher_record_id": TRID}, {"_id": 1})]}})
    if crs:
        lid = db.lectures.insert_one({"course_id": str(crs["_id"]), "date": (a + timedelta(days=2)).isoformat(), "start_time": "07:00", "end_time": "08:00", "status": "scheduled", "TEST_PLAN": True}).inserted_id
        try:
            p3 = {"periods": [{"date_from": a.isoformat(), "date_to": b.isoformat(), "singles": [{"date": (a + timedelta(days=2)).isoformat(), "start": "07:30", "minutes": 20, "studio_id": studio}]}]}
            it = requests.post(f"{VP}/contracts/{cid2}/plan/preview", json=p3, headers=H["admin"]).json()["items"][0]
            assert "محاضرة المدرس" in it["conflict"]
        finally:
            db.lectures.delete_one({"_id": lid})
    # تعديل البرنامج: حذف الموعد المفرد ← يُلغى، والباقي يبقى بتفاصيله
    first = min(ss, key=lambda s: (s["date"], s["start"]))
    assert requests.put(f"{VP}/my/sessions/{first['id']}/details", json={"lecture_title": "TEST_مقدمة", "teacher_notes": "سبورة"}, headers=H["teacher"]).status_code == 200
    plan2 = {"periods": [{**plan["periods"][0], "singles": []}]}
    r = requests.put(f"{VP}/contracts/{cid}/plan", json=plan2, headers=H["admin"]).json()
    assert r["cancelled"] == 1 and r["kept"] == 3 and r["created"] == 0
    s1 = requests.get(f"{VP}/sessions/{first['id']}", headers=H["admin"]).json()
    assert s1["lecture_title"] == "TEST_مقدمة" and s1["status"] == "confirmed"
    # قائمة العناوين تُطبَّق على غير المكتوب يدوياً
    r = requests.put(f"{VP}/my/contracts/{cid}/lecture-titles", json={"titles": ["ع1", "ع2", "ع3", "ع4"]}, headers=H["teacher"]).json()
    assert r["count"] == 4
    g = requests.get(f"{VP}/contracts/{cid}/plan", headers=H["admin"]).json()
    live = {s["lecture_no"]: s["lecture_title"] for s in g["sessions"] if s["status"] == "confirmed"}
    assert live[first["lecture_no"]] == "TEST_مقدمة" and any(t.startswith("ع") for t in live.values())
    # جاهز (اختياري) + أجندة اليوم
    assert requests.post(f"{VP}/my/sessions/{first['id']}/ready", headers=H["teacher"]).json()["teacher_ready"] is True
    ag = requests.get(f"{VP}/my/agenda", params={"date": first["date"]}, headers=H["teacher"]).json()
    assert any(x["id"] == first["id"] and x["kind"] == "video_filming" and x["teacher_ready"] for x in ag["items"])
    dd = requests.get(f"{VP}/my/agenda/days", params={"from": first["date"], "to": first["date"]}, headers=H["teacher"]).json()["days"]
    assert dd[first["date"]]["count"] >= 1 and dd[first["date"]]["times"]

    # تأشير الأستوديو «مكتملة» يقفل تعديل المدرس
    assert requests.put(f"{VP}/sessions/{first['id']}/details", json={"done": True}, headers=H["admin"]).status_code == 200
    assert requests.put(f"{VP}/my/sessions/{first['id']}/details", json={"lecture_title": "x"}, headers=H["teacher"]).status_code == 400
    # رقم محاضرة مكرر مرفوض
    other = [s for s in g["sessions"] if s["status"] == "confirmed" and s["id"] != first["id"]][0]
    assert requests.put(f"{VP}/my/sessions/{other['id']}/details", json={"lecture_no": first["lecture_no"]}, headers=H["teacher"]).status_code == 400
    # الاعتذار يلغي فوراً
    assert requests.post(f"{VP}/my/sessions/{other['id']}/cancel", json={"note": ""}, headers=H["teacher"]).status_code == 200
    assert requests.get(f"{VP}/sessions/{other['id']}", headers=H["admin"]).json()["status"] == "cancelled"

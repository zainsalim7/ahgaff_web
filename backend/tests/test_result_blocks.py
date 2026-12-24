# Result blocks: feed sync with arrears months (replace, guards, pause), threshold decision, manual block/lift/auto (bulk), filters, key rotation
import os
import sys

import pytest
import requests
from pymongo import MongoClient


def _env(path, key):
    for line in open(path):
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"')


API = (os.environ.get("REACT_APP_BACKEND_URL") or _env("/app/frontend/.env", "REACT_APP_BACKEND_URL")).rstrip("/") + "/api"
mdb = MongoClient(_env("/app/backend/.env", "MONGO_URL"))[_env("/app/backend/.env", "DB_NAME")]
MONGO, DBN = _env("/app/backend/.env", "MONGO_URL"), _env("/app/backend/.env", "DB_NAME")
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, "/app/backend/backend")
import asyncio  # noqa: E402
from unittest import mock  # noqa: E402

from fastapi import HTTPException  # noqa: E402
from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
from routes import deps, result_blocks as RB  # noqa: E402
REG, REG2 = "1001", "234"
MSG = "نتيجتك محجوبة لوجود متأخرات تغذية (3 أشهر فأكثر) — يرجى مراجعة إدارة شؤون الوافدين"
MAN = "نتيجتك محجوبة — يرجى مراجعة الإدارة"
BASE = {"enabled": True, "months": 3, "message": MSG.replace("3", "{n}"), "manual_message": MAN}


def login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def env():
    saved = mdb.result_block_settings.find_one({"_id": "feeding_arrears"})
    keep = list(mdb.result_blocks.find({}))
    sids = [str(mdb.students.find_one({"student_id": r})["_id"]) for r in (REG, REG2)]
    mdb.result_block_settings.delete_one({"_id": "feeding_arrears"})
    mdb.result_blocks.delete_many({})
    mdb.result_entries.insert_one({"reg_no": REG, "level": 97, "semester": 1, "academic_year": "TEST_RB", "result": "ناجح"})
    mdb.student_grades.insert_one({"student_db_id": sids[0], "reg_no": REG, "level": 97, "semester_no": 1, "academic_year": "TEST_RB", "grades": []})
    yield {"admin": login("admin", "admin123"), "stu": login(REG, "test1234"), "sid": sids[0], "sid2": sids[1]}
    mdb.result_entries.delete_many({"academic_year": "TEST_RB"})
    mdb.student_grades.delete_many({"academic_year": "TEST_RB"})
    mdb.result_blocks.delete_many({})
    if keep:
        mdb.result_blocks.insert_many(keep)
    mdb.result_block_syncs.delete_many({"by_name": "TEST_SYNC"})
    mdb.result_block_settings.delete_one({"_id": "feeding_arrears"})
    if saved:
        mdb.result_block_settings.insert_one(saved)


def sync(env, students, reason="feeding_arrears"):
    """يشغّل زر المزامنة داخل العملية مع رد وافدين مُحاكى"""
    async def go():
        deps.set_database(AsyncIOMotorClient(MONGO)[DBN])

        async def fake():
            if students == "DOWN":
                raise HTTPException(status_code=400, detail="down")
            return {"reason": reason, "generated_at": "2026-12-15T17:14:06+00:00", "students": students}
        with mock.patch.object(RB, "_fetch_feed", fake), mock.patch.object(RB, "log_activity", mock.AsyncMock()):
            return await RB.sync_now({"id": "t", "role": "admin", "full_name": "TEST_SYNC"})
    return asyncio.run(go())


def bad(env, students):
    with pytest.raises(HTTPException) as e:
        sync(env, students)
    return e.value.status_code


def feed(*pairs):
    return [{"student_id": r, "arrears_months": m} for r, m in pairs]


def me(env):
    return (requests.get(f"{API}/students/me/results", headers=env["stu"], timeout=30).json(),
            requests.get(f"{API}/students/me/grades", headers=env["stu"], timeout=30).json())


def act(env, action, ids, h=None):
    return requests.post(f"{API}/results/blocks/action", headers=h or env["admin"], json={"action": action, "student_db_ids": ids}, timeout=30)


def lst(env, **params):
    r = requests.get(f"{API}/results/blocks", headers=env["admin"], params=params, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


def item(env, sid=None, **params):
    return next((i for i in lst(env, limit=500, **params)["items"] if i["student_db_id"] == (sid or env["sid"])), None)


def test_sync_needs_permission(env):
    assert requests.post(f"{API}/results/blocks/sync", headers=env["stu"], timeout=30).status_code == 403
    assert requests.post(f"{API}/internal/result-blocks/sync", json={}, timeout=30).status_code in (404, 405)
    assert isinstance(lst(env)["key_configured"], bool)


def test_threshold_decides(env):
    assert not me(env)[0].get("paused")
    r = sync(env, feed((REG, 2), (REG2, 0), ("TEST_NO_SUCH", 9)))
    assert {k: r[k] for k in ("matched", "over_limit", "unmatched")} == {"matched": 2, "over_limit": 0, "unmatched": ["TEST_NO_SUCH"]}
    assert not me(env)[0].get("paused") and item(env)["state"] == "clear" and item(env)["arrears_months"] == 2
    sync(env, feed((REG, 3), (REG2, 0)))
    a, b = me(env)
    assert a == {"levels": [], "paused": True, "message": MSG} and b == {"semesters": [], "paused": True, "message": MSG}
    assert item(env)["state"] == "arrears" and item(env)["blocked"] is True
    requests.put(f"{API}/results/blocks/settings", headers=env["admin"], json={**BASE, "months": 4}, timeout=30)
    assert not me(env)[0].get("paused")
    requests.put(f"{API}/results/blocks/settings", headers=env["admin"], json=BASE, timeout=30)
    assert me(env)[0].get("paused") is True


def test_guards_change_nothing(env):
    for students in ([], feed(("TEST_NO_SUCH", 3)), [{"student_id": REG}], [{"student_id": REG, "arrears_months": -1}], "DOWN"):
        assert bad(env, students) == 400
    assert me(env)[0].get("paused") is True and item(env)["arrears_months"] == 3


def test_lift_survives_sync_then_auto(env):
    r = act(env, "lift", [env["sid"]])
    assert r.status_code == 200 and r.json()["done"] == 1
    assert not me(env)[0].get("paused")
    sync(env, feed((REG, 6), (REG2, 0)))
    assert not me(env)[0].get("paused") and item(env)["lifted"] is True and item(env, state="lifted")
    act(env, "auto", [env["sid"]])
    assert me(env)[0].get("paused") is True and item(env)["arrears_months"] == 6


def test_manual_block_no_duplicate_and_bulk(env):
    r = act(env, "block", [env["sid"], env["sid2"]])
    assert r.status_code == 200 and r.json()["done"] == 2 and r.json()["already_from_feed"] == 1 and "مطلوب من الإدارة" in r.json()["message"]
    assert mdb.result_blocks.count_documents({"student_db_id": env["sid"]}) == 1
    it = item(env)
    assert it["manual"] and it["in_feed"] and it["state"] == "manual" and me(env)[0]["message"] == MAN
    assert item(env, env["sid2"], source="manual")["blocked"] is True
    r = act(env, "lift", [env["sid"], env["sid2"]])
    assert r.json()["done"] == 2 and not me(env)[0].get("paused")
    mdb.result_blocks.update_one({"student_db_id": env["sid2"]}, {"$set": {"in_feed": False}})
    act(env, "block", [env["sid2"]])
    act(env, "lift", [env["sid2"]])
    assert item(env, env["sid2"]) is None  # من الموقع فقط: يخرج من القائمة بعد الرفع
    mdb.result_blocks.update_one({"student_db_id": env["sid2"]}, {"$set": {"in_feed": True}})
    act(env, "auto", [env["sid"], env["sid2"]])
    assert item(env, env["sid2"])["state"] == "clear" and me(env)[0].get("paused") is True
    assert act(env, "block", [env["sid"]], env["stu"]).status_code == 403 and act(env, "x", [env["sid"]]).status_code == 400 and act(env, "block", []).status_code == 400


def test_filters_and_search(env):
    assert item(env, state="blocked") and item(env, months_min=6) and not item(env, months_min=7) and item(env, source="feed") and not item(env, source="manual")
    st = item(env)["status"]
    assert item(env, status=st) and not item(env, status="__none__") and item(env, q=REG) and st in lst(env)["statuses"]
    r = requests.get(f"{API}/results/blocks/search", headers=env["admin"], params={"q": REG}, timeout=30).json()
    assert any(i["student_db_id"] == env["sid"] and i["blocked"] for i in r["items"])
    assert requests.get(f"{API}/results/blocks/search", headers=env["stu"], params={"q": REG}, timeout=30).status_code == 403


def test_notify_selected(env):
    uid = str(mdb.students.find_one({"student_id": REG})["user_id"])
    n0 = mdb.notifications.count_documents({"user_id": uid, "title": "تنبيه: حجب النتيجة"})
    N = lambda ids, h=None: requests.post(f"{API}/results/blocks/notify", headers=h or env["admin"], json={"student_db_ids": ids}, timeout=30)
    assert N([env["sid"]], env["stu"]).status_code == 403 and N([]).status_code == 400
    r = N([env["sid"]])
    assert r.status_code == 200 and r.json()["sent"] == 1, r.text
    assert mdb.notifications.count_documents({"user_id": uid, "title": "تنبيه: حجب النتيجة"}) == n0 + 1
    assert item(env)["notified_at"] and item(env)["notified_count"] == 1
    act(env, "block", [env["sid"]])
    assert N([env["sid"]]).status_code == 400  # محجوب من الإدارة: لا يُشعر
    act(env, "auto", [env["sid"]])
    mdb.notifications.delete_many({"user_id": uid, "title": "تنبيه: حجب النتيجة"})


def test_graduate_not_blocked_by_arrears(env):
    from bson import ObjectId
    oid = ObjectId(env["sid"])
    old = mdb.students.find_one({"_id": oid}).get("status")
    assert me(env)[0].get("paused") is True
    mdb.students.update_one({"_id": oid}, {"$set": {"status": "graduated"}})
    try:
        assert not me(env)[0].get("paused") and item(env)["state"] == "exempt" and item(env)["blocked"] is False
        act(env, "block", [env["sid"]])
        assert me(env)[0].get("paused") is True  # حجب الإدارة اليدوي يسري على الخريج
        act(env, "auto", [env["sid"]])
    finally:
        mdb.students.update_one({"_id": oid}, {"$set": {"status": old}} if old else {"$unset": {"status": ""}})
    assert me(env)[0].get("paused") is True


def test_disable(env):
    requests.put(f"{API}/results/blocks/settings", headers=env["admin"], json={**BASE, "enabled": False}, timeout=30)
    assert not me(env)[0].get("paused") and lst(env)["counts"]["blocked"] == 0
    requests.put(f"{API}/results/blocks/settings", headers=env["admin"], json=BASE, timeout=30)
    assert requests.put(f"{API}/results/blocks/settings", headers=env["stu"], json=BASE, timeout=30).status_code == 403


def test_feed_off_keeps_manual(env):
    put = lambda **k: requests.put(f"{API}/results/blocks/settings", headers=env["admin"], json={**BASE, **k}, timeout=30)
    assert me(env)[0].get("paused") is True and item(env)["state"] == "arrears"
    r = put(feed_enabled=False)
    assert r.status_code == 200 and "حجب الوافدين مرفوع" in r.json()["message"]
    d = lst(env)
    assert d["feed_enabled"] is False and d["stale"] is False
    assert not me(env)[0].get("paused") and item(env)["state"] == "arrears_off" and item(env)["blocked"] is False
    assert put().json()["feed_enabled"] is False  # الحفظ بلا الحقل لا يعيد تفعيله
    act(env, "block", [env["sid"]])
    assert me(env)[0].get("paused") is True and me(env)[0]["message"] == MAN and item(env)["state"] == "manual"
    assert put(manual_enabled=False).json()["manual_enabled"] is False
    assert not me(env)[0].get("paused") and item(env)["state"] == "manual_off" and item(env)["blocked"] is False
    assert put(feed_enabled=True).json()["manual_enabled"] is False
    assert me(env)[0].get("paused") is True and me(env)[0]["message"] == MSG and item(env)["state"] == "arrears"  # رُفع حجب الإدارة فعاد لحكم المتأخرات
    assert put(manual_enabled=True, feed_enabled=False).status_code == 200 and me(env)[0].get("paused") is True
    act(env, "auto", [env["sid"]])
    assert not me(env)[0].get("paused")
    assert put(feed_enabled=True).json()["feed_enabled"] is True
    assert me(env)[0].get("paused") is True and item(env)["state"] == "arrears"


def test_replace_and_stale(env):
    r = sync(env, feed((REG2, 1)))
    assert r["removed"] == 1 and not me(env)[0].get("paused") and item(env) is None and item(env, env["sid2"])["arrears_months"] == 1
    from datetime import datetime, timedelta, timezone
    mdb.result_block_settings.update_one({"_id": "feeding_arrears"}, {"$set": {"last_sync.at": datetime.now(timezone.utc) - timedelta(hours=40)}})
    assert lst(env)["stale"] is True
    sync(env, feed((REG2, 1)))
    assert lst(env)["stale"] is False


def test_key_admin_only_and_hidden(env):
    assert requests.put(f"{API}/results/blocks/key", headers=env["stu"], json={"key": "TEST_KEY_12345"}, timeout=30).status_code == 403
    assert requests.put(f"{API}/results/blocks/key", headers=env["admin"], json={"key": "a b"}, timeout=30).status_code == 400
    assert requests.put(f"{API}/results/blocks/key", headers=env["admin"], json={"key": "TEST_KEY_12345"}, timeout=30).status_code == 200
    r = requests.get(f"{API}/results/blocks", headers=env["admin"], timeout=30)
    assert r.json()["key_configured"] is True and r.json()["key_set_at"] and r.json()["can_key"] is True and "TEST_KEY_12345" not in r.text
    assert mdb.result_block_settings.find_one({"_id": "feeding_arrears"})["feed_key"] == "TEST_KEY_12345"
    U = "https://example.invalid/api/internal/feeding-arrears"
    assert requests.put(f"{API}/results/blocks/key", headers=env["admin"], json={"url": "http://x"}, timeout=30).status_code == 400
    assert requests.put(f"{API}/results/blocks/key", headers=env["stu"], json={"url": U}, timeout=30).status_code == 403
    assert requests.put(f"{API}/results/blocks/key", headers=env["admin"], json={"url": U}, timeout=30).status_code == 200
    assert lst(env)["feed_url"] == U and mdb.result_block_settings.find_one({"_id": "feeding_arrears"})["feed_key"] == "TEST_KEY_12345"
    r = requests.post(f"{API}/results/blocks/sync", headers=env["admin"], timeout=60)
    assert r.status_code == 400 and "تعذر الاتصال" in r.json()["detail"]


def test_scope_filters_and_pick_all(env):
    sync(env, feed((REG, 5), (REG2, 1)))
    it = item(env)
    o = lst(env)["options"]
    assert it["department_id"] in [x["id"] for x in o["departments"]] and it["faculty_id"] in [x["id"] for x in o["faculties"]]
    assert item(env, department_id=it["department_id"]) and item(env, faculty_id=it["faculty_id"]) and not item(env, department_id="x") and not item(env, level="__")
    if it["level"] not in (None, ""):
        assert item(env, level=str(it["level"]))
    r = requests.get(f"{API}/results/blocks", headers=env["admin"], params={"ids_only": "true", "limit": 1}, timeout=30).json()
    assert r["total"] == len(r["ids"]) >= 2 and env["sid"] in r["ids"]
    assert requests.get(f"{API}/results/blocks", headers=env["admin"], params={"ids_only": "true", "months_min": 5}, timeout=30).json()["ids"] == [env["sid"]]


def test_no_banner_without_published_result(env):
    """المحجوب الذي لا نتيجة منشورة له لا تظهر له رسالة الحجب — تظهر عند النشر"""
    sync(env, feed((REG, 9)))
    assert me(env)[0].get("paused") is True
    e, g = mdb.result_entries.find_one({"academic_year": "TEST_RB"}), mdb.student_grades.find_one({"academic_year": "TEST_RB"})
    mdb.result_entries.delete_many({"academic_year": "TEST_RB"})
    mdb.student_grades.delete_many({"academic_year": "TEST_RB"})
    try:
        a, b = me(env)
        has = mdb.result_entries.count_documents({"reg_no": REG, "hidden": {"$ne": True}}) > 0  # نتائج أخرى منشورة لطالب الاختبار
        assert not b.get("paused") and "message" not in b and (has or not a.get("paused"))
    finally:
        mdb.result_entries.insert_one(e)
        mdb.student_grades.insert_one(g)

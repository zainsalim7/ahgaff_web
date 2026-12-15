# Result blocks (feeding arrears): internal sync (replace list, empty guard, unmatched), student endpoints paused, toggle, manual exemption
import asyncio
import os
import sys

import pytest
import requests
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient


def _env(path, key):
    for line in open(path):
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"')


API = (os.environ.get("REACT_APP_BACKEND_URL") or _env("/app/frontend/.env", "REACT_APP_BACKEND_URL")).rstrip("/") + "/api"
MONGO, DBN = _env("/app/backend/.env", "MONGO_URL"), _env("/app/backend/.env", "DB_NAME")
mdb = MongoClient(MONGO)[DBN]
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, "/app/backend/backend")
from fastapi import HTTPException  # noqa: E402
from routes import deps, result_blocks as RB  # noqa: E402

REG, REG2 = "1001", "234"
MSG = "نتيجتك محجوبة لوجود متأخرات تغذية تزيد عن 3 أشهر — يرجى مراجعة إدارة شؤون الوافدين"


def login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def sync(body):
    async def go():
        deps.set_database(AsyncIOMotorClient(MONGO)[DBN])
        return await RB.internal_sync(body)
    return asyncio.run(go())


@pytest.fixture(scope="module")
def env():
    saved = mdb.result_block_settings.find_one({"_id": "feeding_arrears"})
    sids = [str(mdb.students.find_one({"student_id": r})["_id"]) for r in (REG, REG2)]
    yield {"admin": login("admin", "admin123"), "stu": login(REG, "test1234"), "sid": sids[0]}
    mdb.result_blocks.delete_many({"student_db_id": {"$in": sids}})
    mdb.result_block_exempt.delete_many({"_id": {"$in": sids}})
    mdb.result_block_syncs.delete_many({"unmatched": "TEST_NO_SUCH"})
    mdb.result_block_settings.delete_one({"_id": "feeding_arrears"})
    if saved:
        mdb.result_block_settings.insert_one(saved)


def me(env):
    a = requests.get(f"{API}/students/me/results", headers=env["stu"], timeout=30).json()
    b = requests.get(f"{API}/students/me/grades", headers=env["stu"], timeout=30).json()
    return a, b


def test_internal_requires_secret():
    r = requests.post(f"{API}/internal/result-blocks/sync", json={"reason": "feeding_arrears", "student_ids": [REG]}, headers={"Authorization": "Bearer wrong"}, timeout=30)
    assert r.status_code in (401, 503)
    assert requests.post(f"{API}/internal/result-blocks/sync", json={}, timeout=30).status_code in (401, 503)


def test_sync_blocks_student(env):
    a, b = me(env)
    assert not a.get("paused") and not b.get("paused")
    out = sync({"reason": "feeding_arrears", "student_ids": [REG, REG2, "TEST_NO_SUCH", REG]})
    assert out["blocked"] == 2 and out["unmatched"] == ["TEST_NO_SUCH"] and out["months"] == 3
    a, b = me(env)
    assert a == {"levels": [], "paused": True, "message": MSG} and b == {"semesters": [], "paused": True, "message": MSG}


def test_guards(env):
    for body in ({"reason": "feeding_arrears", "student_ids": []}, {"reason": "feeding_arrears", "student_ids": ["TEST_NO_SUCH"]},
                 {"reason": "x", "student_ids": [REG]}, {"reason": "feeding_arrears"}):
        with pytest.raises(HTTPException) as e:
            sync(body)
        assert e.value.status_code == 400
    assert me(env)[0].get("paused") is True


def test_admin_list_and_toggle(env):
    d = requests.get(f"{API}/results/blocks", headers=env["admin"], timeout=30).json()
    it = next(i for i in d["items"] if i["student_db_id"] == env["sid"])
    assert it["in_list"] and not it["exempt"] and d["blocked_now"] >= 2 and d["last_sync"]["unmatched"] == ["TEST_NO_SUCH"] and d["stale"] is False
    r = requests.put(f"{API}/results/blocks/settings", headers=env["admin"], json={"enabled": False, "months": 3, "message": d["message"]}, timeout=30)
    assert r.status_code == 200, r.text
    assert not me(env)[0].get("paused")
    r = requests.put(f"{API}/results/blocks/settings", headers=env["admin"], json={"enabled": True, "months": 4, "message": "محجوب {n}"}, timeout=30)
    assert r.status_code == 200
    assert me(env)[1]["message"] == "محجوب 4"
    assert requests.get(f"{API}/results/blocks", headers=env["stu"], timeout=30).status_code == 403
    assert requests.put(f"{API}/results/blocks/settings", headers=env["stu"], json={}, timeout=30).status_code == 403


def test_exempt_survives_sync(env):
    assert requests.post(f"{API}/results/blocks/exempt", headers=env["admin"], json={"student_db_id": env["sid"], "exempt": True}, timeout=30).status_code == 400
    r = requests.post(f"{API}/results/blocks/exempt", headers=env["admin"], json={"student_db_id": env["sid"], "exempt": True, "note": "TEST"}, timeout=30)
    assert r.status_code == 200, r.text
    assert not me(env)[0].get("paused")
    sync({"reason": "feeding_arrears", "student_ids": [REG, REG2]})
    assert not me(env)[0].get("paused")
    requests.post(f"{API}/results/blocks/exempt", headers=env["admin"], json={"student_db_id": env["sid"], "exempt": False}, timeout=30)
    assert me(env)[0].get("paused") is True


def test_replace_lifts_and_stale(env):
    sync({"reason": "feeding_arrears", "student_ids": [REG2]})
    assert not me(env)[0].get("paused") and not me(env)[1].get("paused")
    from datetime import datetime, timedelta, timezone
    mdb.result_block_settings.update_one({"_id": "feeding_arrears"}, {"$set": {"last_sync.at": datetime.now(timezone.utc) - timedelta(hours=40)}})
    assert requests.get(f"{API}/results/blocks", headers=env["admin"], timeout=30).json()["stale"] is True
    out = sync({"reason": "feeding_arrears", "student_ids": [], "confirm_empty": True})
    assert out["blocked"] == 0
    d = requests.get(f"{API}/results/blocks", headers=env["admin"], timeout=30).json()
    assert d["stale"] is False and not any(i["in_list"] for i in d["items"])

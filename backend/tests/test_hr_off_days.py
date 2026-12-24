"""أيام الراحة الأسبوعية (OFF) للموظف: لا بصمة ولا غياب تلقائي ولا يُستحق عليه اليوم"""
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
import requests
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
TAG = "OFFDAY-TEST"
AR = {0: "الاثنين", 1: "الثلاثاء", 2: "الأربعاء", 3: "الخميس", 4: "الجمعة", 5: "السبت", 6: "الأحد"}
NOW = datetime.now(timezone(timedelta(hours=3)))
TODAY, DAY = NOW.strftime("%Y-%m-%d"), AR[NOW.weekday()]


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}).json()
    return {"Authorization": "Bearer " + r["access_token"]}, r["user"]


def _clean():
    ids = [str(e["_id"]) for e in db.employees.find({"employee_no": {"$regex": TAG}})]
    db.hr_attendance.delete_many({"employee_id": {"$in": ids}})
    db.employees.delete_many({"employee_no": {"$regex": TAG}})


@pytest.fixture(scope="module")
def ctx():
    _clean()
    admin, _ = _login("admin", "admin123")
    me, user = _login("Saeed", "test1234")
    s = requests.get(f"{API}/hr/work-settings", headers=admin).json()
    if DAY not in s["work_days"] or any(h.get("date") == TODAY for h in s.get("holidays", [])):
        pytest.skip("اليوم ليس يوم عمل")
    eid = str(db.employees.insert_one({"employee_no": f"{TAG}-1", "full_name": f"{TAG} موظف", "category": "admin", "status": "active", "user_id": user["id"], "hire_date": "2020-01-01"}).inserted_id)
    yield {"admin": admin, "me": me, "eid": eid, "work_days": s["work_days"]}
    _clean()


def test_off_day_flow(ctx):
    put = lambda h, ids, days: requests.put(f"{API}/hr/work-settings/off-days", headers=h, json={"employee_ids": ids, "off_days": days})
    my = lambda: requests.get(f"{API}/hr/attendance/my", headers=ctx["me"]).json()
    row = lambda: next(r for r in requests.get(f"{API}/hr/attendance/daily", headers=ctx["admin"], params={"date": TODAY}).json()["rows"] if r["employee_id"] == ctx["eid"])
    month = lambda: next(i for i in requests.get(f"{API}/hr/attendance/monthly", headers=ctx["admin"], params={"month": TODAY[:7]}).json()["items"] if i["employee_id"] == ctx["eid"])
    assert my()["is_work_day"] is True and row()["status"] is None
    due0 = month()["due_days"]
    assert put(ctx["me"], [ctx["eid"]], [DAY]).status_code == 403
    assert put(ctx["admin"], [ctx["eid"]], ["يوم"]).status_code == 400
    assert put(ctx["admin"], [ctx["eid"]], ctx["work_days"]).status_code == 400
    r = put(ctx["admin"], [ctx["eid"]], [DAY])
    assert r.status_code == 200, r.text
    assert any(x["employee_id"] == ctx["eid"] and x["off_days"] == [DAY] for x in r.json()["settings"]["off_days"])
    d = my()
    assert d["off_day"] is True and d["is_work_day"] is False and d["can_check_in"] is False and "OFF" in d["holiday"]
    c = requests.post(f"{API}/hr/attendance/check-in", headers=ctx["me"], json={})
    assert c.status_code == 400 and "راحتك" in c.json()["detail"], c.text
    x = row()
    assert x["status"] == "holiday" and x.get("off_day") is True and "OFF" in x["note"]
    m = month()
    assert m["off_count"] >= 1 and m["due_days"] == due0 - m["off_count"] and m["counts"]["unmarked"] <= due0 - m["off_count"]
    # الغياب التلقائي لا يطاله
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
    from motor.motor_asyncio import AsyncIOMotorClient
    from routes.hr_attendance import auto_absent_tick

    async def tick():
        await auto_absent_tick(AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]])
    asyncio.run(tick())
    assert db.hr_attendance.count_documents({"employee_id": ctx["eid"], "date": TODAY}) == 0
    assert put(ctx["admin"], [ctx["eid"]], []).status_code == 200
    assert my()["is_work_day"] is True and row()["status"] is None and month()["due_days"] == due0

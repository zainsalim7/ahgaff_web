# فحص سلامة بيانات المستوى (rc/level-check) وأدوات المساعد التشخيصية
import asyncio
import os
import sys
from datetime import datetime, timezone

import requests
from bson import ObjectId

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD

db, API = SD.db, SD.API


def _seed():
    sem, now = str(ObjectId()), datetime.now(timezone.utc)
    D = str(db.departments.insert_one({"name": "TEST_CHK_DEP", "code": "TCK", "faculty_id": SD.FAC, "created_at": now}).inserted_id)
    O = str(db.departments.insert_one({"name": "TEST_CHK_OTHER", "code": "TCO", "faculty_id": SD.FAC, "created_at": now}).inserted_id)
    mk = lambda n, d, lv, status="active": str(db.students.insert_one({"full_name": f"TEST_CHK_{n}", "student_id": f"TCK{n}", "level": lv, "department_id": d, "status": status, "section": "ب"}).inserted_id)  # noqa: E731
    st = {"A": mk("A", D, 1), "B": mk("B", D, 1), "R": mk("R", D, 1, "repeat"), "G": mk("G", O, 1)}
    crs = lambda n, sec, ch: str(db.courses.insert_one({"name": n, "code": n[-3:], "level": 1, "department_id": D, "faculty_id": SD.FAC, "semester_id": sem, "section": sec, **({"credit_hours": ch} if ch is not None else {})}).inserted_id)  # noqa: E731
    c = {"a": crs("TEST_CHK_ADMIN", "أ", 3), "b": crs("TEST_CHK_ADMIN", "ب", 4), "n": crs("TEST_CHK_NOCR", "", None)}
    db.enrollments.insert_many([{"course_id": c["a"], "student_id": st[k]} for k in ("A", "B", "R", "G")] + [{"course_id": c["b"], "student_id": st["B"]}, {"course_id": c["n"], "student_id": st["A"]}])
    db.rc_marks.insert_many([{"course_id": c["b"], "student_db_id": st["B"], "coursework": 30}, {"course_id": c["a"], "student_db_id": st["A"], "coursework": 0}])
    return {"sem": sem, "D": D, "O": O, "st": st, "c": c}


def _clean(s):
    ids = list(s["c"].values())
    db.rc_marks.delete_many({"course_id": {"$in": ids}})
    db.enrollments.delete_many({"course_id": {"$in": ids}})
    db.courses.delete_many({"_id": {"$in": [ObjectId(x) for x in ids]}})
    db.students.delete_many({"_id": {"$in": [ObjectId(x) for x in s["st"].values()]}})
    db.departments.delete_many({"_id": {"$in": [ObjectId(s["D"]), ObjectId(s["O"])]}})


def test_level_check_and_tools():
    s = _seed()
    try:
        h = SD.login()
        r = requests.get(f"{API}/rc/level-check", params={"department_id": s["D"], "level": 1, "semester_id": s["sem"]}, headers=h, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        f = {x["code"]: x for x in d["findings"]}
        assert {"double_enrol", "credits_mismatch", "credits_missing", "cw_zero", "repeaters", "guests"} <= set(f), list(f)
        assert "double_marks" not in f and f["double_enrol"]["count"] == 1 and "TEST_CHK_B" in f["double_enrol"]["items"][0]
        assert "TEST_CHK_R" in f["repeaters"]["items"][0] and f["repeaters"]["severity"] == "info" and "TEST_CHK_NOCR" in f["credits_missing"]["items"][0]
        g = requests.get(f"{API}/rc/entry-sheet", params={"department_id": s["D"], "level": 1, "semester_id": s["sem"]}, headers=h, timeout=60).json()
        rr = [x for x in g["rows"] if "TEST_CHK_R" in x["name"]]
        assert rr and rr[0]["repeat"] is True and sum(1 for x in g["rows"] if x.get("repeat")) == 1  # المعيد يدخل الكشف بإشارته
        ls = requests.get(f"{API}/rc/level-sheet", params={"department_id": s["D"], "level": 1, "semester_id": s["sem"], "round": "first"}, headers=h, timeout=60).json()
        assert all(x.get("repeat") is True for x in ls["rows"] if "TEST_CHK_R" in x["name"])
        assert d["summary"]["high"] == 2 and d["findings"][0]["severity"] == "high" and all(x["why"] and x["fix"] for x in d["findings"])
        # درجة في الشعبتين ← تعارض
        db.rc_marks.insert_one({"course_id": s["c"]["a"], "student_db_id": s["st"]["B"], "coursework": 10})
        d = requests.get(f"{API}/rc/level-check", params={"department_id": s["D"], "level": 1, "semester_id": s["sem"]}, headers=h, timeout=60).json()
        assert "double_marks" in {x["code"] for x in d["findings"]}

        # أدوات المساعد
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
        from motor.motor_asyncio import AsyncIOMotorClient
        from routes import assistant_tools as AT

        async def run():
            adb = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
            import routes.deps as deps
            deps.set_db(adb) if hasattr(deps, "set_db") else None
            admin = {"id": "x", "role": "admin", "permissions": [], "username": "admin"}
            a = await AT.rc_level_check(adb, admin, department="TEST_CHK_DEP", level=1, semester_id=s["sem"])
            assert "credits_mismatch" in {x["code"] for x in a["findings"]}
            names = [t["function"]["name"] for t in AT.tools_for(admin)]
            assert "rc_level_check" in names and "rc_student_why" in names
            assert "rc_level_check" not in [t["function"]["name"] for t in AT.tools_for({"id": "y", "role": "employee", "permissions": []})]
        asyncio.run(run())

        q = requests.get(f"{API}/rc/student-lookup", params={"student_db_id": s["st"]["A"], "semester_id": s["sem"]}, headers=h, timeout=60).json()
        row = next(x for x in q["rows"] if x["name"] == "TEST_CHK_ADMIN")
        assert row["eligible"] is False and row["reasons"] and row["rule"]["coursework_max"] == 40
    finally:
        _clean(s)

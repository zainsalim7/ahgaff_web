"""تعديل اسم/رمز مقرر الخطة من الصفحة يسري إلى المقررات المولَّدة في الفصول غير المغلقة فقط"""
import os

import pytest
import requests
from bson import ObjectId
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
TAG = "CCRN-TEST"


def _clean():
    db.curriculum_courses.delete_many({"code": {"$regex": TAG}})
    db.courses.delete_many({"teacher_note": TAG})
    db.semesters.delete_many({"name": {"$regex": TAG}})
    db.rc_settings_scoped.delete_many({"department_id": TAG})


@pytest.fixture(scope="module")
def ctx():
    _clean()
    h = {"Authorization": "Bearer " + requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()["access_token"]}
    op = str(db.semesters.insert_one({"name": f"{TAG} open", "status": "active"}).inserted_id)
    cl = str(db.semesters.insert_one({"name": f"{TAG} closed", "status": "closed"}).inserted_id)
    mk = lambda code, name: str(db.curriculum_courses.insert_one({"code": code, "name": name, "department_id": TAG, "level": 2, "term": 1, "credit_hours": 3, "sections_count": 2, "is_active": True}).inserted_id)
    a, b = mk(f"{TAG}-A", "نحو قديم"), mk(f"{TAG}-B", "صرف")
    off = lambda sem, sec: db.courses.insert_one({"curriculum_course_id": a, "semester_id": sem, "name": "نحو قديم", "code": f"{TAG}-A", "department_id": TAG, "level": 2, "section": sec, "credit_hours": 3, "teacher_note": TAG}).inserted_id
    ids = {"o1": off(op, "أ"), "o2": off(op, "ب"), "c1": off(cl, "")}
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
    from routes.results_center import _course_scope_id
    from_id = _course_scope_id(TAG, 2, "نحو قديم")
    db.rc_settings_scoped.insert_one({"_id": from_id, "department_id": TAG, "level": 2, "course_name": "نحو قديم", "values": {"coursework_max": 40}})
    yield {"h": h, "a": a, "b": b, **ids}
    _clean()


def test_rename_syncs_open_only(ctx):
    put = lambda cid, **b: requests.put(f"{API}/curriculum/courses/{cid}", headers=ctx["h"], json=b)
    assert put(ctx["a"], name="   ").status_code == 400
    r = put(ctx["a"], code=f"{TAG}-B")
    assert r.status_code == 409 and "مستخدم" in r.json()["detail"]
    r = put(ctx["a"], name="  نحو   (3) ")
    assert r.status_code == 200 and r.json()["synced_offerings"] == 2 and r.json()["kept_closed"] == 1, r.text
    cc = db.curriculum_courses.find_one({"_id": ObjectId(ctx["a"])})
    assert cc["name"] == "نحو (3)" and cc["credit_hours"] == 3 and cc["sections_count"] == 2
    assert {db.courses.find_one({"_id": ctx[k]})["name"] for k in ("o1", "o2")} == {"نحو (3)"}
    assert db.courses.find_one({"_id": ctx["c1"]})["name"] == "نحو قديم"
    assert db.courses.find_one({"_id": ctx["o1"]})["section"] == "أ" and db.courses.find_one({"_id": ctx["o1"]})["code"] == f"{TAG}-A"
    assert db.rc_settings_scoped.count_documents({"department_id": TAG, "course_name": "نحو (3)", "values.coursework_max": 40}) == 1
    r = put(ctx["a"], code=f"{TAG}-A2")
    assert r.status_code == 200 and db.courses.find_one({"_id": ctx["o2"]})["code"] == f"{TAG}-A2" and db.courses.find_one({"_id": ctx["c1"]})["code"] == f"{TAG}-A"
    r = put(ctx["a"], credit_hours=4)  # تحرير الساعات كما كان: لا مزامنة
    assert r.status_code == 200 and r.json()["synced_offerings"] == 0 and db.courses.find_one({"_id": ctx["o1"]})["credit_hours"] == 3
    r = put(ctx["a"], name="نحو (3)")
    assert r.status_code == 200 and r.json()["synced_offerings"] == 0

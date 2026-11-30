# Results center level workflow: absence freeze/publish, bulk stage approve/reopen, stage locks, final lock, publish guard, edit-mark permission, my-absence
# Ordered (sequential) scenario on dataset dept 698e501d97fef774e66e93a9 / level 3 / sem 6a21bee0ddb8d04530cf65f4. Cleans up automatically (module fixture)
import os
from datetime import datetime, timedelta

import pytest
import requests
from bson import ObjectId
from jose import jwt
from pymongo import MongoClient

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
DEP, LVL, SEM = "698e501d97fef774e66e93a9", 3, "6a21bee0ddb8d04530cf65f4"
P = {"department_id": DEP, "level": LVL, "semester_id": SEM}
KEY = f"{DEP}|{LVL}|{SEM}"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
ST = {}


def tok(uid):
    return jwt.encode({"sub": str(uid), "exp": datetime.utcnow() + timedelta(hours=1)}, os.environ["SECRET_KEY"], algorithm="HS256")


def sess(token):
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {token}"
    return s


def _clean():
    ids = [str(c["_id"]) for c in db.courses.find({"department_id": DEP, "level": LVL, "semester_id": SEM}, {"_id": 1})]
    db.rc_marks.delete_many({"course_id": {"$in": ids}})
    db.rc_log.delete_many({"course_id": {"$in": ids + [f"level:{KEY}"]}})
    db.rc_sheets.delete_many({"course_id": {"$in": ids}})
    db.rc_absence_freeze.delete_many({"_id": KEY})
    db.rc_level_locks.delete_many({"_id": KEY})
    db.grade_imports.delete_many({"source": "results_center", "department_id": DEP, "level": LVL, "semester_id": SEM})


@pytest.fixture(scope="module", autouse=True)
def _cleanup():
    _clean()
    yield
    _clean()


@pytest.fixture(scope="module")
def admin():
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"username": "admin", "password": "admin123"})
    if r.status_code != 200:
        pytest.skip("admin login failed")
    return sess(r.json().get("access_token") or r.json().get("token"))


def wf(admin, path, **body):
    return admin.post(f"{BASE_URL}/api/rc/workflow/{path}", json={**P, **body})


def status(admin):
    r = wf(admin, "status")
    assert r.status_code == 200, r.text
    return r.json()


def sheet(admin, cid):
    return admin.get(f"{BASE_URL}/api/rc/courses/{cid}/sheet").json()


def fill(admin, cid, field, pred, val):
    rows = [r for r in sheet(admin, cid)["rows"] if pred(r) and r[field] is None]
    if rows:
        r = admin.put(f"{BASE_URL}/api/rc/courses/{cid}/marks", json={"field": field, "marks": [{"student_db_id": x["student_db_id"], "value": str(val)} for x in rows]})
        assert r.status_code == 200, r.text
        assert not r.json()["errors"], r.json()["errors"][:3]


def test_01_status_initial(admin):
    d = status(admin)
    assert d["total"] == 3 and len(d["courses"]) == 3
    assert d["summary"] == {"coursework": 0, "first": 0, "second": 0, "exc": 0}
    assert d["absence"]["frozen"] is False and d["final_locked"] is False
    ST["cids"] = [c["id"] for c in d["courses"]]


def test_02_absence_publish_requires_freeze(admin):
    r = wf(admin, "absence", action="publish")
    assert r.status_code == 400 and "اعتمد المحصلة" in r.json()["detail"]


def test_03_freeze_publish_unfreeze_blocked(admin):
    r = wf(admin, "absence", action="freeze")
    assert r.status_code == 200, r.text
    assert status(admin)["absence"]["frozen"] is True
    assert wf(admin, "absence", action="publish").status_code == 200
    assert status(admin)["absence"]["published"] is True
    r = wf(admin, "absence", action="unfreeze")
    assert r.status_code == 400 and "أوقف نشر" in r.json()["detail"]
    assert wf(admin, "absence", action="bogus").status_code == 400


def test_04_frozen_snapshot_used_by_sheet_and_summary(admin):
    cid = ST["cids"][0]
    sh = sheet(admin, cid)
    target = next(r for r in sh["rows"] if r["att_ok"])
    sid = target["student_db_id"]
    ST["snap_sid"] = sid
    doc = db.rc_absence_freeze.find_one({"_id": KEY})
    assert cid in doc["profiles"] and sid in doc["profiles"][cid]
    orig = doc["profiles"][cid][sid]
    # simulate "attendance changed after freeze" inversely: mutate snapshot; sheet must follow snapshot not live
    db.rc_absence_freeze.update_one({"_id": KEY}, {"$set": {f"profiles.{cid}.{sid}.outcome": "repeat", f"profiles.{cid}.{sid}.outcome_ar": "إعادة"}})
    try:
        row = next(r for r in sheet(admin, cid)["rows"] if r["student_db_id"] == sid)
        assert row["att_ok"] is False and row["att"]["outcome"] == "repeat"
        s = admin.get(f"{BASE_URL}/api/reports/absence-summary", params=P).json()
        srow = next(r for r in s["rows"] if r["student_db_id"] == sid)
        assert "repeat" in srow["outcomes"]
    finally:
        db.rc_absence_freeze.update_one({"_id": KEY}, {"$set": {f"profiles.{cid}.{sid}": orig}})
    row = next(r for r in sheet(admin, cid)["rows"] if r["student_db_id"] == sid)
    assert row["att_ok"] is True


def test_05_my_absence_student(admin):
    sid = ST["snap_sid"]
    st = db.students.find_one({"_id": ObjectId(sid)})
    uid = st.get("user_id") if st else None
    if not uid:
        u = next((x for x in db.students.find({"_id": {"$in": [ObjectId(r["student_db_id"]) for r in sheet(admin, ST["cids"][0])["rows"]]}, "user_id": {"$nin": [None, ""]}})), None)
        if not u:
            pytest.skip("no student with user account in dataset")
        uid, sid = u["user_id"], str(u["_id"])
    r = sess(tok(uid)).get(f"{BASE_URL}/api/rc/my-absence")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) >= 1 and all("outcome" in i and i["course_name"] for i in items)
    assert admin.get(f"{BASE_URL}/api/rc/my-absence").json()["items"] == []
    # unpublish -> hidden
    assert wf(admin, "absence", action="unpublish").status_code == 200
    assert sess(tok(uid)).get(f"{BASE_URL}/api/rc/my-absence").json()["items"] == [] or all(
        i["course_id"] not in ST["cids"] for i in sess(tok(uid)).get(f"{BASE_URL}/api/rc/my-absence").json()["items"])


def test_06_bulk_preview_reasons(admin):
    r = wf(admin, "stage", stage="coursework", action="approve", preview=True)
    assert r.status_code == 200
    d = r.json()
    assert d["preview"] and len(d["items"]) == 3 and all("طالب مؤهل بالحضور بلا درجة سعي" in x["reason"] for x in d["items"])
    d = wf(admin, "stage", stage="first", action="approve", preview=True).json()
    assert all(x["reason"] == "اعتمد السعي أولاً" for x in d["items"])
    assert wf(admin, "stage", stage="bad", action="approve").status_code == 400
    # non-preview with nothing ready => no change
    d = wf(admin, "stage", stage="coursework", action="approve").json()
    assert d.get("preview") and d["ok"] == 0
    assert status(admin)["summary"]["coursework"] == 0


def test_07_approve_coursework_course_a(admin):
    a = ST["cids"][0]
    fill(admin, a, "coursework", lambda r: True, 30)
    d = wf(admin, "stage", stage="coursework", action="approve", preview=True).json()
    m = {x["id"]: x for x in d["items"]}
    assert m[a]["ok"] is True and m[a]["reason"] is None
    r = wf(admin, "stage", stage="coursework", action="approve", course_ids=[a])
    assert r.status_code == 200 and r.json()["ok"] == 1, r.text
    assert sheet(admin, a)["sheet"]["coursework_locked"] is True
    assert status(admin)["summary"]["coursework"] == 1
    # unfreeze blocked after coursework approved
    r = wf(admin, "absence", action="unfreeze")
    assert r.status_code == 400 and "اعتماد السعي" in r.json()["detail"]


def test_08_first_preview_and_approve(admin):
    a = ST["cids"][0]
    d = wf(admin, "stage", stage="first", action="approve", preview=True, course_ids=[a]).json()
    assert "طالب بلا درجة الدور الأول" in d["items"][0]["reason"]
    fill(admin, a, "first_exam", lambda r: r["eligible"], 40)
    r = wf(admin, "stage", stage="first", action="approve", course_ids=[a])
    assert r.status_code == 200 and r.json()["ok"] == 1, r.text
    sh = sheet(admin, a)
    assert sh["sheet"]["stages"]["first"] is True
    ST["elig_sid"] = next(x["student_db_id"] for x in sh["rows"] if x["eligible"])


def test_09_first_approved_blocks_save_and_unlock(admin):
    a, sid = ST["cids"][0], ST["elig_sid"]
    r = admin.put(f"{BASE_URL}/api/rc/courses/{a}/marks", json={"field": "first_exam", "marks": [{"student_db_id": sid, "value": "50"}]})
    assert r.status_code == 200 and r.json()["saved"] == 0 and "الدور الأول معتمد" in r.json()["errors"][0]["error"]
    g = admin.get(f"{BASE_URL}/api/rc/entry-sheet", params=P).json()
    row = next(x for x in g["rows"] if x["student_db_id"] == sid)
    cell = next(c for c in row["cells"].values() if c["course_id"] == a)
    assert "الدور الأول معتمد" in (cell["blocks"]["first_exam"] or "")
    r = admin.post(f"{BASE_URL}/api/rc/courses/{a}/lock", json={"locked": False})
    assert r.status_code == 400 and "الدور الأول" in r.json()["detail"]
    d = wf(admin, "stage", stage="coursework", action="reopen", preview=True, course_ids=[a]).json()
    assert d["items"][0]["reason"] == "افتح الدور الأول أولاً"


def test_10_publish_requires_first(admin):
    b = ST["cids"][1]
    fill(admin, b, "coursework", lambda r: True, 30)
    assert wf(admin, "stage", stage="coursework", action="approve", course_ids=[b]).json()["ok"] == 1
    r = admin.post(f"{BASE_URL}/api/rc/publish", json={**P, "semester_no": 1, "academic_year": "TEST_2026", "course_ids": [b]})
    assert r.status_code == 400 and "اعتمد الدور الأول أولاً في" in r.json()["detail"], r.text


def test_11_final_lock_requires_all(admin):
    r = wf(admin, "final-lock", locked=True)
    assert r.status_code == 400 and "اعتمد السعي والدور الأول أولاً في" in r.json()["detail"]


def test_12_final_lock_blocks_everything(admin):
    b, c = ST["cids"][1], ST["cids"][2]
    fill(admin, b, "first_exam", lambda r: r["eligible"], 40)
    fill(admin, c, "coursework", lambda r: True, 30)
    assert wf(admin, "stage", stage="coursework", action="approve").json()["ok"] == 1
    fill(admin, c, "first_exam", lambda r: r["eligible"], 40)
    assert wf(admin, "stage", stage="first", action="approve").json()["ok"] == 2
    d = status(admin)
    assert d["summary"]["coursework"] == 3 and d["summary"]["first"] == 3
    r = wf(admin, "final-lock", locked=True)
    assert r.status_code == 200, r.text
    assert status(admin)["final_locked"] is True
    a = ST["cids"][0]
    sh = sheet(admin, a)
    assert sh["sheet"]["final_locked"] is True
    sid = sh["rows"][0]["student_db_id"]
    r = admin.put(f"{BASE_URL}/api/rc/courses/{a}/marks", json={"field": "second_exam", "marks": [{"student_db_id": sid, "value": "50"}]})
    assert r.json()["saved"] == 0 and "مقفلة نهائياً" in r.json()["errors"][0]["error"]
    r = wf(admin, "stage", stage="first", action="reopen")
    assert r.status_code == 400 and "مقفلة نهائياً" in r.json()["detail"]
    r = admin.post(f"{BASE_URL}/api/rc/courses/{a}/lock", json={"locked": False})
    assert r.status_code == 400 and "مقفلة نهائياً" in r.json()["detail"]
    assert wf(admin, "final-lock", locked=False).status_code == 200
    assert status(admin)["final_locked"] is False


def test_13_edit_existing_mark_requires_permission(admin):
    # TEST_ user with rc_view + rc_enter_coursework but no rc_edit_marks (deleted at end)
    b = ST["cids"][1]
    uid = db.users.insert_one({"username": "TEST_rc_wf_user", "full_name": "TEST_rc_wf_user", "role": "TEST_norole", "is_active": True,
                               "department_id": DEP, "permissions": ["rc_view", "rc_enter_coursework"], "custom_permissions": []}).inserted_id
    try:
        s = sess(tok(uid))
        # reopen coursework on b first (first stage of b must be reopened first)
        assert wf(admin, "stage", stage="first", action="reopen", course_ids=[b]).json()["ok"] == 1
        assert wf(admin, "stage", stage="coursework", action="reopen", course_ids=[b]).json()["ok"] == 1
        row = next(r for r in sheet(admin, b)["rows"] if r["coursework"] is not None)
        r = s.put(f"{BASE_URL}/api/rc/courses/{b}/marks", json={"field": "coursework", "marks": [{"student_db_id": row["student_db_id"], "value": "31"}]})
        assert r.status_code == 200, r.text
        assert r.json()["saved"] == 0 and "تعديل الدرجات" in r.json()["errors"][0]["error"]
        r = admin.put(f"{BASE_URL}/api/rc/courses/{b}/marks", json={"field": "coursework", "marks": [{"student_db_id": row["student_db_id"], "value": "31"}]})
        assert r.json()["saved"] == 1
        # non-approver cannot bulk approve first / freeze absence
        assert s.post(f"{BASE_URL}/api/rc/workflow/stage", json={**P, "stage": "first", "action": "approve"}).status_code == 403
        assert s.post(f"{BASE_URL}/api/rc/workflow/absence", json={**P, "action": "unfreeze"}).status_code == 403
        assert s.post(f"{BASE_URL}/api/rc/workflow/final-lock", json={**P, "locked": True}).status_code == 403
    finally:
        db.users.delete_one({"_id": uid})


def test_14_reopen_order_and_unfreeze(admin):
    a = ST["cids"][0]
    d = wf(admin, "stage", stage="first", action="reopen").json()
    assert d["ok"] == 2  # a and c (b already reopened)
    assert wf(admin, "stage", stage="coursework", action="reopen").json()["ok"] == 2
    assert sheet(admin, a)["sheet"]["coursework_locked"] is False
    r = wf(admin, "absence", action="unfreeze")
    assert r.status_code == 200, r.text
    assert status(admin)["absence"]["frozen"] is False
    assert db.rc_absence_freeze.find_one({"_id": KEY}).get("profiles") is None

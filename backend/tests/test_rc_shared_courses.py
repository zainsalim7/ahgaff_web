# المقرر المشترك مع قسم/مستوى آخر: لكل موقع كشفه الخاص بطلابه ولائحته واعتماده
import os
import sys
from datetime import datetime, timezone

import requests
from bson import ObjectId

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD

db, API = SD.db, SD.API
T = 60


def _seed():
    sem = str(ObjectId())
    now = datetime.now(timezone.utc)
    H = str(db.departments.insert_one({"name": "TEST_SH_HOME", "code": "TSH", "faculty_id": SD.FAC, "created_at": now}).inserted_id)
    G = str(db.departments.insert_one({"name": "TEST_SH_GUEST", "code": "TSG", "faculty_id": SD.FAC, "created_at": now}).inserted_id)
    st = {k: str(db.students.insert_one({"full_name": f"TEST_SH_{k}", "student_id": f"TSH{i}", "level": lv, "department_id": d, "status": "active"}).inserted_id)
          for i, (k, d, lv) in enumerate([("H1", H, 1), ("H2", H, 1), ("G1", G, 2), ("G2", G, 2)])}
    sh = str(db.courses.insert_one({"name": "TEST_SH_SHARED", "code": "TSH1", "level": 1, "department_id": H, "faculty_id": SD.FAC, "semester_id": sem, "credit_hours": 3,
                                    "shared_links": [{"department_id": G, "level": 2, "section": ""}]}).inserted_id)
    gc = str(db.courses.insert_one({"name": "TEST_SH_OWN", "code": "TSG1", "level": 2, "department_id": G, "faculty_id": SD.FAC, "semester_id": sem, "credit_hours": 2}).inserted_id)
    db.enrollments.insert_many([{"course_id": sh, "student_id": s} for s in st.values()] + [{"course_id": gc, "student_id": st[k]} for k in ("G1", "G2")])
    return {"sem": sem, "H": H, "G": G, "st": st, "sh": sh, "gc": gc, "vid": f"{sh}~{G}~2"}


def _clean(s):
    for c in (s["sh"], s["gc"], s["vid"]):
        for col in ("rc_marks", "rc_sheets", "rc_decisions", "rc_log"):
            db[col].delete_many({"course_id": c})
    db.enrollments.delete_many({"course_id": {"$in": [s["sh"], s["gc"]]}})
    db.courses.delete_many({"_id": {"$in": [ObjectId(s["sh"]), ObjectId(s["gc"])]}})
    db.students.delete_many({"_id": {"$in": [ObjectId(x) for x in s["st"].values()]}})
    db.rc_settings_scoped.delete_many({"department_id": {"$in": [s["H"], s["G"]]}})
    db.departments.delete_many({"_id": {"$in": [ObjectId(s["H"]), ObjectId(s["G"])]}})


def _names(rows):
    return sorted(r["name"] for r in rows)


def test_shared_course_per_scope():
    s = _seed()
    try:
        h = SD.login()
        st, sh, v = s["st"], s["sh"], s["vid"]
        get = lambda p, **q: requests.get(f"{API}{p}", params=q, headers=h, timeout=T)
        put = lambda cid, f, sid, val: requests.put(f"{API}/rc/courses/{cid}/marks", headers=h, timeout=T, json={"field": f, "marks": [{"student_db_id": sid, "value": val}]}).json()

        home, guest = get(f"/rc/courses/{sh}/sheet").json(), get(f"/rc/courses/{v}/sheet").json()
        assert _names(home["rows"]) == ["TEST_SH_H1", "TEST_SH_H2"] and home["course"]["id"] == sh and home["course"]["shared"] and not home["course"]["guest"]
        assert _names(guest["rows"]) == ["TEST_SH_G1", "TEST_SH_G2"] and guest["course"]["id"] == v and guest["course"]["guest"]
        assert guest["course"]["department_id"] == s["G"] and guest["course"]["level"] == 2
        assert get(f"/rc/courses/{sh}~{s['G']}~3/sheet").status_code == 404 and get(f"/rc/courses/{sh}~x/sheet").status_code == 404

        # لائحة موقع الطالب: سقف سعي 50 للمقرر في القسم المشارك فقط
        base = {"faculty_id": SD.FAC, "department_id": s["G"], "level": 2}
        g = get("/rc/settings", **base, course="TEST_SH_SHARED").json()
        assert "TEST_SH_SHARED" in g["courses"] and "TEST_SH_OWN" in g["courses"]
        r = requests.put(f"{API}/rc/settings", headers=h, timeout=T, json={**base, "course": "TEST_SH_SHARED", "custom_keys": ["coursework_max"], "coursework_max": 50})
        assert r.status_code == 200, r.text
        assert get(f"/rc/courses/{v}/sheet").json()["settings"]["coursework_max"] == 50 and get(f"/rc/courses/{sh}/sheet").json()["settings"]["coursework_max"] == 40

        # كل موقع يرصد لطلابه فقط وبحدوده
        assert put(v, "coursework", st["G1"], 45)["saved"] == 1
        assert put(sh, "coursework", st["G1"], 30)["saved"] == 0  # ليس من طلاب الكشف الأصلي
        assert put(v, "coursework", st["H1"], 30)["saved"] == 0
        assert put(sh, "coursework", st["H1"], 45)["saved"] == 0  # يتجاوز سقف 40
        assert put(sh, "coursework", st["H1"], 35)["saved"] == 1
        assert put(v, "coursework", st["G2"], 20)["saved"] == 1
        assert db.rc_marks.count_documents({"course_id": sh}) == 3 and db.rc_marks.count_documents({"course_id": v}) == 0

        # الإقفال والسجل والتفريغ لكل موقع على حدة
        assert requests.post(f"{API}/rc/courses/{v}/lock", headers=h, json={"locked": True}, timeout=T).status_code == 200
        assert get(f"/rc/courses/{v}/sheet").json()["sheet"]["coursework_locked"] and not get(f"/rc/courses/{sh}/sheet").json()["sheet"]["coursework_locked"]
        lg, lh = get(f"/rc/courses/{v}/log").json()["items"], get(f"/rc/courses/{sh}/log").json()["items"]
        assert {x["name"] for x in lg if x["name"]} == {"TEST_SH_G1", "TEST_SH_G2"} and any(x["field"] == "lock" for x in lg)
        assert {x["name"] for x in lh if x["name"]} == {"TEST_SH_H1"} and not any(x["field"] == "lock" for x in lh)
        r = requests.post(f"{API}/rc/courses/{sh}/reset", headers=h, json={"fields": ["coursework"]}, timeout=T).json()
        assert r["cleared"] == 1 and not r["errors"], r
        assert {m["student_db_id"] for m in db.rc_marks.find({"course_id": sh, "coursework": {"$ne": None}})} == {st["G1"], st["G2"]}

        # كشوف المستوى: المقرر يظهر في مستوى كل طالب
        lv = {"semester_id": s["sem"]}
        eg = get("/rc/entry-sheet", department_id=s["G"], level=2, **lv).json()
        assert sorted(c["name"] for c in eg["courses"]) == ["TEST_SH_OWN", "TEST_SH_SHARED"]
        shc = next(c for c in eg["courses"] if c["name"] == "TEST_SH_SHARED")
        assert shc["course_ids"] == [v] and shc["max"]["coursework"] == 50 and shc["locked"]
        assert _names(eg["rows"]) == ["TEST_SH_G1", "TEST_SH_G2"] and not any(r["guest"] for r in eg["rows"])
        assert all(r["cells"][shc["key"]]["course_id"] == v for r in eg["rows"])
        eh = get("/rc/entry-sheet", department_id=s["H"], level=1, **lv).json()
        assert _names(eh["rows"]) == ["TEST_SH_H1", "TEST_SH_H2"] and eh["courses"][0]["course_ids"] == [sh] and eh["courses"][0]["max"]["coursework"] == 40
        ls = get("/rc/level-sheet", department_id=s["G"], level=2, **lv)
        assert ls.status_code == 200 and sorted(c["name"] for c in ls.json()["courses"]) == ["TEST_SH_OWN", "TEST_SH_SHARED"]

        # قائمة المقررات ومسار الاعتماد
        items = get("/rc/courses", department_id=s["G"], level=2, **lv).json()["items"]
        it = next(x for x in items if x["name"] == "TEST_SH_SHARED")
        assert it["id"] == v and it["students"] == 2 and it["coursework_entered"] == 2 and it["locked"] and it["department_id"] == s["G"]
        ih = get("/rc/courses", department_id=s["H"], level=1, **lv).json()["items"]
        assert len(ih) == 1 and ih[0]["id"] == sh and ih[0]["students"] == 2 and not ih[0]["locked"]
        ws = requests.post(f"{API}/rc/workflow/status", headers=h, timeout=T, json={"department_id": s["G"], "level": 2, **lv}).json()
        wc = next(c for c in ws["courses"] if c["name"] == "TEST_SH_SHARED")
        assert wc["ids"] == [v] and wc["students"] == 2 and wc["stages"]["coursework"]["approved"]
        r = requests.post(f"{API}/rc/workflow/stage", headers=h, timeout=T, json={"department_id": s["G"], "level": 2, **lv, "stage": "coursework", "action": "reopen", "course_ids": [v]})
        assert r.status_code == 200 and r.json()["ok"] == 1, r.text
        assert not get(f"/rc/courses/{v}/sheet").json()["sheet"]["coursework_locked"]

        # استعلام الطالب: بلائحة قسمه
        q = get("/rc/student-lookup", student_db_id=st["G1"], semester_id=s["sem"]).json()
        row = next(x for x in q["rows"] if x["name"] == "TEST_SH_SHARED")
        assert row["course_id"] == v and row["coursework"] == 45
    finally:
        _clean(s)

# الفحص الأكاديمي (diagnose/academic) وأثر التغيير (diagnose/impact)
import os
import sys
from datetime import datetime, timedelta, timezone

import requests
from bson import ObjectId

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD

db, API = SD.db, SD.API
WD = {5: "السبت", 6: "الأحد", 0: "الاثنين", 1: "الثلاثاء", 2: "الأربعاء", 3: "الخميس", 4: "الجمعة"}


def _seed():
    now = datetime.now(timezone.utc)
    sem = str((db.semesters.find_one({"status": "active"}) or {})["_id"])
    D = str(db.departments.insert_one({"name": "TEST_AC_DEP", "code": "TAC", "faculty_id": SD.FAC, "created_at": now}).inserted_id)
    O = str(db.departments.insert_one({"name": "TEST_AC_OTHER", "code": "TAO", "faculty_id": SD.FAC, "created_at": now}).inserted_id)
    t1 = str(db.teachers.insert_one({"full_name": "TEST_AC_T1", "is_active": True, "weekly_hours": 12, "department_id": D}).inserted_id)
    t2 = str(db.teachers.insert_one({"full_name": "TEST_AC_T2", "is_active": True, "department_id": D}).inserted_id)
    mk = lambda n, sec="", t=None, ch=3, **kw: str(db.courses.insert_one({"name": n, "code": n[-4:], "level": 1, "department_id": D, "faculty_id": SD.FAC, "semester_id": sem, "section": sec, "is_active": True,  # noqa: E731
                                                                         "credit_hours": ch, "weekly_hours": ch, **({"teacher_id": t} if t else {}), **kw}).inserted_id)
    c = {"a": mk("TEST_AC_A", "أ", t1), "a2": mk("TEST_AC_A", "ب", t1, 2), "b": mk("TEST_AC_B", "", t1), "n": mk("TEST_AC_NOT"), "u": mk("TEST_AC_UNS", "", t2),
         "g": mk("TEST_AC_GRP", "", t2, groups=[{"key": "1", "name": "G1", "teacher_id": t2}, {"key": "2", "name": "G2", "teacher_id": t2}]),
         "s": mk("TEST_AC_SH", "", t2, shared_links=[{"department_id": O, "level": 2, "section": ""}])}
    slot = lambda cid, day, n, a, b, t, sec="", **kw: {"faculty_id": SD.FAC, "department_id": D, "level": 1, "section": sec, "day": day, "slot_number": n, "course_id": cid, "teacher_id": t,  # noqa: E731
                                                      "semester_id": sem, "slot_type": "theory", "actual_start_time": a, "actual_end_time": b, "test_ac": True, **kw}
    db.weekly_schedule.insert_many([slot(c["a"], "السبت", 91, "08:00", "11:00", t1, "أ"), slot(c["b"], "السبت", 92, "10:00", "13:00", t1),  # تعارض مدرس + شعبة
                                    slot(c["g"], "الأحد", 93, "08:00", "11:00", t1, group="1"),  # مدرس الخانة ≠ مدرس المجموعة
                                    slot(c["s"], "الاثنين", 94, "08:00", "11:00", t2)])
    fut = datetime.now(timezone.utc) + timedelta(days=3)
    while WD[fut.weekday()] != "الثلاثاء":
        fut += timedelta(days=1)
    f = fut.strftime("%Y-%m-%d")
    lec = lambda cid, t, st="08:00", **kw: {"course_id": cid, "course_name": "x", "teacher_id": t, "date": f, "start_time": st, "end_time": "11:00", "status": "scheduled", "semester_id": sem,  # noqa: E731
                                           "generated_from_schedule": True, "test_ac": True, **kw}
    db.lectures.insert_many([lec(c["a"], t1), lec(c["a"], t1, "08:30"), lec(c["b"], t2, "12:00"), {**lec(c["s"], t2), "date": "2020-01-05"}])
    db.teaching_loads.insert_many([{"teacher_id": t1, "course_id": c["a"], "weekly_hours": 3, "semester_id": sem}, {"teacher_id": t2, "course_id": c["b"], "weekly_hours": 3, "semester_id": sem}])
    st = lambda n, sec="أ", lv=1, d=D, status="active": str(db.students.insert_one({"full_name": f"TEST_AC_{n}", "student_id": f"TAC{n}", "level": lv, "department_id": d, "section": sec, "status": status}).inserted_id)  # noqa: E731
    s = {"ok": st("OK"), "none": st("NONE"), "exp": st("EXP", status="expelled"), "oth": st("OTH", "", 2, O), "sec": st("SEC", "ج")}
    db.enrollments.insert_many([{"course_id": c["a"], "student_id": s["ok"]}, {"course_id": c["a2"], "student_id": s["ok"]}, {"course_id": c["b"], "student_id": s["exp"]},
                                {"course_id": c["b"], "student_id": s["oth"]}, {"course_id": c["g"], "student_id": s["sec"]}, {"course_id": c["g"], "student_id": s["ok"], "group": "9"}])
    return {"D": D, "O": O, "t": [t1, t2], "c": c, "s": s, "sem": sem}


def _clean(x):
    ids = list(x["c"].values())
    db.weekly_schedule.delete_many({"test_ac": True, "course_id": {"$in": ids}})
    db.lectures.delete_many({"test_ac": True, "course_id": {"$in": ids}})
    db.teaching_loads.delete_many({"course_id": {"$in": ids}})
    db.enrollments.delete_many({"course_id": {"$in": ids}})
    db.courses.delete_many({"_id": {"$in": [ObjectId(i) for i in ids]}})
    db.students.delete_many({"_id": {"$in": [ObjectId(i) for i in x["s"].values()]}})
    db.teachers.delete_many({"_id": {"$in": [ObjectId(i) for i in x["t"]]}})
    db.departments.delete_many({"_id": {"$in": [ObjectId(x["D"]), ObjectId(x["O"])]}})


def test_academic_diagnose_and_impact():
    x = {"c": {}, "s": {}, "t": [], "D": str(ObjectId()), "O": str(ObjectId())}
    try:
        x = _seed()
        h = SD.login()
        r = requests.get(f"{API}/diagnose/academic", params={"department_id": x["D"]}, headers=h, timeout=90)
        assert r.status_code == 200, r.text
        d = r.json()
        A = {a["area"]: {f["code"]: f for f in a["findings"]} for a in d["areas"]}
        assert set(A) == {"schedule", "lectures", "workload", "students", "structure"}
        sc = A["schedule"]
        assert {"clash_teacher", "clash_section", "integrity_teacher_mismatch", "no_slots", "shared_no_slot"} <= set(sc), list(sc)
        assert sc["clash_teacher"]["count"] == 1 and "TEST_AC_A" in sc["clash_teacher"]["items"][0] and "TEST_AC_B" in sc["clash_teacher"]["items"][0]
        assert any("TEST_AC_UNS" in i for i in sc["no_slots"]["items"])
        le = A["lectures"]
        assert {"not_generated", "lecture_dup", "lecture_teacher", "lecture_stale", "lecture_missed"} <= set(le), list(le)
        assert any("TEST_AC_GRP" in i for i in le["not_generated"]["items"]) and "08:30" in le["lecture_dup"]["items"][0]
        wl = A["workload"]
        assert {"course_no_teacher", "load_missing", "load_wrong_teacher", "nisab_missing", "nisab_under"} <= set(wl), list(wl)
        assert any("TEST_AC_NOT" in i for i in wl["course_no_teacher"]["items"]) and any("TEST_AC_T1" in i for i in wl["nisab_under"]["items"])
        st = A["students"]
        assert {"status_enrolled", "active_no_courses", "enrol_other_scope", "double_enrol", "enrol_missing"} <= set(st), list(st)
        assert any("TEST_AC_NONE" in i for i in st["active_no_courses"]["items"]) and any("TEST_AC_OTH" in i for i in st["enrol_other_scope"]["items"])
        sr = A["structure"]
        assert {"credits_mismatch", "section_no_students", "group_unassigned", "group_bad_key", "group_no_slot", "shared_no_students"} <= set(sr), list(sr)
        assert all(f["why"] and f["fix"] and f["items"] for a in A.values() for f in a.values())
        one = requests.get(f"{API}/diagnose/academic", params={"department_id": x["D"], "area": "workload"}, headers=h, timeout=90).json()
        assert [a["area"] for a in one["areas"]] == ["workload"]

        i = requests.get(f"{API}/diagnose/impact", params={"kind": "course", "id": x["c"]["a"]}, headers=h, timeout=60).json()
        assert i["linked"]["slots"] == 1 and i["linked"]["future_lectures"] == 2 and i["linked"]["students"] == 1 and len(i["actions"]) == 5
        m = requests.get(f"{API}/diagnose/impact", params={"kind": "course", "id": "TEST_AC_A"}, headers=h, timeout=60).json()
        assert len(m["matches"]) == 2
        t = requests.get(f"{API}/diagnose/impact", params={"kind": "teacher", "id": "TEST_AC_T2"}, headers=h, timeout=60).json()
        assert t["linked"]["courses"] == 3 and t["linked"]["missed_lectures"] == 1
        s = requests.get(f"{API}/diagnose/impact", params={"kind": "student", "id": "TACEXP"}, headers=h, timeout=60).json()
        assert s["linked"]["courses"] == 1 and s["student"]["status"] == "مفصول"
    finally:
        _clean(x)

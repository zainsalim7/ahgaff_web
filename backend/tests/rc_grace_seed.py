"""Isolated temp dataset for summaries/grace testing. Usage: python3 rc_grace_seed.py create|delete"""
import json
import os
import sys
from datetime import datetime, timezone
from bson import ObjectId
from pymongo import MongoClient

db = MongoClient(os.environ['MONGO_URL'])[os.environ['DB_NAME']]
F = '/tmp/rc_grace_seed_ids.json'
FAC = '698e4fb497fef774e66e93a6'


def create():
    now = datetime.now(timezone.utc)
    dep = db.departments.insert_one({"name": "TEST_قسم الرأفة", "code": "TESTG", "faculty_id": FAC, "created_at": now}).inserted_id
    sem = db.semesters.insert_one({"name": "TEST_فصل الرأفة", "academic_year": "2026-2027", "term": 1, "status": "active", "created_at": now}).inserted_id
    dep_s, sem_s = str(dep), str(sem)
    c1 = db.courses.insert_one({"name": "TEST_مقرر أ", "code": "TGA", "department_id": dep_s, "level": 3, "semester_id": sem_s, "faculty_id": FAC, "is_active": True, "created_at": now}).inserted_id
    c2 = db.courses.insert_one({"name": "TEST_مقرر ب", "code": "TGB", "department_id": dep_s, "level": 3, "semester_id": sem_s, "faculty_id": FAC, "is_active": True, "created_at": now}).inserted_id
    # name, reg, level, (c1 cw, f1), (c2 cw, f1)
    spec = [("TEST_طالب أ", "T9001", 3, (30, 28), (30, 40)),   # second -> needs 2 in c1
            ("TEST_طالب ب", "T9002", 3, (30, 20), (30, 40)),   # needs 10 -> not fixable at 3
            ("TEST_طالب ج", "T9003", 3, (30, 28), (30, 27)),   # needs 2 + 3 (2 courses)
            ("TEST_طالب د", "T9004", 3, (30, 45), (30, 45)),   # pass
            ("TEST_ضيف", "T9005", 2, (30, 28), (30, 40))]      # guest (level 2) excluded
    studs, marks, enr = [], [], []
    for name, reg, lvl, m1, m2 in spec:
        sid = db.students.insert_one({"full_name": name, "student_id": reg, "department_id": dep_s, "level": lvl, "faculty_id": FAC, "created_at": now}).inserted_id
        studs.append(str(sid))
        for cid, (cw, f1) in ((c1, m1), (c2, m2)):
            enr.append(str(db.enrollments.insert_one({"student_id": str(sid), "course_id": str(cid), "is_active": True, "enrolled_at": now}).inserted_id))
            marks.append(str(db.rc_marks.insert_one({"course_id": str(cid), "student_db_id": str(sid), "coursework": cw, "first_exam": f1, "created_at": now}).inserted_id))
    ids = {"dep": dep_s, "sem": sem_s, "c1": str(c1), "c2": str(c2), "students": studs, "enrollments": enr, "marks": marks}
    json.dump(ids, open(F, 'w'))
    print(json.dumps(ids))


def delete():
    ids = json.load(open(F))
    cids = [ids["c1"], ids["c2"]]
    print("rc_marks", db.rc_marks.delete_many({"course_id": {"$in": cids}}).deleted_count)
    print("enrollments", db.enrollments.delete_many({"_id": {"$in": [ObjectId(x) for x in ids["enrollments"]]}}).deleted_count)
    print("students", db.students.delete_many({"_id": {"$in": [ObjectId(x) for x in ids["students"]]}}).deleted_count)
    print("courses", db.courses.delete_many({"_id": {"$in": [ObjectId(x) for x in cids]}}).deleted_count)
    print("rc_grace", db.rc_grace.delete_many({"department_id": ids["dep"], "semester_id": ids["sem"]}).deleted_count)
    print("rc_sheets", db.rc_sheets.delete_many({"course_id": {"$in": cids}}).deleted_count)
    print("rc_level_locks", db.rc_level_locks.delete_many({"_id": {"$regex": f"^{ids['dep']}\\|"}}).deleted_count)
    print("semester", db.semesters.delete_one({"_id": ObjectId(ids["sem"])}).deleted_count)
    print("department", db.departments.delete_one({"_id": ObjectId(ids["dep"])}).deleted_count)


if __name__ == '__main__':
    {"create": create, "delete": delete}[sys.argv[1]]()

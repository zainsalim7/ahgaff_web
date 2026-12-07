# Results Center follow-ups: auto prior lookup from earlier published semesters · prior results list export
# · level-sheet excluded-courses note (API + xlsx/pdf) · summaries export grouped by course. TEST_ data seeded via rc_r1_seed, cleaned by id.
import io
import os
import sys
from datetime import datetime, timezone

import openpyxl
import pytest
import requests
from bson import ObjectId

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API
db = SD.db


@pytest.fixture(scope="module")
def env():
    st = SD.seed()
    h = SD.login()
    st["h"] = h
    S = st["studs"]
    c3, c4 = st["cids"][2], st["cids"][3]
    # unenrolled: D,B,C,E in C4 ; D in C3
    for k, c in (("D", c4), ("B", c4), ("C", c4), ("E", c4), ("D", c3)):
        e = db.enrollments.find_one({"course_id": c, "student_id": S[k]})
        db.enrollments.delete_one({"_id": e["_id"]})
        st["enr"].remove(str(e["_id"]))
    st["key"] = f"{st['dep']}|1|{st['sem']}"
    st["P"] = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
    # earlier semester + old courses
    osem = str(db.semesters.insert_one({"name": "TEST_OLD_SEM", "academic_year": "2098"}).inserted_id)
    st["osem"] = osem
    oc4 = str(db.courses.insert_one({"name": "TEST_R1_C4_OLD", "code": "TR1C4", "level": 1, "department_id": st["dep"], "faculty_id": SD.FAC, "semester_id": osem, "credit_hours": 2}).inserted_id)
    oc3 = str(db.courses.insert_one({"name": "TEST_R1_C3_OLD", "code": "TR1C3", "level": 1, "department_id": st["dep"], "faculty_id": SD.FAC, "semester_id": osem, "credit_hours": 2}).inserted_id)
    st["ocids"] = [oc4, oc3]
    st["oenr"] = [str(x) for x in db.enrollments.insert_many([{"course_id": oc, "student_id": S[k]} for oc in (oc4, oc3) for k in ("D", "B", "C")]).inserted_ids]
    # oc4: D 25+50=75 pass, B 30+40=70 pass, C 30+5 fail ; oc3: D pass (but draft batch -> must not be used)
    SD.marks(h, oc4, "coursework", [(S["D"], 25), (S["B"], 30), (S["C"], 30)])
    SD.marks(h, oc4, "first_exam", [(S["D"], 50), (S["B"], 40), (S["C"], 5)])
    SD.marks(h, oc3, "coursework", [(S["D"], 28)])
    SD.marks(h, oc3, "first_exam", [(S["D"], 50)])
    gi1 = str(db.grade_imports.insert_one({"source": "results_center", "course_ids": [oc4], "semester_id": osem, "department_id": st["dep"], "level": 1, "semester_no": 99, "note": "TEST_"}).inserted_id)
    gi2 = str(db.grade_imports.insert_one({"source": "results_center", "course_ids": [oc3], "semester_id": osem, "department_id": st["dep"], "level": 1, "semester_no": 98, "note": "TEST_"}).inserted_id)
    st["gis"] = [gi1, gi2]
    st["rbs"] = [str(db.result_batches.insert_one({"grade_import_id": gi1, "draft": False, "note": "TEST_"}).inserted_id),
                 str(db.result_batches.insert_one({"grade_import_id": gi2, "draft": True, "note": "TEST_"}).inserted_id)]
    yield st
    for c in st["ocids"]:
        for col in ("rc_marks", "rc_sheets", "rc_decisions", "rc_log"):
            db[col].delete_many({"course_id": c})
    db.courses.delete_many({"_id": {"$in": [ObjectId(c) for c in st["ocids"]]}})
    db.enrollments.delete_many({"_id": {"$in": [ObjectId(e) for e in st["oenr"]]}})
    db.result_batches.delete_many({"_id": {"$in": [ObjectId(x) for x in st["rbs"]]}})
    db.grade_imports.delete_many({"_id": {"$in": [ObjectId(x) for x in st["gis"]]}})
    db.semesters.delete_one({"_id": ObjectId(osem)})
    db.rc_prior_results.delete_many({"department_id": st["dep"], "semester_id": st["sem"]})
    db.rc_level_excluded.delete_many({"_id": st["key"]})
    db.rc_level_locks.delete_many({"_id": st["key"]})
    SD.cleanup(st)


def auto(env, commit, h=None):
    return requests.post(f"{API}/rc/prior-results/auto", headers=h or env["h"], json={**env["P"], "commit": commit}, timeout=120)


def inv(env, sid):
    return {v: k for k, v in env["studs"].items()}[sid]


# --- auto prior: preview
def test_01_auto_preview(env):
    r = auto(env, False)
    assert r.status_code == 200, r.text
    d = r.json()
    print(d)
    assert d["preview"] is True
    got = {(inv(env, x["student_db_id"]), x["course"]): x for x in d["rows"]}
    assert set(got) == {("D", "TEST_R1_C4"), ("B", "TEST_R1_C4")}, got.keys()  # C failed, E no marks, D/C3 draft batch
    assert got[("D", "TEST_R1_C4")]["coursework"] == 25 and got[("D", "TEST_R1_C4")]["exam"] == 50 and got[("D", "TEST_R1_C4")]["total"] == "75"
    assert got[("D", "TEST_R1_C4")]["from"] == "TEST_OLD_SEM"
    assert d["counts"] == {"ok": 2, "exists": 0, "rejected": 0}
    assert d["not_found"] == 3  # C/C4, E/C4, D/C3
    assert db.rc_prior_results.count_documents({"department_id": env["dep"], "semester_id": env["sem"]}) == 0


# --- auto prior: manual prior for B exists → must not be overwritten, reported as exists
def test_02_auto_exists_status(env):
    r = requests.put(f"{API}/rc/prior-results", headers=env["h"], timeout=60,
                     json={**env["P"], "student_db_id": env["studs"]["B"], "course_id": env["cids"][3], "coursework": 30, "exam": 50, "note": "TEST_manual"})
    assert r.status_code == 200, r.text
    d = auto(env, False).json()
    print(d["counts"], [(x["name"], x["status"]) for x in d["rows"]])
    st = {inv(env, x["student_db_id"]): x["status"] for x in d["rows"]}
    assert st.get("D") == "ok"
    assert st.get("B") == "exists", f"existing prior should be reported as 'exists' — got rows={st}, counts={d['counts']}"


def test_03_auto_commit(env):
    r = auto(env, True)
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["ok"] == 1
    pd = db.rc_prior_results.find_one({"department_id": env["dep"], "semester_id": env["sem"], "student_db_id": env["studs"]["D"]})
    assert pd and pd["coursework"] == 25 and pd["exam"] == 50 and pd["note"] == "تلقائي: TEST_OLD_SEM"
    pb = db.rc_prior_results.find_one({"department_id": env["dep"], "semester_id": env["sem"], "student_db_id": env["studs"]["B"]})
    assert pb["note"] == "TEST_manual" and pb["exam"] == 50  # never overwritten
    sh = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": "first"}, timeout=90).json()
    row = next(x for x in sh["rows"] if x["student_db_id"] == env["studs"]["D"])
    assert row["cells"][3]["prior"] is True and row["cells"][3]["prior_total"] == 75
    d2 = auto(env, False).json()
    assert d2["counts"]["ok"] == 0


def test_04_auto_perm_and_lock(env):
    lr = requests.post(f"{API}/auth/login", json={"username": "view_curr_user", "password": "test1234"}, timeout=30)
    if lr.status_code == 200:
        assert auto(env, False, {"Authorization": f"Bearer {lr.json()['access_token']}"}).status_code == 403
    db.rc_level_locks.update_one({"_id": env["key"]}, {"$set": {"locked": True}}, upsert=True)
    try:
        assert auto(env, True).status_code == 400
    finally:
        db.rc_level_locks.delete_one({"_id": env["key"]})


# --- prior list export
def test_05_prior_export(env):
    r = requests.get(f"{API}/rc/prior-results/export", headers=env["h"], params={**env["P"], "fmt": "xlsx"}, timeout=60)
    assert r.status_code == 200, r.text[:200]
    rows = [[c.value for c in row] for row in openpyxl.load_workbook(io.BytesIO(r.content)).active.iter_rows()]
    print(rows)
    head = rows[2]
    assert head == ["#", "الاسم", "رقم القيد", "المقرر", "السعي", "الامتحان", "المجموع", "ملاحظة", "أدخلها", "التاريخ"]
    body = rows[3:]
    assert len(body) == 2
    d = next(b for b in body if b[1] == "TEST_R1_D")
    assert d[2] == "TR1903" and d[3] == "TEST_R1_C4" and str(d[6]) == "75" and d[7] == "تلقائي: TEST_OLD_SEM" and d[8] and d[9]
    p = requests.get(f"{API}/rc/prior-results/export", headers=env["h"], params={**env["P"], "fmt": "pdf"}, timeout=60)
    assert p.status_code == 200 and p.content[:4] == b"%PDF"


# --- level sheet note: none excluded
def test_06_level_sheet_no_note(env):
    d = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": "first"}, timeout=90).json()
    assert d["excluded_courses"] == []
    r = requests.get(f"{API}/rc/level-sheet/export", headers=env["h"], params={**env["P"], "fmt": "xlsx"}, timeout=90)
    assert r.status_code == 200
    vals = [c.value for row in openpyxl.load_workbook(io.BytesIO(r.content)).active.iter_rows() for c in row if isinstance(c.value, str)]
    assert not any("المستثناة" in v for v in vals)


def test_07_level_sheet_note(env):
    r = requests.put(f"{API}/rc/level-excluded", headers=env["h"], json={**env["P"], "course_ids": [env["cids"][1]]}, timeout=60)
    assert r.status_code == 200
    for rnd in ("first", "second"):
        d = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": rnd}, timeout=90).json()
        assert d["excluded_courses"] == ["TEST_R1_C2"], rnd
    r = requests.get(f"{API}/rc/level-sheet/export", headers=env["h"], params={**env["P"], "fmt": "xlsx"}, timeout=90)
    assert r.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    notes = [c for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("ملاحظة: المقررات المستثناة")]
    assert len(notes) == 1 and "TEST_R1_C2" in notes[0].value
    assert notes[0].font.color.rgb.endswith("B91C1C")
    assert notes[0].row > max(c.row for row in ws.iter_rows() for c in row if c.value == "TEST_R1_D")
    p = requests.get(f"{API}/rc/level-sheet/export", headers=env["h"], params={**env["P"], "fmt": "pdf"}, timeout=90)
    assert p.status_code == 200 and p.content[:4] == b"%PDF"
    requests.put(f"{API}/rc/level-excluded", headers=env["h"], json={**env["P"], "course_ids": []}, timeout=60)


# --- summaries grouped by course
def _expected(s, sts=(), mx=None, q=""):
    rows = [r for r in s["rows"] if (not sts or r["status"] in sts) and (mx is None or (r["need_count"] > 0 and r["total_need"] <= mx))
            and (not q or q in r["name"] or q in str(r["reg_no"]))]
    by = {}
    for r in rows:
        for c in r["courses"]:
            if c["need"]:
                by.setdefault(c["name"], []).append((c["need"]["amount"], r["name"]))
    return {k: [n for _, n in sorted(v)] for k, v in by.items()}


@pytest.mark.parametrize("sts,mx,q", [((), None, ""), (("second",), None, ""), ((), 20, ""), ((), None, "TEST_R1_A")])
def test_08_summaries_by_course(env, sts, mx, q):
    s = requests.get(f"{API}/rc/summaries", headers=env["h"], params=env["P"], timeout=90).json()
    exp = _expected(s, sts, mx, q)
    prm = {**env["P"], "group": "course", "statuses": ",".join(sts), "max_need": "" if mx is None else str(mx), "q": q}
    r = requests.get(f"{API}/rc/summaries/export", headers=env["h"], params={**prm, "fmt": "xlsx"}, timeout=90)
    assert r.status_code == 200, r.text[:200]
    rows = [[c.value for c in row] for row in openpyxl.load_workbook(io.BytesIO(r.content)).active.iter_rows()]
    got, cur = {}, None
    for x in rows[2:]:
        if x[0] and isinstance(x[0], str) and x[0].startswith("المقرر: ") and x[1] is None:
            cur = x[0].split(" · ")[0].replace("المقرر: ", "")
            got[cur] = []
        elif isinstance(x[0], int) and cur:
            got[cur].append(x[1])
            assert x[2] and x[3] and x[4] and x[5] is not None
    print(sts, mx, q, got)
    if exp:
        assert got == exp, (got, exp)
    else:
        assert any("لا يوجد" in str(x[0]) for x in rows)
    p = requests.get(f"{API}/rc/summaries/export", headers=env["h"], params={**prm, "fmt": "pdf"}, timeout=90)
    assert p.status_code == 200 and p.content[:4] == b"%PDF"


def test_09_summaries_non_grouped_unchanged(env):
    r = requests.get(f"{API}/rc/summaries/export", headers=env["h"], params={**env["P"], "fmt": "xlsx"}, timeout=90)
    rows = [[c.value for c in row] for row in openpyxl.load_workbook(io.BytesIO(r.content)).active.iter_rows()]
    assert rows[0][0] == "الملخصات" and rows[2] == ["#", "الاسم", "رقم القيد", "الحالة", "ما ينقصه لكل مقرر", "مجموع النقص"]

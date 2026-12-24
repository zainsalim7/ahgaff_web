# Results Center level-sheet extras: excluded courses (rc_level_excluded) · prior results for unenrolled cells (rc_prior_results + Excel import/template)
# · publish includes prior grades · filtered summaries export. Sequential scenario on TEST_ seeded data (rc_r1_seed), cleaned by id/key.
import io
import os
import sys

import openpyxl
import pytest
import requests
from bson import ObjectId

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API
db = SD.db
YEAR = "TEST_2099_EXTRAS"


@pytest.fixture(scope="module")
def env():
    st = SD.seed()
    st["h"] = SD.login()
    # D (TR1903) and B (TR1901) are NOT enrolled in C4 → candidates for prior results
    c4 = st["cids"][3]
    for k in ("D", "B"):
        e = db.enrollments.find_one({"course_id": c4, "student_id": st["studs"][k]})
        db.enrollments.delete_one({"_id": e["_id"]})
        st["enr"].remove(str(e["_id"]))
    st["key"] = f"{st['dep']}|1|{st['sem']}"
    st["P"] = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
    yield st
    imps = [str(i["_id"]) for i in db.grade_imports.find({"source": "results_center", "department_id": st["dep"]}, {"_id": 1})]
    db.student_grades.delete_many({"import_id": {"$in": imps}})
    db.result_batches.delete_many({"grade_import_id": {"$in": imps}})
    db.grade_imports.delete_many({"_id": {"$in": [ObjectId(i) for i in imps]}})
    db.result_entries.delete_many({"academic_year": YEAR, "reg_no": {"$regex": "^TR19"}})
    db.rc_prior_results.delete_many({"department_id": st["dep"], "semester_id": st["sem"]})
    db.rc_level_excluded.delete_many({"_id": st["key"]})
    db.rc_level_locks.delete_many({"_id": st["key"]})
    SD.cleanup(st)


def sheet(env, rnd="first"):
    r = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": rnd}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    inv = {v: k for k, v in env["studs"].items()}
    return d, {inv[x["student_db_id"]]: x for x in d["rows"]}


def put_prior(env, k, ci, cw, ex, note="TEST_prev"):
    return requests.put(f"{API}/rc/prior-results", headers=env["h"], timeout=60,
                        json={**env["P"], "student_db_id": env["studs"][k] if k in env["studs"] else k, "course_id": env["cids"][ci], "coursework": cw, "exam": ex, "note": note})


def cfg(env):
    return requests.get(f"{API}/rc/settings", headers=env["h"], params={"faculty_id": SD.FAC}, timeout=60).json()


# --- baseline: unenrolled cells are empty
def test_01_unenrolled_cells_empty(env):
    _, rows = sheet(env)
    assert rows["D"]["cells"][3] is None and rows["B"]["cells"][3] is None
    assert rows["D"]["sem"]["units"] == 8


# --- template lists unenrolled cells; header/column alignment
def test_02_template(env):
    r = requests.get(f"{API}/rc/prior-results/template", headers=env["h"], params=env["P"], timeout=60)
    assert r.status_code == 200, r.text[:200]
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    print("template:", rows)
    head = rows[0]
    regs = {(x[0], x[head.index("المقرر")] if "المقرر" in head else None) for x in rows[1:]}
    assert len(rows) - 1 == 2
    # column labelled «المقرر» must contain the course name (import reads col B as course, C coursework, D exam)
    assert ("TR1903", "TEST_R1_C4") in regs and ("TR1901", "TEST_R1_C4") in regs, f"header/row misaligned: head={head} rows={rows[1:]}"


# --- PUT validation
def test_03_put_prior_validation(env):
    c = cfg(env)
    cwm, pm = c["coursework_max"], c["pass_mark"]
    print("cw_max", cwm, "pass", pm)
    assert put_prior(env, "A", 3, 20, 40).status_code == 400  # enrolled
    assert put_prior(env, str(ObjectId()), 3, 20, 40).status_code == 400  # not a level student
    assert put_prior(env, "D", 3, cwm + 1, 40).status_code == 400  # cw > max
    assert put_prior(env, "D", 3, 10, 100 - cwm + 1).status_code == 400  # exam > 100-cw_max
    assert put_prior(env, "D", 3, 5, pm - 10).status_code == 400  # total < pass
    assert put_prior(env, "D", 3, "", 40).status_code == 400  # missing
    r = requests.put(f"{API}/rc/prior-results", headers=env["h"], json={**env["P"], "student_db_id": env["studs"]["D"], "course_id": str(ObjectId()), "coursework": 20, "exam": 40}, timeout=60)
    assert r.status_code == 400


def test_04_put_prior_and_sheet(env):
    r = put_prior(env, "D", 3, 25, 50)
    assert r.status_code == 200, r.text
    _, rows = sheet(env)
    c = rows["D"]["cells"][3]
    assert c and c["prior"] is True and c["state"] == "pass" and c["points"] == 3.75 and c["units"] == 2, c
    assert rows["D"]["sem"]["units"] == 10
    assert rows["D"]["sem"]["gpa"] == round((3.5 * 8 + 3.75 * 2) / 10, 2)
    lst = requests.get(f"{API}/rc/prior-results", headers=env["h"], params=env["P"], timeout=60).json()["items"]
    assert len(lst) == 1 and lst[0]["total"] == 75 and lst[0]["note"] == "TEST_prev"
    # update keeps a single doc
    assert put_prior(env, "D", 3, 25, 55).status_code == 200
    assert db.rc_prior_results.count_documents({"department_id": env["dep"], "semester_id": env["sem"]}) == 1
    _, rows = sheet(env)
    assert rows["D"]["cells"][3]["prior_total"] == 80


def test_05_r1_counts_prior(env):
    # B: fails C1,C2 (6u), passes C3 (2u), C4 unenrolled → before prior 6/8=75% → repeat; with prior 6/10=60% → repeat (still) but units 10
    _, rows = sheet(env)
    assert rows["B"]["r1"]["units"] == 8, rows["B"]["r1"]


def _xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["رقم القيد", "المقرر", "السعي", "الامتحان", "ملاحظة"])
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def imp(env, rows, commit):
    return requests.post(f"{API}/rc/prior-results/import", headers=env["h"], timeout=90,
                         files={"file": ("p.xlsx", _xlsx(rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                         data={**{k: str(v) for k, v in env["P"].items()}, "commit": "true" if commit else "false"})


IMP_ROWS = [["TR1901", "TR1C4", 20, 40, "TEST_imp"], ["TR1901", "TEST_R1_C4", 20, 45, ""], ["TR1900", "TR1C4", 20, 40, ""],
            ["TR9999", "TR1C4", 20, 40, ""], ["TR1901", "NOPE", 20, 40, ""], ["TR1903", "TR1C4", 2, 3, ""]]


def test_06_import_preview_commit(env):
    r = imp(env, IMP_ROWS, False)
    assert r.status_code == 200, r.text
    d = r.json()
    print([(x["reg_no"], x["status"], x.get("reason")) for x in d["rows"]])
    assert d["preview"] is True and d["counts"] == {"ok": 1, "rejected": 5}
    assert not db.rc_prior_results.find_one({"student_db_id": env["studs"]["B"]})
    r = imp(env, IMP_ROWS, True)
    assert r.status_code == 200 and r.json()["counts"]["ok"] == 1
    _, rows = sheet(env)
    c = rows["B"]["cells"][3]
    assert c and c["prior"] and c["prior_total"] == 60
    assert rows["B"]["r1"]["units"] == 10 and rows["B"]["r1"]["pct"] == 60.0
    assert rows["D"]["cells"][3]["prior_total"] == 80  # unchanged


def test_07_excluded_validation_and_perm(env):
    r = requests.put(f"{API}/rc/level-excluded", headers=env["h"], json={**env["P"], "course_ids": env["cids"]}, timeout=60)
    assert r.status_code == 400
    g = requests.get(f"{API}/rc/level-excluded", headers=env["h"], params=env["P"], timeout=60)
    assert g.status_code == 200 and len(g.json()["courses"]) == 4 and not any(c["excluded"] for c in g.json()["courses"])
    lr = requests.post(f"{API}/auth/login", json={"username": "view_curr_user", "password": "test1234"}, timeout=30)
    if lr.status_code == 200:
        hh = {"Authorization": f"Bearer {lr.json()['access_token']}"}
        r = requests.put(f"{API}/rc/level-excluded", headers=hh, json={**env["P"], "course_ids": [env["cids"][2]]}, timeout=60)
        assert r.status_code == 403, r.text
        r = put_prior({**env, "h": hh}, "D", 3, 25, 50)
        assert r.status_code == 403, r.text


def test_08_exclude_c3(env):
    c3 = env["cids"][2]
    _, before = sheet(env)
    assert before["F"]["sem"]["label"] == "غير مكتمل"
    r = requests.put(f"{API}/rc/level-excluded", headers=env["h"], json={**env["P"], "course_ids": [c3, "junk"]}, timeout=60)
    assert r.status_code == 200 and r.json()["course_ids"] == [c3], r.text
    for rnd in ("first", "second", "exc"):
        d, rows = sheet(env, rnd)
        assert c3 not in [c["id"] for c in d["courses"]], rnd
        assert all(len(x["cells"]) == 3 for x in d["rows"])
    _, rows = sheet(env)
    assert rows["F"]["sem"]["label"] != "غير مكتمل" and rows["F"]["r1"] is not None  # pending C3 no longer counted
    assert rows["D"]["sem"]["units"] == 8 and rows["D"]["sem"]["gpa"] == round((3.5 * 6 + 4.0 * 2) / 8, 2)
    s = requests.get(f"{API}/rc/summaries", headers=env["h"], params=env["P"], timeout=90).json()
    assert all(c["course_id"] != c3 for r in s["rows"] for c in r["courses"])
    pp = requests.get(f"{API}/rc/publish/preview", headers=env["h"], params=env["P"], timeout=90).json()
    assert c3 not in [c["id"] for c in pp["courses"]] and len(pp["courses"]) == 3
    es = requests.get(f"{API}/rc/entry-sheet", headers=env["h"], params=env["P"], timeout=90)
    assert es.status_code == 200, es.text[:200]
    assert c3 in es.text, "entry sheet must still include excluded course"
    # import against excluded course → rejected
    d = imp(env, [["TR1903", "TR1C3", 20, 40, ""]], False).json()
    assert d["counts"] == {"ok": 0, "rejected": 1}


def test_09_final_lock_blocks(env):
    db.rc_level_locks.update_one({"_id": env["key"]}, {"$set": {"locked": True}}, upsert=True)
    try:
        r = requests.put(f"{API}/rc/level-excluded", headers=env["h"], json={**env["P"], "course_ids": []}, timeout=60)
        assert r.status_code == 400, r.text
        assert put_prior(env, "D", 3, 25, 50).status_code == 400
        r = requests.delete(f"{API}/rc/prior-results", headers=env["h"], params={**env["P"], "course_id": env["cids"][3], "student_db_id": env["studs"]["D"]}, timeout=60)
        assert r.status_code == 400
    finally:
        db.rc_level_locks.delete_one({"_id": env["key"]})


# --- publish (C3 excluded → C1,C2,C4 = all courses) includes prior grade + GPA
def test_10_publish_with_prior(env):
    h, P = env["h"], env["P"]
    r = requests.post(f"{API}/rc/workflow/stage", headers=h, json={**P, "stage": "first", "action": "approve"}, timeout=90)
    assert r.status_code == 200, r.text
    print("first approve:", r.json().get("message"), r.json().get("items"))
    r = requests.post(f"{API}/rc/publish", headers=h, json={**P, "semester_no": 1, "academic_year": YEAR, "notify": False}, timeout=120)
    assert r.status_code == 200, r.text
    iid = r.json()["import_id"]
    g = db.student_grades.find_one({"import_id": iid, "student_db_id": env["studs"]["D"]})
    pri = [x for x in g["grades"] if x.get("prior")]
    assert len(pri) == 1 and pri[0]["course_name"] == "TEST_R1_C4" and pri[0]["total"] == "80", g["grades"]
    assert len(g["grades"]) == 3 and "TEST_R1_C3" not in [x["course_name"] for x in g["grades"]]
    assert float(g["sem_gpa"]) == round((3.5 * 6 + 4.0 * 2) / 8, 2), g["sem_gpa"]  # prior counted in GPA
    gb = db.student_grades.find_one({"import_id": iid, "student_db_id": env["studs"]["B"]})
    assert any(x.get("prior") and x["total"] == "60" for x in gb["grades"])
    # درجة مرصودة لغير مسجّل لم ينجح بها من الدور الأول: تدخل البيان وتُحسب عليه (لا تُهمل)
    q = {"department_id": P["department_id"], "level": P["level"], "semester_id": P["semester_id"], "student_db_id": env["studs"]["B"]}
    old = db.rc_prior_results.find_one(q)
    db.rc_prior_results.update_one({"_id": old["_id"]}, {"$set": {"coursework": 30, "first_exam": 5, "exam": None, "second_exam": None, "exceptional_exam": None, "ok": False, "empty": False, "total": 35}})
    try:
        r = requests.post(f"{API}/rc/publish", headers=h, json={**P, "semester_no": 1, "academic_year": YEAR, "notify": False}, timeout=120)
        assert r.status_code == 200, r.text
        gb = db.student_grades.find_one({"import_id": r.json()["import_id"], "student_db_id": env["studs"]["B"]})
        bad = [x for x in gb["grades"] if x.get("prior")]
        assert len(bad) == 1 and bad[0]["letter"] != "ناجح" and not gb["sem_gpa"] and gb["sem_status"] != "ناجح", gb
    finally:
        db.rc_prior_results.replace_one({"_id": old["_id"]}, old)
    requests.post(f"{API}/rc/workflow/stage", headers=h, json={**P, "stage": "first", "action": "reopen"}, timeout=90)


def test_11_unexclude_and_delete_prior(env):
    r = requests.put(f"{API}/rc/level-excluded", headers=env["h"], json={**env["P"], "course_ids": []}, timeout=60)
    assert r.status_code == 200
    d, rows = sheet(env)
    assert len(d["courses"]) == 4 and rows["F"]["sem"]["label"] == "غير مكتمل"
    r = requests.delete(f"{API}/rc/prior-results", headers=env["h"], params={**env["P"], "course_id": env["cids"][3], "student_db_id": env["studs"]["D"]}, timeout=60)
    assert r.status_code == 200
    r = requests.delete(f"{API}/rc/prior-results", headers=env["h"], params={**env["P"], "course_id": env["cids"][3], "student_db_id": env["studs"]["D"]}, timeout=60)
    assert r.status_code == 404
    _, rows = sheet(env)
    assert rows["D"]["cells"][3] is None and rows["D"]["sem"]["units"] == 8


# --- filtered summaries export
def _filt(rows, sts, mx, q):
    return [r for r in rows if (not sts or r["status"] in sts) and (mx is None or (r["need_count"] > 0 and r["total_need"] <= mx))
            and (not q or q in r["name"] or q in str(r["reg_no"]))]


@pytest.mark.parametrize("sts,mx,q", [([], None, ""), (["second"], None, ""), (["second", "failed"], 5, ""), ([], None, "TEST_R1_A"), ([], 1000, "TR190")])
def test_12_summaries_export(env, sts, mx, q):
    s = requests.get(f"{API}/rc/summaries", headers=env["h"], params=env["P"], timeout=90).json()
    exp = _filt(s["rows"], sts, mx, q)
    prm = {**env["P"], "statuses": ",".join(sts), "max_need": "" if mx is None else str(mx), "q": q}
    r = requests.get(f"{API}/rc/summaries/export", headers=env["h"], params={**prm, "fmt": "xlsx"}, timeout=90)
    assert r.status_code == 200, r.text[:200]
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    names = [row[1].value for row in ws.iter_rows(min_row=4)]  # rows: title, subtitle, header
    assert names == [x["name"] for x in exp], (names, [x["name"] for x in exp])
    p = requests.get(f"{API}/rc/summaries/export", headers=env["h"], params={**prm, "fmt": "pdf"}, timeout=90)
    assert p.status_code == 200 and p.content[:4] == b"%PDF"

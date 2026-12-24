# Results Center: prior marks entered inline / from the entry-sheet Excel for a student not enrolled in the course this term.
import io
import os
import sys

import openpyxl
import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API
db = SD.db


@pytest.fixture(scope="module")
def env():
    st = SD.seed()
    st["h"] = SD.login()
    c4 = st["cids"][3]
    for k in ("B", "C"):  # B and C are not enrolled in C4 this term
        e = db.enrollments.find_one({"course_id": c4, "student_id": st["studs"][k]})
        db.enrollments.delete_one({"_id": e["_id"]})
        st["enr"].remove(str(e["_id"]))
    st["P"] = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
    g = requests.get(f"{API}/rc/entry-sheet", headers=st["h"], params=st["P"], timeout=90).json()
    st["key"] = next(c["key"] for c in g["courses"] if c4 in c["course_ids"])
    st["c4"] = c4
    yield st
    db.rc_prior_results.delete_many({"department_id": st["dep"], "semester_id": st["sem"]})
    SD.cleanup(st)


def cell(env, k, field, value):
    return requests.put(f"{API}/rc/prior-results/cell", headers=env["h"], timeout=60,
                        json={**env["P"], "student_db_id": env["studs"][k], "course_key": env["key"], "field": field, "value": value})


def prior(env, k):
    items = requests.get(f"{API}/rc/prior-results", headers=env["h"], params=env["P"], timeout=60).json()["items"]
    return next((p for p in items if p["student_db_id"] == env["studs"][k]), None)


def explain(env, k):
    r = requests.get(f"{API}/rc/student-explain", headers=env["h"], params={"student_db_id": env["studs"][k], "semester_id": env["sem"]}, timeout=120)
    assert r.status_code == 200, r.text
    d = r.json()
    return d, {f["code"]: f for f in d["findings"]}


def level_cell(env, k):
    d = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": "first"}, timeout=90).json()
    j = next(i for i, c in enumerate(d["courses"]) if env["c4"] in c.get("ids", [c["id"]]))
    row = next(x for x in d["rows"] if x["student_db_id"] == env["studs"][k])
    return row["cells"][j]


def test_01_coursework_alone_saved_not_counted(env):
    r = cell(env, "B", "coursework", "30")
    assert r.status_code == 200, r.text
    p = prior(env, "B")
    assert p["coursework"] == 30 and p["ok"] is False
    assert level_cell(env, "B") is None
    d, f = explain(env, "B")
    assert f["prior_incomplete"]["severity"] == "high" and "السعي 30" in f["prior_incomplete"]["items"][0]
    assert any(c["note"].startswith("غير مسجّل") and not c["counted"] for c in d["courses"]) and "معرّفات للمبرمج" in d["report"]


def test_02_first_exam_completes_and_counts(env):
    assert cell(env, "B", "first_exam", "40").status_code == 200
    p = prior(env, "B")
    assert p["ok"] is True and p["total"] == 70 and p["first_exam"] == 40
    c = level_cell(env, "B")
    assert c and c.get("prior") and c["prior_total"] == 70


def test_03_failed_first_then_second_round(env):
    assert cell(env, "B", "first_exam", "5").status_code == 200
    c = level_cell(env, "B")  # لم ينجح من الدور الأول: يظهر «هـ» ويُحتسب كأي مقرر، وينتقل للدور الثاني
    assert prior(env, "B")["ok"] is False and c["state"] == "second" and c["letter"] == "هـ" and c["prior"] and c["points"] is None
    row = lambda rnd: next((x for x in requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={**env["P"], "round": rnd}, timeout=90).json()["rows"] if x["student_db_id"] == env["studs"]["B"]), None)
    assert row("first")["sem"]["label"] in ("دور ثانٍ", "إعادة", "فصل") and row("first")["sem"]["points"] is None
    r2 = row("second")
    assert r2 and any(x and x.get("prior") and x["state"] == "pending" for x in r2["cells"])  # بانتظار رصد الدور الثاني
    d, f = explain(env, "B")
    assert "prior_fail" in f and "prior_incomplete" not in f and any(x in d["verdict"] for x in ("دور ثانٍ", "إعادة", "فصل"))
    assert cell(env, "B", "second_exam", "60").status_code == 200
    p = prior(env, "B")
    assert p["ok"] is True and p["second_exam"] == 60
    assert level_cell(env, "B")["prior"]


def test_03b_explain_clean_student_and_scope(env):
    d, f = explain(env, "A")
    assert not any(k.startswith("prior") for k in f) and d["student"]["reg_no"] and d["summary"]["high"] == sum(1 for x in d["findings"] if x["severity"] == "high")
    assert requests.get(f"{API}/rc/student-explain", headers=env["h"], params={"student_db_id": "000000000000000000000000", "semester_id": env["sem"]}, timeout=60).status_code == 404


def test_04_rejects_enrolled_and_out_of_range(env):
    r = cell(env, "A", "coursework", "20")
    assert r.status_code == 400 and "مسجّل" in r.json()["detail"]
    assert cell(env, "B", "coursework", "500").status_code == 400


def test_05_clearing_all_deletes(env):
    for f in ("coursework", "first_exam", "second_exam"):
        assert cell(env, "B", f, "").status_code == 200
    assert prior(env, "B") is None


def test_06_excel_roundtrip_writes_prior(env):
    assert cell(env, "B", "coursework", "25").status_code == 200
    x = requests.get(f"{API}/rc/entry-sheet/export", headers=env["h"], params=env["P"], timeout=90)
    assert x.status_code == 200, x.text
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    ws = wb.active
    col = next(c for c in range(5, ws.max_column + 1) if str(ws.cell(1, c).value or "").strip() == "TEST_R1_C4")
    regs = {str(ws.cell(r, 2).value): r for r in range(3, ws.max_row + 1)}
    rb = regs[db.students.find_one({"_id": __import__("bson").ObjectId(env["studs"]["B"])})["student_id"]]
    rc = regs[db.students.find_one({"_id": __import__("bson").ObjectId(env["studs"]["C"])})["student_id"]]
    assert ws.cell(rb, col).value == 25 and ws.cell(rc, col).value == "—"
    ws.cell(rb, col + 1, 45)
    ws.cell(rc, col, 28)
    ws.cell(rc, col + 1, 50)
    buf = io.BytesIO()
    wb.save(buf)
    regc = next(k for k, v in regs.items() if v == rc)
    tr = lambda reg: requests.post(f"{API}/rc/entry-sheet/import", headers=env["h"], timeout=120, data={**env["P"], "commit": "false", "trace_reg": reg},
                                   files={"file": ("x.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}).json()["trace"]
    t = tr(regc)
    c4 = next(c for c in t["courses"] if c["course"] == "TEST_R1_C4")
    assert t["found"] and t["file_rows"] == 1 and c4["state"].startswith("غير مسجّل") and sum("يُحفظ" in x for x in c4["result"]) == 2, t
    t = tr("00000000")
    assert not t["found"] and t["file_rows"] == 0 and "غير موجود" in t["notes"][0]
    for commit in ("false", "true"):
        r = requests.post(f"{API}/rc/entry-sheet/import", headers=env["h"], timeout=120, data={**env["P"], "commit": commit},
                          files={"file": ("x.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert r.status_code == 200, r.text
        assert r.json()["stats"]["ok"] == 3 and r.json()["stats"]["skipped"] == 0, r.json()["stats"]
    assert sum("سابق" in x["field"] for x in r.json()["diffs"]) == 3
    assert prior(env, "B")["total"] == 70 and prior(env, "C")["total"] == 78
    assert level_cell(env, "C")["prior_total"] == 78


def test_07_wipe_clears_prior_and_undo_restores(env):
    info = requests.get(f"{API}/rc/entry-sheet/wipe", headers=env["h"], params=env["P"], timeout=90).json()
    r = requests.post(f"{API}/rc/entry-sheet/wipe", headers=env["h"], json={**env["P"], "confirm": info["word"]}, timeout=120)
    assert r.status_code == 200, r.text
    assert prior(env, "B") is None and prior(env, "C") is None and level_cell(env, "C") is None
    r = requests.post(f"{API}/rc/entry-sheet/wipe/{r.json()['wipe_id']}/undo", headers=env["h"], timeout=120)
    assert r.status_code == 200, r.text
    assert prior(env, "B")["total"] == 70 and prior(env, "C")["ok"] is True
    assert level_cell(env, "C")["prior_total"] == 78

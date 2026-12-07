# Results Center: round-1 hours-% decision (إعادة/فصل banner) on level-sheet API/export + configurable r1 thresholds (scoped)
import io
import os
import sys

import openpyxl
import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API


@pytest.fixture(scope="module")
def env():
    st = SD.seed()
    st["h"] = SD.login()
    yield st
    SD.cleanup(st)


def sheet(env, rnd="first"):
    r = requests.get(f"{API}/rc/level-sheet", headers=env["h"], params={"department_id": env["dep"], "level": 1, "semester_id": env["sem"], "round": rnd}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    inv = {v: k for k, v in env["studs"].items()}
    return d, {inv[x["student_db_id"]]: x for x in d["rows"]}


def dec(rows):
    return {k: (v["r1"] or {}).get("decision") if v["r1"] else "NONE" for k, v in rows.items()}


# --- default thresholds 50/75
def test_first_round_r1(env):
    d, rows = sheet(env)
    assert d["r1_rule"] == {"repeat_pct": 50, "dismiss_pct": 75}
    assert d["r1_counts"] == {"repeat": 2, "dismiss": 1}
    assert dec(rows) == {"A": "dismiss", "B": "repeat", "C": None, "D": None, "E": "repeat", "F": "NONE", "G": None}
    a = rows["A"]["r1"]
    assert a["failed_units"] == 8 and a["units"] == 10 and a["pct"] == 80 and a["label"] == "فصل"
    assert rows["B"]["r1"]["label"] == "إعادة" and rows["C"]["r1"]["pct"] == 50 and rows["C"]["r1"]["label"] is None


def test_existing_fields_unchanged(env):
    _, rows = sheet(env)
    states = {k: [(c or {}).get("state") for c in v["cells"]] for k, v in rows.items()}
    assert states["A"] == ["second", "second", "second", "pass"]
    assert states["G"] == ["second", "blocked", "pass", "pass"]
    assert states["F"] == ["second", "pass", "pending", "pass"]
    lab = {k: v["sem"]["label"] for k, v in rows.items()}
    assert lab == {"A": "دور ثانٍ", "B": "دور ثانٍ", "C": "دور ثانٍ", "D": None, "E": "دور ثانٍ", "F": "غير مكتمل", "G": "فصل"}
    assert rows["D"]["sem"]["gpa"] == 3.5 and rows["D"]["cum"]["gpa"] == 3.5 and rows["D"]["cum"]["label"] is None
    assert rows["A"]["cum"]["label"] == "دور ثانٍ"


@pytest.mark.parametrize("rnd", ["second", "exc"])
def test_later_rounds_keep_r1(env, rnd):
    d, rows = sheet(env, rnd)
    _, first = sheet(env)
    for k, v in rows.items():
        assert v["r1"] == first[k]["r1"], k
    assert "D" not in rows  # D passed everything → not in second round
    if rnd == "second":
        assert set(rows) == {"A", "B", "C", "E", "F", "G"}


@pytest.mark.parametrize("fmt", ["xlsx", "pdf"])
def test_export(env, fmt):
    r = requests.get(f"{API}/rc/level-sheet/export", headers=env["h"], params={"department_id": env["dep"], "level": 1, "semester_id": env["sem"], "fmt": fmt}, timeout=120)
    assert r.status_code == 200, r.text[:200]
    if fmt == "pdf":
        assert r.content[:4] == b"%PDF"
        return
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    vals = [str(c.value) for row in wb.active.iter_rows() for c in row if c.value]
    assert "TEST_R1_B (إعادة — رسوب 60.0% من الساعات)" in vals, [v for v in vals if "TEST_R1" in v]
    assert "TEST_R1_A (فصل — رسوب 80.0% من الساعات)" in vals
    assert "TEST_R1_C" in vals and "TEST_R1_D" in vals  # unflagged keep plain name


def _put(env, **kw):
    return requests.put(f"{API}/rc/settings", headers=env["h"], json={"faculty_id": SD.FAC, **kw}, timeout=60)


def test_faculty_invalid_r1_400(env):
    cur = requests.get(f"{API}/rc/settings", headers=env["h"], params={"faculty_id": SD.FAC}, timeout=60).json()
    body = {k: cur[k] for k in ("coursework_max", "coursework_pass_pct", "exam_pass_pct", "pass_mark", "second_cap", "exceptional_cap") if k in cur}
    for a, b in ((75, 50), (60, 60), (0, 50), (50, 101)):
        r = _put(env, **body, r1_repeat_pct=a, r1_dismiss_pct=b)
        assert r.status_code == 400, (a, b, r.text)
    after = requests.get(f"{API}/rc/settings", headers=env["h"], params={"faculty_id": SD.FAC}, timeout=60).json()
    assert after.get("r1_repeat_pct") == cur.get("r1_repeat_pct") and after.get("r1_dismiss_pct") == cur.get("r1_dismiss_pct")


def test_scoped_dep_and_level(env):
    cw_before = requests.get(f"{API}/rc/courses/{env['cids'][0]}/sheet", headers=env["h"], timeout=60).json()["rows"]
    # invalid scoped
    r = _put(env, department_id=env["dep"], custom_keys=["r1_repeat_pct"], r1_repeat_pct=80)  # inherits dismiss 75
    assert r.status_code == 400, r.text
    # dep scoped 40/70
    r = _put(env, department_id=env["dep"], custom_keys=["r1_repeat_pct", "r1_dismiss_pct"], r1_repeat_pct=40, r1_dismiss_pct=70)
    assert r.status_code == 200, r.text
    assert sorted(r.json()["custom_keys"]) == ["r1_dismiss_pct", "r1_repeat_pct"]
    g = requests.get(f"{API}/rc/settings", headers=env["h"], params={"faculty_id": SD.FAC, "department_id": env["dep"]}, timeout=60)
    assert g.status_code == 200 and g.json().get("r1_repeat_pct") == 40, g.text[:300]
    d, rows = sheet(env)
    assert d["r1_rule"] == {"repeat_pct": 40, "dismiss_pct": 70}
    assert dec(rows)["C"] == "repeat" and dec(rows)["A"] == "dismiss"
    # level scoped 55/59 overrides dep
    r = _put(env, department_id=env["dep"], level=1, custom_keys=["r1_repeat_pct", "r1_dismiss_pct"], r1_repeat_pct=55, r1_dismiss_pct=59)
    assert r.status_code == 200, r.text
    d, rows = sheet(env)
    assert d["r1_rule"] == {"repeat_pct": 55, "dismiss_pct": 59}
    assert dec(rows) == {"A": "dismiss", "B": "dismiss", "C": None, "D": None, "E": "dismiss", "F": "NONE", "G": None}
    assert d["r1_counts"] == {"repeat": 0, "dismiss": 3}
    # course-level results untouched by r1 settings
    cw_after = requests.get(f"{API}/rc/courses/{env['cids'][0]}/sheet", headers=env["h"], timeout=60).json()["rows"]
    pick = lambda rs: sorted((x["student_db_id"], x.get("total1"), x.get("pass1"), x.get("in_second"), x.get("eligible")) for x in rs)
    assert pick(cw_before) == pick(cw_after)
    # reset level & dep scopes
    assert _put(env, department_id=env["dep"], level=1, custom_keys=[]).status_code == 200
    assert _put(env, department_id=env["dep"], custom_keys=[]).status_code == 200
    d, _ = sheet(env)
    assert d["r1_rule"] == {"repeat_pct": 50, "dismiss_pct": 75}


def test_second_exam_does_not_change_r1(env):
    # B passes the second round in C1 → second-round cell changes, r1 (round-1 based) stays
    r = requests.put(f"{API}/rc/courses/{env['cids'][0]}/marks", headers=env["h"], json={"field": "second_exam", "marks": [{"student_db_id": env["studs"]["B"], "value": 90}]}, timeout=60)
    assert r.status_code == 200, r.text
    print("second_exam save:", r.json())
    _, rows = sheet(env, "second")
    assert rows["B"]["r1"]["decision"] == "repeat" and rows["B"]["r1"]["pct"] == 60
    if r.json().get("saved") == 1:
        assert rows["B"]["cells"][0]["state"] == "pass"

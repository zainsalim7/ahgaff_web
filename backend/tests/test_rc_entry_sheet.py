# Results center: level entry sheet (كشف رصد المستوى) — grid, save sync, export, import, permissions
import io
import os
import pytest
import requests
import openpyxl

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
DEP, LVL, SEM = "698e501d97fef774e66e93a9", 3, "6a21bee0ddb8d04530cf65f4"
P = {"department_id": DEP, "level": LVL, "semester_id": SEM}


def login(u, p):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"username": u, "password": p})
    if r.status_code != 200:
        return None
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {r.json().get('access_token') or r.json().get('token')}"
    return s


@pytest.fixture(scope="module")
def admin():
    s = login("admin", "admin123")
    if not s:
        pytest.skip("admin login failed")
    return s


@pytest.fixture(scope="module")
def grid(admin):
    r = admin.get(f"{BASE_URL}/api/rc/entry-sheet", params=P)
    assert r.status_code == 200, r.text
    return r.json()


# --- grid structure
def test_grid_structure(grid):
    assert len(grid["courses"]) == 3
    assert len(grid["rows"]) == 72
    c = grid["courses"][0]
    assert c["max"]["coursework"] == 40 and c["max"]["first_exam"] == 60
    r = grid["rows"][0]
    cell = next(iter(r["cells"].values()))
    for k in ("course_id", "coursework", "first_exam", "final", "blocks"):
        assert k in cell


def test_grid_filters(admin, grid):
    key = grid["courses"][1]["key"]
    r = admin.get(f"{BASE_URL}/api/rc/entry-sheet", params={**P, "course_key": key}).json()
    assert [c["key"] for c in r["courses"]] == [key]
    assert all(key in row["cells"] for row in r["rows"])
    if grid["sections"]:
        s = grid["sections"][0]
        r2 = admin.get(f"{BASE_URL}/api/rc/entry-sheet", params={**P, "section": s}).json()
        assert all(row["section"] == s for row in r2["rows"])


def test_grid_bad_dept(admin):
    r = admin.get(f"{BASE_URL}/api/rc/entry-sheet", params={**P, "department_id": "000000000000000000000000"})
    assert r.status_code == 400


# --- save + sync with single course sheet
def test_save_sync_and_eligibility(admin, grid):
    row = grid["rows"][0]
    key = grid["courses"][0]["key"]
    cell = row["cells"][key]
    cid, sid = cell["course_id"], row["student_db_id"]
    assert cell["blocks"]["first_exam"]  # blocked before coursework
    r = admin.put(f"{BASE_URL}/api/rc/courses/{cid}/marks", json={"field": "coursework", "marks": [{"student_db_id": sid, "value": "30"}]})
    assert r.status_code == 200 and r.json()["saved"] == 1, r.text
    c2 = admin.get(f"{BASE_URL}/api/rc/entry-sheet/course/{cid}").json()
    assert c2["key"] == key
    assert c2["cells"][sid]["coursework"] == 30
    assert c2["cells"][sid]["blocks"]["first_exam"] is None
    sheet = admin.get(f"{BASE_URL}/api/rc/courses/{cid}/sheet").json()
    srow = next(x for x in sheet["rows"] if x["student_db_id"] == sid)
    assert srow["coursework"] == 30
    r = admin.put(f"{BASE_URL}/api/rc/courses/{cid}/marks", json={"field": "first_exam", "marks": [{"student_db_id": sid, "value": "45"}]})
    assert r.json()["saved"] == 1
    g = admin.get(f"{BASE_URL}/api/rc/entry-sheet", params=P).json()
    gc = next(x for x in g["rows"] if x["student_db_id"] == sid)["cells"][key]
    assert gc["first_exam"] == 45 and gc["final"] == 75


def test_invalid_values_rejected(admin, grid):
    row = grid["rows"][1]
    cell = row["cells"][grid["courses"][0]["key"]]
    for v in ("999", "abc", "41"):
        r = admin.put(f"{BASE_URL}/api/rc/courses/{cell['course_id']}/marks", json={"field": "coursework", "marks": [{"student_db_id": row["student_db_id"], "value": v}]})
        assert r.status_code == 200 and r.json()["saved"] == 0 and r.json()["errors"], v


# --- export
def test_export_layout(admin, grid):
    r = admin.get(f"{BASE_URL}/api/rc/entry-sheet/export", params=P)
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    assert ws.title == "السعي والأدوار"
    assert ws.cell(1, 5).value == grid["courses"][0]["name"]
    assert [ws.cell(2, 5 + j).value for j in range(5)] == ["سعي", "دور أول", "دور ثان", "دور تصفية", "مجموع"]
    assert ws.max_row == 2 + 72
    assert any(str(m) == "E1:I1" for m in ws.merged_cells.ranges)
    key = grid["courses"][2]["key"]
    r2 = admin.get(f"{BASE_URL}/api/rc/entry-sheet/export", params={**P, "course_key": key})
    ws2 = openpyxl.load_workbook(io.BytesIO(r2.content)).active
    assert ws2.max_column == 9 and ws2.cell(1, 5).value == grid["courses"][2]["name"]


# --- import preview/commit
def _make_file(admin, fill):
    r = admin.get(f"{BASE_URL}/api/rc/entry-sheet/export", params=P)
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    fill(wb.active)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _imp(admin, content, commit):
    return admin.post(f"{BASE_URL}/api/rc/entry-sheet/import", data={**P, "commit": "true" if commit else "false"},
                      files={"file": ("x.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


def test_import_preview_and_commit(admin, grid):
    # row 3 (index 0) already has course1 cw=30, fe=45 (exists/unchanged); rows 4,5: new cw+fe; row 6 invalid; unknown reg row
    def fill(ws):
        ws.cell(3, 5).value = 35  # exists (30)
        ws.cell(3, 6).value = 45  # unchanged
        ws.cell(4, 10).value = 20  # course2 cw for row idx1
        ws.cell(4, 11).value = 50  # course2 first exam same file
        ws.cell(5, 15).value = 25  # course3 cw row idx2
        ws.cell(6, 5).value = 999  # rejected
        ws.cell(7, 5).value = None  # blank ignored
        ws.append([99, "99999999", "TEST_unknown", "", 10])
    content = _make_file(admin, fill)
    r = _imp(admin, content, False)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["preview"] is True
    st = d["stats"]
    print(d)
    assert st["exists"] == 1 and st["unchanged"] == 1 and st["ok"] == 3 and st["rejected"] == 1
    assert d["unknown_regs_count"] == 1 and d["matched_courses"] == 3 and d["unknown_courses"] == []
    # nothing saved on preview
    g = admin.get(f"{BASE_URL}/api/rc/entry-sheet", params=P).json()
    sid1 = grid["rows"][1]["student_db_id"]
    k2 = grid["courses"][1]["key"]
    assert next(x for x in g["rows"] if x["student_db_id"] == sid1)["cells"][k2]["coursework"] is None
    r = _imp(admin, content, True)
    assert r.status_code == 200
    assert r.json()["saved"] == 3, r.json()
    g = admin.get(f"{BASE_URL}/api/rc/entry-sheet", params=P).json()
    rows = {x["student_db_id"]: x for x in g["rows"]}
    k1 = grid["courses"][0]["key"]
    assert rows[grid["rows"][0]["student_db_id"]]["cells"][k1]["coursework"] == 30  # not overwritten
    assert rows[sid1]["cells"][k2]["coursework"] == 20 and rows[sid1]["cells"][k2]["first_exam"] == 50
    assert rows[grid["rows"][2]["student_db_id"]]["cells"][grid["courses"][2]["key"]]["coursework"] == 25


def test_import_bad_file(admin):
    r = _imp(admin, b"not an excel", False)
    assert r.status_code == 400


# --- permissions
def test_no_view_permission_forbidden():
    s = login("view_curr_user", "test1234")
    if not s:
        pytest.skip("view_curr_user login failed")
    assert s.get(f"{BASE_URL}/api/rc/entry-sheet", params=P).status_code == 403
    assert s.get(f"{BASE_URL}/api/rc/entry-sheet/export", params=P).status_code == 403


def test_unauthenticated():
    assert requests.get(f"{BASE_URL}/api/rc/entry-sheet", params=P).status_code in (401, 403)


# --- regression
def test_regression_level_sheet_and_courses(admin):
    assert admin.get(f"{BASE_URL}/api/rc/level-sheet", params=P).status_code == 200
    assert admin.get(f"{BASE_URL}/api/rc/courses", params=P).status_code == 200

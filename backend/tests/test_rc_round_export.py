# Results Center: per-round export of level entry sheet (Excel + PDF)
import io
import os

import openpyxl
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
Q = {"department_id": "698e501d97fef774e66e93a9", "level": 3, "semester_id": "6a21bee0ddb8d04530cf65f4"}


@pytest.fixture(scope="module")
def s():
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"username": "admin", "password": "admin123"})
    if r.status_code != 200:
        pytest.skip("login failed")
    j = r.json()
    ss = requests.Session()
    ss.headers["Authorization"] = f"Bearer {j.get('access_token') or j.get('token')}"
    return ss


def _get(s, **kw):
    return s.get(f"{BASE_URL}/api/rc/entry-sheet/export", params={**Q, **kw}, timeout=90)


@pytest.mark.parametrize("rnd", ["coursework", "first", "second", "exc"])
def test_round_xlsx(s, rnd):
    r = _get(s, round=rnd, fmt="xlsx")
    assert r.status_code == 200, r.text[:300]
    assert "spreadsheetml" in r.headers["content-type"]
    assert f"rc_{rnd}.xlsx" in r.headers.get("content-disposition", "")
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    assert "كشف درجات" in str(ws.cell(1, 1).value)
    assert ws.cell(3, 2).value == "رقم القيد"
    sub = [ws.cell(4, c).value for c in range(4, 8)]
    if rnd == "coursework":
        assert sub[0] == "السعي"
    else:
        assert sub[:2] == ["الدرجة", "المجموع"]
    last = [ws.cell(ws.max_row, c).value for c in range(1, 4)]
    assert any("عميد الكلية" in str(v) for v in last)


@pytest.mark.parametrize("rnd", ["coursework", "first", "second", "exc"])
def test_round_pdf(s, rnd):
    r = _get(s, round=rnd, fmt="pdf")
    assert r.status_code == 200, r.text[:300]
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.content[:4] == b"%PDF"
    assert len(r.content) > 2000


def test_invalid_round(s):
    r = _get(s, round="bogus", fmt="xlsx")
    assert r.status_code == 400


def test_no_round_full_export(s):
    r = _get(s)
    assert r.status_code == 200
    assert "rc_entry_sheet.xlsx" in r.headers.get("content-disposition", "")
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    assert ws.title == "السعي والأدوار"
    assert ws.cell(1, 2).value == "رقم القيد"
    assert ws.cell(2, 5).value == "سعي"


def test_coursework_rows_count_matches_sheet(s):
    d = s.get(f"{BASE_URL}/api/rc/entry-sheet", params=Q).json()
    home = [r for r in d["rows"] if not r["guest"]]
    ws = openpyxl.load_workbook(io.BytesIO(_get(s, round="coursework").content)).active
    data_rows = [r for r in ws.iter_rows(min_row=5, values_only=True) if isinstance(r[0], int)]
    assert len(data_rows) == len(home)


def test_unauthenticated():
    r = requests.get(f"{BASE_URL}/api/rc/entry-sheet/export", params={**Q, "round": "first"})
    assert r.status_code in (401, 403)

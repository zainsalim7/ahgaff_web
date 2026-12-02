# Results Center: level result sheet per round (first/second/exc) API + cell/label logic
import io
import os
import sys

import openpyxl
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
Q = {"department_id": "698e501d97fef774e66e93a9", "level": 3, "semester_id": "6a21bee0ddb8d04530cf65f4"}
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))


@pytest.fixture(scope="module")
def s():
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"username": "admin", "password": "admin123"})
    if r.status_code != 200:
        pytest.skip("login failed")
    j = r.json()
    ss = requests.Session()
    ss.headers["Authorization"] = f"Bearer {j.get('access_token') or j.get('token')}"
    return ss


# --- API: level-sheet per round
@pytest.mark.parametrize("rnd", ["first", "second", "exc"])
def test_level_sheet_round(s, rnd):
    r = s.get(f"{BASE_URL}/api/rc/level-sheet", params={**Q, "round": rnd}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    assert isinstance(d["courses"], list) and isinstance(d["rows"], list)
    for row in d["rows"]:
        for c in row["cells"]:
            if c:
                assert c["state"] in ("pass", "second", "pending", "blocked", "exc", "failed")
        assert row["sem"]["label"] in (None, "غير مكتمل", "فصل", "إعادة", "دور ثانٍ", "تصفية", "راسب")


def test_level_sheet_default_is_first(s):
    a = s.get(f"{BASE_URL}/api/rc/level-sheet", params=Q, timeout=90).json()
    b = s.get(f"{BASE_URL}/api/rc/level-sheet", params={**Q, "round": "first"}, timeout=90).json()
    assert a == b


def test_second_subset_of_first(s):
    f = s.get(f"{BASE_URL}/api/rc/level-sheet", params={**Q, "round": "first"}, timeout=90).json()
    sec = s.get(f"{BASE_URL}/api/rc/level-sheet", params={**Q, "round": "second"}, timeout=90).json()
    exc = s.get(f"{BASE_URL}/api/rc/level-sheet", params={**Q, "round": "exc"}, timeout=90).json()
    # الأول: المؤهلون فقط · الثاني: من عليه دور ثانٍ فقط (قد لا يكون مؤهلاً للأول، كالدور الثاني بالغياب أو السعي)
    assert all(any(c and c["state"] != "blocked" for c in r["cells"]) for r in f["rows"])
    assert {r["student_db_id"] for r in exc["rows"]} <= {r["student_db_id"] for r in sec["rows"]} | {r["student_db_id"] for r in f["rows"]}
    print("counts first/second/exc:", len(f["rows"]), len(sec["rows"]), len(exc["rows"]))


@pytest.mark.parametrize("ep", ["/api/rc/level-sheet", "/api/rc/level-sheet/export"])
def test_invalid_round_400(s, ep):
    r = s.get(f"{BASE_URL}{ep}", params={**Q, "round": "bogus"}, timeout=90)
    assert r.status_code == 400


@pytest.mark.parametrize("rnd", ["first", "second", "exc"])
@pytest.mark.parametrize("fmt", ["xlsx", "pdf"])
def test_level_export(s, rnd, fmt):
    r = s.get(f"{BASE_URL}/api/rc/level-sheet/export", params={**Q, "round": rnd, "fmt": fmt}, timeout=120)
    assert r.status_code == 200, r.text[:200]
    if fmt == "pdf":
        assert r.content[:4] == b"%PDF"
    else:
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        txt = " ".join(str(c.value) for row in wb.active.iter_rows(max_row=4) for c in row if c.value)
        print(rnd, txt[:150])
        assert {"first": "الأول", "second": "الثاني", "exc": "التصفية"}[rnd] in txt


def test_unauth_401():
    r = requests.get(f"{BASE_URL}/api/rc/level-sheet", params=Q, timeout=30)
    assert r.status_code in (401, 403)


# --- Unit: _lcell / _llabel
def _rc():
    try:
        from routes import results_center as R
    except Exception as e:  # pragma: no cover
        pytest.skip(f"import failed: {e}")
    return R


def _r(**kw):
    base = {"att_outcome": None, "att_ok": True, "pass1": False, "total1": None, "in_second": False, "pass2": None, "final2": None,
            "in_exc": False, "pass3": None, "final3": None}
    return {**base, **kw}


def test_lcell_states():
    R = _rc()
    assert R._lcell(_r(att_outcome="dismiss", att_ok=False), 3, "first")["letter"] == "هـ"
    assert R._lcell(_r(att_outcome="dismiss", att_ok=False), 3, "first")["att"] == "dismiss"
    assert R._lcell(_r(att_outcome="repeat", att_ok=False), 3, "first")["att"] == "repeat"
    assert R._lcell(_r(pass1=True, total1=80), 3, "first")["state"] == "pass"
    assert R._lcell(_r(), 3, "first")["state"] == "pending"
    assert R._lcell(_r(in_second=True), 3, "first")["state"] == "second"
    assert R._lcell(_r(in_second=True, pass2=True, final2=60), 3, "second")["state"] == "pass"
    assert R._lcell(_r(in_second=True, pass2=False), 3, "second")["state"] == "failed"
    assert R._lcell(_r(in_second=True, pass2=False, in_exc=True), 3, "second")["state"] == "exc"
    assert R._lcell(_r(in_second=True, pass2=False, in_exc=True, pass3=True, final3=55), 3, "exc")["state"] == "pass"
    assert R._lcell(_r(in_second=True, pass2=False, in_exc=True, pass3=False), 3, "exc")["state"] == "failed"


def test_llabel():
    R = _rc()
    c = lambda st, att=None: {"state": st, "letter": "هـ", "att": att}
    assert R._llabel([c("pass")]) is None
    assert R._llabel([c("pass"), c("second")]) == "دور ثانٍ"
    assert R._llabel([c("blocked", "dismiss")]) == "فصل"
    assert R._llabel([c("blocked", "repeat")]) == "إعادة"
    assert R._llabel([c("exc")]) == "تصفية"
    assert R._llabel([c("failed")]) == "راسب"
    assert R._llabel([c("pending")]) == "غير مكتمل"
    # priority observation: dismissed + pending -> what label?
    print("dismiss+pending label:", R._llabel([c("blocked", "dismiss"), c("pending")]))

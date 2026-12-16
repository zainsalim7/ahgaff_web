# Level entry sheet: Excel import overwrites differing marks (with diff preview) + level-wide wipe with undo
import io
import os
import sys

import openpyxl
import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402

API = SD.API
XL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(scope="module")
def env():
    st = SD.seed()
    st["h"] = SD.login()
    st["p"] = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
    yield st
    SD.db.rc_level_wipes.delete_many({"key": f"{st['dep']}|1|{st['sem']}"})
    SD.cleanup(st)


def grid(env):
    r = requests.get(f"{API}/rc/entry-sheet", headers=env["h"], params=env["p"], timeout=60)
    assert r.status_code == 200, r.text
    return r.json()


def marks(env):
    return {(r["reg_no"], k, f): c[f] for r in grid(env)["rows"] for k, c in r["cells"].items() for f in ("coursework", "first_exam", "second_exam", "exceptional_exam")}


def imp(env, content, commit):
    return requests.post(f"{API}/rc/entry-sheet/import", headers=env["h"], data={**env["p"], "commit": "true" if commit else "false"}, files={"file": ("x.xlsx", content, XL)}, timeout=90)


def test_import_overwrites_with_diff(env):
    r = requests.get(f"{API}/rc/entry-sheet/export", headers=env["h"], params=env["p"], timeout=60)
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws = wb.worksheets[0]
    hdr = next(i for i in range(1, 8) if any("سعي" in str(c.value or "") for c in ws[i]))
    # first course block: find its «سعي» column then the next column (دور أول, possibly on the row below)
    cw = next(c.column for c in ws[hdr] if "سعي" in str(c.value or ""))
    row = next(i for i in range(hdr + 1, ws.max_row + 1) if isinstance(ws.cell(i, cw + 1).value, (int, float)))
    old = ws.cell(row, cw + 1).value
    new = old - 1
    ws.cell(row, cw + 1).value = new
    buf = io.BytesIO(); wb.save(buf)
    before = marks(env)
    d = imp(env, buf.getvalue(), False).json()
    assert d["preview"] is True and d["stats"]["changed"] == 1 and d["stats"]["ok"] == 0, d
    assert len(d["diffs"]) == 1 and d["diffs"][0]["old"] == old and d["diffs"][0]["new"] == new
    assert marks(env) == before
    d = imp(env, buf.getvalue(), True).json()
    assert d["saved"] == 1, d
    after = marks(env)
    assert sum(1 for k in after if after[k] != before[k]) == 1 and new in [after[k] for k in after if after[k] != before[k]]
    assert imp(env, buf.getvalue(), False).json()["stats"]["changed"] == 0


def test_wipe_and_undo(env):
    before = marks(env)
    filled = sum(v is not None for v in before.values())
    info = requests.get(f"{API}/rc/entry-sheet/wipe", headers=env["h"], params=env["p"], timeout=60).json()
    assert info["filled"] == filled > 0 and info["can"] is True and info["last"] is None
    assert requests.post(f"{API}/rc/entry-sheet/wipe", headers=env["h"], json={**env["p"], "confirm": "x"}, timeout=60).status_code == 400
    assert marks(env) == before
    r = requests.post(f"{API}/rc/entry-sheet/wipe", headers=env["h"], json={**env["p"], "confirm": "مسح"}, timeout=120)
    n = r.json()["cleared"]  # السعي المقفل في بيانات الاختبار لا يُمسح
    assert r.status_code == 200 and n > 0 and n + len(r.json()["errors"]) == filled, r.text
    assert sum(v is not None for v in marks(env).values()) == filled - n
    last = requests.get(f"{API}/rc/entry-sheet/wipe", headers=env["h"], params=env["p"], timeout=60).json()["last"]
    assert last["cleared"] == n and last["undone"] is False
    u = requests.post(f"{API}/rc/entry-sheet/wipe/{last['id']}/undo", headers=env["h"], timeout=120)
    assert u.status_code == 200 and u.json()["restored"] == n and not u.json()["skipped"], u.text
    assert marks(env) == before
    assert requests.post(f"{API}/rc/entry-sheet/wipe/{last['id']}/undo", headers=env["h"], timeout=60).status_code == 400


def test_wipe_needs_permission(env):
    r = requests.post(f"{API}/auth/login", json={"username": "1001", "password": "test1234"}, timeout=30)
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert requests.post(f"{API}/rc/entry-sheet/wipe", headers=h, json={**env["p"], "confirm": "مسح"}, timeout=60).status_code == 403

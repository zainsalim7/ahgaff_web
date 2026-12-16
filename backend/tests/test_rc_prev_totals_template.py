# Prior cumulative totals: downloadable fill-in template (reg no + name) round-trips through the import; legacy 3-column file still works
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
    SD.db.rc_prev_totals.delete_many({"semester_id": st["sem"]})
    SD.cleanup(st)


def imp(env, content, commit):
    return requests.post(f"{API}/rc/prev-totals/import", headers=env["h"], data={**env["p"], "commit": "true" if commit else "false"}, files={"file": ("t.xlsx", content, XL)}, timeout=90).json()


def template(env):
    r = requests.get(f"{API}/rc/prev-totals/template", headers=env["h"], params=env["p"], timeout=60)
    assert r.status_code == 200, r.text
    return openpyxl.load_workbook(io.BytesIO(r.content))


def test_template_roundtrip(env):
    wb = template(env)
    ws = wb.active
    rows = list(ws.iter_rows(min_row=2))
    assert [c.value for c in ws[1]][:2] == ["رقم القيد", "اسم الطالب"] and len(rows) == len(env["studs"]) and all(r[1].value and r[2].value is None for r in rows)
    rows[0][2].value, rows[0][3].value = 120.5, 40
    rows[1][2].value, rows[1][3].value = "x", 10
    buf = io.BytesIO(); wb.save(buf)
    d = imp(env, buf.getvalue(), False)
    assert d["counts"] == {"ok": 1, "rejected": 1} and len(d["rows"]) == 2, d
    assert imp(env, buf.getvalue(), True)["counts"]["ok"] == 1
    saved = SD.db.rc_prev_totals.find_one({"semester_id": env["sem"], "reg_no": str(rows[0][0].value)})
    assert saved["points"] == 120.5 and saved["units"] == 40
    again = [r for r in template(env).active.iter_rows(min_row=2, values_only=True) if str(r[0]) == str(rows[0][0].value)][0]
    assert again[2] == 120.5 and again[3] == 40


def test_legacy_three_columns(env):
    reg = next(iter(SD.db.students.find({"_id": {"$in": [__import__("bson").ObjectId(x) for x in env["studs"].values()]}}, {"student_id": 1})))["student_id"]
    wb = openpyxl.Workbook()
    wb.active.append(["رقم القيد", "النقاط", "الوحدات"])
    wb.active.append([reg, 90, 30])
    buf = io.BytesIO(); wb.save(buf)
    d = imp(env, buf.getvalue(), False)
    assert d["counts"] == {"ok": 1, "rejected": 0} and d["rows"][0]["points"] == "90"

"""تخصيص لائحة الدرجات لقسم أو لمستوى داخل قسم — البنود المختارة فقط، والأخص يغلب"""
import os

import pytest
import requests

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
FAC, DEP, CID = "698e4fb497fef774e66e93a6", "698e501d97fef774e66e93a9", "698f0000d803b27aab0120af"


@pytest.fixture(scope="module")
def A():
    h = {"Authorization": f"Bearer {requests.post(f'{API}/auth/login', json={'username': 'admin', 'password': 'admin123'}).json()['access_token']}"}
    yield h
    for lv in (None, 3):
        requests.put(f"{API}/rc/settings", json={"faculty_id": FAC, "department_id": DEP, "level": lv, "custom_keys": []}, headers=h)


def _get(A, **p):
    return requests.get(f"{API}/rc/settings", params={"faculty_id": FAC, **p}, headers=A).json()


def test_scoped_inherit_and_precedence(A):
    fac = _get(A)
    r = requests.put(f"{API}/rc/settings", json={"faculty_id": FAC, "department_id": DEP, "custom_keys": ["pass_mark"], "pass_mark": 55, "second_cap": 99}, headers=A)
    assert r.status_code == 200, r.text
    d = _get(A, department_id=DEP)
    assert d["pass_mark"] == 55 and d["custom_keys"] == ["pass_mark"] and d["second_cap"] == fac["second_cap"]  # غير المختار لا يُحفظ
    r = requests.put(f"{API}/rc/settings", json={"faculty_id": FAC, "department_id": DEP, "level": 3, "custom_keys": ["coursework_pass_pct", "grade_scale"],
                                                  "coursework_pass_pct": 35, "grade_scale": [{"min": 85, "label": "ممتاز"}, {"min": 50, "label": "مقبول"}, {"min": 0, "label": "ضعيف"}]}, headers=A)
    assert r.status_code == 200, r.text
    lv = _get(A, department_id=DEP, level=3)
    assert lv["coursework_pass_pct"] == 35 and lv["pass_mark"] == 55 and lv["inherited"]["pass_mark"] == 55 and lv["inherited_from"] == "تخصيص القسم"
    other = _get(A, department_id=DEP, level=1)
    assert other["pass_mark"] == 55 and other["coursework_pass_pct"] == fac["coursework_pass_pct"]
    # كشف المقرر (مستوى 3 في القسم) يستخدم اللائحة النافذة
    sh = requests.get(f"{API}/rc/courses/{CID}/sheet", headers=A).json()
    assert sh["settings"]["pass_mark"] == 55 and sh["settings"]["coursework_pass_pct"] == 35 and sh["settings"]["grade_scale"][0]["min"] == 85
    # لائحة الكلية لم تتغير
    assert _get(A)["pass_mark"] == fac["pass_mark"]
    assert any(c["level"] == 3 for c in _get(A)["customs"])


def test_scoped_validation(A):
    assert requests.put(f"{API}/rc/settings", json={"faculty_id": FAC, "department_id": DEP, "custom_keys": ["pass_mark"], "pass_mark": 0}, headers=A).status_code == 400
    assert requests.put(f"{API}/rc/settings", json={"faculty_id": "000000000000000000000000", "department_id": DEP, "custom_keys": []}, headers=A).status_code == 400


def test_clear_returns_to_parent(A):
    fac = _get(A)
    for lv in (3, None):
        assert requests.put(f"{API}/rc/settings", json={"faculty_id": FAC, "department_id": DEP, "level": lv, "custom_keys": []}, headers=A).status_code == 200
    sh = requests.get(f"{API}/rc/courses/{CID}/sheet", headers=A).json()
    assert sh["settings"]["pass_mark"] == fac["pass_mark"] and sh["settings"]["coursework_pass_pct"] == fac["coursework_pass_pct"]

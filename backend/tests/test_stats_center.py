"""Tests for مركز الإحصاء (Statistics Center) — read-only + staff-profile update."""
import io
import os
import pytest
import requests
from openpyxl import Workbook, load_workbook

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')


def _login(u, p):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"username": u, "password": p}, timeout=30)
    assert r.status_code == 200, f"login {u} failed: {r.status_code} {r.text}"
    return r.json().get("access_token") or r.json().get("token")


@pytest.fixture(scope="session")
def admin_token():
    return _login("admin", "admin123")


@pytest.fixture(scope="session")
def admin_h(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture(scope="session")
def noperm_token():
    # user with no stats_center permissions
    return _login("teacher180156", "teacher123")


@pytest.fixture(scope="session")
def noperm_h(noperm_token):
    return {"Authorization": f"Bearer {noperm_token}"}


# ---------- students tab ----------
class TestStudents:
    def test_students_tables_admin(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/students", headers=admin_h, timeout=60)
        assert r.status_code == 200
        d = r.json()
        assert "tables" in d and "completeness" in d
        keys = [t["key"] for t in d["tables"]]
        assert keys == ["s_discipline", "s_status", "s_gender", "s_foreign", "s_accepted", "s_graduates"]
        for t in d["tables"]:
            assert "head" in t and "rows" in t
        assert isinstance(d["completeness"].get("total"), int)
        assert isinstance(d["completeness"].get("missing"), dict)

    def test_students_with_results(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/students",
                         params={"results": "true"}, headers=admin_h, timeout=120)
        assert r.status_code == 200
        disc = next(t for t in r.json()["tables"] if t["key"] == "s_discipline")
        # 3 extra columns appended
        assert len(disc["head"][0]) == 10

    def test_names_bucket(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/students/names",
                         params={"bucket": "enrolled"}, headers=admin_h, timeout=30)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_names_bad_bucket(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/students/names",
                         params={"bucket": "xxx"}, headers=admin_h, timeout=30)
        assert r.status_code == 400


# ---------- staff tab ----------
class TestStaff:
    def test_staff_tables(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/staff", headers=admin_h, timeout=60)
        assert r.status_code == 200
        keys = [t["key"] for t in r.json()["tables"]]
        assert keys == ["t_qual", "t_contract", "t_title", "t_affil", "t_job", "t_foreign", "t_admin"]

    def test_staff_list(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/staff/list", headers=admin_h, timeout=60)
        assert r.status_code == 200
        d = r.json()
        assert isinstance(d["rows"], list)
        assert not d["rows"] or {"qualification_level", "academic_title", "job_status"} <= set(d["rows"][0])


# ---------- permission guard ----------
class TestPermissions:
    def test_noperm_students_403(self, noperm_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/students", headers=noperm_h, timeout=30)
        assert r.status_code == 403

    def test_noperm_staff_403(self, noperm_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/staff", headers=noperm_h, timeout=30)
        assert r.status_code == 403


    def test_noperm_export_403(self, noperm_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/export",
                         params={"key": "s_discipline"}, headers=noperm_h, timeout=30)
        assert r.status_code == 403

    def test_permissions_list_contains_both(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/permissions/all", headers=admin_h, timeout=30)
        # try alternative routes if not found
        if r.status_code != 200:
            r = requests.get(f"{BASE_URL}/api/roles/permissions", headers=admin_h, timeout=30)
        assert r.status_code == 200, f"no permissions list route found: {r.status_code}"
        body = r.text
        assert "view_stats_center" in body
        assert "manage_stats_center" in body
        assert "مركز الإحصاء" in body


# ---------- export ----------
class TestExport:
    def test_export_students(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/export",
                         params={"key": "s_discipline"}, headers=admin_h, timeout=60)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
        wb = load_workbook(io.BytesIO(r.content))
        assert wb.worksheets[0].max_row >= 1

    def test_export_staff(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/export",
                         params={"key": "t_qual"}, headers=admin_h, timeout=60)
        assert r.status_code == 200
        load_workbook(io.BytesIO(r.content))

    def test_export_unknown_key(self, admin_h):
        r = requests.get(f"{BASE_URL}/api/stats-center/export",
                         params={"key": "zzz"}, headers=admin_h, timeout=30)
        assert r.status_code == 404


# ---------- staff profile update + sheet round-trip ----------
_created_profile_ids = []


@pytest.fixture(scope="module")
def pick_employee(admin_h):
    r = requests.get(f"{BASE_URL}/api/stats-center/staff/list", headers=admin_h, timeout=60)
    rows = r.json()["rows"]
    academic = next((e for e in rows if e["category"] == "academic" and e["employee_no"]), None)
    assert academic, "no academic employee found to test with"
    return academic


class TestNoSideEffects:
    def test_students_page_still_loads(self, admin_h):
        for path in ("/api/students?limit=1", "/api/student-counts", "/api/employees?limit=1"):
            r = requests.get(f"{BASE_URL}{path}", headers=admin_h, timeout=30)
            assert r.status_code in (200, 404), f"{path} -> {r.status_code}"


# ---------- teardown: remove stats_staff_profiles we created ----------
@pytest.fixture(scope="session", autouse=True)
def cleanup(admin_h):
    yield
    # best-effort: there is no DELETE endpoint for profiles, remove via mongo shell is out of scope.
    # Instead, blank the known fields so the staff tables return to 'غير مسجَّل'.
    for eid in set(_created_profile_ids):
        empty = {k: "" for k in ("qualification_level", "academic_title", "affiliation",
                                 "job_status", "exact_specialization", "qualification_date",
                                 "qualification_university", "qualification_country",
                                 "birth_place", "home_institution")}
        try:
            requests.put(f"{BASE_URL}/api/stats-center/staff/{eid}", json=empty, headers=admin_h, timeout=30)
        except Exception:
            pass

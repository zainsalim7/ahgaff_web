"""Isolation test: non-admin user cannot see TEST_ council or its sessions/pdf"""
import os, requests, pytest

BASE = os.environ.get('REACT_APP_BACKEND_URL', 'https://schedule-hub-272.preview.emergentagent.com').rstrip('/')

def _tok(u, p):
    r = requests.post(f"{BASE}/api/auth/login", json={"username": u, "password": p}, timeout=15)
    assert r.status_code == 200, r.text
    return r.json().get("token") or r.json().get("access_token")

def test_isolation():
    admin_tok = _tok("admin", "admin123")
    other_tok = _tok("Salim", "test1234")  # Dean - not member of TEST_ council
    ah = {"Authorization": f"Bearer {admin_tok}"}
    oh = {"Authorization": f"Bearer {other_tok}"}

    # Find TEST_ council with sessions via admin
    r = requests.get(f"{BASE}/api/meetings/councils", headers=ah, timeout=15)
    assert r.status_code == 200
    test_councils = [c for c in r.json().get("items", []) if c["name"].startswith("TEST_")]
    assert test_councils, "No TEST_ council found"
    cid = test_councils[0]["id"]
    print(f"Admin sees TEST_ council: {cid}")

    # Get sessions
    r = requests.get(f"{BASE}/api/meetings/councils/{cid}/sessions", headers=ah, timeout=15)
    assert r.status_code == 200
    sessions = r.json().get("items", [])
    assert sessions, "No sessions"
    sid = sessions[0]["id"]

    # Non-admin should NOT list this council
    r = requests.get(f"{BASE}/api/meetings/councils", headers=oh, timeout=15)
    assert r.status_code == 200
    other_councils = [c for c in r.json().get("items", []) if c["id"] == cid]
    assert not other_councils, f"Isolation BREACH: non-admin saw TEST_ council: {other_councils}"
    print("Non-admin does NOT see TEST_ council ✓")

    # 403 on sessions list
    r = requests.get(f"{BASE}/api/meetings/councils/{cid}/sessions", headers=oh, timeout=15)
    assert r.status_code == 403, f"Expected 403, got {r.status_code}: {r.text[:200]}"
    print("sessions list 403 ✓")

    # 403 on single session
    r = requests.get(f"{BASE}/api/meetings/sessions/{sid}", headers=oh, timeout=15)
    assert r.status_code == 403
    print("session detail 403 ✓")

    # 403 on PDF
    r = requests.get(f"{BASE}/api/meetings/sessions/{sid}/pdf", headers=oh, timeout=15)
    assert r.status_code == 403
    print("session PDF 403 ✓")

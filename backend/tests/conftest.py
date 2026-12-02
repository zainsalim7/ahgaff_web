"""يضمن وجود توقيع وختم شؤون الموظفين (شرط إرسال عقود الموظفين) أثناء الاختبارات ثم يعيد الإعداد كما كان"""
import os

import pytest


@pytest.fixture(scope="session", autouse=True)
def hr_first_party():
    import requests
    from vp_sig import sig_payload
    base = os.environ.get("REACT_APP_BACKEND_URL")
    if not base:
        yield
        return
    api = base.rstrip("/") + "/api/hr/contracts"
    try:
        r = requests.post(base.rstrip("/") + "/api/auth/login", json={"username": "admin", "password": "admin123"}, timeout=20)
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        st = requests.get(f"{api}/settings", headers=h, timeout=20).json()["settings"]
    except Exception:
        yield
        return
    prev = {k: st.get(k) or "" for k in ("signatory_signature_id", "college_stamp_id")}
    if not all(prev.values()):
        for kind in ("signature", "stamp"):
            requests.post(f"{api}/settings/first-party/{kind}", json={"image": sig_payload()["signature"]}, headers=h, timeout=20)
    yield
    if not all(prev.values()):
        from pymongo import MongoClient
        MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]].hr_contract_settings.update_one({"_id": "main"}, {"$set": prev})

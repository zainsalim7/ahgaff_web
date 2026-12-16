# HR contract settings isolated per org unit: each scoped manager edits only its own unit's settings/signature/stamp
import base64
import io
import os
import uuid

import pytest
import requests
from bson import ObjectId
from PIL import Image
from pymongo import MongoClient


def _env(path, key):
    for line in open(path):
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"')


API = (os.environ.get("REACT_APP_BACKEND_URL") or _env("/app/frontend/.env", "REACT_APP_BACKEND_URL")).rstrip("/") + "/api"
MDB = MongoClient(_env("/app/backend/.env", "MONGO_URL"))[_env("/app/backend/.env", "DB_NAME")]
U1, U2 = "6ab3ec870186d4c5e32749a6", "6ab3ec870186d4c5e32749a5"
SUF = uuid.uuid4().hex[:6]
BODY = {"first_party_org": "TEST جهة 1", "first_party_name": "TEST ممثل", "first_party_title": "مدير", "currency": "ريال يمني", "letterhead_id": "", "default_pay_method": ""}


def login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def png():
    b = io.BytesIO()
    Image.new("RGBA", (40, 20), (0, 0, 0, 255)).save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


@pytest.fixture(scope="module")
def ctx():
    admin = login("admin", "admin123")
    main = MDB.hr_contract_settings.find_one({"_id": "main"})
    c = {"admin": admin, "users": []}
    for key, unit in (("a", U1), ("b", U2)):
        name = f"TEST_hcs_{key}_{SUF}"
        r = requests.post(f"{API}/users", headers=admin, json={"username": name, "password": "test1234", "full_name": name, "role": "custom", "permissions": ["hr_manage_contracts"]}, timeout=30)
        assert r.status_code == 200, r.text
        c["users"].append(r.json()["id"])
        assert requests.put(f"{API}/hr/users/{r.json()['id']}/scope", headers=admin, json={"hr_scope": "UNITS", "hr_scope_unit_ids": [unit]}, timeout=30).status_code == 200
        c[key] = login(name, "test1234")
    yield c
    MDB.hr_contract_settings.delete_many({"_id": {"$in": [U1, U2]}})
    MDB.hr_assets.delete_many({"by_id": {"$in": c["users"]}})
    assert MDB.hr_contract_settings.find_one({"_id": "main"}) == main
    for uid in c["users"]:
        requests.delete(f"{API}/users/{uid}", headers=admin, timeout=30)
        MDB.users.delete_one({"_id": ObjectId(uid)})


def get(h, unit=""):
    return requests.get(f"{API}/hr/contracts/settings", headers=h, params={"unit_id": unit} if unit else {}, timeout=30)


def test_scoped_default_is_own_unit_and_inherited(ctx):
    d = get(ctx["a"]).json()
    assert d["owner"] == U1 and d["own"] is False and U1 in [o["id"] for o in d["owners"]] and "main" not in [o["id"] for o in d["owners"]]
    assert d["settings"]["signatory_signature_id"] == "" and d["settings"]["first_party_name"] == ""
    assert get(ctx["a"], U2).status_code == 403 and get(ctx["a"], "main").status_code == 403


def test_save_and_upload_isolated(ctx):
    main = MDB.hr_contract_settings.find_one({"_id": "main"})
    assert requests.put(f"{API}/hr/contracts/settings", headers=ctx["a"], params={"unit_id": U2}, json=BODY, timeout=30).status_code == 403
    assert requests.put(f"{API}/hr/contracts/settings", headers=ctx["a"], json=BODY, timeout=30).status_code == 200
    r = requests.post(f"{API}/hr/contracts/settings/first-party/signature", headers=ctx["a"], json={"image": png()}, timeout=30)
    assert r.status_code == 200, r.text
    d = get(ctx["a"]).json()
    assert d["own"] is True and d["settings"]["first_party_org"] == "TEST جهة 1" and d["settings"]["signatory_signature_id"] == r.json()["id"]
    assert requests.post(f"{API}/hr/contracts/settings/first-party/stamp", headers=ctx["a"], params={"unit_id": U2}, json={"image": png()}, timeout=30).status_code == 403
    b = get(ctx["b"]).json()
    assert b["owner"] == U2 and b["own"] is False and b["settings"]["first_party_org"] != "TEST جهة 1" and b["settings"]["signatory_signature_id"] == ""
    assert MDB.hr_contract_settings.find_one({"_id": "main"}) == main


def test_admin_sees_general_and_units(ctx):
    d = get(ctx["admin"]).json()
    assert d["owner"] == "main" and d["own"] is True and d["owners"][0]["id"] == "main"
    assert get(ctx["admin"], U1).json()["settings"]["first_party_org"] == "TEST جهة 1"


def test_resolution_for_employee(ctx):
    import asyncio
    import sys
    sys.path.insert(0, "/app/backend/backend")
    from motor.motor_asyncio import AsyncIOMotorClient
    from routes import hr_contracts as HC

    async def go():
        db = AsyncIOMotorClient(_env("/app/backend/.env", "MONGO_URL"))[_env("/app/backend/.env", "DB_NAME")]
        child = await db.org_units.find_one({"parent_id": U1})
        return (await HC.owner_of_unit(db, U1), await HC.owner_of_unit(db, U2), await HC.owner_of_unit(db, str(child["_id"])) if child else U1, await HC.owner_of_unit(db, ""))
    assert asyncio.run(go()) == (U1, "main", U1, "main")

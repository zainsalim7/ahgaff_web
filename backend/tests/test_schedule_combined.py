"""قالب الشعب المتجاورة: القائمة و PDF و Excel لقسم له جدول (قراءة فقط)"""
import io
import os

import requests
from openpyxl import load_workbook
from pymongo import MongoClient

API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
ORDER = ["السبت", "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة"]


def test_combined_export():
    tok = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()
    h = {"Authorization": "Bearer " + (tok.get("access_token") or tok.get("token"))}
    g, p = [], {}
    for fid, did in {(s["faculty_id"], s["department_id"]) for s in db.weekly_schedule.find({"faculty_id": {"$nin": [None, ""]}, "department_id": {"$nin": [None, ""]}}, {"faculty_id": 1, "department_id": 1})}:
        p = {"faculty_id": fid, "department_id": did}
        g = requests.get(f"{API}/weekly-schedule/export-combined/groups", headers=h, params=p).json()
        if g:
            break
    assert g and all(":" in x["key"] for x in g)
    r = requests.get(f"{API}/weekly-schedule/export-combined/pdf", headers=h, params=p)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    r = requests.get(f"{API}/weekly-schedule/export-combined/excel", headers=h, params={**p, "groups": g[0]["key"]})
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).worksheets[0]
    days = [ws.cell(row=i, column=1).value for i in range(5, ws.max_row + 1) if ws.cell(row=i, column=1).value in ORDER]
    assert ws.sheet_view.rightToLeft and days and days == sorted(days, key=ORDER.index)
    assert requests.get(f"{API}/weekly-schedule/export-combined/pdf", headers=h, params={**p, "groups": "99:"}).status_code == 400

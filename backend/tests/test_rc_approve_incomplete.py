# اعتماد مرحلة مع نواقص الرصد (allow_missing) وإشارة المقرر غير المرصود عند النشر
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import rc_r1_seed as SD


def test_unmarked_label():
    from routes.results_center import _unmarked
    assert _unmarked({"att_ok": True, "coursework": None}) == "لم يُرصد السعي"
    assert _unmarked({"att_ok": True, "coursework": 30, "eligible": True, "first_exam": None}) == "لم تُرصد الدرجة"
    assert _unmarked({"att_ok": True, "coursework": 30, "eligible": True, "first_exam": 40}) is None
    assert _unmarked({"att_ok": False, "coursework": None, "eligible": False}) is None


def test_approve_with_missing():
    st = SD.seed()
    try:
        h = SD.login()
        base = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
        post = lambda **kw: requests.post(f"{SD.API}/rc/workflow/stage", headers=h, timeout=60, json={**base, **kw})  # noqa: E731
        d = requests.get(f"{SD.API}/rc/entry-sheet", params=base, headers=h, timeout=60).json()
        c = d["courses"][0]
        row = next(r for r in d["rows"] if r["cells"].get(c["key"]) and r["cells"][c["key"]]["coursework"] is not None)
        cid = row["cells"][c["key"]]["course_id"]
        SD.db.rc_marks.update_one({"course_id": cid, "student_db_id": row["student_db_id"]}, {"$set": {"coursework": None, "first_exam": None}})
        SD.db.rc_sheets.update_one({"course_id": cid}, {"$set": {"coursework_locked": False}})
        p = post(stage="coursework", action="approve", preview=True, course_ids=[cid]).json()
        it = p["items"][0]
        assert p["ok"] == 0 and it["missing"] == 1 and not it["ok"]
        r = post(stage="coursework", action="approve", course_ids=[cid]).json()
        assert r.get("preview") and r["ok"] == 0  # بلا تأكيد النواقص لا يُعتمد
        r = post(stage="coursework", action="approve", course_ids=[cid], allow_missing=True).json()
        assert r["ok"] == 1 and "غير مكتمل" in r["message"], r
        s = requests.post(f"{SD.API}/rc/workflow/status", headers=h, timeout=60, json=base).json()
        assert next(x for x in s["courses"] if cid in x["ids"])["stages"]["coursework"]["approved"]
        # مرحلة لاحقة لم تُعتمد سابقتها: مانع صلب لا يتجاوزه allow_missing
        r = post(stage="second", action="approve", course_ids=[cid], allow_missing=True).json()
        assert r["ok"] == 0
    finally:
        SD.cleanup(st)

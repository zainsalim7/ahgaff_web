# لافتة نسبة الرسوب في كشف رصد السعي والأدوار: نفس قاعدة كشوف الأدوار
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD  # noqa: E402


def test_entry_r1_matches_rule():
    st = SD.seed()
    try:
        h = SD.login()
        p = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
        r = requests.get(f"{SD.API}/rc/entry-sheet/r1", params=p, headers=h, timeout=60)
        assert r.status_code == 200, r.text
        it, s = r.json()["items"], st["studs"]
        assert it[s["A"]]["decision"] == "dismiss" and it[s["A"]]["pct"] == 80
        assert it[s["B"]]["decision"] == "repeat" and it[s["B"]]["pct"] == 60
        assert all(s[k] not in it for k in ("C", "D", "F"))
        assert r.json()["rule"]["repeat_pct"] < r.json()["rule"]["dismiss_pct"]
        rows = {x["student_db_id"]: x for x in requests.get(f"{SD.API}/rc/entry-sheet", params=p, headers=h, timeout=60).json()["rows"]}
        res = lambda k: sorted(c["result"] for c in rows[s[k]]["cells"].values())
        assert set(res("D")) == {"ناجح"} and "بانتظار الدور الثاني" in res("C") and "بانتظار الدور الأول" in res("F")
    finally:
        SD.cleanup(st)


def test_summary_sheets():
    """ملخصات المستوى بنموذج الكلية: الدور الأول/الثاني (المقررات غير الناجحة فقط) والنهائي (كل المقررات)"""
    st = SD.seed()
    try:
        h = SD.login()
        p = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
        get = lambda **k: requests.get(f"{SD.API}/rc/summaries/sheet", params={**p, **k}, headers=h, timeout=60)
        d = get(kind="first").json()
        rows = {x["student_db_id"]: x for x in d["rows"]}
        s = st["studs"]
        a, dd, e, g = rows[s["A"]], rows[s["D"]], rows[s["E"]], rows[s["G"]]
        assert a["pct"] == 80 and a["position"] == "فصل" and a["pos_key"] == "dismiss" and a["cells"][3] is None and a["cells"][0]["v"] == [30, 5]
        assert dd["pct"] is None and all(c is None for c in dd["cells"]) and float(dd["position"]) > 0 and dd["pos_key"] == "pass"
        assert e["cells"][0]["v"][1] == "م غ" and g["cells"][1]["v"][1] == "م غ فصل"
        assert rows[s["F"]]["position"] == "غير مكتمل" and d["counts"]["dismiss"] >= 1 and d["subs"] == ["سعي", "فصلي"]
        assert [x["student_db_id"] for x in get(kind="first", pos="dismiss").json()["rows"]] and all(x["pos_key"] == "dismiss" for x in get(kind="first", pos="dismiss").json()["rows"])
        f = get(kind="final").json()
        fr = {x["student_db_id"]: x for x in f["rows"]}
        assert f["subs"] == ["الدرجة"] and all(c and c["v"][0] == 70 and not c["fail"] for c in fr[s["D"]]["cells"])
        assert fr[s["A"]]["cells"][0]["fail"] is True and fr[s["A"]]["cells"][3]["fail"] is False
        assert get(kind="second").json()["subs"] == ["سعي", "دور ثانٍ"]
        for k in ("first", "second", "final"):
            x = get(kind=k, fmt="xlsx")
            assert x.status_code == 200 and x.content[:2] == b"PK"
        assert get(kind="zzz").status_code == 400
    finally:
        SD.cleanup(st)


def test_second_consecutive_repeat_is_dismissal():
    """المعيد (له نتيجة سابقة مرحّلة في المستوى) إذا خرجت نتيجته «إعادة» مجدداً يصير «فصل»؛ والمستجد بالنسبة نفسها يبقى «إعادة»"""
    st = SD.seed()
    try:
        h = SD.login()
        s = st["studs"]
        p = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
        cid = SD.db.courses.find_one({"department_id": st["dep"], "name": "TEST_R1_C4"})["_id"]
        for k in ("B", "C"):  # C معيد دون حد الإعادة: لا يتأثر
            SD.db.rc_prior_results.insert_one({"department_id": st["dep"], "level": 1, "semester_id": st["sem"], "course_id": str(cid), "student_db_id": s[k], "total": 70, "note": "TEST"})
        it = requests.get(f"{SD.API}/rc/entry-sheet/r1", params=p, headers=h, timeout=60).json()["items"]
        assert it[s["B"]]["decision"] == "dismiss" and "الثانية" in it[s["B"]]["reason"] and it[s["B"]]["pct"] == 60
        assert s["C"] not in it and it[s["E"]]["decision"] == "repeat" and not it[s["E"]].get("reason")  # E مستجد بالنسبة نفسها — يبقى إعادة
        rows = {x["student_db_id"]: x for x in requests.get(f"{SD.API}/rc/summaries/sheet", params={**p, "kind": "first"}, headers=h, timeout=60).json()["rows"]}
        assert rows[s["B"]]["position"] == "فصل" and rows[s["B"]]["reason"] and rows[s["C"]]["position"] == "دور ثانٍ" and rows[s["E"]]["position"] == "إعادة"
    finally:
        SD.db.rc_prior_results.delete_many({"semester_id": st["sem"]})
        SD.cleanup(st)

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


def test_round1_summary_sheet():
    """ملخص الدور الأول: درجات المقررات غير الناجحة فقط + نسبة الرسوب + الموقف (أو المعدل للناجح)"""
    st = SD.seed()
    try:
        h = SD.login()
        p = {"department_id": st["dep"], "level": 1, "semester_id": st["sem"]}
        d = requests.get(f"{SD.API}/rc/summaries/round1", params=p, headers=h, timeout=60).json()
        rows = {x["student_db_id"]: x for x in d["rows"]}
        s = st["studs"]
        a, dd, e, g = rows[s["A"]], rows[s["D"]], rows[s["E"]], rows[s["G"]]
        assert a["pct"] == 80 and a["position"] == "فصل" and a["cells"][3] is None and a["cells"][0] == {"cw": 30, "exam": 5, "state": "second"}
        assert dd["pct"] is None and all(c is None for c in dd["cells"]) and float(dd["position"]) > 0
        assert e["cells"][0]["exam"] == "م غ" and g["cells"][1]["exam"] == "م غ فصل"
        assert rows[s["F"]]["position"] == "غير مكتمل"
        x = requests.get(f"{SD.API}/rc/summaries/round1", params={**p, "fmt": "xlsx"}, headers=h, timeout=60)
        assert x.status_code == 200 and x.content[:2] == b"PK"
    finally:
        SD.cleanup(st)

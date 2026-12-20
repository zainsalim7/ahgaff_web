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

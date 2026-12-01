"""الملخصات ومختبر الرأفة — اختبارات خالصة لمحرك الحاجة والمحاكاة"""
import sys
sys.path.insert(0, "/app/backend/backend")
from services import rc_engine as E  # noqa: E402
from routes import rc_summaries as S  # noqa: E402

CFG = {**E.DEFAULTS}
ATT = {"status": "excellent", "outcome": "first"}


def _row(**m):
    r = E.compute(m, CFG, ATT, {})
    return {**{k: m.get(k) for k in E.FIELDS}, "grace": r["grace"], **r, "att": ATT, "decisions": {}}


def _student(sid, *rows):
    cs = []
    for i, r in enumerate(rows):
        nd = E.need(S._marks(r), CFG, r)
        cs.append({"course_id": f"c{i}", "name": f"م{i}", "status": S._cstatus(r), "final": r.get("final"), "grace": r.get("grace") or {},
                   "need": {"field": nd[0], "field_ar": S.FIELD_AR[nd[0]], "amount": nd[1]} if nd else None, "_ctx": (CFG, r)})
    p = {"student_db_id": sid, "name": sid, "reg_no": sid, "courses": cs}
    p["status"] = S._sstatus([c["status"] for c in cs])
    return p


def test_need_first_round():
    r = _row(coursework=30, first_exam=28)  # need_first = 30
    assert r["pass1"] is False
    assert E.need(S._marks(r), CFG, r) == ("first_exam", 2)


def test_grace_makes_pass_without_touching_raw():
    r = E.compute({"coursework": 30, "first_exam": 28, "grace": {"first_exam": 2}}, CFG, ATT, {})
    assert r["pass1"] is True and r["result"] == "ناجح"


def test_need_second_round():
    r = _row(coursework=30, first_exam=10, second_exam=47)
    assert E.need(S._marks(r), CFG, r) == ("second_exam", 3)


def test_absence_not_fixable():
    r = E.compute({"coursework": 30, "first_exam": 10}, CFG, {"status": "excellent", "outcome": "dismiss"}, {})
    assert E.need({"coursework": 30, "first_exam": 10}, CFG, r) is None


def test_simulate_changes_status_within_limits():
    a = _student("a", _row(coursework=30, first_exam=28), _row(coursework=30, first_exam=40))
    b = _student("b", _row(coursework=30, first_exam=20), _row(coursework=30, first_exam=40))
    assert a["status"] == "second"
    sim = {x["student_db_id"]: x for x in S._simulate([a, b], {"grace": 3, "max_courses": 1})}
    assert sim["a"]["changed"] and sim["a"]["after"] == "pass" and sim["a"]["used"] == 2
    assert not sim["b"]["changed"]


def test_override_and_only_changing():
    c = _student("c", _row(coursework=30, first_exam=28), _row(coursework=30, first_exam=25))
    s1 = S._simulate([c], {"grace": 3, "max_courses": 1})[0]
    assert not s1["changed"]  # يحتاج مقررين والحد مقرر واحد
    s2 = S._simulate([c], {"grace": 3, "max_courses": 1, "only_changing": False})[0]
    assert s2["items"] and s2["after"] == "second"
    s3 = S._simulate([c], {"grace": 5, "max_courses": 2, "overrides": {"c|c0": 4}})[0]
    assert s3["changed"] and s3["used"] == 9

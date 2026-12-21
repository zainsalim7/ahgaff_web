# تسجيل مزدوج في شعبتين لمقرر واحد: الخانة الفارغة تُهمل ولا تُحسب صفراً ولا تفتح عموداً
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from routes.results_center import dup_skips  # noqa: E402


def S(name, sec, rows):
    return {"course": {"name": name, "section": sec}, "rows": [{"student_db_id": i, "section": ss, "course_section": sec, "coursework": cw, "first_exam": None,
                                                              "second_exam": None, "exceptional_exam": None} for i, ss, cw in rows]}


def test_dup_skips():
    sheets = [S("Sys Admin", "أ", [("s1", "أ", 30), ("s2", "ب", None), ("s3", "ب", None), ("s4", "أ", 20)]),
              S("Sys Admin", "ب", [("s2", "ب", 25), ("s3", "ب", None), ("s4", "أ", 22)]),
              S("Other", "", [("s2", "ب", None)])]
    # s2: تبقى المرصودة · s3: لا رصد ← تبقى شعبته · s4: مرصود في الاثنتين ← تبقيان
    assert dup_skips(sheets) == {(0, "s2"), (0, "s3")}

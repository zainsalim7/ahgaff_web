# Level result sheet shows one column per course: sections of the same course are merged for display/export
import sys

sys.path.insert(0, "/app/backend/backend")
import os
for _l in open("/app/backend/.env"):
    if "=" in _l:
        _k, _v = _l.strip().split("=", 1)
        os.environ.setdefault(_k, _v.strip('"'))
from routes.results_center import merge_sections  # noqa: E402

C = lambda v: {"state": "pass", "points": v}


def base():
    return {"courses": [{"id": "a1", "name": "آيات الأحكام -1", "credits": 3}, {"id": "a2", "name": "أيات الاحكام -1", "credits": 3},
                        {"id": "b1", "name": "النحو", "credits": 2}, {"id": "a3", "name": "آيات الأحكام -1", "credits": 3}],
            "rows": [{"name": "s1", "cells": [C(1), None, C(5), None]}, {"name": "s2", "cells": [None, C(2), None, None]}, {"name": "s3", "cells": [None, None, C(6), C(3)]}],
            "pending_courses": ["آيات الأحكام -1", "آيات الأحكام -1"]}


def test_sections_merge_into_one_column():
    d = merge_sections(base())
    assert [c["id"] for c in d["courses"]] == ["a1", "b1"] and d["courses"][0]["sections"] == 3 and d["courses"][0]["ids"] == ["a1", "a2", "a3"]
    assert [[(c or {}).get("points") for c in r["cells"]] for r in d["rows"]] == [[1, 5], [2, None], [3, 6]]
    assert d["sheet_count"] == 4 and d["pending_courses"] == ["آيات الأحكام -1"]


def test_double_enrolment_keeps_columns_separate():
    b = base()
    b["rows"][0]["cells"][1] = C(9)
    d = merge_sections(b)
    assert [c["id"] for c in d["courses"]] == ["a1", "a2", "b1", "a3"] and d["rows"][0]["cells"][1]["points"] == 9


def test_different_credits_or_no_sections_untouched():
    b = base()
    b["courses"][1]["credits"] = 2
    b["courses"][3]["credits"] = 4
    assert merge_sections(b) is b


def test_empty_section_with_other_credits_is_absorbed():
    b = base()
    b["courses"][1]["credits"] = 2
    for r in b["rows"]:
        r["cells"][1] = None
    m = merge_sections(b)
    assert [(c["id"], c["credits"]) for c in m["courses"]] == [("a1", 3), ("b1", 2)] and sorted(m["courses"][0]["ids"]) == ["a1", "a2", "a3"]

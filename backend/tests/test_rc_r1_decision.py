import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from routes.results_center import _r1  # noqa: E402

CFG = {"r1_repeat_pct": 50, "r1_dismiss_pct": 75}
c = lambda st, u=3: {"state": st, "units": u}


def test_second_round_at_or_below_half():
    assert _r1([c("pass"), c("second")], CFG)["decision"] is None  # 50% بالضبط = دور ثانٍ


def test_repeat_above_half():
    r = _r1([c("pass"), c("second"), c("second", 1)], CFG)
    assert r["decision"] == "repeat" and r["label"] == "إعادة" and r["pct"] == 57.1


def test_dismiss_above_75_counts_absence():
    r = _r1([c("pass", 1), c("second"), c("blocked")], CFG)
    assert r["decision"] == "dismiss" and r["failed_units"] == 6


def test_exactly_75_is_repeat_and_pending_waits():
    assert _r1([c("pass"), c("second"), c("second"), c("second")], CFG)["decision"] == "repeat"
    assert _r1([c("second"), c("pending")], CFG) is None

# ruff: noqa: F811
# ⏱ الوقت ملك المحاضرة: لا إزاحة تلقائية، التداخل يُرفض، وتعديل قالب الفترات لا يمس القائم
# (بيانات المعاينة لهذه الخانات تتبع «الفصل الثاني»؛ يُشغَّل وهو الفصل النشط)
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import rc_r1_seed as SD
from test_schedule_time_shifting import (  # noqa: F401
    AQEEDA_S3,
    AQEEDA_S4,
    BASE_URL,
    FACULTY_ID,
    client,
    set_duration,
    slots_by_id,
)

db = SD.db


def _t(client, sid):
    s = slots_by_id(client).get(sid)
    if not s:
        pytest.skip("خانات الاختبار ليست في الفصل النشط")
    return s["actual_start_time"], s["actual_end_time"]


def test_overlap_rejected_nothing_moves(client):
    before3, before4 = _t(client, AQEEDA_S3), _t(client, AQEEDA_S4)
    r = set_duration(client, AQEEDA_S3, 120)
    assert r.status_code == 409 and "تداخل في الوقت" in r.json()["detail"]
    assert _t(client, AQEEDA_S3) == before3 and _t(client, AQEEDA_S4) == before4


def test_extend_within_gap_keeps_follower(client):
    before4 = _t(client, AQEEDA_S4)
    try:
        assert set_duration(client, AQEEDA_S3, 100).status_code == 200
        assert _t(client, AQEEDA_S3) == ("11:30", "13:10") and _t(client, AQEEDA_S4) == before4
        assert slots_by_id(client)[AQEEDA_S3]["computed_end_time"] == "13:10"
    finally:
        assert set_duration(client, AQEEDA_S3, 0).status_code == 200
    assert _t(client, AQEEDA_S3) == ("11:30", "13:00")


def test_template_change_keeps_existing_times(client):
    before = _t(client, AQEEDA_S3)
    sid = f"faculty_{FACULTY_ID}" if db.schedule_settings.find_one({"_id": f"faculty_{FACULTY_ID}"}) else "global"
    doc = db.schedule_settings.find_one({"_id": sid})
    slots = [dict(s) for s in doc["time_slots"]]
    changed = [{**s, "start_time": "11:45", "end_time": "13:05"} if s["slot_number"] == 3 else s for s in slots]
    try:
        r = client.post(f"{BASE_URL}/api/schedule-settings/time-slots", params={"faculty_id": FACULTY_ID} if sid != "global" else {}, json=changed, timeout=60)
        assert r.status_code == 200, r.text
        assert _t(client, AQEEDA_S3) == before
        assert slots_by_id(client)[AQEEDA_S3]["computed_start_time"] == before[0]
    finally:
        db.schedule_settings.update_one({"_id": sid}, {"$set": {"time_slots": slots}})
        client.post(f"{BASE_URL}/api/schedule-settings/time-slots", params={"faculty_id": FACULTY_ID} if sid != "global" else {}, json=slots, timeout=60)
    assert slots_by_id(client)[AQEEDA_S3].get("computed_start_time") in (None, "")


def _move(client, sid, slot):
    return client.post(f"{BASE_URL}/api/weekly-schedule/move-slot", json={"slot_id": sid, "target_day": "السبت", "target_slot_number": slot}, timeout=90)


def test_move_keeps_own_duration_and_rejects_real_overlap(client):
    """النقل يحفظ مدة المحاضرة، والتعارض يُفحص بالدقيقة لا برقم الفترة"""
    _t(client, AQEEDA_S4)
    try:
        assert _move(client, AQEEDA_S4, 5).status_code == 200
        assert _t(client, AQEEDA_S4) == ("15:00", "16:15")  # 75 دقيقة في وقت العمود الجديد
        assert set_duration(client, AQEEDA_S3, 200).status_code == 200  # 11:30–14:50 يمتد فوق العمود 4 الفارغ
        r = _move(client, AQEEDA_S4, 4)  # العمود 4 «فارغ» برقم الفترة لكنه مشغول فعلياً
        assert r.status_code == 409 and "تداخل في الوقت" in str(r.json()["detail"])
        assert _t(client, AQEEDA_S4) == ("15:00", "16:15")
    finally:
        assert set_duration(client, AQEEDA_S3, 0).status_code == 200
        _move(client, AQEEDA_S4, 4)
    assert _t(client, AQEEDA_S3) == ("11:30", "13:00") and _t(client, AQEEDA_S4) == ("13:15", "14:30")


def test_valid_cells_hide_column_covered_by_long_lecture(client):
    """إضاءة الأماكن الصالحة: العمود الذي تمتد فوقه محاضرة طويلة ليس صالحاً"""
    s4 = slots_by_id(client).get(AQEEDA_S4) or pytest.skip("خانات الاختبار ليست في الفصل النشط")
    try:
        assert _move(client, AQEEDA_S4, 5).status_code == 200
        assert set_duration(client, AQEEDA_S3, 200).status_code == 200
        r = client.get(f"{BASE_URL}/api/weekly-schedule/valid-slots", params={"faculty_id": FACULTY_ID, "department_id": s4["department_id"], "level": s4["level"], "section": s4.get("section") or "",
                                                                             "exclude_slot_id": AQEEDA_S4}, timeout=60)
        assert r.status_code == 200, r.text
        cell = next(c for c in r.json()["cells"] if c["day"] == "السبت" and c["slot_number"] == 4)
        assert cell["valid"] is False
    finally:
        assert set_duration(client, AQEEDA_S3, 0).status_code == 200
        _move(client, AQEEDA_S4, 4)
    assert _t(client, AQEEDA_S4) == ("13:15", "14:30")

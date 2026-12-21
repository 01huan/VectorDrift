"""The Session fields of the daily check-in and the chests."""

from vector_drift.scenes.base import Session


def test_defaults():
    session = Session()
    assert session.chest_shards == 0
    assert session.chests_ready == 0
    assert session.checkin_days == {}
    assert session.shards_rewarded_level == 1
    assert session.chests_opened == 0
    assert session.checkin_prompted_day is None


def test_check_in_days_are_not_shared_between_sessions():
    a, b = Session(), Session()
    a.checkin_days["2026-12-21"] = {"kind": "coins", "amount": 10}
    assert b.checkin_days == {}

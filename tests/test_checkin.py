"""The daily check-in rules (checkin.py)."""

import random
from datetime import date, datetime, timedelta, timezone

from vector_drift import checkin, config, daily_level
from vector_drift.account.integration import apply_profile_to_session, session_to_profile
from vector_drift.scenes.base import Session

DAY = date(2026, 12, 21)


class FixedRoll:
    """An rng that picks one table entry (by its first weight point) and any ability."""

    def __init__(self, value):
        self.value = value

    def randrange(self, total):
        return self.value

    def choice(self, pool):
        return pool[0]


def _roll_for(kind, amount):
    """A FixedRoll landing on the CHECKIN_REWARDS entry (kind, amount)."""
    start = 0
    for entry in config.CHECKIN_REWARDS:
        if entry[:2] == (kind, amount):
            return FixedRoll(start)
        start += entry[2]
    raise KeyError((kind, amount))


def test_a_new_player_has_not_checked_in():
    assert not checkin.checked_in(Session(), DAY)


def test_check_in_pays_remembers_and_saves():
    session = Session()
    saves = []
    result = checkin.check_in(session, DAY, _roll_for("coins", 20),
                              save=lambda: saves.append(int(session.money)))
    assert result.reward.kind == "coins" and result.reward.amount == 20
    assert int(session.money) == 20
    assert session.checkin_days == {"2026-12-21": {"kind": "coins", "amount": 20}}
    assert saves == [20]                    # saved after paying out
    assert checkin.checked_in(session, DAY)


def test_only_once_a_day():
    session = Session()
    checkin.check_in(session, DAY, random.Random(1))
    money, days = int(session.money), dict(session.checkin_days)
    saves = []
    assert checkin.check_in(session, DAY, random.Random(2), save=lambda: saves.append(1)) is None
    assert (int(session.money), session.checkin_days, saves) == (money, days, [])


def test_the_next_day_can_check_in_again():
    session = Session()
    checkin.check_in(session, DAY, random.Random(1))
    tomorrow = DAY + timedelta(days=1)
    assert not checkin.checked_in(session, tomorrow)
    assert checkin.check_in(session, tomorrow, random.Random(1)) is not None
    assert set(session.checkin_days) == {"2026-12-21", "2026-12-22"}


def test_a_missed_day_costs_nothing():
    session = Session()
    checkin.check_in(session, DAY, _roll_for("coins", 10))
    later = DAY + timedelta(days=5)
    result = checkin.check_in(session, later, _roll_for("coins", 10))
    assert result.reward.amount == 10       # same draw as any other day: no streak


def test_today_is_taiwan_time(monkeypatch):
    # 2026-12-21 17:00 UTC is already 2026-12-22 in Taiwan.
    now = datetime(2026, 12, 21, 17, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(checkin, "daily_today", lambda: daily_level.daily_today(now))
    session = Session()
    checkin.check_in(session, rng=random.Random(1))
    assert set(session.checkin_days) == {"2026-12-22"}
    assert checkin.checked_in(session)


def test_checked_in_survives_a_restart():
    session = Session()
    checkin.check_in(session, DAY, random.Random(4))
    loaded = Session()
    apply_profile_to_session(loaded, session_to_profile(session, "u"), "u")
    assert checkin.checked_in(loaded, DAY)
    assert checkin.check_in(loaded, DAY, random.Random(4)) is None


def test_xp_reward_reports_the_level_up():
    session = Session()
    session.xp_total = 60
    result = checkin.check_in(session, DAY, _roll_for("xp", 50))
    assert session.xp_total == 110
    assert result.level_up is not None and result.level_up.to_level == 2


def test_shards_reward_reports_the_chests_it_made():
    session = Session()
    session.chest_shards = 6
    result = checkin.check_in(session, DAY, _roll_for("shards", 8))
    assert result.chests == 1
    assert (session.chest_shards, session.chests_ready) == (4, 1)


def test_abilities_reward_adds_a_charge():
    session = Session()
    result = checkin.check_in(session, DAY, _roll_for("abilities", 1))
    assert len(result.reward.abilities) == 1
    assert session.ability_charges == {result.reward.abilities[0]: 1}
    assert session.checkin_days["2026-12-21"]["abilities"] == list(result.reward.abilities)

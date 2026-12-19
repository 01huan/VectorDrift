"""The day decides which generator version builds its daily map."""

from datetime import date, timedelta

import pytest

from vector_drift import config
from vector_drift.daily_level import (daily_generator_version, daily_map, daily_seed,
                                      generate_daily)

SWITCH = date(2026, 6, 15)


@pytest.fixture
def switch_day(monkeypatch):
    """Version 2 starts on SWITCH."""
    monkeypatch.setattr(config, "DAILY_V2_FROM", SWITCH.isoformat())
    return SWITCH


def test_the_first_version_2_day_is_the_switch_day_itself(switch_day):
    assert daily_generator_version(switch_day - timedelta(days=1)) == 1
    assert daily_generator_version(switch_day) == 2
    assert daily_generator_version(switch_day + timedelta(days=1)) == 2


def test_days_far_from_the_switch(switch_day):
    assert daily_generator_version(date(2000, 1, 1)) == 1
    assert daily_generator_version(date(2100, 1, 1)) == 2


def test_version_2_starts_on_2026_12_20():
    last, first = date(2026, 12, 19), date(2026, 12, 20)
    assert daily_generator_version(last) == 1
    assert daily_generator_version(first) == 2
    assert daily_seed(last) == 2026121901
    assert daily_seed(first) == 2026122002


def test_the_first_version_2_map_is_not_the_one_version_1_would_build(monkeypatch):
    first = date(2026, 12, 20)
    daily = generate_daily(first)
    assert not daily.is_fallback
    assert daily == daily_map(first)

    monkeypatch.setattr(config, "DAILY_V2_FROM", "2999-01-01")
    old = generate_daily(first)
    assert old.seed != daily.seed
    assert old.level != daily.level

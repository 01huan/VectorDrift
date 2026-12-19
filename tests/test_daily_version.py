"""The day decides which generator version builds its daily map."""

from datetime import date, timedelta

import pytest

from vector_drift import config
from vector_drift.daily_level import daily_generator_version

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


def test_the_configured_switch_day_is_a_date():
    assert date.fromisoformat(config.DAILY_V2_FROM)

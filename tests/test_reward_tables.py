"""The check-in and chest reward tables in config.py."""

import pytest

from vector_drift import config

KINDS = {"coins", "shards", "abilities", "xp"}


@pytest.mark.parametrize("name", ["CHECKIN_REWARDS", "CHEST_REWARDS"])
def test_weights_add_up_to_100(name):
    assert sum(weight for _kind, _amount, weight in getattr(config, name)) == 100


@pytest.mark.parametrize("name", ["CHECKIN_REWARDS", "CHEST_REWARDS"])
def test_every_entry_is_a_known_kind_with_positive_numbers(name):
    for kind, amount, weight in getattr(config, name):
        assert kind in KINDS
        assert isinstance(amount, int) and amount > 0
        assert isinstance(weight, int) and weight > 0


def test_checkin_table_matches_the_spec():
    assert config.CHECKIN_REWARDS == (
        ("coins", 10, 18), ("coins", 20, 14), ("coins", 30, 11), ("coins", 40, 7),
        ("coins", 50, 5), ("shards", 3, 12), ("shards", 5, 7), ("shards", 8, 3),
        ("abilities", 1, 8), ("xp", 50, 10), ("xp", 100, 5))


def test_chest_table_matches_the_spec():
    assert config.CHEST_REWARDS == (
        ("coins", 100, 28), ("coins", 150, 20), ("coins", 250, 8),
        ("abilities", 1, 24), ("abilities", 3, 14), ("abilities", 5, 6))


def test_chest_never_gives_shards_or_xp():
    assert {kind for kind, _amount, _weight in config.CHEST_REWARDS} == {"coins", "abilities"}


def test_shard_numbers():
    assert config.SHARDS_PER_CHEST == 20
    assert config.SHARDS_DAILY_FIRST_CLEAR == 2
    assert config.SHARDS_PER_LEVEL_UP == 2

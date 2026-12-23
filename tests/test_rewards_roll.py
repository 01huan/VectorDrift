"""Drawing a reward from a weighted pool (rewards.pick_entry / roll_reward)."""

import random
from collections import Counter

import pytest

from vector_drift import config, rewards


class FixedRoll:
    """An rng whose randrange always returns ``value``."""

    def __init__(self, value):
        self.value = value

    def randrange(self, total):
        assert 0 <= self.value < total
        return self.value


@pytest.mark.parametrize("value, expected", [
    (0, ("coins", 10, 18)),
    (17, ("coins", 10, 18)),
    (18, ("coins", 20, 14)),
    (31, ("coins", 20, 14)),
    (32, ("coins", 30, 11)),
    (99, ("xp", 100, 5)),
    (95, ("xp", 100, 5)),
    (94, ("xp", 50, 10)),
])
def test_entry_boundaries_follow_the_weights(value, expected):
    assert rewards.pick_entry(config.CHECKIN_REWARDS, FixedRoll(value)) == expected


def test_same_seed_same_draws():
    a, b = random.Random(1234), random.Random(1234)
    draws_a = [rewards.roll_reward(config.CHEST_REWARDS, a) for _ in range(50)]
    draws_b = [rewards.roll_reward(config.CHEST_REWARDS, b) for _ in range(50)]
    assert draws_a == draws_b


def test_roll_reward_gives_kind_and_amount():
    reward = rewards.roll_reward(config.CHECKIN_REWARDS, FixedRoll(40))
    assert reward == rewards.Reward("coins", 30)


@pytest.mark.parametrize("table", [config.CHECKIN_REWARDS, config.CHEST_REWARDS])
def test_many_draws_follow_the_weights(table):
    rng = random.Random(20261221)
    n = 100_000
    counts = Counter(rewards.pick_entry(table, rng) for _ in range(n))
    for entry in table:
        share = counts[entry] / n * 100
        assert abs(share - entry[2]) < 0.8, (entry, share)


def test_empty_or_weightless_pool_is_an_error():
    with pytest.raises(ValueError):
        rewards.pick_entry((), random.Random(1))
    with pytest.raises(ValueError):
        rewards.pick_entry((("coins", 5, 0),), random.Random(1))

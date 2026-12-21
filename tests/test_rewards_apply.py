"""Paying a reward out to the session (rewards.apply_reward)."""

import pytest

from vector_drift import rewards, xp
from vector_drift.rewards import Reward
from vector_drift.scenes.base import Session


def test_coins_go_to_the_balance():
    session = Session()
    session.money.add(5)
    assert rewards.apply_reward(session, Reward("coins", 20)) is None
    assert int(session.money) == 25


def test_shards_add_up():
    session = Session()
    rewards.apply_reward(session, Reward("shards", 3))
    rewards.apply_reward(session, Reward("shards", 5))
    assert session.chest_shards == 8


def test_abilities_add_one_charge_each():
    session = Session()
    session.ability_charges = {"ability_boost": 2}
    reward = Reward("abilities", 3, ("ability_boost", "ability_boost", "ability_blink"))
    assert rewards.apply_reward(session, reward) is None
    assert session.ability_charges == {"ability_boost": 4, "ability_blink": 1}


def test_broken_charge_counts_restart_from_zero():
    session = Session()
    session.ability_charges = {"ability_boost": "lots", "ability_blink": -3}
    rewards.apply_reward(session, Reward("abilities", 2, ("ability_boost", "ability_blink")))
    assert session.ability_charges == {"ability_boost": 1, "ability_blink": 1}


def test_xp_without_a_level_up():
    session = Session()
    assert rewards.apply_reward(session, Reward("xp", 50)) is None
    assert session.xp_total == 50
    assert session.xp_rewarded_level == 1


def test_xp_level_up_pays_its_coins_and_is_returned():
    session = Session()
    session.xp_total = 80
    level_up = rewards.apply_reward(session, Reward("xp", 50))
    assert session.xp_total == 130
    assert level_up is not None and (level_up.from_level, level_up.to_level) == (1, 2)
    assert int(session.money) == xp.coins_for_levels(1, 2)
    # Paid once: nothing more the second time round.
    assert rewards.apply_reward(session, Reward("xp", 0)) is None
    assert int(session.money) == xp.coins_for_levels(1, 2)


def test_unknown_kind_is_an_error():
    with pytest.raises(ValueError):
        rewards.apply_reward(Session(), Reward("gems", 1))

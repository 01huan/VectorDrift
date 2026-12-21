"""Chest shards turning into chests, and opening chests (chests.py)."""

from vector_drift import chests, rewards
from vector_drift.account.integration import _apply_profile_stats
from vector_drift.rewards import Reward
from vector_drift.scenes.base import Session


# --- shards into chests ------------------------------------------------------------
def test_shards_below_ten_stay_shards():
    session = Session()
    assert chests.add_shards(session, 7) == 0
    assert (session.chest_shards, session.chests_ready) == (7, 0)


def test_ten_shards_make_one_chest():
    session = Session()
    session.chest_shards = 7
    assert chests.add_shards(session, 3) == 1
    assert (session.chest_shards, session.chests_ready) == (0, 1)


def test_the_shards_over_ten_stay():
    session = Session()
    session.chest_shards = 9
    assert chests.add_shards(session, 5) == 1
    assert (session.chest_shards, session.chests_ready) == (4, 1)


def test_twenty_or_more_shards_make_several_chests():
    session = Session()
    session.chest_shards = 6
    session.chests_ready = 1
    assert chests.add_shards(session, 17) == 2
    assert (session.chest_shards, session.chests_ready) == (3, 3)


def test_a_shards_reward_can_complete_a_chest():
    session = Session()
    session.chest_shards = 5
    rewards.apply_reward(session, Reward("shards", 8))
    assert (session.chest_shards, session.chests_ready) == (3, 1)


def test_a_save_holding_a_full_set_of_shards_loads_with_its_chests():
    session = Session()
    _apply_profile_stats(session, {"chest_shards": 23, "chests_ready": 1})
    assert (session.chest_shards, session.chests_ready) == (3, 3)


def test_a_save_holding_huge_shards_still_caps_the_chests():
    from vector_drift.account.integration import MAX_SAVED_CHESTS
    session = Session()
    _apply_profile_stats(session, {"chest_shards": 10 ** 18 + 4})
    assert session.chests_ready == MAX_SAVED_CHESTS
    assert session.chest_shards == 4

"""Chest shards turning into chests, and opening chests (chests.py)."""

from vector_drift import chests, config, rewards
from vector_drift.account.integration import _apply_profile_stats
from vector_drift.rewards import Reward
from vector_drift.scenes.base import Session


# --- shards into chests ------------------------------------------------------------
def test_shards_below_a_full_set_stay_shards():
    session = Session()
    assert chests.add_shards(session, 14) == 0
    assert (session.chest_shards, session.chests_ready) == (14, 0)


def test_a_full_set_makes_one_chest():
    session = Session()
    session.chest_shards = 14
    assert chests.add_shards(session, 1) == 1
    assert (session.chest_shards, session.chests_ready) == (0, 1)


def test_the_shards_over_a_full_set_stay():
    session = Session()
    session.chest_shards = 14
    assert chests.add_shards(session, 5) == 1
    assert (session.chest_shards, session.chests_ready) == (4, 1)


def test_two_full_sets_make_several_chests():
    session = Session()
    session.chest_shards = 6
    session.chests_ready = 1
    assert chests.add_shards(session, 27) == 2
    assert (session.chest_shards, session.chests_ready) == (3, 3)


def test_a_shards_reward_can_complete_a_chest():
    session = Session()
    session.chest_shards = 7
    rewards.apply_reward(session, Reward("shards", 8))
    assert (session.chest_shards, session.chests_ready) == (0, 1)


def test_a_save_holding_a_full_set_of_shards_loads_with_its_chests():
    session = Session()
    _apply_profile_stats(session, {"chest_shards": 34, "chests_ready": 1})
    assert (session.chest_shards, session.chests_ready) == (4, 3)


def test_a_save_from_the_twenty_shard_days_loads_with_its_chest():
    # Saved while a chest took 20 shards: 17 was short of one then, a full set now.
    session = Session()
    _apply_profile_stats(session, {"chest_shards": 17})
    assert (session.chest_shards, session.chests_ready) == (2, 1)


def test_a_save_holding_huge_shards_still_caps_the_chests():
    from vector_drift.account.integration import MAX_SAVED_CHESTS
    session = Session()
    _apply_profile_stats(session, {"chest_shards": 10 ** 18 + 13})
    assert session.chests_ready == MAX_SAVED_CHESTS
    assert session.chest_shards == (10 ** 18 + 13) % config.SHARDS_PER_CHEST


# --- opening one chest -----------------------------------------------------------------
import random  # noqa: E402


class Saves:
    def __init__(self, session):
        self.session = session
        self.snapshots = []

    def __call__(self):
        s = self.session
        self.snapshots.append((int(s.money), s.chests_ready, s.chests_opened,
                               dict(s.ability_charges)))


def test_no_chest_no_reward():
    session = Session()
    save = Saves(session)
    assert chests.open_chest(session, random.Random(1), save) is None
    assert save.snapshots == []
    assert session.chests_opened == 0


def test_opening_pays_counts_and_saves():
    session = Session()
    session.chests_ready = 2
    save = Saves(session)
    reward = chests.open_chest(session, random.Random(5), save)
    assert reward is not None and reward.kind in ("coins", "abilities")
    assert session.chests_ready == 1
    assert session.chests_opened == 1
    if reward.kind == "coins":
        assert int(session.money) == reward.amount
    else:
        assert sum(session.ability_charges.values()) == reward.amount
    # Saved once, after the reward was paid and the chest counted.
    assert save.snapshots == [(int(session.money), 1, 1, dict(session.ability_charges))]


def test_each_chest_draws_when_opened():
    session = Session()
    session.chests_ready = 30
    rng = random.Random(9)
    drawn = [chests.open_chest(session, rng) for _ in range(30)]
    assert session.chests_ready == 0 and session.chests_opened == 30
    assert len({(r.kind, r.amount, r.abilities) for r in drawn}) > 1
    coins = sum(r.amount for r in drawn if r.kind == "coins")
    charges = sum(r.amount for r in drawn if r.kind == "abilities")
    assert int(session.money) == coins
    assert sum(session.ability_charges.values()) == charges


# --- opening them all ---------------------------------------------------------------------
from vector_drift.rewards import RewardTotal, total_of  # noqa: E402


def test_open_all_opens_every_chest_and_saves_once():
    session = Session()
    session.chests_ready = 4
    calls = []
    draws, total = chests.open_all(session, random.Random(2), lambda: calls.append(1))
    assert len(draws) == 4
    assert session.chests_ready == 0 and session.chests_opened == 4
    assert calls == [1]
    assert total.coins == int(session.money)
    assert sum(count for _aid, count in total.abilities) == sum(session.ability_charges.values())


def test_open_all_with_nothing_waiting():
    session = Session()
    calls = []
    assert chests.open_all(session, random.Random(2), lambda: calls.append(1)) == ([], RewardTotal())
    assert calls == []


def test_total_adds_coins_and_merges_abilities_by_kind():
    draws = [Reward("coins", 25), Reward("coins", 15),
             Reward("abilities", 3, ("ability_blink", "ability_boost", "ability_blink")),
             Reward("abilities", 1, ("ability_boost",))]
    total = total_of(draws)
    assert total.coins == 40
    assert dict(total.abilities) == {"ability_blink": 2, "ability_boost": 2}
    # Registry order: Boost is registered before Blink.
    assert [aid for aid, _count in total.abilities] == ["ability_boost", "ability_blink"]


def test_total_of_check_in_kinds():
    total = total_of([Reward("shards", 5), Reward("xp", 50), Reward("xp", 100)])
    assert (total.shards, total.xp, total.coins, total.abilities) == (5, 150, 0, ())

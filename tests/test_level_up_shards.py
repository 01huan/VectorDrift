"""Chest shards for player levels: SHARDS_PER_LEVEL_UP for every level reached."""

from vector_drift import xp
from vector_drift.account.integration import (_apply_profile_stats,
                                              profiles_equal)
from vector_drift.account.models import PlayerProfile
from vector_drift.scenes.base import Session


def _xp_for_level(level):
    total = 0
    while xp.level_progress(total).level < level:
        total += 10
    return total


# --- old saves -----------------------------------------------------------------------
def test_an_old_save_starts_counting_at_its_current_level():
    total = _xp_for_level(14)
    session = Session()
    _apply_profile_stats(session, {"xp_total": total, "xp_rewarded_level": 14})
    assert session.shards_rewarded_level == 14


def test_a_broken_value_also_takes_the_current_level():
    session = Session()
    _apply_profile_stats(session, {"xp_total": _xp_for_level(6), "shards_rewarded_level": "x"})
    assert session.shards_rewarded_level == 6


def test_a_saved_value_is_kept():
    session = Session()
    _apply_profile_stats(session, {"xp_total": _xp_for_level(14), "shards_rewarded_level": 9})
    assert session.shards_rewarded_level == 9


def test_a_new_player_starts_at_one():
    assert Session().shards_rewarded_level == 1
    session = Session()
    _apply_profile_stats(session, {})
    assert session.shards_rewarded_level == 1


def test_an_old_profile_compares_as_it_loads():
    """Without the key, the level its XP reaches is compared, not 1."""
    stats = {"xp_total": _xp_for_level(14), "xp_rewarded_level": 14}
    old = PlayerProfile(user_id="u", stats=dict(stats))
    assert profiles_equal(old, PlayerProfile(user_id="u",
                                             stats={**stats, "shards_rewarded_level": 14}))
    assert not profiles_equal(old, PlayerProfile(user_id="u",
                                                 stats={**stats, "shards_rewarded_level": 1}))


# --- paying the shards ----------------------------------------------------------------
from vector_drift import config, progression  # noqa: E402


def test_each_level_reached_pays_two_shards_once():
    session = Session()
    session.xp_total = _xp_for_level(2)
    level_up = progression.pay_level_ups(session)
    assert level_up.shards == config.SHARDS_PER_LEVEL_UP == 2
    assert session.chest_shards == 2
    assert session.shards_rewarded_level == 2
    assert progression.pay_level_ups(session) is None
    assert session.chest_shards == 2


def test_several_levels_at_once_pay_several_shares():
    session = Session()
    session.xp_total = _xp_for_level(11)
    level_up = progression.pay_level_ups(session)
    assert (level_up.from_level, level_up.to_level, level_up.shards) == (1, 11, 20)
    assert (session.chest_shards, session.chests_ready) == (0, 1)


def test_shards_are_counted_apart_from_the_coins():
    session = Session()
    session.xp_total = _xp_for_level(5)
    session.xp_rewarded_level = 5                 # coins already paid
    session.shards_rewarded_level = 3             # shards only up to Lv 3
    assert progression.pay_level_ups(session) is None
    assert session.chest_shards == 4
    assert int(session.money) == 0
    assert session.shards_rewarded_level == 5


def test_an_old_save_gets_shards_only_for_later_levels():
    session = Session()
    _apply_profile_stats(session, {"xp_total": _xp_for_level(14), "xp_rewarded_level": 14})
    assert progression.pay_level_ups(session) is None
    assert session.chest_shards == 0
    session.xp_total = _xp_for_level(15)
    assert progression.pay_level_ups(session).shards == 2
    assert session.chest_shards == 2


def test_levels_reached_by_the_xp_backfill_pay_no_shards():
    session = Session()
    session.records = {1: 5.0, 15: 6.0}             # old clears: the backfill gives their XP
    assert progression.backfill_xp(session) is True
    assert session.xp_total > 0 and session.xp_rewarded_level > 1
    assert session.chest_shards == 0 and session.chests_ready == 0
    assert session.shards_rewarded_level == session.xp_rewarded_level
    assert progression.backfill_xp(session) is False


def test_the_backfill_still_pays_levels_reached_before_it():
    session = Session()
    session.xp_total = _xp_for_level(3)            # reached Lv 3, shards not paid yet
    session.records = {1: 5.0}
    progression.backfill_xp(session)
    assert session.chest_shards == 2 * config.SHARDS_PER_LEVEL_UP

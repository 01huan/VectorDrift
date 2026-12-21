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

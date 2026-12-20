"""Experience points and player levels: constants and the pure formulas."""

from vector_drift import achievements, config, data
from vector_drift.progression import fixed_level_base_xp


def test_every_campaign_level_has_a_first_clear_xp():
    # A fixed level's first-clear XP comes from its number, so a new fixed
    # level gets one without a table entry.
    for level_id in achievements.campaign_level_ids():
        number = data.level_number(level_id)
        assert fixed_level_base_xp(level_id) == 100 + 20 * (number - 1)
    assert not hasattr(config, "XP_FIXED_LEVEL_BASE")
    assert config.XP_FIXED_LEVEL_FIRST == 100
    assert config.XP_FIXED_LEVEL_STEP == 20


def test_first_clear_xp_in_the_campaign_order():
    # Level n gives 100 + 20(n - 1): First Pull (id 15) is Level 2, the swirl
    # (id 2) Level 5, ids 5-7 are Levels 6-8, First Ramp (id 19) is Level 9,
    # Borrowed Time (id 16) Level 10, U-Turn (id 17) Level 11,
    # Winding Road (id 18) Level 15, Back Door (id 20) Level 17,
    # Grand Tour (id 21) Level 20.
    expected = {1: 100, 15: 120, 3: 140, 4: 160, 2: 180}
    expected.update({5: 200, 6: 220, 7: 240, 19: 260, 16: 280, 17: 300})
    expected.update({8: 320, 9: 340, 10: 360, 18: 380, 11: 400, 20: 420})
    expected.update({level_id: 200 + 20 * level_id for level_id in (12, 13)})   # Levels 18 and 19
    expected.update({21: 480, 14: 500})
    assert {level_id: fixed_level_base_xp(level_id) for level_id in expected} == expected


def test_first_clear_xp_follows_the_level_number(monkeypatch):
    by_id = {level.id: level for level in data.LEVELS}
    monkeypatch.setattr(data, "LEVELS", [by_id[1], by_id[5], by_id[2]])
    assert [fixed_level_base_xp(level_id) for level_id in (1, 5, 2)] == [100, 120, 140]
    assert fixed_level_base_xp(3) is None                   # not in the campaign here


def test_only_fixed_levels_have_a_first_clear_xp():
    from vector_drift.level_presets import RANDOM_LEVEL_ID
    for level_id in (RANDOM_LEVEL_ID, config.DAILY_LEVEL_ID, 1000, -1, 0, None, True):
        assert fixed_level_base_xp(level_id) is None


def test_xp_constants():
    assert config.XP_RANDOM_MAP == 150
    assert config.XP_ACHIEVEMENT_TIERS == (10, 20, 30, 40)
    assert config.XP_ACHIEVEMENT_SINGLE == 40
    assert not hasattr(config, "XP_PER_ACHIEVEMENT")
    assert config.XP_LEVEL_FIRST == 100
    assert config.XP_LEVEL_STEP == 50
    assert config.LEVEL_UP_COINS == 4
    assert config.LEVEL_MILESTONE_EVERY == 5
    assert config.LEVEL_MILESTONE_COINS == 8


def test_daily_xp_constants():
    assert config.XP_DAILY == 300
    assert config.XP_DAILY_STREAK_STEP == 30
    assert config.XP_DAILY_STREAK_CAP == 5


# --- replay decay ---------------------------------------------------------------
def test_xp_for_clear_decays_with_integer_division():
    from vector_drift.xp import xp_for_clear
    assert [xp_for_clear(260, k) for k in range(1, 9)] == [260, 130, 86, 65, 52, 43, 37, 32]


def test_xp_for_clear_never_drops_to_zero():
    from vector_drift.xp import xp_for_clear
    assert xp_for_clear(100, 200) == 1


def test_xp_for_clear_rejects_k_below_one():
    import pytest
    from vector_drift.xp import xp_for_clear
    with pytest.raises(ValueError):
        xp_for_clear(100, 0)


# --- level thresholds -----------------------------------------------------------
def test_xp_to_next_grows_by_the_step():
    from vector_drift.xp import xp_to_next
    assert [xp_to_next(level) for level in (1, 2, 3, 9, 10)] == [100, 150, 200, 500, 550]


def test_xp_to_next_rejects_levels_below_one():
    import pytest
    from vector_drift.xp import xp_to_next
    with pytest.raises(ValueError):
        xp_to_next(0)


def test_level_progress_table():
    from vector_drift.xp import level_progress
    rows = {0: (1, 0, 100), 99: (1, 99, 100), 100: (2, 0, 150),
            2699: (9, 499, 500), 2700: (10, 0, 550)}
    for total, expected in rows.items():
        progress = level_progress(total)
        assert (progress.level, progress.into, progress.needed) == expected, total


def test_level_progress_rejects_negative_xp():
    import pytest
    from vector_drift.xp import level_progress
    with pytest.raises(ValueError):
        level_progress(-1)


def test_level_progress_handles_a_huge_total_without_walking_it():
    from vector_drift.xp import level_progress, xp_to_next

    progress = level_progress(10**18)      # a corrupt cloud value: O(1), not 1e8 loops
    assert progress.level > 1
    assert 0 <= progress.into < progress.needed
    assert progress.needed == xp_to_next(progress.level)


def test_coins_for_levels_matches_the_step_by_step_sum():
    from vector_drift.xp import coins_for_levels

    expected = sum(4 + (8 if level % 5 == 0 else 0) for level in range(2, 26))
    assert coins_for_levels(1, 25) == expected
    assert coins_for_levels(1, 10**6) == 4 * (10**6 - 1) + 8 * (10**6 // 5)


# --- level-up coins -------------------------------------------------------------
def test_coins_for_levels():
    from vector_drift.xp import coins_for_levels
    assert coins_for_levels(1, 9) == 40       # 8 levels x 4, plus 8 at Lv 5
    assert coins_for_levels(1, 10) == 52
    assert coins_for_levels(4, 5) == 12


def test_coins_for_levels_pays_nothing_without_a_new_level():
    from vector_drift.xp import coins_for_levels
    assert coins_for_levels(5, 5) == 0
    assert coins_for_levels(6, 3) == 0


def test_coins_for_levels_never_pays_for_level_one():
    from vector_drift.xp import coins_for_levels
    assert coins_for_levels(0, 2) == 4


# --- achievements -----------------------------------------------------------------
def test_a_single_achievement_is_worth_40_hidden_or_not():
    from vector_drift.xp import xp_for_achievement_key
    assert xp_for_achievement_key("is_anyone_out_there") == 40
    assert xp_for_achievement_key("houston") == 40              # hidden


def test_each_tier_is_worth_its_own_xp():
    from vector_drift.xp import xp_for_achievement_key
    assert [xp_for_achievement_key(f"bounce_house.{t}") for t in (1, 2, 3, 4)] == [10, 20, 30, 40]
    assert xp_for_achievement_key("lost_in_space.1") == 10      # hidden tiered


def test_unknown_keys_are_worth_nothing():
    from vector_drift.xp import xp_for_achievement_key
    assert xp_for_achievement_key("we_have_liftoff") == 0       # a deleted achievement
    assert xp_for_achievement_key("bounce_house") == 0          # the old untiered form
    assert xp_for_achievement_key("bounce_house.5") == 0
    assert xp_for_achievement_key("is_anyone_out_there.1") == 0


# --- daily challenge ---------------------------------------------------------------
def test_daily_first_clear_grows_with_the_streak_up_to_the_cap():
    from vector_drift.xp import daily_clear_xp
    assert [daily_clear_xp(1, s) for s in range(1, 7)] == [300, 330, 360, 390, 420, 420]
    assert daily_clear_xp(1, 3) == 360
    assert daily_clear_xp(1, 12) == 420


def test_daily_later_clears_decay_without_the_streak():
    from vector_drift.xp import daily_clear_xp
    assert daily_clear_xp(2, 5) == 150
    assert daily_clear_xp(3, 1) == 100
    assert daily_clear_xp(4, 9) == 75
    assert daily_clear_xp(400, 1) == 1


def test_daily_streak_below_one_counts_as_one():
    from vector_drift.xp import daily_clear_xp
    assert daily_clear_xp(1, 0) == 300
    assert daily_clear_xp(1, -3) == 300


def test_daily_clear_xp_rejects_k_below_one():
    import pytest
    from vector_drift.xp import daily_clear_xp
    for k in (0, -1):
        with pytest.raises(ValueError):
            daily_clear_xp(k, 3)

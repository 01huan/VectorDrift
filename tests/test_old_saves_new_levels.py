"""A save from before the levels with ids 16 and up still plays everything.

Those levels sit in the middle of the campaign, so a player who was past
that place has never cleared them. Levels are never locked, and a level's id
never changes, so nothing the player had may be lost or closed.
"""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import achievements, data
from vector_drift.progression import fixed_level_base_xp
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.levels import LevelSelectScene

pytestmark = pytest.mark.usefixtures("pygame_display")

NEW = (25, 26, 19, 16, 17, 29, 23, 27, 18, 22, 28, 24, 20, 21, 30)   # in the order of play
ERA_18 = (1, 15, 3, 4, 2, 5, 6, 7, 16, 17, 8, 9, 10, 18, 11, 12, 13, 14)     # the 18 levels before 19 to 21
FIRST_21 = (1, 15, 3, 4, 2, 5, 6, 7, 19, 16, 17, 8, 9, 10, 18, 11, 20, 12, 13, 21, 14)     # before 20 and 21 moved back
ERA_21 = (1, 15, 3, 4, 2, 5, 6, 7, 19, 16, 17, 8, 9, 10, 18, 11, 12, 13, 20, 14, 21)     # the 21 levels before 22 to 24
ERA_24 = (1, 15, 3, 4, 2, 5, 6, 7, 19, 16, 17, 8, 9, 23, 10, 18, 11, 22, 12, 13, 24, 20, 14, 21)  # before 25 to 28
ERA_28 = (1, 15, 25, 3, 4, 2, 5, 26, 6, 7, 19, 16, 17, 8, 9, 23, 10, 27, 18, 11, 22, 12, 13, 28, 24,
          20, 14, 21)     # the 28 levels before 29 and 30
OLD_ORDER = (1, 15, 3, 4, 2, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14)     # the 15 levels before them


def _left(cleared):
    """The campaign levels not in ``cleared``, in the order of play."""
    return [level.id for level in data.LEVELS if level.id not in cleared]


def _manager(cleared):
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.records.update({level_id: 3.0 for level_id in cleared})
    return manager


def _select(manager):
    scene = LevelSelectScene(manager)
    manager.switch(scene)
    return scene


def _playable(scene):
    """The ids a click on their card starts, on every page."""
    started = []
    scene._start = started.append
    for _ in range(scene.page_count):
        for _card, rect in list(scene.cards):
            scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
        scene._turn(1)
    return started


def test_the_new_levels_are_the_only_change_to_the_old_order():
    ids = [level.id for level in data.LEVELS]
    assert [level_id for level_id in ids if level_id not in NEW] == list(OLD_ORDER)
    assert set(ids) - set(OLD_ORDER) == set(NEW)


@pytest.mark.parametrize("cleared", [14, 15, 8, 0], ids="cleared{}".format)
def test_every_level_stays_open_for_an_old_save(cleared):
    scene = _select(_manager(OLD_ORDER[:cleared]))
    assert set(_playable(scene)) >= set(OLD_ORDER) | set(NEW)


def test_continue_offers_the_new_levels_and_then_the_next_old_one():
    # Cleared through old level 14: only Boomerang (id 14) and the new ones are left.
    cleared = list(OLD_ORDER[:14])
    assert set(_left(cleared)) == {14, *NEW}
    for expected in _left(cleared):
        scene = _select(_manager(cleared))
        assert scene.continue_id == expected and scene.continue_button.enabled
        cleared.append(expected)


def test_the_cleared_levels_keep_their_records():
    manager = _manager(OLD_ORDER[:14])
    _select(manager)
    assert {level_id: manager.session.records.get(level_id) for level_id in OLD_ORDER[:14]} == \
        dict.fromkeys(OLD_ORDER[:14], 3.0)


def test_an_unlocked_clear_every_level_achievement_stays_unlocked():
    manager = _manager(OLD_ORDER)
    everything = {f"home_sweet_home.{tier}" for tier in range(1, 5)}
    for key in everything:
        achievements.unlock(manager, key)
    _select(manager)
    achievements.check_state(manager)               # what loading a profile runs: only 15 cleared
    assert all(achievements.is_unlocked(manager.session, key) for key in everything)


def test_the_new_levels_still_pay_their_first_clear_xp():
    assert [fixed_level_base_xp(level_id) for level_id in NEW] == [140, 240, 300, 320, 340, 380, 420, 460, 480, 520, 580, 600,
                                                                         620, 660, 680]


# --- a guest save of the game with 18 levels, read from its file ------------------------------------------
def _guest_save(cleared):
    """Write the guest save of a player who cleared ``cleared`` and read it into a new session."""
    from vector_drift.account.integration import load_guest_profile_into_session, save_guest_profile

    before = _manager(()).session
    before.records.update({level_id: 2.0 + level_id / 10 for level_id in cleared})
    before.fixed_clear_counts.update(dict.fromkeys(cleared, 2))
    before.clear_rewarded_levels.update(cleared)
    before.xp_total, before.xp_rewarded_level = 5000, 13
    before.money.amount = 77
    save_guest_profile(before)
    manager = _manager(())
    assert load_guest_profile_into_session(manager.session) is True
    return manager


def test_the_levels_after_18_only_slot_in():
    assert [level.id for level in data.LEVELS if level.id < 19] == list(ERA_18)


@pytest.mark.parametrize("cleared", [18, 10, 1], ids="cleared{}".format)
def test_a_save_of_the_18_level_game_loads_unchanged(cleared):
    done = ERA_18[:cleared]
    session = _guest_save(done).session
    assert session.records == {level_id: pytest.approx(2.0 + level_id / 10) for level_id in done}
    assert {level_id: session.fixed_clear_counts.get(level_id, 0) for level_id in ERA_18} == \
        {level_id: 2 if level_id in done else 0 for level_id in ERA_18}
    assert session.xp_total == 5000 and session.money.amount == 77     # nothing paid twice, nothing lost
    assert not set(_left(ERA_18)) & (set(session.records) | set(session.clear_rewarded_levels))


def test_every_level_stays_open_for_a_guest_save():
    scene = _select(_guest_save(ERA_18))
    assert set(_playable(scene)) >= {level.id for level in data.LEVELS}


def test_a_finished_18_level_save_is_led_to_the_levels_after_it():
    manager = _guest_save(ERA_18)
    assert {19, 20, 21} <= set(_left(ERA_18))
    for expected in _left(ERA_18):
        scene = _select(manager)
        assert scene.continue_id == expected and scene.continue_button.enabled
        manager.session.records[expected] = 3.0


# --- a save from before Back Door (id 20) and Grand Tour (id 21) moved back ---------------------------------
@pytest.mark.parametrize("cleared", [0, 16, 17, 18, 19, 20], ids="cleared{}".format)
def test_continue_visits_every_level_left_after_the_move(cleared):
    # A save made in the first order of the 21 levels: wherever it stopped,
    # Continue offers each level not cleared yet once, in the new order.
    done = FIRST_21[:cleared]
    manager = _guest_save(done)
    for expected in _left(done):
        scene = _select(manager)
        assert scene.continue_id == expected and scene.continue_button.enabled
        manager.session.records[expected] = 3.0
    assert set(manager.session.records) == {level.id for level in data.LEVELS}


@pytest.mark.parametrize("cleared", [0, 17, 20], ids="cleared{}".format)
def test_every_level_stays_open_after_the_move(cleared):
    scene = _select(_guest_save(FIRST_21[:cleared]))
    assert set(_playable(scene)) >= set(FIRST_21)


def test_next_level_leads_through_the_whole_campaign():
    route = [data.LEVELS[0].id]
    while (following := data.next_campaign_level_id(route[-1])) is not None:
        route.append(following)
    assert route == _left(()) and route[-3:] == [14, 21, 30]


# --- a save of the game with 21 levels, before First Switch, Breakthrough and Rush Hour (ids 22 to 24) ------
def test_the_levels_after_21_only_slot_in():
    assert [level.id for level in data.LEVELS if level.id < 22] == list(ERA_21)


@pytest.mark.parametrize("cleared", [0, 9, 13, 14, 16, 17, 18, 20, 21], ids="cleared{}".format)
def test_a_save_of_the_21_level_game_loads_and_continues_through_what_is_left(cleared):
    done = ERA_21[:cleared]
    manager = _guest_save(done)
    session = manager.session
    assert session.records == {level_id: pytest.approx(2.0 + level_id / 10) for level_id in done}
    assert session.xp_total == 5000 and session.money.amount == 77     # nothing paid twice, nothing lost
    assert not {22, 23, 24} & (set(session.records) | set(session.clear_rewarded_levels))
    left = _left(done)
    assert {22, 23, 24} <= set(left)
    for expected in left:                           # each once, in the new order
        scene = _select(manager)
        assert scene.continue_id == expected and scene.continue_button.enabled
        session.records[expected] = 3.0
    assert set(session.records) == {level.id for level in data.LEVELS}


def test_a_finished_21_level_save_is_led_to_the_three_new_levels():
    left = [level_id for level_id in _left(ERA_21) if level_id < 25]
    assert left == [23, 22, 24]                     # Breakthrough, First Switch, Rush Hour


@pytest.mark.parametrize("cleared", [0, 14, 21], ids="cleared{}".format)
def test_every_level_stays_open_for_a_21_level_save(cleared):
    scene = _select(_guest_save(ERA_21[:cleared]))
    assert set(_playable(scene)) >= {level.id for level in data.LEVELS}


def test_a_finished_21_level_save_keeps_its_clear_every_level_achievement():
    manager = _guest_save(ERA_21)
    achievements.unlock(manager, "home_sweet_home.4")
    achievements.check_state(manager)               # what loading a profile runs
    assert achievements.is_unlocked(manager.session, "home_sweet_home.4")


# --- a save of the game with 24 levels, before Seesaw, Jump Start, Leash and Second Wind (ids 25 to 28) ---
def test_the_levels_after_24_only_slot_in():
    assert [level.id for level in data.LEVELS if level.id < 25] == list(ERA_24)


@pytest.mark.parametrize("cleared", [2, 7, 17, 23], ids="stopped_at_level{}".format)
def test_a_save_of_the_24_level_game_loads_and_continues_through_what_is_left(cleared):
    # Stopped at level N of the 24-level game: levels 1 to N cleared there.
    done = ERA_24[:cleared]
    manager = _guest_save(done)
    session = manager.session
    assert session.records == {level_id: pytest.approx(2.0 + level_id / 10) for level_id in done}
    assert {level_id: session.fixed_clear_counts.get(level_id, 0) for level_id in ERA_24} == \
        {level_id: 2 if level_id in done else 0 for level_id in ERA_24}
    assert session.xp_total == 5000 and session.money.amount == 77     # nothing paid twice, nothing lost
    assert not {25, 26, 27, 28} & (set(session.records) | set(session.clear_rewarded_levels))
    left = _left(done)
    assert {25, 26, 27, 28} <= set(left)
    for expected in left:                           # each once, in the new order
        scene = _select(manager)
        assert scene.continue_id == expected and scene.continue_button.enabled
        session.records[expected] = 3.0
    assert set(session.records) == {level.id for level in data.LEVELS}


def test_a_save_stopped_at_level_2_of_the_24_level_game_goes_on_to_seesaw():
    scene = _select(_guest_save(ERA_24[:2]))
    assert scene.continue_id == 25                  # the new Level 3, before First Blast


def test_a_finished_24_level_save_is_led_to_the_four_new_levels():
    manager = _guest_save(ERA_24)
    left = _left(ERA_24)
    assert [level_id for level_id in left if level_id < 29] == [25, 26, 27, 28]  # Seesaw, Jump Start, Leash, Second Wind
    for expected in left:
        scene = _select(manager)
        assert scene.continue_id == expected and scene.continue_button.enabled
        manager.session.records[expected] = 3.0


def test_the_four_new_levels_pay_the_first_clear_xp_of_their_numbers():
    assert [fixed_level_base_xp(level_id) for level_id in (25, 26, 27, 28)] == [140, 240, 460, 580]


@pytest.mark.parametrize("cleared", [0, 17, 24], ids="cleared{}".format)
def test_every_level_stays_open_for_a_24_level_save(cleared):
    scene = _select(_guest_save(ERA_24[:cleared]))
    assert set(_playable(scene)) >= {level.id for level in data.LEVELS}


def test_a_finished_24_level_save_keeps_its_every_level_achievements():
    manager = _guest_save(ERA_24)
    for key in ("home_sweet_home.4", "beginners_luck.4"):
        achievements.unlock(manager, key)
    achievements.check_state(manager)               # what loading a profile runs: 24 of 28 cleared
    assert achievements.is_unlocked(manager.session, "home_sweet_home.4")
    assert achievements.is_unlocked(manager.session, "beginners_luck.4")


# --- a save of the game with 28 levels, before Plan B and Homecoming (ids 29 and 30) -------------------------
def test_the_levels_after_28_only_slot_in():
    assert [level.id for level in data.LEVELS if level.id < 29] == list(ERA_28)


@pytest.mark.parametrize("cleared", [14, 15, 28], ids="stopped_at_level{}".format)
def test_a_save_of_the_28_level_game_loads_and_continues_through_what_is_left(cleared):
    # Stopped at level N of the 28-level game: levels 1 to N cleared there.
    done = ERA_28[:cleared]
    manager = _guest_save(done)
    session = manager.session
    assert session.records == {level_id: pytest.approx(2.0 + level_id / 10) for level_id in done}
    assert {level_id: session.fixed_clear_counts.get(level_id, 0) for level_id in ERA_28} == \
        {level_id: 2 if level_id in done else 0 for level_id in ERA_28}
    assert session.xp_total == 5000 and session.money.amount == 77     # nothing paid twice, nothing lost
    assert not {29, 30} & (set(session.records) | set(session.clear_rewarded_levels))
    left = _left(done)
    assert left[0] == 29 and left[-1] == 30         # Plan B is Level 15, Homecoming the last one
    for expected in left:                           # each once, in the new order
        scene = _select(manager)
        assert scene.continue_id == expected and scene.continue_button.enabled
        session.records[expected] = 3.0
    assert set(session.records) == {level.id for level in data.LEVELS}


def test_a_save_stopped_at_the_last_level_of_the_28_level_game_goes_on_there():
    # Everything but Grand Tour cleared: Plan B first, then Grand Tour, then Homecoming.
    assert _left(ERA_28[:27]) == [29, 21, 30]


def test_a_finished_28_level_save_is_led_to_the_two_new_levels():
    assert _left(ERA_28) == [29, 30]
    assert [fixed_level_base_xp(level_id) for level_id in (29, 30)] == [380, 680]


@pytest.mark.parametrize("cleared", [0, 14, 28], ids="cleared{}".format)
def test_every_level_stays_open_for_a_28_level_save(cleared):
    scene = _select(_guest_save(ERA_28[:cleared]))
    assert set(_playable(scene)) >= {level.id for level in data.LEVELS}


def test_a_finished_28_level_save_keeps_its_every_level_achievements():
    manager = _guest_save(ERA_28)
    keys = ("home_sweet_home.4", "beginners_luck.4", "look_ma_no_hints")
    for key in keys:
        achievements.unlock(manager, key)
    achievements.check_state(manager)               # what loading a profile runs: 28 of 30 cleared
    assert all(achievements.is_unlocked(manager.session, key) for key in keys)

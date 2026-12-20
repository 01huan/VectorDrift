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

NEW = (19, 16, 17, 18, 20, 21)                               # in the order of play
ERA_18 = (1, 15, 3, 4, 2, 5, 6, 7, 16, 17, 8, 9, 10, 18, 11, 12, 13, 14)     # the 18 levels before 19 to 21
OLD_ORDER = (1, 15, 3, 4, 2, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14)     # the 15 levels before them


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
        scene._next_page()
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
    # Cleared through old level 14: only the last level and the new ones are left.
    cleared = list(OLD_ORDER[:14])
    for expected in (*NEW, 14):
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
    assert [fixed_level_base_xp(level_id) for level_id in NEW] == [260, 280, 300, 380, 420, 480]


# --- a guest save of the game with 18 levels, read from its file ------------------------------------------
def _save_of_the_18_level_game(cleared):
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


def test_the_three_levels_after_18_only_slot_in():
    ids = [level.id for level in data.LEVELS]
    assert [level_id for level_id in ids if level_id not in (19, 20, 21)] == list(ERA_18)


@pytest.mark.parametrize("cleared", [18, 10, 1], ids="cleared{}".format)
def test_a_save_of_the_18_level_game_loads_unchanged(cleared):
    done = ERA_18[:cleared]
    session = _save_of_the_18_level_game(done).session
    assert session.records == {level_id: pytest.approx(2.0 + level_id / 10) for level_id in done}
    assert {level_id: session.fixed_clear_counts.get(level_id, 0) for level_id in ERA_18} == \
        {level_id: 2 if level_id in done else 0 for level_id in ERA_18}
    assert session.xp_total == 5000 and session.money.amount == 77     # nothing paid twice, nothing lost
    assert not {19, 20, 21} & (set(session.records) | set(session.clear_rewarded_levels))


def test_every_level_stays_open_for_a_save_of_the_18_level_game():
    scene = _select(_save_of_the_18_level_game(ERA_18))
    assert set(_playable(scene)) >= {level.id for level in data.LEVELS}


def test_a_finished_18_level_save_is_led_to_the_three_new_levels():
    manager = _save_of_the_18_level_game(ERA_18)
    for expected in (19, 20, 21):
        scene = _select(manager)
        assert scene.continue_id == expected and scene.continue_button.enabled
        manager.session.records[expected] = 3.0

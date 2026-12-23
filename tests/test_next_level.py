"""The optional Next level button after clearing a fixed campaign level."""

import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config, data
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene
from vector_drift.scenes.win import WinScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager(level_id=1):
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = level_id
    return manager


def _click(scene, rect):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=rect.center))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))


# --- the routing helper -----------------------------------------------------------

def test_next_campaign_level_id_follows_the_campaign():
    order = [level.id for level in data.LEVELS]
    for level_id, after in zip(order, order[1:]):
        assert data.next_campaign_level_id(level_id) == after
    assert data.next_campaign_level_id(order[-1]) is None
    assert data.next_campaign_level_id(1) == 15             # First Drift -> First Pull
    assert data.next_campaign_level_id(15) == 25            # -> Seesaw
    assert data.next_campaign_level_id(25) == 3             # -> First Blast
    assert data.next_campaign_level_id(4) == 2              # First Wormhole -> the swirl
    assert data.next_campaign_level_id(2) == 5
    assert data.next_campaign_level_id(5) == 26            # First Extratime -> Jump Start
    assert data.next_campaign_level_id(26) == 6            # -> First Unbound
    assert data.next_campaign_level_id(8) == 29            # New Horizon -> Plan B
    assert data.next_campaign_level_id(29) == 9            # -> Ascent
    assert data.next_campaign_level_id(10) == 27           # Shortcut -> Leash
    assert data.next_campaign_level_id(27) == 18           # -> Winding Road
    assert data.next_campaign_level_id(13) == 28           # Change of Course -> Second Wind
    assert data.next_campaign_level_id(28) == 24           # -> Rush Hour
    assert data.next_campaign_level_id(21) == 30           # Grand Tour -> Homecoming
    assert data.next_campaign_level_id(30) is None         # the finale


def test_only_fixed_campaign_levels_have_a_next():
    from vector_drift.level_presets import RANDOM_LEVEL_ID
    for level_id in (RANDOM_LEVEL_ID, config.DAILY_LEVEL_ID, 1000, -1, None, "1", True):
        assert data.next_campaign_level_id(level_id) is None


def test_the_next_level_is_the_next_one_in_levels_not_the_next_id(monkeypatch):
    by_id = {level.id: level for level in data.LEVELS}
    monkeypatch.setattr(data, "LEVELS", [by_id[1], by_id[5], by_id[2]])
    assert data.next_campaign_level_id(1) == 5
    assert data.next_campaign_level_id(5) == 2
    assert data.next_campaign_level_id(2) is None          # the last one in the list
    assert data.next_campaign_level_id(3) is None          # not in the campaign any more


def test_registering_a_new_campaign_level_gives_the_last_one_a_next(monkeypatch):
    extra = data.LEVELS[-1]
    new_id = max(level.id for level in data.LEVELS) + 1
    monkeypatch.setattr(data, "LEVELS", list(data.LEVELS) + [
        SimpleNamespace(id=new_id, name=extra.name)])
    assert data.next_campaign_level_id(extra.id) == new_id
    assert data.next_campaign_level_id(new_id) is None


# --- the win screen ---------------------------------------------------------------

def test_a_fixed_level_clear_shows_the_next_button():
    manager = _manager(1)
    scene = WinScene(manager)
    manager.switch(scene)
    assert scene.next_level_id == data.LEVELS[1].id
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert scene.next_button.rect.bottom <= config.WINDOW_H
    assert scene.next_button.rect.top > scene.menu_button.rect.bottom


def test_the_next_button_starts_the_next_level_like_the_selector():
    manager = _manager(1)
    second = data.LEVELS[1].id         # Level 2, whatever its id
    # The imported function is used as the editor's starting formulas.
    from vector_drift.function_library import make_function
    imported = make_function("vortex", "-y", "x")
    manager.session.function_library = [imported]
    manager.session.imported_function_id = imported.id
    scene = WinScene(manager)
    manager.switch(scene)
    _click(scene, scene.next_button.rect)
    assert isinstance(manager.scene, GameScene)
    assert manager.session.level_id == second
    assert manager.session.fx_text == "-y"
    assert manager.session.fy_text == "x"
    # A fresh history for the new level, not a carry-over from level 1.
    assert manager.session.editor_history[0] == second
    assert manager.session.editor_history[1] == ("-y", "x")
    assert manager.session.level_source == "levels"


def test_the_last_campaign_level_has_no_next_button():
    manager = _manager(data.LEVELS[-1].id)
    scene = WinScene(manager)
    manager.switch(scene)
    assert scene.next_level_id is None
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    _click(scene, scene.next_button.rect)
    assert isinstance(manager.scene, WinScene)


def test_grand_tour_leads_to_the_finale():
    manager = _manager(21)
    scene = WinScene(manager)
    manager.switch(scene)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    _click(scene, scene.next_button.rect)
    assert isinstance(manager.scene, GameScene)
    assert manager.session.level_id == 30 == data.LEVELS[-1].id
    assert manager.scene.level.name == "Homecoming"


@pytest.mark.parametrize("level_id", [999, config.DAILY_LEVEL_ID, 1000, -1])
def test_standalone_levels_have_no_next_button(level_id):
    manager = _manager(level_id)
    scene = WinScene(manager)
    manager.switch(scene)
    assert scene.next_level_id is None
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def test_the_naming_modal_keeps_the_next_button_from_firing():
    manager = _manager(1)
    scene = WinScene(manager)
    manager.switch(scene)
    _click(scene, scene.save_function_button.rect)
    assert scene.save_popup
    _click(scene, scene.next_button.rect)
    assert isinstance(manager.scene, WinScene)
    assert manager.session.level_id == 1


def test_enter_still_replays_instead_of_advancing():
    manager = _manager(1)
    scene = WinScene(manager)
    manager.switch(scene)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
    assert isinstance(manager.scene, GameScene)
    assert manager.session.level_id == 1

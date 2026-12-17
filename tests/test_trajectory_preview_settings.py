"""The Trajectory preview setting, and where the preview is never computed (LAN Match)."""

import json
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.preferences import GamePreferences
from vector_drift.scenes import game_preview
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene
from vector_drift.scenes.menu import MenuScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _click(scene, button):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=button.rect.center))


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode=""))


def _tab(scene, name):
    _click(scene, next(button for button in scene.tabs if button.label == name))


def _screen():
    return pygame.Surface((config.WINDOW_W, config.WINDOW_H))


def _audio():
    return SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                           stop_loop=lambda *a, **k: None)


def _game(preferences):
    manager = SceneManager(_audio(), preferences=preferences)
    manager.session.level_id = 1
    game = GameScene(manager)
    manager.switch(game)
    game.editor.set_lines(["1", "0"])
    game._on_text_change(game.editor)
    game.update(0.0)
    return manager, game


# --- preferences ---------------------------------------------------------------------------

def test_the_preview_is_on_by_default(tmp_path):
    assert GamePreferences(tmp_path / "missing.json").trajectory_preview is True
    assert GamePreferences().trajectory_preview is True


def test_the_setting_is_saved_and_read_back(tmp_path):
    path = tmp_path / "game_settings.json"
    preferences = GamePreferences(path)
    preferences.trajectory_preview = False
    assert preferences.save()
    assert json.loads(path.read_text(encoding="utf-8"))["trajectory_preview"] is False
    assert GamePreferences(path).trajectory_preview is False
    preferences.trajectory_preview = True
    preferences.save()
    assert GamePreferences(path).trajectory_preview is True


@pytest.mark.parametrize("saved", [{}, {"music_volume": 40}, {"trajectory_preview": None},
                                   {"trajectory_preview": 0}, {"trajectory_preview": "no"}])
def test_an_old_or_odd_file_reads_as_on(tmp_path, saved):
    path = tmp_path / "game_settings.json"
    path.write_text(json.dumps(saved), encoding="utf-8")
    assert GamePreferences(path).trajectory_preview is True


# --- the Settings screen -------------------------------------------------------------------

def test_the_display_tab_toggles_and_saves_it(tmp_path):
    path = tmp_path / "game_settings.json"
    preferences = GamePreferences(path)
    manager = SceneManager(SimpleNamespace(play=lambda *a: None), preferences=preferences)
    manager.switch(MenuScene(manager))
    _click(manager.scene, manager.scene.settings_button)
    settings = manager.scene
    _tab(settings, "Display")
    settings.draw(_screen())
    assert settings.preview_button.label == "Preview: On"
    _click(settings, settings.preview_button)
    assert preferences.trajectory_preview is False
    assert GamePreferences(path).trajectory_preview is False
    settings.draw(_screen())
    assert settings.preview_button.label == "Preview: Off"
    _click(settings, settings.preview_button)
    assert GamePreferences(path).trajectory_preview is True


def test_turning_it_off_in_the_pause_menu_works_at_once(tmp_path):
    preferences = GamePreferences(tmp_path / "game_settings.json")
    manager, game = _game(preferences)
    assert game.preview is not None
    _key(game, pygame.K_ESCAPE)
    _click(game, {action: button for button, action in game.pause_menu.buttons()}["settings"])
    settings = game.pause_settings
    _tab(settings, "Display")
    _click(settings, settings.preview_button)
    _click(settings, settings.back_button)
    _key(game, pygame.K_ESCAPE)                 # resume
    game.update(1 / 60)
    assert game.preview is None
    preferences.trajectory_preview = True
    game.update(1 / 60)
    assert game.preview is not None


def test_off_means_the_preview_is_never_computed(tmp_path, monkeypatch):
    monkeypatch.setattr(game_preview, "compute_preview",
                        lambda *a, **k: pytest.fail("computed a preview while it is off"))
    preferences = GamePreferences(tmp_path / "game_settings.json")
    preferences.trajectory_preview = False
    _manager, game = _game(preferences)
    for fx in ("2", "3", "x"):
        game.editor.set_lines([fx, "0"])
        game._on_text_change(game.editor)
        game.update(1 / 60)
        game.draw(_screen())
    assert game.preview is None


# --- LAN Match --------------------------------------------------------------------------------

def test_lan_match_preview_is_off_unless_the_host_enables_it(monkeypatch):
    """The match default is off: nothing is computed, whatever the display setting."""
    from tests.test_versus_scene import draw, make_scene
    from vector_drift.scenes import versus_preview

    monkeypatch.setattr(versus_preview, "compute_preview",
                        lambda *a, **k: pytest.fail("computed a preview while it is off"))
    preferences = GamePreferences()
    assert preferences.trajectory_preview is True
    scene, _link = make_scene(preferences=preferences)
    scene.me_editor.set_lines(["5", "0"], record=False)
    for _ in range(3):
        scene.update(1 / 60)
        draw(scene)
    assert scene.preview is None


def test_lan_match_preview_follows_the_hosts_choice(monkeypatch):
    from tests.test_versus_scene import draw, make_scene
    from vector_drift.scenes import versus_preview

    real = versus_preview.compute_preview
    calls = []
    monkeypatch.setattr(versus_preview, "compute_preview",
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    scene, _link = make_scene(preview=True)
    scene.me_editor.set_lines(["5", "0"], record=False)
    scene.update(1 / 60)
    assert calls and scene.preview is not None
    draw(scene)
    # Only the local pane gets the picture, never the opponent window.
    assert scene._preview_layer[2].get_size() == scene.me_map.size
    # The same inputs: the cached preview is kept, not flown again.
    count = len(calls)
    scene.update(1 / 60)
    draw(scene)
    assert len(calls) == count
    # In flight there is no preview; it is not computed either.
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert scene.me.phase == "flight"
    scene.update(1 / 60)
    assert scene.preview is None


def test_the_lan_preview_consumes_nothing_of_the_run():
    from tests.test_versus_scene import make_scene
    from vector_drift.pickups import PickupState

    scene, _link = make_scene(preview=True)
    scene.me_editor.set_lines(["5", "0"], record=False)
    # Right on the launch point, so the previewed flight really flies through
    # it: passing the real list instead of copies would consume it.
    pickup = PickupState(center=scene.me.launch_pos, radius=0.6, kind="shield")
    scene.me.pickups.append(pickup)
    scene.update(1 / 60)
    assert scene.preview is not None
    assert pickup.consumed is False

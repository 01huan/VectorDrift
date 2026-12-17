"""Settings through the normal menu and flight paths."""

import json
from types import SimpleNamespace

import pygame
import pytest

from vector_drift.abilities import ability_for_key_code
from vector_drift.preferences import GamePreferences, LAUNCH, PAUSE, default_bindings
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, GameScene
from vector_drift.scenes.menu import MenuScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _click(scene, button):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=button.rect.center))


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode=""))


def _tab(scene, name):
    _click(scene, next(button for button in scene.tabs if button.label == name))


def test_a_conflicting_saved_binding_only_drops_the_conflict(tmp_path):
    path = tmp_path / "game_settings.json"
    path.write_text(json.dumps({"bindings": {
        LAUNCH: pygame.K_F1,
        PAUSE: pygame.K_F1,             # duplicates LAUNCH: dropped
        "ability_boost": pygame.K_z,
    }}), encoding="utf-8")
    preferences = GamePreferences(path)
    assert preferences.bindings.get(LAUNCH) == pygame.K_F1
    assert PAUSE not in preferences.bindings
    assert preferences.bindings.get("ability_boost") == pygame.K_z


def test_saved_binding_can_reuse_a_key_freed_by_another_action(tmp_path):
    defaults = default_bindings()
    boost = defaults["ability_boost"]
    shield = defaults["ability_shield_pulse"]
    moved = pygame.K_z
    saved = {
        "ability_boost": moved,
        "ability_shield_pulse": boost,       # freed by moving boost
        "ability_time_freeze": shield,       # freed by moving shield
    }
    for name, bindings in (("forward", saved),
                           ("reversed", dict(reversed(list(saved.items()))))):
        path = tmp_path / f"game_settings_{name}.json"
        path.write_text(json.dumps({"bindings": bindings}), encoding="utf-8")
        assert GamePreferences(path).bindings == saved


def test_a_custom_key_cannot_take_a_default_still_in_use(tmp_path):
    defaults = default_bindings()
    shield = defaults["ability_shield_pulse"]
    path = tmp_path / "game_settings.json"
    path.write_text(json.dumps({"bindings": {"ability_boost": shield}}), encoding="utf-8")
    preferences = GamePreferences(path)
    keys = {action: preferences.binding(action, default) for action, default in defaults.items()}
    assert len(set(keys.values())) == len(keys)
    assert keys["ability_shield_pulse"] == shield
    assert keys["ability_boost"] == defaults["ability_boost"]
    assert ability_for_key_code(shield, preferences).id == "ability_shield_pulse"


def test_audio_and_display_save_from_the_main_menu(tmp_path):
    path = tmp_path / "game_settings.json"
    preferences = GamePreferences(path)
    levels, display = [], []
    audio = SimpleNamespace(play=lambda *_: None, set_volumes=lambda *values: levels.append(values))
    manager = SceneManager(audio, preferences=preferences)
    manager.apply_display = lambda *values: display.append(values) or True
    manager.switch(MenuScene(manager))
    _click(manager.scene, manager.scene.settings_button)
    settings = manager.scene
    slider = settings.volume_rows[0][2]
    pos = slider.rect.center
    settings.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
    settings.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos))
    assert levels[-1] == (50, 100)

    _tab(settings, "Display")
    _click(settings, settings.mode_buttons[1])
    _click(settings, settings.size_buttons[0])
    assert display == [("windowed", 100), ("windowed", 75)]
    stored = GamePreferences(path)
    assert (stored.music_volume, stored.sfx_volume, stored.display_mode, stored.display_size) == (
        50, 100, "windowed", 75)


def test_remapped_keys_and_settings_work_without_leaving_the_flight(tmp_path, monkeypatch):
    preferences = GamePreferences(tmp_path / "game_settings.json")
    audio = SimpleNamespace(play=lambda *_: None, start_loop=lambda *_: None, stop_loop=lambda *_: None)
    manager = SceneManager(audio, preferences=preferences)
    manager.switch(GameScene(manager))
    game = manager.scene
    launches = []
    original_launch = game._try_launch

    def launch():
        launches.append(True)
        original_launch()

    monkeypatch.setattr(game, "_try_launch", launch)
    game.editor.set_lines(["5", "0"])
    game._on_text_change(game.editor)

    _key(game, pygame.K_ESCAPE)
    _click(game, {action: button for button, action in game.pause_menu.buttons()}["settings"])
    settings = game.pause_settings
    assert manager.scene is game and game.pause_menu is not None
    _tab(settings, "Controls")
    buttons = {action: button for action, _name, _keycode, button in settings.key_buttons}
    _click(settings, buttons[LAUNCH])
    _key(settings, pygame.K_F3)
    _click(settings, buttons[PAUSE])
    _key(settings, pygame.K_F3)
    assert settings.message == "That key is already in use."
    _key(settings, pygame.K_F4)
    _click(settings, buttons["ability_boost"])
    _key(settings, pygame.K_1)
    _click(settings, settings.back_button)
    assert game.pause_settings is None and manager.scene is game
    _key(game, pygame.K_F4)
    assert game.pause_menu is None
    _key(game, pygame.K_RETURN)
    assert not launches
    _key(game, pygame.K_F3)
    assert launches == [True] and game.state == FLIGHT
    _key(game, pygame.K_F4)
    _click(game, {action: button for button, action in game.pause_menu.buttons()}["settings"])
    flight_time = game.flight.time
    manager.update(0.25)
    assert game.flight.time == flight_time
    _click(game.pause_settings, game.pause_settings.back_button)
    _key(game, pygame.K_F4)
    game.update(0.25)
    assert game.flight.time > flight_time
    loaded = GamePreferences(preferences.path)
    assert ability_for_key_code(pygame.K_1, loaded).id == "ability_boost"
    assert ability_for_key_code(pygame.K_b, loaded) is None

"""The Settings screen's Data tab: the play log switch."""

import json

import pygame
import pytest

from vector_drift import config, i18n
from vector_drift.play_log import PlayLog
from vector_drift.preferences import GamePreferences
from vector_drift.scenes import settings as settings_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, GameScene
from vector_drift.scenes.menu import MenuScene
from vector_drift.scenes.settings import TABS, SettingsScene

pytestmark = pytest.mark.usefixtures("pygame_display")

NOTES = ("Saved on this computer only, never uploaded.",
         "Records each launch (with its formulas), its result and which help you opened.")


class Audio:
    def play(self, *a, **k):
        pass

    def start_loop(self, *a, **k):
        pass

    def stop_loop(self, *a, **k):
        pass

    def toggle_mute(self):
        pass


def _click(scene, button):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=button.rect.center))


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))


def _tab(scene, name):
    _click(scene, next(button for button in scene.tabs if button.label == name))


def _screen():
    return pygame.Surface((config.WINDOW_W, config.WINDOW_H))


def _setup(tmp_path):
    preferences = GamePreferences(tmp_path / "game_settings.json")
    log_path = tmp_path / "play_log.jsonl"
    manager = SceneManager(Audio(), preferences=preferences,
                           play_log=PlayLog(log_path, enabled=lambda: preferences.play_log))
    return manager, preferences, log_path


def _launches(path):
    if not path.exists():
        return 0
    return sum(json.loads(line)["event"] == "launch" for line in path.read_text(encoding="utf-8").splitlines())


def test_data_is_the_fifth_tab_and_the_tabs_share_the_width():
    assert TABS[-1] == "Data" and len(TABS) == 5
    manager = SceneManager(Audio())
    scene = SettingsScene(manager)
    widths = {button.rect.w for button in scene.tabs}
    assert len(widths) == 1
    assert scene.tabs[-1].rect.right <= scene.right


def test_the_data_tab_toggles_and_saves_the_play_log(tmp_path):
    manager, preferences, _log = _setup(tmp_path)
    manager.switch(MenuScene(manager))
    _click(manager.scene, manager.scene.settings_button)
    settings = manager.scene
    _tab(settings, "Data")
    settings.draw(_screen())
    button = settings.log_button
    assert (button.label, button.style) == ("Log: On", "primary")
    assert button.rect.size == (config.px(160), config.px(42))
    _click(settings, button)
    assert preferences.play_log is False
    assert GamePreferences(tmp_path / "game_settings.json").play_log is False
    settings.draw(_screen())
    assert (button.label, button.style) == ("Log: Off", "plain")
    _click(settings, button)
    assert GamePreferences(tmp_path / "game_settings.json").play_log is True


def test_the_tab_draws_its_title_button_and_two_notes(tmp_path, monkeypatch):
    drawn = []
    real = settings_module.draw_text

    def spy(surface, text, *args, **kwargs):
        drawn.append(text)
        return real(surface, text, *args, **kwargs)

    monkeypatch.setattr(settings_module, "draw_text", spy)
    manager, _preferences, _log = _setup(tmp_path)
    scene = SettingsScene(manager)
    _tab(scene, "Data")
    scene.draw(_screen())
    assert "Play log" in drawn
    assert all(note in drawn for note in NOTES)


def test_off_stops_launches_from_being_written_and_on_brings_them_back(tmp_path):
    manager, preferences, log_path = _setup(tmp_path)
    manager.session.level_id = 1
    manager.session.fx_text, manager.session.fy_text = "1", "0"
    game = GameScene(manager)
    manager.switch(game)

    def launch():
        _key(game, pygame.K_RETURN)
        assert game.state == FLIGHT
        game._abort()

    launch()
    assert _launches(log_path) == 1
    preferences.play_log = False
    launch()
    assert _launches(log_path) == 1
    preferences.play_log = True
    launch()
    assert _launches(log_path) == 2


def test_the_switch_works_in_the_settings_of_the_pause_menu(tmp_path):
    manager, preferences, log_path = _setup(tmp_path)
    manager.session.level_id = 1
    manager.session.fx_text, manager.session.fy_text = "1", "0"
    game = GameScene(manager)
    manager.switch(game)
    _key(game, pygame.K_ESCAPE)
    _click(game, {action: button for button, action in game.pause_menu.buttons()}["settings"])
    settings = game.pause_settings
    _tab(settings, "Data")
    _click(settings, settings.log_button)
    assert preferences.play_log is False
    assert GamePreferences(tmp_path / "game_settings.json").play_log is False
    _click(settings, settings.back_button)
    _key(game, pygame.K_ESCAPE)                 # resume
    _key(game, pygame.K_RETURN)
    assert game.state == FLIGHT
    assert _launches(log_path) == 0


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_every_new_string_is_translated(language):
    for text in ("Data", "Play log", "Log: On", "Log: Off", *NOTES):
        assert i18n._CATALOGS[language].get(text), (language, text)

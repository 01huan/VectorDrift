"""The Text / Blocks tabs above the game editor: where they show, the saved choice, locking.

config.BUILDER_TAB keeps them hidden until the whole Builder works; these
tests turn it on (the `tabs_on` fixture) to reach them.
"""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, data
from vector_drift.level_presets import RANDOM_LEVEL_ID
from vector_drift.preferences import EDITOR_MODES, GamePreferences
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, SETUP, GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    monkeypatch.setattr(game_module, "run_solver_async", lambda solver, level, **kw: SimpleNamespace(
        running=True, cancel=lambda: None, error=None, result=None))


@pytest.fixture
def tabs_on(monkeypatch):
    monkeypatch.setattr(config, "BUILDER_TAB", True)


def _manager(tmp_path=None):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    prefs = GamePreferences(tmp_path / "prefs.json") if tmp_path is not None else None
    manager = SceneManager(audio, preferences=prefs)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager


def _scene(level_id=1, manager=None, tmp_path=None):
    manager = manager or _manager(tmp_path)
    manager.session.level_id = level_id
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def _click(scene, rect):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        scene.handle_event(pygame.event.Event(kind, pos=rect.center, button=1))


def _draw(scene):
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def test_the_tabs_are_on():
    assert config.BUILDER_TAB is True
    scene = _scene(1)
    assert scene.builder_tabs_shown and scene.editor_mode == "text"
    _draw(scene)


def test_the_switch_still_hides_them(monkeypatch):
    monkeypatch.setattr(config, "BUILDER_TAB", False)
    scene = _scene(1)
    assert not scene.builder_tabs_shown and scene.editor_mode == "text"
    _draw(scene)


@pytest.mark.usefixtures("tabs_on")
@pytest.mark.parametrize("level_id", [1, 8, 14, RANDOM_LEVEL_ID, config.DAILY_LEVEL_ID])
def test_fixed_daily_and_random_levels_show_the_tabs(level_id):
    scene = _scene(level_id)
    assert scene.builder_tabs_shown
    assert [tab.label for tab in scene.builder_tabs] == ["Text", "Blocks"]
    _draw(scene)


@pytest.mark.usefixtures("tabs_on")
def test_a_custom_level_shows_the_tabs_too():
    from vector_drift.field_blocks import compose

    custom = data.LevelSpec(id=4321, name="Mine", start=(0.0, 0.0), target_center=(5.0, 0.0),
                            target_radius=1.0, ship_id="ship01")
    data.register_custom_level(custom)
    manager = _manager()
    manager.session.custom_level_ids.add(custom.id)
    manager.session.level_source = "level_editor"
    scene = _scene(custom.id, manager)
    assert scene.builder_tabs_shown
    _click(scene, scene.builder_tabs[1].rect)
    assert scene.on_blocks_tab
    scene.add_block("push")
    assert scene.editor.lines == list(compose(scene.block_list.blocks))
    assert scene.valid
    _draw(scene)


@pytest.mark.usefixtures("tabs_on")
def test_a_community_level_shows_the_tabs_too():
    spec = data.LevelSpec(id=data.community_level_id("row-1"), name="Theirs", start=(0.0, 0.0),
                          target_center=(5.0, 0.0), target_radius=1.0, ship_id="ship01")
    data.register_community_level(spec)
    manager = _manager()
    manager.session.level_source = "community"
    scene = _scene(spec.id, manager)
    assert scene.builder_tabs_shown
    _draw(scene)


@pytest.mark.usefixtures("tabs_on")
def test_tutorial_and_lesson_screens_show_no_tabs():
    from vector_drift.scenes.tutorial_basics import BasicsScene
    from vector_drift.scenes.tutorial_menu import open_blocks_lesson
    manager = _manager()
    basics = BasicsScene(manager, 0)
    assert not basics.builder_tabs_shown
    lesson = open_blocks_lesson(manager, 0)
    manager.switch(lesson)
    assert not lesson.page.game.builder_tabs_shown


@pytest.mark.usefixtures("tabs_on")
def test_a_blocks_step_never_changes_the_saved_tab(tmp_path):
    from vector_drift.scenes.tutorial_basics import BasicsScene
    manager = _manager(tmp_path)
    manager.preferences.editor_mode = "text"
    scene = BasicsScene(manager, 3)
    assert scene.on_blocks_tab
    _click(scene, scene.builder_tabs[1].rect)          # the tab is already active
    assert manager.preferences.editor_mode == "text"
    assert GamePreferences(tmp_path / "prefs.json").editor_mode == "text"


@pytest.mark.usefixtures("tabs_on")
def test_text_is_the_default_and_the_choice_is_saved(tmp_path):
    scene = _scene(1, tmp_path=tmp_path)
    assert scene.editor_mode == "text"
    _click(scene, scene.builder_tabs[1].rect)
    assert scene.editor_mode == "blocks"
    assert scene.manager.preferences.editor_mode == "blocks"
    assert GamePreferences(tmp_path / "prefs.json").editor_mode == "blocks"
    # The next level starts on the tab chosen last.
    again = _scene(2, manager=scene.manager)
    assert again.editor_mode == "blocks"
    _draw(again)
    _click(again, again.builder_tabs[0].rect)
    assert GamePreferences(tmp_path / "prefs.json").editor_mode == "text"


def test_the_preference_only_takes_text_or_blocks(tmp_path):
    path = tmp_path / "prefs.json"
    assert EDITOR_MODES == ("text", "blocks")
    assert GamePreferences(path).editor_mode == "text"
    path.write_text('{"editor_mode": "graph"}', encoding="utf-8")
    assert GamePreferences(path).editor_mode == "text"


def test_with_the_tabs_hidden_a_saved_blocks_choice_still_opens_text(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BUILDER_TAB", False)
    manager = _manager(tmp_path)
    manager.preferences.editor_mode = "blocks"
    assert _scene(1, manager).editor_mode == "text"


@pytest.mark.usefixtures("tabs_on")
def test_typing_on_the_blocks_tab_never_reaches_the_editor():
    scene = _scene(1)
    _click(scene, scene.builder_tabs[1].rect)
    before = list(scene.editor.lines)
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="9"))
    assert scene.editor.lines == before


@pytest.mark.usefixtures("tabs_on")
def test_in_flight_the_tabs_still_switch_but_nothing_is_edited():
    scene = _scene(1)
    scene.editor.set_lines(["5", "0"])
    scene._try_launch()
    assert scene.state == FLIGHT and not scene.editor.enabled
    _click(scene, scene.builder_tabs[1].rect)
    assert scene.editor_mode == "blocks"
    _draw(scene)
    _click(scene, scene.builder_tabs[0].rect)
    assert scene.editor_mode == "text" and scene.state == FLIGHT
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="9"))
    assert scene.editor.lines == ["5", "0"]


@pytest.mark.usefixtures("tabs_on")
def test_the_run_button_still_launches_from_the_blocks_tab():
    scene = _scene(1)
    scene.editor.set_lines(["5", "0"])
    _click(scene, scene.builder_tabs[1].rect)
    assert scene.state == SETUP
    _click(scene, scene.run_button.rect)
    assert scene.state == FLIGHT

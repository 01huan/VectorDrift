"""The lesson "What is a vector field?": its screen, page buttons and how it is left."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes import lesson as lesson_module
from vector_drift.scenes import lesson_pages
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.lesson import LessonScene
from vector_drift.scenes.levels import LevelSelectScene
from vector_drift.scenes.tutorial_menu import TutorialMenuScene
from vector_drift.scenes.tutorial_play import BORROWED
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager


def _open(index=0, manager=None):
    manager = manager or _manager()
    scene = LessonScene(manager, index)
    manager.switch(scene)
    return manager, scene


def _click(scene, pos):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        scene.handle_event(pygame.event.Event(kind, button=1, pos=pos))


def _press(scene, label):
    _click(scene, next(b for b in scene.buttons() if b.label == label).rect.center)


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))


def _labels(scene):
    return [b.label for b in scene.buttons()]


def _draw(scene):
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    return surface


# --- page 3: the task and the function list ---------------------------------------------------
def test_the_try_page_hides_and_shows_the_function_list():
    _, scene = _open(2)
    page = scene.page
    assert page.functions_button.label == "Show all functions"
    _click(scene, page.functions_button.rect.center)
    assert page.show_functions
    assert page.functions_button.label == "Hide functions"
    _draw(scene)
    _click(scene, page.functions_button.rect.center)
    assert not page.show_functions


def _fly(scene, fx, fy, frames=600):
    game = scene.page.game
    game.editor.set_lines([fx, fy])
    game._on_text_change(game.editor)
    game._try_launch()
    for _ in range(frames):
        scene.update(1 / 60)
        if game.fast:
            break
    return game


def test_the_try_page_marks_the_task_done_at_10m_s(monkeypatch):
    _, scene = _open(2)
    shown = []
    real = lesson_pages.fit_text
    monkeypatch.setattr(lesson_pages, "fit_text",
                        lambda text, *a, **k: shown.append(text) or real(text, *a, **k))
    _draw(scene)
    assert shown == []                          # not done yet: no line
    game = _fly(scene, "-2.5x", "0")
    assert game.fast and game.max_speed >= 10.0
    _draw(scene)
    assert shown == [tutorial().lesson.pages[2].success]


def test_the_default_pull_does_not_complete_the_task():
    """The prefilled -x, -y peaks at 7 m/s: the task must not pass by itself."""
    _, scene = _open(2)
    game = _fly(scene, "-x", "-y")
    assert not game.fast and game.max_speed < 10.0


# --- how it is reached ------------------------------------------------------------------------
def test_the_tutorial_menu_opens_page_1():
    manager = _manager()
    menu = TutorialMenuScene(manager)
    manager.switch(menu)
    _click(menu, next(b for b, _action in menu.buttons if b.label == "What is a vector field?").rect.center)
    assert isinstance(manager.scene, LessonScene) and manager.scene.index == 0


# --- the frame --------------------------------------------------------------------------------
@pytest.mark.parametrize("index", [0, 1, 2])
def test_each_page_shows_the_lesson_title_its_number_its_title_and_its_text(index, monkeypatch):
    drawn, rich = [], []
    real_text, real_rich = lesson_module.draw_text, lesson_module.draw_rich
    monkeypatch.setattr(lesson_module, "draw_text",
                        lambda s, text, *a, **k: drawn.append(text) or real_text(s, text, *a, **k))
    monkeypatch.setattr(lesson_module, "draw_rich",
                        lambda s, text, *a, **k: rich.append(text) or real_rich(s, text, *a, **k))
    _, scene = _open(index)
    _draw(scene)
    page = tutorial().lesson.pages[index]
    assert "What is a vector field?" in drawn and f"{index + 1} / 3" in drawn
    assert page.title in drawn and page.text in rich


@pytest.mark.parametrize("index", [0, 1, 2])
def test_everything_fits_on_the_screen(index):
    _, scene = _open(index)
    window = pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H)
    rects = [b.rect for b in scene.buttons()] + [scene.map_rect]
    assert all(window.contains(r) for r in rects)
    assert not any(a.colliderect(b) for k, a in enumerate(rects) for b in rects[k + 1:])
    assert scene.text_bottom <= scene.controls_top
    back = next(b for b in scene.buttons() if b.label == "Back")
    assert back.rect.right < config.WINDOW_W // 4 and back.rect.bottom < config.WINDOW_H // 8


def test_the_map_keeps_the_shape_of_the_game_map():
    _, scene = _open()
    assert scene.map_rect.w / scene.map_rect.h == pytest.approx(
        config.WORLD_HALF_W / config.WORLD_HALF_H, rel=0.005)


def test_the_map_shows_the_page_s_field():
    _, scene = _open(0)
    assert scene.page.game.field.at(3.0, 1.0) == pytest.approx((-3.0, 0.0))


# --- page buttons -----------------------------------------------------------------------------
def test_which_buttons_each_page_has():
    assert _labels(_open(0)[1]) == ["Back", "Next"]
    assert _labels(_open(1)[1]) == ["Back", "Prev", "Next"]
    assert _labels(_open(2)[1]) == ["Back", "Prev", "Done"]


def test_next_and_prev_turn_the_pages():
    manager, scene = _open()
    _press(scene, "Next")
    assert scene.index == 1
    _press(scene, "Next")
    assert scene.index == 2
    _press(scene, "Prev")
    assert scene.index == 1
    _press(scene, "Prev")
    assert scene.index == 0 and manager.scene is scene


def test_page_1_has_no_prev_and_a_click_there_does_nothing():
    _, scene = _open(1)
    spot = next(b for b in scene.buttons() if b.label == "Prev").rect.center
    _press(scene, "Prev")
    _click(scene, spot)
    assert scene.index == 0


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("how", ["back", "esc"])
def test_back_and_esc_return_to_the_tutorial_menu(index, how):
    manager, scene = _open(index)
    if how == "back":
        _press(scene, "Back")
    else:
        _key(scene, pygame.K_ESCAPE)
    assert isinstance(manager.scene, TutorialMenuScene)


def test_done_goes_to_level_select():
    manager, scene = _open(2)
    _press(scene, "Done")
    assert isinstance(manager.scene, LevelSelectScene)


# --- the session is given back ------------------------------------------------------------------
@pytest.mark.parametrize("how", ["back", "esc", "done", "switched away"])
def test_leaving_gives_the_session_back(how):
    manager = _manager()
    session = manager.session
    session.level_id, session.ship_id, session.random_seed = 4, "ship04", 77
    session.fx_text, session.fy_text = "2", "y"
    session.editor_history = (4, ("2", "y"), [])
    before = {key: getattr(session, key) for key in BORROWED}
    _, scene = _open(manager=manager)
    _press(scene, "Next")
    _press(scene, "Next")
    assert session.fx_text != "2"                   # the lesson did borrow it
    if how == "back":
        _press(scene, "Back")
    elif how == "esc":
        _key(scene, pygame.K_ESCAPE)
    elif how == "done":
        _press(scene, "Done")
    else:
        manager.switch(TutorialMenuScene(manager))
    assert {key: getattr(session, key) for key in BORROWED} == before


def test_the_session_is_given_back_before_the_next_screen_is_built(monkeypatch):
    """Level select opens on the page of the session's level."""
    from vector_drift.scenes import levels
    seen = []
    real = levels.LevelSelectScene
    monkeypatch.setattr(levels, "LevelSelectScene",
                        lambda manager: seen.append(manager.session.fx_text) or real(manager))
    manager = _manager()
    manager.session.fx_text = "mine"
    _, scene = _open(2, manager)
    _press(scene, "Done")
    assert seen == ["mine"]


def test_the_lesson_counts_for_nothing():
    _, scene = _open()
    assert scene.counts_for_progress is False


def test_leaving_stops_the_page():
    manager, scene = _open()
    stopped = []
    scene.page.game.on_exit = lambda: stopped.append(True)
    manager.switch(TutorialMenuScene(manager))
    assert stopped


# --- any lesson ------------------------------------------------------------------------------------
def test_it_shows_the_vector_field_lesson_unless_given_another():
    _, scene = _open()
    assert scene.lesson is tutorial().lesson


def test_it_shows_the_lesson_it_is_given():
    from dataclasses import replace
    other = replace(tutorial().lesson, title="Another lesson", pages=tutorial().lesson.pages[1:])
    manager = _manager()
    scene = LessonScene(manager, 0, lesson=other)
    manager.switch(scene)
    assert scene.lesson is other and scene.page.spec is other.pages[0]
    assert scene.counter_text == "1 / 2"
    _draw(scene)
    _press(scene, "Next")
    assert _labels(scene) == ["Back", "Prev", "Done"]


def test_done_goes_where_the_caller_says():
    manager = _manager()
    scene = LessonScene(manager, 2, done=TutorialMenuScene)
    manager.switch(scene)
    _press(scene, "Done")
    assert isinstance(manager.scene, TutorialMenuScene)


# --- closed by its caller (a lesson over a paused level) -------------------------------------------
@pytest.mark.parametrize("how", ["back", "esc", "done"])
def test_on_close_closes_the_lesson_without_switching_screens(how):
    from vector_drift.scenes.tutorial_menu import open_blocks_lesson
    manager = _manager()
    session = manager.session
    session.level_id, session.ship_id, session.random_seed = 4, "ship04", 77
    session.fx_text, session.fy_text = "7", "y"     # an Fx no page of the lesson writes
    session.editor_history = (4, ("7", "y"), [])
    before = {key: getattr(session, key) for key in BORROWED}
    host = TutorialMenuScene(manager)
    manager.switch(host)
    closed = []
    last = len(tutorial().blocks_lesson.pages) - 1
    scene = open_blocks_lesson(manager, last if how == "done" else 1,
                               on_close=lambda: closed.append(manager.session.fx_text))
    assert session.fx_text != "7"                   # the lesson did borrow it
    if how == "back":
        _press(scene, "Back")
    elif how == "esc":
        _key(scene, pygame.K_ESCAPE)
    else:
        _press(scene, "Done")
    assert closed == ["7"]                          # once, with the session already given back
    assert manager.scene is host
    assert {key: getattr(session, key) for key in BORROWED} == before


def test_without_on_close_leaving_still_switches_screens():
    from vector_drift.scenes.tutorial_menu import open_blocks_lesson
    manager = _manager()
    scene = open_blocks_lesson(manager, 1)
    manager.switch(scene)
    _press(scene, "Back")
    assert isinstance(manager.scene, TutorialMenuScene)


def test_on_close_is_passed_to_the_lesson():
    closed = []
    scene = LessonScene(_manager(), 0, on_close=lambda: closed.append(True))
    _key(scene, pygame.K_ESCAPE)
    assert closed == [True]

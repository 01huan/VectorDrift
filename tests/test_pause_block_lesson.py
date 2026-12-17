"""A Field Blocks lesson page opened over a paused level (from the formula help).

The level stays exactly as it was: its flight, formulas, blocks, undo
history, lives and ship. Nothing done in the lesson counts for achievements.
"""

import copy
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.formula_help import FormulaHelp
from vector_drift.scenes.game import FLIGHT, GameScene
from vector_drift.scenes.game_layout import ARRIVED
from vector_drift.scenes.lesson import LessonScene
from vector_drift.scenes.tutorial_play import BORROWED
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")

BLOCK_IDS = ("push", "pull", "swirl", "ramp", "switch")
LEVEL_5 = 2                     # the level id of level 5 (LEVELS is not in id order)


def _manager():
    sounds = []
    audio = SimpleNamespace(play=lambda *a, **k: sounds.append(("play",) + a),
                            start_loop=lambda name: sounds.append(("start", name)),
                            stop_loop=lambda name: sounds.append(("stop", name)))
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.sounds = sounds
    return manager


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))


def _click(scene, pos):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        scene.handle_event(pygame.event.Event(kind, button=1, pos=pos))


def _paused_flight(level_id=LEVEL_5):
    """A level in flight, a moment after the launch, with the pause menu open."""
    manager = _manager()
    manager.session.level_id = level_id
    scene = GameScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["0.5", "0.2"])
    scene._on_text_change(scene.editor)
    scene._try_launch()
    assert scene.state == FLIGHT
    for _ in range(10):
        scene.update(1 / 60)
    _key(scene, pygame.K_ESCAPE)
    assert scene.pause_menu is not None
    return manager, scene


def _contents(value):
    """A copy of ``value`` that compares by what it holds, objects (undo steps) by their fields."""
    if isinstance(value, (list, tuple, set, frozenset)):
        return (type(value).__name__, [_contents(item) for item in value])
    if isinstance(value, dict):
        return {key: _contents(item) for key, item in value.items()}
    if hasattr(value, "__dict__"):
        return (type(value).__name__, _contents(vars(value)))
    if hasattr(type(value), "__slots__"):
        return (type(value).__name__,
                {name: _contents(getattr(value, name)) for name in type(value).__slots__})
    return copy.deepcopy(value)


def _snapshot(scene):
    session = scene.session
    flight = scene.flight
    return {
        "state": scene.state,
        "flight": (flight.time, flight.x, flight.y, flight.vx, flight.vy, flight.running),
        "trail": list(flight.trail),
        "editor": list(scene.editor.lines),
        "session": {key: getattr(session, key, None) for key in BORROWED},
        "session contents": {key: _contents(getattr(session, key, None)) for key in BORROWED},
        "lives": scene.lives,
        "ship": scene.ship,
    }


def _use_solution_and_launch(lesson):
    page = lesson.page
    page.editor.set_block(page.spec.solution)
    page.block_changed(page.spec.solution)
    _click(lesson, page.launch_button.rect.center)
    assert page.game.state == FLIGHT


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_it_opens_the_page_of_the_block(block_id):
    _, scene = _paused_flight()
    scene._open_block_lesson(block_id)
    lesson = scene.pause_lesson
    assert isinstance(lesson, LessonScene)
    assert lesson.lesson is tutorial().blocks_lesson
    assert lesson.page.spec.id == block_id


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_the_level_is_exactly_as_it_was_after_the_lesson(block_id):
    manager, scene = _paused_flight()
    before = _snapshot(scene)
    scene._open_block_lesson(block_id)
    lesson = scene.pause_lesson
    _use_solution_and_launch(lesson)
    for _ in range(60):
        scene.update(1 / 60)                        # the lesson flies, the level does not
    assert scene.flight.time == before["flight"][0]
    _key(scene, pygame.K_ESCAPE)                    # Esc in the lesson: back to the help
    assert scene.pause_lesson is None
    assert manager.scene is scene
    assert _snapshot(scene) == before


@pytest.mark.parametrize("how", ["back", "esc", "done"])
def test_back_esc_and_done_return_to_the_formula_help(how):
    manager, scene = _paused_flight()
    help_ = scene.pause_help = FormulaHelp()
    menu = scene.pause_menu
    pages = [p.id for p in tutorial().blocks_lesson.pages]
    scene._open_block_lesson(pages[-1] if how == "done" else "swirl")
    lesson = scene.pause_lesson
    if how == "back":
        _click(scene, lesson.back_button.rect.center)
    elif how == "esc":
        _key(scene, pygame.K_ESCAPE)
    else:
        _click(scene, lesson.next_button.rect.center)
    assert scene.pause_lesson is None
    assert scene.pause_help is help_ and scene.pause_menu is menu
    assert manager.scene is scene


def test_the_level_does_not_fly_while_the_lesson_is_open():
    _, scene = _paused_flight()
    scene._open_block_lesson("push")
    frozen = (scene.flight.time, scene.flight.x, scene.flight.y)
    t = scene.t
    for _ in range(30):
        scene.update(1 / 60)
    assert (scene.flight.time, scene.flight.x, scene.flight.y) == frozen
    assert scene.t == pytest.approx(t + 30 / 60)


def test_events_go_to_the_lesson_before_the_help():
    _, scene = _paused_flight()
    scene.pause_help = FormulaHelp()
    seen = []
    scene._open_block_lesson("pull")
    scene.pause_lesson.handle_event = lambda event: seen.append(event.type)
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(5, 5), rel=(0, 0),
                                          buttons=(0, 0, 0)))
    assert seen == [pygame.MOUSEMOTION]


def test_only_the_lesson_is_drawn_while_open():
    _, scene = _paused_flight()
    scene._open_block_lesson("ramp")
    drawn = []
    real = scene.pause_lesson.draw
    scene.pause_lesson.draw = lambda surface: drawn.append(True) or real(surface)
    scene._draw_plot = lambda surface: pytest.fail("the level was drawn under the lesson")
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert drawn == [True]


def test_launches_in_the_lesson_count_for_no_achievement():
    _, scene = _paused_flight()
    before = copy.deepcopy(scene.session.achievement_progress)
    scene._open_block_lesson("push")
    assert scene.counts_for_progress is False
    _use_solution_and_launch(scene.pause_lesson)
    for _ in range(600):
        scene.update(1 / 60)
    _key(scene, pygame.K_ESCAPE)
    assert scene.session.achievement_progress == before
    assert getattr(scene, "counts_for_progress", True) is True
    assert "counts_for_progress" not in vars(scene)


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_reaching_the_planet_in_the_lesson_clears_its_page(block_id):
    manager, scene = _paused_flight()
    scene._open_block_lesson(block_id)
    lesson = scene.pause_lesson
    _use_solution_and_launch(lesson)
    game = lesson.page.game
    for _ in range(int(12 * 60)):
        scene.update(1 / 60)
        if game.state == ARRIVED:
            break
    assert game.state == ARRIVED
    assert block_id in manager.session.blocks_lesson_cleared


def test_closing_stops_the_lesson_page():
    manager, scene = _paused_flight()
    scene._open_block_lesson("swirl")
    _use_solution_and_launch(scene.pause_lesson)
    scene.update(1 / 60)
    manager.sounds.clear()
    _key(scene, pygame.K_ESCAPE)
    assert ("stop", "thruster_loop") in manager.sounds


def test_leaving_the_level_with_the_lesson_open_stops_it():
    manager, scene = _paused_flight()
    scene._open_block_lesson("swirl")
    stopped = []
    real = scene.pause_lesson.on_exit
    scene.pause_lesson.on_exit = lambda: stopped.append(True) or real()
    scene.on_exit()
    assert stopped == [True]
    assert {key: getattr(scene.session, key, None) for key in BORROWED}["level_id"] == LEVEL_5


def test_resume_after_the_lesson_carries_on_the_flight():
    _, scene = _paused_flight()
    before = _snapshot(scene)
    scene._open_block_lesson("pull")
    _key(scene, pygame.K_ESCAPE)                    # the lesson
    _key(scene, pygame.K_ESCAPE)                    # the pause menu: resume
    assert scene.pause_menu is None and scene.state == FLIGHT
    scene.update(1 / 60)
    assert scene.flight.time - before["flight"][0] == pytest.approx(1 / 60, abs=0.02)

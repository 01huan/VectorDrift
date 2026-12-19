"""The block pages of the lesson "Field Blocks": the left column, the map, Launch and Reset."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.field_blocks import compose, describe
from vector_drift.physics import Outcome
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game_layout import ARRIVED, FLIGHT, SETUP
from vector_drift.scenes.lesson import LessonScene
from vector_drift.scenes.lesson_block_page import BlockPageView
from vector_drift.scenes.tutorial_menu import TutorialMenuScene
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")

LESSON = tutorial().blocks_lesson
PUSH, PULL, ADDING, SWIRL, STRETCH, RAMP, SWITCH = range(7)


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager


def _open(index=0, manager=None):
    manager = manager or _manager()
    scene = LessonScene(manager, index, lesson=LESSON, done=TutorialMenuScene)
    manager.switch(scene)
    scene.update(0.0)
    return manager, scene


def _click(scene, pos):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        scene.handle_event(pygame.event.Event(kind, button=1, pos=pos))


def _press(scene, label):
    buttons = scene.buttons() + scene.page.buttons()
    _click(scene, next(b for b in buttons if b.label == label).rect.center)


def _draw(scene):
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    return surface


def _texts(monkeypatch, scene):
    """Every text the lesson draws, in English."""
    from vector_drift import ui_fonts
    from vector_drift.scenes import lesson, lesson_block_page, tutorial_play
    seen = []
    real = ui_fonts.draw_text

    def spy(surface, text, *a, **k):
        seen.append(str(text))
        return real(surface, text, *a, **k)
    for module in (lesson, lesson_block_page, tutorial_play):
        monkeypatch.setattr(module, "draw_text", spy)
    _draw(scene)
    return seen


def _fly(scene, limit=12.0):
    """Update until the flight ends (the page puts the ship back at the start)."""
    game = scene.page.game
    t = 0.0
    while game.state == FLIGHT and t < limit:
        scene.update(1 / 60)
        t += 1 / 60
    return game


def _settle(scene):
    """Let a reached planet's moment pass."""
    for _ in range(int(config.WIN_DELAY * 60) + 10):
        scene.update(1 / 60)


def _use_solution(scene):
    page = scene.page
    page.editor.set_block(page.spec.solution)
    page.block_changed(page.spec.solution)


# --- what the page shows ---------------------------------------------------------------------
def test_a_block_page_is_made_for_kind_block():
    _, scene = _open()
    assert isinstance(scene.page, BlockPageView)
    assert scene.counter_text == "1 / 8" and scene.lesson.title == "Field Blocks"


def test_the_editor_shows_only_the_page_editable_names():
    _, scene = _open(SWIRL)
    assert [row.name for row in scene.page.editor.rows] == ["a", "b", "direction"]
    assert scene.page.editor.block == LESSON.pages[SWIRL].block


def test_the_fixed_blocks_are_read_only_lines(monkeypatch):
    _, scene = _open(ADDING)
    assert scene.page.fixed_lines() == ["Push: Fx = 3, Fy = 0 (fixed)"]
    texts = _texts(monkeypatch, scene)
    assert "Push: Fx = 3, Fy = 0 (fixed)" in texts
    _, first = _open(PUSH)
    assert first.page.fixed_lines() == []


def test_the_formula_follows_the_block(monkeypatch):
    _, scene = _open(ADDING)
    page, spec = scene.page, LESSON.pages[ADDING]
    assert page.formulas == compose(list(spec.fixed) + [spec.block]) == ("3", "-2y")
    _use_solution(scene)
    assert page.formulas == ("3", "2(1 + 0.5x - y)")
    texts = _texts(monkeypatch, scene)
    assert "Fx = 3" in texts and "Fy = 2(1 + 0.5x - y)" in texts
    game = page.game
    assert tuple(game.editor.lines) == ("3", "2(1 + 0.5x - y)")
    assert game.field.at(0.0, 0.0) == pytest.approx((3.0, 2.0))       # the arrows follow


def test_the_goal_is_shown(monkeypatch):
    _, scene = _open(SWITCH)
    texts = _texts(monkeypatch, scene)
    after = texts[texts.index("Goal") + 1:]
    goal = LESSON.pages[SWITCH].goal
    lines = []
    while " ".join(lines) != goal and after:
        lines.append(after.pop(0))
    assert " ".join(lines) == goal                     # wrapped onto as many lines as it needs
    assert "Cleared!" not in texts


def test_the_map_shows_the_guides_of_every_block():
    _, scene = _open(RAMP)
    spec = LESSON.pages[RAMP]
    assert scene.page.game.guide_blocks == (*spec.fixed, spec.block)
    _use_solution(scene)
    assert scene.page.game.guide_blocks == (*spec.fixed, spec.solution)


def test_the_map_has_the_page_planet_and_rocks():
    _, scene = _open(STRETCH)
    level = scene.page.game.level
    spec = LESSON.pages[STRETCH]
    assert level.target_center == spec.map.target and len(level.obstacles) == 14
    assert level.start == spec.map.start


def test_launch_and_reset_sit_under_the_map():
    _, scene = _open()
    launch, reset = scene.page.launch_button, scene.page.reset_button
    assert [b.label for b in scene.page.buttons()] == ["Reset", "Launch"]
    for button in (launch, reset):
        assert button.rect.top >= scene.map_rect.bottom
        assert scene.map_rect.left <= button.rect.left and button.rect.right <= scene.map_rect.right


def test_it_draws_every_page():
    for index in range(len(LESSON.pages)):
        _, scene = _open(index)
        _draw(scene)


# --- the trajectory preview follows the player's setting -------------------------------------------
@pytest.mark.parametrize("setting", [True, False])
def test_the_preview_follows_the_setting(setting):
    manager = _manager()
    manager.preferences = SimpleNamespace(trajectory_preview=setting)
    _, scene = _open(PUSH, manager)
    scene.update(0.0)
    assert (scene.page.game.preview is not None) is setting


# --- flying ---------------------------------------------------------------------------------------
def test_launch_flies_and_locks_the_editor():
    _, scene = _open(PUSH)
    _press(scene, "Launch")
    game = scene.page.game
    assert game.state == FLIGHT
    scene.update(1 / 60)
    assert scene.page.editor.enabled is False
    assert scene.page.launch_button.label == "Stop" and scene.page.launch_button.enabled


def test_stop_ends_the_flight_and_keeps_the_values():
    _, scene = _open(SWIRL)
    page = scene.page
    _use_solution(scene)
    _press(scene, "Launch")
    for _ in range(20):
        scene.update(1 / 60)
    _press(scene, "Stop")
    game = page.game
    assert game.state == SETUP and game.flight is None
    assert tuple(game.launch_pos) == page.spec.map.start
    assert page.editor.block == page.spec.solution               # the parameters are kept
    assert page.formulas == compose([page.spec.solution])
    scene.update(1 / 60)
    assert page.launch_button.label == "Launch" and page.editor.enabled
    assert not page.cleared


def test_reset_in_flight_puts_the_values_back_to_the_page_defaults():
    _, scene = _open(SWIRL)
    page = scene.page
    _use_solution(scene)
    _press(scene, "Launch")
    scene.update(1 / 60)
    _press(scene, "Reset")
    assert page.game.state == SETUP and page.editor.block == page.spec.block
    assert scene.page.launch_button.label == "Launch"


def test_a_miss_puts_the_ship_back_at_the_start_and_keeps_the_values():
    _, scene = _open(PUSH)
    page = scene.page
    page.editor.set_block(page.spec.block.__class__("push", params={"fx": 4, "fy": 0}))
    page.block_changed(page.editor.block)
    _press(scene, "Launch")
    game = _fly(scene)
    assert game.state == SETUP and game.flight is None
    assert tuple(game.launch_pos) == page.spec.map.start
    assert page.editor.block.params["fx"] == 4.0 and page.editor.enabled
    assert not page.cleared and "✓" not in page.title


def test_endless_lives():
    _, scene = _open(PUSH)
    for _ in range(4):
        _press(scene, "Launch")
        _fly(scene)
    assert scene.page.game.state == SETUP


def test_reaching_the_planet_clears_the_page(monkeypatch):
    _, scene = _open(PUSH)
    page = scene.page
    _use_solution(scene)
    _press(scene, "Launch")
    game = _fly(scene)
    assert game.state == ARRIVED
    assert page.cleared and page.title == f"{page.spec.title} ✓"
    texts = _texts(monkeypatch, scene)
    assert "Cleared!" in texts and f"{page.spec.title} ✓" in texts
    _settle(scene)
    assert game.state == SETUP and tuple(game.launch_pos) == page.spec.map.start
    assert page.editor.block == page.spec.solution          # kept for the next try
    assert scene.is_cleared(PUSH)


def test_a_cleared_page_stays_cleared_after_a_miss():
    _, scene = _open(PUSH)
    _use_solution(scene)
    _press(scene, "Launch")
    _fly(scene)
    _settle(scene)
    _press(scene, "Reset")
    _press(scene, "Launch")
    _fly(scene)
    assert scene.page.cleared


def test_reset_puts_the_values_and_the_ship_back():
    _, scene = _open(SWIRL)
    page = scene.page
    _use_solution(scene)
    _press(scene, "Reset")
    assert page.editor.block == page.spec.block
    assert page.formulas == compose([page.spec.block])
    assert tuple(page.game.editor.lines) == page.formulas


def test_reset_in_flight_stops_the_flight():
    _, scene = _open(PULL)
    _press(scene, "Launch")
    for _ in range(30):
        scene.update(1 / 60)
    _press(scene, "Reset")
    game = scene.page.game
    assert game.state == SETUP and game.flight is None
    assert tuple(game.launch_pos) == LESSON.pages[PULL].map.start
    assert scene.page.editor.enabled


def test_the_slider_does_nothing_in_flight():
    _, scene = _open(PUSH)
    _press(scene, "Launch")
    scene.update(1 / 60)
    slider = scene.page.editor.sliders()[0]
    left, right, y = slider.track()
    _click(scene, (right, y))
    assert scene.page.editor.block == LESSON.pages[PUSH].block


def test_next_needs_no_clear_and_done_goes_to_the_tutorial_menu():
    manager, scene = _open(PUSH)
    for _ in range(7):
        _press(scene, "Next")
    assert scene.index == 7 and [b.label for b in scene.buttons()][-1] == "Done"
    _press(scene, "Done")
    assert isinstance(manager.scene, TutorialMenuScene)


def test_what_the_reference_solution_flies_is_what_the_page_flies():
    """The page builds its flight from the same blocks the data tests fly."""
    for index in (PUSH, RAMP):
        _, scene = _open(index)
        _use_solution(scene)
        _press(scene, "Launch")
        game = scene.page.game
        flight = game.flight
        while flight.running:
            flight.step()
        assert flight.outcome is Outcome.REACHED


def test_the_lesson_counts_for_nothing():
    _, scene = _open()
    assert scene.counts_for_progress is False and scene.page.game.counts_for_progress is False


def test_describe_is_the_fixed_text():
    spec = LESSON.pages[RAMP]
    _, scene = _open(RAMP)
    assert scene.page.fixed_lines() == [f"{describe(spec.fixed[0])} (fixed)"]


# --- the last flight's path ---------------------------------------------------------------------------
def _path_lines(monkeypatch, scene):
    """The polylines drawn for the last flight's path this frame: [(color, points)]."""
    from vector_drift.scenes import lesson_block_page as module
    drawn = []
    real = module.pygame.draw.lines
    monkeypatch.setattr(module.pygame.draw, "lines",
                        lambda surf, color, closed, pts, width=1: drawn.append((tuple(color), list(pts)))
                        or real(surf, color, closed, pts, width))
    scene.page.game._last_path_layer = None
    _draw(scene)
    monkeypatch.undo()
    return drawn


def _miss(scene):
    _press(scene, "Launch")
    return _fly(scene)


def test_the_last_path_looks_like_the_game_history_but_apart_from_the_preview():
    from vector_drift.scenes import game_preview, lesson_block_page
    from vector_drift.scenes.game_layout import HISTORY_ALPHA
    assert lesson_block_page.LAST_PATH_ALPHA == HISTORY_ALPHA
    color = lesson_block_page.LAST_PATH_COLOR
    for other in (game_preview.DOT_COLOR[:3], config.TRAIL):
        assert sum(abs(a - b) for a, b in zip(color, other)) > 150


def test_a_missed_flight_leaves_its_path(monkeypatch):
    _, scene = _open(PUSH)
    game = _miss(scene)
    assert game.state == SETUP and game.last_path is not None
    points, _breaks = game.last_path
    assert len(points) > 10
    from vector_drift.scenes import lesson_block_page
    lines = _path_lines(monkeypatch, scene)
    faint = [pts for color, pts in lines if color[:3] == lesson_block_page.LAST_PATH_COLOR]
    assert faint and sum(len(p) for p in faint) >= 10


def test_a_reached_flight_leaves_its_path_too():
    _, scene = _open(PUSH)
    _use_solution(scene)
    _press(scene, "Launch")
    game = _fly(scene)
    _settle(scene)
    assert game.state == SETUP and game.last_path is not None


def test_a_stopped_flight_leaves_the_part_it_flew():
    _, scene = _open(PULL)
    _press(scene, "Launch")
    for _ in range(30):
        scene.update(1 / 60)
    _press(scene, "Stop")
    assert scene.page.game.last_path is not None


def test_the_next_launch_clears_the_path(monkeypatch):
    _, scene = _open(PUSH)
    _miss(scene)
    _press(scene, "Launch")
    assert scene.page.game.last_path is None
    from vector_drift.scenes import lesson_block_page
    assert not [c for c, _p in _path_lines(monkeypatch, scene) if c[:3] == lesson_block_page.LAST_PATH_COLOR]


def test_reset_clears_the_path():
    _, scene = _open(PUSH)
    _miss(scene)
    _press(scene, "Reset")
    assert scene.page.game.last_path is None


def test_the_path_stays_while_the_values_change():
    _, scene = _open(PUSH)
    game = _miss(scene)
    path = game.last_path
    _use_solution(scene)
    scene.update(0.0)
    assert game.last_path is path and game.preview is not None      # to compare with the preview


def test_a_wormhole_jump_splits_the_path():
    from vector_drift.scenes.lesson_block_page import path_runs
    runs = path_runs([(0, 0), (1, 0), (2, 0), (8, 5), (9, 5), (10, 5)], [3])
    assert runs == [[(0, 0), (1, 0), (2, 0)], [(8, 5), (9, 5), (10, 5)]]

"""Page 2 of the lesson: three fields, each with a ship flying it over and over."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes import lesson_pages
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.field_guide import HOLD, HOLD_S, GuideDemoScene
from vector_drift.scenes.game_layout import FLIGHT
from vector_drift.scenes.lesson import LessonScene
from vector_drift.scenes.tutorial_play import rich_height
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")

DT = 1 / 30


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager


def _open(manager=None):
    manager = manager or _manager()
    scene = LessonScene(manager, 1)
    manager.switch(scene)
    return scene


def _click(scene, pos):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        scene.handle_event(pygame.event.Event(kind, button=1, pos=pos))


def _pick(scene, k):
    _click(scene, scene.page.example_buttons[k].rect.center)


def _run(scene, until, limit=20.0):
    t = 0.0
    while not until() and t < limit:
        scene.update(DT)
        t += DT
    assert until(), f"never happened (state {scene.page.game.state})"
    return t


def _draw(scene):
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def _examples():
    return tutorial().lesson.pages[1].examples


# --- choosing ---------------------------------------------------------------------------------
def test_there_is_a_button_per_example_and_the_first_is_chosen():
    scene = _open()
    assert [b.label for b in scene.page.example_buttons] == ["F = (5, 0)", "F = (-x, 0)", "F = (-y, x)"]
    assert scene.page.chosen == 0
    assert scene.page.game.editor.lines == ["5", "0"]


def test_page_2_always_opens_on_the_first_example():
    scene = _open()
    _pick(scene, 2)
    _click(scene, scene.prev_button.rect.center)
    _click(scene, scene.next_button.rect.center)
    assert scene.index == 1 and scene.page.chosen == 0


@pytest.mark.parametrize("k", [0, 1, 2])
def test_choosing_an_example_changes_the_field_and_the_start(k):
    scene = _open()
    _pick(scene, (k + 1) % 3)
    _pick(scene, k)
    example, game = _examples()[k], scene.page.game
    assert scene.page.chosen == k
    assert game.editor.lines == list(example.part.force)
    assert game.level.start == example.part.map.start and game.flight.trail[0] == example.part.map.start
    expected = {0: (5.0, 0.0), 1: (-3.0, 0.0), 2: (-2.0, 3.0)}[k]
    assert game.field.at(3.0, 2.0) == pytest.approx(expected)


def test_only_the_chosen_button_is_marked():
    scene = _open()
    _pick(scene, 1)
    _draw(scene)
    assert [b.style for b in scene.page.example_buttons] == ["plain", "primary", "plain"]


def test_choosing_starts_over_at_once():
    scene = _open()
    _run(scene, lambda: scene.page.game.flight is not None and scene.page.game.flight.time > 1.0)
    _pick(scene, 1)
    game = scene.page.game
    assert game.state == FLIGHT and game.flight.time == 0.0
    assert (game.flight.x, game.flight.y) == (-6.0, 2.0)
    assert (game.flight.vx, game.flight.vy) == (0.0, 0.0)


def test_choosing_while_a_clip_holds_starts_over_at_once_too():
    scene = _open()
    _run(scene, lambda: scene.page.game.state == HOLD)
    _pick(scene, 2)
    assert scene.page.game.state == FLIGHT and scene.page.game.flight.time == 0.0


def test_choosing_the_same_example_starts_it_over():
    scene = _open()
    _run(scene, lambda: scene.page.game.flight is not None and scene.page.game.flight.time > 1.0)
    _pick(scene, 0)
    assert scene.page.game.flight.time == 0.0


# --- the loop ---------------------------------------------------------------------------------
@pytest.mark.parametrize("k", [0, 1, 2])
def test_a_clip_ends_waits_a_second_and_plays_again_from_the_start(k):
    scene = _open()
    _pick(scene, k)
    game, part = scene.page.game, _examples()[k].part
    for _ in range(2):
        _run(scene, lambda: game.state == HOLD)
        assert game.flight.time <= part.cap + 1e-6
        stopped = (game.flight.x, game.flight.y)
        held = 0.0
        while game.state == HOLD:
            assert (game.flight.x, game.flight.y) == stopped
            scene.update(DT)
            held += DT
        assert held == pytest.approx(1.0, abs=2 * DT)
        assert game.state == FLIGHT and game.flight.trail[0] == part.map.start


def test_the_swinging_ship_is_stopped_by_the_cap():
    scene = _open()
    _pick(scene, 1)
    game = scene.page.game
    _run(scene, lambda: game.state == HOLD)
    assert game.flight.running and game.flight.time == pytest.approx(7.0, abs=0.01)


def test_it_plays_by_itself():
    scene = _open()
    _run(scene, lambda: scene.page.game.state == FLIGHT, limit=1.0)


def test_the_element_guide_s_clips_still_wait_half_a_second():
    assert GuideDemoScene.hold_s == HOLD_S == 0.5


# --- what is shown ------------------------------------------------------------------------------
def test_the_formulas_are_shown_read_only():
    scene = _open()
    game = scene.page.game
    drawn = []
    real = game.editor.draw
    game.editor.draw = lambda surface: drawn.append(game.editor.enabled) or real(surface)
    _draw(scene)                                            # before the first clip ...
    _run(scene, lambda: game.state == FLIGHT)
    _draw(scene)                                            # ... and while it flies
    assert drawn == [False, False]
    _click(scene, game.editor.text_area(0).center)
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="9"))
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_BACKSPACE, mod=0, unicode="",
                                          scancode=0))
    assert game.editor.lines == ["5", "0"]


def test_the_play_button_is_not_offered(monkeypatch):
    scene = _open()
    game = scene.page.game
    monkeypatch.setattr(game.run_button, "draw", lambda *a: pytest.fail("Play was drawn"))
    _draw(scene)
    _run(scene, lambda: game.state == FLIGHT)
    flight = game.flight
    _click(scene, game.run_button.rect.center)
    assert game.flight is flight and game.state == FLIGHT


@pytest.mark.parametrize("k", [0, 1, 2])
def test_the_example_s_text_is_shown_below_the_map(k, monkeypatch):
    drawn = []
    real = lesson_pages.draw_rich
    monkeypatch.setattr(lesson_pages, "draw_rich",
                        lambda s, text, pos, *a, **kw: drawn.append((text, pos)) or real(s, text, pos, *a, **kw))
    scene = _open()
    _pick(scene, k)
    _draw(scene)
    (text, pos), = drawn
    assert text == _examples()[k].part.text
    assert pos[1] >= max(b.rect.bottom for b in scene.page.example_buttons)
    assert pos[1] + rich_height(text, scene.map_rect.w, lesson_pages.CAPTION_SIZE) <= config.WINDOW_H


def test_the_controls_do_not_overlap():
    scene = _open()
    game, window = scene.page.game, pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H)
    rects = [b.rect for b in scene.page.example_buttons] + [b.rect for b in scene.buttons()]
    rects += [scene.map_rect, game.editor.rect]
    assert all(window.contains(r) for r in rects)
    assert not any(a.colliderect(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    assert scene.text_bottom <= game.editor.rect.top
    assert all(b.rect.top >= scene.map_rect.bottom for b in scene.page.example_buttons)


def test_nothing_counts():
    manager = _manager()
    scene = _open(manager)
    session = manager.session
    before = (dict(session.achievements), dict(session.achievement_progress), list(session.replays or []),
              dict(session.records), session.xp_total, int(session.money))
    for k in range(3):
        _pick(scene, k)
        _run(scene, lambda: scene.page.game.state == HOLD)
    assert (dict(session.achievements), dict(session.achievement_progress), list(session.replays or []),
            dict(session.records), session.xp_total, int(session.money)) == before


def test_leaving_stops_the_thruster_sound():
    manager = _manager()
    scene = _open(manager)
    _run(scene, lambda: scene.page.game.state == FLIGHT)
    stopped = []
    manager.audio.stop_loop = stopped.append
    _click(scene, scene.next_button.rect.center)
    assert "thruster_loop" in stopped

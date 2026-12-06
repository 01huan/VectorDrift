"""Page 1 of the lesson: the force under the mouse."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.field_readout import POINT_AT_MAP, world_point
from vector_drift.scenes import lesson_pages
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.lesson import LessonScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _open():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene = LessonScene(manager, 0)
    manager.switch(scene)
    return scene


def _move(scene, pos):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(0, 0, 0)))


def _over(scene, x, y):
    _move(scene, tuple(round(v) for v in world_point((x, y), scene.map_rect)))


def _draw(scene):
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    return surface


def test_before_the_mouse_is_on_the_map_it_asks_for_it():
    scene = _open()
    assert scene.page.point is None and scene.page.text == POINT_AT_MAP


def test_the_force_at_the_snapped_point_is_read():
    scene = _open()
    _over(scene, 2.1, 1.4)
    assert scene.page.point == (2.0, 1.5)
    assert scene.page.text == "At (2, 1.5):  F = (-2, 0)"


def test_on_the_y_axis_the_force_is_zero_without_a_sign():
    scene = _open()
    _over(scene, 0.0, -3.0)
    assert scene.page.text == "At (0, -3):  F = (0, 0)"


def test_leaving_the_map_asks_for_the_mouse_again():
    scene = _open()
    _over(scene, 2.0, 1.5)
    _move(scene, (scene.map_rect.left - 1, scene.map_rect.centery))
    assert scene.page.text == POINT_AT_MAP


def test_the_text_is_drawn_below_the_map(monkeypatch):
    drawn = []
    real = lesson_pages.draw_text
    monkeypatch.setattr(lesson_pages, "draw_text",
                        lambda s, text, pos, *a, **k: drawn.append((text, pos)) or real(s, text, pos, *a, **k))
    scene = _open()
    _draw(scene)
    _over(scene, 2.0, 1.5)
    _draw(scene)
    texts = [text for text, _pos in drawn]
    assert texts == [POINT_AT_MAP, "At (2, 1.5):  F = (-2, 0)"]
    assert all(pos[1] > scene.map_rect.bottom for _text, pos in drawn)


def test_a_dot_and_the_force_s_own_arrow_mark_the_point(monkeypatch):
    vectors = []
    monkeypatch.setattr(lesson_pages.sprites, "draw_vector",
                        lambda s, start, vec, color: vectors.append((start, vec, color)))
    scene = _open()
    _draw(scene)
    assert not vectors
    _over(scene, 2.0, 1.5)
    surface = _draw(scene)
    spot = world_point((2.0, 1.5), scene.map_rect)
    (start, vec, color), = vectors
    assert start == pytest.approx(spot) and vec == pytest.approx((-2.0, 0.0))
    assert color != config.ARROW                    # not mistaken for one of the field's arrows
    assert surface.get_at((round(spot[0]), round(spot[1])))[:3] == color


def test_an_undefined_force_at_the_point_is_reported_not_crashed():
    from vector_drift.field_readout import UNDEFINED_FORCE

    scene = _open()
    _over(scene, 2.0, 1.5)

    class _Pole:
        def at(self, x, y):
            raise ArithmeticError("boom")

    scene.page.game.field = _Pole()
    assert scene.page.force is None
    assert scene.page.text == UNDEFINED_FORCE
    _draw(scene)                       # neither the arrow nor the map may crash


def test_no_ship_is_drawn_and_nothing_flies(monkeypatch):
    from vector_drift import sprites
    monkeypatch.setattr(sprites, "draw_ship", lambda *a, **k: pytest.fail("a ship was drawn"))
    scene = _open()
    for _ in range(30):
        scene.update(1 / 10)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="\r",
                                          scancode=0))
    _draw(scene)
    assert scene.page.game.flight is None

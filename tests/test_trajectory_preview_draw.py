"""Drawing the trajectory preview: dots every 0.1 s, above the arrows, under the ship."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, sprites
from vector_drift.scenes import game_preview
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _scene(level_id=1):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = level_id
    scene = GameScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["1", "0"])
    scene._on_text_change(scene.editor)
    scene.update(0.0)
    return scene


def _screen():
    return pygame.Surface((config.WINDOW_W, config.WINDOW_H))


def test_dots_are_one_tenth_of_a_second_apart_in_flight_time():
    assert game_preview.DOT_EVERY_S == pytest.approx(0.1)


def test_a_dot_is_drawn_at_each_sampled_point(monkeypatch):
    scene = _scene()
    dots = []
    real = pygame.draw.circle
    monkeypatch.setattr(game_preview.pygame.draw, "circle",
                        lambda surf, color, center, radius, *a: dots.append((color, radius)) or
                        real(surf, color, center, radius, *a))
    scene._draw_preview(_screen())
    expected = len(scene.preview.sampled(game_preview.DOT_EVERY_S)) - 1
    assert len(dots) == expected > 0
    color, radius = dots[0]
    assert color[:3] == (255, 255, 255) and 0 < color[3] < 255          # half-transparent white
    assert radius == max(1, config.px(game_preview.DOT_RADIUS))


def test_the_dots_land_where_the_points_are():
    scene = _scene()
    screen = _screen()
    screen.fill((0, 0, 0))
    scene._draw_preview(screen)
    x, y = scene.preview.sampled(game_preview.DOT_EVERY_S)[5]
    sx, sy = scene.camera.to_screen(x, y)
    assert screen.get_at((round(sx), round(sy)))[:3] != (0, 0, 0)


def test_the_preview_is_drawn_above_the_map_objects_and_under_the_ship(monkeypatch):
    scene = _scene()
    order = []
    real_section, real_preview = scene._draw_section, scene._draw_preview
    monkeypatch.setattr(scene, "_draw_section", lambda *a, **k: order.append("section") or
                        real_section(*a, **k))
    monkeypatch.setattr(scene, "_draw_preview", lambda *a, **k: order.append("preview") or
                        real_preview(*a, **k))
    real_ship = sprites.draw_ship
    monkeypatch.setattr(sprites, "draw_ship", lambda *a, **k: order.append("ship") or
                        real_ship(*a, **k))
    scene._draw_plot(_screen())
    assert order.index("section") < order.index("preview") < order.index("ship")


def test_nothing_is_drawn_in_flight(monkeypatch):
    scene = _scene()
    scene._try_launch()
    assert scene.state == FLIGHT
    blits = []
    screen = _screen()
    scene.preview = SimpleNamespace(sampled=lambda every: pytest.fail("drew a preview in flight"))
    scene._draw_preview(screen)
    assert blits == []


def test_the_dots_are_drawn_once_per_preview(monkeypatch):
    scene = _scene()
    scene._draw_preview(_screen())
    calls = []
    monkeypatch.setattr(game_preview.pygame.draw, "circle", lambda *a, **k: calls.append(1))
    for _ in range(3):
        scene._draw_preview(_screen())
    assert calls == []


def test_points_far_off_the_map_are_skipped_without_error():
    scene = _scene()
    from vector_drift.physics import Outcome
    from vector_drift.trajectory_preview import TrajectoryPreview
    far = [(0.0, 0.0)] + [(1e300, float("nan"))] * 30
    scene.preview = TrajectoryPreview(tuple(far), config.DT, Outcome.RUNNING)
    scene._draw_preview(_screen())

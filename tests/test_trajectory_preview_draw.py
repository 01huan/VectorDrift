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
    drawn = []
    real = pygame.draw.circle
    monkeypatch.setattr(game_preview.pygame.draw, "circle",
                        lambda surf, color, center, radius, *a: drawn.append((color, center, radius))
                        or real(surf, color, center, radius, *a))
    scene._draw_preview(_screen())
    expected = len(scene.preview.sampled(game_preview.DOT_EVERY_S)) - 1
    glows = [d for d in drawn if d[0] == game_preview.DOT_GLOW]
    rings = [d for d in drawn if d[0] == game_preview.DOT_RING_COLOR]
    cores = [d for d in drawn if d[0] == game_preview.DOT_COLOR]
    assert len(glows) == len(rings) == len(cores) == expected > 0
    color, center, radius = cores[0]
    assert radius == max(1, config.px(game_preview.DOT_RADIUS))
    assert rings[0][2] > radius and glows[0][2] > rings[0][2]
    assert glows[0][0][3] < rings[0][0][3] < color[3]              # fading halo, then solid


def test_the_path_is_drawn_through_every_step_under_the_dots(monkeypatch):
    scene = _scene()
    lines = []
    real = pygame.draw.lines
    monkeypatch.setattr(game_preview.pygame.draw, "lines",
                        lambda surf, color, closed, pts, width=1: lines.append((color, list(pts)))
                        or real(surf, color, closed, pts, width))
    scene._draw_preview(_screen())
    dots = scene.preview.sampled(game_preview.DOT_EVERY_S)
    assert len(lines) == 1 and len(lines[0][1]) == len(scene.preview.points) > len(dots)
    assert lines[0][0][:3] == config.OUTLINE          # a dark under-line


def test_the_path_is_split_at_a_wormhole(monkeypatch):
    scene = _scene(4)
    scene.editor.set_lines(["5", "5"])
    scene._on_text_change(scene.editor)
    scene.update(0.0)
    lines = []
    real = pygame.draw.lines
    monkeypatch.setattr(game_preview.pygame.draw, "lines",
                        lambda surf, color, closed, pts, width=1: lines.append((color, list(pts)))
                        or real(surf, color, closed, pts, width))
    scene._draw_preview(_screen())
    assert scene.preview.breaks
    assert len(lines) == len(scene.preview.strokes()) > 1



def _segment_alphas(monkeypatch, scene):
    """The warm path's segments as drawn: [(alpha, start point)], in drawing order."""
    segments = []
    real = pygame.draw.line
    warm = game_preview.DOT_COLOR[:3]
    monkeypatch.setattr(game_preview.pygame.draw, "line",
                        lambda surf, color, a, b, width=1: (segments.append((color[3], a))
                                                            if tuple(color[:3]) == warm else None)
                        or real(surf, color, a, b, width))
    scene._preview_layer = None
    scene._draw_preview(_screen())
    return segments


def test_the_path_fades_by_flight_time_across_a_wormhole(monkeypatch):
    """After a jump the path goes on fading where it was, not from full brightness again."""
    scene = _scene(4)
    scene.editor.set_lines(["5", "5"])
    scene._on_text_change(scene.editor)
    scene.update(0.0)
    preview = scene.preview
    (jump,) = preview.breaks
    alphas = [alpha for alpha, _a in _segment_alphas(monkeypatch, scene)]
    total = len(preview.points) - 1             # one segment per physics step but the jump
    assert len(alphas) == total - 1
    before, after = alphas[jump - 2], alphas[jump - 1]     # the last segment before, first after
    assert after <= before                       # it goes on fading ...
    assert after < alphas[0]                     # ... instead of starting bright again
    assert alphas == sorted(alphas, reverse=True)


def test_the_fade_follows_the_step_index_over_the_whole_path(monkeypatch):
    scene = _scene()
    alphas = [alpha for alpha, _a in _segment_alphas(monkeypatch, scene)]
    last = len(scene.preview.points) - 1
    assert alphas[0] == round(170 * 1.0)
    assert alphas[-1] == round(170 * (1.0 - game_preview.PATH_FADE * (last - 1) / last))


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


def test_nothing_is_drawn_in_flight():
    scene = _scene()
    scene._try_launch()
    assert scene.state == FLIGHT
    scene.preview = SimpleNamespace(sampled=lambda every: pytest.fail("drew a preview in flight"))
    scene._draw_preview(_screen())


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
    huge = [(0.0, 0.0), (0.5, 0.5)] + [(1e300, -1e300)] * 30   # finite, but no C int holds it
    scene.preview = TrajectoryPreview(tuple(huge), config.DT, Outcome.RUNNING)
    scene._draw_preview(_screen())

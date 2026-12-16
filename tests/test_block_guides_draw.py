"""Drawing block guides on the map: above the field arrows, under the preview and the ship."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, sprites
from vector_drift.coords import Viewport
from vector_drift.field_blocks import Block
from vector_drift.scenes import block_guides_draw as draw
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")

BG = (0, 0, 0)


def _viewport():
    return Viewport(config.PLOT_RECT)


def _canvas():
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    surface.fill(BG)
    return surface


def _at(vp, x, y):
    sx, sy = vp.to_screen(x, y)
    return round(sx), round(sy)


def _layer():
    return draw.GuideLayer()


def _near_guide_color(color, tol=40):
    return all(abs(a - b) <= tol for a, b in zip(color[:3], draw.GUIDE_COLOR))


def test_the_guide_color_stands_apart_from_the_arrows_and_the_preview():
    from vector_drift.scenes import game_preview
    for other in (config.ARROW, game_preview.DOT_COLOR[:3], config.FORCE_VEC, config.VELOCITY_VEC,
                  config.ACCENT):
        assert sum(abs(a - b) for a, b in zip(draw.GUIDE_COLOR, other)) > 150, other


def test_a_ramp_line_is_drawn_dashed_where_it_is():
    vp, surface = _viewport(), _canvas()
    _layer().draw(surface, [Block("ramp", params={"c": 3})], vp)
    column = [surface.get_at((_at(vp, 3, 0)[0], y)) for y in range(vp.top + 40, vp.top + vp.height - 40)]
    lit = [_near_guide_color(c) for c in column]
    assert any(lit) and not all(lit)                         # dashes: on and off
    assert surface.get_at(_at(vp, -3, 0))[:3] == BG          # nothing elsewhere


def test_switch_shades_only_its_working_side():
    vp, surface = _viewport(), _canvas()
    _layer().draw(surface, [Block("switch", options={"var": "x", "side": "above"}, params={"c": 0})], vp)
    assert surface.get_at(_at(vp, 5, 3))[:3] != BG
    assert surface.get_at(_at(vp, -5, 3))[:3] == BG
    shade = surface.get_at(_at(vp, 5, 3))
    assert max(shade[:3]) < 80                               # faint


def test_a_swirl_center_is_a_dot_with_a_turning_arrow():
    vp, surface = _viewport(), _canvas()
    _layer().draw(surface, [Block("swirl", params={"a": -4, "b": 2})], vp)
    assert _near_guide_color(surface.get_at(_at(vp, -4, 2)))
    assert surface.get_at(_at(vp, 4, -2))[:3] == BG


def test_nothing_is_drawn_outside_the_plot():
    vp, surface = _viewport(), _canvas()
    _layer().draw(surface, [Block("switch", options={"var": "x", "side": "below"}, params={"c": 5}),
                            Block("pull", params={"c": 1, "m": 0.5})], vp)
    assert surface.get_at((5, 5))[:3] == BG                  # the panel left of the plot
    assert surface.get_at((vp.left - 2, vp.top + vp.height // 2))[:3] == BG


def test_push_draws_nothing():
    vp, surface = _viewport(), _canvas()
    _layer().draw(surface, [Block("push")], vp)
    assert pygame.mask.from_threshold(surface, BG, (1, 1, 1, 255)).count() == surface.get_width() * surface.get_height()


def test_the_layer_is_drawn_once_per_set_of_blocks(monkeypatch):
    vp, surface = _viewport(), _canvas()
    layer = _layer()
    built = []
    real = layer._build
    monkeypatch.setattr(layer, "_build", lambda *a: built.append(1) or real(*a))
    blocks = [Block("ramp", params={"c": 3})]
    layer.draw(surface, blocks, vp)
    layer.draw(surface, list(blocks), vp)
    assert len(built) == 1
    layer.draw(surface, [Block("ramp", params={"c": 4})], vp)
    assert len(built) == 2


def test_lines_get_thicker_with_the_ui_scale():
    assert draw.line_width() == max(1, config.px(draw.LINE_W))


# --- on the game screen ----------------------------------------------------------------------
def _scene():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 1
    scene = GameScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["1", "0"])
    scene._on_text_change(scene.editor)
    scene.update(0.0)
    return scene


def test_the_game_screen_has_no_guides_unless_given_blocks(monkeypatch):
    scene = _scene()
    assert tuple(scene.guide_blocks) == ()
    called = []
    monkeypatch.setattr(draw.GuideLayer, "_build", lambda *a: called.append(1))
    scene._draw_plot(_canvas())
    assert called == []


def test_guides_are_drawn_above_the_arrows_and_under_the_objects_preview_and_ship(monkeypatch):
    scene = _scene()
    scene.guide_blocks = (Block("ramp", params={"c": 3}),)
    order = []
    real_base = scene._plot_base_surface
    monkeypatch.setattr(scene, "_plot_base_surface", lambda: order.append("arrows") or real_base())
    real_guides = draw.GuideLayer.draw
    monkeypatch.setattr(draw.GuideLayer, "draw", lambda self, *a, **k: order.append("guides") or
                        real_guides(self, *a, **k))
    real_section, real_preview = scene._draw_section, scene._draw_preview
    monkeypatch.setattr(scene, "_draw_section", lambda *a, **k: order.append("section") or
                        real_section(*a, **k))
    monkeypatch.setattr(scene, "_draw_preview", lambda *a, **k: order.append("preview") or
                        real_preview(*a, **k))
    real_ship = sprites.draw_ship
    monkeypatch.setattr(sprites, "draw_ship", lambda *a, **k: order.append("ship") or
                        real_ship(*a, **k))
    scene._draw_plot(_canvas())
    assert (order.index("arrows") < order.index("guides") < order.index("section")
            < order.index("preview") < order.index("ship"))

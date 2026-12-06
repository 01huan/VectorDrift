"""The hover coordinate readout on the game's map.

The pure mapping lives in ``coordinate_readout`` (test_coordinate_readout);
these tests cover the game scene: which point it reads, when it hides and
that the badge is actually drawn.
"""

import pygame
import pytest

from vector_drift import config


def _manager():
    from types import SimpleNamespace
    from vector_drift.scenes.base import SceneManager
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _scene():
    from vector_drift.scenes.game import GameScene
    manager = _manager()
    manager.session.level_id = 1
    manager.session.fx_text = "0"
    manager.session.fy_text = "0"
    return GameScene(manager)


def _point_at(scene, world):
    scene._mouse_pos = tuple(round(v) for v in scene.camera.to_screen(*world))


def test_the_game_reads_the_point_under_the_mouse(pygame_display):
    scene = _scene()
    _point_at(scene, (2.5, -1.5))
    assert scene._coordinate_point() == pytest.approx((2.5, -1.5), abs=0.02)


def test_the_game_hides_the_readout_off_the_plot_and_behind_modals(pygame_display):
    from vector_drift.scenes.game_layout import PANNING

    scene = _scene()
    _point_at(scene, (0.0, 0.0))
    assert scene._coordinate_point() is not None

    scene._mouse_pos = (10, config.WINDOW_H // 2)     # the left panel, not the map
    assert scene._coordinate_point() is None

    _point_at(scene, (0.0, 0.0))
    scene.pause_menu = object()
    assert scene._coordinate_point() is None          # a modal owns the screen
    scene.pause_menu = None

    scene.state = PANNING
    assert scene._coordinate_point() is None          # the pan's offset is not the camera's


def test_the_game_draws_the_badge(pygame_display):
    scene = _scene()
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    _point_at(scene, (1.0, 2.0))
    assert scene._draw_coordinate_readout(surface) is not None
    scene._mouse_pos = (10, config.WINDOW_H // 2)
    assert scene._draw_coordinate_readout(surface) is None

import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.fail import FailScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    return SceneManager(SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                                        start_loop=lambda *a, **k: None,
                                        stop_loop=lambda *a, **k: None,
                                        set_music=lambda *a, **k: None))


def _fresh_fail(mgr):
    scene = FailScene(mgr)
    mgr.switch(scene)
    return scene


def test_fail_scene_handle_event_paths():
    from vector_drift.scenes.game import GameScene
    from vector_drift.scenes.levels import LevelSelectScene
    from vector_drift.scenes.menu import MenuScene

    mgr = _manager()
    mgr.session.fx_text, mgr.session.fy_text = "-x", "-y"
    scene = _fresh_fail(mgr)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)

    # Retry: the same level again, with the formulas kept.
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                          pos=scene.retry_button.rect.center))
    assert isinstance(mgr.scene, GameScene)
    assert (mgr.session.fx_text, mgr.session.fy_text) == ("-x", "-y")

    scene = _fresh_fail(mgr)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                          pos=scene.levels_button.rect.center))
    assert isinstance(mgr.scene, LevelSelectScene)

    scene = _fresh_fail(mgr)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                          pos=scene.menu_button.rect.center))
    assert isinstance(mgr.scene, MenuScene)

    scene = _fresh_fail(mgr)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert isinstance(mgr.scene, GameScene)


def test_keypad_enter_retries_like_enter():
    from vector_drift.scenes.game import GameScene
    mgr = _manager()
    scene = _fresh_fail(mgr)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_KP_ENTER))
    assert isinstance(mgr.scene, GameScene)

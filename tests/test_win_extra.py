import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.win import WinScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    return SceneManager(SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                                        start_loop=lambda *a, **k: None,
                                        stop_loop=lambda *a, **k: None,
                                        set_music=lambda *a, **k: None))


def _fresh_win(mgr):
    mgr.session.fx_text, mgr.session.fy_text = "-x", "-y"
    scene = WinScene(mgr)
    mgr.switch(scene)
    return scene


def test_win_scene():
    from vector_drift.scenes.game import GameScene
    from vector_drift.scenes.levels import LevelSelectScene
    from vector_drift.scenes.menu import MenuScene

    mgr = _manager()
    scene = _fresh_win(mgr)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)

    # Play again: the same level from a clean editor.
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                          pos=scene.play_again_button.rect.center))
    assert isinstance(mgr.scene, GameScene)
    assert (mgr.session.fx_text, mgr.session.fy_text) == ("", "")

    scene = _fresh_win(mgr)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                          pos=scene.levels_button.rect.center))
    assert isinstance(mgr.scene, LevelSelectScene)

    scene = _fresh_win(mgr)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                          pos=scene.menu_button.rect.center))
    assert isinstance(mgr.scene, MenuScene)

    scene = _fresh_win(mgr)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert isinstance(mgr.scene, GameScene)
    assert (mgr.session.fx_text, mgr.session.fy_text) == ("", "")


def test_keypad_enter_plays_again_like_enter():
    from vector_drift.scenes.game import GameScene
    mgr = _manager()
    scene = _fresh_win(mgr)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_KP_ENTER))
    assert isinstance(mgr.scene, GameScene)

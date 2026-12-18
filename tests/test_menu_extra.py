import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.menu import MenuScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def test_menu_scene_extra():
    from vector_drift.scenes.account import AccountScene
    from vector_drift.scenes.levels import LevelSelectScene
    from vector_drift.scenes.story import StoryScene

    am = SimpleNamespace(is_authenticated=lambda: True, is_busy=False, current_user=SimpleNamespace(email="a@b.com"))
    mgr = SceneManager(SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None), account_manager=am)
    scene = MenuScene(mgr)
    mgr.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    # Enter starts: the intro story the first time, then the level list.
    assert not mgr.session.seen_intro
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert isinstance(mgr.scene, StoryScene)
    mgr.session.seen_intro = True
    scene = MenuScene(mgr)
    mgr.switch(scene)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert isinstance(mgr.scene, LevelSelectScene)
    # L opens the account page of a signed-in player.
    scene2 = MenuScene(mgr)
    mgr.switch(scene2)
    scene2.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_l))
    assert isinstance(mgr.scene, AccountScene)
    # Quit stops the game loop.
    scene4 = MenuScene(mgr)
    mgr.switch(scene4)
    assert mgr.running
    scene4.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=scene4.quit_button.rect.center))
    assert not mgr.running

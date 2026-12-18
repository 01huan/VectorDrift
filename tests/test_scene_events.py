import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.account import AccountScene
from vector_drift.scenes.shop import ShopScene
from vector_drift.scenes.menu import MenuScene
from vector_drift.scenes.levels import LevelSelectScene
from vector_drift.scenes.fail import FailScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager(account=None):
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None, start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio, account_manager=account)


def _click(scene, button):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=button.rect.center))


def _escape(scene):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="\x1b", mod=0))


def test_account_scene_events():
    mgr = _manager()
    scene = AccountScene(mgr)
    mgr.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    _click(scene, scene.back_button)
    assert isinstance(mgr.scene, MenuScene)
    scene2 = AccountScene(mgr)
    mgr.switch(scene2)
    _click(scene2, scene2.refresh_button)
    assert scene2.status == "Not authenticated."
    _click(scene2, scene2.delete_local_button)
    assert scene2.status == "Local data deleted."
    _escape(scene2)
    assert isinstance(mgr.scene, MenuScene)


def test_shop_scene_events():
    mgr = _manager()
    scene = ShopScene(mgr)
    mgr.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(1, 1)))
    _click(scene, scene.back_button)
    assert isinstance(mgr.scene, LevelSelectScene)
    assert scene.buy_buttons
    item, btn = scene.buy_buttons[0]
    scene2 = ShopScene(mgr)
    mgr.switch(scene2)
    charges = lambda: getattr(mgr.session, "ability_charges", {}).get(item.id, 0)
    before = charges()
    mgr.session.money = 0
    _click(scene2, btn)                     # too poor: nothing is bought
    assert charges() == before
    mgr.session.money = item.price
    _click(scene2, btn)                     # abilities are charges: one more
    assert charges() == before + 1
    assert int(mgr.session.money) == 0
    _escape(scene2)
    assert isinstance(mgr.scene, LevelSelectScene)


def test_menu_scene_events():
    from vector_drift.scenes.settings import SettingsScene
    mgr = _manager()
    scene = MenuScene(mgr)
    mgr.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    _click(scene, scene.settings_button)
    assert isinstance(mgr.scene, SettingsScene)
    scene = MenuScene(mgr)
    mgr.switch(scene)
    _escape(scene)                          # Esc on the main menu does nothing
    assert mgr.scene is scene and mgr.running


def test_levels_scene_events_and_pages():
    mgr = _manager()
    scene = LevelSelectScene(mgr)
    mgr.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(100, 100)))
    assert scene.page == 0 and scene.page_count > 1
    _click(scene, scene.next_arrow)
    assert scene.page == 1
    scene.draw(surface)
    _click(scene, scene.prev_arrow)
    assert scene.page == 0
    _click(scene, scene.shop_button)
    assert isinstance(mgr.scene, ShopScene)
    scene = LevelSelectScene(mgr)
    mgr.switch(scene)
    _click(scene, scene.menu_button)
    assert isinstance(mgr.scene, MenuScene)


def test_fail_scene_events():
    from vector_drift.scenes.game import GameScene
    mgr = _manager()
    expected = {"retry_button": GameScene, "levels_button": LevelSelectScene,
                "menu_button": MenuScene}
    for name, target in expected.items():
        scene = FailScene(mgr)
        mgr.switch(scene)
        scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
        _click(scene, getattr(scene, name))
        assert isinstance(mgr.scene, target), name

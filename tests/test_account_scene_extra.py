import pygame
import pytest
import time

from types import SimpleNamespace

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.account import AccountScene
from vector_drift.account.auth_manager import AccountManager
from vector_drift.account.models import PlayerProfile

pytestmark = pytest.mark.usefixtures("pygame_display")


def _account():
    am = AccountManager()
    am.current_user = SimpleNamespace(id="u1", email="a@b.com")
    am.profile = PlayerProfile(user_id="u1", money=5)
    am.status = "authenticated"
    am.is_configured = lambda: True
    am.is_authenticated = lambda: True
    am.is_busy = False
    am.load_profile_async = lambda on_success=None, on_error=None: (on_success(am.profile) if on_success else None)
    am.sign_out_async = lambda on_success=None, on_error=None: (on_success() if on_success else None)
    am.delete_local_data = lambda session=None: None
    return am


def test_account_scene_authenticated_flow():
    am = _account()
    mgr = SceneManager(SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None, start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None), account_manager=am)
    scene = AccountScene(mgr)
    mgr.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    from vector_drift.scenes.menu import MenuScene
    click = lambda button: scene.handle_event(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=button.rect.center))
    click(scene.refresh_button)
    assert scene.status == "Profile refreshed."
    click(scene.delete_local_button)
    assert scene.status == "Local data deleted."
    # Logging out keeps the progress but makes the player a guest, on the menu.
    mgr.session.display_name = "Pilot"
    click(scene.logout_button)
    assert isinstance(mgr.scene, MenuScene)
    assert mgr.session.auth_status == "guest"
    assert mgr.session.user_id is None and mgr.session.display_name is None
    scene = AccountScene(mgr)
    mgr.switch(scene)
    click(scene.back_button)
    assert isinstance(mgr.scene, MenuScene) and mgr.scene is not scene


def test_long_display_name_stays_right_of_its_label(monkeypatch):
    import vector_drift.scenes.account as module

    am = _account()
    mgr = SceneManager(SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                                      start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None),
                       account_manager=am)
    scene = AccountScene(mgr)
    scene.session.display_name = "W" * 32
    rects = []
    real = module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        rect = real(surface, text, pos, *args, **kwargs)
        rects.append((str(text), rect))
        return rect

    monkeypatch.setattr(module, "draw_text", spy)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))

    names = [rect for text, rect in rects if text.startswith("W")]
    labels = [rect for text, rect in rects if text in ("User", "Display name")]
    assert names and labels
    for name in names:
        assert name.w < config.px(320)
        for label in labels:
            if abs(name.centery - label.centery) <= 2:
                assert name.left >= label.right


def test_rename_panel_statuses_do_not_overlap(monkeypatch):
    import vector_drift.scenes.account as module

    am = _account()
    mgr = SceneManager(SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                                      start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None),
                       account_manager=am)
    scene = AccountScene(mgr)
    scene.edit_name = True
    scene.name_status = "Name too long (max 32 chars)."
    scene.status = "Refresh failed: network unreachable"
    rects = []
    real = module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        rect = real(surface, text, pos, *args, **kwargs)
        rects.append((str(text), rect))
        return rect

    monkeypatch.setattr(module, "draw_text", spy)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))

    shown = [rect for text, rect in rects if text.startswith(("Name too long", "Refresh failed"))]
    assert len(shown) == 2
    assert not shown[0].colliderect(shown[1])

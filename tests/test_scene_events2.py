import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.auth import LoginScene, RegisterScene
from vector_drift.hints import get_hint
from vector_drift.scenes.hint_popup import HintPopup

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager(account=None):
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None, start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio, account_manager=account)


def test_auth_scenes_events():
    from vector_drift.scenes.menu import MenuScene
    mgr = _manager()
    back_to = {LoginScene: MenuScene, RegisterScene: LoginScene}
    for Scene in (LoginScene, RegisterScene):
        scene = Scene(mgr)
        mgr.switch(scene)
        surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
        scene.draw(surface)
        for name in ("email_input", "name_input", "password_input", "confirm_input"):
            field = getattr(scene, name, None)
            if field is None:
                continue
            field.active = True
            field.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="a@b.co" if name == "email_input" else "password"))
            field.active = False
            assert field.text, name
        # Without an account service, submitting says so instead of trying.
        (scene._try_login if Scene is LoginScene else scene._try_register)()
        assert scene.status == "Supabase is not configured."
        scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=scene.back_button.rect.center))
        assert type(mgr.scene) is back_to[Scene]
        scene = Scene(mgr)
        mgr.switch(scene)
        scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="\x1b", mod=0))
        assert type(mgr.scene) is back_to[Scene]


def test_hint_popup_events():
    hint = get_hint(1)
    popup = HintPopup(hint)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    popup.draw(surface)
    key = lambda k: popup.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k))
    # The popup only reports actions; its owner turns the page.
    assert key(pygame.K_RIGHT) == "next"
    assert key(pygame.K_RETURN) == "next"
    assert key(pygame.K_LEFT) is None          # nothing before the first page
    assert key(pygame.K_ESCAPE) == "close"
    popup.page = popup.answer_page
    popup.draw(surface)
    assert key(pygame.K_RETURN) is None        # no page after the answer
    assert key(pygame.K_LEFT) == "prev"
    popup.confirming = True
    popup.draw(surface)
    assert key(pygame.K_RETURN) == "confirm"
    assert key(pygame.K_ESCAPE) == "cancel"
    assert key(pygame.K_LEFT) is None          # the question keeps the keys
    popup.confirming = False
    if popup.apply_buttons:
        b = popup.apply_buttons[0]
        assert popup.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                                     pos=b.rect.center)) == ("apply", 0)

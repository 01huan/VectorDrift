"""Login scene UI tests."""

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.auth import LoginScene, _TextInput

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = type("Audio", (), {"play": lambda *a, **k: None,
                              "start_loop": lambda *a, **k: None,
                              "stop_loop": lambda *a, **k: None})()
    return SceneManager(audio)


def _login_scene():
    manager = _manager()
    scene = LoginScene(manager)
    manager.switch(scene)
    return scene, manager


def _click(scene, rect):
    pos = rect.center
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))


def test_login_scene_has_email_input():
    scene, _ = _login_scene()
    assert isinstance(scene.email_input, _TextInput)


def test_login_scene_has_password_input():
    scene, _ = _login_scene()
    assert isinstance(scene.password_input, _TextInput)
    assert scene.password_input.password is True


def test_email_input_receives_text():
    scene, _ = _login_scene()
    _click(scene, scene.email_input.rect)
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="abc"))
    assert scene.email_input.text == "abc"


def test_password_input_masks_text():
    scene, _ = _login_scene()
    _click(scene, scene.password_input.rect)
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="secret"))
    assert scene.password_input.text == "secret"
    # masking is handled in draw via "*" * len(text)
    assert scene.password_input.password is True


def test_backspace_deletes_text():
    scene, _ = _login_scene()
    _click(scene, scene.email_input.rect)
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="abcd"))
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_BACKSPACE, mod=0, unicode="", scancode=0))
    assert scene.email_input.text == "abc"
    # Backspace at the very start does nothing (it used to eat the last char).
    scene.email_input.cursor = 0
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_BACKSPACE, mod=0, unicode="", scancode=0))
    assert scene.email_input.text == "abc"


def test_back_button_returns_to_menu():
    scene, manager = _login_scene()
    _click(scene, scene.back_button.rect)
    from vector_drift.scenes.menu import MenuScene
    assert isinstance(manager.scene, MenuScene)


def test_status_is_not_drawn_over_the_delete_button(monkeypatch):
    import vector_drift.scenes.auth as auth_module

    scene, _ = _login_scene()
    scene.status = "Invalid email or password."
    positions = []
    real = auth_module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        positions.append((str(text), pos))
        return real(surface, text, pos, *args, **kwargs)

    monkeypatch.setattr(auth_module, "draw_text", spy)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))

    message = [pos for text, pos in positions if "Invalid" in text]
    assert message
    _x, y = message[0]
    assert y > scene.delete_local_button.rect.bottom


def test_long_input_text_scrolls_inside_its_box(monkeypatch):
    import vector_drift.scenes.auth as auth_module

    field = _TextInput((20, 20, 160, 30), "Email")
    field.text = "a" * 80
    field.cursor = 80
    field.active = True
    inner = field.rect.w - config.px(16)
    total = field._font().size(field.text)[0]
    assert field._scroll_offset(field.text, field.cursor) == total - inner

    clips = []
    real = auth_module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        clips.append((text, pos, surface.get_clip()))
        return real(surface, text, pos, *args, **kwargs)

    monkeypatch.setattr(auth_module, "draw_text", spy)
    field.draw(pygame.Surface((300, 80)))

    drawn = [(text, pos) for text, pos, _clip in clips if text == field.text]
    assert drawn
    _text, (x, _y) = drawn[0]
    assert x < field.rect.x + config.px(8)          # shifted left, not running out
    assert all(clip == field.rect for _t, _p, clip in clips)   # clipped while drawing


def test_clicking_a_scrolled_field_maps_to_the_end():
    field = _TextInput((20, 20, 160, 30), "Email")
    field.text = "a" * 80
    field.cursor = 80
    field.active = True
    field._move_cursor_to_pos(field.rect.right - config.px(8))
    assert field.cursor == 80


def _drawn_texts(monkeypatch, module, scene):
    rects = []
    real = module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        rect = real(surface, text, pos, *args, **kwargs)
        rects.append((str(text), rect))
        return rect

    monkeypatch.setattr(module, "draw_text", spy)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    return rects


def test_field_labels_sit_in_the_gap_below_the_input_above(monkeypatch):
    import vector_drift.scenes.auth as auth_module
    from vector_drift.scenes.auth import RegisterScene

    manager = _manager()
    for scene, pairs in (
        (LoginScene(manager), (("Email", None, "email_input"), ("Password", "email_input", "password_input"))),
        (RegisterScene(manager), (("Email", None, "email_input"), ("Name / ID", "email_input", "name_input"),
                                  ("Password", "name_input", "password_input"),
                                  ("Confirm", "password_input", "confirm_input"))),
    ):
        manager.switch(scene)
        rects = _drawn_texts(monkeypatch, auth_module, scene)
        for label, above, field in pairs:
            own = getattr(scene, field).rect
            labels = [rect for text, rect in rects if text == label and rect.bottom <= own.top]
            assert labels, label
            if above is not None:
                assert labels[0].centery > getattr(scene, above).rect.bottom, label


def test_escape_returns_to_menu_like_back():
    from vector_drift.scenes.menu import MenuScene
    scene, manager = _login_scene()
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="\x1b", mod=0))
    assert isinstance(manager.scene, MenuScene)


def test_escape_on_register_returns_to_sign_in_like_back():
    from vector_drift.scenes.auth import RegisterScene
    manager = _manager()
    manager.switch(RegisterScene(manager))
    manager.scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE,
                                                  unicode="\x1b", mod=0))
    assert isinstance(manager.scene, LoginScene)

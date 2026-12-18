"""Copy and paste reach the system clipboard on pygame as well as pygame-ce.

pygame 2.x (Python < 3.14) has no pygame.scrap.get_text / put_text; the
dummy video driver keeps its own clipboard, so these tests never touch the
real one.
"""

import logging
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import clipboard
from vector_drift.scenes.auth import _TextInput
from vector_drift.ui_editor import CodeEditor
from vector_drift.ui_input import TextInput

pytestmark = pytest.mark.usefixtures("pygame_display")

TEXT = "Pässwörd 密碼 x1"


@pytest.fixture
def plain_pygame(monkeypatch):
    """pygame.scrap as pygame 2.x has it: no get_text / put_text.

    SDL's clipboard needs the video subsystem, which a test elsewhere in the
    same worker may have shut down.
    """
    if not pygame.display.get_init():
        pygame.display.init()
    monkeypatch.setattr(pygame, "scrap", SimpleNamespace(get_init=lambda: False))


def _key(key, mod=pygame.KMOD_LCTRL):
    return pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, unicode="", scancode=0)


def test_text_goes_through_sdl_and_back(plain_pygame):
    assert clipboard.put_text(TEXT)
    assert clipboard.get_text() == TEXT


def test_pygame_ce_s_own_calls_are_used_when_they_exist(monkeypatch):
    held = []
    monkeypatch.setattr(pygame, "scrap", SimpleNamespace(
        get_text=lambda: "from ce", put_text=held.append))
    assert clipboard.get_text() == "from ce"
    assert clipboard.put_text("x") and held == ["x"]


def test_an_unreadable_clipboard_is_logged_and_reads_empty(monkeypatch, caplog):
    def broken():
        raise pygame.error("clipboard busy")

    monkeypatch.setattr(pygame, "scrap", SimpleNamespace(get_text=broken, put_text=broken))
    with caplog.at_level(logging.WARNING, logger="vector_drift.clipboard"):
        assert clipboard.get_text() == ""
        assert clipboard.put_text("x") is False
    assert "could not read the clipboard" in caplog.text
    assert "could not write the clipboard" in caplog.text


@pytest.mark.parametrize("password", [False, True])
def test_a_sign_in_box_pastes(plain_pygame, password):
    clipboard.put_text(TEXT)
    box = _TextInput((0, 0, 300, 30), password=password)
    box.active = True
    box.handle_event(_key(pygame.K_v))
    assert box.text == TEXT


def test_a_sign_in_box_copies(plain_pygame):
    clipboard.put_text("")
    box = _TextInput((0, 0, 300, 30))
    box.active = True
    box.text, box.cursor = "me@example.com", 14
    box.handle_event(_key(pygame.K_c))
    assert clipboard.get_text() == "me@example.com"


def test_a_text_field_pastes(plain_pygame):
    clipboard.put_text(TEXT)
    field = TextInput((0, 0, 300, 30))
    field.active = True
    field.handle_event(_key(pygame.K_v))
    assert field.text == TEXT


def test_a_text_field_copies(plain_pygame):
    clipboard.put_text("")
    field = TextInput((0, 0, 300, 30))
    field.active = True
    field.text = "Spiral"
    field.handle_event(_key(pygame.K_c))
    assert clipboard.get_text() == "Spiral"


def test_the_formula_editor_pastes(plain_pygame):
    clipboard.put_text("x - 6")
    editor = CodeEditor((0, 0), 280)
    editor.set_lines(["", ""])
    editor.active = True
    editor.handle_event(_key(pygame.K_v))
    assert editor.lines[0] == "x - 6"


@pytest.mark.parametrize("copied", ["  pass word \r\n", "  pass word \n", "  pass\r\n word \r"])
def test_a_sign_in_box_drops_only_the_line_breaks_of_a_paste(plain_pygame, copied):
    # A line copied from Notepad or a browser ends in a line break, which a
    # one-line box cannot hold; the spaces may be part of the password.
    clipboard.put_text(copied)
    box = _TextInput((0, 0, 300, 30), password=True)
    box.active = True
    box.handle_event(_key(pygame.K_v))
    assert box.text == copied.replace("\r", "").replace("\n", "")
    assert box.cursor == len(box.text)


# --- macOS: Cmd is the shortcut key --------------------------------------------

CMD = pygame.KMOD_LMETA


@pytest.fixture
def on_mac(monkeypatch):
    monkeypatch.setattr(clipboard, "_on_mac", lambda: True)


def _sign_in_box(text=""):
    box = _TextInput((0, 0, 300, 30))
    box.active = True
    box.text, box.cursor = text, 0
    return box


def _text_field(text=""):
    field = TextInput((0, 0, 300, 30))
    field.active = True
    field.text = text
    field.cursor = 0
    return field


@pytest.mark.parametrize("make", [_sign_in_box, _text_field])
def test_cmd_v_pastes_on_a_mac(plain_pygame, on_mac, make):
    clipboard.put_text("pasted")
    field = make()
    field.handle_event(_key(pygame.K_v, CMD))
    assert field.text == "pasted"


@pytest.mark.parametrize("make", [_sign_in_box, _text_field])
def test_cmd_c_copies_on_a_mac(plain_pygame, on_mac, make):
    clipboard.put_text("")
    field = make("copied")
    field.handle_event(_key(pygame.K_c, CMD))
    assert clipboard.get_text() == "copied"
    assert field.text == "copied"


@pytest.mark.parametrize("make", [_sign_in_box, _text_field])
def test_cmd_x_cuts_on_a_mac(plain_pygame, on_mac, make):
    clipboard.put_text("")
    field = make("cut me")
    field.handle_event(_key(pygame.K_x, CMD))
    assert clipboard.get_text() == "cut me"
    assert field.text == ""


@pytest.mark.parametrize("make", [_sign_in_box, _text_field])
def test_cmd_a_goes_to_the_end_on_a_mac(on_mac, make):
    field = make("abc")
    field.handle_event(_key(pygame.K_a, CMD))
    assert field.cursor == 3
    assert field.text == "abc"                 # no "a" typed


def test_cmd_v_pastes_a_formula_on_a_mac(plain_pygame, on_mac):
    clipboard.put_text("x - 6")
    editor = CodeEditor((0, 0), 280)
    editor.set_lines(["", ""])
    editor.handle_event(_key(pygame.K_v, CMD))
    assert editor.lines[0] == "x - 6"


@pytest.mark.parametrize("make", [_sign_in_box, _text_field])
def test_the_windows_key_is_not_a_shortcut_on_windows(plain_pygame, monkeypatch, make):
    # Win+V is Windows' own clipboard history, not a paste into the game.
    monkeypatch.setattr(clipboard, "_on_mac", lambda: False)
    clipboard.put_text("pasted")
    field = make()
    field.handle_event(_key(pygame.K_v, pygame.KMOD_LGUI))
    assert field.text == ""


def test_shortcut_held():
    assert clipboard.shortcut_held(pygame.KMOD_LCTRL)
    assert not clipboard.shortcut_held(0)

import pygame
import pytest

from vector_drift.scenes.auth import _TextInput
from vector_drift import config

pytestmark = pytest.mark.usefixtures("pygame_display")


def test_textinput_keydown_branches():
    inp = _TextInput((0, 0, 100, 30))
    inp.active = True
    inp.text = "abc"
    inp.cursor = 1
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))

    def press(key, mod=0, unicode=""):
        inp.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, unicode=unicode))
        return inp.text, inp.cursor

    assert press(pygame.K_BACKSPACE) == ("bc", 0)
    assert press(pygame.K_DELETE) == ("c", 0)
    assert press(pygame.K_RIGHT) == ("c", 1)
    assert press(pygame.K_LEFT) == ("c", 0)
    assert press(pygame.K_END) == ("c", 1)
    assert press(pygame.K_HOME) == ("c", 0)
    assert press(pygame.K_TAB) == ("c", 0)            # no printable character
    assert press(pygame.K_KP0) == ("0c", 1)
    assert press(pygame.K_KP1) == ("01c", 2)
    assert press(pygame.K_KP_PERIOD) == ("01.c", 3)
    # The TEXTINPUT that follows a keypad digit is the same key: not typed twice.
    inp.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="."))
    assert (inp.text, inp.cursor) == ("01.c", 3)
    assert press(pygame.K_HOME) == ("01.c", 0)
    assert press(pygame.K_a, mod=pygame.KMOD_CTRL) == ("01.c", 4)   # Ctrl+A: to the end
    assert press(pygame.K_x, mod=pygame.KMOD_CTRL) == ("", 0)       # Ctrl+X: cut it all
    assert press(pygame.K_a, unicode="z") == ("z", 1)
    assert press(pygame.K_UP) == ("z", 1)
    assert press(pygame.K_DOWN) == ("z", 1)
    inp.draw(surface)


@pytest.mark.parametrize("key", [pygame.K_c, pygame.K_x])
def test_copy_or_cut_never_puts_a_password_on_the_clipboard(monkeypatch, key):
    copied = []
    monkeypatch.setattr(pygame.scrap, "put_text", copied.append, raising=False)
    inp = _TextInput((0, 0, 100, 30), password=True)
    inp.active = True
    inp.text, inp.cursor = "hunter2", 7
    inp.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=pygame.KMOD_CTRL, unicode=""))
    assert copied == []
    assert inp.text == "hunter2"              # nothing was cut either

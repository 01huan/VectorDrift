"""Tests for the single-line text field and the dropdown used by the UI."""

import pygame
import pytest

from vector_drift import config
from vector_drift.ui import Dropdown, TextInput

pytestmark = pytest.mark.usefixtures("pygame_display")


def _field(**kwargs):
    return TextInput((10, 10, 200, 30), "hint", **kwargs)


def _click(widget, pos=None):
    return widget.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                                  pos=pos or widget.rect.center))


def _text(widget, value):
    return widget.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=value))


def _key(widget, key, mod=0, unicode=""):
    return widget.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod,
                                                   unicode=unicode))


def test_a_new_field_is_empty_and_inactive():
    widget = _field()
    assert widget.text == ""
    assert not widget.active


def test_typing_goes_into_the_focused_field():
    widget = _field()
    _text(widget, "a")
    assert widget.text == ""            # not focused yet
    _click(widget)
    assert widget.active
    _text(widget, "a")
    assert widget.text == "a"


def test_clicking_elsewhere_drops_the_focus():
    widget = _field()
    _click(widget)
    assert widget.active
    _click(widget, pos=(500, 500))
    assert not widget.active


def test_backspace_and_delete():
    widget = _field()
    _click(widget)
    _text(widget, "abc")
    _key(widget, pygame.K_BACKSPACE)
    assert widget.text == "ab"
    widget.cursor = 0
    _key(widget, pygame.K_DELETE)
    assert widget.text == "b"


def test_a_text_that_fits_is_not_left_scrolled_out_of_view():
    widget = _field()
    _click(widget)
    _text(widget, "a phrase much longer than the field")
    assert widget._scroll > 0
    while len(widget.text) > 3:
        _key(widget, pygame.K_BACKSPACE)
    assert widget._scroll == 0                 # "a p" fits: show it from the start
    widget.set_text("hello")                  # replacing a long value resets too
    assert widget._scroll == 0


def test_the_cursor_moves_with_the_arrow_keys():
    widget = _field()
    _click(widget)
    _text(widget, "abc")
    _key(widget, pygame.K_HOME)
    assert widget.cursor == 0
    _key(widget, pygame.K_END)
    assert widget.cursor == 3
    _key(widget, pygame.K_LEFT)
    assert widget.cursor == 2
    _key(widget, pygame.K_RIGHT)
    assert widget.cursor == 3


def test_a_numeric_field_only_accepts_digits():
    widget = _field(numeric=True)
    _click(widget)
    _text(widget, "1a2b3")
    assert widget.text == "123"


def test_the_text_is_limited_to_max_length():
    widget = _field(max_length=3)
    _click(widget)
    _text(widget, "abcdef")
    assert widget.text == "abc"


def test_a_rejected_character_reports_no_change():
    widget = _field(max_length=1)
    _click(widget)
    assert _key(widget, pygame.K_a, unicode="a") is True
    assert _key(widget, pygame.K_b, unicode="b") is False   # no room
    assert widget.text == "a"


def test_the_listener_is_called_when_the_text_changes():
    seen = []
    widget = TextInput((0, 0, 100, 30), on_change=seen.append)
    _click(widget)
    _text(widget, "x")
    assert seen == ["x"]


def test_a_broken_listener_does_not_break_typing():
    def boom(_text):
        raise RuntimeError("boom")

    widget = TextInput((0, 0, 100, 30), on_change=boom)
    _click(widget)
    _text(widget, "x")
    assert widget.text == "x"


def test_set_text_and_clear_notify_the_owner():
    seen = []
    widget = TextInput((0, 0, 100, 30), on_change=seen.append)
    widget.text = "hello"
    assert widget.text == "hello"
    widget.clear()
    assert widget.text == ""
    assert seen == ["hello", ""]


def test_the_same_character_is_not_inserted_twice():
    widget = _field()
    _click(widget)
    # A KEYDOWN with a printable character, then the matching TEXTINPUT.
    _key(widget, pygame.K_a, unicode="a")
    _text(widget, "a")
    assert widget.text == "a"


def test_the_field_draws():
    widget = _field()
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    widget.draw(surface)
    _click(widget)
    _text(widget, "hello")
    widget.draw(surface)


# --- Dropdown ----------------------------------------------------------------------

def _dropdown(items=None, **kwargs):
    if items is None:
        items = [("newest", "Newest"), ("oldest", "Oldest")]
    return Dropdown((10, 10, 160, 30), items, **kwargs)


def _motion(widget, pos):
    return widget.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos))


def test_a_new_dropdown_selects_the_first_item():
    widget = _dropdown(prefix="Sort: ")
    assert widget.value == "newest"
    assert widget.button.label == "Sort: Newest"
    assert widget.label_of("oldest") == "Oldest"
    assert widget.label_of("missing") == "missing"


def test_clicking_the_button_toggles_the_list():
    widget = _dropdown()
    assert _click(widget) is True
    assert widget.open
    assert _click(widget) is True
    assert not widget.open


def test_mouse_motion_sets_the_hovered_item():
    widget = _dropdown()
    _click(widget)
    _motion(widget, widget.item_rects()[1].center)
    assert widget.hover == 1
    _motion(widget, (500, 500))
    assert widget.hover == -1


def test_picking_an_item_updates_the_value_and_notifies_once():
    seen = []
    widget = _dropdown(on_select=seen.append)
    _click(widget)
    _click(widget, pos=widget.item_rects()[1].center)
    assert widget.value == "oldest"
    assert not widget.open
    assert seen == ["oldest"]


def test_clicking_outside_closes_without_selecting():
    seen = []
    widget = _dropdown(on_select=seen.append)
    _click(widget)
    assert _click(widget, pos=(500, 500)) is True
    assert not widget.open
    assert widget.value == "newest"
    assert seen == []


def test_escape_closes_the_open_list():
    widget = _dropdown()
    _click(widget)
    event = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
    assert widget.handle_event(event) is True
    assert not widget.open


def test_events_are_swallowed_only_while_the_list_is_open():
    widget = _dropdown()
    other = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a)
    assert widget.handle_event(other) is False
    _click(widget)
    assert widget.handle_event(other) is True


def test_a_broken_listener_does_not_break_the_picker():
    def boom(_value):
        raise RuntimeError("boom")

    widget = _dropdown(on_select=boom)
    _click(widget)
    _click(widget, pos=widget.item_rects()[1].center)
    assert widget.value == "oldest"
    assert not widget.open
    # the picker still works afterwards
    _click(widget)
    _click(widget, pos=widget.item_rects()[0].center)
    assert widget.value == "newest"


def test_an_empty_dropdown_closes_when_drawn():
    widget = Dropdown((10, 10, 160, 30), [])
    assert widget.value is None
    _click(widget)
    assert widget.open
    widget.draw_overlay(pygame.Surface((200, 200)))
    assert not widget.open


def test_set_value_accepts_an_unknown_value():
    widget = _dropdown()
    widget.set_value("custom")
    assert widget.value == "custom"
    assert widget.button.label == "custom"        # str(value) fallback
    empty = Dropdown((10, 10, 160, 30), [])
    empty.set_value("custom")                    # must not crash
    assert empty.button.label == ""


def test_the_dropdown_and_its_open_list_draw():
    widget = _dropdown()
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    widget.draw(surface)
    _click(widget)
    _motion(widget, widget.item_rects()[0].center)
    widget.draw_overlay(surface)

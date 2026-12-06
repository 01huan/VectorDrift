"""Autocomplete in the code editor: popup, keys, applying and the game flow."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift.expr_registry import DOCS, FUNCTIONS, register_function
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, SETUP, GameScene
from vector_drift.scenes.levels import LevelSelectScene
from vector_drift.ui import CodeEditor

pytestmark = pytest.mark.usefixtures("pygame_display")

TAB, ENTER, ESCAPE = pygame.K_TAB, pygame.K_RETURN, pygame.K_ESCAPE


@pytest.fixture
def editor():
    ed = CodeEditor((0, 0), 280)
    ed.set_lines(["", ""], record=False)
    return ed


def key(ed, k, mod=0):
    return ed.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod,
                                            unicode="", scancode=0))


def type_text(ed, text):
    for ch in text:
        ed.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=ch))


# --- the popup --------------------------------------------------------------------

def test_typing_a_prefix_opens_the_popup(editor):
    type_text(editor, "sq")
    assert editor.completion_open()
    assert [item.name for item in editor.completions] == ["sqrt"]


def test_typing_a_bracket_closes_the_popup(editor):
    type_text(editor, "si")
    assert editor.completion_open()
    type_text(editor, "(")
    assert not editor.completion_open()


def test_backspace_narrows_the_popup_again(editor):
    type_text(editor, "sinh")
    assert [item.name for item in editor.completions] == ["sinh"]
    key(editor, pygame.K_BACKSPACE)
    assert [item.name for item in editor.completions] == ["sin", "sinh"]
    # The list widened: the exact match is highlighted again.
    assert editor.completions[editor.completion_index].name == "sin"


def test_typing_more_keeps_the_highlight_when_it_survives(editor):
    type_text(editor, "s")
    while editor.completions[editor.completion_index].name != "sinh":
        key(editor, pygame.K_DOWN)
    type_text(editor, "i")
    assert editor.completions[editor.completion_index].name == "sinh"


def test_a_selection_closes_the_popup(editor):
    type_text(editor, "si")
    key(editor, pygame.K_LEFT, pygame.KMOD_LSHIFT)
    assert not editor.completion_open()


def test_drawing_with_the_popup_open_is_safe(editor):
    type_text(editor, "s")
    editor.draw(pygame.Surface((400, 400)))


def test_drawing_the_popup_in_every_language_is_safe(editor, monkeypatch):
    from vector_drift import i18n

    for language in ("zh-TW", "ja", "ko"):
        monkeypatch.setattr(i18n._preferences, "language", language)
        type_text(editor, "s")
        editor.draw(pygame.Surface((400, 400)))
        for _ in range(3):
            key(editor, pygame.K_BACKSPACE)


# --- keys --------------------------------------------------------------------------

def test_tab_applies_and_selects_the_parameter(editor):
    type_text(editor, "sq")
    assert key(editor, TAB)
    assert editor.lines[0] == "sqrt(x)"
    assert editor.selected_text() == "x"
    type_text(editor, "9")
    assert editor.lines[0] == "sqrt(9)"


def test_enter_applies_too(editor):
    type_text(editor, "si")
    assert key(editor, ENTER)
    assert editor.lines[0] == "sin(x)"
    assert editor.selected_text() == "x"


def test_down_and_up_choose_an_entry(editor):
    type_text(editor, "si")
    names = [item.name for item in editor.completions]
    assert names == ["sin", "sinh"]
    key(editor, pygame.K_DOWN)
    assert editor.completions[editor.completion_index].name == "sinh"
    key(editor, pygame.K_UP)
    assert editor.completions[editor.completion_index].name == "sin"


def test_escape_closes_the_popup(editor):
    type_text(editor, "sq")
    assert key(editor, ESCAPE)
    assert not editor.completion_open()
    assert editor.lines[0] == "sq"


def test_tab_without_a_popup_still_moves_to_the_next_line(editor):
    assert key(editor, TAB)
    assert editor.line == 1


def test_enter_without_a_popup_is_left_to_the_scene(editor):
    assert not key(editor, ENTER)


def test_enter_falls_through_when_the_completion_changes_nothing(editor):
    # "pi" is already complete: Enter must keep its normal meaning.
    type_text(editor, "pi")
    assert [item.name for item in editor.completions] == ["pi"]
    assert not key(editor, ENTER)
    assert not editor.completion_open()
    assert editor.lines[0] == "pi"


def test_applying_is_one_undo_step(editor):
    type_text(editor, "sq")
    key(editor, TAB)
    key(editor, pygame.K_z, pygame.KMOD_LCTRL)
    assert editor.lines[0] == "sq"


def test_redo_restores_the_parameter_selection(editor):
    type_text(editor, "sq")
    key(editor, TAB)
    key(editor, pygame.K_z, pygame.KMOD_LCTRL)
    key(editor, pygame.K_y, pygame.KMOD_LCTRL)
    assert editor.lines[0] == "sqrt(x)"
    assert editor.selected_text() == "x"


def test_constants_complete_and_apply(editor):
    type_text(editor, "p")
    assert [item.name for item in editor.completions] == ["pi"]
    key(editor, TAB)
    assert editor.lines[0] == "pi"


def test_a_registered_function_completes(editor):
    register_function("cube", lambda value: value ** 3,
                      signature="cube(x)", summary="x cubed.")
    try:
        type_text(editor, "cu")
        assert [item.name for item in editor.completions] == ["cube"]
        assert editor.completions[0].summary == "x cubed."
    finally:
        FUNCTIONS.pop("cube", None)
        DOCS.pop("cube", None)


# --- the length limit ---------------------------------------------------------------

def test_the_signature_falls_back_to_the_name_when_it_does_not_fit(editor):
    editor.max_len = 5
    type_text(editor, "sq")
    key(editor, TAB)
    assert editor.lines[0] == "sqrt"       # "sqrt(x)" is too long, "sqrt" fits
    assert editor.col == 4


def test_nothing_is_inserted_when_even_the_name_does_not_fit(editor):
    editor.max_len = 3
    type_text(editor, "sq")
    assert key(editor, TAB)               # consumed: the popup had the key
    assert editor.lines[0] == "sq"
    assert editor.line == 0               # Tab did not jump to the next line
    assert not editor.completion_open()


# --- the game screen -----------------------------------------------------------------

def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _game():
    manager = _manager()
    select = LevelSelectScene(manager)
    manager.switch(select)
    select._start(1)
    return manager.scene


def _press(scene, k):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=0,
                                         unicode="", scancode=0))


def test_enter_completes_in_the_game_instead_of_launching():
    scene = _game()
    type_text(scene.editor, "sq")
    assert scene.editor.completion_open()
    _press(scene, ENTER)
    assert scene.state == SETUP
    assert scene.editor.lines[0] == "sqrt(x)"


def test_escape_closes_the_popup_before_it_pauses():
    scene = _game()
    type_text(scene.editor, "sq")
    _press(scene, ESCAPE)
    assert scene.pause_menu is None
    assert not scene.editor.completion_open()


def test_a_click_on_run_still_launches_while_the_popup_is_open():
    scene = _game()
    type_text(scene.editor, "e")          # a valid formula, with the popup open
    assert scene.editor.completion_open()
    pos = scene.run_button.rect.center
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))
    assert scene.state == FLIGHT
    assert not scene.editor.completion_open()


def test_a_click_on_a_slider_closes_the_popup_and_drags_it():
    scene = _game()
    type_text(scene.editor, "a")          # a parameter, and "a..." completions
    assert scene.editor.completion_open()
    left, right, y = scene.param_panel.track(scene.editor.footer_body, 0)
    pos = ((left + right) // 2, y)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))
    assert not scene.editor.completion_open()
    assert scene.param_panel._dragging == "a"
    assert scene.param_panel.values["a"] != 1.0


def test_escape_in_the_function_lab_closes_the_popup_first():
    from vector_drift.scenes.function_lab import FunctionLabScene

    editor = CodeEditor((0, 0), 280)
    editor.set_lines(["", ""], record=False)
    left = []
    lab = SimpleNamespace(editor=editor, _to_levels=lambda: left.append(True))
    event = pygame.event.Event(pygame.KEYDOWN, key=ESCAPE, mod=0,
                               unicode="", scancode=0)
    type_text(editor, "sq")
    FunctionLabScene.handle_event(lab, event)
    assert not editor.completion_open()
    assert left == []
    FunctionLabScene.handle_event(lab, event)
    assert left == [True]

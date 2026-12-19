"""Saving the function currently in use into the Block Workshop.

The win screen lets the player name the formulas they used and store them in
the library.  These tests cover the shared data-level helper and that entry
point (the game screen's Lab popup is gone: its functions are blocks now).
"""

import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config
from vector_drift.function_library import (
    MAX_FUNCTIONS,
    SavedFunction,
    make_function,
    save_current_function,
)
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.win import WinScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _click(scene, rect):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=rect.center))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))


def _type(scene, text):
    for char in text:
        scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=char))


def _name_in(scene, namer, text):
    _click(scene, namer.name_input.rect)
    namer.name_input.set_text("")
    _type(scene, text)


# --- the shared data operation ---------------------------------------------------

def test_save_current_function_stores_named_formulas():
    session = _manager().session
    result = save_current_function(session, "  my  field ", "-y", "x")
    assert result.ok
    assert len(session.function_library) == 1
    function = session.function_library[0]
    assert isinstance(function, SavedFunction)
    assert (function.name, function.fx, function.fy) == ("my field", "-y", "x")


def test_save_current_function_refuses_a_taken_name():
    session = _manager().session
    session.function_library = [make_function("vortex", "x", "y")]
    result = save_current_function(session, "VORTEX", "-y", "x")
    assert not result.ok
    assert "already exists" in result.message
    assert len(session.function_library) == 1


def test_save_current_function_refuses_invalid_formulas():
    session = _manager().session
    result = save_current_function(session, "broken", "x +", "y")
    assert not result.ok
    assert "fix the formulas" in result.message.lower()
    assert session.function_library == []


def test_save_current_function_refuses_a_full_library():
    session = _manager().session
    session.function_library = [make_function(f"f{i}", "x", "y")
                                for i in range(MAX_FUNCTIONS)]
    result = save_current_function(session, "one more", "x", "y")
    assert not result.ok
    assert str(MAX_FUNCTIONS) in result.message
    assert len(session.function_library) == MAX_FUNCTIONS


def test_save_current_function_accepts_plain_rows():
    session = _manager().session
    session.function_library = [{"id": "a", "name": "old", "fx": "x", "fy": "y"}]
    assert save_current_function(session, "new", "0", "0").ok
    assert all(isinstance(f, SavedFunction) for f in session.function_library)
    assert [f.name for f in session.function_library] == ["old", "new"]


# --- the win screen --------------------------------------------------------------

def _win(fx="x", fy="y"):
    manager = _manager()
    manager.session.level_id = 1
    manager.session.fx_text, manager.session.fy_text = fx, fy
    manager.session.stats = {"fx": fx, "fy": fy}
    scene = WinScene(manager)
    manager.switch(scene)
    return manager, scene


def test_the_win_screen_can_save_the_clears_formulas():
    manager, scene = _win("-y", "x")
    _click(scene, scene.save_function_button.rect)
    assert scene.save_popup
    _name_in(scene, scene.namer, "orbit")
    _click(scene, scene.namer.save_button.rect)
    assert not scene.save_popup
    library = manager.session.function_library
    assert len(library) == 1
    assert (library[0].name, library[0].fx, library[0].fy) == ("orbit", "-y", "x")


def test_the_win_screen_popup_draws_and_can_be_cancelled():
    manager, scene = _win()
    _click(scene, scene.save_function_button.rect)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert not scene.save_popup
    assert manager.session.function_library == []


def test_the_win_screen_uses_the_stats_formulas_as_a_fallback():
    manager, scene = _win("", "")
    manager.session.stats = {"fx": "5", "fy": "0"}
    scene = WinScene(manager)
    manager.switch(scene)
    _click(scene, scene.save_function_button.rect)
    assert (scene.namer.fx, scene.namer.fy) == ("5", "0")


def test_the_win_screen_saves_the_blocks_of_a_field_built_from_blocks():
    from vector_drift.field_blocks import Block, compose

    push = Block("push", params={"fx": 2, "fy": 0})
    manager = _manager()
    manager.session.level_id = 1
    manager.session.fx_text, manager.session.fy_text = compose([push])
    manager.session.stats = {"fx": compose([push])[0], "fy": compose([push])[1]}
    manager.session.blocks = [push.to_dict()]
    scene = WinScene(manager)
    manager.switch(scene)
    _click(scene, scene.save_function_button.rect)
    _name_in(scene, scene.namer, "pusher")
    _click(scene, scene.namer.save_button.rect)
    assert manager.session.function_library[0].blocks == (push.to_dict(),)


def test_the_win_screen_saves_no_blocks_once_the_formulas_changed():
    from vector_drift.field_blocks import Block

    manager = _manager()
    manager.session.level_id = 1
    manager.session.fx_text, manager.session.fy_text = "7", "0"
    manager.session.stats = {"fx": "7", "fy": "0"}
    manager.session.blocks = [Block("push", params={"fx": 2, "fy": 0}).to_dict()]
    scene = WinScene(manager)
    manager.switch(scene)
    _click(scene, scene.save_function_button.rect)
    _name_in(scene, scene.namer, "edited")
    _click(scene, scene.namer.save_button.rect)
    assert manager.session.function_library[0].blocks == ()


def test_the_win_screen_save_does_not_trigger_replay():
    manager, scene = _win()
    _click(scene, scene.save_function_button.rect)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
    # Enter belongs to the modal: it saved, it did not start a replay.
    assert isinstance(manager.scene, WinScene)
    assert len(manager.session.function_library) == 1

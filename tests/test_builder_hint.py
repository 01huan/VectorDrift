"""Apply on a Hint answer: the Blocks tab loads its blocks, the Text tab its formulas."""

from dataclasses import replace
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.builder import SYNCED, TYPED
from vector_drift.field_blocks import compose
from vector_drift.hints import get_hint
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    monkeypatch.setattr(game_module, "run_solver_async", lambda solver, level, **kw: SimpleNamespace(
        running=True, cancel=lambda: None, error=None, result=None))


def _scene(level_id, mode):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.level_id = level_id
    manager.session.money.add(1000)
    scene = GameScene(manager)
    manager.switch(scene)
    scene.set_editor_mode(mode)
    return scene


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))


def _click(scene, rect):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=rect.center, rel=(0, 0), buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=rect.center, button=1))


def _apply(scene, index=0):
    """Open the Hint, page to the answer (confirming and paying as asked), press Apply."""
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    _click(scene, scene.ai_button.rect)
    popup = scene.hint_popup
    while popup.page < popup.answer_page - 1:
        _key(scene, pygame.K_RIGHT)
    _key(scene, pygame.K_RIGHT)
    if popup.confirming:
        _click(scene, popup.confirm_button.rect)
    assert popup.on_answer_page
    _click(scene, popup.apply_buttons[index].rect)
    assert scene.hint_popup is None


@pytest.mark.parametrize("level_id", [1, 3, 12])
def test_the_blocks_tab_loads_the_answers_blocks(level_id):
    scene = _scene(level_id, "blocks")
    _apply(scene)
    answer = get_hint(level_id).answers[0]
    assert scene.block_list.blocks == answer.blocks
    assert scene.block_list.selected is None
    assert scene.editor.lines == list(compose(answer.blocks))
    assert scene.builder_state == SYNCED and scene.editor_mode == "blocks"
    assert scene.session.blocks == [b.to_dict() for b in answer.blocks]
    assert scene.solution_used


def test_the_blocks_formula_may_read_differently_but_is_the_answer():
    scene = _scene(7, "blocks")
    _apply(scene, 1)
    answer = get_hint(7).answers[1]                          # Fy = 6 - x
    assert scene.editor.lines == list(compose(answer.blocks))
    assert scene.editor.lines != [answer.fx, answer.fy]      # the blocks write -(x - 6)
    assert scene.valid


def test_the_text_tab_fills_the_hints_text_and_empties_the_blocks():
    scene = _scene(3, "text")
    scene.block_list.load(get_hint(1).answers[0].blocks)
    scene._blocks_changed()
    _apply(scene, 1)
    answer = get_hint(3).answers[1]
    assert scene.editor.lines == [answer.fx, answer.fy]
    assert scene.session.blocks == []
    scene.block_list = type(scene.block_list).from_dicts(scene.session.blocks)
    assert scene.builder_state == TYPED


def test_an_answer_without_blocks_falls_back_to_the_text_tab(monkeypatch):
    scene = _scene(1, "blocks")
    hint = scene.hint
    bare = replace(hint, answers=tuple(replace(a, blocks=None) for a in hint.answers))
    scene.hint = bare
    _apply(scene)
    answer = bare.answers[0]
    assert scene.editor.lines == [answer.fx, answer.fy]
    assert scene.editor_mode == "text"
    assert scene.session.blocks == []


def test_the_load_is_one_undo_step():
    scene = _scene(1, "blocks")
    scene.editor.set_lines(["", ""], record=False)
    _apply(scene)
    scene.set_editor_mode("text")
    scene.editor.line = 0
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z, mod=pygame.KMOD_CTRL,
                                          unicode="\x1a", scancode=0))
    assert scene.editor.lines[0] == ""

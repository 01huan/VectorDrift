"""Hand-edited formulas on the Blocks tab: the dim list, Use blocks again, Replace / Cancel."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.builder import DETACHED, EMPTY, SYNCED, TYPED
from vector_drift.field_blocks import BLOCK_IDS, Block, compose
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene
from vector_drift.scenes.game_builder import DETACHED_TEXT, TYPED_TEXT
from vector_drift.scenes.game_layout import map_modal_open

pytestmark = pytest.mark.usefixtures("pygame_display")

PUSH = Block("push", params={"fx": 5, "fy": 0})
SWIRL = Block("swirl", params={"a": -6})


@pytest.fixture(autouse=True)
def builder_on(monkeypatch):
    monkeypatch.setattr(config, "BUILDER_TAB", True)
    monkeypatch.setattr(game_module, "run_solver_async", lambda solver, level, **kw: SimpleNamespace(
        running=True, cancel=lambda: None, error=None, result=None))


def _scene(blocks=(), lines=None, level_id=1):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.level_id = level_id
    manager.session.blocks = [b.to_dict() for b in blocks]
    fx, fy = lines if lines is not None else compose(blocks)
    manager.session.fx_text, manager.session.fy_text = fx, fy
    scene = GameScene(manager)
    manager.switch(scene)
    scene.set_editor_mode("blocks")
    return scene


def _press(scene, pos):
    scene._mouse_pos = pos
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1))


def _add_rect(scene):
    scene._place_add_button()
    return scene.add_button.rect


def _draw(scene):
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def _texts(scene, monkeypatch):
    from vector_drift.scenes import game_builder
    seen = []
    real = game_builder.draw_text

    def spy(surface, text, *a, **k):
        seen.append(str(text))
        return real(surface, text, *a, **k)
    monkeypatch.setattr(game_builder, "draw_text", spy)
    _draw(scene)
    return seen


# --- the state is a comparison -------------------------------------------------------------------

def test_matching_formulas_are_synced_and_show_no_message():
    scene = _scene([PUSH])
    assert scene.builder_state == SYNCED and scene.builder_message_lines() == []
    assert scene.blocks_editable


def test_typing_on_the_text_tab_detaches_and_typing_it_back_reattaches():
    scene = _scene([PUSH])
    scene.set_editor_mode("text")
    scene.editor.set_lines(["6", "0"])
    assert scene.builder_state == DETACHED
    scene.editor.set_lines(list(compose([PUSH])))
    assert scene.builder_state == SYNCED            # nothing stored: only the comparison


# --- edited by hand ----------------------------------------------------------------------------

def test_detached_dims_and_locks_the_list_and_the_block_editor(monkeypatch):
    scene = _scene([PUSH, SWIRL], lines=["6", "0"])
    assert scene.builder_state == DETACHED and not scene.blocks_editable
    text = " ".join(_texts(scene, monkeypatch))
    assert "edited by hand" in text
    assert scene.reuse_button.label == "Use blocks again" and scene.reuse_button.enabled
    assert " ".join(scene.builder_message_lines()).replace("  ", " ") == DETACHED_TEXT
    _press(scene, scene.block_row_rect(1).center)
    assert scene.block_list.selected is None                    # rows take no clicks
    _press(scene, scene.block_remove_rect(0).center)
    assert scene.block_list.blocks == (PUSH, SWIRL)              # nothing removed
    assert scene.editor.lines == ["6", "0"]


def test_a_selected_blocks_editor_is_dim_and_takes_nothing_when_detached():
    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    scene.editor.set_lines(["y", "x"])
    editor = scene._sync_block_editor()
    _draw(scene)
    assert not editor.enabled
    slider = editor.sliders()[0]
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(right, y), button=1))
    assert scene.block_list.blocks == (SWIRL,) and scene.editor.lines == ["y", "x"]


def test_use_blocks_again_writes_the_blocks_back_as_one_undo_step():
    scene = _scene([PUSH], lines=["6", "0"])
    _press(scene, _add_rect(scene).center)                      # the same place: Use blocks again
    assert scene.editor.lines == list(compose([PUSH]))
    assert scene.builder_state == SYNCED
    scene.set_editor_mode("text")
    scene.editor.line = 0
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z, mod=pygame.KMOD_CTRL,
                                          unicode="\x1a", scancode=0))
    assert scene.editor.lines == ["6", "0"]                     # Ctrl+Z gives the hand edit back


def test_detached_shows_no_formulas_and_nothing_floats(monkeypatch):
    scene = _scene([PUSH], lines=["6", "0"])
    texts = _texts(scene, monkeypatch)
    assert not any(t.startswith("Fx = ") for t in texts)
    assert not scene.builder_overlay_at(scene.block_row_rect(0).center)


def test_loading_formulas_empties_the_blocks_tab_too():
    scene = _scene([PUSH])
    scene._load_formulas("x", "y")               # a Hint answer on the Text tab
    assert scene.session.blocks == []
    assert scene.block_list.blocks == ()         # nothing stale to "use again"
    assert scene.builder_state == TYPED


def test_four_blocks_and_the_message_still_fit():
    scene = _scene([PUSH, SWIRL, Block("ramp"), Block("switch")], lines=["6", "0"])
    scene._place_add_button()
    assert scene.reuse_button.rect.bottom <= scene.builder_rect.bottom
    assert scene.block_row_rect(0).y > scene.builder_rect.y + config.px(8)


# --- typed, no blocks --------------------------------------------------------------------------

@pytest.mark.parametrize("lines", [("", ""), ("0", "0")])
def test_nothing_typed_adds_without_asking(lines):
    scene = _scene(lines=lines)
    assert scene.builder_state == EMPTY
    _press(scene, _add_rect(scene).center)
    assert scene.builder_confirm is None and scene.add_menu_open


def test_a_typed_formula_warns_and_add_asks_first(monkeypatch):
    scene = _scene(lines=("5", "0"))
    assert scene.builder_state == TYPED
    assert " ".join(scene.builder_message_lines()) == TYPED_TEXT
    _press(scene, _add_rect(scene).center)
    assert scene.builder_confirm is not None and not scene.add_menu_open
    assert map_modal_open(scene)
    _draw(scene)
    _press(scene, scene.builder_confirm["cancel"].rect.center)
    assert scene.builder_confirm is None and not scene.add_menu_open
    assert scene.editor.lines == ["5", "0"]


def test_replace_opens_the_menu_and_the_picked_block_replaces_the_formula():
    scene = _scene(lines=("5", "0"))
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.builder_confirm["replace"].rect.center)
    assert scene.add_menu_open and scene.editor.lines == ["5", "0"]
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("swirl") + 1).center)
    assert scene.editor.lines == list(compose([Block("swirl")]))
    assert scene.builder_state == SYNCED


def test_escape_cancels_the_dialog_and_nothing_behind_it_takes_input():
    scene = _scene(lines=("5", "0"))
    _press(scene, _add_rect(scene).center)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=scene.run_button.rect.center,
                                          button=1))
    assert scene.state == "setup"
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="\x1b",
                                          scancode=0))
    assert scene.builder_confirm is None and scene.pause_menu is None

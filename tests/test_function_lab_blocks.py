"""The Block Workshop's Text / Blocks tabs: the blocks panel, the floating editor, the formulas."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.builder import DETACHED, EMPTY, SYNCED, TYPED
from vector_drift.field_blocks import (
    BLOCK_IDS,
    BLOCK_OPTIONS,
    BLOCK_PARAMS,
    MAX_BLOCKS,
    Block,
    Group,
    compose,
)
from vector_drift.function_library import make_function
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.function_lab import FunctionLabScene

pytestmark = pytest.mark.usefixtures("pygame_display")

PUSH = Block("push", params={"fx": 2})
PULL = Block("pull", params={"c": 0.5, "m": -0.25, "k": 2})
SWIRL = Block("swirl", params={"a": -6, "b": -2.5})
SWITCH = Block("switch", options={"target": "fy"}, params={"c": 3, "k": -10})


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _scene(blocks=(), lines=None, **kw):
    """A lab on the Blocks tab: the blocks (with their formulas, unless ``lines``
    says the formula was edited by hand) and optionally hand-edited ``lines``."""
    manager = _manager()
    saved = [b.to_dict() for b in blocks]
    prefill = {}
    if blocks and lines is None:
        prefill = dict(zip(("fx_text", "fy_text"), compose(blocks)))
    scene = FunctionLabScene(manager, blocks=saved or None, **prefill, **kw)
    manager.switch(scene)
    if lines is not None:
        scene.editor.set_lines(list(lines), record=False)
    return scene


def _press(scene, pos):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0),
                                         buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1))


def _menu_scroll_to(scene, index):
    """Scroll the add menu so row ``index`` from the top is shown."""
    from vector_drift.scenes.block_menu import MENU_ROWS

    scene.block_menu.scroll = max(0, index - (MENU_ROWS - 1))


def _menu_press(scene, index):
    """Press add menu row ``index`` from the top, scrolling it into view first."""
    _menu_scroll_to(scene, index)
    start, _rows = scene.block_menu.visible(scene._menu_functions())
    _press(scene, scene.add_menu_item_rect(index - start).center)


def _drag(scene, start, end):
    """Press at ``start``, move (held) to ``end`` and let go there."""
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=start, rel=(0, 0),
                                          buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=start, button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=end,
                                          rel=(end[0] - start[0], end[1] - start[1]),
                                          buttons=(1, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=end, button=1))


def _add_rect(scene):
    scene._place_add_button()           # it follows the list
    return scene.add_button.rect


def _draw(scene):
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def _texts(scene, monkeypatch):
    from vector_drift.scenes import block_menu, function_lab, lab_blocks
    seen = []
    for module in (function_lab, lab_blocks, block_menu):
        real = module.draw_text

        def spy(surface, text, *a, _real=real, **k):
            seen.append(str(text))
            return _real(surface, text, *a, **k)

        monkeypatch.setattr(module, "draw_text", spy)
    _draw(scene)
    return seen


# --- the tabs -------------------------------------------------------------------

def test_the_lab_opens_on_the_blocks_tab():
    scene = _scene()
    assert scene.on_blocks_tab
    assert scene.block_list.blocks == () and scene.blocks_state == EMPTY


def test_the_tabs_switch_the_editor():
    scene = _scene()
    _press(scene, scene.editor_tabs[0].rect.center)          # Text
    assert not scene.on_blocks_tab and scene.editor_mode == "text"
    _press(scene, scene.editor_tabs[1].rect.center)          # Blocks
    assert scene.on_blocks_tab


def test_the_text_tab_hint_points_to_the_blocks():
    from vector_drift.scenes.function_lab import HINT_TEXT

    assert "Blocks tab" in HINT_TEXT
    assert "+ Add block" in HINT_TEXT
    assert "saved are blocks too" in HINT_TEXT


def test_formulas_out_of_nowhere_open_the_text_tab():
    manager = _manager()
    scene = FunctionLabScene(manager, fx_text="x - y", fy_text="sin(x)")
    assert not scene.on_blocks_tab
    assert scene.blocks_state == TYPED


def test_blocks_arriving_with_their_formulas_open_the_blocks_tab():
    blocks = [PUSH, SWIRL]
    fx, fy = compose(blocks)
    manager = _manager()
    scene = FunctionLabScene(manager, fx_text=fx, fy_text=fy,
                             blocks=[b.to_dict() for b in blocks])
    assert scene.on_blocks_tab
    assert scene.blocks_state == SYNCED


def test_the_text_tab_still_takes_typing_when_chosen():
    scene = _scene()
    _press(scene, scene.editor_tabs[0].rect.center)
    scene.editor.set_lines(["", ""])
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=scene.editor.text_area(0).center))
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="x"))
    assert scene.editor.lines[0] == "x"


def test_the_blocks_tab_keeps_the_editor_from_typing():
    scene = _scene([PUSH], lines=compose([PUSH]))
    before = list(scene.editor.lines)
    for char in "xy":
        scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=char))
    assert scene.editor.lines == before


# --- the blocks list --------------------------------------------------------------

def test_the_add_menu_offers_the_five_blocks_and_adds_one_selected():
    scene = _scene([PUSH])
    _press(scene, _add_rect(scene).center)
    assert scene.add_menu_open
    menu = scene.add_menu_rect()
    assert scene.plot_rect.contains(menu)
    _draw(scene)
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("swirl") + 1).center)
    assert not scene.add_menu_open
    assert scene.block_list.blocks == (PUSH, Block("swirl"))
    assert scene.block_list.selected == 1
    assert scene.editor.lines == list(compose([PUSH, Block("swirl")]))
    assert scene.blocks_state == SYNCED


def test_a_click_beside_the_add_menu_only_closes_it():
    scene = _scene([PUSH])
    _press(scene, _add_rect(scene).center)
    _press(scene, (config.WINDOW_W - 40, config.WINDOW_H - 40))
    assert not scene.add_menu_open
    assert scene.block_list.blocks == (PUSH,)


def test_four_blocks_dim_the_add_button():
    scene = _scene([PUSH, PULL, SWIRL, SWITCH])
    assert MAX_BLOCKS == 4
    scene._place_add_button()
    assert not scene.add_button.enabled
    _press(scene, _add_rect(scene).center)
    assert not scene.add_menu_open and len(scene.block_list.blocks) == 4


def test_a_click_selects_a_row_and_the_lit_row_again_unselects_it():
    scene = _scene([PUSH, SWIRL])
    _press(scene, scene.block_row_rect(1).center)
    assert scene.block_list.selected == 1
    _press(scene, scene.block_row_rect(1).center)
    assert scene.block_list.selected is None


def test_the_cross_removes_a_block():
    scene = _scene([PUSH, SWIRL])
    _press(scene, scene.block_row_rect(1).center)
    _press(scene, scene.block_remove_rect(0).center)
    assert scene.block_list.blocks == (SWIRL,)
    assert scene.block_list.selected == 0
    assert scene.editor.lines == list(compose([SWIRL]))


def test_the_operator_chip_cycles_and_rewrites_the_formulas():
    scene = _scene([PUSH, SWIRL])
    assert scene.block_op_rect(0) is None
    _press(scene, scene.block_op_rect(1).center)
    assert scene.block_list.blocks[1].op == "-"
    assert scene.block_list.selected is None                  # the chip is not the row
    assert scene.editor.lines == list(compose(scene.block_list.blocks))
    _press(scene, scene.block_op_rect(1).center)
    assert scene.block_list.blocks[1].op == "*"
    assert scene.editor.lines == list(compose(scene.block_list.blocks))


def test_dragging_one_row_onto_another_combines_them():
    scene = _scene([PUSH, SWIRL])
    _drag(scene, scene.block_row_rect(1).center, scene.block_row_rect(0).center)
    assert scene.block_list.blocks == (Group(combine="+", left=PUSH, right=SWIRL),)
    assert scene.editor.lines == list(compose(scene.block_list.blocks))


def test_an_empty_slot_takes_a_block_from_the_add_menu():
    scene = _scene([Group(combine="*")])
    _press(scene, scene.block_slot_rect(0, "left").center)
    assert scene.add_menu_open and scene.add_target == (0, "left")
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("push") + 1).center)
    assert not scene.add_menu_open
    assert scene.block_list.at((0, "left")) == Block("push")
    assert scene.editor.lines == list(compose(scene.block_list.blocks))


def test_a_slots_cross_removes_its_entry():
    scene = _scene([Group(combine="*", left=PUSH, right=SWIRL)])
    _press(scene, scene.block_slot_remove_rect(0, "left").center)
    assert scene.block_list.at((0, "left")) is None
    assert scene.editor.lines == list(compose(scene.block_list.blocks))


def test_adding_into_a_nested_group_from_the_floating_editor():
    inner = Group(combine="+", left=PUSH)
    scene = _scene([Group(combine="*", left=inner)])
    _press(scene, scene.block_slot_rect(0, "left").center)       # select the nested group
    editor = scene._sync_block_editor()
    _press(scene, editor._links[1][1].center)                    # its empty right slot
    assert scene.add_menu_open and scene.add_target == (0, "left", "right")
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("swirl") + 1).center)
    assert scene.block_list.at((0, "left", "right")) == Block("swirl")


def test_a_nested_blocks_editor_has_a_back_button():
    scene = _scene([Group(combine="*")])
    _press(scene, scene.block_slot_rect(0, "left").center)
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("push") + 1).center)
    assert scene.block_list.selected_path == (0, "left")
    scene._sync_block_editor()
    back = scene.editor_back_rect()
    assert back is not None
    _press(scene, back.center)
    assert scene.block_list.selected_path == (0,)


def test_the_groups_inner_operator_cycles():
    scene = _scene([Group(combine="+", left=PUSH, right=SWIRL)])
    _press(scene, scene._group_slots(0)["op"].center)
    assert scene.block_list.blocks[0].combine == "-"
    assert scene.editor.lines == list(compose(scene.block_list.blocks))


def test_dragging_a_slot_entry_out_puts_it_back_in_the_list():
    scene = _scene([Group(combine="*", left=PUSH, right=SWIRL)])
    row = scene.block_row_rect(0)
    _drag(scene, scene.block_slot_rect(0, "left").center, (row.centerx, row.bottom + 5))
    assert scene.block_list.blocks == (Group(combine="*", right=SWIRL), PUSH)
    assert scene.editor.lines == list(compose(scene.block_list.blocks))


def test_an_interrupted_drag_does_not_replay_its_drop():
    scene = _scene([PUSH, SWIRL])
    start = scene.block_row_rect(0).center
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=start, rel=(0, 0),
                                          buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=start, button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(start[0], start[1] + 8),
                                          rel=(0, 8), buttons=(1, 0, 0)))
    assert scene.block_drag is not None
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0,
                                          unicode="", scancode=0))
    assert scene.block_drag is None
    _press(scene, scene.block_row_rect(1).center)
    assert scene.block_list.selected == 1


def test_a_drag_does_not_survive_a_tab_switch():
    scene = _scene([PUSH, SWIRL])
    start = scene.block_row_rect(0).center
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=start, rel=(0, 0),
                                          buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=start, button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION,
                                          pos=scene.block_row_rect(1).center,
                                          rel=(0, 8), buttons=(1, 0, 0)))
    assert scene.block_drag is not None
    scene.set_editor_mode("text")
    scene.set_editor_mode("blocks")
    assert scene.block_drag is None


def test_four_blocks_and_the_add_button_fit_in_the_panel():
    scene = _scene([PUSH, PULL, SWIRL, SWITCH])
    scene._place_add_button()
    panel = scene.blocks_panel_rect
    assert scene.block_row_rect(0).y >= panel.y
    assert scene.block_row_rect(3).bottom <= scene.add_button.rect.top
    assert scene.add_button.rect.bottom <= panel.bottom


# --- saved functions as blocks ------------------------------------------------------

def test_a_saved_function_is_offered_in_the_add_menu_and_adds_as_a_row():
    scene = _scene()
    scene.session.function_library = [make_function("vortex", "-y", "x")]
    _press(scene, _add_rect(scene).center)
    # rows: the operator group, the five blocks, the YOUR FUNCTIONS header, then the function
    _menu_press(scene, 7)
    assert len(scene.block_list.blocks) == 1
    assert scene.editor.lines == ["-y", "x"]
    assert scene.blocks_state == SYNCED
    assert scene.valid and scene.field is not None


def test_the_add_menu_does_not_offer_the_function_being_edited():
    scene = _scene()
    mine = make_function("mine", "x", "0")
    other = make_function("other", "y", "0")
    scene.session.function_library = [mine, other]
    scene._rebuild()
    _press(scene, scene.rows[0][2]["load"].rect.center)        # edit "mine"
    assert scene.editing_id == mine.id
    _press(scene, _add_rect(scene).center)
    offered = [entry for kind, entry in scene.block_menu.entries(scene._menu_functions())
               if kind == "function"]
    assert offered == [other]                                 # never itself


def test_a_saved_function_joins_the_blocks_formula():
    scene = _scene()
    scene.session.function_library = [make_function("sideways", "x", "0")]
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # the function
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(1).center)          # then Push
    assert scene.editor.lines == list(compose(scene.block_list.blocks))
    assert scene.editor.lines[0].startswith("x + ")
    assert scene.blocks_state == SYNCED


def test_a_function_with_variables_gets_sliders_in_the_lab():
    scene = _scene()
    scene.session.function_library = [make_function("scaled", "a*x + b", "0")]
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)
    editor = scene._sync_block_editor()
    assert [row.name for row in editor.sliders()] == ["a", "b"]
    slider = editor.sliders()[0]
    left, right, y = slider.track()
    _press(scene, (right, y))
    assert scene.block_list.blocks[0].params["a"] == slider.max
    assert scene.editor.lines == list(compose(scene.block_list.blocks))
    assert scene.blocks_state == SYNCED


def test_a_function_row_has_no_editor_box_and_removes_cleanly():
    scene = _scene()
    scene.session.function_library = [make_function("vortex", "-y", "x")]
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)
    assert scene.block_list.selected == 0             # the added function is selected
    assert scene.block_editor_rect() is None           # nothing to slide
    _draw(scene)
    _press(scene, scene.block_remove_rect(0).center)
    assert scene.block_list.blocks == ()
    assert scene.editor.lines == ["0", "0"]


def test_a_function_too_long_for_the_editor_is_refused_with_a_message():
    scene = _scene()
    scene.session.function_library = [make_function("huge", "x" * 900, "0"),
                                      make_function("huge2", "y" * 900, "0")]
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # huge: fits alone
    assert len(scene.block_list.blocks) == 1
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # huge again: too long
    assert len(scene.block_list.blocks) == 1
    assert "too long" in scene.message.lower()


def test_a_block_that_would_overflow_the_editor_is_refused():
    scene = _scene()
    scene.session.function_library = [make_function("huge", "x" * 996, "0")]
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # the function
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(1).center)          # Push: exactly at the cap
    assert len(scene.block_list.blocks) == 2
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(1).center)          # one more: refused
    assert len(scene.block_list.blocks) == 2
    assert "too long" in scene.message.lower()
    assert scene.blocks_state == SYNCED


def test_a_slider_that_would_overflow_the_editor_snaps_back():
    scene = _scene()
    scene.session.function_library = [make_function("huge", "x" * 996, "0")]
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(1).center)          # Push at fx 3: the cap
    slider = scene._sync_block_editor().sliders()[0]           # the added block is selected
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(left, y), button=1))
    assert scene.block_list.blocks[1] == Block("push")         # unchanged
    assert slider.value == 3                                   # the knob went back


def test_many_variables_keep_the_box_inside_the_window():
    from vector_drift.scenes.block_editor import MAX_ROWS_H

    letters = [ch for ch in "abcdefghijklmnopqrstuvwz" if ch not in "xye"]
    scene = _scene()
    scene.session.function_library = [make_function("many", " + ".join(letters), "0")]
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)
    editor = scene._sync_block_editor()
    assert len(editor.sliders()) == len(letters)
    assert editor.height <= MAX_ROWS_H
    assert 0 <= editor.box.y and editor.box.bottom <= config.WINDOW_H
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-1,
                                          pos=editor.area.center))
    assert editor._scroll > 0                    # the rest of the rows is reachable
    _draw(scene)


def test_a_hand_edit_locks_the_block_editor_at_once():
    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    slider = scene._sync_block_editor().sliders()[0]
    left, right, y = slider.track()
    scene.editor.set_lines(["y", "x"])           # by hand, no draw in between
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(right, y), button=1))
    assert scene.block_list.blocks == (SWIRL,)
    assert scene.editor.lines == ["y", "x"]


def test_escape_closes_an_open_box_before_leaving_the_lab():
    scene = _scene([PUSH])
    _press(scene, scene.block_row_rect(0).center)
    assert scene.block_list.selected == 0
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert scene.block_list.selected is None and scene.manager.scene is scene
    _press(scene, _add_rect(scene).center)
    assert scene.add_menu_open
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert not scene.add_menu_open and scene.manager.scene is scene
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert scene.manager.scene is not scene


def test_with_the_tabs_hidden_the_lab_is_text_only(monkeypatch):
    monkeypatch.setattr(config, "BUILDER_TAB", False)
    scene = _scene()
    assert not scene.on_blocks_tab and scene.editor_mode == "text"
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=scene.editor.text_area(0).center))
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="x"))
    assert scene.editor.lines[0] == "x"
    _draw(scene)


def test_the_add_menu_shows_a_functions_description(monkeypatch):
    scene = _scene()
    scene.session.function_library = [
        make_function("vortex", "-y", "x", description="spins the ship around"),
        make_function("plain", "x", "y"),
    ]
    _press(scene, _add_rect(scene).center)
    _menu_scroll_to(scene, 7)                    # the function row sits below the first window
    texts = _texts(scene, monkeypatch)
    assert any("spins the ship around" in t for t in texts)
    assert any("Fx -y" in t and "Fy x" in t for t in texts)     # the formulas stay


def test_the_last_menu_rows_are_reachable():
    from vector_drift.scenes.block_menu import BlockMenu

    functions = [make_function(f"f{i}", "x", "y", description="does things")
                 for i in range(2)]
    menu = BlockMenu()
    menu.scroll = 99                                   # as far as the wheel can go
    _start, rows = menu.visible(functions)
    assert ("function", functions[-1]) in rows          # the last function is shown


def test_a_long_menu_stays_within_its_height():
    from vector_drift.config import px
    from vector_drift.scenes.block_menu import ROWS_MAX_H

    functions = [make_function(f"f{i}", "x", "y", description="does things")
                 for i in range(10)]
    menu = _scene().block_menu
    menu.scroll = 4
    _start, rows = menu.visible(functions)
    assert sum(menu.row_height(entry) for entry in rows) <= px(ROWS_MAX_H)
    assert len(rows) < 7                                    # descriptions take room


def test_the_add_menu_scrolls_to_more_functions():
    scene = _scene()
    scene.session.function_library = [make_function(f"f{i}", "x", "y") for i in range(5)]
    _press(scene, _add_rect(scene).center)
    assert scene.block_menu.scroll == 0
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-1))
    assert scene.block_menu.scroll == 1
    first_shown, rows = scene.block_menu.visible(scene._menu_functions())
    assert first_shown == 1 and len(rows) == 7


# --- the selected block's editor ----------------------------------------------------

@pytest.mark.parametrize("block", [PUSH, PULL, SWIRL, SWITCH, Block("ramp")], ids=lambda b: b.kind)
def test_the_selected_blocks_editor_floats_on_the_preview_with_every_control(block):
    scene = _scene([block])
    _press(scene, scene.block_row_rect(0).center)
    box = scene.block_editor_rect()
    assert scene.plot_rect.contains(box)
    names = [row.name for row in scene.block_editor.rows]
    assert names == list(BLOCK_OPTIONS[block.kind]) + list(BLOCK_PARAMS[block.kind])


def test_a_slider_change_writes_the_formulas_into_the_editor():
    scene = _scene([PUSH])
    _press(scene, scene.block_row_rect(0).center)
    slider = scene.block_editor.sliders()[0]
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(right, y), button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(right, y), button=1))
    block = scene.block_list.blocks[0]
    assert block != PUSH
    assert scene.editor.lines == list(compose([block]))
    assert scene.blocks_state == SYNCED
    assert scene.valid and scene.field is not None


def test_a_slider_drag_is_one_undo_step():
    scene = _scene([PUSH])
    _press(scene, scene.block_row_rect(0).center)
    before = list(scene.editor.lines)
    slider = scene.block_editor.sliders()[0]
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(left, y), button=1))
    for x in range(left, right, 20):
        scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(x, y)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(right, y), button=1))
    dragged = list(scene.editor.lines)
    assert dragged != before
    scene.set_editor_mode("text")
    scene.editor.line = 0
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z, mod=pygame.KMOD_CTRL,
                                          unicode="\x1a", scancode=0))
    assert scene.editor.lines == before


def test_a_discarded_drag_does_not_join_the_next_undo_step():
    scene = _scene([PUSH])
    _press(scene, scene.block_row_rect(0).center)
    slider = scene._sync_block_editor().sliders()[0]
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(left, y), button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(right, y)))
    first = list(scene.editor.lines)
    # The box is closed mid-drag (Esc): the drag is abandoned, never released.
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert scene.block_list.selected is None
    _press(scene, scene.block_row_rect(0).center)
    slider = scene._sync_block_editor().sliders()[0]
    left, right, y = slider.track()
    middle = ((left + right) // 2, y)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=middle, button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=middle, button=1))
    second = list(scene.editor.lines)
    assert second != first
    scene.set_editor_mode("text")
    scene.editor.line = 0
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z, mod=pygame.KMOD_CTRL,
                                          unicode="\x1a", scancode=0))
    assert scene.editor.lines == first       # one undo takes back the second drag only


def test_the_box_keeps_off_the_probes_start_and_path():
    from vector_drift.box_place import covers

    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    box = scene.block_editor_rect()
    circles, points = scene._float_avoid()
    assert circles and points
    assert covers(tuple(box), circles, points) == (False, 0)


def test_the_blocks_editor_takes_clicks_before_the_preview_does():
    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    start = (scene.start_x, scene.start_y)
    box = scene.block_editor_rect()
    # A click on the box is the box's, not the probe's.
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=box.center, button=1))
    assert (scene.start_x, scene.start_y) == start


# --- typed, no blocks ----------------------------------------------------------------

def test_a_typed_formula_warns_and_the_next_block_replaces_it(monkeypatch):
    scene = _scene(lines=("5", "0"))
    assert scene.blocks_state == TYPED
    texts = _texts(scene, monkeypatch)
    assert any("replaces the formula you typed" in t for t in texts)
    _press(scene, _add_rect(scene).center)
    assert scene.add_menu_open
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("swirl") + 1).center)
    assert scene.editor.lines == list(compose([Block("swirl")]))
    assert scene.blocks_state == SYNCED


# --- edited by hand ------------------------------------------------------------------

def test_a_hand_edit_locks_the_list_and_use_blocks_again_restores_it():
    scene = _scene([PUSH], lines=("6", "0"))
    assert scene.blocks_state == DETACHED
    assert not scene.blocks_editable
    _press(scene, scene.block_row_rect(0).center)
    assert scene.block_list.selected is None
    _press(scene, scene.block_remove_rect(0).center)
    assert scene.block_list.blocks == (PUSH,)
    assert scene.editor.lines == ["6", "0"]
    _place = scene.reuse_button.rect
    _press(scene, _place.center)
    assert scene.editor.lines == list(compose([PUSH]))
    assert scene.blocks_state == SYNCED


def test_use_blocks_again_is_one_undo_step():
    scene = _scene([PUSH], lines=("6", "0"))
    scene._place_add_button()                  # the button follows the list
    _press(scene, scene.reuse_button.rect.center)
    assert scene.editor.lines == list(compose([PUSH]))       # really written
    scene.set_editor_mode("text")
    scene.editor.line = 0
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z, mod=pygame.KMOD_CTRL,
                                          unicode="\x1a", scancode=0))
    assert scene.editor.lines == ["6", "0"]


def test_a_detached_blocks_editor_is_dim_and_takes_nothing():
    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    scene.editor.set_lines(["y", "x"])
    editor = scene._sync_block_editor()
    _draw(scene)
    assert not editor.enabled
    slider = editor.sliders()[0]
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(right, y), button=1))
    assert scene.block_list.blocks == (SWIRL,)
    assert scene.editor.lines == ["y", "x"]


# --- the rest of the lab keeps working -------------------------------------------------

def test_saving_from_the_blocks_tab_stores_the_composed_formulas():
    scene = _scene()
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("push") + 1).center)
    scene.name_input.set_text("pusher")
    _press(scene, scene.save_button.rect.center)
    library = scene.session.function_library
    assert len(library) == 1
    assert library[0].name == "pusher"
    assert (library[0].fx, library[0].fy) == compose([Block("push")])


def test_saving_keeps_the_blocks_and_loading_restores_them():
    scene = _scene([PUSH, SWIRL])
    scene.name_input.set_text("combo")
    _press(scene, scene.save_button.rect.center)
    function = scene.session.function_library[0]
    assert function.blocks == tuple(scene.block_list.to_dicts())
    _press(scene, scene.new_button.rect.center)              # start over
    assert scene.block_list.blocks == ()
    scene._rebuild()
    _press(scene, scene.rows[0][2]["load"].rect.center)      # and load it back
    assert scene.block_list.blocks == (PUSH, SWIRL)
    assert scene.on_blocks_tab                              # shown as blocks, not text
    assert scene.blocks_state == SYNCED


def test_a_group_restores_from_a_saved_function():
    scene = _scene()
    group = Group(combine="*", left=PUSH, right=SWIRL)
    scene.restore_blocks([group.to_dict()])
    assert scene.block_list.blocks == (group,)
    assert scene.editor.lines == list(compose([group]))


def test_a_clamped_saved_value_still_restores():
    scene = _scene()
    scene.restore_blocks([{"kind": "push", "params": {"fx": 999}}])
    assert scene.block_list.blocks == (Block("push", params={"fx": 999}),)
    assert scene.editor.lines == list(compose(scene.block_list.blocks))


def test_a_non_dict_slot_does_not_overwrite_the_saved_formulas():
    scene = _scene()
    scene.editor.set_lines(["x + 2", "0"], record=False)
    scene.restore_blocks([{"group": {"left": "garbage", "right": {"kind": "push"}}}])
    assert scene.editor.lines == ["x + 2", "0"]


def test_a_broken_group_slot_does_not_overwrite_the_saved_formulas():
    scene = _scene()
    scene.editor.set_lines(["x + 2", "0"], record=False)
    scene.restore_blocks([{"group": {"left": {"kind": "nope"},
                                     "right": {"kind": "push"}}}])
    assert scene.editor.lines == ["x + 2", "0"]


def test_saving_keeps_the_operators_too():
    scene = _scene([PUSH, SWIRL])
    assert scene.block_list.set_operator(1, "*")
    scene._blocks_changed()
    scene.name_input.set_text("product")
    _press(scene, scene.save_button.rect.center)
    _press(scene, scene.new_button.rect.center)              # start over
    assert scene.block_list.blocks == ()
    scene._rebuild()
    _press(scene, scene.rows[0][2]["load"].rect.center)      # and load it back
    assert [block.op for block in scene.block_list.blocks] == ["+", "*"]
    assert scene.blocks_state == SYNCED


def test_a_function_layer_can_be_opened_until_the_last_one():
    manager = _manager()
    from vector_drift.field_blocks import FunctionRef

    push = Block("push", params={"fx": 2, "fy": 0})
    inner = make_function("inner", "2", "0", blocks=[push.to_dict()])
    inner_entry = FunctionRef(inner.name, inner.fx, inner.fy, function_id=inner.id,
                              entries=inner.blocks).to_dict()
    base = make_function("base", "x", "0", blocks=[inner_entry])
    manager.session.function_library = [base]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # base as a block
    editor = scene._sync_block_editor()
    assert editor.title.startswith("Function")                   # base
    height = editor.height                                      # base: one link row
    _press(scene, editor._links[0][1].center)                    # into inner
    assert editor.title.startswith("Function") and editor._back is not None
    assert editor.height == height + editor._links[0][1].height  # its entry + the back row
    _press(scene, editor._links[0][1].center)                    # into Push
    assert editor.title.startswith("Push")
    assert len(editor.sliders()) == 2                            # its fx and fy
    assert editor.box.bottom <= config.WINDOW_H
    _press(scene, editor._back.center)                           # back up
    assert editor.title.startswith("Function")


def test_a_nested_block_can_be_adjusted_and_the_root_follows():
    manager = _manager()
    push = Block("push", params={"fx": 2, "fy": 0})
    base = make_function("base", "2", "0", blocks=[push.to_dict()])
    manager.session.function_library = [base]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # base as a block
    editor = scene._sync_block_editor()
    _press(scene, editor._links[0][1].center)                  # into Push
    slider = editor.sliders()[0]                               # its fx
    _left, right, y = slider.track()
    _press(scene, (right, y))
    root = scene.block_list.blocks[0]
    assert root.fx == "10"                                     # the function follows
    assert scene.editor.lines == list(compose(scene.block_list.blocks))
    assert scene.blocks_state == SYNCED


def test_removing_another_block_keeps_the_drill_down():
    manager = _manager()
    push = Block("push", params={"fx": 2, "fy": 0})
    manager.session.function_library = [
        make_function("base", "2", "0", blocks=[push.to_dict()])]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(1).center)          # Push
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # base, selected
    editor = scene._sync_block_editor()
    _press(scene, editor._links[0][1].center)                  # into its entry
    assert len(editor.stack) == 2
    _press(scene, scene.block_remove_rect(0).center)           # remove Push, above
    assert len(scene.block_list.blocks) == 1
    now = scene._sync_block_editor()
    assert now is editor and len(now.stack) == 2               # still in the layer


def test_a_nested_adjustment_survives_the_community_round_trip():
    manager = _manager()
    push = Block("push", params={"fx": 2, "fy": 0})
    manager.session.function_library = [
        make_function("base", "2", "0", blocks=[push.to_dict()])]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)
    editor = scene._sync_block_editor()
    _press(scene, editor._links[0][1].center)                  # into Push
    slider = editor.sliders()[0]
    _left, right, y = slider.track()
    _press(scene, (right, y))                                  # its fx
    assert scene.block_list.blocks[0].fx == "10"
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=scene.community_button.rect.center))
    lab = manager.scene.back_to(manager)
    assert lab.blocks_state == SYNCED
    assert lab.block_list.blocks[0].fx == "10"


def test_loading_an_adjusted_function_keeps_the_adjustment():
    manager = _manager()
    push = Block("push", params={"fx": 2, "fy": 0})
    manager.session.function_library = [
        make_function("base", "2", "0", blocks=[push.to_dict()])]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # base as a block
    editor = scene._sync_block_editor()
    _press(scene, editor._links[0][1].center)                  # into Push
    slider = editor.sliders()[0]
    _left, right, y = slider.track()
    _press(scene, (right, y))                                  # its fx: 2 -> 10
    scene.name_input.set_text("combo")
    _press(scene, scene.save_button.rect.center)
    combo = next(f for f in manager.session.function_library if f.name == "combo")
    scene._new()
    scene._load(combo)                                        # refreshing must keep it
    assert scene.block_list.blocks[0].fx == "10"


def test_a_function_block_follows_the_function_it_came_from():
    from dataclasses import replace

    manager = _manager()
    base = make_function("base", "x", "0")
    manager.session.function_library = [base]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, _add_rect(scene).center)
    _menu_press(scene, 7)          # base as a block
    assert scene.block_list.blocks[0].function_id == base.id
    scene.name_input.set_text("combo")
    _press(scene, scene.save_button.rect.center)
    combo = next(f for f in manager.session.function_library if f.name == "combo")
    # The base function changes...
    manager.session.function_library[0] = replace(base, fx="2*x")
    scene._new()
    scene._load(combo)
    # ...and the block that uses it follows.
    assert scene.block_list.blocks[0].fx == "2*x"
    assert scene.editor.lines[0] == "2*x"
    assert scene.blocks_state == SYNCED


def test_deleting_a_function_used_by_another_asks_first():
    manager = _manager()
    manager.session.function_library = [make_function("base", "x", "0")]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, _add_rect(scene).center)                    # combo uses base
    _menu_press(scene, 7)
    scene.name_input.set_text("combo")
    _press(scene, scene.save_button.rect.center)
    scene._rebuild()
    row = next(entry for entry in scene.rows if entry[0].name == "base")
    _press(scene, row[2]["delete"].rect.center)
    assert scene.delete_confirm is not None
    assert [f.name for f in scene.delete_confirm["users"]] == ["combo"]
    assert any(f.name == "base" for f in manager.session.function_library)
    _press(scene, scene.delete_confirm["cancel"].rect.center)
    assert scene.delete_confirm is None
    assert any(f.name == "base" for f in manager.session.function_library)
    _press(scene, row[2]["delete"].rect.center)               # again, and confirm
    _press(scene, scene.delete_confirm["delete"].rect.center)
    assert all(f.name != "base" for f in manager.session.function_library)


def test_the_delete_warning_marks_a_user_list_it_cuts(monkeypatch):
    from vector_drift.config import px
    from vector_drift.field_blocks import FunctionRef
    from vector_drift.scenes import function_lab
    from vector_drift.ui import wrap_text

    scene = _scene()
    base = make_function("base", "x", "0")
    users = []
    for i in range(20):
        name = f"a very long dependent function name {i}"
        ref = FunctionRef(name, "x", "0", function_id=base.id)
        users.append(make_function(name, "x", "0", blocks=[ref.to_dict()]))
    scene.session.function_library = [base] + users
    scene._ask_delete(base)
    assert scene.delete_confirm is not None

    seen = []
    real = function_lab.draw_text

    def spy(surface, text, *a, **k):
        seen.append(str(text))
        return real(surface, text, *a, **k)

    monkeypatch.setattr(function_lab, "draw_text", spy)
    scene._draw_delete_confirm(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    names = ", ".join(user.name for user in scene.delete_confirm["users"])
    lines = wrap_text(f"These functions use it: {names}", 16,
                      scene.confirm_rect().w - 2 * px(24))
    assert len(lines) > 3                      # the card holds three lines
    assert seen[1:4] == lines[:2] + [lines[2] + "…"]


def test_deleting_an_unused_function_is_immediate():
    manager = _manager()
    manager.session.function_library = [make_function("alone", "x", "0")]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, scene.rows[0][2]["delete"].rect.center)
    assert scene.delete_confirm is None
    assert manager.session.function_library == []


def test_loading_damaged_blocks_keeps_the_functions_formulas():
    manager = _manager()
    manager.session.function_library = [
        make_function("damaged", "x - 3", "sin(y)", blocks=({"junk": 1},))]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _press(scene, scene.rows[0][2]["load"].rect.center)
    assert scene.editor.lines == ["x - 3", "sin(y)"]
    assert scene.block_list.blocks == ()


def test_a_hand_edited_formula_saves_no_blocks():
    scene = _scene([PUSH], lines=("5", "0"))                 # edited by hand
    scene.name_input.set_text("typed")
    _press(scene, scene.save_button.rect.center)
    assert scene.session.function_library[0].blocks == ()


def test_loading_a_function_starts_the_blocks_over():
    scene = _scene([PUSH, SWIRL])
    scene.session.function_library = [make_function("vortex", "-y", "x")]
    scene._rebuild()
    _press(scene, scene.rows[0][2]["load"].rect.center)
    assert scene.block_list.blocks == ()
    assert scene.editor.lines == ["-y", "x"]


def test_the_new_button_starts_the_blocks_over():
    scene = _scene([PUSH])
    _press(scene, scene.new_button.rect.center)
    assert scene.block_list.blocks == ()
    assert scene.editor.lines == ["", ""]


def test_the_blocks_survive_the_community_round_trip():
    manager = _manager()
    target = SimpleNamespace(music=None)
    scene = FunctionLabScene(manager, back_to=lambda: target)
    manager.switch(scene)
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("swirl") + 1).center)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=scene.community_button.rect.center))
    browser = manager.scene
    lab = browser.back_to(manager)
    assert lab.block_list.blocks == (Block("swirl"),)
    assert lab.blocks_state == SYNCED
    assert lab.editor_mode == "blocks" and lab.message == ""


def test_the_community_round_trip_of_an_empty_lab_stays_on_blocks():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=scene.community_button.rect.center))
    lab = manager.scene.back_to(manager)
    assert lab.editor_mode == "blocks"
    assert lab.message == ""


def test_the_lab_draws_both_tabs():
    scene = _scene([PUSH])
    _draw(scene)
    _press(scene, scene.block_row_rect(0).center)
    _draw(scene)                        # with the block editor floating
    _press(scene, scene.editor_tabs[0].rect.center)
    _draw(scene)


def test_the_blocks_tab_shows_the_editors_formulas(monkeypatch):
    scene = _scene([PUSH])
    texts = _texts(scene, monkeypatch)
    fx, fy = scene.editor.lines
    assert any(t.startswith("Fx = ") and fx in t for t in texts)
    assert any(t.startswith("Fy = ") and fy in t for t in texts)

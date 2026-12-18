"""The Blocks tab: the blocks list, the add menu and the selected block's editor floating on the map."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.field_blocks import BLOCK_IDS, BLOCK_OPTIONS, BLOCK_PARAMS, MAX_BLOCKS, Block, compose, describe
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, SETUP, GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")

PUSH = Block("push", params={"fx": 2})
PULL = Block("pull", params={"c": 0.5, "m": -0.25, "k": 2})
SWIRL = Block("swirl", params={"a": -6, "b": -2.5})
SWITCH = Block("switch", options={"target": "fy"}, params={"c": 3, "k": -10})


@pytest.fixture(autouse=True)
def builder_on(monkeypatch):
    monkeypatch.setattr(config, "BUILDER_TAB", True)
    monkeypatch.setattr(game_module, "run_solver_async", lambda solver, level, **kw: SimpleNamespace(
        running=True, cancel=lambda: None, error=None, result=None))


def _scene(blocks=(), level_id=12):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.level_id = level_id
    manager.session.blocks = [b.to_dict() for b in blocks]
    manager.session.fx_text, manager.session.fy_text = compose(blocks)     # as the Builder left them
    scene = GameScene(manager)
    manager.switch(scene)
    scene.set_editor_mode("blocks")
    return scene


def _press(scene, pos):
    scene._mouse_pos = pos
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1))


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="",
                                          scancode=0))


def _motion(scene, pos, held):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0),
                                          buttons=(1 if held else 0, 0, 0)))


def _add_rect(scene):
    scene._place_add_button()           # it follows the list
    return scene.add_button.rect


def _draw(scene):
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def test_the_list_comes_from_the_session():
    scene = _scene([PUSH, SWIRL])
    assert scene.block_list.blocks == (PUSH, SWIRL)
    assert scene.block_list.selected is None and scene.block_editor_rect() is None
    _draw(scene)


def test_the_add_menu_offers_the_five_blocks_and_adds_one_selected():
    scene = _scene([PUSH])
    _press(scene, _add_rect(scene).center)
    assert scene.add_menu_open
    menu = scene.add_menu_rect()
    assert menu.x >= config.PANEL_W and menu.right <= config.WINDOW_W and menu.bottom <= config.WINDOW_H
    _draw(scene)
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index("swirl")).center)
    assert not scene.add_menu_open
    assert scene.block_list.blocks == (PUSH, Block("swirl"))
    assert scene.block_list.selected == 1
    assert scene.session.blocks == [PUSH.to_dict(), Block("swirl").to_dict()]


def test_a_click_beside_the_add_menu_only_closes_it():
    scene = _scene([PUSH])
    _press(scene, _add_rect(scene).center)
    _press(scene, (config.WINDOW_W - 40, config.WINDOW_H - 40))
    assert not scene.add_menu_open and scene.block_list.blocks == (PUSH,)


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
    assert scene.block_list.blocks == (SWIRL,) and scene.block_list.selected == 0
    assert scene.session.blocks == [SWIRL.to_dict()]


@pytest.mark.parametrize("block", [PUSH, PULL, SWIRL, SWITCH, Block("ramp")], ids=lambda b: b.kind)
def test_the_selected_blocks_editor_floats_on_the_map_with_every_control(block):
    scene = _scene([block])
    _press(scene, scene.block_row_rect(0).center)
    box = scene.block_editor_rect()
    assert box.x > config.PANEL_W and box.right <= config.WINDOW_W
    assert box.y >= 0 and box.bottom <= config.WINDOW_H
    names = [row.name for row in scene.block_editor.rows]
    assert names == list(BLOCK_OPTIONS[block.kind]) + list(BLOCK_PARAMS[block.kind])
    _draw(scene)


def test_dragging_a_slider_changes_the_block_and_the_session():
    scene = _scene([PUSH, SWIRL])
    _press(scene, scene.block_row_rect(1).center)
    slider = next(row.slider for row in scene.block_editor.rows if row.name == "a")
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(right, y), button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(left, y), rel=(0, 0), buttons=(1, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(left, y), button=1))
    moved = scene.block_list.blocks[1]
    assert moved.params["a"] == slider.min and moved.params["b"] == SWIRL.params["b"]
    assert scene.session.blocks[1] == moved.to_dict()
    assert scene.block_list.selected == 1


def test_the_pause_menu_ends_a_slider_drag_and_its_lost_release():
    scene = _scene([PUSH, SWIRL])
    _press(scene, scene.block_row_rect(1).center)
    editor = scene._sync_block_editor()
    slider = next(row.slider for row in editor.rows if row.name == "a")
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(right, y), button=1))
    _motion(scene, (right - 20, y), held=True)
    assert editor._dragging is slider
    held = scene.block_list.blocks[1]
    _key(scene, pygame.K_ESCAPE)             # the pause menu takes the release ...
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(left, y), button=1))
    _key(scene, pygame.K_ESCAPE)             # ... and resume leaves no drag behind
    assert editor._dragging is None and not slider.dragging
    assert scene._drag_before is None
    _motion(scene, (left, y), held=False)
    assert scene.block_list.blocks[1] == held


def test_the_pause_menu_ends_a_box_drag_and_its_lost_release():
    scene = _scene([PUSH])
    _press(scene, _add_rect(scene).center)
    title = scene._title_rect(scene.add_menu_rect()).center
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=title, button=1))
    _motion(scene, (title[0] + 20, title[1] + 10), held=True)
    assert scene._box_drag is not None
    moved = scene.add_menu_rect().topleft
    _key(scene, pygame.K_ESCAPE)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=title, button=1))
    _key(scene, pygame.K_ESCAPE)
    assert scene._box_drag is None
    _motion(scene, (title[0] + 300, title[1] + 200), held=False)
    assert scene.add_menu_rect().topleft == moved


def test_a_motion_without_a_held_button_ends_a_slider_drag():
    scene = _scene([PUSH, SWIRL])
    _press(scene, scene.block_row_rect(1).center)
    editor = scene._sync_block_editor()
    slider = next(row.slider for row in editor.rows if row.name == "a")
    left, right, y = slider.track()
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(right, y), button=1))
    _motion(scene, (right - 10, y), held=True)
    held = scene.block_list.blocks[1]
    _motion(scene, (left, y), held=False)    # a lost release: the drag ends, nothing moves
    assert editor._dragging is None
    assert scene.block_list.blocks[1] == held


def test_a_motion_without_a_held_button_ends_a_box_drag():
    scene = _scene([PUSH])
    _press(scene, _add_rect(scene).center)
    title = scene._title_rect(scene.add_menu_rect()).center
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=title, button=1))
    _motion(scene, (title[0] + 20, title[1] + 10), held=True)
    moved = scene.add_menu_rect().topleft
    _motion(scene, (title[0] - 100, title[1] - 60), held=False)
    assert scene._box_drag is None
    _motion(scene, (title[0] + 120, title[1] + 80), held=True)
    assert scene.add_menu_rect().topleft == moved


def test_a_toggle_changes_an_option():
    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    row = next(row for row in scene.block_editor.rows if row.name == "direction")
    _press(scene, row.buttons[row.values.index("cw")].rect.center)
    assert scene.block_list.blocks[0].options["direction"] == "cw"
    assert "clockwise" in describe(scene.block_list.blocks[0])


def test_the_floating_box_close_cross_unselects():
    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    _press(scene, scene._close_rect(scene.block_editor_rect()).center)
    assert scene.block_list.selected is None


def test_the_add_menu_offers_the_labs_functions_as_blocks():
    from vector_drift.function_library import make_function

    scene = _scene()
    scene.session.function_library = [make_function("vortex", "-y", "x")]
    _press(scene, _add_rect(scene).center)
    # rows: the five blocks, the YOUR FUNCTIONS header, then the function
    _press(scene, scene.add_menu_item_rect(6).center)
    entry = scene.block_list.blocks[0]
    assert entry.name == "vortex" and entry.fx == "-y" and entry.fy == "x"
    assert scene.session.blocks == [entry.to_dict()]
    assert scene.editor.lines == ["-y", "x"]
    _draw(scene)


def test_the_add_menu_shows_a_functions_description(monkeypatch):
    from vector_drift.function_library import make_function
    from vector_drift.scenes import block_menu

    scene = _scene()
    scene.session.function_library = [
        make_function("vortex", "-y", "x", description="spins the ship around")]
    _press(scene, _add_rect(scene).center)
    seen = []
    real = block_menu.draw_text

    def spy(surface, text, *a, **k):
        seen.append(str(text))
        return real(surface, text, *a, **k)

    monkeypatch.setattr(block_menu, "draw_text", spy)
    _draw(scene)
    assert any("spins the ship around" in text for text in seen)


def test_a_function_with_a_variable_gets_its_own_slider():
    from vector_drift.function_library import make_function

    scene = _scene()
    scene.session.function_library = [make_function("scaled", "a*x", "0")]
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(6).center)
    # The block owns the variable: its box has the slider, the formula the value.
    editor = scene._sync_block_editor()
    assert [row.name for row in editor.sliders()] == ["a"]
    assert scene.editor.lines[0] == "(1)*x"


def test_a_function_made_of_blocks_shows_them_in_the_game_too():
    from vector_drift.field_blocks import Block
    from vector_drift.function_library import make_function

    push = Block("push", params={"fx": 2, "fy": 0})
    scene = _scene()
    scene.session.function_library = [
        make_function("base", "2", "0", blocks=[push.to_dict()])]
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(6).center)
    editor = scene._sync_block_editor()
    assert [entry for entry, _rect in editor._links] == [push]
    _draw(scene)


def test_dragging_a_functions_slider_writes_the_value():
    from vector_drift.builder import SYNCED
    from vector_drift.field_blocks import compose
    from vector_drift.function_library import make_function

    scene = _scene()
    scene.session.function_library = [make_function("scaled", "a*x", "0")]
    _press(scene, _add_rect(scene).center)
    _press(scene, scene.add_menu_item_rect(6).center)
    slider = scene._sync_block_editor().sliders()[0]
    left, right, y = slider.track()
    _press(scene, (right, y))
    entry = scene.block_list.blocks[0]
    assert entry.params["a"] == slider.max
    assert scene.editor.lines == list(compose(scene.block_list.blocks))
    assert scene.builder_state == SYNCED


def test_a_still_linked_entry_keeps_the_scenes_blocks():
    from vector_drift.builder import SYNCED
    from vector_drift.field_blocks import FunctionRef
    from vector_drift.function_library import make_function
    from vector_drift.scenes.game import GameScene

    scene = _scene()
    base = make_function("base", "2", "0")
    scene.session.function_library = [base]
    # The session holds an adjusted use that still carries the function's id:
    # a new scene keeps it as it is instead of refreshing it back.
    ref = FunctionRef("base", "10", "0", function_id=base.id)
    scene.session.blocks = [ref.to_dict()]
    scene.session.fx_text, scene.session.fy_text = "10", "0"
    again = GameScene(scene.manager)
    scene.manager.switch(again)
    assert again.builder_state == SYNCED
    assert again.block_list.blocks[0].fx == "10"


def test_a_nested_adjustment_survives_a_retry():
    from vector_drift.builder import SYNCED
    from vector_drift.function_library import make_function
    from vector_drift.scenes.game import GameScene

    scene = _scene()
    push = Block("push", params={"fx": 2, "fy": 0})
    scene.session.function_library = [
        make_function("base", "2", "0", blocks=[push.to_dict()])]
    scene.add_function(scene.session.function_library[0])
    editor = scene._sync_block_editor()
    _press(scene, editor._links[0][1].center)                  # into Push
    slider = editor.sliders()[0]
    _left, right, y = slider.track()
    _press(scene, (right, y))                                  # its fx
    assert scene.block_list.blocks[0].fx == "10"
    again = GameScene(scene.manager)                           # what Retry builds
    scene.manager.switch(again)
    assert again.builder_state == SYNCED
    assert again.block_list.blocks[0].fx == "10"


def test_four_rows_the_add_button_and_the_formulas_fit_the_tab():
    scene = _scene([PUSH, PULL, SWIRL, SWITCH])
    _press(scene, scene.block_row_rect(2).center)
    area = scene.builder_rect
    scene._place_add_button()
    assert scene.block_row_rect(3).bottom <= scene.add_button.rect.y
    assert scene.add_button.rect.bottom <= scene.formula_top()
    assert scene.formula_top() + 2 * config.px(20) <= area.bottom
    _draw(scene)


def test_in_flight_nothing_floats_and_the_list_takes_no_clicks():
    scene = _scene([PUSH])
    _press(scene, scene.block_row_rect(0).center)
    scene.editor.set_lines(["5", "0"])
    scene._try_launch()
    assert scene.state == FLIGHT
    assert not scene.builder_active
    assert not scene.builder_overlay_at(scene.block_editor_rect().center)
    _press(scene, scene.block_remove_rect(0).center)
    assert scene.block_list.blocks == (PUSH,)
    _draw(scene)


def test_the_map_readout_hides_under_a_floating_box():
    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    inside = scene.block_editor_rect().center
    scene._mouse_pos = inside
    assert scene._coordinate_readout_pos() is None and scene._hovered_object() is None
    scene.set_editor_mode("text")
    assert scene._coordinate_readout_pos() == inside


def test_the_text_tab_keeps_the_list_but_shows_none_of_it():
    scene = _scene([SWIRL])
    _press(scene, scene.block_row_rect(0).center)
    scene.set_editor_mode("text")
    assert scene.state == SETUP and not scene.builder_active
    _press(scene, scene.block_row_rect(0).center)       # now the editor's line
    assert scene.block_list.blocks == (SWIRL,)

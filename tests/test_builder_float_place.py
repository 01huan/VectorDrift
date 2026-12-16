"""The Blocks tab's floating boxes: placed off the flight when they open, and draggable."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.block_guides import GuideCenter, block_guides
from vector_drift.box_place import corner_positions, covers
from vector_drift.field_blocks import Block, compose
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene
from vector_drift.scenes.game_builder import EDGE, FLOAT_TITLE_H

pytestmark = pytest.mark.usefixtures("pygame_display")

SWIRL = Block("swirl", params={"a": -2, "b": 1})
PUSH = Block("push", params={"fx": 5, "fy": 0})


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    monkeypatch.setattr(game_module, "run_solver_async", lambda solver, level, **kw: SimpleNamespace(
        running=True, cancel=lambda: None, error=None, result=None))


def _manager(level_id):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.level_id = level_id
    return manager


def _scene(blocks=(), level_id=2, manager=None):
    manager = manager or _manager(level_id)
    manager.session.blocks = [b.to_dict() for b in blocks]
    manager.session.fx_text, manager.session.fy_text = compose(blocks)
    scene = GameScene(manager)
    manager.switch(scene)
    scene.set_editor_mode("blocks")
    scene.update(1 / 60)                    # the preview of the formulas, as the first frame has
    return scene


def _frame(scene):
    scene.update(1 / 60)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def _mouse(scene, kind, pos, button=1):
    scene._mouse_pos = pos
    if kind == pygame.MOUSEMOTION:
        event = pygame.event.Event(kind, pos=pos, rel=(0, 0), buttons=(1, 0, 0))
    else:
        event = pygame.event.Event(kind, pos=pos, button=button)
    scene.handle_event(event)


def _circles(scene):
    cam, level = scene.camera, scene.level
    ship = (*cam.to_screen(*scene.launch_pos), cam.length(1.0))
    target = (*cam.to_screen(*level.target_center), cam.length(level.target_radius + 0.5))
    return [ship, target]


def _box(scene):
    return scene.add_menu_rect() if scene.add_menu_open else scene.block_editor_rect()


def _title(box):
    return (box.x + 40, box.y + config.px(FLOAT_TITLE_H) // 2)


def _corners(scene, box):
    return corner_positions(tuple(config.PLOT_RECT), box.size, config.px(EDGE))


# --- placed off the flight when it opens -------------------------------------------------------

@pytest.mark.parametrize("level_id", [1, 2, 4, 8])
def test_the_block_editor_never_covers_the_ship_or_the_target(level_id):
    scene = _scene([PUSH, SWIRL], level_id=level_id)
    assert tuple(scene.launch_pos) == (-7.0, 0.0)
    scene.select_block(1)
    box = scene.block_editor_rect()
    assert covers(tuple(box), circles=_circles(scene))[0] is False
    assert box.topleft in _corners(scene, box)


def test_the_add_menu_never_covers_the_ship_either():
    scene = _scene([PUSH])
    scene._open_add_menu()
    box = scene.add_menu_rect()
    assert covers(tuple(box), circles=_circles(scene))[0] is False
    assert box.topleft in _corners(scene, box)


def test_the_box_keeps_off_the_preview_and_a_swirls_center():
    scene = _scene([SWIRL])
    scene.select_block(0)
    box = scene.block_editor_rect()
    cam = scene.camera
    path = [cam.to_screen(*p) for p in scene.preview.points]
    center = [cam.to_screen(*g.point) for g in block_guides(SWIRL) if isinstance(g, GuideCenter)]
    assert path and center
    assert covers(tuple(box), _circles(scene), path + center) == (False, 0)


def test_a_swirl_centered_in_the_top_right_corner_sends_the_box_elsewhere():
    scene = _scene([PUSH, Block("swirl", params={"a": 7, "b": 5})])
    scene.select_block(0)
    first = scene.block_editor_rect().topleft
    scene.select_block(1)
    box = scene.block_editor_rect()
    cam = scene.camera
    center = cam.to_screen(7, 5)
    top_right = _corners(scene, box)[0]
    assert pygame.Rect(top_right, box.size).collidepoint(center)    # the corner it would take
    assert not box.collidepoint(center) and box.topleft != top_right
    assert first == top_right


# --- it stays put while open -------------------------------------------------------------------

def test_dragging_a_slider_never_moves_the_box():
    scene = _scene([SWIRL])
    scene.select_block(0)
    _frame(scene)
    before = scene.block_editor_rect().copy()
    left, right, y = scene._sync_block_editor().sliders()[0].track()
    _mouse(scene, pygame.MOUSEBUTTONDOWN, (left + 2, y))
    for x in range(left + 2, right, 15):
        _mouse(scene, pygame.MOUSEMOTION, (x, y))
        _frame(scene)                       # the preview follows the new field
        assert scene.block_editor_rect() == before
    _mouse(scene, pygame.MOUSEBUTTONUP, (right - 1, y))
    _frame(scene)
    assert scene.block_list.blocks[0] != SWIRL       # the slider did move the block
    assert scene.block_editor_rect() == before


def test_removing_another_block_keeps_the_box_where_it_is():
    scene = _scene([PUSH, SWIRL])
    scene.select_block(1)
    before = scene.block_editor_rect().topleft
    scene.remove_block(0)
    assert scene.block_list.selected == 0 and scene.block_editor_rect().topleft == before


# --- dragging by the title bar -----------------------------------------------------------------

def _drag(scene, start, end):
    _mouse(scene, pygame.MOUSEMOTION, start)
    _mouse(scene, pygame.MOUSEBUTTONDOWN, start)
    _mouse(scene, pygame.MOUSEMOTION, ((start[0] + end[0]) // 2, (start[1] + end[1]) // 2))
    _mouse(scene, pygame.MOUSEMOTION, end)
    _mouse(scene, pygame.MOUSEBUTTONUP, end)


def test_the_title_bar_drags_the_box_and_the_sliders_follow():
    scene = _scene([SWIRL])
    scene.select_block(0)
    box = scene.block_editor_rect().copy()
    start = _title(box)
    _drag(scene, start, (start[0] - 200, start[1] + 150))
    moved = scene.block_editor_rect()
    assert moved.topleft == (box.x - 200, box.y + 150)
    left, _right, y = scene._sync_block_editor().sliders()[0].track()
    assert moved.collidepoint(left, y)
    assert scene.builder_overlay_at(moved.center)   # the readouts still hide over it


def test_the_box_stays_whole_inside_the_window():
    scene = _scene([SWIRL])
    scene.select_block(0)
    _drag(scene, _title(scene.block_editor_rect()), (-500, -500))
    assert scene.block_editor_rect().topleft == (0, 0)
    _drag(scene, _title(scene.block_editor_rect()), (5000, 5000))
    box = scene.block_editor_rect()
    assert box.right == config.WINDOW_W and box.bottom == config.WINDOW_H


def test_a_drag_never_presses_anything_in_the_box():
    scene = _scene([SWIRL])
    scene.select_block(0)
    lines = list(scene.editor.lines)
    box = scene.block_editor_rect()
    editor = scene._sync_block_editor()
    left, right, y = editor.sliders()[0].track()
    close = scene._close_rect(box).center
    # grab the title, sweep over a slider and the close cross, let go on the cross
    _mouse(scene, pygame.MOUSEBUTTONDOWN, _title(box))
    _mouse(scene, pygame.MOUSEMOTION, (right, y))
    _mouse(scene, pygame.MOUSEMOTION, close)
    _mouse(scene, pygame.MOUSEBUTTONUP, close)
    assert scene.block_list.selected == 0 and scene.block_list.blocks == (SWIRL,)
    assert scene.editor.lines == lines


def test_after_a_drag_every_box_opens_there():
    scene = _scene([PUSH, SWIRL])
    scene.select_block(1)
    _drag(scene, _title(scene.block_editor_rect()), (700, 300))
    spot = scene.block_editor_rect().topleft
    scene.select_block(None)
    scene.select_block(0)
    assert scene.block_editor_rect().topleft == spot
    scene.select_block(None)
    scene._open_add_menu()
    menu = scene.add_menu_rect()
    assert menu.x == spot[0] and menu.bottom <= config.WINDOW_H
    assert menu.y == min(spot[1], config.WINDOW_H - menu.h)


def test_the_add_menu_drags_too_and_a_click_on_its_title_keeps_it_open():
    scene = _scene([PUSH])
    scene._open_add_menu()
    box = scene.add_menu_rect().copy()
    _drag(scene, _title(box), (_title(box)[0] - 100, _title(box)[1] + 40))
    assert scene.add_menu_open
    assert scene.add_menu_rect().topleft == (box.x - 100, box.y + 40)
    assert scene.block_list.blocks == (PUSH,)


def test_a_new_level_places_the_box_again():
    manager = _manager(2)
    scene = _scene([SWIRL], manager=manager)
    scene.select_block(0)
    auto = scene.block_editor_rect().topleft
    _drag(scene, _title(scene.block_editor_rect()), (700, 300))
    assert scene.block_editor_rect().topleft != auto
    again = _scene([SWIRL], manager=manager)
    again.select_block(0)
    assert again.block_editor_rect().topleft == auto


# --- drawn over the coin count it may cover, under every dialog ---------------------------------

def _order(scene, monkeypatch):
    order = []
    for name in ("_draw_builder_overlays", "_draw_coins"):
        real = getattr(scene, name)
        monkeypatch.setattr(scene, name, lambda surface, real=real, name=name:
                            order.append(name) or real(surface))
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    return order


def test_an_open_box_is_drawn_over_the_coin_count(monkeypatch):
    scene = _scene([SWIRL])
    scene.select_block(0)
    assert scene.block_editor_rect().topleft == _corners(scene, scene.block_editor_rect())[0]
    assert _order(scene, monkeypatch) == ["_draw_coins", "_draw_builder_overlays"]


def test_under_a_dialog_the_box_stays_below_it_and_the_coins(monkeypatch):
    scene = _scene([SWIRL])
    scene.select_block(0)
    scene._ask_replace()
    assert _order(scene, monkeypatch) == ["_draw_builder_overlays", "_draw_coins"]

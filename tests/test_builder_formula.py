"""The Blocks tab writes compose(blocks) into the editor: undo steps, slider drags, the preview."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.field_blocks import BLOCK_IDS, Block, compose
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")

PUSH = Block("push", params={"fx": 5, "fy": 0})
SWIRL = Block("swirl", params={"a": -6})


@pytest.fixture(autouse=True)
def builder_on(monkeypatch):
    monkeypatch.setattr(config, "BUILDER_TAB", True)
    monkeypatch.setattr(game_module, "run_solver_async", lambda solver, level, **kw: SimpleNamespace(
        running=True, cancel=lambda: None, error=None, result=None))


def _scene(level_id=1):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.level_id = level_id
    scene = GameScene(manager)
    manager.switch(scene)
    scene.set_editor_mode("blocks")
    return scene


def _event(kind, pos, **extra):
    return pygame.event.Event(kind, pos=pos, **extra)


def _undo(scene, line):
    scene.set_editor_mode("text")
    scene.editor.line = line
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z, mod=pygame.KMOD_CTRL,
                                          unicode="\x1a", scancode=0))
    scene.set_editor_mode("blocks")


def _undo_steps(scene):
    return [len(h.undo) for h in scene.editor.history]


def test_adding_a_block_writes_its_formulas_into_the_editor():
    scene = _scene()
    assert scene.add_block("push")
    assert scene.editor.lines == list(compose([Block("push")]))
    assert (scene.session.fx_text, scene.session.fy_text) == compose([Block("push")])


def test_every_change_writes_compose_of_the_list():
    scene = _scene()
    scene.add_block("push")
    scene.add_block("swirl")
    assert scene.editor.lines == list(compose(scene.block_list.blocks))
    scene.remove_block(0)
    assert scene.editor.lines == list(compose([Block("swirl")]))


def test_removing_the_last_block_writes_zero_and_zero():
    scene = _scene()
    scene.add_block("push")
    scene.remove_block(0)
    assert scene.editor.lines == ["0", "0"]


def test_a_change_is_one_undo_step_the_text_tab_takes_back():
    scene = _scene()
    scene.editor.set_lines(["", ""], record=False)
    steps = _undo_steps(scene)
    scene.add_block("push")
    fx, fy = compose([Block("push")])
    assert scene.editor.lines == [fx, fy]
    assert _undo_steps(scene) == [steps[0] + (fx != ""), steps[1] + (fy != "")]
    _undo(scene, 0)
    assert scene.editor.lines[0] == ""


def test_a_slider_drag_follows_the_mouse_and_is_one_undo_step_when_let_go():
    scene = _scene()
    scene.add_block("push")                         # selected: its editor floats on the map
    before = list(scene.editor.lines)
    steps = _undo_steps(scene)
    slider = next(row.slider for row in scene._sync_block_editor().rows if row.name == "fx")
    left, right, y = slider.track()
    scene.handle_event(_event(pygame.MOUSEBUTTONDOWN, (left, y), button=1))
    seen = {tuple(scene.editor.lines)}
    for k in range(1, 11):
        x = left + (right - left) * k // 10
        scene.handle_event(_event(pygame.MOUSEMOTION, (x, y), rel=(0, 0), buttons=(1, 0, 0)))
        seen.add(tuple(scene.editor.lines))
        assert scene.editor.lines == list(compose(scene.block_list.blocks))
    assert len(seen) > 3                            # the formula followed the drag ...
    assert _undo_steps(scene) == steps              # ... with nothing recorded yet
    scene.handle_event(_event(pygame.MOUSEBUTTONUP, (right, y), button=1))
    assert _undo_steps(scene) == [steps[0] + 1, steps[1]]     # Fx moved: one step on its line
    assert scene.editor.lines[0] == "10"
    _undo(scene, 0)
    assert scene.editor.lines == before             # one Ctrl+Z takes the whole drag back


def test_arrow_keys_and_toggles_record_a_step_each():
    scene = _scene()
    scene.add_block("swirl")
    steps = _undo_steps(scene)
    row = next(row for row in scene._sync_block_editor().rows if row.name == "direction")
    scene.handle_event(_event(pygame.MOUSEBUTTONDOWN, row.buttons[1].rect.center, button=1))
    assert scene.editor.lines == list(compose([Block("swirl", options={"direction": "cw"})]))
    assert _undo_steps(scene) == [steps[0] + 1, steps[1] + 1]
    slider = next(row.slider for row in scene._sync_block_editor().rows if row.name == "a")
    left, right, y = slider.track()
    scene.handle_event(_event(pygame.MOUSEBUTTONDOWN, (slider.knob_x(), y), button=1))
    scene.handle_event(_event(pygame.MOUSEBUTTONUP, (slider.knob_x(), y), button=1))
    steps = _undo_steps(scene)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0, unicode="",
                                          scancode=0))
    assert sum(_undo_steps(scene)) == sum(steps) + 1


def test_the_preview_follows_the_blocks_formulas():
    scene = _scene()
    scene.add_block("push")
    scene.update(1 / 30)
    first = scene.preview
    assert first is not None
    scene.block_list.select(0)
    scene._block_edited(Block("push", params={"fx": 2, "fy": 3}))
    scene.update(1 / 30)
    assert scene.preview is not None and scene.preview is not first
    assert scene._preview_key[0] == compose([Block("push", params={"fx": 2, "fy": 3})])


def test_the_written_formulas_launch_like_typed_ones():
    scene = _scene()
    scene.add_block("push")
    scene._block_edited(Block("push", params={"fx": 5, "fy": 0}))
    assert scene.valid
    scene._try_launch()
    from vector_drift.scenes.game import FLIGHT
    assert scene.state == FLIGHT


@pytest.mark.parametrize("kind", BLOCK_IDS)
def test_every_blocks_default_formula_has_no_problems(kind):
    scene = _scene()
    scene.add_block(kind)
    assert scene.editor.errors == [None, None]

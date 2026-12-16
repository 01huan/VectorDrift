"""Block guides on the level map from the Blocks tab: the selected block bright, the others faint."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.field_blocks import Block, compose
from vector_drift.scenes import block_guides_draw
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.block_guides_draw import FAINT_ALPHA
from vector_drift.scenes.game import GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")

PUSH = Block("push", params={"fx": 2})
SWIRL = Block("swirl", params={"a": -6, "b": -2.5})
SWITCH = Block("switch", options={"target": "fy"}, params={"c": 3, "k": -10})


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    monkeypatch.setattr(game_module, "run_solver_async", lambda solver, level, **kw: SimpleNamespace(
        running=True, cancel=lambda: None, error=None, result=None))


@pytest.fixture
def drawn(monkeypatch):
    """Every GuideLayer.draw: (blocks, alpha)."""
    calls = []
    real = block_guides_draw.GuideLayer.draw

    def spy(self, surface, blocks, vp, alpha=255):
        calls.append((tuple(blocks), alpha))
        return real(self, surface, blocks, vp, alpha)
    monkeypatch.setattr(block_guides_draw.GuideLayer, "draw", spy)
    return calls


def _scene(blocks, level_id=12):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.level_id = level_id
    manager.session.blocks = [b.to_dict() for b in blocks]
    manager.session.fx_text, manager.session.fy_text = compose(blocks)
    scene = GameScene(manager)
    manager.switch(scene)
    scene.set_editor_mode("blocks")
    return scene


def _draw(scene, drawn):
    drawn.clear()
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    return list(drawn)


def test_the_selected_block_is_bright_and_the_others_faint(drawn):
    scene = _scene([PUSH, SWIRL, SWITCH])
    scene.select_block(1)
    assert _draw(scene, drawn) == [((PUSH, SWITCH), FAINT_ALPHA), ((SWIRL,), 255)]
    assert FAINT_ALPHA < 255


def test_with_nothing_selected_every_block_is_drawn_alike(drawn):
    scene = _scene([PUSH, SWIRL])
    assert _draw(scene, drawn) == [((PUSH, SWIRL), 255)]


def test_one_block_selected_alone(drawn):
    scene = _scene([SWIRL])
    scene.select_block(0)
    assert _draw(scene, drawn) == [((SWIRL,), 255)]


def test_the_guides_follow_a_change(drawn):
    scene = _scene([SWIRL])
    scene.select_block(0)
    moved = Block("swirl", params={"a": 3})
    scene._block_edited(moved)
    assert _draw(scene, drawn) == [((moved,), 255)]


def test_the_text_tab_draws_no_guides(drawn):
    scene = _scene([SWIRL])
    scene.set_editor_mode("text")
    assert _draw(scene, drawn) == []


def test_no_guides_in_flight(drawn):
    scene = _scene([PUSH])
    scene._try_launch()
    assert scene.state == "flight"
    assert _draw(scene, drawn) == []


def test_no_guides_once_the_formula_was_edited_by_hand(drawn):
    scene = _scene([SWIRL])
    scene.editor.set_lines(["y", "x"])
    assert _draw(scene, drawn) == []


def test_no_guides_without_blocks(drawn):
    scene = _scene([])
    assert _draw(scene, drawn) == []


def test_the_lesson_pages_still_draw_their_blocks(drawn):
    from vector_drift.scenes.tutorial_menu import open_blocks_lesson
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    lesson = open_blocks_lesson(manager, 2)
    manager.switch(lesson)
    drawn.clear()
    lesson.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert drawn and all(alpha == 255 for _blocks, alpha in drawn)
    assert drawn[0][0] == lesson.page.blocks

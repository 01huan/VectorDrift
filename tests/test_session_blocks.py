"""Session.blocks: the Builder's blocks live next to the formulas and share their life.

Whatever empties or sets session.fx_text / fy_text handles session.blocks
too: a fresh start empties both, the tutorial borrows and gives back both,
and formulas filled in from elsewhere (the Lab, a Hint answer, the AI
Solver, the daily answer) empty the blocks. Typing in the editor leaves
them alone: whether they still match is a comparison (see the Builder).
"""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.field_blocks import Block
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager, Session
from vector_drift.scenes.game import GameScene
from vector_drift.scenes.tutorial_play import BORROWED, borrow_session, give_back_session

pytestmark = pytest.mark.usefixtures("pygame_display")

PUSH = Block("push", params={"fx": 5, "fy": 0}).to_dict()


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    monkeypatch.setattr(game_module, "run_solver_async", lambda solver, level, **kw: SimpleNamespace(
        running=True, cancel=lambda: None, error=None, result=None))


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager


def _scene(level_id=1):
    manager = _manager()
    manager.session.level_id = level_id
    manager.session.blocks = [PUSH]
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def test_a_new_session_has_no_blocks_of_its_own():
    one, two = Session(), Session()
    assert one.blocks == [] and two.blocks == []
    one.blocks.append(PUSH)
    assert two.blocks == []


@pytest.mark.parametrize("imported", [False, True])
def test_starting_a_level_from_a_menu_empties_the_blocks(monkeypatch, imported):
    from vector_drift.scenes import levels
    monkeypatch.setattr(game_module, "GameScene", lambda manager: SimpleNamespace(music=None))
    manager = _manager()
    session = manager.session
    session.blocks = [PUSH]
    if imported:
        monkeypatch.setattr(Session, "imported_function", property(
            lambda self: SimpleNamespace(fx="2", fy="0")))
    levels.start_level(manager, 1)
    assert session.blocks == []
    assert (session.fx_text, session.fy_text) == (("2", "0") if imported else ("", ""))


def test_play_again_empties_the_blocks_with_the_formulas(monkeypatch):
    from vector_drift.scenes import win
    manager = _manager()
    session = manager.session
    session.level_id = 1
    session.stats = {"time": 3.0}
    scene = win.WinScene(manager)
    manager.switch(scene)
    session.fx_text, session.blocks = "5", [PUSH]
    monkeypatch.setattr(game_module, "GameScene", lambda m: SimpleNamespace(music=None))
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="\r"))
    assert session.fx_text == "" and session.blocks == []


def test_the_tutorial_borrows_the_blocks_and_gives_them_back():
    assert "blocks" in BORROWED
    session = Session()
    session.blocks = [PUSH]
    saved = borrow_session(session)
    session.blocks = []
    give_back_session(session, saved)
    assert session.blocks == [PUSH]


def test_a_tutorial_screen_starts_with_no_blocks_and_leaves_the_players():
    from vector_drift.scenes.tutorial_basics import BasicsScene
    manager = _manager()
    manager.session.blocks = [PUSH]
    scene = BasicsScene(manager, 0)
    manager.switch(scene)
    assert manager.session.blocks == []
    give_back_session(manager.session, scene.restore)
    assert manager.session.blocks == [PUSH]


def test_retry_keeps_the_blocks():
    scene = _scene()
    assert scene.session.blocks == [PUSH]


def test_typing_keeps_the_blocks():
    scene = _scene()
    scene.editor.set_lines(["7", "0"])
    assert scene.session.blocks == [PUSH]


def test_a_hint_answer_applied_on_the_text_tab_empties_the_blocks():
    scene = _scene(1)
    answer = scene.hint.answers[0]
    scene._load_formulas(answer.fx, answer.fy)
    assert scene.session.blocks == []
    assert (scene.session.fx_text, scene.session.fy_text) == (answer.fx, answer.fy)


def test_every_fill_from_elsewhere_goes_through_load_formulas(monkeypatch):
    """Lab, Hint (Text tab), AI Solver and the daily answer all fill the editor the same way."""
    import inspect
    from vector_drift.scenes import game_builder, game_functions, game_ui
    sources = inspect.getsource(game_ui) + inspect.getsource(game_functions)
    assert "editor.set_lines(" not in sources
    sources += inspect.getsource(game_builder.GameBuilderMixin._apply_hint_answer)
    assert sources.count("_load_formulas(") >= 4


def test_the_lab_picker_empties_the_blocks(monkeypatch):
    from vector_drift.account import integration
    from vector_drift.scenes import game_functions
    monkeypatch.setattr(integration, "save_progress", lambda *a, **k: None)
    scene = _scene()
    game_functions.load(scene, SimpleNamespace(fx="1", fy="2", id="f1"))
    assert scene.session.blocks == [] and scene.editor.lines == ["1", "2"]


def test_the_ai_solver_apply_empties_the_blocks():
    from vector_drift.level_presets import RANDOM_LEVEL_ID
    scene = _scene(RANDOM_LEVEL_ID)
    scene.ai_result = SimpleNamespace(best=SimpleNamespace(fx_text="x", fy_text="y"))
    scene._apply_ai_suggestion()
    assert scene.session.blocks == [] and scene.editor.lines == ["x", "y"]

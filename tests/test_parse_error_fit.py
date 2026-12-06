"""Parse errors fit one PROBLEMS row of the game's formula editor."""

from types import SimpleNamespace

import pytest

from vector_drift.config import px
from vector_drift.data import get_level
from vector_drift.expr_lexer import SCIENTIFIC_NOTATION_ERROR
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene
from vector_drift.ui_fonts import get_font, _needs_cjk_font

pytestmark = pytest.mark.usefixtures("pygame_display")

SMALLEST_SIZE = 9        # the PROBLEMS row shrinks a message down to this size


def _room():
    """Width left for the message in the game editor's first PROBLEMS row."""
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    scene = GameScene(manager, get_level(1))
    manager.switch(scene)
    editor = scene.editor
    row = editor.problem_rect(0)
    label = editor.small_mono.render("Ln 1  ", True, (0, 0, 0))
    return row.right - px(8) - (row.x + px(28) + label.get_width())


def _width(text):
    return get_font(SMALLEST_SIZE, cjk=_needs_cjk_font(text)).size(text)[0]


def test_the_scientific_notation_error_fits_the_game_editor():
    assert _width(SCIENTIFIC_NOTATION_ERROR) <= _room()

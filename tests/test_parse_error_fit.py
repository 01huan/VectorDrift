"""Every formula error fits one PROBLEMS row of the game's editor."""

from types import SimpleNamespace

import pytest

from vector_drift import i18n
from vector_drift.config import px
from vector_drift.data import get_level
from vector_drift.expr_registry import FUNCTIONS
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene
from vector_drift.ui_fonts import _needs_cjk_font, get_font

pytestmark = pytest.mark.usefixtures("pygame_display")

SMALLEST_SIZE = 9        # the PROBLEMS row shrinks a message down to this size
LONGEST = max(FUNCTIONS, key=len)

# Parse errors whose text does not depend on what the player typed (a
# function name is the longest one the game knows).
MESSAGES = [
    "Enter only the expression, without '='",
    "Expression ends unexpectedly",
    "Expression is nested too deeply",
    "Expression too long",
    "Invalid number (two decimal points)",
    "Invalid number",
    "Number too large",
    "Use ^ for powers, e.g. x^2",
    "At most 3 parameters",
    "Expected ')'",
    f"Function '{LONGEST}' requires at least one argument",
    f"Invalid number of arguments for '{LONGEST}'",
    f"Use brackets: {LONGEST}(x)",
    "Use brackets: log10^-1(x)",
    f"Write {LONGEST}(x)^(...)",
    f"No inverse for '{LONGEST}'",
    "Inverse: write arccos(x)",
    "Write 10pi or pi^10",
    "Number too large at launch point",
    "Undefined at launch point (-12.50, -7.25)",
    "Fy is empty - type a formula",
]


@pytest.fixture(scope="module")
def room():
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


@pytest.mark.parametrize("language", ["en", "zh-TW", "ja", "ko"])
@pytest.mark.parametrize("message", MESSAGES)
def test_the_error_fits_the_game_editor(monkeypatch, tmp_path, room, language, message):
    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: language)
    monkeypatch.setattr(i18n, "_preferences", prefs)

    text = i18n.translate(message)
    width = get_font(SMALLEST_SIZE, cjk=_needs_cjk_font(text)).size(text)[0]
    assert width <= room, text

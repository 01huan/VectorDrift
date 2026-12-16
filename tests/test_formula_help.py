"""The in-level formula reference: the pause row, its content, closing and drawing."""

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.formula_help import FormulaHelp, function_signatures
from vector_drift.scenes.pause_menu import PauseMenu

pytestmark = pytest.mark.usefixtures("pygame_display")


def test_the_pause_menu_has_a_formula_help_row():
    actions = [action for _button, action in PauseMenu().buttons()]
    assert "help" in actions


def test_it_lists_the_functions_players_forget():
    from vector_drift.expr_registry import FUNCTIONS, name_doc
    signatures = function_signatures()
    for name in ("sqrt(x)", "abs(x)", "min(a, b)"):
        assert name in signatures
    assert signatures.count("(") == len(FUNCTIONS)      # every function, once
    for constant in ("pi", "e"):                         # constants are not functions
        assert f", {constant}," not in f", {signatures},"
        assert not signatures.startswith(f"{constant},")


def test_esc_and_the_close_button_put_it_away():
    help_panel = FormulaHelp()
    assert help_panel.handle_event(pygame.event.Event(
        pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0)) == "close"
    pos = help_panel.close_button.rect.center
    assert help_panel.handle_event(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, button=1, pos=pos)) == "close"


@pytest.mark.parametrize("language", ["en", "zh-TW", "ja", "ko"])
def test_it_draws_in_every_language(language, monkeypatch, tmp_path):
    from vector_drift import i18n
    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: language)
    monkeypatch.setattr(i18n, "_preferences", prefs)
    help_panel = FormulaHelp()
    help_panel.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert help_panel.content_bottom <= help_panel.close_button.rect.top

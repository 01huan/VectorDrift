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


# --- the Blocks section -----------------------------------------------------------------------
BLOCK_IDS = ("push", "pull", "swirl", "ramp", "switch")
LANGUAGES = ["en", "zh-TW", "ja", "ko"]


def _language(language, monkeypatch, tmp_path):
    from vector_drift import i18n
    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: language)
    monkeypatch.setattr(i18n, "_preferences", prefs)


def _mouse_down(panel, pos):
    return panel.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))


def test_the_card_is_670_high_on_the_720_window():
    panel = FormulaHelp()
    assert panel.card.h == 670 and panel.card.y == 25


def test_it_lists_the_five_blocks_with_their_templates():
    from vector_drift.field_blocks import BLOCK_TEMPLATES, block_spec
    rows = FormulaHelp().block_rows()
    assert [row.block_id for row in rows] == list(BLOCK_IDS)
    for row in rows:
        assert row.name == block_spec(row.block_id).name
        assert row.template == "    ".join(BLOCK_TEMPLATES[row.block_id])
        assert row.rect.h == 30
    assert [b.rect.y - a.rect.bottom for a, b in zip(rows, rows[1:])] == [4] * 4


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_block_rows_fit_in_every_language(language, monkeypatch, tmp_path):
    _language(language, monkeypatch, tmp_path)
    panel = FormulaHelp()
    rows = panel.block_rows()
    width = panel.card.w - 2 * 28
    for row in rows:
        assert row.rect.w == width and row.rect.x == panel.card.x + 28
        assert row.name_rect.right <= row.template_rect.left, (language, row.block_id)
        assert row.rect.contains(row.template_rect), (language, row.block_id)
        assert row.template_rect.right <= row.arrow_rect.left, (language, row.block_id)
        assert row.rect.contains(row.name_rect) and row.rect.contains(row.arrow_rect)
    # Every template starts in the same column, after the widest name.
    assert len({row.template_rect.left for row in rows}) == 1
    panel.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert panel.content_bottom == rows[-1].rect.bottom
    assert panel.content_bottom <= panel.close_button.rect.top


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_a_click_on_a_row_asks_for_its_lesson_page(block_id):
    panel = FormulaHelp()
    row = next(row for row in panel.block_rows() if row.block_id == block_id)
    assert _mouse_down(panel, row.rect.center) == ("lesson", block_id)
    assert _mouse_down(panel, (row.rect.right - 2, row.rect.bottom - 1)) == ("lesson", block_id)


def test_a_click_between_rows_does_nothing():
    panel = FormulaHelp()
    first, second = panel.block_rows()[:2]
    assert _mouse_down(panel, (first.rect.centerx, first.rect.bottom + 1)) is None
    assert _mouse_down(panel, (panel.card.centerx, panel.card.y + 5)) is None


def test_a_row_lights_up_under_the_mouse(monkeypatch):
    panel = FormulaHelp()
    row = panel.block_rows()[2]
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    panel.draw(surface)
    plain = surface.get_at((row.rect.x + 3, row.rect.centery))
    panel.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=row.rect.center, rel=(0, 0),
                                          buttons=(0, 0, 0)))
    panel.draw(surface)
    assert surface.get_at((row.rect.x + 3, row.rect.centery)) != plain
    assert panel.hovered == "swirl"


def test_a_swirl_row_click_in_the_level_opens_the_swirl_page_and_esc_comes_back():
    from types import SimpleNamespace
    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import GameScene
    sounds = []
    audio = SimpleNamespace(play=lambda *a, **k: sounds.append(a[0] if a else None),
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 1
    scene = GameScene(manager)
    manager.switch(scene)

    def key(code):
        scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=code, mod=0, unicode="",
                                              scancode=0))

    def click(pos):
        for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            scene.handle_event(pygame.event.Event(kind, button=1, pos=pos))

    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    key(pygame.K_ESCAPE)                                         # pause
    help_row = next(b for b, action in scene.pause_menu.buttons() if action == "help")
    click(help_row.rect.center)
    assert scene.pause_help is not None
    scene.draw(surface)
    swirl = next(row for row in scene.pause_help.block_rows() if row.block_id == "swirl")
    sounds.clear()
    click(swirl.rect.center)
    assert sounds[:1] == ["click"]
    assert scene.pause_lesson is not None and scene.pause_lesson.page.spec.id == "swirl"
    scene.update(1 / 60)
    scene.draw(surface)
    key(pygame.K_ESCAPE)                                         # out of the lesson
    assert scene.pause_lesson is None and scene.pause_help is not None
    scene.draw(surface)
    key(pygame.K_ESCAPE)                                         # out of the help
    assert scene.pause_help is None and scene.pause_menu is not None

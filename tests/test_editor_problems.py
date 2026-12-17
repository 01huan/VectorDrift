"""The editor's PROBLEMS rows: real errors plus empty required lines."""

import pygame
import pytest

from vector_drift.ui import CodeEditor

pytestmark = pytest.mark.usefixtures("pygame_display")


def _problem_texts(ed, monkeypatch):
    """Every string the editor's PROBLEMS panel draws in one draw."""
    from vector_drift import ui_editor_draw
    seen = []
    real = ui_editor_draw.draw_text
    monkeypatch.setattr(ui_editor_draw, "draw_text",
                        lambda s, text, *a, **k: seen.append(text) or real(s, text, *a, **k))
    ed.draw(pygame.Surface((400, 400)))
    return seen


def test_an_ordinary_editor_does_not_call_empty_lines_problems(monkeypatch):
    """Outside the tutorial an empty line is legal (it means 0): no warning."""
    ed = CodeEditor((0, 0), 280)
    assert ed.require_lines is False
    texts = _problem_texts(ed, monkeypatch)
    assert "No problems" in texts
    assert not any("is empty" in t for t in texts)


def test_require_lines_lists_the_empty_lines(monkeypatch):
    ed = CodeEditor((0, 0), 280)
    ed.require_lines = True
    texts = _problem_texts(ed, monkeypatch)
    assert "Fx is empty - type a formula" in texts
    assert "Fy is empty - type a formula" in texts


def test_a_real_error_and_an_empty_line_are_each_listed_once(monkeypatch):
    ed = CodeEditor((0, 0), 280)
    ed.require_lines = True
    ed.set_errors([None, ("Unexpected character ')'", 3)])
    texts = _problem_texts(ed, monkeypatch)
    assert texts.count("Fx is empty - type a formula") == 1
    assert texts.count("Unexpected character ')'") == 1


def test_clicking_a_row_jumps_to_the_line_it_shows():
    """The rows are shared with the painter: row 0 may be the empty line."""
    ed = CodeEditor((0, 0), 280)
    ed.set_lines(["", "1234"])
    ed.require_lines = True
    ed.set_errors([None, ("Unexpected character ')'", 3)])
    ed.line, ed.col = 1, 0

    def click(k):
        pos = ed.problem_rect(k).center
        ed.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))

    click(0)
    assert (ed.line, ed.col) == (0, 0)        # the empty Fx row, not the Fy error
    click(1)
    assert (ed.line, ed.col) == (1, 3)


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_the_problem_line_label_uses_a_cjk_aware_font(language, monkeypatch, tmp_path):
    """The label is translated ("第 1 行"), so it cannot use the plain mono face."""
    from vector_drift import i18n, ui_editor_draw
    monkeypatch.setattr(i18n, "_preferences",
                        i18n.LanguagePreferences(tmp_path / "settings.json",
                                                 system_locale=lambda: language))
    seen = []
    real = ui_editor_draw.get_font
    monkeypatch.setattr(ui_editor_draw, "get_font",
                        lambda size, kind="ui", **kw: seen.append((size, kind, kw.get("cjk")))
                        or real(size, kind, **kw))
    ed = CodeEditor((0, 0), 280)
    ed.require_lines = True
    ed.draw(pygame.Surface((400, 400)))
    assert (13, "mono", True) in seen

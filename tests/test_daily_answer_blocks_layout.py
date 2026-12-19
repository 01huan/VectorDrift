"""The daily Answer dialog lists the answer's blocks under the formula."""

import pygame
import pytest

from vector_drift import config, i18n, ui_fonts
from vector_drift.field_blocks import Block, describe_entry
from vector_drift.scenes import daily_answer_popup as module
from vector_drift.scenes.daily_answer_popup import BLOCKS_HEADING, CARD_H, DailyAnswerPopup

pytestmark = pytest.mark.usefixtures("pygame_display")

# The longest lines describe() writes for daily blocks, most of them with a strength.
LONG_BLOCKS = (
    Block("push", params={"fx": -0.5, "fy": -2.5}),
    Block("swirl", options={"direction": "cw"}, params={"a": 0, "b": 0, "sx": 3, "sy": 0.5}),
    Block("ramp", options={"target": "fy", "var": "x"}, params={"c": 0, "k": -3}),
)
FX, FY = "0.5x - 3", "-0.5y + 2"


@pytest.fixture(params=[1.0, 1.5, 2.0], ids=lambda s: f"scale{s}")
def scale(request, monkeypatch):
    monkeypatch.setattr(config, "UI_SCALE", request.param)
    monkeypatch.setattr(config, "WINDOW_W", config.px(config.BASE_W))
    monkeypatch.setattr(config, "WINDOW_H", config.px(config.BASE_H))
    # The cache lives in ui_fonts (ui only re-exports it): fonts are sized for one scale.
    monkeypatch.setattr(ui_fonts, "_font_cache", {})
    return request.param


@pytest.fixture(params=["en", "zh-TW", "ja", "ko"])
def language(request, monkeypatch, tmp_path):
    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: "en_US")
    monkeypatch.setattr(i18n, "_preferences", prefs)
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language("en")


def _drawn(popup, monkeypatch):
    """(text, rect) of everything the dialog draws."""
    drawn = []
    real = module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        rect = real(surface, text, pos, *args, **kwargs)
        drawn.append((str(text), rect))
        return rect

    monkeypatch.setattr(module, "draw_text", spy)
    popup.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    return drawn


def _answer(blocks):
    popup = DailyAnswerPopup(FX, FY, blocks=blocks)
    popup.show_answer()
    return popup


@pytest.mark.parametrize("count", [0, 1, 2, 3])
def test_the_layout_keeps_every_part_apart_and_inside_the_card(count, scale, language,
                                                               monkeypatch):
    popup = _answer(LONG_BLOCKS[:count])
    drawn = _drawn(popup, monkeypatch)
    card = popup.card
    screen = pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H)
    assert screen.contains(card)

    buttons = [button.rect for button, _action in popup.buttons()]
    for rect in buttons:
        assert card.contains(rect)
    for _text, rect in drawn:
        assert card.contains(rect), _text

    block_rects = popup.blocks_rects
    assert len(block_rects) == (count + 1 if count else 0)
    lines = [rect for text, rect in drawn if text in popup.block_lines()]
    assert len(lines) == len(block_rects)
    row = popup.answer_row
    bottom_row = popup.close_button.rect
    parts = [row] + lines
    for rect in lines:
        assert rect.top >= row.bottom
        assert rect.bottom <= bottom_row.top
        assert not rect.colliderect(popup.apply_button.rect)
    for i, a in enumerate(parts):
        for b in parts[i + 1:]:
            assert not a.colliderect(b), (a, b)


def test_without_blocks_the_card_keeps_its_old_size():
    popup = _answer(())
    assert popup.card.size == (config.px(module.CARD_W), config.px(CARD_H["answer"]))
    assert popup.block_lines() == []


def test_blocks_grow_the_card_and_move_the_buttons_down():
    heights, rows = [], []
    for count in range(4):
        popup = _answer(LONG_BLOCKS[:count])
        heights.append(popup.card.h)
        rows.append(popup.close_button.rect.bottom - popup.card.top)
    assert heights == sorted(heights) and len(set(heights)) == 4
    assert rows == [h - config.px(module.PAD) for h in heights]


def test_the_lines_are_the_heading_and_each_block_s_description():
    popup = _answer(LONG_BLOCKS)
    assert popup.block_lines()[0] == i18n.translate(BLOCKS_HEADING)
    assert popup.block_lines()[1:] == [describe_entry(block) for block in LONG_BLOCKS]


def test_a_long_description_is_cut_to_fit(monkeypatch):
    long_text = "Pull toward y = " + " + ".join(["0.25x"] * 40)
    monkeypatch.setattr(module, "describe_entry", lambda block: long_text)
    popup = _answer(LONG_BLOCKS[:1])
    drawn = _drawn(popup, monkeypatch)
    (text, rect), = [(t, r) for t, r in drawn if t.startswith("Pull toward")]
    assert text != long_text and text.endswith("…")
    assert popup.card.contains(rect)


def test_the_confirm_face_is_not_changed_by_blocks():
    plain = DailyAnswerPopup(FX, FY)
    with_blocks = DailyAnswerPopup(FX, FY, blocks=LONG_BLOCKS)
    for popup in (plain, with_blocks):
        popup.show_confirm(10, 23)
    assert plain.card == with_blocks.card


@pytest.mark.parametrize("language, text", [("zh-TW", "由這些積木組成"),
                                            ("ja", "次のブロックで作れます"),
                                            ("ko", "다음 블록으로 만들 수 있습니다")])
def test_the_heading_is_translated(language, text):
    assert i18n._CATALOGS[language][BLOCKS_HEADING] == text

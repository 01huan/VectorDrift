"""The Random Drift page: both difficulties, one selected, Play flies it."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, ui_fonts
from vector_drift.level_presets import RANDOM_HARD_LEVEL_ID, RANDOM_LEVEL_ID, dynamic_ids
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.random_page import RandomDriftScene

pytestmark = pytest.mark.usefixtures("pygame_display")


@pytest.fixture(params=[1.0, 1.5])
def scale(request, monkeypatch):
    """Draw at another UI scale: every layout number goes through px()."""
    s = request.param
    monkeypatch.setattr(config, "UI_SCALE", s)
    monkeypatch.setattr(config, "WINDOW_W", config.px(config.BASE_W))
    monkeypatch.setattr(config, "WINDOW_H", config.px(config.BASE_H))
    monkeypatch.setattr(ui_fonts, "_font_cache", {})
    return s


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _page(mgr=None):
    mgr = mgr or _manager()
    page = RandomDriftScene(mgr)
    mgr.switch(page)
    return page


def _click(scene, rect):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))


def _motion(scene, pos):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0),
                                          buttons=(0, 0, 0)))


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode=""))


def _draw(scene):
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


# --- what the page offers ---------------------------------------------------------------
def test_the_page_offers_both_difficulties():
    page = _page()
    assert page.level_ids == list(dynamic_ids())
    assert page.level_ids[:2] == [RANDOM_LEVEL_ID, RANDOM_HARD_LEVEL_ID]
    assert len(page.cards) == len(page.level_ids)


def test_the_cards_sit_side_by_side_clear_of_the_buttons(scale):
    page = _page()
    rects = [rect for _, rect in page.cards]
    assert rects[0].right < rects[1].left and rects[0].y == rects[1].y
    for rect in rects:
        assert pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H).contains(rect)
        for button in (page.play_button, page.back_button):
            assert not rect.colliderect(button.rect)


def test_the_choice_block_is_centred_between_the_title_and_the_back_button():
    from vector_drift.scenes import random_page

    page = _page()
    top = min(rect.top for _, rect in page.cards)
    bottom = page.play_button.rect.bottom
    body_mid = (random_page.BODY_TOP + random_page.BODY_BOTTOM) // 2
    assert abs((top + bottom) // 2 - body_mid) <= 2
    assert bottom < page.back_button.rect.top


def test_the_cards_show_the_difficulty_and_maps_cleared(monkeypatch):
    from vector_drift.scenes import random_page

    drawn = []
    real = random_page.draw_text
    monkeypatch.setattr(random_page, "draw_text",
                        lambda surface, text, *a, **k: drawn.append(str(text)) or real(
                            surface, text, *a, **k))
    mgr = _manager()
    mgr.session.random_maps_cleared = {RANDOM_LEVEL_ID: 4, RANDOM_HARD_LEVEL_ID: 2}
    _draw(_page(mgr))
    assert "Random Drift: Easy" in drawn and "Random Drift: Hard" in drawn
    # Each card shows only its own count.
    assert drawn.count("Maps cleared 4") == 1 and drawn.count("Maps cleared 2") == 1


def test_the_page_draws():
    _draw(_page())


def test_a_card_shows_not_cleared_until_a_map_is_cleared(monkeypatch):
    from vector_drift.scenes import random_page

    texts = []
    monkeypatch.setattr(random_page, "draw_text",
                        lambda surface, text, *a, **k: texts.append(str(text)))
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    mgr = _manager()
    mgr.session.records[RANDOM_LEVEL_ID] = 3.21      # kept, but not shown
    page = _page(mgr)
    page._draw_card(surface, 0, page.cards[0][1])
    assert "Not cleared yet" in texts
    assert not any("Best" in text or "Maps cleared" in text for text in texts)

    mgr.session.random_maps_cleared = {RANDOM_LEVEL_ID: 1}
    texts.clear()
    page._draw_card(surface, 0, page.cards[0][1])
    assert "Maps cleared 1" in texts
    assert "Not cleared yet" not in texts


# --- choosing --------------------------------------------------------------------------
def test_hover_selects_a_card():
    page = _page()
    _motion(page, page.cards[1][1].center)
    assert page.hover == page.selected == 1
    _motion(page, (2, 2))
    assert page.hover is None
    assert page.selected == 1                   # the selection stays


def test_clicking_a_card_selects_it():
    page = _page()
    _click(page, page.cards[1][1])
    assert page.selected == 1


def test_arrow_keys_move_the_selection_and_wrap():
    page = _page()
    _key(page, pygame.K_RIGHT)
    assert page.selected == 1
    _key(page, pygame.K_RIGHT)
    assert page.selected == 0
    _key(page, pygame.K_LEFT)
    assert page.selected == 1


# --- playing ---------------------------------------------------------------------------
def _fake_game(monkeypatch):
    from vector_drift.scenes import game as game_module
    monkeypatch.setattr(game_module, "GameScene",
                        lambda manager: SimpleNamespace(music=None))


def test_play_starts_the_selected_difficulty_with_a_fresh_map(monkeypatch):
    _fake_game(monkeypatch)
    mgr = _manager()
    page = _page(mgr)
    _key(page, pygame.K_RIGHT)
    _click(page, page.play_button.rect)
    assert mgr.session.level_id == RANDOM_HARD_LEVEL_ID
    assert mgr.session.random_seed is not None     # a new map every entry


def test_enter_starts_the_selected_difficulty(monkeypatch):
    _fake_game(monkeypatch)
    mgr = _manager()
    page = _page(mgr)
    _key(page, pygame.K_RETURN)
    assert mgr.session.level_id == RANDOM_LEVEL_ID


def test_without_difficulties_play_is_disabled(monkeypatch):
    from vector_drift.scenes import random_page

    monkeypatch.setattr(random_page, "dynamic_ids", lambda: ())
    page = _page()
    assert page.cards == [] and not page.play_button.enabled
    _click(page, page.play_button.rect)
    _key(page, pygame.K_RETURN)                      # nothing to start: no crash, no switch
    assert page.manager.scene is page


# --- leaving ---------------------------------------------------------------------------
def test_back_returns_to_the_level_select():
    from vector_drift.scenes.levels import LevelSelectScene

    mgr = _manager()
    page = _page(mgr)
    _click(page, page.back_button.rect)
    assert isinstance(mgr.scene, LevelSelectScene)


def test_escape_returns_to_the_level_select():
    from vector_drift.scenes.levels import LevelSelectScene

    mgr = _manager()
    page = _page(mgr)
    _key(page, pygame.K_ESCAPE)
    assert isinstance(mgr.scene, LevelSelectScene)

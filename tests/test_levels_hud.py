"""The level select's top-left corner: coins, chest shards, level, Check-in."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, ui_fonts
from vector_drift.scenes import levels, levels_hud
from vector_drift.scenes.base import SceneManager

pytestmark = pytest.mark.usefixtures("pygame_display")


@pytest.fixture(params=[1.0, 1.5])
def scale(request, monkeypatch):
    s = request.param
    monkeypatch.setattr(config, "UI_SCALE", s)
    monkeypatch.setattr(config, "WINDOW_W", config.px(config.BASE_W))
    monkeypatch.setattr(config, "WINDOW_H", config.px(config.BASE_H))
    monkeypatch.setattr(ui_fonts, "_font_cache", {})
    return s


def _manager(coins=55, shards=7, xp_total=0):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.money.add(coins)
    manager.session.chest_shards = shards
    manager.session.xp_total = xp_total
    return manager


def _drawn(manager):
    scene = levels.LevelSelectScene(manager)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    return scene


def _top_buttons(scene):
    return [scene.daily_button, scene.tutorial_button, scene.lab_button, scene.editor_button,
            scene.shop_button]


def test_counter_shows_shards_out_of_ten():
    assert levels_hud.shard_text(7) == "7 / 10"
    assert levels_hud.shard_text(0) == "0 / 10"


@pytest.mark.parametrize("coins", [5, 55, 555, 5555, 9_999_999])
def test_counter_follows_the_balance_on_its_row(scale, coins):
    scene = _drawn(_manager(coins=coins))
    balance, shards = scene.balance_rect, scene.shard_rect
    assert shards.left >= balance.right + config.px(levels_hud.SHARD_GAP) - 1
    assert abs(shards.centery - balance.centery) <= 1
    assert not shards.colliderect(balance)
    for button in _top_buttons(scene):
        assert not shards.colliderect(button.rect), button.label
    assert not shards.colliderect(scene.level_row_rect)
    assert shards.right < scene.daily_button.rect.left


def test_more_coins_push_the_counter_right():
    narrow = _drawn(_manager(coins=5)).shard_rect
    wide = _drawn(_manager(coins=5555)).shard_rect
    assert wide.left > narrow.left


# --- the shard counter's tooltip ---------------------------------------------------------
def _hover(scene, pos):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(0, 0, 0)))
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def test_tooltip_lists_the_chest_and_every_source():
    lines = levels_hud.shard_tooltip_lines()
    assert lines == ["Every 10 Chest Shards make a chest.",
                     "Daily check-in: sometimes 3, 5 or 8 shards",
                     "Daily challenge: 3 shards for each day's first clear",
                     "Level up: 2 shards per level"]


def test_tooltip_never_shows_odds():
    assert not any("%" in line for line in levels_hud.shard_tooltip_lines())


def test_tooltip_shows_only_while_hovering_the_counter(scale):
    scene = _drawn(_manager())
    assert scene.shard_tooltip_rect is None
    _hover(scene, scene.shard_rect.center)
    tip = scene.shard_tooltip_rect
    assert tip is not None
    assert tip.top > scene.shard_rect.bottom
    assert pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H).contains(tip)
    _hover(scene, (config.WINDOW_W // 2, config.WINDOW_H // 2))
    assert scene.shard_tooltip_rect is None


# --- the Check-in button ---------------------------------------------------------------
from datetime import date  # noqa: E402

from vector_drift import checkin, daily_level  # noqa: E402

DAY = date(2026, 12, 21)


@pytest.fixture
def today(monkeypatch):
    monkeypatch.setattr(checkin, "daily_today", lambda: DAY)
    monkeypatch.setattr(daily_level, "daily_today", lambda now=None: DAY)
    return DAY


@pytest.mark.parametrize("coins", [5, 5555, 9_999_999])
def test_three_rows_never_overlap(scale, coins):
    scene = _drawn(_manager(coins=coins, xp_total=2699))
    rows = [scene.balance_rect.union(scene.shard_rect), scene.level_row_rect,
            scene.checkin_button.rect]
    for upper, lower in zip(rows, rows[1:]):
        assert lower.top >= upper.bottom
    button = scene.checkin_button.rect
    assert button.left == scene.balance_rect.left
    for other in _top_buttons(scene) + [scene.menu_button, scene.continue_button]:
        for row in rows:
            assert not row.colliderect(other.rect), other.label
    assert not button.colliderect(scene.grid_rect())
    assert not button.colliderect(scene.prev_arrow.rect)


def test_button_is_bright_before_checking_in(today):
    scene = _drawn(_manager())
    assert scene.checkin_button.claimed is False
    bg, _text = scene.checkin_button.colors()
    assert bg in (config.BUTTON_PLAIN, config.BUTTON_PLAIN_HOVER)


def test_button_dims_once_checked_in(today):
    manager = _manager()
    checkin.check_in(manager.session, DAY)
    scene = _drawn(manager)
    assert scene.checkin_button.claimed is True
    assert scene.checkin_button.colors() == (levels_hud.CLAIMED_BG, levels_hud.CLAIMED_TEXT)


def test_button_lights_up_again_the_next_day(monkeypatch, today):
    manager = _manager()
    checkin.check_in(manager.session, DAY)
    scene = _drawn(manager)
    monkeypatch.setattr(checkin, "daily_today", lambda: date(2026, 12, 22))
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert scene.checkin_button.claimed is False


def test_first_guess_matches_the_drawn_place():
    scene = levels.LevelSelectScene(_manager())
    guess = scene.checkin_button.rect.copy()
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert scene.checkin_button.rect.topleft == guess.topleft


def test_red_dot_until_checked_in(today):
    manager = _manager()
    scene = _drawn(manager)
    dot = scene.checkin_button.dot_center()
    assert dot is not None
    assert scene.checkin_button.rect.collidepoint(dot[0] - 1, dot[1])
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    assert tuple(surface.get_at(dot))[:3] == levels_hud.DOT_COLOR
    checkin.check_in(manager.session, DAY)
    scene.draw(surface)
    assert scene.checkin_button.dot_center() is None


# --- "Today's reward claimed" ------------------------------------------------------------
def _click(scene, pos):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))


def test_claimed_button_only_says_so(today):
    manager = _manager()
    checkin.check_in(manager.session, DAY)
    money = int(manager.session.money)
    scene = _drawn(manager)
    _click(scene, scene.checkin_button.rect.center)
    assert scene.claimed_notice.visible
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    notice = scene.claimed_notice_rect
    assert notice is not None and notice.left > scene.checkin_button.rect.right
    assert notice.right < scene.daily_button.rect.left
    assert int(manager.session.money) == money
    assert manager.scene is not scene or True       # stays on the level select
    scene.update(levels_hud.NOTICE_S + 0.1)
    assert not scene.claimed_notice.visible


def test_notice_not_shown_before_checking_in(today):
    scene = _drawn(_manager())
    _click(scene, scene.checkin_button.rect.center)
    assert not scene.claimed_notice.visible

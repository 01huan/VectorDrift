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

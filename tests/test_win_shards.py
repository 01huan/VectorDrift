"""The win screen shows the chest shards the day's first daily clear paid, near the XP."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.win import SHARDS_BELOW_BAR, WinScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _win(stats):
    mgr = SceneManager(SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                                       start_loop=lambda *a, **k: None,
                                       stop_loop=lambda *a, **k: None,
                                       set_music=lambda *a, **k: None))
    mgr.session.fx_text, mgr.session.fy_text = "-x", "-y"
    mgr.session.stats = dict({"time": 3.0, "xp_gained": 40, "coins_earned": 10}, **stats)
    scene = WinScene(mgr)
    mgr.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    return scene


def test_a_daily_first_clear_shows_its_shards():
    scene = _win({"daily_shards": config.SHARDS_DAILY_FIRST_CLEAR})
    assert scene.shard_text() == f"+{config.SHARDS_DAILY_FIRST_CLEAR} Chest Shards"
    assert scene.shard_rect is not None


def test_the_shard_line_sits_under_the_xp_bar_and_above_the_buttons():
    scene = _win({"daily_shards": 3})
    bar, line = scene.xp_bar_rect, scene.shard_rect
    assert line.top > bar.bottom
    assert abs(line.centery - (bar.centery + config.px(SHARDS_BELOW_BAR))) <= config.px(1)
    for button in (scene.play_again_button, scene.levels_button, scene.menu_button):
        assert line.bottom <= button.rect.top
    assert line.centerx == pytest.approx(scene.xp_bar_rect.centerx, abs=config.px(40))


@pytest.mark.parametrize("stats", [{}, {"daily_shards": 0}, {"daily_shards": -2},
                                   {"daily_shards": True}, {"daily_shards": "3"}])
def test_clears_that_paid_no_shards_show_no_line(stats):
    scene = _win(stats)
    assert scene.shard_text() is None
    assert scene.shard_rect is None

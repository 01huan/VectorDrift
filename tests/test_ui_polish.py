"""The level title's wording, the mute tab, popups over buttons and the campaign tiers."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import achievements as ach
from vector_drift import config, data, i18n
from vector_drift.scenes import achievement_ui as ui
from vector_drift.scenes import base, mute_badge
from vector_drift.scenes.achievement_ui import ToastStack
from vector_drift.scenes.base import SceneManager
from vector_drift.ui import get_font


@pytest.fixture(autouse=True)
def window():
    pygame.init()
    pygame.display.set_mode((config.WINDOW_W, config.WINDOW_H))


@pytest.fixture
def language():
    before = i18n.preferences().language

    def use(code):
        i18n.preferences().language = code
    yield use
    i18n.preferences().language = before


def _audio(**extra):
    return SimpleNamespace(play=lambda *a: None, start_loop=lambda *a: None, stop_loop=lambda *a: None, **extra)


# --- the level title ------------------------------------------------------------------
@pytest.mark.parametrize("code", ("zh-TW", "ja", "ko"))
def test_the_level_title_reads_as_a_campaign_level_not_a_player_level(language, code):
    language(code)
    title = i18n.translate("LV9")
    assert title == i18n.t("Campaign level {level}", level=9)
    assert title != i18n.t("Player level {level}", level=9)


@pytest.mark.parametrize("code", ("en", "zh-TW", "ja", "ko"))
def test_the_level_title_stays_clear_of_the_level_button(language, monkeypatch, code):
    from vector_drift.scenes import game as game_module

    language(code)
    manager = SceneManager(_audio())
    manager.session.level_id = data.LEVELS[-1].id           # the widest number
    scene = game_module.GameScene(manager)
    drawn = {}
    monkeypatch.setattr(game_module, "draw_text", lambda s, text, pos, *a, **k: drawn.setdefault(str(text), pos))
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    label = f"LV{len(data.LEVELS)}"
    width = get_font(22, "bold").size(i18n.translate(label))[0]
    left, right = drawn[label][0] - width / 2, drawn[label][0] + width / 2
    assert 0 <= left and right < scene.level_button.rect.left


# --- the mute tab ---------------------------------------------------------------------
@pytest.mark.parametrize("muted, tabs", ((True, 1), (False, 0)))
def test_the_mute_tab_shows_only_while_muted(monkeypatch, muted, tabs):
    drawn = []
    monkeypatch.setattr(mute_badge, "draw_mute_badge", drawn.append)
    manager = SceneManager(_audio(muted=muted))
    manager.scene = SimpleNamespace(draw=lambda surface: None)
    manager.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert len(drawn) == tabs


def test_ctrl_m_turns_the_mute_tab_on_and_off():
    audio = _audio(muted=False)
    audio.toggle_mute = lambda: setattr(audio, "muted", not audio.muted)
    manager = SceneManager(audio)
    manager.scene = SimpleNamespace(draw=lambda surface: surface.fill((0, 0, 0)))
    screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m, mod=pygame.KMOD_LCTRL, unicode="")
    seen = []
    for _ in range(3):
        manager.draw(screen)
        seen.append(tuple(screen.get_at(mute_badge.badge_rect().center))[:3] != (0, 0, 0))
        manager.handle_event(press)
    assert seen == [False, True, False]


def test_a_broken_mute_tab_does_not_stop_the_game(monkeypatch):
    def boom(surface):
        raise RuntimeError("boom")
    monkeypatch.setattr(mute_badge, "draw_mute_badge", boom)
    monkeypatch.setattr(base.log, "exception", lambda *a, **k: None)
    manager = SceneManager(_audio(muted=True))
    manager.scene = SimpleNamespace(draw=lambda surface: None)
    manager.draw(pygame.Surface((64, 64)))


# --- popups over buttons --------------------------------------------------------------
def _stack_up():
    stack = ToastStack()
    stack.push(ach.BY_ID["beginners_luck"], 1)
    stack.push(ach.BY_ID["home_sweet_home"], 1)
    return stack, stack.area().center


def test_popups_fade_when_the_pointer_moves_onto_them_and_come_back():
    stack, on = _stack_up()
    stack.update(0.5, (5, 5))
    assert stack.alpha == 1.0
    for _ in range(20):
        stack.update(0.02, on)              # it stays there: still faded
    assert stack.alpha == ui.PEEK_ALPHA
    for _ in range(20):
        stack.update(0.02, (5, 5))
    assert stack.alpha == 1.0


def test_a_resting_pointer_does_not_hide_a_new_popup():
    stack, on = _stack_up()
    for _ in range(20):
        stack.update(0.02, on)
    assert stack.alpha == 1.0
    stack.update(0.02, (on[0] + 3, on[1]))  # a nudge does
    assert stack.alpha < 1.0


def test_popups_work_without_a_pointer():
    stack, _on = _stack_up()
    stack.update(0.5)
    stack.update(0.5, None)
    assert stack.alpha == 1.0


def test_a_faded_popup_lets_the_screen_under_it_show():
    stack, on = _stack_up()
    stack.update(0.5, (5, 5))
    screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    spot = (stack.area().right - 20, stack.area().bottom - 10)      # card background, no text

    def color():
        screen.fill((200, 40, 40))
        stack.draw(screen)
        return screen.get_at(spot)[0]
    assert color() < 60
    for _ in range(20):
        stack.update(0.02, on)
    assert color() > 150


# --- the campaign tiers ---------------------------------------------------------------
@pytest.mark.parametrize("achievement_id", ("home_sweet_home", "beginners_luck"))
def test_campaign_tiers_climb_up_to_every_level(achievement_id):
    limits = ach.thresholds(ach.BY_ID[achievement_id])
    assert list(limits) == sorted(set(limits)) and limits[-1] == len(data.LEVELS)
    # The last step is not most of the campaign: new levels need new tiers.
    assert limits[2] >= 0.4 * len(data.LEVELS)


def test_a_tier_earned_under_the_old_numbers_is_kept():
    manager = SceneManager(_audio())
    for tier in (1, 2, 3):
        ach.unlock(manager, f"home_sweet_home.{tier}", notify=False)
    manager.session.records = {level_id: 6.0 for level_id in ach.campaign_level_ids()[:6]}
    ach.check_state(manager)
    assert ach.tier_reached(manager.session, ach.BY_ID["home_sweet_home"]) == 3

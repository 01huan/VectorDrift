"""The chest card on the level select."""

from datetime import date
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import checkin, config, daily_level
from vector_drift.account import integration
from vector_drift.scenes import levels
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.reward_cards import ChestCard

pytestmark = pytest.mark.usefixtures("pygame_display")

DAY = date(2026, 12, 21)


class Audio:
    def __init__(self):
        self.played = []

    def play(self, name, *a, **k):
        self.played.append(name)

    start_loop = stop_loop = lambda *a, **k: None


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(checkin, "daily_today", lambda: DAY)
    monkeypatch.setattr(daily_level, "daily_today", lambda now=None: DAY)


@pytest.fixture
def saves(monkeypatch):
    calls = []
    monkeypatch.setattr(integration, "save_progress",
                        lambda account, session: calls.append(session.chests_ready))
    return calls


def _scene(chests=1):
    manager = SceneManager(Audio())
    manager.session.chests_ready = chests
    scene = levels.LevelSelectScene(manager)
    manager.switch(scene)
    return scene


def _click(scene, pos):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode=""))


def _draw(scene):
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def test_no_chest_no_card():
    scene = _scene(chests=0)
    assert scene.open_chest_card() is False
    assert scene.overlay is None


def test_the_chest_floats_and_blinks():
    card = ChestCard(1)
    rest = card.chest_rect()
    heights = set()
    alphas = set()
    for _ in range(40):
        card.update(0.05)
        heights.add(card.bob())
        alphas.add(card.tap_alpha())
    assert max(heights) > 0 > min(heights)
    assert max(abs(h) for h in heights) <= config.px(8)
    assert max(alphas) > 200 and min(alphas) < 120
    assert card.chest_rect() == rest                 # the click area stays put


def test_the_chest_cannot_be_closed():
    scene = _scene()
    assert scene.open_chest_card()
    card = scene.overlay
    _key(scene, pygame.K_ESCAPE)
    _click(scene, (5, config.WINDOW_H - 5))           # outside the chest: no ✕ anywhere
    _click(scene, scene.menu_button.rect.center)
    assert scene.overlay is card
    assert scene.manager.scene is scene
    assert not hasattr(card, "close_rect")


def test_the_card_draws():
    scene = _scene()
    scene.open_chest_card()
    scene.update(0.3)
    _draw(scene)


# --- opening one chest after another -----------------------------------------------------
from vector_drift import rewards  # noqa: E402
from vector_drift.rewards import Reward  # noqa: E402
from vector_drift.scenes import reward_cards  # noqa: E402


def _force(monkeypatch, *draws):
    queue = list(draws)
    monkeypatch.setattr(rewards, "roll_reward", lambda table, rng=None: queue.pop(0))


def test_tapping_the_chest_draws_pays_and_saves(monkeypatch, saves):
    _force(monkeypatch, Reward("coins", 15))
    scene = _scene()
    scene.open_chest_card()
    _click(scene, scene.overlay.chest_rect().center)
    card = scene.overlay
    assert card.mode == "reward"
    assert int(scene.session.money) == 15
    assert scene.session.chests_ready == 0 and scene.session.chests_opened == 1
    assert saves == [0]
    assert reward_cards.reward_rows(card.total) == [(config_coin(), "+15 coins")]
    assert "achievement" in scene.audio.played
    _draw(scene)


def config_coin():
    from vector_drift.image_assets import COIN_TRADE
    return COIN_TRADE


def test_abilities_of_one_kind_are_merged(monkeypatch):
    _force(monkeypatch, Reward("abilities", 3, ("ability_blink", "ability_boost", "ability_blink")))
    scene = _scene()
    scene.open_chest_card()
    _key(scene, pygame.K_RETURN)
    texts = [text for _icon, text in reward_cards.reward_rows(scene.overlay.total)]
    assert texts == ["Boost ×1", "Blink ×2"]
    assert scene.session.ability_charges == {"ability_blink": 2, "ability_boost": 1}
    _draw(scene)


def test_claim_brings_the_next_chest_then_closes(monkeypatch):
    _force(monkeypatch, Reward("coins", 15), Reward("coins", 25))
    scene = _scene(chests=2)
    scene.open_chest_card()
    _click(scene, scene.overlay.chest_rect().center)
    _click(scene, scene.overlay.claim_button.rect.center)
    assert isinstance(scene.overlay, ChestCard) and scene.overlay.mode == "closed"
    assert scene.overlay.count == 1
    _click(scene, scene.overlay.chest_rect().center)
    assert int(scene.session.money) == 40
    _click(scene, scene.overlay.claim_button.rect.center)
    assert scene.overlay is None
    scene.update(0.6)
    assert scene.hud.coins.value() == 40


def test_claimed_coins_count_up(monkeypatch):
    _force(monkeypatch, Reward("coins", 25))
    scene = _scene()
    scene.open_chest_card()
    _click(scene, scene.overlay.chest_rect().center)
    scene.update(1.0)
    assert scene.hud.coins.value() == 0
    _click(scene, scene.overlay.claim_button.rect.center)
    scene.update(0.1)
    assert 0 < scene.hud.coins.value() < 25


# --- several chests: ×N and Open all -------------------------------------------------------
def test_one_chest_has_no_count_and_no_open_all():
    scene = _scene(chests=1)
    scene.open_chest_card()
    assert scene.overlay.count_text() is None
    _click(scene, scene.overlay.open_all_button.rect.center)
    assert scene.overlay.mode == "closed" and scene.session.chests_ready == 1


def test_several_chests_show_their_count():
    scene = _scene(chests=3)
    scene.open_chest_card()
    assert scene.overlay.count_text() == "×3"
    _draw(scene)


def test_open_all_adds_everything_up(monkeypatch, saves):
    _force(monkeypatch, Reward("coins", 15), Reward("abilities", 1, ("ability_blink",)),
           Reward("coins", 25), Reward("abilities", 3, ("ability_blink", "ability_boost",
                                                        "ability_blink")))
    scene = _scene(chests=4)
    scene.open_chest_card()
    _click(scene, scene.overlay.open_all_button.rect.center)
    card = scene.overlay
    assert card.mode == "reward" and card.title == "4 chests opened"
    texts = [text for _icon, text in reward_cards.reward_rows(card.total)]
    assert texts == ["+40 coins", "Boost ×1", "Blink ×3"]
    assert scene.session.chests_ready == 0 and scene.session.chests_opened == 4
    assert saves == [0]                                 # saved once for all of them
    _draw(scene)
    _click(scene, card.claim_button.rect.center)
    assert scene.overlay is None


def test_open_all_button_clear_of_the_chest_and_its_text():
    card = ChestCard(2)
    screen = pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H)
    assert screen.contains(card.open_all_button.rect)
    assert card.open_all_button.rect.top > card.chest_rect().bottom + config.px(60)


# --- popping up on the level select ----------------------------------------------------------
@pytest.fixture
def popups(monkeypatch):
    monkeypatch.setattr(levels, "AUTO_POPUPS", True)


def _visit(manager):
    scene = levels.LevelSelectScene(manager)
    manager.switch(scene)
    return scene


@pytest.mark.usefixtures("popups")
def test_check_in_card_first_then_the_chests(monkeypatch):
    _force(monkeypatch, Reward("coins", 10), Reward("coins", 25))
    manager = SceneManager(Audio())
    manager.session.chests_ready = 1
    scene = _visit(manager)
    from vector_drift.scenes.reward_cards import CheckinCard
    assert isinstance(scene.overlay, CheckinCard)
    _key(scene, pygame.K_ESCAPE)
    assert isinstance(scene.overlay, ChestCard)


@pytest.mark.usefixtures("popups")
def test_waiting_chest_pops_on_entry_when_checked_in():
    manager = SceneManager(Audio())
    checkin.check_in(manager.session, DAY)
    manager.session.chests_ready = 2
    scene = _visit(manager)
    assert isinstance(scene.overlay, ChestCard) and scene.overlay.count == 2


@pytest.mark.usefixtures("popups")
def test_shards_from_the_check_in_open_their_chest_right_after(monkeypatch):
    _force(monkeypatch, Reward("shards", 8), Reward("coins", 15))
    manager = SceneManager(Audio())
    manager.session.chest_shards = 12
    scene = _visit(manager)
    _click(scene, scene.overlay.check_button.rect.center)
    assert scene.session.chests_ready == 1 and scene.session.chest_shards == 0
    _click(scene, scene.overlay.claim_button.rect.center)
    assert isinstance(scene.overlay, ChestCard)
    assert scene.hud.shards.value() == 0                # shown after the chest took its set


@pytest.mark.usefixtures("popups")
def test_a_chest_completed_elsewhere_waits_for_the_level_select():
    """Shards from a level up or a daily clear only make the chest; it pops here, later."""
    from vector_drift import chests
    manager = SceneManager(Audio())
    checkin.check_in(manager.session, DAY)
    chests.add_shards(manager.session, config.SHARDS_PER_CHEST)   # e.g. in a game: nothing pops there
    assert manager.session.chests_ready == 1
    scene = _visit(manager)
    assert isinstance(scene.overlay, ChestCard)


@pytest.mark.usefixtures("popups")
def test_unopened_chests_survive_a_restart_and_pay_once(monkeypatch):
    from vector_drift.account.integration import apply_profile_to_session, session_to_profile
    _force(monkeypatch, Reward("xp", 50), Reward("coins", 15))
    manager = SceneManager(Audio())
    checkin.check_in(manager.session, DAY)
    manager.session.chests_ready = 1
    _visit(manager)                                     # quit with the chest unopened
    again = SceneManager(Audio())
    apply_profile_to_session(again.session, session_to_profile(manager.session, "u"), "u")
    scene = _visit(again)
    assert isinstance(scene.overlay, ChestCard)
    _click(scene, scene.overlay.chest_rect().center)
    _click(scene, scene.overlay.claim_button.rect.center)
    assert int(again.session.money) == 15 and again.session.chests_ready == 0
    assert _visit(again).overlay is None


@pytest.fixture
def japanese(monkeypatch, tmp_path):
    from vector_drift import i18n
    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: "en_US")
    prefs.set_language("ja")
    monkeypatch.setattr(i18n, "_preferences", prefs)
    i18n._translate.cache_clear()
    yield
    i18n._translate.cache_clear()


def test_the_opened_chest_cards_title_is_translated(monkeypatch, saves, japanese):
    from vector_drift.translations_ja import JA
    _force(monkeypatch, Reward("coins", 15), Reward("coins", 10), Reward("coins", 10))
    scene = _scene(chests=3)
    scene.open_chest_card()
    _click(scene, scene.overlay.chest_rect().center)
    assert scene.overlay.title == JA["Chest opened"]
    _draw(scene)
    _click(scene, scene.overlay.claim_button.rect.center)
    _click(scene, scene.overlay.open_all_button.rect.center)
    assert scene.overlay.title == JA["{count} chests opened"].format(count=2)
    _draw(scene)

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

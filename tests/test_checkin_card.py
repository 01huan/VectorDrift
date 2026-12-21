"""The daily check-in card on the level select."""

from datetime import date
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import checkin, config, daily_level
from vector_drift.account import integration
from vector_drift.scenes import levels
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.reward_cards import CheckinCard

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
                        lambda account, session: calls.append(dict(session.checkin_days)))
    return calls


def _scene():
    manager = SceneManager(Audio())
    scene = levels.LevelSelectScene(manager)
    manager.switch(scene)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    return scene


def _click(scene, pos):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))


def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode=""))


def _open(scene):
    _click(scene, scene.checkin_button.rect.center)
    assert isinstance(scene.overlay, CheckinCard)
    return scene.overlay


def test_button_opens_the_card_with_today():
    scene = _scene()
    card = _open(scene)
    assert card.day == DAY and card.mode == "ask"
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


@pytest.mark.parametrize("how", ["x", "esc"])
def test_closing_before_checking_in_draws_nothing(how, saves):
    scene = _scene()
    card = _open(scene)
    if how == "x":
        _click(scene, card.close_rect.center)
    else:
        _key(scene, pygame.K_ESCAPE)
    assert scene.overlay is None
    assert scene.session.checkin_days == {}
    assert saves == []
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert scene.checkin_button.dot_center() is not None      # red dot: still to claim
    assert isinstance(_open(scene), CheckinCard)               # and the card opens again


def test_check_in_draws_pays_and_saves_at_once(saves):
    scene = _scene()
    card = _open(scene)
    _click(scene, card.check_button.rect.center)
    assert checkin.checked_in(scene.session, DAY)
    assert saves == [scene.session.checkin_days]
    assert "money" in scene.audio.played


def test_enter_checks_in():
    scene = _scene()
    _open(scene)
    _key(scene, pygame.K_RETURN)
    assert checkin.checked_in(scene.session, DAY)


def test_the_card_takes_every_click():
    scene = _scene()
    _open(scene)
    _click(scene, scene.shop_button.rect.center)
    assert scene.manager.scene is scene
    _key(scene, pygame.K_LEFT)
    assert scene.page == 0


def test_card_fits_on_screen():
    card = CheckinCard(DAY)
    screen = pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H)
    assert screen.contains(card.card)
    assert card.card.contains(card.close_rect)
    assert card.card.contains(card.check_button.rect)
    assert not card.close_rect.colliderect(card.check_button.rect)

"""Chest shards for the daily challenge: a day's first clear pays SHARDS_DAILY_FIRST_CLEAR."""

import json
from datetime import date
from types import SimpleNamespace

import pytest

from vector_drift import chests, config, daily_level, progression
from vector_drift.account.integration import apply_profile_to_session, session_to_profile
from vector_drift.account.models import PlayerProfile
from vector_drift.daily_records import get_record, mark_answer_used, records_from_saved
from vector_drift.physics import Outcome
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager, Session
from vector_drift.scenes.game import GameScene
from vector_drift.scenes.win import WinScene

DAY = date(2026, 12, 21)


# --- the rule ----------------------------------------------------------------------------
def test_first_clear_of_a_day_pays_shards_once():
    session = Session()
    assert chests.daily_clear_shards(session, DAY) == config.SHARDS_DAILY_FIRST_CLEAR
    assert session.chest_shards == config.SHARDS_DAILY_FIRST_CLEAR
    assert get_record(session, DAY)["shards_paid"] is True
    assert chests.daily_clear_shards(session, DAY) == 0
    assert session.chest_shards == config.SHARDS_DAILY_FIRST_CLEAR


def test_every_day_pays_its_own():
    session = Session()
    chests.daily_clear_shards(session, DAY)
    assert chests.daily_clear_shards(session, date(2026, 12, 22)) == config.SHARDS_DAILY_FIRST_CLEAR
    assert session.chest_shards == 2 * config.SHARDS_DAILY_FIRST_CLEAR


def test_daily_shards_can_complete_a_chest():
    session = Session()
    session.chest_shards = config.SHARDS_PER_CHEST - config.SHARDS_DAILY_FIRST_CLEAR
    chests.daily_clear_shards(session, DAY)
    assert (session.chest_shards, session.chests_ready) == (0, 1)


def test_paid_flag_is_saved_and_cleaned():
    assert records_from_saved({"2026-12-21": {"shards_paid": True}})["2026-12-21"]["shards_paid"]
    assert not records_from_saved({"2026-12-21": {"shards_paid": "yes"}})["2026-12-21"]["shards_paid"]
    assert not records_from_saved({"2026-12-21": {}})["2026-12-21"]["shards_paid"]


# --- in the game ------------------------------------------------------------------------
@pytest.fixture
def daily(monkeypatch, pygame_display):
    monkeypatch.setattr(daily_level, "daily_today", lambda now=None: DAY)
    monkeypatch.setattr(game_module, "run_solver_async", lambda *a, **k: SimpleNamespace(
        running=True, cancel=lambda: None, stop=lambda *a: True, error=None, result=None))
    monkeypatch.setattr(progression, "achievement_xp", lambda session, key: 0)


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _reloaded(manager):
    row = json.loads(json.dumps(session_to_profile(manager.session, "u").to_row()))
    again = _manager()
    apply_profile_to_session(again.session, PlayerProfile.from_row(row, "u"), "u")
    return again


def _clear(manager, day=DAY):
    manager.session.level_id = config.DAILY_LEVEL_ID
    manager.session.daily_day = day
    manager.session.random_seed = None
    scene = GameScene(manager)
    manager.switch(scene)
    scene.flight = SimpleNamespace(time=1.0, trail=[], x=0.0, y=0.0)
    scene._end_flight(Outcome.REACHED)
    for _ in range(60 * 5):
        if not isinstance(manager.scene, GameScene):
            break
        scene.update(1 / 60)
    assert isinstance(manager.scene, WinScene)
    return manager.session.stats


@pytest.mark.usefixtures("daily")
def test_a_daily_clear_pays_shards_and_says_so_once():
    manager = _manager()
    manager.session.shards_rewarded_level = 99      # no level-up shards in this test
    assert _clear(manager)["daily_shards"] == config.SHARDS_DAILY_FIRST_CLEAR
    assert manager.session.chest_shards == config.SHARDS_DAILY_FIRST_CLEAR
    assert "daily_shards" not in _clear(manager)    # replayed the same day
    assert manager.session.chest_shards == config.SHARDS_DAILY_FIRST_CLEAR


@pytest.mark.usefixtures("daily")
def test_a_restart_does_not_pay_the_day_again():
    manager = _manager()
    manager.session.shards_rewarded_level = 99
    _clear(manager)
    again = _reloaded(manager)
    again.session.shards_rewarded_level = 99
    assert "daily_shards" not in _clear(again)
    assert again.session.chest_shards == config.SHARDS_DAILY_FIRST_CLEAR


@pytest.mark.usefixtures("daily")
def test_a_clear_after_seeing_the_answer_still_pays():
    manager = _manager()
    manager.session.shards_rewarded_level = 99
    mark_answer_used(manager.session, DAY)
    assert _clear(manager)["daily_shards"] == config.SHARDS_DAILY_FIRST_CLEAR

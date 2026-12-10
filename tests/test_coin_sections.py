"""Coins on multi-section levels: the same section-local spot on two screens
is two different coins, while section 0 keeps the old saved key format."""

from types import SimpleNamespace

import pytest

from vector_drift.account.models import PlayerProfile
from vector_drift.level_presets import RANDOM_LEVEL_ID
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")

MULTI_SECTION_LEVEL = 8     # "New Horizon": the first campaign level with checkpoints


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    monkeypatch.setattr(game_module, "run_solver_async", lambda *a, **k: SimpleNamespace(
        running=True, cancel=lambda: None, stop=lambda *a: True, error=None, result=None))


def _scene(level_id, seed=None):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = level_id
    manager.session.random_seed = seed
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def test_section_zero_keeps_the_saved_key_format():
    scene = _scene(MULTI_SECTION_LEVEL)
    assert scene.section_index == 0
    assert scene._coin_key((1.0, 2.0)) == (MULTI_SECTION_LEVEL, (1.0, 2.0))


def test_the_same_spot_on_two_sections_is_two_coins():
    scene = _scene(MULTI_SECTION_LEVEL)
    first = scene._coin_key((1.0, 2.0))
    scene.section_index = 1
    second = scene._coin_key((1.0, 2.0))
    assert first != second
    assert second == (MULTI_SECTION_LEVEL, (1.0, 2.0), 1)


def test_a_coin_taken_on_one_section_does_not_hide_the_next_one():
    scene = _scene(MULTI_SECTION_LEVEL)
    assert scene._claim_coin(scene._coin_key((1.0, 2.0)))
    scene.section_index = 1
    assert scene._claim_coin(scene._coin_key((1.0, 2.0)))
    assert not scene._claim_coin(scene._coin_key((1.0, 2.0)))


def test_random_map_sections_get_their_own_coins_too():
    scene = _scene(RANDOM_LEVEL_ID, seed=123)
    first = scene._coin_key((1.0, 2.0))
    scene.section_index = 2
    assert scene._coin_key((1.0, 2.0)) != first


def test_section_coin_keys_survive_a_profile_round_trip():
    keys = {(8, (1.0, 2.0)), (8, (1.0, 2.0), 1), (1000, (-3.5, 4.0), 2)}
    profile = PlayerProfile(user_id="u", collected_money_pickups=set(keys))
    loaded = PlayerProfile.from_row(profile.to_row(), "u")
    assert loaded.collected_money_pickups == keys


def test_section_zero_is_written_in_the_old_two_field_shape():
    profile = PlayerProfile(user_id="u", collected_money_pickups={(8, (1.0, 2.0))})
    assert profile.to_row()["collected_money_pickups"] == [[8, [1.0, 2.0]]]


@pytest.mark.parametrize("bad", [-1, 0, "x", None, 1.5])
def test_a_broken_section_field_falls_back_to_section_zero_or_is_dropped(bad):
    row = {"id": "u", "collected_money_pickups": [[8, [1.0, 2.0], bad]]}
    loaded = PlayerProfile.from_row(row, "u").collected_money_pickups
    assert loaded <= {(8, (1.0, 2.0))}

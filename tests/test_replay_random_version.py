"""Old Random Drift replays keep their map after the random pool changed.

A generated replay stores only the level id and the seed, so the pool version
is what tells the replay viewer which templates to rebuild it from.
"""

import hashlib
from types import SimpleNamespace

import pytest

from vector_drift.data import get_level, section_level
from vector_drift.level_presets import (
    LEGACY_RANDOM_PRESET,
    RANDOM_HARD_LEVEL_ID,
    RANDOM_LEVEL_ID,
    RANDOM_PRESET_VERSION,
    random_preset_for_version,
)
from vector_drift.random_level import generate_random_level
from vector_drift.replay import ReplayRecord
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.replay import ReplayScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def test_the_legacy_pool_is_the_original_one():
    assert LEGACY_RANDOM_PRESET.level_id == RANDOM_LEVEL_ID
    assert LEGACY_RANDOM_PRESET.name == "Random Drift"
    assert [t.name for t in LEGACY_RANDOM_PRESET.templates] == [
        "Random Drift I", "Random Drift II", "Random Drift III",
        "Random Drift IV", "Random Drift V"]
    assert LEGACY_RANDOM_PRESET.max_sections == 3


@pytest.mark.parametrize("version", [None])
def test_an_old_or_missing_version_resolves_to_the_legacy_pool(version):
    assert random_preset_for_version(version) == LEGACY_RANDOM_PRESET


@pytest.mark.parametrize("version", [True, 1.0, "1", 0, -3, RANDOM_PRESET_VERSION + 1])
def test_an_unknown_version_is_refused(version):
    # A damaged or newer value must never be shown as the current map.
    with pytest.raises(ValueError):
        random_preset_for_version(version)


def test_a_current_version_resolves_to_the_current_cards():
    assert random_preset_for_version(RANDOM_PRESET_VERSION) is None


def test_every_old_version_has_a_saved_pool():
    # When RANDOM_PRESET_VERSION is bumped, the outgoing pool is registered first.
    from vector_drift.level_presets import _OLD_RANDOM_POOLS

    assert set(range(1, RANDOM_PRESET_VERSION)) <= set(_OLD_RANDOM_POOLS)


def test_a_random_record_keeps_its_pool_version():
    rec = ReplayRecord(level_id=RANDOM_LEVEL_ID, seed=5,
                       random_version=RANDOM_PRESET_VERSION)
    assert rec.to_dict()["random_version"] == RANDOM_PRESET_VERSION
    assert ReplayRecord.from_dict(rec.to_dict()).random_version == RANDOM_PRESET_VERSION
    # A fixed level carries none, and a damaged value is dropped.
    assert "random_version" not in ReplayRecord(level_id=1).to_dict()
    # A present but damaged value is not the same as an absent one: it must
    # not be read as an old save.
    damaged = dict(rec.to_dict(), random_version="2")
    assert ReplayRecord.from_dict(damaged).random_version == -1


def _layout_signature(level):
    """Everything that builds a map: endpoints, rocks, pickups and holes."""
    flown = list(level.sections) or [level]
    signature = [
        (s.start, s.target_center, s.target_radius, s.time_limit,
         tuple((o.center, o.radius) for o in s.obstacles),
         tuple((p.center, p.radius, p.kind) for p in s.pickups),
         tuple((h.black_center, h.white_center, h.radius) for h in s.holes))
        for s in flown
    ]
    return flown, signature


@pytest.mark.parametrize("seed, screens, digest", [
    # A one-screen map (no sections) and a three-screen one: both branches.
    (1, 1, "0f6e1fe09624132a4d4a9878bd75efb35a647b708db728624b392b67f9dbd329"),
    (5, 3, "5de01ebf824f3e682e607a5af5cb3ea934b60fe93715495b9adc767e0c4922e3"),
])
def test_the_legacy_pool_still_builds_its_original_map(seed, screens, digest):
    """A golden layout: editing a live card template must not rewrite old replays."""
    level = generate_random_level(RANDOM_LEVEL_ID, seed=seed, preset=LEGACY_RANDOM_PRESET)
    flown, signature = _layout_signature(level)
    assert len(flown) == screens
    assert hashlib.sha256(repr(signature).encode()).hexdigest() == digest, (
        "a template edit changes what old replays rebuild: bump "
        "RANDOM_PRESET_VERSION and register the outgoing pool first")


def test_the_version_2_cards_keep_their_old_pools():
    easy = random_preset_for_version(2, RANDOM_LEVEL_ID)
    hard = random_preset_for_version(2, RANDOM_HARD_LEVEL_ID)
    assert (len(easy.templates), len(hard.templates)) == (3, 2)
    assert not easy.repeat_themes and not hard.repeat_themes
    new_themes = {"switchback", "ring", "bomb"}
    assert not new_themes & {t.generator
                             for t in (*easy.templates, *hard.templates)}


def test_the_version_3_cards_keep_their_old_pools():
    easy = random_preset_for_version(3, RANDOM_LEVEL_ID)
    hard = random_preset_for_version(3, RANDOM_HARD_LEVEL_ID)
    assert (len(easy.templates), len(hard.templates)) == (3, 2)
    assert easy.repeat_themes and hard.repeat_themes
    assert not {"switchback", "ring", "bomb"} & {
        t.generator for t in (*easy.templates, *hard.templates)}


def test_the_version_4_cards_keep_their_old_pools():
    easy = random_preset_for_version(4, RANDOM_LEVEL_ID)
    hard = random_preset_for_version(4, RANDOM_HARD_LEVEL_ID)
    easy_themes = {t.generator for t in easy.templates}
    hard_themes = {t.generator for t in hard.templates}
    assert {"corridor", "extreme_time", "ring"} == easy_themes
    assert {"maze", "wormhole_network", "switchback", "bomb"} == hard_themes


@pytest.mark.parametrize("level_id, seed, screens, digest", [
    (RANDOM_LEVEL_ID, 1, 1,
     "0f6e1fe09624132a4d4a9878bd75efb35a647b708db728624b392b67f9dbd329"),
    (RANDOM_LEVEL_ID, 5, 3,
     "0b3782543de7b53d443aa0a96cdc0496c15f8cf35d18d9f0e75b0e186bc6211a"),
    (RANDOM_HARD_LEVEL_ID, 1, 1,
     "3be624393bf1875e889e07b4d371d1ac54fda72de024941da81f9581c34a69d3"),
    (RANDOM_HARD_LEVEL_ID, 5, 2,
     "e470be491ed40a7e94d53c31e6e5ea0dc26329dafa68457b8a708f043262fb7b"),
])
def test_the_version_2_cards_still_build_their_original_maps(level_id, seed, screens, digest):
    """The frozen version-2 pool: growing the live cards must not rewrite it."""
    preset = random_preset_for_version(2, level_id)
    level = generate_random_level(level_id, seed=seed, preset=preset)
    flown, signature = _layout_signature(level)
    assert len(flown) == screens
    assert hashlib.sha256(repr(signature).encode()).hexdigest() == digest, (
        "a template edit changes what version-2 replays rebuild: register "
        "the outgoing pool before editing it")


def test_the_version_3_hard_card_still_fills_three_screens():
    """Repeated themes let the two-template Hard card fill three screens."""
    preset = random_preset_for_version(3, RANDOM_HARD_LEVEL_ID)
    level = generate_random_level(RANDOM_HARD_LEVEL_ID, seed=5, preset=preset,
                                  run_solver=False)
    flown, signature = _layout_signature(level)
    assert len(flown) == 3
    assert hashlib.sha256(repr(signature).encode()).hexdigest() == (
        "d7982c6e1efae22dbfccf941d6c16144bcf3978404bf521279a707c32217cf8e")


def test_an_old_random_replay_rebuilds_the_old_map():
    seed = 5
    manager = _manager()
    manager.session.replays = [ReplayRecord(level_id=RANDOM_LEVEL_ID, seed=seed,
                                            created_at=1.0).to_dict()]
    scene = ReplayScene(manager)
    expected = section_level(
        generate_random_level(RANDOM_LEVEL_ID, seed=seed, preset=LEGACY_RANDOM_PRESET), 0)
    assert scene._level == expected


def test_a_version_2_random_replay_rebuilds_the_version_2_map():
    seed = 5
    manager = _manager()
    manager.session.replays = [ReplayRecord(
        level_id=RANDOM_LEVEL_ID, seed=seed,
        random_version=2, created_at=1.0).to_dict()]
    scene = ReplayScene(manager)
    expected = section_level(
        generate_random_level(RANDOM_LEVEL_ID, seed=seed,
                              preset=random_preset_for_version(2)), 0)
    assert scene._level == expected


def test_a_current_random_replay_rebuilds_the_current_map():
    seed = 5
    manager = _manager()
    manager.session.replays = [ReplayRecord(
        level_id=RANDOM_LEVEL_ID, seed=seed,
        random_version=RANDOM_PRESET_VERSION, created_at=1.0).to_dict()]
    scene = ReplayScene(manager)
    assert scene._level == section_level(get_level(RANDOM_LEVEL_ID, seed=seed), 0)


def test_a_future_random_replay_shows_no_map():
    manager = _manager()
    manager.session.replays = [ReplayRecord(
        level_id=RANDOM_LEVEL_ID, seed=5,
        random_version=RANDOM_PRESET_VERSION + 1, created_at=1.0).to_dict()]
    scene = ReplayScene(manager)
    assert scene._level is None       # cleared: never a map that is not the recorded one


def test_a_random_replay_without_a_seed_shows_no_map():
    manager = _manager()
    manager.session.replays = [ReplayRecord(level_id=RANDOM_LEVEL_ID,
                                            created_at=1.0).to_dict()]
    scene = ReplayScene(manager)
    assert scene._level is None       # a generated map cannot be rebuilt without its seed


def test_a_damaged_version_is_not_taken_for_an_old_save():
    rec = ReplayRecord(level_id=RANDOM_LEVEL_ID, seed=5, created_at=1.0).to_dict()
    rec["random_version"] = "2"       # present but unreadable
    manager = _manager()
    manager.session.replays = [rec]
    scene = ReplayScene(manager)
    assert scene._level is None       # no map rather than the v1 guess

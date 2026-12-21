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


@pytest.mark.parametrize("seed, screens, digest", [
    # A one-screen map (no sections) and a three-screen one: both branches.
    (1, 1, "0f6e1fe09624132a4d4a9878bd75efb35a647b708db728624b392b67f9dbd329"),
    (5, 3, "5de01ebf824f3e682e607a5af5cb3ea934b60fe93715495b9adc767e0c4922e3"),
])
def test_the_legacy_pool_still_builds_its_original_map(seed, screens, digest):
    """A golden layout: editing a live card template must not rewrite old replays."""
    level = generate_random_level(RANDOM_LEVEL_ID, seed=seed, preset=LEGACY_RANDOM_PRESET)
    flown = list(level.sections) or [level]
    signature = [
        (s.start, s.target_center, s.target_radius, s.time_limit,
         tuple((o.center, o.radius) for o in s.obstacles),
         tuple((p.center, p.radius, p.kind) for p in s.pickups),
         tuple((h.black_center, h.white_center, h.radius) for h in s.holes))
        for s in flown
    ]
    assert len(flown) == screens
    # Everything that builds a map: endpoints, rocks (centres and radii),
    # pickups and holes, screen by screen.
    assert hashlib.sha256(repr(signature).encode()).hexdigest() == digest, (
        "a template edit changes what old replays rebuild: bump "
        "RANDOM_PRESET_VERSION and register the outgoing pool first")


def test_the_version_2_pool_still_builds_its_two_screen_map():
    """The Hard card's old 1..2 screen cap survives the repeated-theme change."""
    from vector_drift.level_presets import RANDOM_HARD_LEVEL_ID, random_preset_for_version

    pool = random_preset_for_version(2, RANDOM_HARD_LEVEL_ID)
    level = generate_random_level(RANDOM_HARD_LEVEL_ID, seed=5, preset=pool, run_solver=False)
    flown = list(level.sections) or [level]
    signature = [
        (s.start, s.target_center, s.target_radius, s.time_limit,
         tuple((o.center, o.radius) for o in s.obstacles),
         tuple((p.center, p.radius, p.kind) for p in s.pickups),
         tuple((h.black_center, h.white_center, h.radius) for h in s.holes))
        for s in flown
    ]
    assert len(flown) == 2
    assert hashlib.sha256(repr(signature).encode()).hexdigest() == (
        "e470be491ed40a7e94d53c31e6e5ea0dc26329dafa68457b8a708f043262fb7b")


def test_an_old_random_replay_rebuilds_the_old_map():
    seed = 5
    manager = _manager()
    manager.session.replays = [ReplayRecord(level_id=RANDOM_LEVEL_ID, seed=seed,
                                            created_at=1.0).to_dict()]
    scene = ReplayScene(manager)
    expected = section_level(
        generate_random_level(RANDOM_LEVEL_ID, seed=seed, preset=LEGACY_RANDOM_PRESET), 0)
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

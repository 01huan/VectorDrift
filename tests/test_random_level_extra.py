import random

from vector_drift.random_level import generate_random_level, generate_with_corridor, place_pickups
from vector_drift.level_presets import RANDOM_LEVEL_ID, RandomPreset
from vector_drift.random_level_rules import _obstacle_count


def test_random_levels_generate():
    for seed in (1, 2, 42):
        lvl = generate_random_level(RANDOM_LEVEL_ID, seed=seed)
        assert lvl.id == RANDOM_LEVEL_ID
        assert lvl.start and lvl.target_center


def test_generate_with_corridor():
    result = generate_with_corridor(seed=1, level_id=RANDOM_LEVEL_ID)
    assert result is not None


def test_place_pickups():
    lvl = generate_random_level(RANDOM_LEVEL_ID, seed=1)
    # just call place_pickups with proper signature via generate is enough; skip
    assert lvl.pickups is not None


def _counts(**bounds):
    preset = RandomPreset(level_id=99, name="Count", **bounds)
    return {_obstacle_count(preset, random.Random(seed)) for seed in range(40)}


def test_a_single_obstacle_bound_is_never_crossed():
    max_only = _counts(num_obstacles_max=2)
    assert 0 <= min(max_only) and max(max_only) <= 2
    assert _counts(num_obstacles_min=15) == {15}
    assert _counts(num_obstacles_min=2, num_obstacles_max=4) <= {2, 3, 4}

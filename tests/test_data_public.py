"""Untrusted community level data is validated before it becomes a LevelSpec."""

import pytest

from vector_drift.data_public import level_spec_from_public


def _raw(**extra):
    base = {"start": [0.0, 0.0], "target_center": [5.0, 0.0], "target_radius": 1.0}
    base.update(extra)
    return base


def test_a_minimal_public_level_becomes_a_level_spec():
    level = level_spec_from_public(_raw(), 1000)
    assert level.id == 1000
    assert level.name == "Community"
    assert level.start == (0.0, 0.0)
    assert level.ship_id == "ship01"
    assert level.sections == ()


def test_the_uploader_supplied_id_is_ignored():
    assert level_spec_from_public(_raw(id=1), 1000).id == 1000


def test_top_level_fields_come_from_the_first_section_when_missing():
    raw = {"sections": [{"start": [1.0, 2.0], "target_center": [3.0, 4.0],
                         "target_radius": 0.5}]}
    level = level_spec_from_public(raw, 1000)
    assert level.start == (1.0, 2.0)
    assert level.target_center == (3.0, 4.0)
    assert level.sections[0].start == (1.0, 2.0)


def test_every_prop_kind_round_trips():
    raw = _raw(obstacles=[{"center": [0.0, 0.0], "radius": 0.5}],
               pickups=[{"center": [1.0, 1.0], "radius": 0.5, "kind": "shield"}],
               holes=[{"black_center": [-1.0, 0.0], "white_center": [1.0, 0.0], "radius": 0.4}])
    level = level_spec_from_public(raw, 1000)
    assert level.obstacles[0].kind == "bumper"
    assert level.pickups[0].kind == "shield"
    assert level.holes[0].radius == 0.4


@pytest.mark.parametrize("raw, message", [
    (None, "object"),
    (_raw(start=[True, 0.0]), "must be a number"),
    (_raw(start=[float("nan"), 0.0]), "finite"),
    (_raw(start=[200.0, 0.0]), "within"),
    (_raw(target_radius=0.0), "between"),
    (_raw(target_radius=float("inf")), "finite"),
    (_raw(time_limit=0.0), "between"),
    (_raw(lives=0), "between"),
    (_raw(lives=2.5), "integer"),
    (_raw(ship_id="nope"), "ship_id"),
    (_raw(name=5), "name must be a string"),
    (_raw(name="x" * 81), "at most"),
    (_raw(obstacles="nope"), "list"),
    (_raw(obstacles=[{"center": [0.0, 0.0]}]), "radius is required"),
    (_raw(obstacles=[{"center": [0.0, 0.0], "radius": 1.0, "kind": "ufo"}]), "kind is not supported"),
    (_raw(obstacles=[{"center": [0.0, 0.0], "radius": 1.0, "restitution": 2.0}]), "restitution"),
    (_raw(pickups=[{"center": [0.0, 0.0], "radius": 1.0, "kind": "nope"}]), "kind is not supported"),
    (_raw(holes=[{"black_center": [0.0, 0.0]}]), "white_center is required"),
    (_raw(sections="nope"), "sections must be a list"),
    (_raw(sections=[{"start": [0.0, 0.0]}]), "target_center is required"),
])
def test_invalid_public_levels_are_rejected(raw, message):
    with pytest.raises(ValueError, match=message):
        level_spec_from_public(raw, 1000)


@pytest.mark.parametrize("level_id", [None, "1000", True, 10.5])
def test_the_local_level_id_must_be_a_real_int(level_id):
    with pytest.raises(ValueError, match="level_id"):
        level_spec_from_public(_raw(), level_id)


def test_absurd_object_counts_are_rejected():
    too_many = [{"center": [0.0, 0.0], "radius": 0.5}] * 201
    with pytest.raises(ValueError, match="at most"):
        level_spec_from_public(_raw(obstacles=too_many), 1000)

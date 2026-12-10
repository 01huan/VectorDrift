import json

import pytest

from vector_drift.data import (
    LevelSpec,
    ObstacleSpec,
    PickupSpec,
    SectionSpec,
    custom_level_from_snapshot,
    custom_level_to_snapshot,
    multi_section_level,
)


def test_level_spec_roundtrip():
    level = LevelSpec(
        id=7,
        name="/custom",
        start=(-1.5, 2.0),
        target_center=(3, -4),
        target_radius=1.25,
        ship_id="ship03",
        time_limit=8.5,
        lives=3,
        obstacles=(ObstacleSpec(center=(0.5, 0.25), radius=0.7, restitution=0.9, kind="bumper"),),
        pickups=(PickupSpec(center=(1.0, -1.0), radius=0.4, kind="money"),),
    )
    row = level.to_row()
    restored = LevelSpec.from_row(row)
    assert restored == level
    assert isinstance(row["start"], list)
    assert isinstance(row["obstacles"][0]["center"], list)


def test_level_spec_from_row_defaults():
    row = {
        "id": 1,
        "name": "minimal",
        "start": [0, 0],
        "target_center": [5, 0],
        "target_radius": 1,
    }
    restored = LevelSpec.from_row(row)
    assert restored is not None
    assert restored.ship_id == "ship01"
    assert restored.time_limit == 10.0
    assert restored.lives == 5
    assert restored.obstacles == ()
    assert restored.pickups == ()


def test_level_spec_from_row_malformed():
    assert LevelSpec.from_row(None) is None
    assert LevelSpec.from_row({}) is None
    bad_obstacle = {
        "id": 1,
        "name": "bad",
        "start": [0, 0],
        "target_center": [5, 0],
        "target_radius": 1,
        "obstacles": [{"radius": 2}],
    }
    assert LevelSpec.from_row(bad_obstacle) is None
    bad_pickup = dict(bad_obstacle, obstacles=[])
    bad_pickup["pickups"] = [{"kind": "money"}]
    assert LevelSpec.from_row(bad_pickup) is None


def test_a_multi_section_level_survives_a_snapshot_round_trip():
    sections = (
        SectionSpec(start=(-7.0, 0.0), target_center=(5.0, 1.0), target_radius=0.6),
        SectionSpec(start=(1.0, 0.0), target_center=(7.0, -1.0), target_radius=0.5),
    )
    level = multi_section_level(id=1000, name="snapshot", ship_id="ship01",
                                sections=sections, lives=3)
    assert custom_level_from_snapshot(custom_level_to_snapshot(level)) == level


def test_a_malformed_snapshot_is_a_value_error():
    with pytest.raises(ValueError):
        custom_level_from_snapshot({"name": "no id or geometry"})
    minimal = {"id": 1, "name": "n", "start": [0, 0], "target_center": [5, 0],
               "target_radius": 1}
    with pytest.raises(ValueError):
        custom_level_from_snapshot(dict(minimal, sections=[{"start": [0, 0]}]))


def _row(**extra):
    row = {"id": 1, "name": "row", "start": [0.0, 0.0],
           "target_center": [5.0, 0.0], "target_radius": 1.0}
    row.update(extra)
    return row


def test_a_bad_hole_center_makes_the_row_invalid():
    assert LevelSpec.from_row(_row(holes=[{"black_center": []}])) is None


def test_a_bad_hole_center_in_a_section_makes_the_row_invalid():
    section = {"start": [0.0, 0.0], "target_center": [5.0, 0.0],
               "target_radius": 1.0, "holes": [{"black_center": []}]}
    assert LevelSpec.from_row(_row(sections=[section])) is None


def test_a_bad_hole_center_is_a_value_error_in_a_snapshot():
    with pytest.raises(ValueError):
        custom_level_from_snapshot(_row(holes=[{"black_center": []}]))
    section = {"start": [0.0, 0.0], "target_center": [5.0, 0.0],
               "target_radius": 1.0, "holes": [{"black_center": []}]}
    with pytest.raises(ValueError):
        custom_level_from_snapshot(_row(sections=[section]))


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_a_non_finite_time_limit_is_rejected(bad):
    row = _row(time_limit=bad)
    assert LevelSpec.from_row(row) is None
    with pytest.raises(ValueError):
        custom_level_from_snapshot(row)
    section = {"start": [0.0, 0.0], "target_center": [5.0, 0.0],
               "target_radius": 1.0, "time_limit": bad}
    assert LevelSpec.from_row(_row(sections=[section])) is None
    with pytest.raises(ValueError):
        custom_level_from_snapshot(_row(sections=[section]))


@pytest.mark.parametrize("field", ["start", "target_center"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_a_non_finite_point_is_rejected(field, bad):
    row = _row(**{field: [bad, 0.0]})
    assert LevelSpec.from_row(row) is None
    with pytest.raises(ValueError):
        custom_level_from_snapshot(row)


# ------------------------------------------------- restitutions and caps
_OBSTACLE = {"center": [0.0, 0.0], "radius": 0.5}
_PICKUP = {"center": [0.0, 0.0], "radius": 0.5}
_HOLE = {"black_center": [0.0, 0.0], "white_center": [1.0, 0.0], "radius": 0.5}


def _section(**extra):
    section = {"start": [0.0, 0.0], "target_center": [5.0, 0.0], "target_radius": 1.0}
    section.update(extra)
    return section


@pytest.mark.parametrize("stored, expected", [
    (float("nan"), 1.0),
    (float("inf"), 1.0),
    (float("-inf"), 1.0),
    (-3.0, 0.0),
    (4.5, 1.0),
    (0.35, 0.35),
])
def test_a_damaged_obstacle_restitution_is_clamped_not_dropped(stored, expected):
    row = _row(obstacles=[dict(_OBSTACLE, restitution=stored)])
    level = LevelSpec.from_row(row)
    assert level is not None
    assert level.obstacles[0].restitution == expected
    assert custom_level_from_snapshot(row).obstacles[0].restitution == expected


def test_a_damaged_section_obstacle_restitution_is_clamped():
    section = _section(obstacles=[dict(_OBSTACLE, restitution=float("nan"))])
    level = LevelSpec.from_row(_row(sections=[section]))
    assert level is not None
    assert level.sections[0].obstacles[0].restitution == 1.0
    restored = custom_level_from_snapshot(_row(sections=[section]))
    assert restored.sections[0].obstacles[0].restitution == 1.0


def test_a_damaged_row_is_re_emitted_as_strict_json():
    row = _row(obstacles=[dict(_OBSTACLE, restitution=float("nan"))])
    level = LevelSpec.from_row(row)
    assert level is not None
    assert "NaN" not in json.dumps(level.to_row(), allow_nan=False)


@pytest.mark.parametrize("extra, message", [
    ({"sections": [_section()] * 11}, r"sections must contain at most 10"),
    ({"obstacles": [_OBSTACLE] * 201}, r"obstacles must contain at most 200"),
    ({"pickups": [_PICKUP] * 101}, r"pickups must contain at most 100"),
    ({"holes": [_HOLE] * 51}, r"holes must contain at most 50"),
    ({"sections": [_section(obstacles=[_OBSTACLE] * 201)]},
     r"sections\[0\]\.obstacles must contain at most 200"),
    ({"sections": [_section(pickups=[_PICKUP] * 101)]},
     r"sections\[0\]\.pickups must contain at most 100"),
    ({"sections": [_section(holes=[_HOLE] * 51)]},
     r"sections\[0\]\.holes must contain at most 50"),
])
def test_an_oversized_snapshot_is_rejected(extra, message):
    with pytest.raises(ValueError, match=message):
        custom_level_from_snapshot(_row(**extra))


def test_a_snapshot_at_the_caps_still_loads():
    section = _section(obstacles=[_OBSTACLE] * 200, pickups=[_PICKUP] * 100,
                       holes=[_HOLE] * 50)
    snapshot = _row(obstacles=[_OBSTACLE] * 200, pickups=[_PICKUP] * 100,
                    holes=[_HOLE] * 50, sections=[section] * 10)
    level = custom_level_from_snapshot(snapshot)
    assert len(level.obstacles) == 200
    assert len(level.pickups) == 100
    assert len(level.holes) == 50
    assert len(level.sections) == 10
    assert len(level.sections[0].obstacles) == 200
    assert len(level.sections[0].pickups) == 100
    assert len(level.sections[0].holes) == 50


def test_a_stored_row_keeps_its_tolerant_counts():
    # The caps guard peer snapshots; a stored profile row is parsed as before.
    assert LevelSpec.from_row(_row(obstacles=[_OBSTACLE] * 201)) is not None

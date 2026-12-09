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

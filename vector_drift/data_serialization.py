"""JSON/row serialization for level specs.

Kept separate from the models so the value objects stay dependency-free and
the replay/community code can reuse the same conversion rules.
"""

import math

from .data_models import HoleSpec, LevelSpec, ObstacleSpec, PickupSpec, SectionSpec
from .data_public import (
    PUBLIC_LEVEL_MAX_COORD, PUBLIC_LEVEL_MAX_HOLES, PUBLIC_LEVEL_MAX_LIVES,
    PUBLIC_LEVEL_MAX_OBSTACLES, PUBLIC_LEVEL_MAX_PICKUPS, PUBLIC_LEVEL_MAX_RADIUS,
    PUBLIC_LEVEL_MAX_RESTITUTION, PUBLIC_LEVEL_MAX_TIME_LIMIT, PUBLIC_LEVEL_MIN_LIVES,
    PUBLIC_LEVEL_MIN_RADIUS, PUBLIC_LEVEL_MIN_TIME_LIMIT,
)

# A snapshot comes from a peer (LAN Match shared levels, replay files), so it
# gets the same generous caps as the public level path. Without them a 64 KB
# payload could build thousands of props that every 120 Hz physics step and
# every rendered frame would then walk.
_MAX_SNAPSHOT_SECTIONS = 10


def _list_or_empty(value):
    return value or ()


# Untrusted level data (a stored row or a peer's snapshot) is validated here
# before it becomes a LevelSpec. The bounds are the same contract as
# data_public: generous for real designs, strict about shape, finite numbers
# and values that the physics could not survive.
def _number(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    try:
        value = float(value)
    except OverflowError:            # an integer too large for a float
        raise ValueError(f"{field} is too large") from None
    if not math.isfinite(value):
        raise ValueError(f"{field} must be a finite number")
    return value


def _point(value, field):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{field} must be a pair of two numbers")
    x = _number(value[0], f"{field}[0]")
    y = _number(value[1], f"{field}[1]")
    if abs(x) > PUBLIC_LEVEL_MAX_COORD or abs(y) > PUBLIC_LEVEL_MAX_COORD:
        raise ValueError(f"{field} must stay within +/-{PUBLIC_LEVEL_MAX_COORD:g} m")
    return (x, y)


def _radius(value, field):
    radius = _number(value, field)
    if not PUBLIC_LEVEL_MIN_RADIUS <= radius <= PUBLIC_LEVEL_MAX_RADIUS:
        raise ValueError(f"{field} must be between {PUBLIC_LEVEL_MIN_RADIUS:g} "
                         f"and {PUBLIC_LEVEL_MAX_RADIUS:g} m")
    return radius


def _time_limit(value, field):
    limit = _number(value, field)
    if not PUBLIC_LEVEL_MIN_TIME_LIMIT <= limit <= PUBLIC_LEVEL_MAX_TIME_LIMIT:
        raise ValueError(f"{field} must be between {PUBLIC_LEVEL_MIN_TIME_LIMIT:g} "
                         f"and {PUBLIC_LEVEL_MAX_TIME_LIMIT:g} s")
    return limit


def _lives(value):
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("lives must be an integer")
    if not PUBLIC_LEVEL_MIN_LIVES <= value <= PUBLIC_LEVEL_MAX_LIVES:
        raise ValueError(f"lives must be between {PUBLIC_LEVEL_MIN_LIVES} "
                         f"and {PUBLIC_LEVEL_MAX_LIVES}")
    return value


def _obstacles_to_rows(obstacles):
    return [
        {"center": list(item.center), "radius": float(item.radius),
         "restitution": float(item.restitution), "kind": str(item.kind)}
        for item in _list_or_empty(obstacles)
    ]


def _restitution(value, field):
    """Clamp a stored restitution: damaged bytes mean elastic, not a dead level."""
    try:
        value = float(value)
    except OverflowError:            # a huge number clamps to a limit anyway
        return 0.0 if value < 0 else 1.0
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number") from None
    if not math.isfinite(value):
        return 1.0
    return min(max(value, 0.0), PUBLIC_LEVEL_MAX_RESTITUTION)


def _obstacle_from_row(item):
    return ObstacleSpec(
        center=_point(item["center"], "obstacle.center"),
        radius=_radius(item["radius"], "obstacle.radius"),
        restitution=_restitution(item.get("restitution", 1.0), "obstacle.restitution"),
        kind=str(item.get("kind", "bumper")),
    )


def _obstacles_from_rows(rows):
    return tuple(_obstacle_from_row(item) for item in _list_or_empty(rows))


def _pickups_to_rows(pickups):
    return [
        {"center": list(item.center), "radius": float(item.radius), "kind": str(item.kind)}
        for item in _list_or_empty(pickups)
    ]


def _pickup_from_row(item):
    return PickupSpec(
        center=_point(item["center"], "pickup.center"),
        radius=_radius(item.get("radius", 0.45), "pickup.radius"),
        kind=str(item.get("kind", "shockwave")),
    )


def _pickups_from_rows(rows):
    return tuple(_pickup_from_row(item) for item in _list_or_empty(rows))


def _holes_to_rows(holes):
    return [
        {"black_center": list(item.black_center), "white_center": list(item.white_center),
         "radius": float(item.radius)}
        for item in _list_or_empty(holes)
    ]


def _hole_from_row(item):
    if not isinstance(item, dict):
        raise ValueError("hole must be an object")
    return HoleSpec(
        black_center=_point(item.get("black_center", item.get("black", (0.0, 0.0))),
                            "hole.black_center"),
        white_center=_point(item.get("white_center", item.get("white", (0.0, 0.0))),
                            "hole.white_center"),
        radius=_radius(item.get("radius", 0.5), "hole.radius"),
    )


def _holes_from_rows(rows):
    return tuple(_hole_from_row(item) for item in _list_or_empty(rows))


def _section_to_row(section):
    return {
        "start": list(section.start),
        "target_center": list(section.target_center),
        "target_radius": float(section.target_radius),
        "time_limit": float(section.time_limit),
        "obstacles": _obstacles_to_rows(section.obstacles),
        "pickups": _pickups_to_rows(section.pickups),
        "holes": _holes_to_rows(section.holes),
    }


def _section_from_row(item):
    if not isinstance(item, dict):
        return None
    try:
        return SectionSpec(
            start=_point(item["start"], "section.start"),
            target_center=_point(item["target_center"], "section.target_center"),
            target_radius=_radius(item.get("target_radius", 1.0), "section.target_radius"),
            time_limit=_time_limit(item.get("time_limit", 10.0), "section.time_limit"),
            obstacles=_obstacles_from_rows(item.get("obstacles", ()) or ()),
            pickups=_pickups_from_rows(item.get("pickups", ()) or ()),
            holes=_holes_from_rows(item.get("holes", ()) or ()),
        )
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError, IndexError):
        return None


def _sections_to_rows(sections):
    return [_section_to_row(item) for item in _list_or_empty(sections)]


def _sections_from_rows(rows):
    out = []
    for item in _list_or_empty(rows):
        section = _section_from_row(item)
        if section is not None:
            out.append(section)
    return tuple(out)


def _level_spec_to_row(level):
    return {
        "id": int(level.id),
        "name": level.name,
        "start": list(level.start),
        "target_center": list(level.target_center),
        "target_radius": float(level.target_radius),
        "ship_id": level.ship_id,
        "time_limit": float(level.time_limit),
        "lives": int(level.lives),
        "obstacles": _obstacles_to_rows(level.obstacles),
        "pickups": _pickups_to_rows(level.pickups),
        "holes": _holes_to_rows(getattr(level, "holes", ()) or ()),
        "sections": _sections_to_rows(getattr(level, "sections", ()) or ()),
    }


def _level_spec_from_row(row):
    if not isinstance(row, dict):
        return None
    try:
        raw_sections = row.get("sections", ()) or ()
        sections = _sections_from_rows(raw_sections)
        if len(sections) != len(raw_sections):
            # A dropped section would shift every later section index: keep
            # the whole level out instead of playing the wrong screen.
            return None
        return LevelSpec(
            id=int(row["id"]),
            name=str(row["name"]),
            start=_point(row["start"], "start"),
            target_center=_point(row["target_center"], "target_center"),
            target_radius=_radius(row["target_radius"], "target_radius"),
            ship_id=str(row.get("ship_id", "ship01")),
            time_limit=_time_limit(row.get("time_limit", 10.0), "time_limit"),
            lives=_lives(row.get("lives", 5)),
            obstacles=_obstacles_from_rows(row.get("obstacles", ()) or ()),
            pickups=_pickups_from_rows(row.get("pickups", ()) or ()),
            holes=_holes_from_rows(row.get("holes", ()) or ()),
            sections=sections,
        )
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError, IndexError):
        return None


def _level_spec_to_snapshot(level):
    return {
        "id": int(level.id),
        "name": str(level.name),
        "start": list(level.start),
        "target_center": list(level.target_center),
        "target_radius": float(level.target_radius),
        "ship_id": str(level.ship_id),
        "time_limit": float(level.time_limit),
        "lives": int(level.lives),
        "obstacles": _obstacles_to_rows(level.obstacles),
        "pickups": _pickups_to_rows(level.pickups),
        "holes": _holes_to_rows(getattr(level, "holes", ()) or ()),
        "sections": _sections_to_rows(getattr(level, "sections", ()) or ()),
    }


def _check_count(value, field, limit):
    """Reject an oversized snapshot list before it is parsed into specs."""
    if value is None:
        return
    try:
        count = len(value)
    except TypeError:
        return  # Shape errors are reported by the parser with a better message.
    if count > limit:
        raise ValueError(f"{field} must contain at most {limit} entries")


def _level_spec_from_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        raise ValueError("Custom level snapshot must be an object")
    try:
        raw_sections = snapshot.get("sections", ()) or ()
        _check_count(raw_sections, "sections", _MAX_SNAPSHOT_SECTIONS)
        _check_count(snapshot.get("obstacles"), "obstacles", PUBLIC_LEVEL_MAX_OBSTACLES)
        _check_count(snapshot.get("pickups"), "pickups", PUBLIC_LEVEL_MAX_PICKUPS)
        _check_count(snapshot.get("holes"), "holes", PUBLIC_LEVEL_MAX_HOLES)
        for index, item in enumerate(raw_sections if isinstance(raw_sections, (list, tuple)) else ()):
            if isinstance(item, dict):
                _check_count(item.get("obstacles"), f"sections[{index}].obstacles",
                             PUBLIC_LEVEL_MAX_OBSTACLES)
                _check_count(item.get("pickups"), f"sections[{index}].pickups",
                             PUBLIC_LEVEL_MAX_PICKUPS)
                _check_count(item.get("holes"), f"sections[{index}].holes",
                             PUBLIC_LEVEL_MAX_HOLES)
        sections = _sections_from_rows(raw_sections)
        if len(sections) != len(raw_sections):
            raise ValueError("a section is invalid")
        return LevelSpec(
            id=int(snapshot["id"]),
            name=str(snapshot["name"]),
            start=_point(snapshot["start"], "start"),
            target_center=_point(snapshot["target_center"], "target_center"),
            target_radius=_radius(snapshot["target_radius"], "target_radius"),
            ship_id=str(snapshot.get("ship_id", "ship01")),
            time_limit=_time_limit(snapshot.get("time_limit", 10.0), "time_limit"),
            lives=_lives(snapshot.get("lives", 5)),
            obstacles=_obstacles_from_rows(snapshot.get("obstacles", ())),
            pickups=_pickups_from_rows(snapshot.get("pickups", ())),
            holes=_holes_from_rows(snapshot.get("holes", ())),
            sections=sections,
        )
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError, IndexError) as exc:
        raise ValueError(f"Invalid custom level snapshot: {exc}") from exc


def custom_level_to_snapshot(level):
    """Return a JSON-compatible copy of the editable custom-level state."""
    return _level_spec_to_snapshot(level)


def custom_level_from_snapshot(snapshot):
    """Rebuild a custom level from a replay's saved level state."""
    return _level_spec_from_snapshot(snapshot)


__all__ = [
    "custom_level_to_snapshot", "custom_level_from_snapshot",
    "_list_or_empty", "_obstacles_to_rows", "_obstacle_from_row",
    "_obstacles_from_rows", "_pickups_to_rows", "_pickup_from_row",
    "_pickups_from_rows", "_holes_to_rows", "_hole_from_row",
    "_holes_from_rows", "_level_spec_to_row", "_level_spec_from_row",
    "_level_spec_to_snapshot", "_level_spec_from_snapshot",
]

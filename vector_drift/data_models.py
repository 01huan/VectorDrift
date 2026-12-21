"""Core level and ship data models.

This module holds the immutable value objects only. Fixed level content lives
in :mod:`vector_drift.data_levels`; registry/routing lives in
:mod:`vector_drift.data`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .accessors import owned_ship_ids as _owned_ship_ids


@dataclass(frozen=True)
class ShipSpec:
    id: str
    name: str
    mass: float                 # kg
    hull_radius: float          # collision radius (m)
    hull_color: tuple = (238, 242, 252)
    wing_color: tuple = (240, 100, 96)
    trim_color: tuple = (255, 196, 70)
    length: float = 0.8         # drawn length (m); collision uses hull_radius
    price: int = 0              # shop price (0 = not sold / free)


@dataclass(frozen=True)
class ObstacleSpec:
    """Circular bumper. Ship bounces elastically on contact.

    center: (x, y) in m. radius: m (ship hull_radius is added at runtime).
    restitution: 1.0 = perfectly elastic; kept per-obstacle for future tuning.
    kind: selects the renderer in sprites.OBSTACLE_RENDERERS; "bumper" is
    the classic rock. New kinds only add a renderer (+ optional rule), they
    never touch physics or the placement loop.
    """

    center: tuple
    radius: float
    restitution: float = 1.0
    kind: str = "bumper"


@dataclass(frozen=True)
class PickupSpec:
    """Collectible prop. Ship triggers it on contact (segment test).

    Declared exactly like ObstacleSpec: fixed levels just set center +
    radius (+ optional kind), e.g.
    ``pickups=(PickupSpec(center=(0.0, 0.0), radius=0.45),)``.
    center: (x, y) in m. radius: m (ship hull_radius added at runtime).
    kind: selects the effect in pickups.EFFECTS + painter in
    sprites.PICKUP_RENDERERS. New pickups add a kind + effect + painter.
    Placement rule (fixed + random): must not overlap any obstacle,
    peer pickup, start pad, or target -- see pickups.discs_overlap.
    """

    center: tuple
    radius: float = 0.45
    kind: str = "shockwave"


@dataclass(frozen=True)
class LevelSpec:
    id: int
    name: str
    start: tuple                # (x, y) in m
    target_center: tuple        # (x, y) in m
    target_radius: float        # m
    ship_id: str
    time_limit: float = 10.0    # s of simulated flight per launch
    lives: int = 5
    obstacles: tuple = ()       # tuple[ObstacleSpec, ...]; empty = no bumpers
    pickups: tuple = ()         # tuple[PickupSpec, ...]; FIXED levels own this
                              # fully: no entry = no pickups (mutual no-stack)
    holes: tuple = ()           # tuple[HoleSpec, ...]; black/white hole pairs
    sections: tuple = ()        # tuple[SectionSpec, ...]; empty = one-screen level.
                              # Multi-section: the per-screen fields above are
                              # section 1's (see multi_section_level).

    def to_row(self) -> dict:
        from .data_serialization import _level_spec_to_row
        return _level_spec_to_row(self)

    @classmethod
    def from_row(cls, row):
        from .data_serialization import _level_spec_from_row
        return _level_spec_from_row(row)


@dataclass(frozen=True)
class SectionSpec:
    """One screen of a multi-section level, in that screen's own coordinates.

    Every section spans the usual [-10, 10] x [-7.5, 7.5] with the origin at
    its own center, so physics sees each one as an ordinary level (see
    section_level). The target of every section but the last is a checkpoint;
    the camera then pans so the next section's start sits where that
    checkpoint was (see section_shift).
    """

    start: tuple                # (x, y) in m, section coordinates
    target_center: tuple        # (x, y) in m; a checkpoint unless last section
    target_radius: float = 1.0  # m
    time_limit: float = 10.0    # s of simulated flight per launch
    obstacles: tuple = ()       # tuple[ObstacleSpec, ...]
    pickups: tuple = ()         # tuple[PickupSpec, ...]
    holes: tuple = ()           # tuple[HoleSpec, ...]


def section_count(level):
    """Number of screens in ``level``: 1 for an ordinary one-screen level."""
    return len(level.sections) or 1


def section_level(level, index):
    """Section ``index`` (0-based) of ``level`` as an ordinary one-screen LevelSpec.

    Same id, name, lives and ship; start, target, time limit and props come
    from the section, in its own coordinates, and ``sections`` is empty, so
    physics, hints, collisions and pickups treat it like any level. A
    one-screen level is its own section 0.
    """
    if not level.sections:
        if index != 0:
            raise IndexError(f"level {level.id} has one section, not {index + 1}")
        return level
    if not 0 <= index < len(level.sections):
        raise IndexError(f"level {level.id} has {len(level.sections)} sections, not {index + 1}")
    s = level.sections[index]
    return replace(level, start=tuple(s.start), target_center=tuple(s.target_center),
                   target_radius=s.target_radius, time_limit=s.time_limit,
                   obstacles=tuple(s.obstacles), pickups=tuple(s.pickups), holes=tuple(s.holes),
                   sections=())


def section_shift(level, index):
    """Camera pan (m) from section ``index`` to ``index + 1``.

    The checkpoint (section ``index``'s target) stays put on screen while the
    camera moves, so the pan is that target minus the next section's start,
    each in its own section's coordinates. It is also where section
    ``index + 1``'s origin sits in section ``index``'s coordinates.
    """
    if not 0 <= index < len(level.sections) - 1:
        raise IndexError(f"level {level.id} has no pan after section {index + 1}")
    here, there = level.sections[index], level.sections[index + 1]
    return (float(here.target_center[0] - there.start[0]),
            float(here.target_center[1] - there.start[1]))


def multi_section_level(id, name, ship_id, sections, lives=5):
    """A LevelSpec made of ``sections``; its own screen fields mirror section 1."""
    if len(sections) < 2:
        raise ValueError(f"level {id}: a multi-section level needs at least 2 sections")
    first = sections[0]
    return LevelSpec(id=id, name=name, start=tuple(first.start),
                     target_center=tuple(first.target_center),
                     target_radius=first.target_radius, ship_id=ship_id,
                     time_limit=first.time_limit, lives=lives,
                     obstacles=tuple(first.obstacles), pickups=tuple(first.pickups),
                     holes=tuple(first.holes), sections=tuple(sections))


# Ship skins: same physics, different look (assets/images/ships/<id>.png).
# The shown name is the id until the team picks real names. Fixed level N
# flies shipNN (default_ship_id); to add a ship, add its picture and its
# entry here: the level with its number switches to it on its own.
# The daily challenge flies its own ship, Daybreak (daily_level.DAILY_SHIP);
# its id is not shipNN, so no level number ever picks it.
SHIPS = {
    f"ship{n:02d}": ShipSpec(id=f"ship{n:02d}", name=f"ship{n:02d}", mass=1.0, hull_radius=0.2)
    for n in range(1, 16)
}
SHIPS["daybreak"] = ShipSpec(id="daybreak", name="Daybreak", mass=1.0, hull_radius=0.2)
DEFAULT_SHIP_ID = "ship01"


def ship_unlocked(ship, level_id=None, session=None, owned=None):
    """True if ``ship`` is in the player's owned-ship list.

    Kept for old saves and callers: ships are no longer bought or picked
    (each level flies its own ship, see default_ship_id), so the game does
    not check this any more.
    """
    ship_id = _ship_id(ship)
    if isinstance(ship_id, (list, tuple, set)):
        ship_id = list(ship_id)[0] if ship_id else None
    if owned is not None:
        try:
            return ship_id in set(owned)
        except TypeError:
            return ship_id == owned
    if session is not None:
        return ship_id in _owned_ship_ids(session)
    return ship_id in _owned_ship_ids(None)


def default_ship_id(level_id=None, session=None):
    """The ship level ``level_id`` flies: level number N flies shipNN.

    N is the number shown on the level select (data.level_number), not the
    id: the random levels (ids 998/999) fly the ship of the slot they sit in.
    A level whose ship is not made yet (shipNN not in SHIPS), and anything
    that is not a level number, flies ship01. ``session`` is unused (kept
    for callers). Community and custom levels: data.level_ship_id.
    """
    try:
        number = int(level_id)
    except (TypeError, ValueError):
        return DEFAULT_SHIP_ID
    if isinstance(level_id, bool) or number != level_id:
        return DEFAULT_SHIP_ID
    from .data import level_number      # lazy: data imports this module
    number = level_number(number)
    ship_id = f"ship{number:02d}"
    return ship_id if number >= 1 and ship_id in SHIPS else DEFAULT_SHIP_ID


# Black/white hole (wormhole) spec.
def _hole_center(value, field):
    """A finite ``(x, y)`` pair for HoleSpec, or a readable error."""
    if isinstance(value, (str, bytes, bytearray)):
        raise TypeError(f"HoleSpec {field} must be an (x, y) pair of numbers")
    try:
        length = len(value)
    except TypeError:
        raise TypeError(f"HoleSpec {field} must be an (x, y) pair of numbers") from None
    if length != 2:
        raise ValueError(f"HoleSpec {field} must have exactly 2 coordinates, got {length}")
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError, KeyError):
        raise TypeError(f"HoleSpec {field} coordinates must be numbers") from None
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"HoleSpec {field} coordinates must be finite")
    return (x, y)


def _hole_radius(value):
    try:
        radius = float(value)
    except (TypeError, ValueError):
        raise TypeError("HoleSpec radius must be a number") from None
    if not math.isfinite(radius) or radius <= 0.0:
        raise ValueError("HoleSpec radius must be a positive, finite number")
    return radius


@dataclass(frozen=True)
class HoleSpec:
    black_center: tuple = (0.0, 0.0)
    white_center: tuple = (0.0, 0.0)
    radius: float = 0.5

    def __init__(self, *args, **kwargs):
        # The field defaults above are the fallback: an omitted center is the
        # origin, exactly like HoleSpec(black_center=(0.0, 0.0), ...).
        bc = kwargs.pop("black_center", None)
        wc = kwargs.pop("white_center", None)
        if bc is None and "black" in kwargs:
            bc = kwargs.pop("black")
        if wc is None and "white" in kwargs:
            wc = kwargs.pop("white")
        if bc is None and args:
            bc = args[0]; args = args[1:]
        if wc is None and args:
            wc = args[0]; args = args[1:]
        radius = kwargs.pop("radius", 0.5)
        if args:
            radius = args[0]; args = args[1:]
        if args or kwargs:
            raise TypeError("HoleSpec() takes at most 3 positional arguments "
                            "and black_center, white_center, black, white, radius")
        bc = (0.0, 0.0) if bc is None else _hole_center(bc, "black_center")
        wc = (0.0, 0.0) if wc is None else _hole_center(wc, "white_center")
        object.__setattr__(self, "black_center", bc)
        object.__setattr__(self, "white_center", wc)
        object.__setattr__(self, "radius", _hole_radius(radius))

    @classmethod
    def from_centers(cls, black_center, white_center, radius=0.5):
        return cls(black_center=black_center, white_center=white_center, radius=radius)


def _ship_id(ship):
    return getattr(ship, "id", ship)


def level_holes(level):
    """Return the canonical HoleSpec tuple of ``level`` (empty when none)."""
    if level is None:
        return ()
    holes = getattr(level, "holes", ()) or ()
    return tuple(holes)


__all__ = [
    "ShipSpec", "ObstacleSpec", "PickupSpec", "LevelSpec", "SectionSpec",
    "HoleSpec", "SHIPS", "DEFAULT_SHIP_ID", "section_count", "section_level", "section_shift",
    "multi_section_level", "ship_unlocked", "default_ship_id", "level_holes",
]

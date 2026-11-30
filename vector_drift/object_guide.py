"""Hover help for the objects drawn on a level map.

While playing, pointing at a rock, a pickup, a hole or a portal shows a short
note explaining what it is and what it does.  Names, explanations and the
(circular) hit rules live here; the game scene only asks which entry is under
the mouse.  Keeping the data here makes the behaviour easy to test headlessly
and keeps the scene free of object-specific text.

Adding a hoverable object stays small:

* a new pickup kind: one ``PICKUP_GUIDES`` entry (pickups already expose
  ``center``, ``radius`` and ``kind``);
* a new obstacle kind: one ``OBSTACLE_GUIDES`` entry;
* a new object family: one candidate group in :func:`hover_candidates`.

The strings are English source text.  ``ui.draw_text`` / ``ui.wrap_text``
translate them through the active language catalog, so the note follows the
game's language setting like every other label.  The first five descriptions
are the very strings the tutorial's element guide uses (``tutorial.toml``),
so what the game says while playing and what the tutorial teaches agree.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Caller converts this to metres with the camera scale: sprites are drawn with
# a few pixels of padding, and tiny / distant props stay easy to point at.
HOVER_TOLERANCE_PX = 6.0


@dataclass(frozen=True)
class GuideEntry:
    """What a hovered object is called and what it does."""

    name: str
    text: str


@dataclass(frozen=True)
class HoverCandidate:
    """A circular hover target in world metres.

    ``priority`` breaks ties when circles overlap: the more specific,
    actionable object wins (pickup > hole > rock > target > launch pad).
    """

    center: tuple
    radius: float
    entry: GuideEntry
    priority: int = 0


# --- texts --------------------------------------------------------------------
ROCK_GUIDE = GuideEntry("Rock", "Rocks bounce the ship off. The bounce keeps its speed.")
HOLE_GUIDE = GuideEntry(
    "Black / white hole",
    "Enter the black hole, come out of the white hole, at the same speed.",
)

PICKUP_GUIDES: dict[str, GuideEntry] = {
    "shockwave": GuideEntry("Shockwave", "Blasts every rock within 3 m."),
    "extratime": GuideEntry("Extratime", "Adds 3 seconds to this flight."),
    "shield": GuideEntry(
        "Shield",
        "Lasts 3 s. Stops the next hit: pass through one rock or bounce off the map edge once.",
    ),
    "life": GuideEntry("Life", "Restores one life, up to the level's maximum."),
    "money": GuideEntry("Money", "Collects one coin."),
    "unbound": GuideEntry(
        "Unbound", "For the rest of this life the ship can leave the map."
    ),
}

# Unknown obstacle kinds fall back to the classic bumper explanation, the
# same way the sprite painter falls back to its bumper renderer.
OBSTACLE_GUIDES: dict[str, GuideEntry] = {"bumper": ROCK_GUIDE}

CHECKPOINT_GUIDE = GuideEntry(
    "Checkpoint",
    "Reaching it moves you to the next section and restores one life. "
    "It becomes the next launch point.",
)
PLANET_GUIDE = GuideEntry("Planet", "Reach the planet to clear the level.")
LAUNCH_GUIDE = GuideEntry("Launch point", "Your ship launches here from rest.")


# --- hit rules ----------------------------------------------------------------
def _center(value):
    """(x, y) as finite floats, or None for anything unreadable."""
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, OverflowError, IndexError, KeyError):
        return None
    return (x, y) if math.isfinite(x) and math.isfinite(y) else None


def _add(hits, center, radius, entry, priority):
    """Append a candidate only when its circle is usable (bad data is skipped)."""
    circle = _center(center)
    if circle is None:
        return
    try:
        size = float(radius)
    except (TypeError, ValueError, OverflowError):
        return
    if not math.isfinite(size) or size <= 0.0:
        return
    hits.append(HoverCandidate(circle, size, entry, priority))


def _same_point(a, b):
    try:
        return tuple(a) == tuple(b)
    except (TypeError, ValueError):
        return False


def hover_candidates(level, pickups=(), holes=(), *, launch=None,
                     index=0, section_total=1, start_radius=0.45,
                     checkpoint_radius=None):
    """The hoverable circles of the current section, in world coordinates.

    Mirrors ``_draw_section``: only pickups still in play, both ends of each
    hole pair, the section's target (a checkpoint until the final section)
    and the pad the next launch starts from.  From the second section on that
    pad is the previous checkpoint, drawn with the previous target's radius;
    a resumed flight can leave it behind and draw a separate start marker.
    Obstacles are read from the level itself, which already reflects rocks
    destroyed by a shockwave.
    """
    hits = []
    for obstacle in getattr(level, "obstacles", ()) or ():
        kind = getattr(obstacle, "kind", "bumper")
        _add(hits, getattr(obstacle, "center", None), getattr(obstacle, "radius", 0.0),
             OBSTACLE_GUIDES.get(kind, ROCK_GUIDE), 2)
    for pickup in pickups or ():
        if getattr(pickup, "consumed", False):
            continue
        entry = PICKUP_GUIDES.get(getattr(pickup, "kind", None))
        if entry is not None:
            _add(hits, getattr(pickup, "center", None), getattr(pickup, "radius", 0.0),
                 entry, 4)
    for hole in holes or ():
        radius = getattr(hole, "radius", 0.5)
        for center in (getattr(hole, "black_center", None),
                       getattr(hole, "white_center", None)):
            _add(hits, center, radius, HOLE_GUIDE, 3)
    target = getattr(level, "target_center", None)
    if target is not None:
        checkpoint = index < section_total - 1
        _add(hits, target, getattr(level, "target_radius", 1.0),
             CHECKPOINT_GUIDE if checkpoint else PLANET_GUIDE, 1)
    start = getattr(level, "start", None)
    pad = launch if launch is not None else start
    if index > 0 and start is not None:
        size = checkpoint_radius if checkpoint_radius is not None else start_radius
        if pad is not None and _same_point(pad, start):
            # The checkpoint the ship now launches from: one circle, one note.
            _add(hits, pad, max(start_radius, size), LAUNCH_GUIDE, 0)
        else:
            _add(hits, start, size, CHECKPOINT_GUIDE, 0)
            if pad is not None:
                _add(hits, pad, start_radius, LAUNCH_GUIDE, 0)
    elif pad is not None:
        _add(hits, pad, start_radius, LAUNCH_GUIDE, 0)
    return tuple(hits)


def find_hover(point, candidates, tolerance=0.0):
    """The candidate whose circle contains ``point`` (world metres), or None.

    Higher ``priority`` wins; among equals the point deeper inside the circle
    wins.  ``tolerance`` (metres, converted from screen pixels by the caller)
    widens every circle a little so small props stay easy to point at.
    """
    try:
        x, y = float(point[0]), float(point[1])
        margin = max(0.0, float(tolerance))
    except (TypeError, ValueError, OverflowError, IndexError, KeyError):
        return None
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(margin)):
        return None
    best, best_key = None, None
    for candidate in candidates:
        cx, cy = candidate.center
        distance = math.hypot(x - cx, y - cy)
        reach = candidate.radius + margin
        if distance > reach:
            continue
        key = (candidate.priority, -distance / max(reach, 1e-9))
        if best_key is None or key > best_key:
            best, best_key = candidate, key
    return best


__all__ = [
    "HOVER_TOLERANCE_PX", "GuideEntry", "HoverCandidate",
    "ROCK_GUIDE", "HOLE_GUIDE", "PICKUP_GUIDES", "OBSTACLE_GUIDES",
    "CHECKPOINT_GUIDE", "PLANET_GUIDE", "LAUNCH_GUIDE",
    "hover_candidates", "find_hover",
]

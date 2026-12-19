"""The key geometry of a field block, for drawing it on the map (no pygame).

block_guides(block) says what to draw so a player can see what a block does
without reading its formula, in world coordinates cut to the map:

  Push    nothing
  Pull    the line it pulls toward, dashed: x = my + c (axis x), y = mx + c (axis y)
  Swirl   its center (a, b), and a short arc with an arrowhead turning the way it pushes
  Ramp    the line where its force is zero, dashed: x = c or y = c
  Switch  its dividing line var = c, dashed, over a faint shade of the side where it works

Drawing them is scenes/block_guides_draw.py's job; keeping the geometry here
lets the tests check it directly.
"""

import math
from dataclasses import dataclass

from .config import WORLD_HALF_H, WORLD_HALF_W

BOUNDS = ((-WORLD_HALF_W, -WORLD_HALF_H), (WORLD_HALF_W, WORLD_HALF_H))
TURN_RADIUS = 1.1               # m: the Swirl arc around its center
TURN_START = 200.0              # degrees: where the arc starts
TURN_SWEEP = 250.0              # degrees: how far it goes (counterclockwise positive)


@dataclass(frozen=True)
class GuideLine:
    """A line on the map, from ``start`` to ``end`` (both on the map's edge or inside)."""
    start: tuple
    end: tuple
    dashed: bool = True


@dataclass(frozen=True)
class GuideCenter:
    """A small dot: a Swirl's center."""
    point: tuple


@dataclass(frozen=True)
class GuideTurn:
    """An arc around ``center`` from angle ``start`` turning ``sweep`` degrees, arrowhead at the end.

    Angles are in degrees from the +x axis, counterclockwise in world
    coordinates (y up); a negative sweep turns clockwise.
    """
    center: tuple
    radius: float
    start: float
    sweep: float

    def points(self, n=24):
        """``n`` world points along the arc, start to end."""
        out = []
        for k in range(n):
            angle = math.radians(self.start + self.sweep * k / (n - 1))
            out.append((self.center[0] + self.radius * math.cos(angle),
                        self.center[1] + self.radius * math.sin(angle)))
        return out


@dataclass(frozen=True)
class GuideRegion:
    """A shaded part of the map: a polygon of world points."""
    polygon: tuple


def _clip_line(point, direction, bounds=BOUNDS):
    """The part of the infinite line ``point + t * direction`` inside ``bounds``, or None.

    Liang-Barsky clipping against the map rectangle.
    """
    (x0, y0), (x1, y1) = bounds
    px_, py_ = point
    dx, dy = direction
    t_min, t_max = -math.inf, math.inf
    for p, q in ((-dx, px_ - x0), (dx, x1 - px_), (-dy, py_ - y0), (dy, y1 - py_)):
        if p == 0:
            if q < 0:
                return None             # parallel to this edge and outside it
            continue
        t = q / p
        if p < 0:
            t_min = max(t_min, t)
        else:
            t_max = min(t_max, t)
    if t_min > t_max or not math.isfinite(t_min) or not math.isfinite(t_max):
        return None
    start = (px_ + t_min * dx, py_ + t_min * dy)
    end = (px_ + t_max * dx, py_ + t_max * dy)
    if math.dist(start, end) < 1e-9:
        return None                     # it only touches a corner
    return GuideLine(start, end)


def _axis_line(var, c):
    """The line var = c (x = c is vertical, y = c horizontal), cut to the map."""
    if var == "x":
        return _clip_line((c, 0.0), (0.0, 1.0))
    return _clip_line((0.0, c), (1.0, 0.0))


def _side(var, c, above, bounds=BOUNDS):
    """The part of the map where var > c (``above``) or var < c, as a polygon; None if empty."""
    (x0, y0), (x1, y1) = bounds
    if var == "x":
        lo, hi = (max(c, x0), x1) if above else (x0, min(c, x1))
        if hi - lo <= 1e-9:
            return None
        return GuideRegion(((lo, y0), (hi, y0), (hi, y1), (lo, y1)))
    lo, hi = (max(c, y0), y1) if above else (y0, min(c, y1))
    if hi - lo <= 1e-9:
        return None
    return GuideRegion(((x0, lo), (x1, lo), (x1, hi), (x0, hi)))


def block_guides(block):
    """What to draw for ``block`` (a field_blocks.Block): a tuple of Guide* items.

    Items come in drawing order (a shade before the line on it). Lines and
    shades are cut to the map; one that misses the map is left out.
    """
    if getattr(block, "kind", None) is None:
        return ()               # a saved function or an operator group has no guides of its own
    p, o = block.params, block.options
    kind = block.kind
    out = []
    if kind == "pull":
        if o["axis"] == "y":            # y = m x + c
            out.append(_clip_line((0.0, p["c"]), (1.0, p["m"])))
        else:                           # x = m y + c
            out.append(_clip_line((p["c"], 0.0), (p["m"], 1.0)))
    elif kind == "swirl":
        center = (p["a"], p["b"])
        sign = 1.0 if o["direction"] == "ccw" else -1.0
        start = TURN_START if sign > 0 else TURN_START + TURN_SWEEP
        out += [GuideCenter(center), GuideTurn(center, TURN_RADIUS, start, sign * TURN_SWEEP)]
    elif kind == "ramp":
        out.append(_axis_line(o["var"], p["c"]))
    elif kind == "switch":
        out += [_side(o["var"], p["c"], o["side"] == "above"), _axis_line(o["var"], p["c"])]
    return tuple(item for item in out if item is not None)


__all__ = ["BOUNDS", "GuideCenter", "GuideLine", "GuideRegion", "GuideTurn", "block_guides"]

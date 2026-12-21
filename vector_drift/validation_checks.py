"""Geometric checks for the Procedural Level Validator."""

from __future__ import annotations

import math

from . import config
from .data import SHIPS
from .physics import segment_hits_circle
from .validation_grid import _inflated, _reachable
from .validation_report import _check


def _endpoint_checks(level, preset, checks):
    start, target = level.start, level.target_center
    in_bounds = (abs(start[0]) <= config.WORLD_HALF_W and
                 abs(start[1]) <= config.WORLD_HALF_H and
                 abs(target[0]) <= config.WORLD_HALF_W and
                 abs(target[1]) <= config.WORLD_HALF_H)
    _check(checks, "endpoints_in_bounds", in_bounds, "error",
           "start/target lie inside the default world bounds" if in_bounds
           else "start/target out of the default world bounds")

    minimum = getattr(preset, "min_start_target_dist", 10.0)
    dist = math.dist(start, target)
    _check(checks, "endpoint_distance", dist >= minimum - 1e-9, "error",
           f"start->target distance {dist:.2f} m (minimum {minimum:.2f})",
           distance=dist, minimum=minimum)


def _grid_checks(level, obstacles, checks, expect_blocked=False):
    start, target = level.start, level.target_center
    reachable, _ = _reachable(level, obstacles, start, target)
    if expect_blocked:
        _check(checks, "path_exists", not reachable, "info",
               "the target is sealed: no plain path exists (by design)"
               if not reachable else
               "the target is reachable without any pickup (ring not sealed)")
        return
    _check(checks, "path_exists", reachable, "error",
           "a flight path exists from start to target" if reachable
           else "no path from start to target (everything is blocked)")


def _route_checks(level, route, segments, checks, module=None):
    if not segments:
        return
    hull = SHIPS.get(level.ship_id, SHIPS["ship01"]).hull_radius
    inflated = _inflated(level.obstacles, hull)
    # The bomb module's final leg runs through the sealed ring by design; it
    # only clears after a shockwave blast, which the bomb checks verify.
    legs = list(segments)
    check_legs = legs[:-1] if module == "bomb" else legs
    clear = True
    hit = None
    for a, b in check_legs:
        for center, radius in inflated:
            if segment_hits_circle(a, b, center, radius):
                clear = False
                hit = (a, b, center)
                break
        if not clear:
            break
    _check(checks, "route_clear", clear, "error",
           "the intended route legs are clear of obstacles" if clear
           else f"the intended route passes through an obstacle at {hit[2]}",
           hit=hit)


def _required_pickup_checks(level, preset, checks):
    kinds = tuple(getattr(preset, "required_pickup_kinds", ()) or ())
    if not kinds:
        return
    start = level.start
    for kind in kinds:
        matching = [p for p in level.pickups if getattr(p, "kind", None) == kind]
        if not matching:
            _check(checks, "required_pickup_present", False, "error",
                   f"level requires a {kind!r} pickup but none was placed",
                   kind=kind)
            continue
        reachable = False
        for pickup in matching:
            ok, _ = _reachable(level, level.obstacles, start, pickup.center,
                               nearest=False)
            if ok:
                reachable = True
                break
        _check(checks, "required_pickup_reachable", reachable, "error",
               f"at least one {kind!r} pickup is reachable from the start"
               if reachable
               else f"no {kind!r} pickup is reachable from the start",
               kind=kind, count=len(matching))


def _bomb_checks(level, checks):
    """The bomb module: a reachable shockwave must open the ring."""
    shockwaves = [p for p in level.pickups if getattr(p, "kind", None) == "shockwave"]
    if not shockwaves:
        return  # presence already reported by required_pickup_present
    from .pickups import SHOCKWAVE_BLAST_RADIUS, obstacles_hit_by_blast

    target = level.target_center

    # Pick the first shockwave whose blast opens the route to the target.
    opened = False
    destroyed_count = 0
    for pickup in shockwaves:
        survivors, destroyed = obstacles_hit_by_blast(
            pickup.center, SHOCKWAVE_BLAST_RADIUS, level.obstacles)
        blast_opens, _ = _reachable(level, survivors,
                                    pickup.center, target)
        if blast_opens:
            opened = True
            destroyed_count = len(destroyed)
            break
    _check(checks, "path_opens_after_blast", opened, "error",
           f"blasting a shockwave opens the route to the target "
           f"({destroyed_count} obstacle(s) destroyed)" if opened
           else "no shockwave blast opens a path to the target",
           destroyed=destroyed_count)


def _finite_center(value):
    """A finite (x, y) float pair, or None when ``value`` is not one."""
    if isinstance(value, (str, bytes, bytearray)):
        return None
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, OverflowError, IndexError, KeyError):
        return None
    return (x, y) if math.isfinite(x) and math.isfinite(y) else None


def _wormhole_checks(level, walls, teleports, checks):
    hull = SHIPS.get(level.ship_id, SHIPS["ship01"]).hull_radius
    # 1) Every wall seals the world span it crosses.
    sealed_all = True
    details = []
    for axis, fixed, lo, hi in walls:
        intervals = []
        for ob in level.obstacles:
            if axis == "v":
                d = abs(ob.center[0] - fixed)
            else:
                d = abs(ob.center[1] - fixed)
            reach = ob.radius + hull
            if d < reach:
                half = math.sqrt(max(0.0, reach * reach - d * d))
                if axis == "v":
                    intervals.append((ob.center[1] - half, ob.center[1] + half))
                else:
                    intervals.append((ob.center[0] - half, ob.center[0] + half))
        intervals.sort()
        cursor = lo
        covered = True
        for a, b in intervals:
            if a > cursor + 1e-9:
                covered = False
                break
            cursor = max(cursor, b)
        covered = covered and cursor >= hi - 1e-9
        sealed_all = sealed_all and covered
        details.append({"wall": fixed, "axis": axis, "sealed": covered})
    _check(checks, "walls_sealed", sealed_all, "error",
           "every wormhole gate is sealed by bumper rocks" if sealed_all
           else "a wormhole gate has a gap the ship can fly through",
           walls=details)

    # 2) Holes are inside the world and usable (not buried in rock).
    holes_ok = True
    hole_details = []
    for index, entry in enumerate(teleports):
        # HoleSpec objects expose black_center/white_center; place_holes()
        # emits (black, white, radius) and 2-tuples are the documented form.
        black = getattr(entry, "black_center", None)
        white = getattr(entry, "white_center", None)
        if black is None and white is None:
            try:
                black, white = entry[0], entry[1]
            except (TypeError, IndexError, KeyError):
                black = white = None
        black = _finite_center(black)
        white = _finite_center(white)
        if black is None or white is None:
            holes_ok = False
            hole_details.append({"entry": index,
                                 "issue": "malformed or non-finite hole"})
            continue
        for point in (black, white):
            if (abs(point[0]) > config.WORLD_HALF_W or
                    abs(point[1]) > config.WORLD_HALF_H):
                holes_ok = False
                hole_details.append({"point": point, "issue": "out of bounds"})
                continue
            buried = any(math.dist(point, ob.center) < ob.radius + hull - 1e-9
                         for ob in level.obstacles)
            if buried:
                holes_ok = False
                hole_details.append({"point": point, "issue": "buried in rock"})
        if math.dist(black, white) < 0.4:
            holes_ok = False
            hole_details.append({"black": black, "white": white,
                                 "issue": "holes too close together"})
    _check(checks, "holes_valid", holes_ok, "error",
           "wormhole pairs are placed on free ground" if holes_ok
           else "a wormhole pair is unusable (out of bounds or buried)",
           holes=hole_details)


__all__ = [
    "_endpoint_checks", "_grid_checks", "_route_checks",
    "_required_pickup_checks", "_bomb_checks", "_wormhole_checks",
]

"""Procedural generation modules for the random drift levels.

Every module builds a :class:`GeneratedLayout`: the frozen ``LevelSpec`` plus
the data the validator needs (the intended flight route, its legs, the
required pickups and any teleports).  Modules are selected by the preset's
``generator`` field:

* ``"corridor"`` -- the original hidden-waypoint route (Random Drift I/II).
* ``"wormhole_network"`` -- sealed bumper walls; each gate is a black/white
  hole pair, so the level is only solvable by chaining the wormholes.
* ``"maze"`` -- a perfect maze (plus a braid of extra loops) whose walls are
  bumper rocks; the entrance and exit are the start and the target.
* ``"switchback"`` -- a snake corridor: alternating sealed bumper walls, each
  with a single gap, so the route zig-zags through them.
* ``"ring"`` -- the planet wrapped in a sealed bumper ring with one or two
  gates; the route enters through a gate.
* ``"extreme_time"`` -- a winding slalom against a very tight time limit, with
  extra-time pickups on the route.
* ``"bomb"`` -- the target is sealed by a bumper ring that only a shockwave
  pickup can open; the shockwave is a required pickup (the blast door theme).

Pure logic (no pygame); everything runs off the seeded ``rng`` so a seed always
reproduces the same layout.  Tunables live in ``level_presets.py``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from . import config
from .data import HoleSpec, LevelSpec, ObstacleSpec, PickupSpec, SHIPS
from .random_level_rules import _rand_point


@dataclass(frozen=True)
class GeneratedLayout:
    """One generated level plus the metadata the validator needs."""

    level: LevelSpec
    module: str
    route: tuple                 # flight waypoints, in traversal order
    segments: tuple              # the individual flight legs ((a, b), ...)
    required_pickups: tuple = ()  # pickup kinds the route must collect
    teleports: tuple = ()        # (black, white) hole pairs used by the route
    walls: tuple = ()            # (axis, fixed, lo, hi) wormhole gates


# --------------------------------------------------------------- helpers
def _clamp(value, lo, hi):
    return max(lo, min(hi, value))


def _peers(obstacles):
    return [(o.center, o.radius) for o in obstacles]


# ------------------------------------------------------------- corridor
def generate_corridor_layout(rng, preset):
    """Original hidden-waypoint corridor builder (Random Drift I/II)."""
    from . import random_level as rl

    start, target = rl.sample_endpoints(rng, preset)
    hidden = rl.sample_hidden_points(rng, preset=preset)
    ordered, segments = rl.build_corridor(start, hidden, target, rng)
    obstacles = rl.place_obstacles(rng, segments, start, target, preset=preset)
    pickups = rl.place_pickups(rng, segments, start, target,
                               placed=_peers(obstacles), preset=preset)
    peers = _peers(obstacles) + [(p.center, p.radius) for p in pickups]
    holes = rl.place_holes(rng, segments, start, target, placed=peers,
                           preset=preset)
    level = rl._make_spec(start, target, obstacles, preset, pickups, holes)
    return GeneratedLayout(
        level=level,
        module="corridor",
        route=tuple(ordered),
        segments=tuple((tuple(a), tuple(b)) for a, b in segments),
        required_pickups=tuple(getattr(preset, "required_pickup_kinds", ())),
    )


# ------------------------------------------------------- extreme time
def _slalom_route(start, target, count, rng):
    """A winding route: waypoints alternate on either side of the
    start -> target line, forcing sharp turns."""
    sx, sy = start
    tx, ty = target
    dx, dy = tx - sx, ty - sy
    dist = math.hypot(dx, dy) or 1.0
    ux, uy = dx / dist, dy / dist
    px_, py_ = -uy, ux
    amp = min(2.2, dist * 0.16)
    points = [start]
    for i in range(1, count + 1):
        t = i / (count + 1)
        side = 1.0 if i % 2 else -1.0
        offset = side * amp * rng.uniform(0.75, 1.0)
        x = _clamp(sx + dx * t + px_ * offset,
                   -config.WORLD_HALF_W + 0.6, config.WORLD_HALF_W - 0.6)
        y = _clamp(sy + dy * t + py_ * offset,
                   -config.WORLD_HALF_H + 0.6, config.WORLD_HALF_H - 0.6)
        points.append((x, y))
    points.append(target)
    return points


def generate_extreme_time_layout(rng, preset):
    """The corridor builder tuned to a tight slalom: sharp turns, extra-time
    pickups on the route and a very short time limit."""
    from . import random_level as rl

    start, target = rl.sample_endpoints(rng, preset)
    count = preset.num_hidden_points or 5
    route = tuple(_slalom_route(start, target, count, rng))
    segments = tuple(zip(route[:-1], route[1:]))
    obstacles = rl.place_obstacles(rng, segments, start, target, preset=preset)
    pickups = rl.place_pickups(rng, segments, start, target,
                               placed=_peers(obstacles), preset=preset)
    peers = _peers(obstacles) + [(p.center, p.radius) for p in pickups]
    holes = rl.place_holes(rng, segments, start, target, placed=peers,
                           preset=preset)
    level = rl._make_spec(start, target, obstacles, preset, pickups, holes)
    return GeneratedLayout(
        level=level,
        module="extreme_time",
        route=route,
        segments=segments,
        required_pickups=tuple(getattr(preset, "required_pickup_kinds", ())),
    )


# -------------------------------------------------------- wormhole network
def _sample_horizontal(rng, preset):
    """Endpoints split along x so vertical wormhole gates fit between them."""
    best = None
    for _ in range(preset.max_endpoint_attempts):
        start = _rand_point(rng, preset.endpoint_margin)
        target = _rand_point(rng, preset.endpoint_margin)
        span = abs(target[0] - start[0])
        if span >= preset.min_start_target_dist:
            return start, target
        if best is None or span > abs(best[1][0] - best[0][0]):
            best = (start, target)
    start, target = best
    if abs(target[0] - start[0]) < 9.6:
        start, target = (-8.5, 0.0), (8.5, 0.0)   # guaranteed split fallback
    if math.dist(start, target) < preset.min_start_target_dist:
        # The wall split is fine but the preset wants its own minimum
        # separation: widen the fallback (inside the endpoint margin) instead
        # of returning a pair the validator rejects.
        half = min(config.WORLD_HALF_W - preset.endpoint_margin,
                   max(8.5, preset.min_start_target_dist / 2 + 0.25))
        start, target = (-half, 0.0), (half, 0.0)
    if start[0] > target[0]:
        start, target = target, start
    return start, target


def generate_wormhole_network_layout(rng, preset):
    """Sealed bumper walls crossed only by chained black/white hole pairs."""
    from . import random_level as rl

    start, target = _sample_horizontal(rng, preset)
    sx, sy = start
    tx, ty = target
    span = tx - sx
    if abs(span) >= 13.0:
        n_walls = 3
    elif abs(span) >= 9.6:
        n_walls = 2
    else:
        n_walls = 1
    spacing = abs(span) / (n_walls + 1)
    direction = 1.0 if span >= 0 else -1.0
    offset = min(max(0.30 * spacing, 1.35), 0.38 * spacing)

    walls = [sx + span * (k + 1) / (n_walls + 1) for k in range(n_walls)]
    wall_obstacles = []
    wall_r = 0.72
    wall_gap = 1.28   # < 2 * (0.72 + hull): walls are sealed
    for wx in walls:
        y = -config.WORLD_HALF_H
        end = config.WORLD_HALF_H
        while y < end - 1e-9:
            wall_obstacles.append(ObstacleSpec(center=(wx, y), radius=wall_r,
                                               restitution=preset.restitution))
            y += wall_gap
        wall_obstacles.append(ObstacleSpec(center=(wx, end), radius=wall_r,
                                           restitution=preset.restitution))

    holes = []
    route = [start]
    for i, wx in enumerate(walls):
        black_y = _clamp(sy + (ty - sy) * (i + 1) / (n_walls + 1)
                         + rng.uniform(-1.4, 1.4), -6.6, 6.6)
        offset_y = rng.uniform(1.8, 3.4) * rng.choice((-1.0, 1.0))
        white_y = _clamp(black_y + offset_y, -6.6, 6.6)
        if abs(white_y - black_y) < 1.0:
            white_y = _clamp(black_y - 2.0 * (1.0 if black_y >= 0.0 else -1.0),
                             -6.6, 6.6)
        black = (wx - direction * offset, black_y)
        white = (wx + direction * offset, white_y)
        holes.append(HoleSpec(black, white, radius=0.5))
        route.append(black)
        route.append(white)
    route.append(target)

    # Flight legs (the teleports themselves are not flown).
    legs = [(start, holes[0].black_center)]
    for i in range(len(holes) - 1):
        legs.append((holes[i].white_center, holes[i + 1].black_center))
    legs.append((holes[-1].white_center, target))
    segments = tuple(legs)

    # A few free rocks that avoid the flight legs, to keep the wild feel.
    peers = _peers(wall_obstacles)
    peers.extend((h.black_center, h.radius) for h in holes)
    peers.extend((h.white_center, h.radius) for h in holes)
    extra = rl.place_obstacles(rng, segments, start, target, preset=preset,
                               placed=peers)
    obstacles = tuple(wall_obstacles) + tuple(extra)

    peers = _peers(obstacles)
    peers.extend((h.black_center, h.radius) for h in holes)
    peers.extend((h.white_center, h.radius) for h in holes)
    pickups = rl.place_pickups(rng, segments, start, target, placed=peers,
                               preset=preset)

    level = rl._make_spec(start, target, obstacles, preset, pickups,
                           tuple(holes))
    wall_specs = tuple(("v", wx, -config.WORLD_HALF_H, config.WORLD_HALF_H)
                       for wx in walls)
    return GeneratedLayout(
        level=level,
        module="wormhole_network",
        route=tuple(route),
        segments=segments,
        required_pickups=tuple(getattr(preset, "required_pickup_kinds", ())),
        teleports=tuple((h.black_center, h.white_center) for h in holes),
        walls=wall_specs,
    )


# ----------------------------------------------------------------- maze
def _cell_center(col, row, cell, x0, y0):
    return (x0 + (col + 0.5) * cell, y0 + (row + 0.5) * cell)


def generate_maze_layout(rng, preset):
    """A sealed maze: bumper rocks along every wall, one guaranteed route."""
    cell = 3.0
    cols, rows = 6, 5
    x0 = -cell * cols / 2.0
    y0 = -cell * rows / 2.0

    # Randomized depth-first search (perfect maze) over the cell grid.
    walls_v = {(i, j) for i in range(1, cols) for j in range(rows)}   # (col, row) left of cell (i, j)
    walls_h = {(i, j) for i in range(cols) for j in range(1, rows)}   # (col, row) below cell (i, j)
    visited = {(0, 0)}
    stack = [(0, 0)]
    while stack:
        col, row = stack[-1]
        neighbours = []
        if col > 0 and (col - 1, row) not in visited:
            neighbours.append((col - 1, row, "v", (col, row)))
        if col < cols - 1 and (col + 1, row) not in visited:
            neighbours.append((col + 1, row, "v", (col + 1, row)))
        if row > 0 and (col, row - 1) not in visited:
            neighbours.append((col, row - 1, "h", (col, row)))
        if row < rows - 1 and (col, row + 1) not in visited:
            neighbours.append((col, row + 1, "h", (col, row + 1)))
        if not neighbours:
            stack.pop()
            continue
        ncol, nrow, axis, wall = rng.choice(neighbours)
        if axis == "v":
            walls_v.discard(wall)
        else:
            walls_h.discard(wall)
        visited.add((ncol, nrow))
        stack.append((ncol, nrow))

    # Braid: knock out a few extra walls so the maze has loops (it is far more
    # forgiving than a single dead-end corridor, but no less sealed).
    rest_v = sorted(walls_v)
    rest_h = sorted(walls_h)
    rng.shuffle(rest_v)
    rng.shuffle(rest_h)
    for wall in rest_v[:max(1, len(rest_v) // 5)]:
        walls_v.discard(wall)
    for wall in rest_h[:max(1, len(rest_h) // 5)]:
        walls_h.discard(wall)

    # Shortest path entrance -> exit (BFS, deterministic order).
    def neighbours_of(cell_key):
        col, row = cell_key
        out = []
        if (col, row) not in walls_v:
            if col > 0:
                out.append((col - 1, row))
        if (col + 1, row) not in walls_v:
            if col < cols - 1:
                out.append((col + 1, row))
        if (col, row) not in walls_h:
            if row > 0:
                out.append((col, row - 1))
        if (col, row + 1) not in walls_h:
            if row < rows - 1:
                out.append((col, row + 1))
        return out

    from collections import deque

    prev = {(0, 0): None}
    queue = deque([(0, 0)])
    goal = (cols - 1, rows - 1)
    while queue:
        cur = queue.popleft()
        if cur == goal:
            break
        for nxt in neighbours_of(cur):
            if nxt not in prev:
                prev[nxt] = cur
                queue.append(nxt)
    if goal not in prev:
        raise RuntimeError("maze generation produced an unsolvable layout")
    path = []
    cur = goal
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    path.reverse()
    route = tuple(_cell_center(col, row, cell, x0, y0) for col, row in path)
    segments = tuple(zip(route[:-1], route[1:]))

    # Bumper rocks along every wall segment (gap < ship diameter -> sealed).
    wall_r = 0.6
    step = 1.3
    obstacles = []

    def _discs_along(axis, fixed, lo, hi):
        positions = []
        t = 0.0
        while t <= hi - lo:
            positions.append(t)
            t += step
        if hi - lo - (positions[-1] if positions else 0.0) > 0.8:
            positions.append(hi - lo)
        for t in positions:
            if axis == "v":
                center = (fixed, lo + t)
            else:
                center = (lo + t, fixed)
            obstacles.append(ObstacleSpec(center=center, radius=wall_r,
                                          restitution=preset.restitution))

    for i, j in sorted(walls_v):
        wx = x0 + i * cell
        _discs_along("v", wx, y0 + j * cell, y0 + (j + 1) * cell)
    for i, j in sorted(walls_h):
        wy = y0 + j * cell
        _discs_along("h", wy, x0 + i * cell, x0 + (i + 1) * cell)
    # Perimeter: the y edges are the world bound; seal the x edges with walls.
    _discs_along("v", x0, y0, y0 + rows * cell)
    _discs_along("v", x0 + cols * cell, y0, y0 + rows * cell)

    start = _cell_center(0, 0, cell, x0, y0)
    target = _cell_center(cols - 1, rows - 1, cell, x0, y0)

    from . import random_level as rl

    peers = _peers(obstacles)
    pickups = rl.place_pickups(rng, segments, start, target, placed=peers,
                               preset=preset)
    level = rl._make_spec(start, target, tuple(obstacles), preset, pickups, ())
    return GeneratedLayout(
        level=level,
        module="maze",
        route=route,
        segments=segments,
        required_pickups=tuple(getattr(preset, "required_pickup_kinds", ())),
    )


# ----------------------------------------------------------- switchback
_SWITCHBACK_GAP_HALF = 1.5    # free half-gap in a wall: the route's opening
_SWITCHBACK_ROCK = 0.6        # radius of the wall rocks
_SWITCHBACK_MARGIN = 0.3      # extra clearance between a wall end and the gap


def _wall_line(wx, edge, end, preset, radius=0.6, spacing=1.3):
    """Bumper rocks from the world ``edge`` to ``end``, sealed at both ends.

    The first center sits exactly on the world edge (half the rock pokes out,
    so nothing slips around it) and a final rock is added exactly at ``end``
    when the regular spacing would leave a gap wider than 0.5 m.  The edge
    itself is always in range, so the returned line is never empty.
    """
    step = 1.0 if end >= edge else -1.0
    rocks = []
    y = edge
    while (y - end) * step <= 1e-9:
        rocks.append(ObstacleSpec(center=(wx, y), radius=radius,
                                  restitution=preset.restitution))
        y += step * spacing
    if abs(end - rocks[-1].center[1]) > 0.5:
        rocks.append(ObstacleSpec(center=(wx, end), radius=radius,
                                  restitution=preset.restitution))
    return rocks


def generate_switchback_layout(rng, preset):
    """A snake of alternating sealed walls, each with one gap."""
    from . import random_level as rl

    direction = rng.choice((1.0, -1.0))
    start = (-8.4 * direction, rng.uniform(-5.0, 5.0))
    target = (8.4 * direction, rng.uniform(-5.0, 5.0))
    for _ in range(preset.max_endpoint_attempts):
        if math.dist(start, target) >= preset.min_start_target_dist:
            break
        start = (-8.4 * direction, rng.uniform(-5.0, 5.0))
        target = (8.4 * direction, rng.uniform(-5.0, 5.0))
    if math.dist(start, target) < preset.min_start_target_dist:
        start, target = (-8.4 * direction, 0.0), (8.4 * direction, 0.0)

    n_walls = rng.randint(2, 3)
    wall_xs = [start[0] + (target[0] - start[0]) * (k + 1) / (n_walls + 1)
               for k in range(n_walls)]
    gap_ys = []
    wall_obstacles = []
    for k, wx in enumerate(wall_xs):
        gap_y = _clamp(
            rng.uniform(2.2, 4.6) * (1.0 if k % 2 == 0 else -1.0)
            + rng.uniform(-0.4, 0.4), -5.2, 5.2)
        gap_ys.append(gap_y)
        # The free half-gap is _SWITCHBACK_GAP_HALF: the rocks themselves stay
        # clear of it, and one more margin keeps the legs between two gaps off
        # the far wall's end rock (a center exactly on the boundary clipped the
        # route on steep gap-to-gap legs).
        wall_end = _SWITCHBACK_GAP_HALF + _SWITCHBACK_ROCK + _SWITCHBACK_MARGIN
        if gap_y > 0.0:
            wall_obstacles.extend(_wall_line(wx, -config.WORLD_HALF_H,
                                             gap_y - wall_end, preset,
                                             radius=_SWITCHBACK_ROCK))
        else:
            wall_obstacles.extend(_wall_line(wx, config.WORLD_HALF_H,
                                             gap_y + wall_end, preset,
                                             radius=_SWITCHBACK_ROCK))

    route = [start, *((wx, gy) for wx, gy in zip(wall_xs, gap_ys)), target]
    segments = tuple(zip(route[:-1], route[1:]))
    wall_peers = _peers(wall_obstacles)
    free = rl.place_obstacles(rng, segments, start, target,
                              preset=preset, placed=wall_peers)
    pickups = rl.place_pickups(rng, segments, start, target,
                               placed=wall_peers + _peers(free), preset=preset)
    level = rl._make_spec(start, target, tuple(wall_obstacles) + free,
                           preset, pickups, ())
    return GeneratedLayout(
        level=level,
        module="switchback",
        route=tuple(route),
        segments=segments,
        required_pickups=tuple(getattr(preset, "required_pickup_kinds", ())),
    )


# ----------------------------------------------------------------- ring
_RING_ARC_STEP = math.pi / 6.0   # waypoint spacing of a route around a ring


def _angular_gap(a, b):
    """Smallest absolute angle between two directions (radians)."""
    return abs((a - b + math.pi) % (2.0 * math.pi) - math.pi)


def _angle_to(center, point):
    """Direction of ``point`` seen from ``center`` (radians)."""
    return math.atan2(point[1] - center[1], point[0] - center[0])


def _around_ring(start, end, target, ring_r, rock_r, hull):
    """Waypoints from ``start`` to ``end`` that skirt a rock ring.

    A straight leg is kept when it clears the rocks (the ring radius plus the
    rock and hull radii).  Otherwise -- and always for an ``end`` on the ring,
    which lies inside that clearance -- the route follows the shorter arc just
    outside the ring, then goes radially to ``end``.  ``end`` may lie on the
    ring (a gate) or outside it (a pickup).
    """
    from .physics_core import segment_hits_circle

    clearance = ring_r + rock_r + hull + 0.15

    def clear(a, b):
        return not segment_hits_circle(a, b, target, clearance)

    if clear(start, end):
        return [start, end]
    a_from = _angle_to(target, start)
    a_to = _angle_to(target, end)
    delta = (a_to - a_from + math.pi) % (2.0 * math.pi) - math.pi
    radius = ring_r + rock_r + hull + 0.6
    steps = max(1, math.ceil(abs(delta) / _RING_ARC_STEP))
    points = [start]
    for i in range(steps + 1):
        angle = a_from + delta * i / steps
        points.append((target[0] + radius * math.cos(angle),
                       target[1] + radius * math.sin(angle)))
    points.append(end)
    return points


def generate_ring_layout(rng, preset):
    """The planet surrounded by a sealed bumper ring with one or two gates."""
    from . import random_level as rl

    target = (rng.uniform(-1.5, 1.5), rng.uniform(-1.0, 1.0))
    ring_r = rng.uniform(3.0, 4.0)
    gap_count = rng.choice((1, 1, 2))
    # The gates sit anywhere on the ring, independent of the start: keeping
    # them on the start's side turned the theme into a straight line through
    # the opening.
    gap_angles = [rng.uniform(0.0, 2.0 * math.pi)]
    if gap_count == 2:
        gap_angles.append(gap_angles[0] + math.pi + rng.uniform(-0.6, 0.6))

    margin = 0.8
    start = None
    for _ in range(preset.max_endpoint_attempts):
        angle = rng.uniform(0.0, 2.0 * math.pi)
        distance = ring_r + rng.uniform(3.5, 5.5)
        start = (
            _clamp(target[0] + distance * math.cos(angle),
                   -config.WORLD_HALF_W + margin, config.WORLD_HALF_W - margin),
            _clamp(target[1] + distance * math.sin(angle),
                   -config.WORLD_HALF_H + margin, config.WORLD_HALF_H - margin),
        )
        if math.dist(start, target) >= preset.min_start_target_dist:
            break
    if start is None or math.dist(start, target) < preset.min_start_target_dist:
        target = (0.0, 0.0)
        ring_r = 3.2
        start = (-8.4, 0.0)
        # The fallback start is fixed, but the gates stay random: no rotating
        # them onto the start side.
        gap_angles = [rng.uniform(0.0, 2.0 * math.pi)]
        if gap_count == 2:
            gap_angles.append(gap_angles[0] + math.pi + rng.uniform(-0.6, 0.6))

    gap_half_angle = math.asin(min(1.0, 1.5 / ring_r))
    count = max(10, math.ceil(2.0 * math.pi * ring_r / 1.3))
    rock_r = 0.65
    ring_obstacles = []
    for k in range(count):
        angle = 2.0 * math.pi * k / count
        if any(_angular_gap(angle, gap) < gap_half_angle
               for gap in gap_angles):
            continue
        ring_obstacles.append(ObstacleSpec(
            center=(target[0] + ring_r * math.cos(angle),
                    target[1] + ring_r * math.sin(angle)),
            radius=rock_r, restitution=preset.restitution))

    # The intended route enters through the gate nearest the start (the other
    # gate, when there is one, stays a second opening).
    start_angle = _angle_to(target, start)
    gate_angle = min(gap_angles, key=lambda gap: _angular_gap(gap, start_angle))
    gap_center = (target[0] + ring_r * math.cos(gate_angle),
                  target[1] + ring_r * math.sin(gate_angle))
    hull = SHIPS.get(preset.ship_id, SHIPS["ship01"]).hull_radius
    approach = _around_ring(start, gap_center, target, ring_r, rock_r, hull)
    route = tuple(approach) + (target,)
    segments = tuple(zip(route[:-1], route[1:]))
    ring_peers = _peers(ring_obstacles)
    free = rl.place_obstacles(rng, segments, start, target,
                              preset=preset, placed=ring_peers)
    pickups = rl.place_pickups(rng, segments, start, target,
                               placed=ring_peers + _peers(free), preset=preset)
    level = rl._make_spec(start, target, tuple(ring_obstacles) + free,
                          preset, pickups, ())
    return GeneratedLayout(
        level=level,
        module="ring",
        route=route,
        segments=segments,
        required_pickups=tuple(getattr(preset, "required_pickup_kinds", ())),
    )


# ----------------------------------------------------------------- bomb
_BOMB_ROCK_R = 0.75
_BOMB_RING_STEP = 1.3


def _bomb_ring(target, ring_r, preset):
    """The sealed bumper ring around the target."""
    count = max(10, math.ceil(2.0 * math.pi * ring_r / _BOMB_RING_STEP))
    return [ObstacleSpec(
        center=(target[0] + ring_r * math.cos(2.0 * math.pi * k / count),
                target[1] + ring_r * math.sin(2.0 * math.pi * k / count)),
        radius=_BOMB_ROCK_R, restitution=preset.restitution)
        for k in range(count)]


def _bomb_blast_hits(center, obstacles):
    """How many obstacles a shockwave at ``center`` would destroy."""
    from .pickups import SHOCKWAVE_BLAST_RADIUS, obstacles_hit_by_blast
    return len(obstacles_hit_by_blast(center, SHOCKWAVE_BLAST_RADIUS, obstacles)[1])


def _sample_bomb_endpoints(rng, preset, ring_r):
    """Sample (start, target) with the start outside the blast ring."""
    minimum = max(preset.min_start_target_dist, ring_r + 2.0)
    for _ in range(preset.max_endpoint_attempts * 2):
        target = (rng.uniform(-5.0, 5.0), rng.uniform(-3.0, 3.0))
        start = _rand_point(rng, preset.endpoint_margin)
        if math.dist(start, target) >= minimum:
            return start, target
    # The fixed fallback is 13.5 m apart, always more than ``minimum``.
    return (-8.5, 0.0), (5.0, 0.0)


def _place_bomb_shockwave(rng, target, ring_r, obstacles, start, preset):
    """A shockwave anywhere outside the ring that surely blasts it open.

    Placing it on the start -> target line made the theme a straight shot, so
    the angle is drawn from the full circle.  The distance from the ring is
    kept in the band where the 3 m blast still destroys ring rocks, and the
    pickup stays inside the world and away from the start pad.
    """
    margin = 0.7
    for _ in range(preset.max_place_attempts):
        angle = rng.uniform(0.0, 2.0 * math.pi)
        reach = ring_r + rng.uniform(2.0, 2.7)
        center = (target[0] + reach * math.cos(angle),
                  target[1] + reach * math.sin(angle))
        if (abs(center[0]) > config.WORLD_HALF_W - margin or
                abs(center[1]) > config.WORLD_HALF_H - margin):
            continue
        if math.dist(center, start) < 2.5:
            continue
        if _bomb_blast_hits(center, obstacles) == 0:
            continue
        return center
    # Deterministic last resort: at this distance the nearest ring rock is at
    # most sqrt(reach^2 + spacing^2) < blast + rock, so any in-world point
    # still blasts; pick the one farthest from the start.
    best = None
    for k in range(72):
        angle = 2.0 * math.pi * k / 72
        center = (target[0] + (ring_r + 2.4) * math.cos(angle),
                  target[1] + (ring_r + 2.4) * math.sin(angle))
        if (abs(center[0]) > config.WORLD_HALF_W - margin or
                abs(center[1]) > config.WORLD_HALF_H - margin):
            continue
        if best is None or math.dist(center, start) > math.dist(best, start):
            best = center
    if best is not None:
        return best
    raise RuntimeError("could not place a shockwave that blasts the ring")


def generate_bomb_layout(rng, preset):
    """The target sealed by a bumper ring; a shockwave pickup opens it."""
    from . import random_level as rl

    ring_r = rng.uniform(2.7, 3.5)
    start, target = _sample_bomb_endpoints(rng, preset, ring_r)
    obstacles = _bomb_ring(target, ring_r, preset)
    shock_center = _place_bomb_shockwave(rng, target, ring_r, obstacles,
                                        start, preset)
    pickups = [PickupSpec(center=shock_center, radius=0.5, kind="shockwave")]

    hull = SHIPS.get(preset.ship_id, SHIPS["ship01"]).hull_radius
    approach = _around_ring(start, shock_center, target, ring_r,
                            _BOMB_ROCK_R, hull)
    route = tuple(approach) + (target,)
    segments = tuple(zip(route[:-1], route[1:]))
    approach_segments = segments[:-1]

    # Scatter a few rocks away from the route for texture.
    peers = _peers(obstacles) + [(shock_center, 0.5)]
    extra = rl.place_obstacles(rng, approach_segments, start, target,
                               preset=preset, placed=peers)
    obstacles.extend(extra)

    peers = _peers(obstacles) + [(p.center, p.radius) for p in pickups]
    # Extra pickups only on the approach (inside the ring is a dead zone
    # until the ring is blasted).
    extra_pickups = rl.place_pickups(rng, approach_segments, start, target,
                                     placed=peers, preset=preset)
    pickups.extend(extra_pickups)

    level = rl._make_spec(start, target, tuple(obstacles), preset,
                           tuple(pickups), ())
    return GeneratedLayout(
        level=level,
        module="bomb",
        route=route,
        segments=segments,
        required_pickups=("shockwave",),
    )


# ------------------------------------------------------------- dispatch
GENERATORS = {
    "corridor": generate_corridor_layout,
    "extreme_time": generate_extreme_time_layout,
    "wormhole_network": generate_wormhole_network_layout,
    "maze": generate_maze_layout,
    "switchback": generate_switchback_layout,
    "ring": generate_ring_layout,
    "bomb": generate_bomb_layout,
}


def generate_layout(seed, preset):
    """Build one layout for ``preset`` (after its template is chosen).

    Applies the module's own retry policy and falls back to an obstacle-free
    layout when the attempts are exhausted, so callers always get a level.
    """
    from .random_level import _choose_template

    rng = random.Random(seed)
    preset = _choose_template(preset, rng)
    module = getattr(preset, "generator", "corridor")
    generator = GENERATORS.get(module)
    if generator is None:
        raise ValueError(f"Unknown level generator module {module!r}")

    for _ in range(max(1, preset.max_level_attempts)):
        try:
            layout = generator(rng, preset)
        except RuntimeError:
            continue
        if layout is not None:
            return layout

    from . import random_level as rl

    # Last resort: an obstacle-free corridor is always solvable.
    fallback_seed = random.Random(rng.random()).randrange(2 ** 31)
    start, target = rl.sample_endpoints(random.Random(fallback_seed), preset)
    level = rl._make_spec(start, target, (), preset)
    return GeneratedLayout(
        level=level,
        module=module,
        route=(start, target),
        segments=((start, target),),
        required_pickups=tuple(getattr(preset, "required_pickup_kinds", ())),
    )

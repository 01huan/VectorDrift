"""Fly many force fields over one level at once (numpy); used by tools/check_level_design.py.

vector_drift.physics.Flight flies one formula at a time, which is right for
the game but too slow for the millions of candidate answers a level-design
check needs. fly_batch() repeats Flight's step for a whole batch: the same
semi-implicit Euler step, bounces, shield, map edge, wormholes, Extratime,
Shockwave, Unbound and time limit, in the same order and with the same
arithmetic, so both give the same outcome on the same step
(tests/test_check_level_design.py compares them).

Limits, on purpose: one screen at a time, the field is a plain list of field
blocks (joined with +, - or *; no operator groups or saved functions). "life"
pickups change nothing in flight (only the lives left), so they are taken as a
no-op. Anything else raises NotImplementedError rather than giving a wrong answer.
"""

import math
from dataclasses import dataclass

import numpy as np

from vector_drift import config
from vector_drift.data_models import SHIPS
from vector_drift.pickups import (EXTRATIME_DURATION, SHIELD_DURATION, SHOCKWAVE_BLAST_RADIUS,
                                  obstacles_hit_by_blast)

REACHED, TIMEOUT, OUT_OF_BOUNDS, DIVERGED = 1, 2, 3, 4
PICKUPS = ("extratime", "shield", "shockwave", "unbound", "money", "life")


@dataclass(frozen=True)
class BatchResult:
    outcome: np.ndarray         # REACHED, TIMEOUT, OUT_OF_BOUNDS or DIVERGED per flight
    steps: np.ndarray           # physics steps flown
    bounces: np.ndarray
    teleports: np.ndarray
    taken: np.ndarray           # flights x pickups: which ones were taken

    @property
    def reached(self):
        return self.outcome == REACHED


def forces(batch, x, y):
    """(Fx, Fy) of a batch at (x, y), written like field_blocks writes each block's formula.

    ``batch`` is a list of (kind, values): every flight has the same block
    kinds in the same order, and ``values`` maps each parameter to an array
    with one number per flight. Options are numbers too: "axis", "target" and
    "var" are 0 (x / fx) or 1 (y / fy), "sign" is +1 (ccw / above) or -1. A
    block joins the ones before it with +, or with its "op" (an index into
    field_blocks.OPERATORS); see _join.
    """
    if any("op" in p for _kind, p in batch):
        return _join(batch, x, y)
    return _add(batch, x, y)


def _join(batch, x, y):
    """The blocks joined one after another with their operators, like field_blocks.compose().

    Fx and Fy are joined on their own, and a block that writes nothing into
    a component leaves it as it was. A division is refused: it can make a point
    of infinite force, which Flight has rules of its own for.
    """
    if any((p["op"] == 3).any() for _kind, p in batch if "op" in p):
        raise NotImplementedError("a division is not simulated")
    total, begun = [np.zeros_like(x), np.zeros_like(y)], [np.zeros(len(x), bool), np.zeros(len(y), bool)]
    for kind, p in batch:
        op = p.get("op", np.zeros(len(x), int))
        for i, (term, writes) in enumerate(zip(_add([(kind, p)], x, y), _writes(kind, p, len(x)))):
            old = total[i]
            joined = np.select([op == 0, op == 1], [old + term, old - term], old * term)
            total[i] = np.where(writes, np.where(begun[i], joined, term), old)
            begun[i] = begun[i] | writes
    return tuple(total)


def _writes(kind, p, n):
    """(which flights' block writes into Fx, into Fy): a strength of 0 writes nothing."""
    if kind == "push":
        return p["fx"] != 0.0, p["fy"] != 0.0
    if kind == "swirl":
        return np.ones(n, bool), np.ones(n, bool)
    if kind == "pull":
        return p["axis"] == 0, p["axis"] == 1
    return (p["target"] == 0) & (p["k"] != 0.0), (p["target"] == 1) & (p["k"] != 0.0)


def _add(batch, x, y):
    """The sum of the blocks' forces."""
    fx, fy = np.zeros_like(x), np.zeros_like(y)
    for kind, p in batch:
        if kind == "push":
            fx, fy = fx + p["fx"], fy + p["fy"]
        elif kind == "pull":
            on_x = p["axis"] == 0
            own, other = np.where(on_x, x, y), np.where(on_x, y, x)
            pull = p["k"] * ((p["c"] + p["m"] * other) - own)
            fx, fy = fx + np.where(on_x, pull, 0.0), fy + np.where(on_x, 0.0, pull)
        elif kind == "swirl":
            fx = fx + (-p["sign"] * p["sx"]) * (y - p["b"])
            fy = fy + (p["sign"] * p["sy"]) * (x - p["a"])
        elif kind in ("ramp", "switch"):
            shifted = np.where(p["var"] == 0, x, y) - p["c"]
            if kind == "switch":
                shifted = p["sign"] * shifted + np.abs(shifted)
            push = p["k"] * shifted
            fx = fx + np.where(p["target"] == 0, push, 0.0)
            fy = fy + np.where(p["target"] == 1, push, 0.0)
        else:
            raise NotImplementedError(f"block kind {kind!r}")
    return fx, fy


def select(batch, keep):
    """The flights of ``batch`` that ``keep`` (a mask or indices) picks."""
    return [(kind, {name: values[keep] for name, values in p.items()}) for kind, p in batch]


def _hypot(a, b):
    """math.hypot element by element: numpy's may differ in the last bit."""
    return np.array([math.hypot(p, q) for p, q in zip(a.tolist(), b.tolist())], dtype=float)


def _first_hit(x0, y0, x1, y1, cx, cy, radius):
    """physics_core.segment_circle_first_hit for arrays; inf where nothing is hit."""
    dx, dy = x1 - x0, y1 - y0
    ex, ey = cx - x0, cy - y0
    a = dx * dx + dy * dy
    dist2 = ex * ex + ey * ey
    r2 = radius * radius
    b = -(ex * dx + ey * dy)
    disc = b * b - a * (dist2 - r2)
    with np.errstate(all="ignore"):
        root = np.sqrt(np.maximum(disc, 0.0))
        near, far = (-b - root) / a, (-b + root) / a
    t = np.where((near >= 0.0) & (near <= 1.0), near,
                 np.where((far >= 0.0) & (far <= 1.0), far, np.inf))
    t = np.where((disc < 0.0) | (a <= 0.0), np.inf, t)
    return np.where(dist2 <= r2, 0.0, t)


class _Scene:
    """The level's circles with the ship's hull radius added, as Flight keeps them."""

    def __init__(self, level):
        if level.sections:
            raise NotImplementedError("give one section (data.section_level), not the whole level")
        hull = SHIPS[level.ship_id].hull_radius
        if any(p.kind not in PICKUPS for p in level.pickups):
            raise NotImplementedError(f"only {', '.join(PICKUPS)} are simulated")
        if any(o.restitution != 1.0 for o in level.obstacles):
            raise NotImplementedError("only perfectly elastic rocks are simulated")
        self.rocks = [(o.center[0], o.center[1], o.radius + hull) for o in level.obstacles]
        self.holes = [(h.black_center, h.white_center, h.radius + hull) for h in level.holes]
        self.pickups = [(p.center, p.radius + hull, p.kind) for p in level.pickups]
        self.blasted = [self._blasted_by(level, p) for p in level.pickups]
        self.target = (*level.target_center, level.target_radius + hull)
        self.circles = (self.rocks + [(*black, r) for black, _white, r in self.holes]
                        + [(*center, r) for center, r, _kind in self.pickups] + [self.target])

    @staticmethod
    def _blasted_by(level, pickup):
        """A mask of the level's rocks: the ones this pickup destroys (a Shockwave's)."""
        if pickup.kind != "shockwave":
            return np.zeros(len(level.obstacles), bool)
        _left, hit = obstacles_hit_by_blast(pickup.center, SHOCKWAVE_BLAST_RADIUS, level.obstacles)
        return np.array([rock in hit for rock in level.obstacles], bool)


class _Step:
    """The part of one step that touches something: Flight._bounce_along_path for arrays."""

    def __init__(self, scene, x, y, nx, ny, vx, vy, shield, gone, unbound):
        self.scene = scene
        self.sx, self.sy, self.ex, self.ey = x, y, nx, ny
        self.vx, self.vy, self.shield, self.unbound = vx, vy, shield, unbound
        n = len(x)
        self.rows = np.arange(n)
        self.solid = np.array([_hypot(x - cx, y - cy) >= r for cx, cy, r in scene.rocks], bool
                              ).reshape(len(scene.rocks), n).T & ~gone
        self.flying = np.ones(n, bool)
        self.reached = np.zeros(n, bool)
        self.white = np.full(n, -1)
        self.hits = [np.zeros(n, bool) for _ in scene.pickups]
        self.bounces = np.zeros(n, int)

    def _leg(self, rows, x1, y1):
        """Fly rows from their leg's start to (x1, y1): the target and the pickups on the way."""
        x0, y0 = self.sx[rows], self.sy[rows]
        self.reached[rows] |= np.isfinite(_first_hit(x0, y0, x1, y1, *self.scene.target))
        for hit, (center, radius, _kind) in zip(self.hits, self.scene.pickups):
            hit[rows] |= np.isfinite(_first_hit(x0, y0, x1, y1, *center, radius))

    def _first_rock(self):
        if not self.scene.rocks:
            return np.full(len(self.rows), np.inf), np.zeros(len(self.rows), int)
        t = np.stack([np.where(self.solid[:, j],
                               _first_hit(self.sx, self.sy, self.ex, self.ey, *rock), np.inf)
                      for j, rock in enumerate(self.scene.rocks)], axis=1)
        rock = t.argmin(axis=1)
        return t[self.rows, rock], rock

    def _edge(self):
        """When each row leaves the map, while its shield would bounce it (else inf; Unbound has no edge)."""
        t = np.full(len(self.rows), np.inf)
        for start, end, bound in ((self.sx, self.ex, config.WORLD_HALF_W),
                                  (self.sy, self.ey, config.WORLD_HALF_H)):
            with np.errstate(all="ignore"):
                crossing = np.maximum(0.0, (np.copysign(bound, end) - start) / (end - start))
            t = np.minimum(t, np.where((np.abs(end) > bound) & (end != start), crossing, np.inf))
        return np.where((self.shield > 0.0) & ~self.unbound, t, np.inf)

    def _enter_holes(self, before):
        t = np.stack([_first_hit(self.sx, self.sy, self.ex, self.ey, *black, r)
                      for black, _white, r in self.scene.holes], axis=1)
        hole = t.argmin(axis=1)
        t = t[self.rows, hole]
        rows = np.flatnonzero(self.flying & np.isfinite(t) & (t <= before))
        if len(rows):
            x1 = self.sx[rows] + (self.ex[rows] - self.sx[rows]) * t[rows]
            y1 = self.sy[rows] + (self.ey[rows] - self.sy[rows]) * t[rows]
            self._leg(rows, x1, y1)
            self.ex[rows], self.ey[rows] = x1, y1
            self.white[rows] = hole[rows]
            self.flying[rows] = False

    def _bounce_off_edge(self, row, t):
        contact = [self.sx[row] + (self.ex[row] - self.sx[row]) * t,
                   self.sy[row] + (self.ey[row] - self.sy[row]) * t]
        end, velocity = [self.ex[row], self.ey[row]], [self.vx[row], self.vy[row]]
        for i, bound in enumerate((config.WORLD_HALF_W, config.WORLD_HALF_H)):
            contact[i] = max(-bound, min(bound, contact[i]))
            if abs(end[i]) > bound:
                end[i] = 2.0 * math.copysign(bound, end[i]) - end[i]
                velocity[i] = -velocity[i]
        rows = np.array([row])
        self._leg(rows, np.array([contact[0]]), np.array([contact[1]]))
        self.sx[row], self.sy[row] = contact
        self.ex[row], self.ey[row] = end
        self.vx[row], self.vy[row] = velocity
        self.shield[row] = 0.0

    def _reflect(self, rows, t, rock):
        rocks = np.array(self.scene.rocks)[rock]
        hx = self.sx[rows] + (self.ex[rows] - self.sx[rows]) * t
        hy = self.sy[rows] + (self.ey[rows] - self.sy[rows]) * t
        nx, ny = hx - rocks[:, 0], hy - rocks[:, 1]
        dist = _hypot(nx, ny)
        nx, ny = nx / dist, ny / dist
        vx, vy = self.vx[rows], self.vy[rows]
        vn = vx * nx + vy * ny
        vx, vy = vx - 2.0 * vn * nx, vy - 2.0 * vn * ny
        self._leg(rows, hx, hy)
        hx, hy = hx + nx * 1e-6, hy + ny * 1e-6
        rest = 1.0 - t
        self.ex[rows] = hx + vx * config.DT * rest
        self.ey[rows] = hy + vy * config.DT * rest
        self.sx[rows], self.sy[rows] = hx, hy
        self.vx[rows], self.vy[rows] = vx, vy
        self.bounces[rows] += 1

    def run(self):
        for _ in range(max(1, 2 * len(self.scene.rocks)) + 1):
            if not self.flying.any():
                return
            t_rock, rock = self._first_rock()
            t_edge = self._edge()
            edge_first = np.isfinite(t_edge) & (t_edge <= t_rock)
            t = np.where(edge_first, t_edge, t_rock)
            if self.scene.holes:
                self._enter_holes(np.minimum(t, 1.0))
            free = np.flatnonzero(self.flying & ~np.isfinite(t))
            if len(free):
                self._leg(free, self.ex[free], self.ey[free])
                self.flying[free] = False
            for row in np.flatnonzero(self.flying & edge_first):
                self._bounce_off_edge(row, t_edge[row])
            hit = self.flying & ~edge_first
            passed = hit & (self.shield > 0.0)
            self.shield[passed] = 0.0
            self.solid[passed, rock[passed]] = False
            rows = np.flatnonzero(hit & ~passed)
            if len(rows):
                self._reflect(rows, t_rock[rows], rock[rows])
        # Flight's safety cap: the path ends at the last contact.
        stuck = np.flatnonzero(self.flying)
        self.ex[stuck], self.ey[stuck] = self.sx[stuck], self.sy[stuck]


def fly_batch(level, batch):
    """Fly every field of ``batch`` over one-screen ``level``; a BatchResult in batch order."""
    scene = _Scene(level)
    n = len(next(iter(batch[0][1].values())))
    result = BatchResult(np.zeros(n, np.int8), np.zeros(n, int), np.zeros(n, int),
                         np.zeros(n, int), np.zeros((n, len(scene.pickups)), bool))
    ids = np.arange(n)
    x, y = np.full(n, float(level.start[0])), np.full(n, float(level.start[1]))
    vx, vy, shield = np.zeros(n), np.zeros(n), np.zeros(n)
    gone = np.zeros((n, len(scene.rocks)), bool)        # the rocks a Shockwave destroyed
    unbound = np.zeros(n, bool)
    limit = np.full(n, round(level.time_limit / config.DT))
    step = 0
    while len(ids):
        step += 1
        fx, fy = forces(batch, x, y)
        vx, vy = vx + fx * config.DT, vy + fy * config.DT
        nx, ny = x + vx * config.DT, y + vy * config.DT
        shield = np.maximum(0.0, shield - config.DT)
        # As in the game, a flight ends where the force or the step gets too big to trust.
        wild = ((np.abs(fx) > config.MAX_FORCE) | (np.abs(fy) > config.MAX_FORCE)
                | (np.hypot(nx - x, ny - y) > config.MAX_STEP_M))
        # Only flights near a circle, or leaving the map with a shield, need the careful path.
        reach = (np.abs(vx) + np.abs(vy)) * config.DT + 1e-9
        busy = (shield > 0.0) & ((np.abs(nx) > config.WORLD_HALF_W) | (np.abs(ny) > config.WORLD_HALF_H))
        for cx, cy, r in scene.circles:
            busy |= (x - cx) ** 2 + (y - cy) ** 2 < (r + reach) ** 2
        done = np.where(wild, DIVERGED, 0).astype(np.int8)
        rows = np.flatnonzero(busy & ~wild)
        if len(rows):
            path = _Step(scene, x[rows], y[rows], nx[rows], ny[rows], vx[rows], vy[rows], shield[rows],
                         gone[rows], unbound[rows])
            path.run()
            through = (path.white >= 0) & ~path.reached
            for j, (_black, white, _r) in enumerate(scene.holes):
                out = through & (path.white == j)
                path.ex[out], path.ey[out] = white
            result.teleports[ids[rows]] += through
            result.bounces[ids[rows]] += path.bounces
            for j, (_center, _r, kind) in enumerate(scene.pickups):
                new = path.hits[j] & ~result.taken[ids[rows], j]
                result.taken[ids[rows[new]], j] = True
                if kind == "extratime":
                    limit[rows[new]] += round(EXTRATIME_DURATION / config.DT)
                elif kind == "shield":
                    path.shield[new] = SHIELD_DURATION
                elif kind == "shockwave":
                    gone[rows[new]] |= scene.blasted[j]
                elif kind == "unbound":
                    unbound[rows[new]] = True
            nx[rows], ny[rows], vx[rows], vy[rows] = path.ex, path.ey, path.vx, path.vy
            shield[rows] = path.shield
            done[rows] = np.where(path.reached, REACHED, 0)
        x, y = nx, ny
        outside = (np.abs(x) > config.WORLD_HALF_W) | (np.abs(y) > config.WORLD_HALF_H)
        done[(done == 0) & outside & ~unbound] = OUT_OF_BOUNDS
        done[(done == 0) & (step >= limit)] = TIMEOUT
        if done.any():
            over, keep = done != 0, done == 0
            result.outcome[ids[over]], result.steps[ids[over]] = done[over], step
            ids, x, y, vx, vy = ids[keep], x[keep], y[keep], vx[keep], vy[keep]
            shield, limit, gone, unbound = shield[keep], limit[keep], gone[keep], unbound[keep]
            batch = select(batch, keep)
    return result

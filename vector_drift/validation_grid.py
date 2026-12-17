"""Coarse occupancy-grid path analysis used by the level validator."""

from __future__ import annotations

import math
from functools import lru_cache

from . import config
from .data import SHIPS

_RESOLUTION = 0.12


def _finite_point(point):
    """``point`` as a finite (x, y) float pair, or None when it is not one."""
    try:
        x, y = float(point[0]), float(point[1])
    except (TypeError, ValueError, OverflowError, IndexError, KeyError):
        return None
    return (x, y) if math.isfinite(x) and math.isfinite(y) else None


def _as_discs(obstacles, hull):
    """Normalise obstacles to [(center, radius + hull)] discs.

    Accepts ObstacleSpec objects or (center, radius) pairs.
    """
    discs = []
    for ob in obstacles:
        center = getattr(ob, "center", None)
        radius = getattr(ob, "radius", None)
        if center is None:
            center, radius = ob
        discs.append(((center[0], center[1]), radius + hull))
    return discs


def _inflated(obstacles, hull):
    return _as_discs(obstacles, hull)


def _build_grid(obstacles, resolution=_RESOLUTION):
    """Occupancy grid of the world; True = blocked by an inflated disc."""
    w = int(2 * config.WORLD_HALF_W / resolution) + 1
    h = int(2 * config.WORLD_HALF_H / resolution) + 1
    blocked = bytearray(w * h)
    for (cx, cy), r in obstacles:
        center = _finite_point((cx, cy))
        try:
            r = float(r)
        except (TypeError, ValueError, OverflowError):
            continue
        if center is None or not math.isfinite(r) or r <= 0.0:
            continue
        cx, cy = center
        try:
            j0 = max(0, int((cy - r + config.WORLD_HALF_H) / resolution) - 1)
            j1 = min(h - 1, int((cy + r + config.WORLD_HALF_H) / resolution) + 1)
            r2 = r * r
            for j in range(j0, j1 + 1):
                cy_cell = -config.WORLD_HALF_H + j * resolution
                dy = cy_cell - cy
                dy2 = dy * dy
                if dy2 > r2:
                    continue
                half = math.sqrt(r2 - dy2)
                col0 = max(0, int((cx - half + config.WORLD_HALF_W) / resolution))
                col1 = min(w - 1, int((cx + half + config.WORLD_HALF_W) / resolution))
                row_base = j * w
                for i in range(col0, col1 + 1):
                    blocked[row_base + i] = 1
        except (OverflowError, ValueError):
            continue  # a disc too large to rasterise: nothing safe to mark
    return blocked, w, h


@lru_cache(maxsize=32)
def _grid_for_discs(discs, resolution):
    """The occupancy grid for a frozen obstacle set.

    Grids are pure functions of the obstacle discs, so they are reused across
    the repeated ``_reachable`` calls of one validation (the A* check, one
    reachability query per required pickup, the bomb-ring checks, ...).
    """
    return _build_grid(discs, resolution)


def _cell(point, resolution=_RESOLUTION):
    point = _finite_point(point)
    if point is None:
        return None
    x = max(-config.WORLD_HALF_W, min(config.WORLD_HALF_W, point[0]))
    y = max(-config.WORLD_HALF_H, min(config.WORLD_HALF_H, point[1]))
    i = int((x + config.WORLD_HALF_W) / resolution)
    j = int((y + config.WORLD_HALF_H) / resolution)
    i = max(0, min(int(2 * config.WORLD_HALF_W / resolution), i))
    j = max(0, min(int(2 * config.WORLD_HALF_H / resolution), j))
    return i, j


def _nearest_free(blocked, w, h, cell, max_radius=6):
    if cell is None:
        return None
    if not blocked[cell[1] * w + cell[0]]:
        return cell
    for radius in range(1, max_radius + 1):
        for dj in range(-radius, radius + 1):
            for di in range(-radius, radius + 1):
                if abs(di) != radius and abs(dj) != radius:
                    continue
                i, j = cell[0] + di, cell[1] + dj
                if 0 <= i < w and 0 <= j < h and not blocked[j * w + i]:
                    return (i, j)
    return None


def _astar(blocked, w, h, start, goal):
    """A* over the 8-connected grid. Returns (reachable, cost)."""
    import heapq

    if start is None or goal is None:
        return False, math.inf
    sx, sy = start
    gx, gy = goal
    if blocked[sy * w + sx] or blocked[gy * w + gx]:
        return False, math.inf

    def hfun(i, j):
        dx, dy = abs(i - gx), abs(j - gy)
        return max(dx, dy) + 0.4142 * min(dx, dy)

    start_index = sy * w + sx
    goal_index = gy * w + gx
    g_score = {start_index: 0.0}
    came_from = {}
    heap = [(hfun(sx, sy), 0.0, start_index)]
    closed = bytearray(w * h)
    neighbours = ((1, 0, 1.0), (0, 1, 1.0), (-1, 0, 1.0), (0, -1, 1.0),
                  (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142),
                  (-1, -1, 1.4142))
    while heap:
        _, cost, index = heapq.heappop(heap)
        if closed[index]:
            continue
        closed[index] = 1
        if index == goal_index:
            return True, cost
        i, j = index % w, index // w
        for di, dj, step in neighbours:
            ni, nj = i + di, j + dj
            if not (0 <= ni < w and 0 <= nj < h):
                continue
            n_index = nj * w + ni
            if blocked[n_index] or closed[n_index]:
                continue
            tentative = cost + step
            if tentative < g_score.get(n_index, math.inf):
                g_score[n_index] = tentative
                came_from[n_index] = index
                heapq.heappush(heap,
                               (tentative + hfun(ni, nj), tentative, n_index))
    return False, math.inf


def _reachable(level, obstacles, start, goal, resolution=_RESOLUTION,
               nearest=True):
    hull = SHIPS.get(level.ship_id, SHIPS["ship01"]).hull_radius
    blocked, w, h = _grid_for_discs(tuple(_as_discs(obstacles, hull)), resolution)
    start_cell = _cell(start, resolution)
    goal_cell = _cell(goal, resolution)
    if nearest:
        start_cell = _nearest_free(blocked, w, h, start_cell)
        goal_cell = _nearest_free(blocked, w, h, goal_cell)
    return _astar(blocked, w, h, start_cell, goal_cell)


__all__ = [
    "_RESOLUTION", "_as_discs", "_finite_point", "_inflated", "_build_grid",
    "_cell", "_nearest_free", "_astar", "_reachable",
]

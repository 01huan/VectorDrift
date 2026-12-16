"""Where a box floating on the map goes, so that it covers as little of the flight as it can.

The game's Blocks tab opens the selected block's editor and the add menu as
boxes on the map (scenes/game_builder.py). This picks one of the map's four
corners for such a box when it opens:

  - the first corner, in CORNERS order, that covers nothing to avoid;
  - when every corner covers something, the one that covers least: first
    whether it covers any circle (the ship's launch point, the target), then
    how many points (the trajectory preview, a block's key points) it covers;
    ties keep the CORNERS order.

Everything is in screen pixels: rectangles are (x, y, w, h), circles
(x, y, radius), points (x, y). No pygame, so it is tested on its own.
"""

import math

CORNERS = ("top right", "bottom right", "top left", "bottom left")


def corner_positions(area, size, edge):
    """Top-left corners of a ``size`` box in each corner of ``area``, ``edge`` px inside, in
    CORNERS order."""
    ax, ay, aw, ah = area
    w, h = size
    left, right = ax + edge, ax + aw - edge - w
    top, bottom = ay + edge, ay + ah - edge - h
    return [(right, top), (right, bottom), (left, top), (left, bottom)]


def _circle_meets(box, circle):
    x, y, w, h = box
    cx, cy, r = circle
    if not all(math.isfinite(v) for v in (cx, cy, r)):
        return False
    nearest_x = min(max(cx, x), x + w)
    nearest_y = min(max(cy, y), y + h)
    return math.hypot(cx - nearest_x, cy - nearest_y) < r


def _point_in(box, point):
    x, y, w, h = box
    px_, py_ = point
    return math.isfinite(px_) and math.isfinite(py_) and x <= px_ < x + w and y <= py_ < y + h


def covers(box, circles=(), points=()):
    """(whether ``box`` meets any of ``circles``, how many of ``points`` it holds)."""
    return (any(_circle_meets(box, c) for c in circles),
            sum(1 for p in points if _point_in(box, p)))


def place_box(area, size, edge, circles=(), points=()):
    """The top-left corner of a ``size`` box in ``area`` that covers least (see the module)."""
    circles, points = list(circles), list(points)
    best = None
    for pos in corner_positions(area, size, edge):
        cost = covers((*pos, *size), circles, points)
        if cost == (False, 0):
            return pos
        if best is None or cost < best[0]:
            best = (cost, pos)
    return best[1]


__all__ = ["CORNERS", "corner_positions", "covers", "place_box"]

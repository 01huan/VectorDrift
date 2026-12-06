"""The force under the mouse, as the lesson's first page reads it.

Pure functions: mouse pixel -> snapped world point -> text. ``rect`` is where
the whole map (config.WORLD_HALF_W / WORLD_HALF_H each way) is drawn, in
screen pixels: (left, top, width, height).
"""

import math

from . import config

SNAP_M = 0.5
POINT_AT_MAP = "Point at the map to read the force."
UNDEFINED_FORCE = "The force cannot be used at that point."


def snap(value):
    """``value`` (m) moved to the nearest multiple of SNAP_M (halfway: up)."""
    return math.floor(value / SNAP_M + 0.5) * SNAP_M


def map_point(pos, rect):
    """The snapped world point under mouse position ``pos``; None off the map."""
    left, top, width, height = rect
    right, down = pos[0] - left, pos[1] - top
    if not (0 <= right < width and 0 <= down < height):
        return None
    return (snap((2 * right / width - 1) * config.WORLD_HALF_W),
            snap((1 - 2 * down / height) * config.WORLD_HALF_H))


def world_point(point, rect):
    """Where world point ``point`` is drawn (screen pixels)."""
    left, top, width, height = rect
    return (left + (point[0] / config.WORLD_HALF_W + 1) * width / 2,
            top + (1 - point[1] / config.WORLD_HALF_H) * height / 2)


def format_number(value):
    """At most two decimals, no needless zeros, never "-0"."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def readout_text(point, force):
    """The line below the map: the force at ``point``, or what to do without one."""
    if point is None:
        return POINT_AT_MAP
    if force is None:
        return UNDEFINED_FORCE
    x, y, fx, fy = (format_number(v) for v in (*point, *force))
    return f"At ({x}, {y}):  F = ({fx}, {fy})"


__all__ = ["POINT_AT_MAP", "UNDEFINED_FORCE", "SNAP_M", "format_number", "map_point",
           "readout_text", "snap", "world_point"]

"""Replay record helpers: frame access, teleport detection, trail strokes."""

import math

from .. import config

START_MARKER_RADIUS_M = 0.45
# Records saved before frames carried "warp" still break the trail where the
# ship jumps much farther in one frame than its speed allows (a teleport).
JUMP_SLACK_M = 0.5


def _get(frame, key):
    if isinstance(frame, dict):
        return frame.get(key, 0.0)
    return getattr(frame, key, 0.0)


def center_key(center):
    """A pickup centre rounded for matching an event to its pickup, or None.

    Recorded events went through JSON (lists) while the level holds tuples:
    the same numbers match whatever the container.
    """
    try:
        return (round(float(center[0]), 9), round(float(center[1]), 9))
    except (TypeError, ValueError, IndexError, KeyError, OverflowError):
        return None


def segment_distance(p0, p1, point):
    """Distance (m) from ``point`` to the segment p0->p1.

    Same geometry as the collision test (a segment, not its endpoints), used
    to place an event the saved frames missed at the moment the ship was
    nearest its pickup. A zero-length segment is just its point.
    """
    ax, ay = p0
    dx, dy = p1[0] - ax, p1[1] - ay
    length2 = dx * dx + dy * dy
    if length2 <= 0.0:
        return math.hypot(point[0] - ax, point[1] - ay)
    t = ((point[0] - ax) * dx + (point[1] - ay) * dy) / length2
    t = max(0.0, min(1.0, t))
    return math.hypot(point[0] - (ax + t * dx), point[1] - (ay + t * dy))


def formula_texts(rec):
    """(Fx, Fy) of a replay record as text; a missing value reads empty.

    One helper for the panel's formula card, the "Open in Workshop" button and the
    handoff itself, so a numeric formula (0) is never mistaken for a missing
    one and every reader shows exactly the same text.
    """
    def one(key):
        try:
            value = rec.get(key) if isinstance(rec, dict) else getattr(rec, key, None)
        except (AttributeError, TypeError):
            return ""
        return "" if value is None else str(value)

    return one("fx_text"), one("fy_text")


def _is_jump(a, b):
    """Did the ship get from frame a to frame b without flying there?"""
    try:
        dist = math.hypot(float(_get(b, "x")) - float(_get(a, "x")), float(_get(b, "y")) - float(_get(a, "y")))
        speed = max(math.hypot(float(_get(a, "vx")), float(_get(a, "vy"))),
                    math.hypot(float(_get(b, "vx")), float(_get(b, "vy"))))
        dt = max(float(_get(b, "t")) - float(_get(a, "t")), 1.0 / config.FPS)
    except (TypeError, ValueError, OverflowError):
        return False
    return dist > JUMP_SLACK_M + 3.0 * speed * dt


def is_warp(frame):
    """True when this frame came out of a white hole (the ship teleported)."""
    return frame.get("warp") is True if isinstance(frame, dict) else bool(getattr(frame, "warp", False))


def is_teleport(a, b):
    """Did the ship get from frame a to frame b by a wormhole jump, not flying?

    A frame saved by a recent game carries warp=True when it came out of a
    white hole; older records are judged by the distance alone.
    """
    return is_warp(b) or _is_jump(a, b)


def trail_strokes(frames):
    """Split frames into trail strokes: a teleport (warp) starts a new one."""
    strokes = []
    for frame in frames:
        if not strokes or is_teleport(strokes[-1][-1], frame):
            strokes.append([frame])
        else:
            strokes[-1].append(frame)
    return strokes

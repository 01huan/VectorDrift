"""The world coordinates under the mouse, shown as a small badge.

Every screen with a coordinate plot - the game, the Block Workshop preview, the
level editor, the replay viewer - maps screen pixels to world metres with a
``coords.Viewport``.  These helpers turn the mouse position into that point
and draw it in the plot's top-left corner, so a scene only passes its viewport
and the current mouse position.

The pure parts (:func:`format_coordinate`, :func:`format_point`,
:func:`point_under`) are separate from drawing and tested without a display.
Adding a readout to a new plot is one call to :func:`draw_coordinate_readout`.
"""

import math

import pygame

from . import config
from .config import px

SIZE = 13                    # badge text size (logical px)
PAD_X, PAD_Y = 8, 4           # inside the badge
MARGIN = 10                  # from the plot's top-left corner


def format_coordinate(value):
    """One coordinate as text: two decimals, never "-0.00"; "?" if unreadable."""
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return "?"
    if not math.isfinite(value):
        return "?"
    if abs(value) < 0.005:       # also turns -0.0 into 0.0
        value = 0.0
    return f"{value:.2f}"


def _finite_pair(point):
    """``point`` as (x, y) floats, or None when it is not a finite pair."""
    try:
        x, y = float(point[0]), float(point[1])
    except (TypeError, ValueError, OverflowError, IndexError, KeyError):
        return None
    return (x, y) if math.isfinite(x) and math.isfinite(y) else None


def format_point(point):
    """``"(x, y) m"`` for a world point, or None when it is not a finite pair."""
    pair = _finite_pair(point)
    if pair is None:
        return None
    return f"({format_coordinate(pair[0])}, {format_coordinate(pair[1])}) m"


def point_under(pos, viewport):
    """The world point (metres) under screen position ``pos``; None off the plot.

    ``viewport`` is a ``coords.Viewport`` (or anything with the same ``rect``
    and ``to_world``): its rectangle is the coordinate graph.
    """
    try:
        sx, sy = float(pos[0]), float(pos[1])
    except (TypeError, ValueError, OverflowError, IndexError, KeyError):
        return None
    if not (math.isfinite(sx) and math.isfinite(sy)):
        return None
    try:
        left, top, width, height = viewport.rect
    except (AttributeError, TypeError, ValueError):
        return None
    if not (left <= sx < left + width and top <= sy < top + height):
        return None
    try:
        point = viewport.to_world(sx, sy)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    return _finite_pair(point)


def draw_coordinate_readout(surface, pos, viewport):
    """Draw the hovered world point as a badge in the plot's top-left corner.

    Returns the badge rectangle, or None while the mouse is not on the plot.
    The text is fitted to the plot, so a huge coordinate (an Unbound ship far
    out) cannot spill over the graph.
    """
    point = point_under(pos, viewport)
    if point is None:
        return None
    text = format_point(point)
    if text is None:
        return None

    from .ui_fonts import draw_text, fit_text, get_font

    left, top, width, _height = viewport.rect
    available = max(1, width - 2 * px(MARGIN) - 2 * px(PAD_X))
    text = fit_text(text, available, SIZE, "mono", translate=False)
    text_w, text_h = get_font(SIZE, "mono").size(text)

    rect = pygame.Rect(left + px(MARGIN), top + px(MARGIN),
                       text_w + 2 * px(PAD_X), text_h + 2 * px(PAD_Y))
    pygame.draw.rect(surface, config.PANEL_BG, rect, border_radius=px(4))
    pygame.draw.rect(surface, config.PANEL_EDGE, rect, width=max(1, px(1)),
                     border_radius=px(4))
    draw_text(surface, text, (rect.x + px(PAD_X), rect.centery), SIZE, config.TEXT,
              kind="mono", anchor="midleft", translate=False)
    return rect


__all__ = ["MARGIN", "PAD_X", "PAD_Y", "SIZE", "draw_coordinate_readout",
           "format_coordinate", "format_point", "point_under"]

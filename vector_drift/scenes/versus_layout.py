"""Geometry of the Cloud Match split screen.

The match screen is one header (the shared clock) over two panes: the
opponent's view and your own.  A player's pane holds a live map and a code
editor; the opponent's is a read-only mirror of theirs.

Splitting a 720-pixel screen in two makes each half cramped, so the split is
not fixed:

* the divider between the panes can be dragged, within limits;
* **Focus** (the button in the header, or F2) collapses the opponent's pane
  to a one-line status strip and gives the whole screen to your own play -
  for when you are writing the field and only glance at the other side.

The functions here are pure geometry so the layout is easy to test.
"""

from __future__ import annotations

from .. import config
from ..config import px

HEADER_H = 78               # the shared clock bar with the player roster
DIVIDER_H = 10              # draggable split handle
FOCUS_STRIP_H = 44          # the opponent's strip while focused on your side
PANE_PAD = 10

# Share of the play area the opponent's pane gets, split mode.
OPPONENT_SHARE = 0.5
# The divider can be dragged all the way down to a small window; below
# FULL_PANE_MIN_H (logical px) the opponent's half drops its editor chrome and
# shows the compact mirror (live map, formulas, status) instead.
MIN_OPPONENT_SHARE = 0.14
MAX_OPPONENT_SHARE = 0.5     # never give the opponent more than half
FULL_PANE_MIN_H = 230       # name row + editor + status fit from here up


def is_compact(pane_height):
    """True when a pane is too short for the full editor layout."""
    try:
        return float(pane_height) < px(FULL_PANE_MIN_H)
    except (TypeError, ValueError):
        return False

MAP_ASPECT = config.WORLD_HALF_W / config.WORLD_HALF_H   # 4:3
MAP_MAX_WIDTH_SHARE = 0.62   # the map never squeezes the editor past this


def play_area_height():
    """Height (real px) available to the panes, below the header."""
    return config.WINDOW_H - px(HEADER_H)


def clamp_share(share):
    try:
        share = float(share)
    except (TypeError, ValueError):
        return OPPONENT_SHARE
    return max(MIN_OPPONENT_SHARE, min(MAX_OPPONENT_SHARE, share))


def pane_heights(share=OPPONENT_SHARE, focus=False, area=None):
    """(opponent_height, self_height) in real px for the current mode."""
    area = play_area_height() if area is None else area
    if focus:
        strip = min(px(FOCUS_STRIP_H), area // 3)
        return strip, area - strip
    usable = max(0, area - px(DIVIDER_H))
    opponent = round(usable * clamp_share(share))
    return opponent, usable - opponent


def divider_y(share=OPPONENT_SHARE, focus=False):
    """Top of the divider (or of the focus strip) in screen px."""
    if focus:
        return px(HEADER_H) + min(px(FOCUS_STRIP_H), play_area_height() // 3)
    return px(HEADER_H) + round((play_area_height() - px(DIVIDER_H)) * clamp_share(share))


def share_from_divider(y, area=None):
    """Opponent share for a divider dragged to ``y`` (clamped)."""
    area = play_area_height() if area is None else area
    usable = max(1, area - px(DIVIDER_H))
    return clamp_share((y - px(HEADER_H)) / usable)


def map_rect(pane_rect):
    """The live map inside a pane: 4:3, as tall as the pane allows.

    Returns a pygame.Rect (imported lazily so this module stays cheap).
    """
    import pygame

    inner_h = max(40, pane_rect.h - 2 * px(PANE_PAD))
    inner_w = pane_rect.w - 2 * px(PANE_PAD)
    width = min(round(inner_h * MAP_ASPECT), round(config.WINDOW_W * MAP_MAX_WIDTH_SHARE))
    width = min(width, inner_w)
    height = round(width / MAP_ASPECT)
    if height > inner_h:
        height = inner_h
        width = round(height * MAP_ASPECT)
    rect = pygame.Rect(pane_rect.x + px(PANE_PAD), 0, width, height)
    rect.centery = pane_rect.centery
    return rect


def panel_rect(pane_rect, map_):
    """The editor/status column right of the map."""
    import pygame

    left = map_.right + px(14)
    return pygame.Rect(left, pane_rect.y + px(PANE_PAD),
                       max(1, pane_rect.right - px(PANE_PAD) - left),
                       max(1, pane_rect.h - 2 * px(PANE_PAD)))


__all__ = [
    "HEADER_H", "DIVIDER_H", "FOCUS_STRIP_H", "PANE_PAD",
    "OPPONENT_SHARE", "MIN_OPPONENT_SHARE", "MAX_OPPONENT_SHARE", "FULL_PANE_MIN_H",
    "MAP_ASPECT", "MAP_MAX_WIDTH_SHARE", "play_area_height", "clamp_share", "is_compact",
    "pane_heights", "divider_y", "share_from_divider", "map_rect", "panel_rect",
]

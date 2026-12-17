"""Geometry of the LAN Match screen.

The match screen is one header (the shared clock and the player roster) over
the full play area.  Your own game owns that area; the player you are watching
appears in a small floating window you can drag anywhere, resize with the
wheel, or hide with the Show/Hide button (F2).  A fixed split forced both halves to be
cramped - the floating window adapts to the screen and to what you are doing.

The functions here are pure geometry so the layout is easy to test.
"""

from __future__ import annotations

from .. import config
from ..config import px

HEADER_H = 78               # the shared clock bar with the player roster
WINDOW_MARGIN = 12          # keep the floating window this far from the edges
WINDOW_MIN_W, WINDOW_MAX_W = 340, 760
WINDOW_DEFAULT_W = 380
WINDOW_STEP = 20
TITLE_H = 26                # drag bar of the floating window
FORMULA_H = 40             # the two formula lines under its map
WINDOW_PAD = 6
PANE_PAD = 10              # padding of the main pane
MAP_ASPECT = 4 / 3
MAIN_MAP_MAX_WIDTH_SHARE = 0.55   # the main map never squeezes the editor past this


def play_area_rect():
    """The area below the header, in real px."""
    import pygame

    return pygame.Rect(0, px(HEADER_H), config.WINDOW_W, config.WINDOW_H - px(HEADER_H))


def window_height(width):
    """Height of the floating window for a given width: title + 4:3 map + formulas."""
    map_w = max(1, width - 2 * px(WINDOW_PAD))
    return px(TITLE_H) + round(map_w * 3 / 4) + px(FORMULA_H) + 2 * px(WINDOW_PAD)


def map_rect(window):
    """The live map inside the floating window: 4:3, as big as both fit."""
    import pygame

    room_w = max(40, window.w - 2 * px(WINDOW_PAD))
    room_h = max(30, window.h - px(TITLE_H) - px(FORMULA_H) - 2 * px(WINDOW_PAD))
    width = min(room_w, round(room_h * 4 / 3))
    return pygame.Rect(window.x + px(WINDOW_PAD), window.y + px(TITLE_H),
                       width, round(width * 3 / 4))


def clamp_window_rect(rect, area=None):
    """``rect`` resized and moved to stay fully inside the play area."""
    import pygame

    area = play_area_rect() if area is None else area
    margin = px(WINDOW_MARGIN)
    max_w = max(px(WINDOW_MIN_W), area.w - 2 * margin)
    width = max(px(WINDOW_MIN_W), min(int(rect.w), px(WINDOW_MAX_W), max_w))
    height = min(window_height(width), max(px(120), area.h - 2 * margin))
    x = max(area.x + margin, min(int(rect.x), area.right - margin - width))
    y = max(area.y + margin, min(int(rect.y), area.bottom - margin - height))
    return pygame.Rect(x, y, width, height)


def default_window_rect(area=None):
    """Bottom-right corner, the readable default: it leaves the editor header free."""
    import pygame

    area = play_area_rect() if area is None else area
    width = min(px(WINDOW_DEFAULT_W), max(px(WINDOW_MIN_W), area.w // 3))
    rect = pygame.Rect(0, 0, width, window_height(width))
    rect.bottomright = (area.right - px(WINDOW_MARGIN), area.bottom - px(WINDOW_MARGIN))
    return clamp_window_rect(rect, area)


def window_from_prefs(data, area=None):
    """(rect, visible) from the saved fractions, with safe defaults."""
    area = play_area_rect() if area is None else area
    if not isinstance(data, dict):
        return default_window_rect(area), True
    try:
        w_share = float(data.get("w", 0.0))
        x_share = float(data.get("x", 0.0))
        y_share = float(data.get("y", 0.0))
    except (TypeError, ValueError, OverflowError):
        return default_window_rect(area), True
    if not 0.1 <= w_share <= 0.8:
        return default_window_rect(area), True
    width = round(area.w * w_share)
    rect = map_rect_to_area(x_share, y_share, width, area)
    return clamp_window_rect(rect, area), bool(data.get("visible", True))


def map_rect_to_area(x_share, y_share, width, area):
    import pygame

    height = window_height(width)
    x = area.x + round(max(0.0, min(1.0, x_share)) * max(0, area.w - width))
    y = area.y + round(max(0.0, min(1.0, y_share)) * max(0, area.h - height))
    return pygame.Rect(x, y, width, height)


def window_to_prefs(rect, visible, area=None):
    """The fractions to save (resolution independent)."""
    area = play_area_rect() if area is None else area
    return {
        "x": (rect.x - area.x) / max(1, area.w - rect.w),
        "y": (rect.y - area.y) / max(1, area.h - rect.h),
        "w": rect.w / max(1, area.w),
        "visible": bool(visible),
    }


def main_map_rect(pane):
    """The live map of the main pane: 4:3, as tall as the pane allows.

    Leaves the right part of the pane to the editor, so the map never takes
    more than ``MAIN_MAP_MAX_WIDTH_SHARE`` of the screen width.
    """
    import pygame

    inner_h = max(40, pane.h - 2 * px(PANE_PAD))
    width = min(round(inner_h * MAP_ASPECT), round(config.WINDOW_W * MAIN_MAP_MAX_WIDTH_SHARE))
    height = round(width / MAP_ASPECT)
    if height > inner_h:
        height = inner_h
        width = round(height * MAP_ASPECT)
    rect = pygame.Rect(pane.x + px(PANE_PAD), 0, width, height)
    rect.centery = pane.centery
    return rect


def panel_rect(pane, map_):
    """The editor/status column right of the main map."""
    import pygame

    left = map_.right + px(14)
    return pygame.Rect(left, pane.y + px(PANE_PAD),
                       max(1, pane.right - px(PANE_PAD) - left),
                       max(1, pane.h - 2 * px(PANE_PAD)))


__all__ = [
    "HEADER_H", "WINDOW_MARGIN", "WINDOW_MIN_W", "WINDOW_MAX_W", "WINDOW_DEFAULT_W",
    "WINDOW_STEP", "TITLE_H", "FORMULA_H", "WINDOW_PAD", "PANE_PAD", "MAP_ASPECT",
    "MAIN_MAP_MAX_WIDTH_SHARE",
    "play_area_rect", "window_height", "map_rect", "clamp_window_rect",
    "default_window_rect", "window_from_prefs", "map_rect_to_area", "window_to_prefs",
    "main_map_rect", "panel_rect",
]

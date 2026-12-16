"""Hover tooltip for the objects drawn on the map.

``object_guide`` decides *what* is under the mouse; this module only draws the
card.  It is composed into ``GameRenderMixin`` (so the note sits above the
world) and called as the last gameplay layer from ``GameUIMixin.draw``.

Tutorial scenes override ``draw()`` and already have their own element guide,
so they are deliberately unaffected.  No input handling is added here: the
scene's existing ``_mouse_pos``, updated on every MOUSEMOTION, drives the note.
"""

import math
import sys as _sys

import pygame

from .. import config
from ..config import px
from ..object_guide import HOVER_TOLERANCE_PX, find_hover, hover_candidates
from ..ui import get_font, wrap_text
from .game_layout import FLIGHT, SETUP, START_MARKER_RADIUS_M, map_modal_open

TOOLTIP_W = 260              # logical px: the object tooltip's width
TOOLTIP_PAD = 10
TOOLTIP_GAP = 12             # distance from the cursor
NAME_SIZE = 14
TEXT_SIZE = 13


def _gm():
    return _sys.modules["vector_drift.scenes.game"]


def draw_text(*a, **k):
    return _gm().draw_text(*a, **k)


class GameTooltipRenderMixin:

    def _hovered_object(self):
        """The map object under the mouse as a HoverCandidate, or None."""
        if self.state not in (SETUP, FLIGHT):
            return None                      # no input while panning / arriving
        pos = getattr(self, "_mouse_pos", (-1, -1))
        overlay = getattr(self, "builder_overlay_at", None)
        if overlay is not None and overlay(pos):
            return None                          # on the Blocks tab's box, not the map
        try:
            mx, my = float(pos[0]), float(pos[1])
        except (TypeError, ValueError, OverflowError, IndexError, KeyError):
            return None
        if not (math.isfinite(mx) and math.isfinite(my)):
            return None
        if not pygame.Rect(self.camera.rect).collidepoint(mx, my):
            return None                      # the left panel is not part of the map
        try:
            wx, wy = self.camera.to_world(mx, my)
        except (TypeError, ValueError, OverflowError):
            return None
        scale = self.camera.scale
        if not (math.isfinite(scale) and scale > 0.0):
            return None
        section = self.section_index
        checkpoint_radius = self._checkpoint_radius(section) if section > 0 else None
        candidates = hover_candidates(
            self.level, self.pickups, self.holes,
            launch=self.launch_pos, index=section,
            section_total=self.section_total, start_radius=START_MARKER_RADIUS_M,
            checkpoint_radius=checkpoint_radius,
        )
        return find_hover((wx, wy), candidates, px(HOVER_TOLERANCE_PX) / scale)

    def _draw_object_tooltip(self, surface):
        """Name and function of the map object under the mouse (if any)."""
        if map_modal_open(self):
            return                              # a modal owns the screen
        hovered = self._hovered_object()
        if hovered is None:
            return
        entry = hovered.entry
        width = px(TOOLTIP_W)
        lines = wrap_text(entry.text, TEXT_SIZE, width - px(2 * TOOLTIP_PAD))
        name_h = get_font(NAME_SIZE, "bold").get_height()
        line_h = get_font(TEXT_SIZE).get_height()
        height = px(2 * TOOLTIP_PAD + 4) + name_h + line_h * len(lines)

        # Beside the cursor; flip to the other side near a window edge, then
        # clamp so the card is always fully visible.  Never resize the card.
        gap, margin = px(TOOLTIP_GAP), px(4)
        mx, my = self._mouse_pos
        x, y = mx + gap, my + gap
        if x + width > config.WINDOW_W - margin:
            x = mx - gap - width
        if y + height > config.WINDOW_H - margin:
            y = my - gap - height
        x = max(margin, min(x, config.WINDOW_W - margin - width))
        y = max(margin, min(y, config.WINDOW_H - margin - height))
        box = pygame.Rect(x, y, width, height)
        pygame.draw.rect(surface, config.PANEL_BG, box, border_radius=px(5))
        pygame.draw.rect(surface, config.ACCENT, box,
                         width=max(1, px(1)), border_radius=px(5))
        tx, ty = box.x + px(TOOLTIP_PAD), box.y + px(TOOLTIP_PAD)
        draw_text(surface, entry.name, (tx, ty), NAME_SIZE, config.TEXT, kind="bold")
        ty += name_h + px(4)
        for line in lines:
            draw_text(surface, line, (tx, ty), TEXT_SIZE, config.TEXT_DIM)
            ty += line_h

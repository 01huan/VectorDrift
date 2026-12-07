"""Drawing for the Cloud Match panes: one live map per player.

Each pane shows the same world the solo game shows - starfield, grid, force
arrows, rocks, portals, pickups, target, ship and trail - drawn into a small
4:3 rectangle through its own :class:`~vector_drift.coords.Viewport`.  The
local pane is the real game state; the opponent's pane is a mirror built from
the snapshots it sends, so it never runs any simulation of its own.
"""

from __future__ import annotations

import logging
import math

import pygame

from .. import config, render, sprites
from ..config import px
from ..coords import Viewport

log = logging.getLogger(__name__)

TRAIL_LIMIT = 1500          # points kept when drawing a path
TRAIL_BREAK_M = 5.0         # a jump farther than this starts a new stroke
TRAIL_WIDTH = 2.4


class PaneRenderer:
    """The map half of one pane, with its caches (background, arrows)."""

    def __init__(self, rect):
        self.rect = None
        self.viewport = None
        self.background = None
        self.labels = None
        self._field_key = None
        self._field_layer = None
        self.set_rect(rect)

    # ------------------------------------------------------------------ setup
    def set_rect(self, rect):
        """Resize to ``rect`` (real px): rebuild the cached layers when it moved."""
        rect = pygame.Rect(rect)
        if self.rect == rect and self.viewport is not None:
            return
        self.rect = rect
        scale = min(rect.w / (2 * config.WORLD_HALF_W),
                    rect.h / (2 * config.WORLD_HALF_H))
        self.viewport = Viewport(tuple(rect), scale=max(scale, 1.0))
        self.space = render.make_plot_space(self.viewport)
        self.background = render.make_plot_background(self.viewport, space=self.space)
        self.labels = render.make_plot_labels(self.viewport)
        self._field_key = None
        self._field_layer = None

    def field_layer(self, field, version):
        """The arrow layer for ``field`` (cached until it or the rect changes)."""
        key = (version, self.rect.size, tuple(self.rect.topleft))
        if key == self._field_key:
            return self._field_layer
        layer = None
        if field is not None:
            try:
                layer, _max_force = render.make_field_layer(self.viewport, field)
            except Exception as exc:      # noqa: BLE001 - a preview never kills a frame
                log.debug("versus field layer skipped: %r", exc)
        self._field_key, self._field_layer = key, layer
        return layer

    # ------------------------------------------------------------------ draw
    def draw_base(self, surface, field=None, version=0):
        """Stars, grid, the player's force arrows and the tick labels."""
        surface.blit(self.background, self.rect.topleft)
        layer = self.field_layer(field, version) if field is not None else None
        if layer is not None:
            surface.blit(layer, self.rect.topleft)
        surface.blit(self.labels, self.rect.topleft)

    def draw_section(self, surface, level, section_index, section_total, pickups, holes,
                     launch, t, ship, target=True, flash=0.0):
        """One section's start, target and props, like the solo game draws it."""
        vp = self.viewport

        def at(x, y):
            return vp.to_screen(x, y)

        start = tuple(level.start)
        if section_index > 0:
            sprites.draw_checkpoint(surface, at(*start), vp.length(level.target_radius), t, ship)
        if launch is not None:
            launch = tuple(launch)
            if section_index == 0 and launch != start:
                pygame.draw.circle(surface, config.TEXT_FAINT, at(*start), px(2))
            sprites.draw_start_marker(surface, at(*launch), vp.length(0.45), t)

        if target:
            center, radius = at(*level.target_center), vp.length(level.target_radius)
            if section_index < section_total - 1:
                sprites.draw_checkpoint(surface, center, radius, t, ship)
            else:
                sprites.draw_target(surface, center, radius, t, flash)

        for obstacle in getattr(level, "obstacles", ()) or ():
            sprites.draw_obstacle(surface, at(*obstacle.center), vp.length(obstacle.radius),
                                  t, kind=getattr(obstacle, "kind", "bumper"),
                                  seed=(obstacle.center, obstacle.radius))
        for pickup in pickups or ():
            if getattr(pickup, "consumed", False):
                continue
            sprites.draw_pickup(surface, at(*pickup.center), vp.length(pickup.radius),
                                t, kind=pickup.kind)
        for i, hole in enumerate(holes or (), start=1):
            try:
                black = getattr(hole, "black_center", None)
                white = getattr(hole, "white_center", None)
                radius = getattr(hole, "radius", None)
                if black is None or white is None:
                    # A plain tuple pair (black, white[, radius]).
                    if not isinstance(hole, (tuple, list)) or len(hole) < 2:
                        continue
                    black, white = hole[0], hole[1]
                    if radius is None and len(hole) > 2:
                        radius = hole[2]
                radius = 0.5 if radius is None else radius
                sprites.draw_hole(surface, at(*black), vp.length(radius), t,
                                  kind="black", pair_index=i)
                sprites.draw_hole(surface, at(*white), vp.length(radius), t,
                                  kind="white", pair_index=i)
            except (pygame.error, TypeError, ValueError, OverflowError, MemoryError,
                    IndexError) as exc:
                log.debug("versus hole pair %d not drawn: %r", i, exc)

    def draw_path(self, surface, points, breaks=(), color=config.TRAIL):
        """A flight path as a polyline, split at wormhole jumps and at any jump."""
        points = list(points or ())
        if len(points) > TRAIL_LIMIT:
            cut = len(points) - TRAIL_LIMIT
            points = points[cut:]
            breaks = [b - cut for b in (breaks or ()) if b >= cut]
        if len(points) < 2:
            return
        vp = self.viewport
        breaks = set(breaks or ())
        width = max(1, round(TRAIL_WIDTH * config.UI_SCALE))
        cull = config.MAX_PX_CULL

        def screen(point):
            sx, sy = vp.to_screen(point[0], point[1])
            return (min(max(sx, -cull), vp.width + cull),
                    min(max(sy, -cull), vp.height + cull))

        stroke = []
        last = None
        for index, point in enumerate(points):
            try:
                p = screen(point)
            except (TypeError, ValueError, OverflowError):
                continue
            if last is not None and (index in breaks or math.dist(last, p) > TRAIL_BREAK_M * vp.scale):
                if len(stroke) >= 2:
                    pygame.draw.lines(surface, color, False, stroke, width)
                stroke = []
            stroke.append(p)
            last = p
        if len(stroke) >= 2:
            pygame.draw.lines(surface, color, False, stroke, width)

    def draw_ship(self, surface, pos, heading, ship, min_px=14):
        """The ship at ``pos`` (m), never smaller than ``min_px`` so it stays visible."""
        try:
            center = self.viewport.to_screen(pos[0], pos[1])
        except (TypeError, ValueError, OverflowError, IndexError):
            return
        size = max(px(min_px), self.viewport.length(getattr(ship, "length", 0.8)))
        sprites.draw_ship(surface, center, heading, size, ship)

    def draw_velocity(self, surface, pos, velocity):
        try:
            center = self.viewport.to_screen(pos[0], pos[1])
        except (TypeError, ValueError, OverflowError, IndexError):
            return
        sprites.draw_vector(surface, center, velocity, config.VELOCITY_VEC)


__all__ = ["PaneRenderer", "TRAIL_LIMIT", "TRAIL_BREAK_M"]

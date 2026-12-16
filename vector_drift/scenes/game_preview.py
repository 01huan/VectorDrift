"""Trajectory preview on the game screen: where the next launch goes in its first 1.5 s.

While setting up (no flight yet) and the field can be launched (no PROBLEMS
error, the launch-point check passed), the scene flies the next launch ahead
of time with trajectory_preview.compute_preview: the same Flight a launch
builds (_build_flight), with copies of the pickups, so nothing in the run
changes. In flight, and whenever launching is blocked, there is no preview.

It is recomputed only when something it depends on changes: the Fx/Fy text,
the slider values, the field, the launch point (a time-up resume moves it),
the pickups and rocks left, and the section on screen. One computation takes
about 2 ms on level 14 (Boomerang), so it runs on the frame of the change,
without a delay.

Drawn as a warm gold path with bright dots on it, one dot every DOT_EVERY_S
seconds of flight, so how close the dots sit shows where the ship is slow and
where it speeds up. The path runs through every physics step - the curve the
ship really flies, not chords between the dots. It has a dark under-line and
each dot an opaque core inside a dark ring (the field arrows are light, so a
plain light mark would vanish among them), plus a soft glow. A wormhole jump
splits the path instead of drawing a line across the map
(trajectory_preview.TrajectoryPreview.breaks); the line fades by flight
time over the whole path, so after a jump it goes on fading where it was. Above the field arrows and
the map's objects, under the ship. No mark for how the flight ends: the
preview shows the path, not the result.

Settings > Display > Trajectory preview turns it off (preferences
trajectory_preview); off means nothing is computed at all, and a change made
in the pause menu's settings takes effect on the next frame. Tutorial screens
and the lesson's pages have no preview (show_preview). LAN Match never has
one, whatever the setting: its screen (versus.py) is not a GameScene and has
no preview code, so every player plays with the same help.
"""

import copy
import logging

import pygame

from .. import tips
from ..config import MAX_PX_CULL, OUTLINE, px
from ..trajectory_preview import compute_preview
from .game_layout import SETUP

DOT_EVERY_S = 0.1               # one dot per this many seconds of flight
DOT_RADIUS = 3.0                # logical px: the bright core
DOT_RING = 1.6                  # logical px: the dark ring around the core
DOT_COLOR = (255, 206, 84, 255)  # warm gold: apart from the cool field arrows
DOT_RING_COLOR = (*OUTLINE, 200)
DOT_GLOW = (*DOT_COLOR[:3], 38)  # a soft halo, so the dot reads over anything
PATH_FADE = 0.45                # how much the path line fades from the ship to its end

log = logging.getLogger(__name__)


class GamePreviewMixin:
    show_preview = True             # False on tutorial screens and the lesson's pages

    preview = None                  # the TrajectoryPreview shown, else None
    _preview_key = None             # what it was computed from

    def _preview_wanted(self):
        """Whether this frame shows a preview at all (nothing is computed otherwise)."""
        return bool(self.show_preview and self._preview_setting_on() and self.state == SETUP
                    and self.valid and not getattr(self, "_params_dirty", False))

    def _preview_setting_on(self):
        """The player's setting (on when there are no saved preferences)."""
        preferences = getattr(getattr(self, "manager", None), "preferences", None)
        return getattr(preferences, "trajectory_preview", True) is not False

    def _preview_inputs(self):
        """Everything the previewed flight depends on, as a hashable key."""
        panel = getattr(self, "param_panel", None)
        params = tuple(sorted(panel.params().items())) if panel is not None else ()
        pickups = tuple((tuple(p.center), p.kind, bool(p.consumed)) for p in (self.pickups or ()))
        rocks = tuple(tuple(getattr(o, "center", ())) for o in (getattr(self.level, "obstacles", ()) or ()))
        return (tuple(self.editor.lines), params, getattr(self, "_field_version", 0),
                tuple(self.launch_pos), pickups, rocks, self.section_index, self.level.id)

    def _update_preview(self):
        """Recompute the preview if its inputs changed; drop it when none is wanted."""
        if not self._preview_wanted():
            self.preview = None
            self._preview_key = None
            return
        key = self._preview_inputs()
        if key == self._preview_key:
            return
        self._preview_key = key
        self.preview = self._compute_preview()
        if self.preview is not None:
            tips.show(self.manager, tips.PREVIEW)

    # --- drawing ----------------------------------------------------------------------
    def _draw_preview(self, surface):
        """The preview's path and dots on the plot (drawn once per preview, then blitted)."""
        preview = self.preview
        if preview is None or self.state != SETUP:
            return
        vp = self.camera
        plot = pygame.Rect(vp.rect)
        key = (id(preview), plot.size, vp.zoom)
        cached = getattr(self, "_preview_layer", None)
        if cached is None or cached[0] != key or cached[1] is not preview:
            layer = pygame.Surface(plot.size, pygame.SRCALPHA)
            core = max(1, px(DOT_RADIUS))
            ring = max(1, px(DOT_RING))
            glow = max(core + ring + 1, round(core * 2.2))
            centers = self._preview_centers(preview, plot, vp, glow)
            for center in centers:          # the halo first: a draw replaces pixels, not blends
                pygame.draw.circle(layer, DOT_GLOW, center, glow)
            self._draw_preview_path(layer, self._indexed_runs(preview, plot, vp),
                                    len(preview.points))
            for center in centers:
                pygame.draw.circle(layer, DOT_RING_COLOR, center, core + ring)
                pygame.draw.circle(layer, DOT_COLOR, center, core)
            cached = self._preview_layer = (key, preview, layer)
        surface.blit(cached[2], plot.topleft)

    @staticmethod
    def _preview_centers(preview, plot, vp, margin):
        """Plot-local centers of the dots that can be drawn (the rest are off the map)."""
        centers = []
        for x, y in preview.sampled(DOT_EVERY_S)[1:]:          # the ship covers the first
            try:
                sx, sy = vp.to_screen(x, y)
                center = (round(sx) - plot.x, round(sy) - plot.y)
            except (TypeError, ValueError, OverflowError):
                continue                    # far off the map (Unbound): nothing to draw
            if (-margin <= center[0] <= plot.w + margin
                    and -margin <= center[1] <= plot.h + margin):
                centers.append(center)      # outside the layer it is invisible anyway
        return centers

    @staticmethod
    def _indexed_runs(preview, plot, vp):
        """Every step's point as plot-local polylines of (step index, point).

        A run ends at a wormhole jump (the path never joins the two ends) and
        where a point cannot be drawn. Each point keeps its step index, so the
        path fades by flight time across the whole flight, jumps included.
        Coordinates are clamped to the plot plus a cull margin (as the trails
        are): pygame refuses coordinates that overflow a C int, and points
        that far out cannot show anyway.
        """
        cull = MAX_PX_CULL
        breaks = set(preview.breaks)
        runs, run = [], []
        for i, (x, y) in enumerate(preview.points):
            if i in breaks:
                if len(run) > 1:
                    runs.append(run)
                run = []
            try:
                sx, sy = vp.to_screen(x, y)
                run.append((i, (min(max(round(sx) - plot.x, -cull), plot.w + cull),
                                min(max(round(sy) - plot.y, -cull), plot.h + cull))))
            except (TypeError, ValueError, OverflowError):
                if len(run) > 1:
                    runs.append(run)
                run = []
        if len(run) > 1:
            runs.append(run)
        return runs

    def _draw_preview_path(self, layer, runs, total):
        """The path under the dots: a dark under-line, then the warm line fading ahead.

        The segment from step ``i`` fades by i / (total - 1) of the whole
        flight's ``total`` points, so a jump does not start the fade again.
        """
        width = max(1, px(DOT_RADIUS * 0.5))
        last = max(1, total - 1)
        for run in runs:
            points = [point for _i, point in run]
            pygame.draw.lines(layer, (*OUTLINE, 255), False, points, width + max(1, px(DOT_RING)))
            for (i, a), (_j, b) in zip(run, run[1:]):
                fade = 1.0 - PATH_FADE * i / last
                pygame.draw.line(layer, (*DOT_COLOR[:3], round(170 * fade)), a, b, width)

    def _compute_preview(self):
        """Fly the next launch ahead of time on copies of the pickups; None if that fails."""
        try:
            pickups = [copy.copy(p) for p in (self.pickups or ())]
            return compute_preview(self._build_flight(pickups))
        except Exception:  # noqa: BLE001 - a preview must never take the game screen down
            log.exception("trajectory preview failed")
            return None


__all__ = ["GamePreviewMixin"]

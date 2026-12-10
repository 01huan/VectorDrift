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

Drawn as small half-transparent white dots, one every DOT_EVERY_S seconds of
flight, so how close the dots sit shows where the ship is slow and where it
speeds up. Above the field arrows and the map's objects, under the ship. No
mark for how the flight ends: the preview shows the path, not the result.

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

from ..config import px
from ..trajectory_preview import compute_preview
from .game_layout import SETUP

DOT_EVERY_S = 0.1               # one dot per this many seconds of flight
DOT_RADIUS = 2.5                # logical px
DOT_COLOR = (255, 255, 255, 150)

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

    # --- drawing ----------------------------------------------------------------------
    def _draw_preview(self, surface):
        """The preview's dots on the plot (drawn once per preview, then blitted)."""
        preview = self.preview
        if preview is None or self.state != SETUP:
            return
        vp = self.camera
        plot = pygame.Rect(vp.rect)
        key = (id(preview), plot.size, vp.zoom)
        cached = getattr(self, "_preview_layer", None)
        if cached is None or cached[0] != key or cached[1] is not preview:
            layer = pygame.Surface(plot.size, pygame.SRCALPHA)
            radius = max(1, px(DOT_RADIUS))
            for x, y in preview.sampled(DOT_EVERY_S)[1:]:      # the ship covers the first
                try:
                    sx, sy = vp.to_screen(x, y)
                    pygame.draw.circle(layer, DOT_COLOR, (round(sx) - plot.x, round(sy) - plot.y),
                                       radius)
                except (TypeError, ValueError, OverflowError):
                    continue                # far off the map (Unbound): nothing to draw
            cached = self._preview_layer = (key, preview, layer)
        surface.blit(cached[2], plot.topleft)

    def _compute_preview(self):
        """Fly the next launch ahead of time on copies of the pickups; None if that fails."""
        try:
            pickups = [copy.copy(p) for p in (self.pickups or ())]
            return compute_preview(self._build_flight(pickups))
        except Exception:  # noqa: BLE001 - a preview must never take the game screen down
            log.exception("trajectory preview failed")
            return None


__all__ = ["GamePreviewMixin"]

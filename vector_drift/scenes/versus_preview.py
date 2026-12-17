"""LAN Match trajectory preview: the host's choice, flown and drawn per player.

The host decides in the lobby whether the match shows the trajectory preview
(off by default); the choice travels with the match, so every player gets the
same help.  When it is on, each player sees the preview of their OWN next
launch in their own pane: the flight is built exactly like a real launch
(VersusPlayer.make_flight) on copies of the pickups, so nothing of the run is
consumed.

The picture is the solo game's (game_preview.build_preview_layer): the same
gold path, dots, fade and wormhole breaks.  It is cached per preview and pane,
so it is rebuilt only when the path or the pane changed, and it is recomputed
only when something the previewed flight depends on changed.
"""

from __future__ import annotations

import copy
import logging

from ..trajectory_preview import compute_preview
from ..versus_match import SETUP
from .game_preview import build_preview_layer

log = logging.getLogger(__name__)


class VersusPreviewMixin:
    """VersusScene methods: see the module docstring."""

    preview_enabled = False         # the host's choice for this match
    preview = None                  # the TrajectoryPreview drawn, else None
    _preview_key = None             # what it was computed from
    _preview_layer = None           # (key, preview, surface) of the last drawing

    def _preview_wanted(self):
        """Whether this frame shows a preview at all (nothing is computed otherwise)."""
        return bool(self.preview_enabled and self.me.phase == SETUP and self.me.valid
                    and not self.finished and not self._connection_lost)

    def _preview_inputs(self):
        """Everything the previewed flight depends on, as a hashable key."""
        me = self.me
        pickups = tuple((tuple(p.center), p.kind, bool(p.consumed))
                        for p in (me.pickups or ()))
        rocks = tuple(tuple(getattr(o, "center", ()))
                      for o in (getattr(me.level, "obstacles", ()) or ()))
        return (me.fx_text, me.fy_text, me.section_index, tuple(me.launch_pos),
                pickups, rocks)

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

    def _compute_preview(self):
        """Fly the next launch ahead of time on copies of the pickups; None if that fails."""
        try:
            pickups = [copy.copy(p) for p in (self.me.pickups or ())]
            return compute_preview(self.me.make_flight(pickups))
        except Exception:  # noqa: BLE001 - a preview must never take the match down
            log.exception("LAN Match trajectory preview failed")
            return None

    def _draw_preview(self, surface, renderer):
        """The local player's preview over their map (nothing in flight or when off)."""
        preview = self.preview
        if preview is None or self.me.phase != SETUP:
            return
        plot = renderer.rect
        vp = renderer.viewport
        key = (id(preview), plot.size, vp.scale, plot.topleft)
        cached = self._preview_layer
        if cached is None or cached[0] != key or cached[1] is not preview:
            cached = self._preview_layer = (key, preview,
                                            build_preview_layer(preview, plot, vp))
        surface.blit(cached[2], plot.topleft)


__all__ = ["VersusPreviewMixin"]

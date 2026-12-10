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

Tutorial screens and the lesson's pages have no preview (show_preview).
"""

import copy
import logging

from ..trajectory_preview import compute_preview
from .game_layout import SETUP

log = logging.getLogger(__name__)


class GamePreviewMixin:
    show_preview = True             # False on tutorial screens and the lesson's pages

    preview = None                  # the TrajectoryPreview shown, else None
    _preview_key = None             # what it was computed from

    def _preview_wanted(self):
        """Whether this frame shows a preview at all (nothing is computed otherwise)."""
        return bool(self.show_preview and self.state == SETUP and self.valid
                    and not getattr(self, "_params_dirty", False))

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

    def _compute_preview(self):
        """Fly the next launch ahead of time on copies of the pickups; None if that fails."""
        try:
            pickups = [copy.copy(p) for p in (self.pickups or ())]
            return compute_preview(self._build_flight(pickups))
        except Exception:  # noqa: BLE001 - a preview must never take the game screen down
            log.exception("trajectory preview failed")
            return None


__all__ = ["GamePreviewMixin"]

"""Hover coordinate readout for the game plot: (x, y) in metres under the mouse.

The badge is drawn only while the pointer is on the map and no modal owns the
screen.  During a section pan the world is drawn with a moving offset that the
camera does not know, so the readout is hidden there rather than showing a
wrong point.
"""

from ..coordinate_readout import draw_coordinate_readout, point_under
from .game_layout import PANNING, map_modal_open


class GameCoordinateRenderMixin:

    def _coordinate_readout_pos(self):
        """Where the readout may follow the mouse, or None while it may not."""
        if self.state == PANNING or map_modal_open(self):
            return None
        pos = getattr(self, "_mouse_pos", (-1, -1))
        overlay = getattr(self, "builder_overlay_at", None)
        if overlay is not None and overlay(pos):
            return None                          # on the Blocks tab's box, not the map
        return pos

    def _coordinate_point(self):
        """The world point under the mouse, or None (off the plot, or hidden)."""
        pos = self._coordinate_readout_pos()
        return None if pos is None else point_under(pos, self.camera)

    def _draw_coordinate_readout(self, surface):
        """Draw the hovered (x, y) badge on the plot; returns its rect (or None)."""
        pos = self._coordinate_readout_pos()
        if pos is None:
            return None
        return draw_coordinate_readout(surface, pos, self.camera)

"""Drawing block guides (block_guides.py) on the map.

A violet apart from the cool field arrows, the gold trajectory preview and
the force and velocity arrows: dashed lines, a Swirl's center dot and turning
arrow, and a faint shade of the side where a Switch works. Line widths scale
with px(). Everything is drawn on one layer the size of the plot, so nothing
spills outside the map, and the layer is redrawn only when the blocks, the
plot or the zoom change.

The game screen draws its ``guide_blocks`` (the lesson's block pages) and
the Blocks tab's blocks (game_builder.builder_guide_groups) with this above
the field arrows and under the map objects, the preview and the ship
(game_render_world._draw_plot).
"""

import math

import pygame

from ..block_guides import GuideCenter, GuideLine, GuideRegion, GuideTurn, block_guides
from ..config import OUTLINE, px

GUIDE_COLOR = (214, 120, 255)           # violet
LINE_ALPHA = 230
REGION_ALPHA = 30                       # the Switch shade: faint
LINE_W = 2.0                            # logical px
DASH, DASH_GAP = 10.0, 7.0              # logical px
DOT_R = 4.5                             # the Swirl center
HEAD = 9.0                              # the Swirl arrowhead
FAINT_ALPHA = 100                       # whole-layer fade of the blocks not selected (Blocks tab)


def line_width():
    return max(1, px(LINE_W))


def _dashed(layer, color, start, end, width):
    """A dashed line from ``start`` to ``end`` (plot-local px)."""
    length = math.dist(start, end)
    if length < 1:
        return
    ux, uy = (end[0] - start[0]) / length, (end[1] - start[1]) / length
    dash, gap = max(2, px(DASH)), max(2, px(DASH_GAP))
    pos = 0.0
    while pos < length:
        stop = min(pos + dash, length)
        a = (start[0] + ux * pos, start[1] + uy * pos)
        b = (start[0] + ux * stop, start[1] + uy * stop)
        pygame.draw.line(layer, color, a, b, width)
        pos = stop + gap


class GuideLayer:
    """Draws the guides of a list of blocks; keeps the drawing until they change."""

    def __init__(self):
        self._key = None
        self._layer = None

    def draw(self, surface, blocks, vp, alpha=255):
        """The guides of ``blocks`` on ``surface``, in ``vp``'s plot (a coords.Viewport).

        ``alpha`` (0-255) fades the whole drawing: the game's Blocks tab draws
        the blocks it has not selected fainter (FAINT_ALPHA).
        """
        plot = pygame.Rect(vp.rect)
        key = (tuple(blocks), tuple(plot), vp.zoom)
        if key != self._key:
            self._key = key
            self._layer = self._build(blocks, vp, plot)
        if self._layer is not None:
            self._layer.set_alpha(alpha)
            surface.blit(self._layer, plot.topleft)

    def _build(self, blocks, vp, plot):
        guides = [g for block in blocks for g in block_guides(block)]
        if not guides:
            return None
        layer = pygame.Surface(plot.size, pygame.SRCALPHA)

        def local(point):
            sx, sy = vp.to_screen(*point)
            return (sx - plot.x, sy - plot.y)

        line = (*GUIDE_COLOR, LINE_ALPHA)
        width = line_width()
        for g in guides:                # every shade first, so lines stay on top
            if isinstance(g, GuideRegion):
                pygame.draw.polygon(layer, (*GUIDE_COLOR, REGION_ALPHA), [local(p) for p in g.polygon])
        for g in guides:
            if isinstance(g, GuideLine):
                _dashed(layer, line, local(g.start), local(g.end), width)
            elif isinstance(g, GuideTurn):
                points = [local(p) for p in g.points()]
                pygame.draw.lines(layer, line, False, points, width + 1)
                self._arrowhead(layer, line, points[-2], points[-1])
            elif isinstance(g, GuideCenter):
                center = local(g.point)
                pygame.draw.circle(layer, (*OUTLINE, 255), center, px(DOT_R) + max(1, px(1.5)))
                pygame.draw.circle(layer, (*GUIDE_COLOR, 255), center, px(DOT_R))
        return layer

    @staticmethod
    def _arrowhead(layer, color, before, tip):
        dx, dy = tip[0] - before[0], tip[1] - before[1]
        norm = math.hypot(dx, dy) or 1.0
        ux, uy = dx / norm, dy / norm
        size = px(HEAD)
        back = (tip[0] - ux * size, tip[1] - uy * size)
        left = (back[0] - uy * size * 0.55, back[1] + ux * size * 0.55)
        right = (back[0] + uy * size * 0.55, back[1] - ux * size * 0.55)
        pygame.draw.polygon(layer, color, [tip, left, right])


__all__ = ["GUIDE_COLOR", "FAINT_ALPHA", "GuideLayer", "line_width"]

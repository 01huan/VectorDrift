"""The pages of the lesson "What is a vector field?" (shown by lesson.LessonScene).

A page runs a game scene (``game``), whose plot the lesson draws as the map,
and draws what belongs to it alone.
"""

import pygame

from .. import config, sprites
from ..config import px
from ..field_readout import map_point, readout_text, world_point
from ..tutorial import TutorialMap
from ..ui_fonts import draw_text
from .tutorial_play import TutorialGameScene

CAPTION_GAP = 12                # from the map's bottom to the line below it (logical px)
READOUT_SIZE = 20
DOT_R = 6


# --- the maps ------------------------------------------------------------------------------
class FieldMapScene(TutorialGameScene):
    """A field's arrows on the ordinary map: no ship, nothing flies."""

    def __init__(self, manager, title, force, restore):
        level = TutorialMap(start=(0.0, 0.0), target=None).level(title)
        super().__init__(manager, level, force[0], force[1], restore)

    def handle_event(self, event):
        pass                            # only looked at

    def draw(self, surface):
        surface.fill(config.BG)
        surface.blit(self._plot_base_surface(), (self.viewport.left, self.viewport.top))


# --- the pages -----------------------------------------------------------------------------
class LessonPageView:
    """A page: its map and nothing else."""

    def __init__(self, screen, spec):
        self.screen = screen            # the LessonScene
        self.spec = spec                # the tutorial.LessonPage
        self.game = self._make_game()

    def _make_game(self):
        force = self.spec.force or self.spec.examples[0].part.force
        return FieldMapScene(self.screen.manager, self.spec.title, force, self.screen.restore)

    def handle_event(self, event):
        pass

    def update(self, dt):
        self.game.update(dt)

    def draw(self, surface):
        pass

    def on_exit(self):
        self.game.on_exit()


class ReadPage(LessonPageView):
    """Page 1: the mouse reads the force at the nearest half-meter point of the map."""

    @property
    def point(self):
        return map_point(self.screen.mouse, self.screen.map_rect)

    @property
    def force(self):
        return None if self.point is None else self.game.field.at(*self.point)

    @property
    def text(self):
        return readout_text(self.point, self.force)

    def draw(self, surface):
        rect = self.screen.map_rect
        if self.point is not None:
            self._draw_point(surface, rect)
        draw_text(surface, self.text, (rect.centerx, rect.bottom + px(CAPTION_GAP)), READOUT_SIZE,
                  config.TEXT, kind="mono", anchor="midtop")

    def _draw_point(self, surface, rect):
        """The force's arrow and a dot where it is read, in the force colour of the ship's arrow."""
        clip = surface.get_clip()
        surface.set_clip(rect)
        spot = world_point(self.point, rect)
        sprites.draw_vector(surface, spot, self.force, config.FORCE_VEC)
        pygame.draw.circle(surface, config.OUTLINE, spot, px(DOT_R + 2))
        pygame.draw.circle(surface, config.FORCE_VEC, spot, px(DOT_R))
        surface.set_clip(clip)


PAGES = {"read": ReadPage}              # kind -> LessonPageView


def make_page(screen, spec):
    return PAGES.get(spec.kind, LessonPageView)(screen, spec)


__all__ = ["FieldMapScene", "LessonPageView", "make_page"]

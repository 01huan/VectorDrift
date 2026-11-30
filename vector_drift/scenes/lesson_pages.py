"""The pages of the lesson "What is a vector field?" (shown by lesson.LessonScene).

A page runs a game scene (``game``), whose plot the lesson draws as the map,
and draws what belongs to it alone.
"""

from .. import config
from ..tutorial import TutorialMap
from .tutorial_play import TutorialGameScene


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


PAGES = {}                              # kind -> LessonPageView


def make_page(screen, spec):
    return PAGES.get(spec.kind, LessonPageView)(screen, spec)


__all__ = ["FieldMapScene", "LessonPageView", "make_page"]

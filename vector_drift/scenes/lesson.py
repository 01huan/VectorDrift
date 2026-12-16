"""The lesson "What is a vector field?": three pages from tutorial.toml's [lesson].

  header - Back on the left, the lesson's title, the page number on the right.
  left   - the page's title and text, and below them what the page works with.
  right  - the map: the ordinary game screen's plot (grid, field arrows,
           coordinates, ship), drawn full size off-screen and smoothscaled
           into place.
  bottom - Prev and Next; page 1 has no Prev, the last page has Done instead
           of Next.

Back and Esc return to the Tutorial menu, or to ``after(manager)`` when the
caller gave one (the first Start passes level select); Done goes to level
select. Each
page (lesson_pages.py) runs a TutorialGameScene, so nothing counts for coins,
progress, replays or achievements. The session's formulas, ship and level are
borrowed once for the whole lesson and given back however it is left.
"""

import pygame

from .. import config
from ..config import px
from ..tutorial import tutorial
from ..ui import Button
from ..ui_fonts import draw_text
from .base import Scene
from .game_layout import R
from .lesson_pages import make_page
from .tutorial_play import borrow_session, draw_rich, give_back_session, rich_height

HEADER_Y = 30                   # centre line of the header row (logical px, like all below)
BACK = (20, 13, 96, 34)
COLUMN = (20, 472)              # the left column: x, width
TITLE_Y = 66
TEXT_Y, TEXT_SIZE = 106, 16
CONTROLS_Y = 296                # the editor of the pages that have one starts here
MAP = (516, 62, 744, 558)       # 4:3, like the game's plot
BUTTON_SIZE = (120, 40)
BUTTONS_Y = 664
FRAME_EDGE = (60, 80, 120)


class LessonScene(Scene):
    music = "level"
    counts_for_progress = False         # achievements ignore this screen

    def __init__(self, manager, index=0, after=None):
        super().__init__(manager)
        self.after = after              # after(manager): where Back and Esc go; None: the menu
        self.lesson = tutorial().lesson
        self.restore = borrow_session(self.session)
        self.map_rect = R(*MAP)
        self._full = self._surface((config.WINDOW_W, config.WINDOW_H))
        self._shrunk = pygame.Surface(self.map_rect.size, 0, self._full)
        self.back_button = Button(R(*BACK), "Back", style="plain", font_size=15)
        x, w = COLUMN
        self.prev_button = Button(R(x, BUTTONS_Y, *BUTTON_SIZE), "Prev", style="plain", font_size=17)
        self.next_button = Button(R(x + w - BUTTON_SIZE[0], BUTTONS_Y, *BUTTON_SIZE), "Next",
                                  font_size=17)
        self.mouse = (-1, -1)
        self.page = None
        self._open_page(self._resume_index(index))

    def _resume_index(self, index):
        """Where to reopen: the first page not done yet, unless the lesson is done."""
        saved = (getattr(self.session, "tutorial_progress", None) or {}).get("lesson", 0)
        if (index == 0 and isinstance(saved, int) and not isinstance(saved, bool)
                and 0 < saved < len(self.lesson.pages)):
            return saved
        return index

    def _mark_progress(self, value):
        """Remember the pages completed (the Tutorial menu resumes from it)."""
        progress = dict(getattr(self.session, "tutorial_progress", None) or {})
        saved = progress.get("lesson", 0)
        progress["lesson"] = max(saved if isinstance(saved, int) else 0, value)
        self.session.tutorial_progress = progress

    @staticmethod
    def _surface(size):
        surface = pygame.Surface(size)
        return surface.convert() if pygame.display.get_surface() is not None else surface

    # --- pages ------------------------------------------------------------------------
    def _open_page(self, index):
        """Show page ``index``, always as it starts."""
        if self.page is not None:
            self.page.on_exit()
        self.index = index
        self.next_button.label = "Done" if self.on_last_page else "Next"
        self.page = make_page(self, self.lesson.pages[index])

    @property
    def on_last_page(self):
        return self.index == len(self.lesson.pages) - 1

    @property
    def counter_text(self):
        return f"{self.index + 1} / {len(self.lesson.pages)}"

    @property
    def text_bottom(self):
        """Where the page's text ends (px)."""
        return px(TEXT_Y) + rich_height(self.page.spec.text, px(COLUMN[1]), TEXT_SIZE)

    @property
    def controls_top(self):
        """Where the room for the page's own controls starts (px)."""
        return px(CONTROLS_Y)

    @property
    def column(self):
        """The left column (px), from the room for the page's controls down."""
        top = self.controls_top
        return pygame.Rect(px(COLUMN[0]), top, px(COLUMN[1]), px(BUTTONS_Y) - top)

    def buttons(self):
        """The buttons this page has, in reading order."""
        prev = [self.prev_button] if self.index > 0 else []
        return [self.back_button, *prev, self.next_button]

    # --- leaving ----------------------------------------------------------------------
    def _give_back(self):
        saved, self.restore = self.restore, None
        give_back_session(self.session, saved)      # once: later changes are not ours to undo

    def _leave(self, scene_class):
        self._give_back()                           # before the next screen reads the session
        self.manager.switch(scene_class(self.manager))

    def to_menu(self):
        """Back and Esc: the Tutorial menu, or ``after`` when given."""
        if self.after is not None:
            self._leave(self.after)
            return
        from .tutorial_menu import TutorialMenuScene
        self._leave(TutorialMenuScene)

    def to_levels(self):
        from .levels import LevelSelectScene
        self._leave(LevelSelectScene)

    def on_exit(self):
        self.page.on_exit()
        self._give_back()

    # --- input ------------------------------------------------------------------------
    def handle_event(self, event):
        if event.type == pygame.MOUSEMOTION:
            self.mouse = event.pos
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.audio.play("click")
            self.to_menu()
            return
        for button in self.buttons():
            if button.handle_event(event) == "click":
                self.audio.play("click")
                self._pressed(button)
                return
        self.page.handle_event(event)

    def _pressed(self, button):
        if button is self.back_button:
            self.to_menu()
        elif button is self.prev_button:
            self._open_page(self.index - 1)
        elif self.on_last_page:
            self._mark_progress(len(self.lesson.pages))
            self.to_levels()
        else:
            self._mark_progress(self.index + 1)
            self._open_page(self.index + 1)

    def update(self, dt):
        self.page.update(dt)

    # --- drawing ----------------------------------------------------------------------
    def draw(self, surface):
        surface.fill(config.BG)
        draw_text(surface, self.lesson.title, (config.WINDOW_W // 2, px(HEADER_Y)), 24, config.TEXT,
                  kind="bold", anchor="center")
        draw_text(surface, self.counter_text, (self.map_rect.right, px(HEADER_Y)), 17, config.TEXT_DIM,
                  kind="bold", anchor="midright")
        x, width = px(COLUMN[0]), px(COLUMN[1])
        draw_text(surface, self.page.spec.title, (x, px(TITLE_Y)), 22, config.ACCENT, kind="bold")
        draw_rich(surface, self.page.spec.text, (x, px(TEXT_Y)), width, TEXT_SIZE)
        self._draw_map(surface)
        self.page.draw(surface)
        for button in self.buttons():
            button.draw(surface)

    def _draw_map(self, surface):
        """The game screen's plot drawn full size, then smoothscaled into the map."""
        game = self.page.game
        game.draw(self._full)
        plot = pygame.Rect(game.camera.rect).clip(self._full.get_rect())
        pygame.transform.smoothscale(self._full.subsurface(plot), self.map_rect.size, self._shrunk)
        surface.blit(self._shrunk, self.map_rect)
        pygame.draw.rect(surface, FRAME_EDGE, self.map_rect, max(1, px(1)))


__all__ = ["LessonScene", "MAP", "COLUMN", "CONTROLS_Y"]

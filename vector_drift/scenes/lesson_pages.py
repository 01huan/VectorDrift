"""The pages of a lesson (shown by lesson.LessonScene), by kind.

"read", "examples" and "try" are the pages of "What is a vector field?";
"block" is a page of "Field Blocks" (lesson_block_page.py). A page runs a
game scene (``game``), whose plot the lesson draws as the map, and draws what
belongs to it alone.
"""

import math

import pygame

from .. import config, sprites
from ..config import px
from ..field_readout import map_point, readout_text, world_point
from ..tutorial import GuideItem, TutorialMap
from ..ui import Button, fit_text, wrap_text
from ..ui_fonts import draw_text
from .field_guide import GuideDemoScene
from .formula_help import function_signatures
from .game_layout import SETUP
from .tutorial_play import TutorialGameScene, draw_rich

CAPTION_GAP = 12                # from the map's bottom to the line below it (logical px)
READOUT_SIZE = 20
CAPTION_SIZE = 15
EXAMPLE_H, EXAMPLE_GAP = 30, 12     # page 2's buttons
EXAMPLE_TOP = 6                     # ... this far below the map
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


class ExampleScene(GuideDemoScene):
    """A chosen example's clip: it plays, holds its last frame a second, plays again."""

    hold_s = 1.0

    def __init__(self, manager, examples, restore):
        self.items = [GuideItem(example.label, "", (example.part,)) for example in examples]
        super().__init__(manager, self.items[0], restore)

    def choose(self, k):
        """Play example ``k`` from its start at once, whatever was playing."""
        self.audio.stop_loop("thruster_loop")
        self.item = self.items[k]
        self.part_index = -1
        self._next_clip()

    def _refresh_buttons(self):
        super()._refresh_buttons()
        self.editor.enabled = False         # the formulas are only shown


class TryScene(TutorialGameScene):
    """The player's formulas on an empty map: Play, Stop, and again from the start."""

    FAST_SPEED = 10.0               # m/s: the try page's task

    def __init__(self, manager, spec, restore):
        super().__init__(manager, spec.map.level(spec.title), spec.force[0], spec.force[1], restore)
        self.max_speed = 0.0
        self.fast = False           # the task was reached (kept across launches)

    def _end_flight(self, outcome):
        """However the flight ended, the ship just stays there until the next Play."""
        self.audio.stop_loop("thruster_loop")
        self._sync_trail()
        self.state = SETUP
        self._validate()                    # the next launch is from the start: check there

    def update(self, dt):
        flying = self.flight is not None and self.flight.running
        super().update(dt)
        flight = self.flight
        if flying and flight is not None:      # the last step's speed counts too
            self.max_speed = max(self.max_speed, math.hypot(flight.vx, flight.vy))
            if self.max_speed >= self.FAST_SPEED:
                self.fast = True

    def _draw_section(self, surface, level, pickups, holes, offset, **kwargs):
        kwargs.setdefault("target", False)  # there is no planet here
        super()._draw_section(surface, level, pickups, holes, offset, **kwargs)

    def draw(self, surface):
        """The map only: the lesson draws the editor in its own column."""
        surface.fill(config.BG)
        self._draw_plot(surface)


# --- the pages -----------------------------------------------------------------------------
class LessonPageView:
    """What every page has: its map (``game``), and an editor if it asks for one."""

    def __init__(self, screen, spec):
        self.screen = screen            # the LessonScene
        self.spec = spec                # the tutorial.LessonPage
        self.game = self._make_game()

    def _make_game(self):
        raise NotImplementedError

    @property
    def title(self):
        """The page's title as the lesson shows it."""
        return self.spec.title

    def handle_event(self, event):
        pass

    def update(self, dt):
        self.game.update(dt)

    def draw(self, surface):
        pass

    # --- the game's own editor, in the lesson's left column ------------------------------
    def _place_editor(self):
        editor, run = self.game.editor, self.game.run_button
        editor.rect.topleft = (self.screen.column.x, self.screen.controls_top)
        editor.rect.w = self.screen.column.w
        header = editor.header_rect
        run.rect.topleft = (header.right - px(30), header.y + px(3))

    def _draw_editor(self, surface):
        """The formulas, PROBLEMS and TELEMETRY."""
        game = self.game
        game.editor.draw(surface)
        game._draw_telemetry(surface, game.editor.footer_body)

    def on_exit(self):
        self.game.on_exit()


class ReadPage(LessonPageView):
    """Page 1: the mouse reads the force at the nearest half-meter point of the map."""

    def _make_game(self):
        return FieldMapScene(self.screen.manager, self.spec.title, self.spec.force, self.screen.restore)

    @property
    def point(self):
        return map_point(self.screen.mouse, self.screen.map_rect)

    @property
    def force(self):
        """The force at the hovered point, or None where it is undefined.

        A pole or a domain edge under the mouse must not end the lesson: the
        readout says the force cannot be used there instead.
        """
        if self.point is None:
            return None
        try:
            return self.game.field.at(*self.point)
        except (ArithmeticError, ValueError, TypeError, OverflowError):
            return None

    @property
    def text(self):
        return readout_text(self.point, self.force)

    def draw(self, surface):
        rect = self.screen.map_rect
        force = self.force
        if self.point is not None and force is not None:
            self._draw_point(surface, rect, force)
        draw_text(surface, readout_text(self.point, force),
                  (rect.centerx, rect.bottom + px(CAPTION_GAP)), READOUT_SIZE,
                  config.TEXT, kind="mono", anchor="midtop")

    def _draw_point(self, surface, rect, force):
        """The force's arrow and a dot where it is read, in the force colour of the ship's arrow."""
        clip = surface.get_clip()
        surface.set_clip(rect)
        spot = world_point(self.point, rect)
        sprites.draw_vector(surface, spot, force, config.FORCE_VEC)
        pygame.draw.circle(surface, config.OUTLINE, spot, px(DOT_R + 2))
        pygame.draw.circle(surface, config.FORCE_VEC, spot, px(DOT_R))
        surface.set_clip(clip)


class ExamplesPage(LessonPageView):
    """Page 2: a button per example below the map; the chosen one flies over and over."""

    def __init__(self, screen, spec):
        super().__init__(screen, spec)
        self.chosen = 0
        self._place_editor()
        area, n = screen.map_rect, len(spec.examples)
        width = (area.w - (n - 1) * px(EXAMPLE_GAP)) // n
        self.example_buttons = [
            Button((area.x + k * (width + px(EXAMPLE_GAP)), area.bottom + px(EXAMPLE_TOP), width,
                    px(EXAMPLE_H)), example.label, style="plain", font_size=15)
            for k, example in enumerate(spec.examples)]
        self._mark_chosen()

    def _make_game(self):
        return ExampleScene(self.screen.manager, self.spec.examples, self.screen.restore)

    def _mark_chosen(self):
        for k, button in enumerate(self.example_buttons):
            button.style = "primary" if k == self.chosen else "plain"

    def choose(self, k):
        self.chosen = k
        self._mark_chosen()
        self.game.choose(k)

    def handle_event(self, event):
        for k, button in enumerate(self.example_buttons):
            if button.handle_event(event) == "click":
                self.screen.audio.play("click")
                self.choose(k)
                return

    def draw(self, surface):
        self._draw_editor(surface)
        for button in self.example_buttons:
            button.draw(surface)
        rect = self.screen.map_rect
        draw_rich(surface, self.spec.examples[self.chosen].part.text,
                  (rect.x, self.example_buttons[0].rect.bottom + px(EXAMPLE_TOP)), rect.w, CAPTION_SIZE)


class TryPage(LessonPageView):
    """Page 3: the game's own editor, Play and Stop on an empty map, the function list."""

    FUNCTIONS_H = 34

    def __init__(self, screen, spec):
        super().__init__(screen, spec)
        self._place_editor()
        self.show_functions = False
        self.functions_button = Button(
            (self.screen.column.x, self.game.editor.rect.bottom + px(10),
             self.screen.column.w, px(self.FUNCTIONS_H)),
            "Show all functions", style="plain", font_size=14)

    def _make_game(self):
        return TryScene(self.screen.manager, self.spec, self.screen.restore)

    def handle_event(self, event):
        if self.functions_button.handle_event(event) == "click":
            self.screen.audio.play("click")
            self.show_functions = not self.show_functions
            self.functions_button.label = ("Hide functions" if self.show_functions
                                           else "Show all functions")
            return
        self.game.handle_event(event)

    def draw(self, surface):
        self._draw_editor(surface)
        self.game.run_button.draw(surface)
        self.functions_button.draw(surface)
        if self.show_functions:
            self._draw_functions(surface)
        if self.game.fast and self.spec.success:
            # One line under the map: the map's bottom is just above the buttons.
            text = fit_text(self.spec.success, self.screen.map_rect.w, 15)
            draw_text(surface, text, (self.screen.map_rect.x, self.screen.map_rect.bottom + px(10)),
                      15, config.SUCCESS)

    def _draw_functions(self, surface):
        """Every function signature, wrapped under its button (from the registry)."""
        x = self.screen.column.x
        y = self.functions_button.rect.bottom + px(8)
        clip = surface.get_clip()
        surface.set_clip(self.screen.column.clip(clip))   # never under Prev / Next
        for line in wrap_text(function_signatures(), 13, self.screen.column.w):
            draw_text(surface, line, (x, y), 13, config.TEXT_DIM)
            y += px(17)
        surface.set_clip(clip)


PAGES = {"read": ReadPage, "examples": ExamplesPage, "try": TryPage}


def make_page(screen, spec):
    if spec.kind == "block":
        from .lesson_block_page import BlockPageView
        return BlockPageView(screen, spec)
    return PAGES[spec.kind](screen, spec)


__all__ = ["FieldMapScene", "LessonPageView", "make_page"]

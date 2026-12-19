"""A page of the lesson "Field Blocks" (kind = "block"): one block to adjust, a planet to reach.

  left column  the page's title (with a check mark once cleared) and text,
               then the fixed blocks as read-only lines ("... (fixed)"), the
               block editor (only the page's editable params and options),
               the live formula Fx = ..., Fy = ... the blocks make, the goal,
               and "Cleared!" once the planet has been reached
  map          the ordinary game screen's plot: grid, field arrows, start,
               planet, rocks, every block's guides, and the trajectory
               preview when the player's setting has it on
  under it     Reset and Launch

Lives are endless. Launch flies; in flight the editor is locked and Launch
becomes Stop, which ends the flight and puts the ship back at the start with
the values kept. However the flight ends, the ship goes back to the start
with the values kept, so the next try can start at once (a reached planet
first gets its moment). Reaching the planet clears the page
(LessonScene.mark_cleared). Reset puts the page's own values back and the
ship at the start, stopping a flight in progress.

The path the last flight took (reached, missed or stopped) stays on the map,
faint like the game's earlier legs of a run (HISTORY_ALPHA) but pale blue,
apart from the gold preview, so the player can compare it with the preview
of the values they are trying next. The next Launch and Reset clear it.
"""

import pygame

from .. import config
from ..config import MAX_PX_CULL, px
from ..field_blocks import compose, describe_entry
from ..i18n import translate, verbatim
from ..physics import Outcome
from ..ui import Button, draw_text, fit_text, wrap_text
from .block_editor import BlockEditor
from .game_layout import ARRIVED, FLIGHT, HISTORY_ALPHA, OUTCOME_TEXT, SETUP
from .lesson import BUTTON_SIZE, BUTTONS_Y, COLUMN, TEXT_SIZE, TEXT_Y
from .lesson_pages import LessonPageView
from .tutorial_play import TutorialGameScene, rich_height

SECTION_GAP = 14                # logical px between the column's parts
FIXED_SIZE, FIXED_H = 15, 24
FORMULA_SIZE, FORMULA_H = 16, 26
GOAL_SIZE, GOAL_H = 15, 22
CLEARED_SIZE = 18
CLEARED_COLOR = config.VELOCITY_VEC
CHECK = " ✓"               # after a cleared page's title
MAP_BUTTON_GAP = 12
LAST_PATH_COLOR = (190, 220, 255)   # pale blue: apart from the gold preview and the gold trail
LAST_PATH_ALPHA = HISTORY_ALPHA     # as faint as the game's earlier legs of a run
LAST_PATH_W = 2.4                   # logical px, like the trail


def path_runs(points, breaks):
    """``points`` split where a wormhole jump starts a new run (``breaks``: those indices)."""
    cut = sorted({0, *breaks, len(points)})
    return [list(points[lo:hi]) for lo, hi in zip(cut, cut[1:]) if hi > lo]


class BlockMapScene(TutorialGameScene):
    """The page's map: its blocks' field, guides and preview, flown again and again."""

    show_preview = True             # the player's setting decides (GamePreviewMixin)

    def __init__(self, manager, spec, blocks, restore, on_reached):
        fx, fy = compose(blocks)
        super().__init__(manager, spec.map.level(spec.title), fx, fy, restore)
        self.guide_blocks = tuple(blocks)
        self.on_reached = on_reached
        self.last_path = None           # (points, breaks) of the last flight, or None
        self._last_path_layer = None

    def set_blocks(self, blocks):
        """The blocks changed: new formulas, arrows and guides."""
        self.guide_blocks = tuple(blocks)
        self.editor.set_lines(list(compose(blocks)))
        self._on_text_change(self.editor)

    # --- the last flight's path -----------------------------------------------------------
    def _keep_path(self):
        flight = self.flight
        if flight is not None and len(flight.trail) > 1:
            self.last_path = (list(flight.trail), list(getattr(flight, "trail_breaks", ())))
            self._last_path_layer = None

    def clear_last_path(self):
        self.last_path = None
        self._last_path_layer = None

    def _try_launch(self):
        self.clear_last_path()
        super()._try_launch()

    def stop_flight(self):
        """Stop: the ship back at the start, the part it flew kept as the last path."""
        self._keep_path()
        self.banner = None
        self.back_to_start()

    def _draw_preview(self, surface):
        """The last flight's path first, so the preview of the next one lies on it."""
        self._draw_last_path(surface)
        super()._draw_preview(surface)

    def _draw_last_path(self, surface):
        if self.last_path is None:
            return
        vp = self.camera
        plot = pygame.Rect(vp.rect)
        key = (id(self.last_path), plot.size, vp.zoom)
        if self._last_path_layer is None or self._last_path_layer[0] != key:
            layer = pygame.Surface(plot.size, pygame.SRCALPHA)
            width = max(1, round(LAST_PATH_W * config.UI_SCALE))
            color = (*LAST_PATH_COLOR, LAST_PATH_ALPHA)
            for run in path_runs(*self.last_path):
                line = []
                for x, y in run:
                    try:
                        sx, sy = vp.to_screen(x, y)
                        line.append((min(max(sx - plot.x, -MAX_PX_CULL), plot.w + MAX_PX_CULL),
                                     min(max(sy - plot.y, -MAX_PX_CULL), plot.h + MAX_PX_CULL)))
                    except (TypeError, ValueError, OverflowError):
                        continue
                if len(line) > 1:
                    pygame.draw.lines(layer, color, False, line, width)
            self._last_path_layer = (key, layer)
        surface.blit(self._last_path_layer[1], plot.topleft)

    # --- how a flight ends -----------------------------------------------------------------
    def _end_flight(self, outcome):
        self.audio.stop_loop("thruster_loop")
        self._sync_trail()
        self._keep_path()
        if outcome is Outcome.REACHED:
            self.state = ARRIVED            # the planet's moment, then back to the start
            self.arrive_timer = config.WIN_DELAY
            self.audio.play("win")
            self._refresh_buttons()
            self.on_reached()
            return
        self.audio.play("life_lost")
        self.banner = self._miss_banner(OUTCOME_TEXT[outcome], "back to start")
        self.back_to_start()

    def back_to_start(self):
        """The ship at the start, ready for the next launch (a flight in progress ends)."""
        self.audio.stop_loop("thruster_loop")
        self.flight = None
        self.launch_pos = self.level.start
        self.trail.clear()
        self._clear_history()
        self.heading = self._heading_to_target()
        self.state = SETUP
        self._validate()

    def _update_flight(self, dt):
        if self.state == ARRIVED:
            self.arrive_timer = max(0.0, self.arrive_timer - dt)
            if self.arrive_timer <= 0.0:
                self.back_to_start()
            return
        super()._update_flight(dt)

    def draw(self, surface):
        """The map only: the lesson draws the rest."""
        surface.fill(config.BG)
        self._draw_plot(surface)


class BlockPageView(LessonPageView):
    """A block page: the block editor, the live formula, the goal, Launch and Reset."""

    def __init__(self, screen, spec):
        self.block = spec.block
        super().__init__(screen, spec)
        x, width = px(COLUMN[0]), px(COLUMN[1])
        top = px(TEXT_Y) + rich_height(spec.text, width, TEXT_SIZE) + px(SECTION_GAP)
        self.fixed_top = top
        top += len(spec.fixed) * px(FIXED_H) + (px(SECTION_GAP) if spec.fixed else 0)
        self.editor = BlockEditor(spec.block, spec.editable, pygame.Rect(x, top, width, 0),
                                  on_change=self.block_changed)
        self.formula_top = top + self.editor.height + px(SECTION_GAP)
        self.goal_top = self.formula_top + 2 * px(FORMULA_H) + px(SECTION_GAP)
        area = screen.map_rect
        bw, bh = px(BUTTON_SIZE[0]), px(BUTTON_SIZE[1])
        y = px(BUTTONS_Y)
        self.launch_button = Button((area.right - bw, y, bw, bh), "Launch", font_size=17)
        self.reset_button = Button((area.right - 2 * bw - px(MAP_BUTTON_GAP), y, bw, bh), "Reset",
                                   style="plain", font_size=17)

    def _make_game(self):
        return BlockMapScene(self.screen.manager, self.spec, self.blocks, self.screen.restore,
                             self._reached)

    # --- the blocks ----------------------------------------------------------------------
    @property
    def blocks(self):
        """The fixed blocks, then the one the player adjusts."""
        return (*self.spec.fixed, self.block)

    @property
    def formulas(self):
        return compose(self.blocks)

    def block_changed(self, block):
        self.block = block
        self.game.set_blocks(self.blocks)

    def fixed_lines(self):
        """The fixed blocks as read-only lines, each after the first with its operator."""
        return [f"{block.op + ' ' if k else ''}{describe_entry(block)} {translate('(fixed)')}"
                for k, block in enumerate(self.spec.fixed)]

    # --- clearing --------------------------------------------------------------------------
    def _reached(self):
        self.screen.mark_cleared(self.screen.index)

    @property
    def cleared(self):
        return self.screen.is_cleared(self.screen.index)

    @property
    def title(self):
        if not self.cleared:
            return self.spec.title
        return verbatim(translate(self.spec.title) + CHECK)

    # --- Launch and Reset ------------------------------------------------------------------
    def buttons(self):
        return [self.reset_button, self.launch_button]

    def launch(self):
        """Launch while setting up; in flight the same button is Stop."""
        game = self.game
        if game.state == FLIGHT:
            self.stop()
        elif game.state == SETUP and game.valid:
            game._try_launch()
            self._lock()

    def stop(self):
        """End the flight: the ship back at the start, the values kept."""
        self.game.stop_flight()
        self._lock()

    def reset(self):
        self.editor.set_block(self.spec.block)
        self.block = self.spec.block
        self.game.banner = None
        self.game.back_to_start()
        self.game.clear_last_path()
        self.game.set_blocks(self.blocks)
        self._lock()

    def _lock(self):
        """The editor works only while setting up; in flight Launch is Stop."""
        state = self.game.state
        setup = state == SETUP
        self.editor.enabled = setup
        flying = state == FLIGHT
        self.launch_button.label = "Stop" if flying else "Launch"
        self.launch_button.style = "danger" if flying else "primary"
        self.launch_button.enabled = flying or (setup and self.game.valid)

    # --- the frame -------------------------------------------------------------------------
    def handle_event(self, event):
        for button, action in ((self.launch_button, self.launch), (self.reset_button, self.reset)):
            if button.handle_event(event) == "click":
                self.screen.audio.play("click")
                action()
                return
        self.editor.handle_event(event)

    def update(self, dt):
        self.game.update(dt)
        self._lock()

    def draw(self, surface):
        x, width = px(COLUMN[0]), px(COLUMN[1])
        y = self.fixed_top
        for line in self.fixed_lines():
            draw_text(surface, verbatim(fit_text(verbatim(line), width, FIXED_SIZE)), (x, y), FIXED_SIZE,
                      config.TEXT_DIM, kind="mono")
            y += px(FIXED_H)
        self.editor.draw(surface)
        self._draw_formulas(surface, x, width)
        self._draw_goal(surface, x, width)
        for button in self.buttons():
            button.draw(surface)

    def _draw_formulas(self, surface, x, width):
        """Fx = ..., Fy = ...: what the sliders write, read only."""
        y = self.formula_top
        box = pygame.Rect(x, y - px(4), width, 2 * px(FORMULA_H) + px(4))
        pygame.draw.rect(surface, config.EDITOR_BG, box, border_radius=px(4))
        pygame.draw.rect(surface, config.EDITOR_BORDER, box, max(1, px(1)), border_radius=px(4))
        for name, text in zip(("Fx", "Fy"), self.formulas):
            line = f"{name} = {text}"
            draw_text(surface, verbatim(fit_text(verbatim(line), width - px(20), FORMULA_SIZE, kind="mono")),
                      (x + px(10), y), FORMULA_SIZE, config.SYN_VARIABLE, kind="mono")
            y += px(FORMULA_H)

    def _draw_goal(self, surface, x, width):
        y = self.goal_top
        draw_text(surface, "Goal", (x, y), GOAL_SIZE, config.ACCENT, kind="bold")
        indent = px(56)
        for line in wrap_text(self.spec.goal, GOAL_SIZE, width - indent):
            draw_text(surface, line, (x + indent, y), GOAL_SIZE, config.TEXT, translate=False)
            y += px(GOAL_H)
        if self.cleared:
            draw_text(surface, "Cleared!", (x, y + px(6)), CLEARED_SIZE, CLEARED_COLOR, kind="bold")


__all__ = ["BlockMapScene", "BlockPageView"]

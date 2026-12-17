"""Split from scenes/game.py to keep files manageable."""
import logging
import math

import pygame

from .. import config, daily_level, render, sprites
from ..config import px
from ..desktop import set_cursor
from ..coords import Viewport
from ..daily_level import is_daily_level
from ..data import (DEFAULT_SHIP_ID, SHIPS, is_custom_map, level_holes, level_ship_id, section_count, section_level)
from ..expr_parser import diagnose_expression
from ..level_presets import is_dynamic_level
from ..physics import ForceField
from ..ui import (Button, CodeEditor, IconButton)
from ..solver import (PSOSolver, Solver)
from ..solver.interface import SolveResult
from . import ability_effects as afx
from . import pickup_effects as pfx
from .function_save_popup import FunctionNamer
from .param_panel import ParamPanel
from ..formula_params import MAX_PARAMS, TOO_MANY, find_params, first_extra_param, substitute
from .radio import FlightRadio
log = logging.getLogger(__name__)

from ._errors import PHYSICS_ERRORS as _PHYSICS_ERRORS, RENDER_ERRORS as _RENDER_ERRORS
from .game_layout import (
    BUTTONS_Y, CONTENT_W, CX, EDITOR_Y, FLIGHT, LAB_BTN_W, LEVEL_ROW_Y, PAD, R, RUN_GREEN,
    SETUP, TELEMETRY_ROW_H,
)


class GameCoreMixin:
    # Single letters in the formulas (a*(5 - x)) become slider parameters.
    # The tutorial and the lesson keep them as unknown symbols.
    allow_params = True

    def __init__(self, manager, source=None, origin=None, level_source=None,
                 play_source=None, **kwargs):
        super().__init__(manager)
        _src = source or origin or level_source or play_source
        if _src is not None:
            self.level_source = _src
            self.session.level_source = _src
        self.pause_menu = None          # Esc menu; while open the level is paused
        self.pause_settings = None
        self.pause_help = None          # formula reference over the pause menu
        self.pause_lesson = None        # a Field Blocks lesson page opened from the help
        self.radio = FlightRadio(self.audio) if hasattr(self.audio, "radio_position") else None
        self.full_level = self._load_level()
        # Multi-section levels: self.level is always the CURRENT section as an
        # ordinary one-screen LevelSpec (section_level), so physics, hints,
        # pickups and drawing work unchanged. One-screen levels: the level itself.
        self.section_index = 0
        self.level = section_level(self.full_level, 0)
        self.pan = None                 # SectionPan while state == PANNING
        # Each level flies its own ship (level N: shipNN, else ship01); the
        # player does not pick it.
        ship_id = self._level_ship_id()
        if ship_id not in SHIPS:
            ship_id = DEFAULT_SHIP_ID
        self.session.ship_id = ship_id
        self.ship = SHIPS[ship_id]
        self.flyable_ship = self.ship           # what flies (and fills the lives row)

        # viewport: the map at zoom 1, for the cached layers and trail pixels.
        # camera: what the plot is drawn through; it zooms out while an
        # unbound ship is off the map (_update_camera).
        self.viewport = Viewport()
        self.camera = Viewport()
        self._space = render.make_plot_space(self.viewport)
        self.background = render.make_plot_background(self.viewport, space=self._space)
        self.labels = render.make_plot_labels(self.viewport)
        plot_size = (self.viewport.width, self.viewport.height)
        self.trail = sprites.TrailLayer(plot_size)
        self.history = pygame.Surface(plot_size, pygame.SRCALPHA)
        self.history_bounds = pygame.Rect(0, 0, 0, 0)
        self._history_legs = []         # the same earlier legs as world points (zoomed drawing)
        self._overlay = None            # plot-sized scratch layer for zoomed drawing
        self._space_screen = None       # the stars in the display's format (zoomed drawing)
        self._mips, self._mips_key = {}, None       # arrow layers by zoom level
        self._arrows, self._arrows_key = None, None # arrow layer at the current zoom
        self._arrows_smooth = True      # False: a fast stretch, redone smoothly once still
        self._arrows_level = 0          # the zoom level the current arrows were stretched from
        self._layer_builder = None      # background worker for arrow layers (Unbound levels)
        self._arrows_surface = None     # reused target of the arrow stretch
        self._trail_count = 0
        self._plot_base = None          # background + arrows + labels, pre-composited
        self._plot_key = None
        self._field_version = 0

        self.lives = self.level.lives
        self.attempts = 0
        self.total_time = 0.0
        self.resumed = False            # a time-up leg was continued this run (Fashionably Late)
        self._replay_frames = []
        self.state = SETUP
        self.flight = None
        self._load_section_props()
        self.money = self.session.money
        self.launch_pos = self.level.start
        self.banner = None              # (title, subtitle, time_left)
        self.arrive_timer = 0.0
        self.t = 0.0
        self.heading = self._heading_to_target()
        self._mouse_pos = (-1, -1)
        # What taking a pickup looks like (presentation only, see pickup_effects).
        self.pickup_fx = pfx.PickupEffects()
        # What using an active ability looks like (presentation only, see
        # ability_effects). The uses of this launch are kept for the replay.
        self.ability_fx = afx.AbilityEffects()
        self._replay_ability_events = []
        self._coins_rect = None         # where the coin count was last drawn (fly target)

        # Widgets
        self.level_button = IconButton(R(CX + 16, LEVEL_ROW_Y - 18, 36, 36), "grid", style="circle")
        self.editor = CodeEditor((px(PAD), px(EDITOR_Y)), px(CONTENT_W), title="Vector_field",
                                 footer_title="TELEMETRY", footer_rows_h=4 * TELEMETRY_ROW_H + 8,
                                 on_change=self._on_text_change)
        # Sliders for the formula parameters, in the editor's footer while
        # setting up (TELEMETRY only has values in flight).
        if not isinstance(getattr(self.session, "param_values", None), dict):
            self.session.param_values = {}
        self.param_panel = ParamPanel(self.session.param_values) if self.allow_params else None
        header = self.editor.header_rect
        self.run_button = IconButton((header.right - px(30), header.y + px(3), px(24), px(22)), "play",
                                     color=RUN_GREEN)
        self._init_builder()            # the Text / Blocks tabs (game_builder)
        # The Lab button opens the player's saved functions (Function Lab).
        # It is created before the first validation, which refreshes it.
        self.lab_button = Button((px(PAD), px(BUTTONS_Y), px(LAB_BTN_W), px(28)), "Lab",
                                 style="plain", font_size=15)
        self.lab_popup = False
        self.lab_page = 0
        self.lab_rows = []
        self.lab_card = None
        self.lab_prev_button = Button((0, 0, px(70), px(34)), "‹", style="plain", font_size=15)
        self.lab_next_button = Button((0, 0, px(70), px(34)), "›", style="plain", font_size=15)
        self.lab_close_button = Button((0, 0, px(90), px(34)), "Close", style="plain", font_size=15)
        # The picker also lets the player name and save the formulas currently
        # in the editor; the widgets are shared with the win screen's panel.
        self.lab_namer = FunctionNamer()

        self.field = ForceField()
        self.field_layer = None
        self.max_force = 0.0
        self.valid = True
        # Undo history follows the formulas: a Retry keeps both, while entering
        # from level select or Play again clears the text and with it the history.
        saved = self.session.editor_history
        self.editor.set_lines([self.session.fx_text, self.session.fy_text], record=False)
        if saved is not None and saved[:2] == (self.level.id, tuple(self.editor.lines)):
            self.editor.history = saved[2]
        self._remember_editor_history()

        # --- Hint (fixed levels) / AI Solver (random + custom levels) ---------
        # Fixed levels show hand-written hints (hints.toml) in place of the AI
        # Solver and never start it. Random levels and custom levels use the AI
        # Solver instead: opening it is free, revealing the full answer costs
        # config.AI_SOLVER_COST coins once per map/level this launch.
        # Revealing the answer costs its price once per launch; that price is the
        # only cost. Clears still count toward best times, clear rewards, and coins.
        # The daily challenge offers neither: its button is "Answer" (the day's
        # reference answer, paid once per day), and the solver never starts.
        self.daily_answer = is_daily_level(self.level.id)
        self.daily_popup = None         # the Answer dialog (daily_answer_popup.py)
        self.hint_mode = not (is_dynamic_level(self.level.id)
                              or is_custom_map(self.level.id, self.session))
        self.hint = self._section_hint()
        self.hint_popup = None
        self.solution_used = False
        self._run_coins = []            # (coin key, amount) paid out this run, before any reveal
        self._clear_reward = 0          # coins the clear paid (shown on Mission Complete)
        self._xp_gained = 0             # XP the clear brought (shown on Mission Complete)
        self._xp_before = 0             # XP before the clear (the win screen bar grows from it)
        self._level_up = None           # progression.LevelUp the clear reached, if any
        self._streak_bonus = None       # {"xp", "days"}: the daily streak bonus this clear got

        # --- AI assistant (offline solver, random levels) -------------------
        # Depends on the Solver interface, not a concrete model.  Swapping the
        # backend (PSO -> regression -> NN -> GP -> RL) only requires replacing
        # self.ai_solver; no UI or event code changes needed.
        self.ai_solver: Solver | None = None if self.hint_mode else PSOSolver(PSOConfig(early_stop_on_success=False))
        self.ai_job = None
        self.ai_result: SolveResult | None = None
        self.ai_status = "idle"        # idle | solving | ready | error
        self.ai_message = ""
        self.ai_popup = False
        self.ai_scroll_x = 0            # horizontal pan of the AI answer column
        self.ai_button = Button((px(PAD + LAB_BTN_W + 8), px(BUTTONS_Y), px(CONTENT_W - LAB_BTN_W - 8), px(28)),
                                "Hint" if self.hint_mode else "AI Solver", style="plain", font_size=15)
        self.ai_apply_button = Button((0, 0, px(100), px(40)), "Apply",
                                      style="primary", font_size=15)
        self.ai_close_button = Button((0, 0, px(100), px(40)), "Close",
                                      style="plain", font_size=15)
        self.ai_reveal_button = Button((0, 0, px(160), px(40)), "Reveal",
                                       style="primary", font_size=15)
        self.ai_reveal_button.price = config.AI_SOLVER_COST
        self.ai_scroll_prev_button = Button((0, 0, px(28), px(26)), "‹", style="plain", font_size=16)
        self.ai_scroll_next_button = Button((0, 0, px(28), px(26)), "›", style="plain", font_size=16)
        self.ai_job_state_key = None
        self.ai_best_by_state = {}
        self._last_state_key = None
        if not self.hint_mode:
            self._kick_ai_for_state()

    def _load_level(self):
        """The level this scene plays (the session's level; tutorial scenes override it)."""
        if is_daily_level(self.session.level_id):
            # The day picked when the player pressed Daily: Restart and Retry
            # stay on that day's map even after midnight.
            if self.session.daily_day is None:
                self.session.daily_day = daily_level.daily_today()
            return daily_level.daily_map(self.session.daily_day).level
        if is_dynamic_level(self.session.level_id) or is_custom_map(self.session.level_id, self.session):
            # Same seed for the whole run: random layout (random maps) and the
            # offline AI solver both key off it, so it stays stable across
            # retry/play again even for custom maps.
            if self.session.random_seed is None:
                import random as _random
                self.session.random_seed = _random.SystemRandom().randint(0, 2 ** 31 - 1)
            if is_dynamic_level(self.session.level_id):
                return get_level(self.session.level_id, seed=self.session.random_seed)
            return get_level(self.session.level_id)
        return get_level(self.session.level_id)

    def _load_section_props(self):
        """Pickups and black/white holes of the current section (self.level).

        One PickupState per spec for the WHOLE run of this section (all
        lives): consumed pickups and shockwave-cleared obstacles persist like
        level state until all lives are spent. No config = no pickups.
        Exception: the RESPAWN_EVERY_LIFE kinds (unbound on fixed levels,
        shield) come back at the start of every life (_respawn_every_life_pickups).
        """
        from ..pickups import PickupState
        specs = getattr(self.level, "pickups", ()) or ()
        self.pickups = [PickupState.from_spec(s) for s in specs]
        self._has_unbound = any(p.kind == "unbound" for p in self.pickups)
        self._hide_collected_coins()
        self.holes = list(level_holes(self.level))

    @property
    def section_total(self):
        return section_count(self.full_level)

    @property
    def on_last_section(self):
        return self.section_index >= self.section_total - 1

    def _heading_to_target(self):
        tx = self.level.target_center[0] - self.launch_pos[0]
        ty = self.level.target_center[1] - self.launch_pos[1]
        return math.atan2(ty, tx)

    # ------------------------------------------------------------------ input
    def _on_text_change(self, editor):
        self.session.fx_text, self.session.fy_text = editor.lines
        self._remember_editor_history()
        self._validate()

    def _load_formulas(self, fx, fy):
        """Formulas from elsewhere (the Lab, a Hint answer, the AI Solver, the daily
        answer) into the editor, as one undo step. The blocks list is emptied:
        those formulas were not built from it."""
        self.session.blocks = []
        self.editor.set_lines([fx, fy])
        self._on_text_change(self.editor)

    def _remember_editor_history(self):
        self.session.editor_history = (self.level.id, tuple(self.editor.lines), self.editor.history)

    def _validate(self):
        """Re-check both formulas against the current launch point."""
        editor = self.editor
        fx_text, fy_text = editor.lines

        params = self._formula_params()
        fx, fx_err, fx_pos = diagnose_expression(fx_text, params)
        fy, fy_err, fy_pos = diagnose_expression(fy_text, params)
        if self.param_panel is not None:
            # A parameter past the slider limit: say so where it is typed.
            for k, text in enumerate((fx_text, fy_text)):
                pos = first_extra_param(text, params)
                if pos is not None and (fx_pos, fy_pos)[k] == pos:
                    if k == 0:
                        fx, fx_err, fx_pos = None, TOO_MANY, pos
                    else:
                        fy, fy_err, fy_pos = None, TOO_MANY, pos

        editor.set_errors([
            (fx_err, fx_pos) if fx_err else None,
            (fy_err, fy_pos) if fy_err else None,
        ])

        self.valid = fx is not None and fy is not None

        if self.valid:
            field = ForceField.from_exprs(fx, fy)

            if field != self.field or self.field_layer is None:
                try:
                    layer, max_force = render.make_field_layer(
                        self.viewport, field
                    )
                except _PHYSICS_ERRORS + _RENDER_ERRORS as exc:
                    # The expression is syntactically valid, but may fail
                    # at some coordinates during preview sampling.
                    log.warning("field preview contained: %r", exc)
                    editor.set_errors([(str(exc), 0), None])
                    self.valid = False
                else:
                    # Update the preview only after rendering succeeds.
                    self.field = field
                    self.field_layer = layer
                    self.max_force = max_force
                    self._field_version += 1

        if self.valid:
            self._check_launch_point()
        self._refresh_buttons()

    def _check_launch_point(self):
        """Block a launch whose force is undefined where the ship sits.

        A formula can be valid yet undefined at the launch point (log(x) at
        x = -7): the flight would diverge on its first step and cost a life,
        so flag the offending line in PROBLEMS instead.
        """
        x, y = self.launch_pos
        bad = self.field.invalid_components(x, y)
        if not bad:
            return
        if self.field.excessive_components(x, y):
            msg = "Number too large at launch point"
        else:
            msg = f"Undefined at launch point ({x:.2f}, {y:.2f})"
        self.editor.set_errors([(msg, 0) if i in bad else None
                                for i in range(self.editor.n)])
        self.valid = False

    def _formula_params(self):
        """name -> slider value for the parameters the formulas use (max MAX_PARAMS)."""
        panel = self.param_panel
        if panel is None:
            return {}
        panel.set_names(find_params(*self.editor.lines)[:MAX_PARAMS])
        return panel.params()

    def _params_shown(self):
        """Whether the editor's footer shows the sliders (setting up, parameters used)."""
        return self.param_panel is not None and self.state == SETUP and bool(self.param_panel.names)

    def _typed_formulas(self):
        """(Fx, Fy) as they fly: each parameter written as its slider value.

        Replays, saved functions and the win screen keep this text, so it
        parses on its own: a*(5 - x) with a = 1.5 is (1.5)*(5 - x).
        """
        lines = [line.strip() for line in list(self.editor.lines) + ["", ""]][:2]
        if self.param_panel is None:
            return tuple(lines)
        values = self._formula_params()
        return tuple(substitute(line, values) for line in lines)

    def _refresh_buttons(self):
        if self.state == FLIGHT:
            self.run_button.icon, self.run_button.color = "stop", config.DANGER
            self.run_button.enabled = True
        else:
            self.run_button.icon, self.run_button.color = "play", RUN_GREEN
            self.run_button.enabled = self.state == SETUP and self.valid
        setup = self.state == SETUP
        self.level_button.enabled = setup
        self.lab_button.enabled = setup and not getattr(self, "lab_popup", False)
        self.editor.enabled = setup
        self.editor.footer_title = "PARAMETERS" if self._params_shown() else "TELEMETRY"
        self._update_cursor()

    def _level_ship_id(self):
        """The ship this level flies (data.level_ship_id; tutorial scenes override it)."""
        return level_ship_id(self.level.id, self.session)

    def _update_cursor(self):
        over_text = (self.pause_menu is None and self._editor_takes_input()
                     and self.editor.is_text_area(self._mouse_pos))
        set_cursor("text" if over_text else "arrow")


from ._delegation import _gm
def PSOConfig(*a, **k):
    return _gm().PSOConfig(*a, **k)
def draw_coins(*a, **k):
    return _gm().draw_coins(*a, **k)
def draw_icon_row(*a, **k):
    return _gm().draw_icon_row(*a, **k)
def draw_text(*a, **k):
    return _gm().draw_text(*a, **k)
def get_hint(*a, **k):
    return _gm().get_hint(*a, **k)
def get_level(*a, **k):
    return _gm().get_level(*a, **k)
def run_solver_async(*a, **k):
    return _gm().run_solver_async(*a, **k)


def GameScene(*a, **k):
    return _gm().GameScene(*a, **k)

"""Block Workshop: write a force function, watch it act, name it and save it.

The lab is a place of its own, opened from the level select.  The player
writes the two components of a force field (``Fx`` and ``Fy``) - typed on the
Text tab, or built from blocks on the Blocks tab (lab_blocks; the same blocks
as the game's Builder, plus the functions already saved) - sees the field it
produces on a grid (with a probe particle tracing the path the ship would
take), gives it a name and saves it in the player's library.  The lab is
where a function becomes a block: the saved ones are offered in the blocks
menu of the game and of the lab itself, and each joins a field as one entry
(the library lists them to load, edit or delete, never to import them).

The point where the probe is released is the player's choice: it is written in
the two coordinate fields (or picked with a click on the preview), so a field
can be watched from any place on the map.

Nothing here touches the game's flight or level code: the lab only reads and
writes the player's own library.
"""

import math

import pygame

from ..builder import SYNCED
from ..desktop import canvas_mouse_position

from .. import config, render
from ..config import px
from ..coordinate_readout import draw_coordinate_readout
from ..coords import Viewport
from ..expr_parser import diagnose_expression
from ..i18n import t, translate
from ..function_library import (
    MAX_FUNCTIONS,
    MAX_NAME_LEN,
    SavedFunction,
    clean_description,
    clean_name,
    find_function,
    functions_using,
    make_function,
    name_taken,
)
from ..community_function_browse import (
    MAX_DESCRIPTION_LEN,
    MAX_TAG_LEN,
    parse_tags,
    tags_to_text,
    MAX_TAGS,
)
from ..physics import ForceField
from ..ui import Button, CodeEditor, TextInput, draw_text, fit_text, wrap_text
from .base import Scene
from .lab_blocks import LabBlocksMixin

# --- layout (logical pixels, the 1280x720 base canvas) --------------------------
LEFT_X, LEFT_W = 24, 360            # the editing column
EDITOR_Y = 80                       # the code editor's top
NAME_LABEL_Y = 240                  # "NAME" above the name field
NAME_Y = 258                         # the name field and the Save button
NAME_W = 246
NEW_Y = 302                          # the New button
START_LABEL_Y = 340                 # "PROBE START" above the coordinate fields
START_Y = 358                        # the coordinate fields and the Reset button
START_FIELD_W = 118                  # one coordinate field
START_X_LABEL_X = LEFT_X             # the "x" and "y" labels
START_X_FIELD_X = LEFT_X + 14
START_Y_LABEL_X = LEFT_X + 138
START_Y_FIELD_X = LEFT_X + 152
START_RESET_X = LEFT_X + 276
START_RESET_W = 84
DESC_LABEL_Y = 398                   # "DESCRIPTION" above the description field
DESC_Y = 414                         # the description field
TAGS_LABEL_Y = 450                   # "TAGS" above the tags field
TAGS_Y = 466                         # the tags field
STATUS_Y = 504                       # the message under the buttons
HINT_Y = 562                         # the longer explanation
PLOT_X, PLOT_Y = 404, 80            # the field preview
PLOT_W, PLOT_H = 852, 330
LEGEND_TEXT_Y = 420                  # under the preview
LIST_HEADER_Y = 452                  # "SAVED FUNCTIONS"
ROWS_Y = 478                         # the first library row
ROW_H = 30
ROWS_PER_PAGE = 7
NAME_COL_X, NAME_COL_W = 404, 178    # the library columns
FX_COL_X, FX_COL_W = 590, 156
FY_COL_X, FY_COL_W = 754, 156
BTN_LOAD_X, BTN_LOAD_W = 1076, 72
BTN_DEL_X, BTN_DEL_W = 1232, 24
PREV_X, PREV_W = 1110, 60            # the page arrows on the header line
NEXT_X, NEXT_W = 1176, 60
PAGE_TEXT_X = 996
CONFIRM_W, CONFIRM_H = 440, 200     # the delete warning
CONFIRM_PAD = 24
CONFIRM_BUTTON = (130, 38)

# The probe: a 1 kg particle released on the map, integrated like the ship.
PROBE_MASS = 1.0
PROBE_START = (-6.0, 0.0)              # where the ship usually starts
PROBE_STEPS = 900                      # 7.5 s at the game's 1/120 s step
PROBE_LIMIT_M = 30.0                   # stop when it is this far out
START_MARGIN_M = 0.25                  # the start marker stays inside the preview
MAX_COORD_LEN = 12                     # characters in a coordinate field

# The hint under the editor on the Text tab (the Blocks tab shows the formulas there).
HINT_TEXT = ("The probe's start point is yours to choose: write it in the two coordinate "
             "fields or click the preview. On the Blocks tab, + Add block builds Fx/Fy "
             "from blocks: click a row to adjust it, drag it to reorder or nest, and the "
             "functions you saved are blocks too.")


def _parse_coordinate(text):
    """The number written in a coordinate field, or None when it is not one.

    Plain decimal numbers only (an optional minus sign, digits, a dot).  A
    unicode minus (some keyboards type one) is understood.
    """
    if not isinstance(text, str):
        return None
    cleaned = text.strip().replace("\u2212", "-")
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value


def _format_coordinate(value):
    """A coordinate as short text: "-6", "0", "1.5"."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "0"
    if not math.isfinite(value):
        return "0"
    if value == int(value):
        return str(int(value))
    return f"{value:g}"


class FunctionLabScene(LabBlocksMixin, Scene):
    """The Block Workshop screen."""

    music = "menu"

    def __init__(self, manager, fx_text=None, fy_text=None, back_to=None, blocks=None,
                 from_replay=False, mode=None, name=None, description=None, tags=None,
                 editing_id=None):
        """``fx_text`` / ``fy_text`` open the lab with those formulas already
        written (``from_replay`` says they come from a replay and tells the
        player so); ``back_to`` is a factory for the scene the back button
        returns to instead of the level select; ``blocks`` restores the Blocks
        tab's list and ``mode`` the tab that was open (the Community round
        trip, which also hands the name, description, tags and ``editing_id``
        back so saving updates the function instead of making a new one)."""
        super().__init__(manager)
        from .. import tips
        tips.show(manager, tips.LAB)
        self.back_to = back_to
        self.background = render.make_space_background((config.WINDOW_W, config.WINDOW_H),
                                                       seed=9, star_count=200)
        self.editor = CodeEditor((px(LEFT_X), px(EDITOR_Y)), px(LEFT_W),
                                 title="Function", on_change=self._on_text_change)
        self.name_input = TextInput((px(LEFT_X), px(NAME_Y), px(NAME_W), px(34)),
                                    "Name this function", font_size=15,
                                    max_length=MAX_NAME_LEN)
        self.save_button = Button((px(LEFT_X + NAME_W + 8), px(NAME_Y),
                                   px(LEFT_W - NAME_W - 8), px(34)),
                                  "Save", style="primary", font_size=16)
        self.upload_button = Button((px(LEFT_X + 250), px(NEW_Y), px(110), px(30)),
                                    "Upload", style="primary", font_size=14)
        self.new_button = Button((px(LEFT_X), px(NEW_Y), px(70), px(30)), "New",
                                 style="plain", font_size=15)
        # Where the probe is released: the player's choice, in metres.
        self.start_x_input = TextInput((px(START_X_FIELD_X), px(START_Y),
                                        px(START_FIELD_W), px(34)),
                                       "x (m)", font_size=15,
                                       max_length=MAX_COORD_LEN,
                                       on_change=self._on_start_change)
        self.start_y_input = TextInput((px(START_Y_FIELD_X), px(START_Y),
                                        px(START_FIELD_W), px(34)),
                                       "y (m)", font_size=15,
                                       max_length=MAX_COORD_LEN,
                                       on_change=self._on_start_change)
        self.start_reset_button = Button((px(START_RESET_X), px(START_Y + 2),
                                          px(START_RESET_W), px(30)),
                                         "Reset", style="plain", font_size=14)
        self.desc_input = TextInput((px(LEFT_X), px(DESC_Y), px(LEFT_W), px(30)),
                                    "Describe this function (shown in the community)",
                                    font_size=13, max_length=MAX_DESCRIPTION_LEN)
        self.tags_input = TextInput((px(LEFT_X), px(TAGS_Y), px(LEFT_W), px(30)),
                                    "tags, comma separated", font_size=13,
                                    max_length=MAX_TAG_LEN * (MAX_TAGS + 1))
        self.back_button = Button((px(40), config.WINDOW_H - px(56), px(180), px(46)), "Levels",
                                  style="plain", font_size=17)
        self.community_button = Button((px(LEFT_X + 80), px(NEW_Y), px(160), px(30)), "Public Functions",
                                       style="plain", font_size=14)
        self.public_button = self.community_button
        self.public_functions_button = self.community_button
        self.prev_button = Button((px(PREV_X), px(LIST_HEADER_Y - 8), px(PREV_W), px(26)), "‹",
                                  style="plain", font_size=15)
        self.next_button = Button((px(NEXT_X), px(LIST_HEADER_Y - 8), px(NEXT_W), px(26)), "›",
                                  style="plain", font_size=15)

        # The field preview: a viewport on the usual world, so the player sees
        # the same map the levels use.
        self.plot_rect = pygame.Rect(px(PLOT_X), px(PLOT_Y), px(PLOT_W), px(PLOT_H))
        scale = min(self.plot_rect.w / 20.0, self.plot_rect.h / 15.0)
        self.viewport = Viewport(rect=self.plot_rect, scale=scale)
        self.plot_background = render.make_plot_background(self.viewport)

        # The editor's Text / Blocks tabs (the Blocks tab writes the formulas).
        self._init_blocks(blocks)

        self.field = None
        self.field_layer = None
        self.max_force = 0.0
        self.probe = []
        self.valid = False
        self.editing_id = editing_id   # the saved function being edited
        self.message = ""
        self.message_color = config.TEXT
        self.message_timer = 0.0
        self.busy = False
        self.page = 0
        self.page_count = 1
        self.rows = []
        self.delete_confirm = None     # the warning while a used function is being deleted
        # The probe's start point: the fields are the truth, these are the
        # last values that were read from them.
        self.start_x, self.start_y = PROBE_START
        self.start_error = {}          # the fields that hold no usable number
        self.start_message = None      # the last complaint about the start
        self._validate()
        self._rebuild()
        self.start_x_input.set_text(_format_coordinate(self.start_x))
        self.start_y_input.set_text(_format_coordinate(self.start_y))
        if self.back_to is not None:
            self.back_button.label = "Replays"
        if fx_text is not None or fy_text is not None:
            # Opening with formulas written (the editor validates them and
            # redraws the preview, exactly as if the player had typed them).
            self.editor.set_lines(["" if fx_text is None else str(fx_text),
                                   "" if fy_text is None else str(fy_text)],
                                  record=False)
        if name is not None:
            self.name_input.set_text(name)
        if description is not None:
            self.desc_input.set_text(description)
        if tags is not None:
            self.tags_input.set_text(tags)
        if from_replay:
            self._say("Formulas from the replay. Edit them and save.", config.TEXT_DIM)
        # Blocks first; text only when there is something to read there (a
        # handed-over formula) and no explicit tab was asked for.
        if mode is not None:
            self.set_editor_mode(mode)
        elif self.block_list.blocks or not any(line.strip() for line in self.editor.lines):
            self.set_editor_mode("blocks")
        else:
            self.set_editor_mode("text")

    # ------------------------------------------------------------------ library
    def _library(self):
        """The player's saved functions (SavedFunction objects)."""
        from ..function_library import library

        return library(self.session)

    def _persist(self):
        """Keep the library in the player profile (local file and cloud)."""
        from ..account.integration import save_progress

        try:
            save_progress(self.manager.account, self.session)
        except Exception:               # noqa: BLE001 - saving must never break the lab
            pass

    def _say(self, text, color=None):
        self.message = text
        self.message_color = color or config.TEXT
        self.message_timer = 3.5

    # ------------------------------------------------------------------ preview
    def _on_text_change(self, editor):
        self._validate()

    def _start_limits(self):
        """The largest start point the preview can show (metres)."""
        return (max(0.0, self.viewport.half_w - START_MARGIN_M),
                max(0.0, self.viewport.half_h - START_MARGIN_M))

    def _on_start_change(self, _text=None):
        """A coordinate field changed: read both and trace the probe again.

        A field that holds no number (or one outside the preview) keeps its
        last good value: the probe stays where it was until the entry is
        fixed, and the offending field is marked.
        """
        limit_x, limit_y = self._start_limits()
        values = {"x": _parse_coordinate(self.start_x_input.text),
                  "y": _parse_coordinate(self.start_y_input.text)}
        limits = {"x": limit_x, "y": limit_y}
        problems = {}
        for name, value in values.items():
            if value is None:
                problems[name] = "number"
            elif abs(value) > limits[name]:
                problems[name] = "range"
        if problems:
            self.start_error = problems
            kinds = {kind for kind in problems.values()}
            if kinds == {"number"}:
                text = "The start point must be a number (metres)."
            elif kinds == {"range"}:
                text = (f"The start point must stay inside the preview "
                        f"(x within ±{limit_x:.1f} m, y within ±{limit_y:.1f} m).")
            else:
                text = "The start point must be a number inside the preview."
            self.start_message = text
            self._say(text, config.WARNING)
            return
        self.start_error = {}
        if self.message == self.start_message:
            # The complaint about the start point is over.
            self.message = ""
            self.message_timer = 0.0
        x, y = values["x"], values["y"]
        if (x, y) != (self.start_x, self.start_y):
            self.start_x, self.start_y = x, y
            self._retrace()

    def _retrace(self):
        """Trace the probe again from the current start point."""
        self.probe = self._trace_probe(self.field) if self.field is not None else []

    def _no_probe_reason(self):
        """Why the probe is not on the map (the start point is unusable)."""
        if self.field is None:
            return "  It does not move."
        try:
            fx, fy = self.field.at(self.start_x, self.start_y)
        except (ArithmeticError, ValueError, TypeError, OverflowError,
                RecursionError, MemoryError):
            return "  The force cannot be used at that point."
        if not (math.isfinite(fx) and math.isfinite(fy)):
            return "  The force cannot be used at that point."
        return "  It does not move."

    def _reset_start(self):
        """Put the probe back to the default start point."""
        self.start_message = None
        self.start_x_input.set_text(_format_coordinate(PROBE_START[0]))
        self.start_y_input.set_text(_format_coordinate(PROBE_START[1]))
        self.start_error = {}
        self._retrace()
        self._say(f"Start point back at ({_format_coordinate(PROBE_START[0])}, "
                  f"{_format_coordinate(PROBE_START[1])}) m.", config.TEXT_DIM)

    def _set_start_from_preview(self, pos):
        """Release the probe where the player clicked in the preview."""
        if not self.plot_rect.collidepoint(pos):
            return
        x, y = self.viewport.to_world(*pos)
        limit_x, limit_y = self._start_limits()
        x = max(-limit_x, min(limit_x, x))
        y = max(-limit_y, min(limit_y, y))
        self.start_x_input.set_text(_format_coordinate(x))
        self.start_y_input.set_text(_format_coordinate(y))
        self._retrace()

    def _param_values(self):
        """name -> value for the formulas' parameters (single letters).

        The same letters the game turns into sliders, but the lab has no
        slider rows to fit, so any number of them is fine: the values kept in
        the session (a level's sliders) or 1 for a new one.  A function keeps
        its letters, so it can be adjusted where it is used.
        """
        from ..formula_params import PARAM_DEFAULT, find_params

        fx_text, fy_text = self.editor.lines
        names = find_params(fx_text, fy_text)
        known = getattr(self.session, "param_values", None) or {}
        return {name: known.get(name, PARAM_DEFAULT) for name in names}

    def _validate(self):
        """Check the formulas and redraw the preview."""
        fx_text, fy_text = self.editor.lines
        params = self._param_values()
        fx, fx_err, fx_pos = diagnose_expression(fx_text, params)
        fy, fy_err, fy_pos = diagnose_expression(fy_text, params)
        self.editor.set_errors([
            (fx_err, fx_pos) if fx_err else None,
            (fy_err, fy_pos) if fy_err else None,
        ])
        self.valid = fx is not None and fy is not None
        self.field = None
        self.field_layer = None
        self.probe = []
        if not self.valid:
            return
        field = ForceField.from_exprs(fx, fy)
        try:
            layer, max_force = render.make_field_layer(self.viewport, field)
        except (ArithmeticError, ValueError, TypeError, OverflowError,
                RecursionError, MemoryError, pygame.error):
            # Syntactically fine, but it cannot be drawn (a pole in the grid).
            self.valid = False
            self.editor.set_errors([("Cannot be shown on the grid", 0), None])
            return
        self.field = field
        self.field_layer = layer
        self.max_force = max_force
        self.probe = self._trace_probe(field)

    def _trace_probe(self, field):
        """Trace a probe particle through the field (semi-implicit Euler)."""
        from ..function_preview import trace_probe

        return trace_probe(field, (self.start_x, self.start_y),
                           steps=PROBE_STEPS, limit_m=PROBE_LIMIT_M)

    # ------------------------------------------------------------------ actions
    def _save(self):
        """Store the editor's formulas in the library (or update the loaded one).

        Returns True when the function was saved, False otherwise.
        """
        if not self.valid:
            self._say("Fix the formulas before saving.", config.WARNING)
            self.audio.play("error")
            return False
        fx, fy = self.editor.lines
        name = clean_name(self.name_input.text)
        description = clean_description(self.desc_input.text)
        tags = parse_tags(self.tags_input.text)
        # A function written with blocks keeps them (the tab restores them
        # when it is loaded again); a hand-edited formula keeps none.
        blocks = (tuple(self.block_list.to_dicts())
                  if self.block_list.blocks and self.blocks_state == SYNCED else ())
        functions = self._library()
        # --- name conflicts (one player, one name) --------------------------
        # The player may never end up with two functions under the same
        # name; the loaded function is not a conflict with itself.
        if name_taken(name, functions, exclude_id=self.editing_id):
            self._say(t("A function called “{name}” already exists in your library.",
                        name=name),
                      config.WARNING)
            self.audio.play("error")
            return False
        saved = None
        if self.editing_id:
            updated, found = [], False
            for function in functions:
                if function.id == self.editing_id:
                    saved = SavedFunction(id=function.id, name=name, fx=fx, fy=fy,
                                          description=description, tags=tags,
                                          source=function.source,
                                          community_id=function.community_id,
                                          blocks=blocks)
                    updated.append(saved)
                    found = True
                else:
                    updated.append(function)
            if found:
                self.session.function_library = updated
                self._say(t("Updated “{name}”.", name=name), config.SUCCESS)
            else:
                self.editing_id = None
        if saved is None:
            if len(functions) >= MAX_FUNCTIONS:
                self._say(f"The library holds at most {MAX_FUNCTIONS} functions.",
                          config.WARNING)
                self.audio.play("error")
                return False
            saved = make_function(name, fx, fy, description=description, tags=tags,
                                  blocks=blocks)
            self.session.function_library = functions + [saved]
            self.editing_id = saved.id
            self._say(t("Saved “{name}”.", name=saved.name), config.SUCCESS)
        self._persist()
        self._rebuild()
        # Publishing is one thing, staying in sync is another: saving a
        # local function that came from (or went to) the community also
        # refreshes the published copy.
        self._sync_community_copy(saved)
        return True

    def _sync_community_copy(self, function):
        """Push a local save of a published function to its community copy."""
        community_id = getattr(function, "community_id", None)
        if not community_id:
            return
        account = self.manager.account
        if account is None or not account.is_authenticated():
            return
        try:
            from ..account import community
            community.update_community_function(
                str(community_id), account,
                function_name=function.name, fx=function.fx, fy=function.fy,
                description=function.description, tags=function.tags,
                on_error=lambda exc: self._say(
                    t("Saved locally; the community copy could not be updated: {exc}",
                      exc=exc),
                    config.WARNING),
            )
        except Exception:  # noqa: BLE001 - the local save must never block on the network
            pass

    def _try_upload(self):
        """Upload the current function to the public community table."""
        account = self.manager.account
        if account is None or not getattr(account, "is_configured", lambda: True)():
            self._say("Supabase is not configured.", config.WARNING)
            return
        if account is None or not account.is_authenticated() or account.current_user is None:
            self._say("Please log in to upload.", config.WARNING)
            return
        if self.busy:
            return
        if not self.valid:
            self._say("Fix the formulas before uploading.", config.WARNING)
            self.audio.play("error")
            return
        # Store locally first (the levels work the same way): the library
        # then carries the id the community copy is linked to.
        if not self._save():
            return  # the formulas are invalid or the name is taken
        fx, fy = self.editor.lines
        name = clean_name(self.name_input.text)
        description = clean_description(self.desc_input.text)
        tags = parse_tags(self.tags_input.text)
        current = find_function(self._library(), self.editing_id) if self.editing_id else None
        self.busy = True
        self._say("Uploading to community...", config.TEXT_DIM)

        def on_ok(_resp=None):
            self.busy = False
            self._say("Uploaded to the community.", config.SUCCESS)
            self._link_community_row(_resp)

        def on_err(exc):
            self.busy = False
            self._say(t("Upload failed: {exc}", exc=exc), config.WARNING)

        from ..account import community
        community.upload_community_function(
            account,
            function_name=name, fx=fx, fy=fy,
            description=description, tags=tags,
            community_id=(current.community_id if current else None),
            on_success=on_ok, on_error=on_err)

    def _link_community_row(self, resp):
        """Attach the id of the freshly uploaded community row to the local
        function, so later local saves and deletes stay in sync with it."""
        row_id = None
        try:
            data = getattr(resp, "data", None)
            if isinstance(data, (list, tuple)) and data and isinstance(data[0], dict):
                row_id = str(data[0].get("id") or "") or None
        except Exception:  # noqa: BLE001 - a missing id only means no future sync
            row_id = None
        if not row_id or not self.editing_id:
            return
        functions = self._library()
        updated = []
        for function in functions:
            if function.id == self.editing_id and function.community_id != row_id:
                updated.append(SavedFunction(id=function.id, name=function.name,
                                             fx=function.fx, fy=function.fy,
                                             description=function.description,
                                             tags=function.tags,
                                             source=function.source,
                                             community_id=row_id,
                                             blocks=function.blocks))
            else:
                updated.append(function)
        self.session.function_library = updated
        self._persist()

    def _new(self):
        """Start a new function: an empty editor and an empty name."""
        self.editor.set_lines(["", ""])
        self.name_input.set_text("")
        self.desc_input.set_text("")
        self.tags_input.set_text("")
        self.editing_id = None
        self.reset_blocks()
        self._say("New function. Write Fx and Fy, then save it.", config.TEXT_DIM)

    def _load(self, function):
        """Put a saved function into the editor so it can be changed.

        A function written with blocks comes back as those blocks (on the
        Blocks tab), not as one flat formula.
        """
        self.editor.set_lines([function.fx, function.fy])
        self.restore_blocks(function.blocks)
        self.name_input.set_text(function.name)
        self.desc_input.set_text(getattr(function, "description", "") or "")
        self.tags_input.set_text(tags_to_text(getattr(function, "tags", ()) or ()))
        self.editing_id = function.id
        if getattr(function, "community_id", None):
            message = t("Loaded “{name}” from the community. Change it and save to update.",
                        name=function.name)
        else:
            message = t("Loaded “{name}”. Change it and save to update.", name=function.name)
        self._say(message, config.TEXT_DIM)

    def confirm_rect(self):
        """The delete warning's card, in the middle of the screen."""
        rect = pygame.Rect(0, 0, px(CONFIRM_W), px(CONFIRM_H))
        rect.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        return rect

    def _ask_delete(self, function):
        """Delete at once, or first warn when other functions use this one."""
        users = functions_using(self._library(), function.id)
        if not users:
            self._delete(function)
            return
        card = self.confirm_rect()
        bw, bh = px(CONFIRM_BUTTON[0]), px(CONFIRM_BUTTON[1])
        y = card.bottom - px(CONFIRM_PAD) - bh
        gap = px(12)
        self.delete_confirm = {
            "function": function,
            "users": users,
            "cancel": Button((card.centerx - gap // 2 - bw, y, bw, bh), "Cancel",
                             style="plain", font_size=16),
            "delete": Button((card.centerx + gap // 2, y, bw, bh), "Delete",
                             style="danger", font_size=16),
        }
        self.audio.play("click")

    def _delete_confirm_event(self, event):
        """The delete warning owns every event while it is up; True then."""
        if self.delete_confirm is None:
            return False
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.audio.play("click")
            self.delete_confirm = None
            return True
        for action in ("cancel", "delete"):
            if self.delete_confirm[action].handle_event(event) == "click":
                self.audio.play("click")
                function = self.delete_confirm["function"]
                self.delete_confirm = None
                if action == "delete":
                    self._delete(function)
                return True
        return True                    # modal: nothing behind it takes input

    def _delete(self, function):
        """Remove a function from the library (and from the community).

        When the function was published, the community copy is removed with
        it — the same behaviour the custom levels have.
        """
        functions = [f for f in self._library() if f.id != function.id]
        self.session.function_library = functions
        # A deleted function can no longer be the one the levels start with.
        if getattr(self.session, "imported_function_id", None) == function.id:
            self.session.imported_function_id = None
        if self.editing_id == function.id:
            self.editing_id = None
        self._say(t("Deleted “{name}”.", name=function.name), config.TEXT_DIM)
        self._persist()
        self._rebuild()
        community_id = getattr(function, "community_id", None)
        account = self.manager.account
        if community_id and account is not None and account.is_authenticated():
            try:
                from ..account import community
                community.delete_community_function(
                    function_id=community_id, account=account,
                    on_error=lambda exc: self._say(
                        t("Deleted locally; the community copy could not be removed: {exc}",
                          exc=exc),
                        config.WARNING))
            except Exception:  # noqa: BLE001 - the local delete must never block
                pass

    def _to_levels(self):
        self.audio.play("click")
        if self.back_to is not None:
            self.manager.switch(self.back_to())
            return
        from .levels import LevelSelectScene
        self.manager.switch(LevelSelectScene(self.manager))

    # ------------------------------------------------------------------ input
    def _text_field_active(self):
        """True when one of the lab's text fields has the keyboard."""
        return (self.name_input.active or self.start_x_input.active
                or self.start_y_input.active
                or self.desc_input.active or self.tags_input.active)

    def handle_event(self, event):
        if getattr(self, "delete_confirm", None) is not None and \
                self._delete_confirm_event(event):
            return                     # the warning owns every event while it is up
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            # Esc closes the open box first, then the editor's autocomplete,
            # and only then leaves the lab.
            if getattr(self, "add_menu_open", False):
                self.add_menu_open = False
                return
            block_list = getattr(self, "block_list", None)
            if block_list is not None and block_list.selected is not None:
                self.select_block(None)
                return
            if self.editor.completion_open() and self.editor.handle_event(event):
                return
            self._to_levels()
            return
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL):
            # A click or wheel goes to another widget: the popup closes.
            self.editor.close_completions()
        if self._blocks_event(event):
            # The tabs, or the Blocks tab's panel and boxes, took the event.
            return
        # The name field, the two coordinate fields, the description and the
        # tags share the keyboard: only the focused one gets the text.
        self.name_input.handle_event(event)
        self.start_x_input.handle_event(event)
        self.start_y_input.handle_event(event)
        self.desc_input.handle_event(event)
        self.tags_input.handle_event(event)
        if not self.on_blocks_tab:     # on the Blocks tab the editor is not on screen
            if self._text_field_active():
                if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP,
                                  pygame.MOUSEMOTION):
                    self.editor.handle_event(event)
            elif self.editor.handle_event(event):
                return
        if self.save_button.handle_event(event) == "click":
            self._save()
            return
        if self.upload_button.handle_event(event) == "click":
            self._try_upload()
            return
        if self.new_button.handle_event(event) == "click":
            self._new()
            return
        if self.community_button.handle_event(event) == "click":
            self.audio.play("click")
            from .community import open_community
            # Back rebuilds this Lab with the same formulas, blocks, open tab
            # and return target, so a detour through the Community never loses
            # the handoff.
            fx_text, fy_text = self.editor.lines
            blocks = self.block_list.to_dicts()
            mode = self.editor_mode
            back_to = self.back_to
            name = self.name_input.text
            description = self.desc_input.text
            tags = self.tags_input.text
            editing_id = self.editing_id
            open_community(self.manager, "functions",
                           back_to=lambda manager: FunctionLabScene(
                               manager, fx_text=fx_text, fy_text=fy_text,
                               back_to=back_to, blocks=blocks, mode=mode,
                               name=name, description=description, tags=tags,
                               editing_id=editing_id))
            return
        if self.start_reset_button.handle_event(event) == "click":
            self._reset_start()
            return
        if self.back_button.handle_event(event) == "click":
            self._to_levels()
            return
        if self.prev_button.handle_event(event) == "click":
            self.page -= 1
            self._rebuild()
            return
        if self.next_button.handle_event(event) == "click":
            self.page += 1
            self._rebuild()
            return
        if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                and self.plot_rect.collidepoint(event.pos)):
            # A click on the preview releases the probe there.
            self._set_start_from_preview(event.pos)
            return
        for function, _rect, buttons in self.rows:
            if buttons["load"].handle_event(event) == "click":
                self._load(function)
                return
            if buttons["delete"].handle_event(event) == "click":
                self._ask_delete(function)
                return

    def update(self, dt):
        self.editor.update(dt)
        if self.message_timer > 0:
            self.message_timer -= dt
            if self.message_timer <= 0:
                self.message = ""

    # ------------------------------------------------------------------ drawing
    def _rebuild(self):
        """The visible library rows (one page of them)."""
        functions = self._library()
        self.page_count = max(1, -(-len(functions) // ROWS_PER_PAGE))
        self.page = max(0, min(self.page, self.page_count - 1))
        start = self.page * ROWS_PER_PAGE
        self.rows = []
        y = ROWS_Y
        for function in functions[start:start + ROWS_PER_PAGE]:
            rect = pygame.Rect(px(PLOT_X), px(y), px(PLOT_W), px(ROW_H) - px(4))
            buttons = {
                "load": Button(pygame.Rect(px(BTN_LOAD_X), px(y + 4), px(BTN_LOAD_W),
                                           px(ROW_H) - px(12)), "Load", style="plain",
                               font_size=13),
                "delete": Button(pygame.Rect(px(BTN_DEL_X), px(y + 4), px(BTN_DEL_W),
                                             px(ROW_H) - px(12)), "×", style="plain",
                                 font_size=13),
            }
            self.rows.append((function, rect, buttons))
            y += ROW_H
        self.prev_button.enabled = self.page > 0
        self.next_button.enabled = self.page < self.page_count - 1

    def _draw_plot(self, surface):
        vp = self.viewport
        surface.blit(self.plot_background, (vp.left, vp.top))
        if self.field_layer is not None:
            surface.blit(self.field_layer, (vp.left, vp.top))
        if self.probe:
            points = [vp.to_screen(x, y) for x, y in self.probe]
            # The probe may leave the map: keep its trail inside the preview.
            previous_clip = surface.get_clip()
            surface.set_clip(self.plot_rect)
            try:
                if len(points) > 1:
                    pygame.draw.lines(surface, config.TRAIL, False, points, max(1, px(2)))
                pygame.draw.circle(surface, config.SUCCESS, points[0], px(4))
                pygame.draw.circle(surface, config.ACCENT, points[-1], px(4))
            finally:
                surface.set_clip(previous_clip)
        pygame.draw.rect(surface, config.PANEL_EDGE, self.plot_rect,
                         max(1, px(1)), border_radius=px(4))
        render.draw_legend(surface, (self.plot_rect.centerx, self.plot_rect.bottom - px(16)),
                           self.max_force)
        # The preview is a coordinate graph too: (x, y) under the mouse.
        draw_coordinate_readout(surface, canvas_mouse_position(self.manager), vp)

    def _draw_library(self, surface):
        functions = self._library()
        draw_text(surface, "SAVED FUNCTIONS", (px(PLOT_X), px(LIST_HEADER_Y)), 14,
                  config.TEXT, kind="bold")
        draw_text(surface, f"{len(functions)} / {MAX_FUNCTIONS}", (px(PLOT_X + 210),
                  px(LIST_HEADER_Y)), 13, config.TEXT_DIM)
        if not functions:
            draw_text(surface, "No functions yet — write one and press Save.",
                      (px(PLOT_X), px(ROWS_Y + 6)), 14, config.TEXT_DIM)
            return
        for function, rect, buttons in self.rows:
            hovered = rect.collidepoint(canvas_mouse_position(self.manager))
            pygame.draw.rect(surface, config.EDITOR_LINE_HL if hovered else config.PANEL_BG,
                             rect, border_radius=px(4))
            from ..i18n import verbatim, verbatim_or
            # Library names and formulas are player-authored: show them as typed.
            draw_text(surface, fit_text(verbatim(function.name), px(NAME_COL_W - 8), 15, "bold"),
                      (px(NAME_COL_X) + px(6), rect.centery), 15, config.TEXT,
                      kind="bold", anchor="midleft")
            draw_text(surface, fit_text(verbatim_or(function.fx, "-"), px(FX_COL_W - 8), 13, "mono"),
                      (px(FX_COL_X), rect.centery), 13, config.TEXT_DIM, kind="mono",
                      anchor="midleft")
            draw_text(surface, fit_text(verbatim_or(function.fy, "-"), px(FY_COL_W - 8), 13, "mono"),
                      (px(FY_COL_X), rect.centery), 13, config.TEXT_DIM, kind="mono",
                      anchor="midleft")
            for button in buttons.values():
                button.draw(surface)
        if self.page_count > 1:
            self.prev_button.draw(surface)
            self.next_button.draw(surface)
            draw_text(surface, f"Page {self.page + 1} / {self.page_count}",
                      (px(PAGE_TEXT_X), px(LIST_HEADER_Y - 8)), 12, config.TEXT_DIM)

    def _draw_start_fields(self, surface):
        """The probe's start point: the two coordinate fields and the Reset."""
        draw_text(surface, "PROBE START", (px(LEFT_X), px(START_LABEL_Y)), 12,
                  config.TEXT_DIM, kind="bold")
        draw_text(surface, "x", (px(START_X_LABEL_X), px(START_Y + 17)), 13,
                  config.TEXT_DIM, anchor="midleft")
        draw_text(surface, "y", (px(START_Y_LABEL_X), px(START_Y + 17)), 13,
                  config.TEXT_DIM, anchor="midleft")
        self.start_x_input.draw(surface)
        self.start_y_input.draw(surface)
        self.start_reset_button.draw(surface)
        # A field that holds no usable number is marked.
        for name, field in (("x", self.start_x_input), ("y", self.start_y_input)):
            if name in self.start_error:
                pygame.draw.rect(surface, config.DANGER, field.rect,
                                 width=max(1, px(1)), border_radius=px(4))

    def draw(self, surface):
        surface.blit(self.background, (0, 0))
        draw_text(surface, "BLOCK WORKSHOP", (px(LEFT_X), px(24)), 26, config.TEXT, kind="bold")
        draw_text(surface, "Write a force function, watch it act, name it and save it.",
                  (px(LEFT_X), px(54)), 14, config.TEXT_DIM)
        self._draw_lab_editor(surface)
        draw_text(surface, "NAME", (px(LEFT_X), px(NAME_LABEL_Y)), 12, config.TEXT_DIM,
                  kind="bold")
        self.name_input.draw(surface)
        self.save_button.label = "Update" if self.editing_id else "Save"
        self.save_button.draw(surface)
        self.new_button.draw(surface)
        self.community_button.draw(surface)
        self.upload_button.draw(surface)
        self._draw_start_fields(surface)
        self.back_button.draw(surface)
        draw_text(surface, "DESCRIPTION", (px(LEFT_X), px(DESC_LABEL_Y)), 12,
                  config.TEXT_DIM, kind="bold")
        self.desc_input.draw(surface)
        draw_text(surface, "TAGS", (px(LEFT_X), px(TAGS_LABEL_Y)), 12,
                  config.TEXT_DIM, kind="bold")
        self.tags_input.draw(surface)
        self._draw_plot(surface)

        # Translate each sentence before joining: a concatenated pair is not a
        # catalog key, and translating them together would leave them in English.
        probe_text = translate(f"Probe: a 1 kg particle released at "
                               f"({_format_coordinate(self.start_x)}, "
                               f"{_format_coordinate(self.start_y)}) m.")
        if len(self.probe) > 1:
            end = self.probe[-1]
            probe_text += translate(f"  It ended at ({end[0]:.2f}, {end[1]:.2f}) m.")
        elif self.valid:
            probe_text += translate(self._no_probe_reason())
        draw_text(surface, probe_text, (px(PLOT_X), px(LEGEND_TEXT_Y)), 13, config.TEXT_DIM)
        self._draw_library(surface)

        # A transient message first; otherwise the Blocks tab's standing notice
        # (the formula was edited by hand, a typed formula about to be replaced).
        shown, shown_color = self.message, self.message_color
        if not shown:
            shown, shown_color = self.blocks_notice() or "", config.WARNING
        if shown:
            for i, line in enumerate(wrap_text(shown, 13, px(LEFT_W))[:3]):
                draw_text(surface, line, (px(LEFT_X), px(STATUS_Y + i * 18)), 13,
                          shown_color)
        if self.on_blocks_tab:
            # The blocks write the formulas: show them where the hint would be.
            self._draw_blocks_formulas(
                surface, pygame.Rect(px(LEFT_X), px(HINT_Y), px(LEFT_W), px(64)))
        else:
            hint_lines = wrap_text(HINT_TEXT, 13, px(LEFT_W))
            # Only the lines that stay above the back button are drawn: a longer
            # translation must not run under it.
            max_lines = max(1, (self.back_button.rect.top - px(4) - px(HINT_Y)) // px(18))
            if len(hint_lines) > max_lines:
                hint_lines = hint_lines[:max_lines]
                hint_lines[-1] += "…"
            for i, line in enumerate(hint_lines):
                draw_text(surface, line, (px(LEFT_X), px(HINT_Y + i * 18)), 13,
                          config.TEXT_FAINT)
        # Last, so the boxes float over everything they were placed on.
        self._draw_blocks_overlays(surface)
        self._draw_delete_confirm(surface)

    def _draw_delete_confirm(self, surface):
        """The warning over the whole screen: this function is used by others."""
        if self.delete_confirm is None:
            return
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 200))
        surface.blit(shade, (0, 0))
        card = self.confirm_rect()
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(6))
        pygame.draw.rect(surface, config.WARNING, card, width=max(1, px(1)),
                         border_radius=px(6))
        function = self.delete_confirm["function"]
        x, y = card.x + px(CONFIRM_PAD), card.y + px(CONFIRM_PAD)
        draw_text(surface, t("Delete “{name}”?", name=function.name), (x, y), 22,
                  config.WARNING, kind="bold")
        y += px(40)
        names = ", ".join(other.name for other in self.delete_confirm["users"])
        lines = wrap_text(t("These functions use it: {names}", names=names), 16,
                          card.w - 2 * px(CONFIRM_PAD))
        if len(lines) > 3:               # the card holds three lines: say there are more
            lines = lines[:3]
            lines[-1] += "…"
        for line in lines:
            draw_text(surface, line, (x, y), 16, config.TEXT)
            y += px(22)
        for button in self.delete_confirm.values():
            if isinstance(button, Button):
                button.draw(surface)


# Aliases (the scene is reachable under a few names in tests and scripts).
FunctionLab = FunctionLabScene
LabScene = FunctionLabScene

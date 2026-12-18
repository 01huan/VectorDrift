"""The block editor: one field block's sliders and option toggles, in a panel.

Give it a field_blocks.Block, the names of its params and options the player
may change (in the order to show them) and the area to draw in. Each param
gets a row with its label, a slider and its value; each option a row with its
label and one toggle per value, the current one lit. Labels, ranges and steps
all come from field_blocks.toml.

Every change makes a new Block (Block is frozen): read ``editor.block`` or
pass ``on_change``, which is called with the new Block once per change.

A slider follows a drag, jumps to where its track is clicked, and moves one
step per Left or Right arrow while it has the focus (a click on it gives the
focus, a click anywhere else takes it away). Values always land on the
param's step grid and inside its range (field_blocks.snap).

The panel does not know which screen it is on: the lesson's block pages, the
game's block Builder and the Function Lab all use it. ``enabled = False``
locks it (in flight) and dims it.

The game editor's parameter sliders (param_panel.py) are not reused: they
are rows of one list over a single shared range, with continuous values,
no focus and no keyboard, and their tests reach into that row geometry.
"""

from dataclasses import replace

import pygame

from .. import config
from ..config import px
from ..field_blocks import (
    BLOCK_OPTIONS,
    BLOCK_PARAMS,
    Block,
    block_spec,
    describe_entry,
    fmt_number,
    snap,
)
from ..i18n import verbatim
from ..ui import Button, draw_text, fit_text

ROW_H = 34                      # logical px per row
LABEL_W = 150                   # the label column
VALUE_W = 54                    # the value column (sliders)
GAP = 10                        # between columns and between toggles
KNOB_R = 7
TRACK_W = 4
LABEL_SIZE = 15
VALUE_SIZE = 15
TOGGLE_SIZE = 14
TOGGLE_H = 26


class Slider:
    """One number on a track, from ``spec.min`` to ``spec.max`` in steps of ``spec.step``."""

    def __init__(self, spec, value, rect):
        self.spec = spec
        self.name = spec.name
        self.label = spec.label
        self.min, self.max, self.step = spec.min, spec.max, spec.step
        self.rect = pygame.Rect(rect)   # the whole row
        self.value = snap(value, spec)
        self.dragging = False

    def track(self):
        """(left, right, y) of the track."""
        r = self.rect
        return (r.x + px(LABEL_W + GAP), r.right - px(VALUE_W + GAP), r.centery)

    def knob_x(self):
        left, right, _y = self.track()
        return round(left + (self.value - self.min) / (self.max - self.min) * (right - left))

    def value_at(self, x):
        """The value under screen x, on the step grid and in range."""
        left, right, _y = self.track()
        share = (x - left) / max(1, right - left)
        return snap(self.min + share * (self.max - self.min), self.spec)

    def on_track(self, pos):
        left, right, _y = self.track()
        return self.rect.collidepoint(pos) and left - px(KNOB_R) <= pos[0] <= right + px(KNOB_R)

    def set_value(self, value):
        """Snap ``value`` in; True if that changed it."""
        value = snap(value, self.spec)
        if value == self.value:
            return False
        self.value = value
        return True

    def nudge(self, steps):
        return self.set_value(self.value + steps * self.step)

    def draw(self, surface, focused=False, enabled=True):
        left, right, y = self.track()
        dim = not enabled
        draw_text(surface, fit_text(self.label, px(LABEL_W), LABEL_SIZE), (self.rect.x, y), LABEL_SIZE,
                  config.TEXT_FAINT if dim else config.TEXT_DIM, anchor="midleft")
        width = max(2, px(TRACK_W))
        pygame.draw.line(surface, config.EDITOR_BORDER, (left, y), (right, y), width)
        if self.min < 0 < self.max:         # where zero is
            zero = round(left + (0 - self.min) / (self.max - self.min) * (right - left))
            pygame.draw.line(surface, config.TEXT_FAINT, (zero, y - px(5)), (zero, y + px(5)),
                             max(1, px(1)))
            start = zero
        else:
            start = left
        knob = (self.knob_x(), y)
        color = config.TEXT_FAINT if dim else config.ACCENT
        pygame.draw.line(surface, color, (start, y), (knob[0], y), width)
        if focused and enabled:
            pygame.draw.circle(surface, config.ACCENT, knob, px(KNOB_R + 4), max(1, px(2)))
        pygame.draw.circle(surface, config.OUTLINE, knob, px(KNOB_R) + max(1, px(1)))
        pygame.draw.circle(surface, color if (self.dragging or focused) else
                           (config.TEXT_FAINT if dim else config.TEXT), knob, px(KNOB_R))
        draw_text(surface, verbatim(fmt_number(self.value)), (self.rect.right, y), VALUE_SIZE,
                  config.TEXT_FAINT if dim else config.SYN_NUMBER, kind="mono", anchor="midright")


class _ParamRow:
    kind = "param"

    def __init__(self, slider):
        self.slider = slider
        self.name = slider.name
        self.rect = slider.rect


class _OptionRow:
    kind = "option"

    def __init__(self, spec, value, rect):
        self.spec = spec
        self.name = spec.name
        self.label = spec.label
        self.value = value
        self.values = [v for v, _label in spec.values]
        self.buttons = [Button((0, 0, 0, px(TOGGLE_H)), label, style="plain",
                               font_size=TOGGLE_SIZE) for _v, label in spec.values]
        self.rect = pygame.Rect(rect)
        self.place(self.rect)
        self._light()

    def place(self, rect):
        """The row moved: the toggles follow it."""
        self.rect = pygame.Rect(rect)
        x0 = self.rect.x + px(LABEL_W + GAP)
        n = len(self.buttons)
        width = (self.rect.right - x0 - (n - 1) * px(GAP)) // n
        top = self.rect.centery - px(TOGGLE_H) // 2
        for k, button in enumerate(self.buttons):
            button.rect = pygame.Rect(x0 + k * (width + px(GAP)), top, width, px(TOGGLE_H))

    def _light(self):
        for value, button in zip(self.values, self.buttons):
            button.style = "primary" if value == self.value else "plain"

    def set_value(self, value):
        changed = value != self.value
        self.value = value
        self._light()
        return changed

    def draw(self, surface, enabled=True):
        draw_text(surface, fit_text(self.label, px(LABEL_W), LABEL_SIZE), (self.rect.x, self.rect.centery),
                  LABEL_SIZE, config.TEXT_FAINT if not enabled else config.TEXT_DIM, anchor="midleft")
        for button in self.buttons:
            button.enabled = enabled
            label = button.label
            button.label = fit_text(label, button.rect.w - px(8), TOGGLE_SIZE)
            button.draw(surface)
            button.label = label


class BlockEditor:
    """Sliders and toggles for the ``editable`` names of ``block``, stacked in ``area``."""

    def __init__(self, block, editable, area, on_change=None):
        self.block = block
        self.area = pygame.Rect(area)
        self.on_change = on_change
        self.enabled = True
        self.focused = None             # the Slider the arrow keys move
        self._dragging = None
        spec = block_spec(block.kind)
        params = {p.name: p for p in spec.params}
        options = {o.name: o for o in spec.options}
        self.rows = []
        for k, name in enumerate(editable):
            rect = pygame.Rect(self.area.x, self.area.y + k * px(ROW_H), self.area.w, px(ROW_H))
            if name in params:
                self.rows.append(_ParamRow(Slider(params[name], block.params[name], rect)))
            elif name in options:
                self.rows.append(_OptionRow(options[name], block.options[name], rect))
            else:
                raise ValueError(f"{name!r} is not a parameter or option of {block.kind} "
                                 f"(it has {list(BLOCK_PARAMS[block.kind]) + list(BLOCK_OPTIONS[block.kind])})")

    @property
    def height(self):
        """How tall the rows are together (px)."""
        return len(self.rows) * px(ROW_H)

    def sliders(self):
        return [row.slider for row in self.rows if row.kind == "param"]

    def place(self, box, area):
        """The box moved: every row follows it."""
        self.box = box
        self.area = pygame.Rect(area)
        for k, row in enumerate(self.rows):
            rect = pygame.Rect(self.area.x, self.area.y + k * px(ROW_H), self.area.w,
                               px(ROW_H))
            if row.kind == "param":
                row.rect = row.slider.rect = rect
            else:
                row.place(rect)

    def set_block(self, block):
        """Show ``block`` (Reset): every row takes its value, nothing is reported."""
        self.block = block
        for row in self.rows:
            if row.kind == "param":
                row.slider.value = snap(block.params[row.name], row.slider.spec)
            else:
                row.set_value(block.options[row.name])
        self.focused = self._dragging = None
        for slider in self.sliders():
            slider.dragging = False

    # --- changes ------------------------------------------------------------------------
    def _changed(self):
        """Build the new Block from the rows and report it."""
        params = dict(self.block.params)
        options = dict(self.block.options)
        for row in self.rows:
            if row.kind == "param":
                params[row.name] = row.slider.value
            else:
                options[row.name] = row.value
        self.block = Block(self.block.kind, options=options, params=params)
        if self.on_change is not None:
            self.on_change(self.block)

    # --- input --------------------------------------------------------------------------
    def handle_event(self, event):
        """Return True when the event was the panel's."""
        if not self.enabled:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            return self._press(event.pos)
        if event.type == pygame.MOUSEMOTION:
            for row in self.rows:
                if row.kind == "option":
                    for button in row.buttons:
                        button.handle_event(event)
            if self._dragging is not None:
                if self._dragging.set_value(self._dragging.value_at(event.pos[0])):
                    self._changed()
                return True
            return False
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self._dragging is not None:
            self._dragging.dragging = False
            self._dragging = None
            return True
        if event.type == pygame.KEYDOWN and self.focused is not None and event.key in (
                pygame.K_LEFT, pygame.K_RIGHT):
            if self.focused.nudge(1 if event.key == pygame.K_RIGHT else -1):
                self._changed()
            return True
        return False

    def _press(self, pos):
        for row in self.rows:
            if row.kind == "param" and row.slider.on_track(pos):
                slider = row.slider
                self.focused = self._dragging = slider
                slider.dragging = True
                if slider.set_value(slider.value_at(pos[0])):
                    self._changed()
                return True
            if row.kind == "option":
                for value, button in zip(row.values, row.buttons):
                    if button.rect.collidepoint(pos):
                        self.focused = None
                        if row.set_value(value):
                            self._changed()
                        return True
        self.focused = None
        return False

    # --- drawing ------------------------------------------------------------------------
    def draw(self, surface):
        for row in self.rows:
            if row.kind == "param":
                row.slider.draw(surface, focused=row.slider is self.focused, enabled=self.enabled)
            else:
                row.draw(surface, enabled=self.enabled)


LINK_H = 26                     # a row that opens something, or the back row
# A function's box (its variables and layers) never grows past this: more rows
# scroll instead, so the box always fits the window and every row is reachable.
MAX_ROWS_H = config.WINDOW_H - px(60)
SCROLL_STEP = 20                # logical px per wheel notch


class FunctionEditor:
    """A saved function's layers in one box: its variables and what it is made of.

    The selected function shows a slider per variable and one row per entry it
    was made from (a block or another function). Clicking a row goes into that
    entry - a function shows its own entries again, a field block its
    parameters - down to the last layer; a back row climbs out.

    Every layer is editable: a variable or parameter changed at any depth is
    written into that entry, and every function above it writes its formula
    again from its entries (compose), so the field follows the change.

    The owners use it like BlockEditor: ``block`` is the root FunctionRef,
    ``sliders()`` the shown layer's rows, ``set_block`` puts one back after a
    refused change, ``place`` re-flows it in a resized box, and
    ``enabled = False`` locks it.
    """

    MAX_DEPTH = 12

    def __init__(self, ref, area, on_change=None):
        self.root = ref
        self.block = ref            # what the owners call the entry being edited
        self.stack = [(ref, None)]  # (entry, its index in the one above) per layer
        self.area = pygame.Rect(area)
        self.box = None
        self.on_change = on_change
        self.enabled = True
        self.focused = None
        self._dragging = None
        self._sliders = []          # the shown layer's rows
        self._links = []            # (entry, rect): a row that goes into it
        self._back = None           # the back row, when below the root
        self._scroll = 0            # px the rows are scrolled up
        self.notice = ""            # why the last click opened nothing (the depth cap)
        self._build_sliders()
        self._layout()

    # --- the layers -------------------------------------------------------------------
    @property
    def current(self):
        """The layer shown: the root, or what was opened inside it."""
        return self.stack[-1][0]

    @property
    def title(self):
        """The box's title: the layer shown, and why it cannot go deeper."""
        text = describe_entry(self.current)
        return f"{text} · {self.notice}" if self.notice else text

    @staticmethod
    def _layer_height(entry):
        return (len(entry.params) * px(ROW_H)
                + len(getattr(entry, "entries", ())) * px(LINK_H))

    @classmethod
    def rows_height(cls, ref):
        """The rows height of the first layer: the root's variables and entries."""
        return min(cls._layer_height(ref), MAX_ROWS_H)

    def _content_height(self):
        rows = len(self._sliders) * px(ROW_H) + len(self._links) * px(LINK_H)
        return rows + (px(LINK_H) if self._back is not None else 0)

    @property
    def height(self):
        """How tall the rows are shown (px): the layer shown, up to MAX_ROWS_H."""
        return min(self._content_height(), MAX_ROWS_H)

    def sliders(self):
        return list(self._sliders)

    def _build_sliders(self):
        """The shown layer's rows: its variables (a function) or parameters (a block)."""
        from ..field_blocks import ParamSpec
        from ..formula_params import PARAM_DEFAULT, PARAM_MAX, PARAM_MIN, PARAM_STEP

        layer = self.current
        values = layer.params
        if isinstance(layer, Block):
            spec = block_spec(layer.kind)
            specs = [(p.name, p.label, p.min, p.max, p.step, p.default) for p in spec.params]
        else:
            specs = [(name, name, PARAM_MIN, PARAM_MAX, PARAM_STEP, PARAM_DEFAULT)
                     for name in values]
        self._sliders = []
        for name, label, low, high, step, default in specs:
            spec = ParamSpec(name, label, low, high, step, default)
            self._sliders.append(Slider(spec, values.get(name, default),
                                        pygame.Rect(0, 0, 0, px(ROW_H))))

    def _layout(self):
        """Every row of the layer shown in the area, from the top, scrolled."""
        x, y, w = self.area.x, 0, self.area.w
        rows = []
        for row in self._sliders:
            rows.append((row, pygame.Rect(x, y, w, px(ROW_H))))
            y += px(ROW_H)
        back = None
        links = []
        if len(self.stack) > 1:
            back = pygame.Rect(x, y, w, px(LINK_H))
            y += px(LINK_H)
        for entry in getattr(self.current, "entries", ()):
            links.append((entry, pygame.Rect(x, y, w, px(LINK_H))))
            y += px(LINK_H)
        # More rows than the box holds: the scroll keeps every one reachable.
        self._scroll = max(0, min(self._scroll, y - min(y, MAX_ROWS_H)))
        shift = self.area.y - self._scroll
        for row, rect in rows:
            row.rect = rect.move(0, shift)
        self._back = None if back is None else back.move(0, shift)
        self._links = [(entry, rect.move(0, shift)) for entry, rect in links]

    def place(self, box, area):
        """The box (and the rows area in it) changed size: re-flow the rows."""
        self.box = box
        self.area = pygame.Rect(area)
        self._layout()

    def set_block(self, ref):
        """Show ``ref`` again (a refused change): back to its first layer."""
        self.root = self.block = ref
        self.stack = [(ref, None)]
        self._scroll = 0
        self.focused = self._dragging = None
        self._build_sliders()
        self._layout()

    def _go(self, index):
        """Open entry ``index`` of the shown layer (or say why it cannot)."""
        if len(self.stack) >= self.MAX_DEPTH:
            self.notice = "Maximum depth reached."
            return
        self.stack.append((self.current.entries[index], index))
        self._entered()

    def _up(self):
        """Climb out of the shown layer."""
        self.stack.pop()
        self._entered()

    def _entered(self):
        self._scroll = 0
        self.notice = ""
        self.focused = self._dragging = None
        self._build_sliders()
        self._layout()

    # --- changes ------------------------------------------------------------------------
    def _changed(self):
        """The sliders changed their layer: it and every layer above are written again."""
        from ..field_blocks import compose

        layer = self.current
        values = {row.name: row.value for row in self._sliders}
        if isinstance(layer, Block):
            entry = Block(layer.kind, options=dict(layer.options), params=values)
        else:
            entry = replace(layer, params=values)
        depth = len(self.stack) - 1
        self.stack[depth] = (entry, self.stack[depth][1])
        for k in range(depth - 1, -1, -1):
            parent, parent_index = self.stack[k]
            entries = list(parent.entries)
            entries[self.stack[k + 1][1]] = entry
            fx, fy = compose(entries)
            # It no longer mirrors the saved function: a later refresh must
            # keep this adjustment instead of reading the library again.
            entry = replace(parent, entries=entries, fx=fx, fy=fy, function_id="")
            self.stack[k] = (entry, parent_index)
        self.root = self.block = self.stack[0][0]
        if self.on_change is not None:
            self.on_change(self.block)

    # --- input --------------------------------------------------------------------------
    def handle_event(self, event):
        """Return True when the editor's rows took the event."""
        if not self.enabled:
            return False
        if event.type == pygame.MOUSEWHEEL:
            if self._content_height() <= self.height:
                return False
            self._scroll = max(0, min(self._scroll - event.y * px(SCROLL_STEP),
                                      self._content_height() - self.height))
            self._layout()
            return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if not self.area.collidepoint(event.pos):
                return False
            for k, (_entry, rect) in enumerate(self._links):
                if rect.collidepoint(event.pos):
                    self._go(k)
                    return True
            if self._back is not None and self._back.collidepoint(event.pos):
                self._up()
                return True
            for row in self._sliders:
                if row.on_track(event.pos):
                    self.focused = self._dragging = row
                    row.dragging = True
                    if row.set_value(row.value_at(event.pos[0])):
                        self._changed()
                    return True
            self.focused = None
            return False
        if event.type == pygame.MOUSEMOTION and self._dragging is not None:
            if self._dragging.set_value(self._dragging.value_at(event.pos[0])):
                self._changed()
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self._dragging is not None:
            self._dragging.dragging = False
            self._dragging = None
            return True
        if (event.type == pygame.KEYDOWN and self.focused is not None
                and event.key in (pygame.K_LEFT, pygame.K_RIGHT)):
            if self.focused.nudge(1 if event.key == pygame.K_RIGHT else -1):
                self._changed()
            return True
        return False

    # --- drawing ------------------------------------------------------------------------
    def draw(self, surface):
        previous = surface.get_clip()
        surface.set_clip(self.area.clip(previous))   # the scrolled rows stay in the box
        try:
            for row in self._sliders:
                row.draw(surface, focused=row is self.focused, enabled=self.enabled)
            if self._back is not None:
                self._draw_link(surface, self._back, "‹ Back", config.TEXT_DIM)
            for entry, rect in self._links:
                self._draw_link(surface, rect, describe_entry(entry), config.TEXT)
        finally:
            surface.set_clip(previous)

    def _draw_link(self, surface, rect, text, color):
        """A row that goes somewhere: its line, a bottom rule and the text."""
        pygame.draw.line(surface, config.EDITOR_BORDER, (rect.x, rect.bottom - 1),
                         (rect.right - 1, rect.bottom - 1), max(1, px(1)))
        line = fit_text(verbatim(text), rect.w - px(28), 13)
        draw_text(surface, verbatim(line), (rect.x + px(6), rect.centery), 13, color,
                  anchor="midleft")


__all__ = ["BlockEditor", "FunctionEditor", "Slider", "ROW_H"]

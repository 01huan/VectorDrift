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
from ..field_blocks import BLOCK_OPTIONS, BLOCK_PARAMS, Block, block_spec, fmt_number, snap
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
        self.rect = pygame.Rect(rect)
        self.value = value
        x0 = self.rect.x + px(LABEL_W + GAP)
        n = len(spec.values)
        width = (self.rect.right - x0 - (n - 1) * px(GAP)) // n
        top = self.rect.centery - px(TOGGLE_H) // 2
        self.values = [v for v, _label in spec.values]
        self.buttons = [Button((x0 + k * (width + px(GAP)), top, width, px(TOGGLE_H)), label,
                               style="plain", font_size=TOGGLE_SIZE)
                        for k, (_v, label) in enumerate(spec.values)]
        self._light()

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


class FunctionEditor:
    """Sliders for the variables of a saved function used as a block.

    A saved function's Fx / Fy may use the game's parameter letters.  Used
    as a block it gets one slider per letter, like a field block's
    parameters: the values belong to this use only (the saved function is
    not changed) and compose() writes them into the formula.

    The owners use it like BlockEditor: ``block`` is the current
    FunctionRef, ``sliders()`` its rows, ``set_block`` puts one back after a
    refused change, and ``enabled = False`` locks it.
    """

    def __init__(self, ref, area, on_change=None):
        from ..field_blocks import ParamSpec
        from ..formula_params import PARAM_DEFAULT, PARAM_MAX, PARAM_MIN, PARAM_STEP

        self.ref = ref
        self.block = ref           # what the owners call the entry being edited
        self.area = pygame.Rect(area)
        self.on_change = on_change
        self.enabled = True
        self.focused = None
        self._dragging = None
        self.rows = []
        for k, (name, value) in enumerate(ref.params.items()):
            rect = pygame.Rect(self.area.x, self.area.y + k * px(ROW_H), self.area.w,
                               px(ROW_H))
            spec = ParamSpec(name, name, PARAM_MIN, PARAM_MAX, PARAM_STEP, PARAM_DEFAULT)
            self.rows.append(Slider(spec, value, rect))

    @property
    def height(self):
        """How tall the rows are together (px)."""
        return len(self.rows) * px(ROW_H)

    def sliders(self):
        return list(self.rows)

    def set_block(self, ref):
        """Show ``ref`` again (a refused change): every slider takes its value."""
        self.ref = self.block = ref
        for row in self.rows:
            row.value = snap(ref.params.get(row.name, row.spec.default), row.spec)
        self.focused = self._dragging = None
        for row in self.rows:
            row.dragging = False

    def _changed(self):
        params = {row.name: row.value for row in self.rows}
        self.ref = self.block = replace(self.ref, params=params)
        if self.on_change is not None:
            self.on_change(self.block)

    def handle_event(self, event):
        """Return True when the editor's rows took the event."""
        if not self.enabled:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for row in self.rows:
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

    def draw(self, surface):
        for row in self.rows:
            row.draw(surface, focused=row is self.focused, enabled=self.enabled)


__all__ = ["BlockEditor", "FunctionEditor", "Slider", "ROW_H"]

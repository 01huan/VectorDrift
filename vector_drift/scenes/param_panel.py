"""Sliders for the formula parameters, drawn in the game editor's footer.

While the player sets up a launch, a formula such as ``a*(5 - x)`` shows a
PARAMETERS section in place of TELEMETRY (which only has values in flight):
one row per parameter with a slider and its value. Dragging, clicking the
track or turning the mouse wheel over a row changes the value; the scene
then checks the formulas again, so the arrows follow at once.

There is no limit on how many parameters a formula may use: the footer
shows as many rows as fit and the rest scroll (the mouse wheel scrolls when
there are more rows than fit, and adjusts a value otherwise). A thin
scrollbar on the right says where in the list the panel is.
"""

import pygame

from .. import config
from ..config import px
from ..formula_params import PARAM_DEFAULT, PARAM_MAX, PARAM_MIN, PARAM_STEP, clamp, format_value
from ..i18n import verbatim
from ..ui import draw_text

ROW_H = 26                      # logical px: three rows fit the 88 px footer
LABEL_W = 24
VALUE_W = 46
KNOB_R = 6
SCROLL_W = 2


class ParamPanel:
    def __init__(self, values):
        self.values = values        # name -> value, shared with the session
        self.names = []             # the parameters the formulas use now, in order
        self.scroll = 0             # the first row shown
        self._dragging = None

    def set_names(self, names):
        """The formulas changed: show these parameters (new ones start at 1)."""
        self.names = list(names)
        for name in self.names:
            self.values[name] = clamp(self.values.get(name, PARAM_DEFAULT))
        if self._dragging not in self.names:
            self._dragging = None

    def end_drag(self):
        """Stop a slider drag whose release went elsewhere (a modal opened)."""
        self._dragging = None

    def params(self):
        """name -> value for the parameters shown."""
        return {name: self.values[name] for name in self.names}

    # --- geometry --------------------------------------------------------------------
    def visible_count(self, area):
        """How many rows fit the footer at once."""
        return max(1, area.h // px(ROW_H))

    def max_scroll(self, area):
        return max(0, len(self.names) - self.visible_count(area))

    def _clamp(self, area):
        self.scroll = max(0, min(self.scroll, self.max_scroll(area)))

    def row_rect(self, area, k):
        """Row ``k`` (of all of them), where it shows with the current scroll."""
        return pygame.Rect(area.x, area.y + px(ROW_H) * (k - self.scroll), area.w, px(ROW_H))

    def track(self, area, k):
        """(left, right, y) of row ``k``'s slider track."""
        row = self.row_rect(area, k)
        return (row.x + px(12 + LABEL_W), row.right - px(12 + VALUE_W), row.centery)

    def knob_x(self, area, k):
        left, right, _y = self.track(area, k)
        share = (self.values[self.names[k]] - PARAM_MIN) / (PARAM_MAX - PARAM_MIN)
        return round(left + share * (right - left))

    def _value_at(self, area, k, x):
        left, right, _y = self.track(area, k)
        share = (x - left) / max(1, right - left)
        return clamp(PARAM_MIN + share * (PARAM_MAX - PARAM_MIN))

    def _row_at(self, area, pos):
        """The row (of all of them) under ``pos``, or None."""
        count = self.visible_count(area)
        if not (area.x <= pos[0] <= area.right
                and area.y <= pos[1] < area.y + count * px(ROW_H)):
            return None
        k = self.scroll + (pos[1] - area.y) // px(ROW_H)
        return k if 0 <= k < len(self.names) else None

    # --- input -----------------------------------------------------------------------
    def handle_event(self, event, area, mouse_pos=None):
        """Return True when the event was the panel's (a value may have changed).

        ``mouse_pos`` is the mouse in canvas coordinates, for the wheel (its
        event has no position); the window's own pixels are only right while
        the window shows the canvas unscaled.
        """
        if not self.names:
            return False
        self._clamp(area)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            k = self._row_at(area, event.pos)
            if k is None:
                return False
            left, right, _y = self.track(area, k)
            if not left - px(KNOB_R) <= event.pos[0] <= right + px(KNOB_R):
                return False
            self._dragging = self.names[k]
            self._set(self.names[k], self._value_at(area, k, event.pos[0]))
            return True
        if event.type == pygame.MOUSEMOTION and self._dragging is not None:
            k = self.names.index(self._dragging)
            self._set(self._dragging, self._value_at(area, k, event.pos[0]))
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self._dragging is not None:
            self._dragging = None
            return True
        if event.type == pygame.MOUSEWHEEL:
            if self.max_scroll(area) > 0:
                # More rows than fit: the wheel scrolls instead of changing a value.
                self.scroll = max(0, min(self.scroll - event.y, self.max_scroll(area)))
                return True
            k = self._row_at(area, pygame.mouse.get_pos() if mouse_pos is None else mouse_pos)
            if k is None:
                return False
            name = self.names[k]
            self._set(name, self.values[name] + PARAM_STEP * event.y)
            return True
        return False

    def _set(self, name, value):
        self.values[name] = clamp(value)

    # --- drawing ---------------------------------------------------------------------
    def draw(self, surface, area):
        self._clamp(area)
        count = self.visible_count(area)
        for k in range(self.scroll, min(len(self.names), self.scroll + count)):
            left, right, y = self.track(area, k)
            name = self.names[k]
            draw_text(surface, verbatim(name), (area.x + px(12), y), 14, config.SYN_IDENT,
                      kind="mono", anchor="midleft")
            pygame.draw.line(surface, config.EDITOR_BORDER, (left, y), (right, y), max(2, px(3)))
            zero = round(left + (0 - PARAM_MIN) / (PARAM_MAX - PARAM_MIN) * (right - left))
            pygame.draw.line(surface, config.TEXT_FAINT, (zero, y - px(4)), (zero, y + px(4)),
                             max(1, px(1)))
            knob = (self.knob_x(area, k), y)
            pygame.draw.line(surface, config.ACCENT, (zero, y), (knob[0], y), max(2, px(3)))
            pygame.draw.circle(surface, config.ACCENT if self._dragging == name else config.TEXT,
                               knob, px(KNOB_R))
            draw_text(surface, verbatim(format_value(self.values[name])),
                      (area.right - px(12), y), 13, config.SYN_NUMBER, kind="mono",
                      anchor="midright")
        if self.max_scroll(area) > 0:
            track = pygame.Rect(area.right - px(SCROLL_W + 2), area.y + px(3),
                                px(SCROLL_W), area.h - px(6))
            pygame.draw.rect(surface, config.EDITOR_BORDER, track)
            thumb_h = max(px(10), track.h * count // len(self.names))
            thumb_y = (track.y + (track.h - thumb_h) * self.scroll
                       // max(1, self.max_scroll(area)))
            pygame.draw.rect(surface, config.TEXT_DIM, (track.x, thumb_y, track.w, thumb_h))


__all__ = ["ParamPanel", "ROW_H"]

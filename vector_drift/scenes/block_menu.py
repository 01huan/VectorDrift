"""The + Add block menu, shared by the game's Blocks tab and the Block Workshop.

One column of rows: the operator group first, then the five field blocks, then
the functions saved in the Block Workshop - the lab is where a function
becomes a block, so a saved function is one more piece to build a field from.
Picking a block adds it with its defaults; picking a function adds it as one
entry carrying that function's Fx / Fy (builder.BlockList.add_function).

A function row shows its formulas, and its description too when it has one
(the row is taller then).  The list scrolls with the mouse wheel when it is
longer than MENU_ROWS rows or taller than ROWS_MAX_H (the owners route wheel
events here while the menu is open).  This module only knows the rows and
their geometry: the owners place the box, draw it with ``draw`` and ask
``hit`` what was clicked.
"""

import pygame

from .. import config
from ..config import px
from ..field_blocks import BLOCK_IDS, block_spec
from ..i18n import verbatim
from ..ui import draw_text, fit_text

TITLE_H = 30
ITEM_H = 40
DESC_ITEM_H = 54                    # a function row with a description
MENU_ROWS = 7                       # rows shown at most; the rest scroll
ROWS_MAX_H = 296                    # ... and the shown rows never grow taller
PAD = 4
TITLE = "+ Add block"
FUNCTIONS_HEADER = "YOUR FUNCTIONS"
GROUP_NAME = "Operator group"
GROUP_SUMMARY = "Two slots combined with + - * / (click its operator to change it)."
# Shared with the two blocks panels (the game's Blocks tab and the lab).
DETACHED_TEXT = "The formula was edited by hand, so the blocks no longer match."
TYPED_TEXT = "Adding a block replaces the formula you typed."
REUSE_LABEL = "Use blocks again"

NAME_SIZE = 15
SUMMARY_SIZE = 13
HEADER_SIZE = 11
FORMULA_SIZE = 12
DESC_SIZE = 12
SCROLL_W = 3


class BlockMenu:
    """The add menu's rows - the blocks, then the saved functions - and its scroll."""

    def __init__(self):
        self.scroll = 0

    # --- the rows -------------------------------------------------------------------------
    @staticmethod
    def entries(functions):
        """("group", "+"), ("block", kind), ("header", label) or
        ("function", SavedFunction) per row; the operator group is first, so it
        sits at the top of the menu, one row away, however many saved functions
        follow."""
        rows = [("group", "+")]
        rows += [("block", kind) for kind in BLOCK_IDS]
        functions = list(functions or ())
        if functions:
            rows.append(("header", FUNCTIONS_HEADER))
            rows += [("function", function) for function in functions]
        return rows

    @staticmethod
    def row_height(entry):
        """A row's height: a function with a description needs one more line."""
        kind, value = entry
        if kind == "function" and getattr(value, "description", ""):
            return px(DESC_ITEM_H)
        return px(ITEM_H)

    def _window(self, rows, start):
        """The rows shown from ``start``: at most MENU_ROWS and ROWS_MAX_H tall."""
        shown, total = [], 0
        for entry in rows[start:start + MENU_ROWS]:
            height = self.row_height(entry)
            if shown and total + height > px(ROWS_MAX_H):
                break
            shown.append(entry)
            total += height
        return shown

    def _max_scroll(self, rows):
        """The last start that still shows the last row.

        The size cap may show fewer than MENU_ROWS rows, so the maximum is
        counted from the end, not assumed to be len(rows) - MENU_ROWS - or the
        last rows could never be reached.
        """
        if not rows:
            return 0
        total, count = 0, 0
        for entry in reversed(rows):
            height = self.row_height(entry)
            if count and total + height > px(ROWS_MAX_H):
                break
            total += height
            count += 1
            if count == MENU_ROWS:
                break
        return max(0, len(rows) - count)

    def visible(self, functions):
        """(first row index, rows shown): the scroll kept in range, the rows within the size."""
        rows = self.entries(functions)
        self.scroll = max(0, min(self.scroll, self._max_scroll(rows)))
        return self.scroll, self._window(rows, self.scroll)

    def height(self, functions):
        """The box's height: the title, the shown rows and the padding."""
        _start, rows = self.visible(functions)
        return px(TITLE_H) + sum(self.row_height(entry) for entry in rows) + px(PAD)

    def item_rect(self, box, row, functions):
        """The rect of visible row ``row`` (0 is the first shown)."""
        _start, rows = self.visible(functions)
        y = box.y + px(TITLE_H)
        for entry in rows[:row]:
            y += self.row_height(entry)
        return pygame.Rect(box.x + px(4), y, box.w - px(8), self.row_height(rows[row]))

    def hit(self, box, pos, functions):
        """("block", kind) or ("function", SavedFunction) at ``pos`` in ``box``; None otherwise."""
        _start, rows = self.visible(functions)
        for k, (kind, value) in enumerate(rows):
            if self.item_rect(box, k, functions).collidepoint(pos):
                return (kind, value) if kind in ("block", "function", "group") else None
        return None

    def wheel(self, functions, dy):
        """Scroll by a wheel event (``dy`` > 0 is up); True when the shown rows moved."""
        rows = self.entries(functions)
        before = self.visible(functions)[0]
        self.scroll = max(0, min(before - dy, self._max_scroll(rows)))
        return self.scroll != before


def draw(surface, box, menu, functions, mouse=(-1, -1)):
    """The menu box: its title, the visible rows and a scrollbar when rows are hidden."""
    pygame.draw.rect(surface, config.EDITOR_BG, box, border_radius=px(6))
    pygame.draw.rect(surface, config.ACCENT, box, max(1, px(1)), border_radius=px(6))
    draw_text(surface, TITLE, (box.x + px(12), box.y + px(TITLE_H) // 2), 14, config.TEXT,
              kind="bold", anchor="midleft")
    start, rows = menu.visible(functions)
    for k, (kind, value) in enumerate(rows):
        item = menu.item_rect(box, k, functions)
        if kind != "header" and item.collidepoint(mouse):
            pygame.draw.rect(surface, config.EDITOR_LINE_HL, item, border_radius=px(4))
        if kind == "header":
            draw_text(surface, value, (item.x + px(8), item.centery), HEADER_SIZE,
                      config.TEXT_DIM, kind="bold", anchor="midleft")
        elif kind in ("block", "group"):
            name = block_spec(value).name if kind == "block" else GROUP_NAME
            summary = block_spec(value).summary if kind == "block" else GROUP_SUMMARY
            draw_text(surface, name, (item.x + px(8), item.y + px(12)), NAME_SIZE,
                      config.ACCENT, kind="bold", anchor="midleft")
            summary = fit_text(summary, item.w - px(16), SUMMARY_SIZE)
            draw_text(surface, summary, (item.x + px(8), item.y + px(29)), SUMMARY_SIZE,
                      config.TEXT_DIM, anchor="midleft")
        else:
            name = fit_text(verbatim(value.name), item.w - px(16), NAME_SIZE, "bold")
            draw_text(surface, verbatim(name), (item.x + px(8), item.y + px(11)), NAME_SIZE,
                      config.ACCENT, kind="bold", anchor="midleft")
            label = f"Fx {value.fx or '0'}    Fy {value.fy or '0'}"
            label = fit_text(verbatim(label), item.w - px(16), FORMULA_SIZE, "mono")
            draw_text(surface, verbatim(label), (item.x + px(8), item.y + px(26)),
                      FORMULA_SIZE, config.TEXT_DIM, kind="mono", anchor="midleft")
            description = getattr(value, "description", "")
            if description:
                line = fit_text(verbatim(description), item.w - px(16), DESC_SIZE)
                draw_text(surface, verbatim(line), (item.x + px(8), item.y + px(41)),
                          DESC_SIZE, config.TEXT_FAINT, anchor="midleft")
    total = len(menu.entries(functions))
    if total > len(rows):
        rows_h = sum(menu.row_height(entry) for entry in rows)
        track = pygame.Rect(box.right - px(SCROLL_W + 3), box.y + px(TITLE_H),
                            px(SCROLL_W), rows_h)
        pygame.draw.rect(surface, config.EDITOR_BORDER, track)
        thumb_h = max(px(10), track.h * len(rows) // total)
        thumb_y = track.y + (track.h - thumb_h) * start // max(1, total - len(rows))
        pygame.draw.rect(surface, config.TEXT_DIM, (track.x, thumb_y, track.w, thumb_h))


__all__ = ["BlockMenu", "draw", "MENU_ROWS", "ITEM_H", "DESC_ITEM_H", "ROWS_MAX_H", "TITLE_H",
           "DETACHED_TEXT", "TYPED_TEXT", "REUSE_LABEL"]

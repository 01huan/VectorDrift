"""The + Add block menu, shared by the game's Blocks tab and the Function Lab.

One column of rows: the five field blocks first, then the functions saved in
the Function Lab - the lab is where a function becomes a block, so a saved
function is one more piece to build a field from.  Picking a block adds it
with its defaults; picking a function adds it as one entry carrying that
function's Fx / Fy (builder.BlockList.add_function).

The list scrolls with the mouse wheel when it is longer than MENU_ROWS rows
(the owners route wheel events here while the menu is open).  This module
only knows the rows and their geometry: the owners place the box, draw it
with ``draw`` and ask ``hit`` what was clicked.
"""

import pygame

from .. import config
from ..config import px
from ..field_blocks import BLOCK_IDS, block_spec
from ..i18n import verbatim
from ..ui import draw_text, fit_text

TITLE_H = 30
ITEM_H = 40
MENU_ROWS = 7                       # rows shown at once; the rest scroll
PAD = 4
TITLE = "+ Add block"
FUNCTIONS_HEADER = "YOUR FUNCTIONS"
# Shared with the two blocks panels (the game's Blocks tab and the lab).
DETACHED_TEXT = "The formula was edited by hand, so the blocks no longer match."
TYPED_TEXT = "Adding a block replaces the formula you typed."
REUSE_LABEL = "Use blocks again"

NAME_SIZE = 15
SUMMARY_SIZE = 13
HEADER_SIZE = 11
SCROLL_W = 3


class BlockMenu:
    """The add menu's rows - the blocks, then the saved functions - and its scroll."""

    def __init__(self):
        self.scroll = 0

    # --- the rows -------------------------------------------------------------------------
    @staticmethod
    def entries(functions):
        """("block", kind), ("header", label) or ("function", SavedFunction) per row."""
        rows = [("block", kind) for kind in BLOCK_IDS]
        functions = list(functions or ())
        if functions:
            rows.append(("header", FUNCTIONS_HEADER))
            rows += [("function", function) for function in functions]
        return rows

    def height(self, functions):
        """The box's height: the title, the visible rows and the padding."""
        rows = min(len(self.entries(functions)), MENU_ROWS)
        return px(TITLE_H) + rows * px(ITEM_H) + px(PAD)

    def visible(self, functions):
        """(first row index, rows shown), the scroll kept in range."""
        rows = self.entries(functions)
        self.scroll = max(0, min(self.scroll, max(0, len(rows) - MENU_ROWS)))
        return self.scroll, rows[self.scroll:self.scroll + MENU_ROWS]

    def item_rect(self, box, row):
        """The rect of visible row ``row`` (0 is the first shown)."""
        return pygame.Rect(box.x + px(4), box.y + px(TITLE_H) + row * px(ITEM_H),
                           box.w - px(8), px(ITEM_H))

    def hit(self, box, pos, functions):
        """("block", kind) or ("function", SavedFunction) at ``pos`` in ``box``; None otherwise."""
        _start, rows = self.visible(functions)
        for k, (kind, value) in enumerate(rows):
            if self.item_rect(box, k).collidepoint(pos):
                return (kind, value) if kind in ("block", "function") else None
        return None

    def wheel(self, functions, dy):
        """Scroll by a wheel event (``dy`` > 0 is up); True when the shown rows moved."""
        rows = len(self.entries(functions))
        before = self.visible(functions)[0]
        self.scroll = max(0, min(before - dy, max(0, rows - MENU_ROWS)))
        return self.scroll != before


def draw(surface, box, menu, functions, mouse=(-1, -1)):
    """The menu box: its title, the visible rows and a scrollbar when rows are hidden."""
    pygame.draw.rect(surface, config.EDITOR_BG, box, border_radius=px(6))
    pygame.draw.rect(surface, config.ACCENT, box, max(1, px(1)), border_radius=px(6))
    draw_text(surface, TITLE, (box.x + px(12), box.y + px(TITLE_H) // 2), 14, config.TEXT,
              kind="bold", anchor="midleft")
    start, rows = menu.visible(functions)
    for k, (kind, value) in enumerate(rows):
        item = menu.item_rect(box, k)
        if kind != "header" and item.collidepoint(mouse):
            pygame.draw.rect(surface, config.EDITOR_LINE_HL, item, border_radius=px(4))
        if kind == "header":
            draw_text(surface, value, (item.x + px(8), item.centery), HEADER_SIZE,
                      config.TEXT_DIM, kind="bold", anchor="midleft")
        elif kind == "block":
            spec = block_spec(value)
            draw_text(surface, spec.name, (item.x + px(8), item.y + px(12)), NAME_SIZE,
                      config.ACCENT, kind="bold", anchor="midleft")
            summary = fit_text(spec.summary, item.w - px(16), SUMMARY_SIZE)
            draw_text(surface, summary, (item.x + px(8), item.y + px(29)), SUMMARY_SIZE,
                      config.TEXT_DIM, anchor="midleft")
        else:
            name = fit_text(verbatim(value.name), item.w - px(16), NAME_SIZE, "bold")
            draw_text(surface, verbatim(name), (item.x + px(8), item.y + px(12)), NAME_SIZE,
                      config.ACCENT, kind="bold", anchor="midleft")
            label = f"Fx {value.fx or '0'}    Fy {value.fy or '0'}"
            label = fit_text(verbatim(label), item.w - px(16), 12, "mono")
            draw_text(surface, verbatim(label), (item.x + px(8), item.y + px(29)), 12,
                      config.TEXT_DIM, kind="mono", anchor="midleft")
    total = len(menu.entries(functions))
    if total > MENU_ROWS:
        track = pygame.Rect(box.right - px(SCROLL_W + 3), box.y + px(TITLE_H),
                            px(SCROLL_W), MENU_ROWS * px(ITEM_H))
        pygame.draw.rect(surface, config.EDITOR_BORDER, track)
        thumb_h = max(px(10), track.h * MENU_ROWS // total)
        thumb_y = track.y + (track.h - thumb_h) * start // max(1, total - MENU_ROWS)
        pygame.draw.rect(surface, config.TEXT_DIM, (track.x, thumb_y, track.w, thumb_h))


__all__ = ["BlockMenu", "draw", "MENU_ROWS", "ITEM_H", "TITLE_H",
           "DETACHED_TEXT", "TYPED_TEXT", "REUSE_LABEL"]

"""The in-level formula reference: syntax, the function signatures, examples, blocks.

Opened from the pause menu's "Formula help" row and drawn over the game like
the pause menu itself. Esc or Close puts it away. The function list comes
from expr_registry.DOCS, so a new function appears here by itself.

The Blocks section lists the five field blocks, each with its formula
template (field_blocks.BLOCK_TEMPLATES), and notes that they combine with
+ - * /. A row is a button: clicking it asks the level to open that block's
page of the Field Blocks lesson over the paused level (handle_event returns
("lesson", block id)).
"""

from collections import namedtuple

import pygame

from .. import config
from ..config import px
from ..expr_registry import FUNCTIONS, name_doc
from ..field_blocks import BLOCK_IDS, BLOCK_TEMPLATES, block_spec
from ..ui import Button, draw_text, get_font, wrap_text

CARD_W, CARD_H = 720, 670
PAD = 28
LINE_H = 24
TEXT_SIZE = 16

SYNTAX = ("x and y are the ship's position; pi and e are constants. Use + - * / ^, "
          "brackets, and put a number next to anything to multiply (2x, 3sin(x)). "
          "The Fx and Fy boxes already have their '='.")

EXAMPLES = (
    ("Pull to the centre", "Fx = -x    Fy = -y"),
    ("A swirl", "Fx = -y    Fy = x"),
    ("Up, bending with x", "Fx = 2    Fy = x - y"),
)


ROW_H, ROW_GAP = 30, 4          # the Blocks rows
ROW_PAD = 10                    # text inset at either end of a row
ROW_TEXT = 15
ARROW = "\u203a"                # ›

# One clickable Blocks row: the block's English name (drawn translated), its
# template, and where the row, the name, the template and the arrow are.
BlockRow = namedtuple("BlockRow", "block_id name template rect name_rect template_rect arrow_rect")


def function_signatures():
    """Every function's signature, in one comma-separated line."""
    return ", ".join(name_doc(name).signature for name in FUNCTIONS)


class FormulaHelp:
    def __init__(self):
        self.card = pygame.Rect(0, 0, px(CARD_W), px(CARD_H))
        self.card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        self.close_button = Button((0, 0, px(110), px(38)), "Close", style="plain", font_size=15)
        self.close_button.rect.bottomright = (self.card.right - px(PAD), self.card.bottom - px(PAD))
        self.content_bottom = 0        # where the last row ended (must clear the Close button)
        self.mouse = (-1, -1)

    # --- layout -------------------------------------------------------------------------
    def _paragraph_end(self, text, y, width):
        """The y below a paragraph drawn at ``y`` (see _paragraph)."""
        return y + px(26) + len(wrap_text(text, TEXT_SIZE, width)) * px(LINE_H) + px(14)

    def _blocks_top(self):
        """The y of the "Blocks" title: below the title, Syntax, Functions and Examples."""
        width = self.card.w - 2 * px(PAD)
        y = self.card.y + px(22) + px(44)
        y = self._paragraph_end(SYNTAX, y, width)
        y = self._paragraph_end(function_signatures(), y, width)
        return y + px(28) + len(EXAMPLES) * px(24) + px(14)

    def block_rows(self):
        """The five Blocks rows (BlockRow), top to bottom, in the current language."""
        from ..i18n import translate
        x = self.card.x + px(PAD)
        width = self.card.w - 2 * px(PAD)
        y = self._blocks_top() + px(28)
        font, mono = get_font(ROW_TEXT), get_font(ROW_TEXT, "mono")
        names = {block_id: block_spec(block_id).name for block_id in BLOCK_IDS}
        # The template column follows the widest translated name, like the Examples above.
        name_w = max(font.size(translate(name))[0] for name in names.values()) + px(12)
        arrow_w, arrow_h = font.size(ARROW)
        rows = []
        for block_id in BLOCK_IDS:
            rect = pygame.Rect(x, y, width, px(ROW_H))
            template = "    ".join(BLOCK_TEMPLATES[block_id])
            name_size = font.size(translate(names[block_id]))
            name_rect = pygame.Rect((0, 0), name_size)
            name_rect.midleft = (rect.x + px(ROW_PAD), rect.centery)
            template_rect = pygame.Rect((0, 0), mono.size(template))
            template_rect.midleft = (rect.x + px(ROW_PAD) + name_w, rect.centery)
            arrow_rect = pygame.Rect((0, 0), (arrow_w, arrow_h))
            arrow_rect.midright = (rect.right - px(ROW_PAD), rect.centery)
            rows.append(BlockRow(block_id, names[block_id], template, rect, name_rect,
                                 template_rect, arrow_rect))
            y += px(ROW_H) + px(ROW_GAP)
        return rows

    @property
    def hovered(self):
        """The block id of the row under the mouse, or None."""
        return self._row_at(self.mouse)

    def _row_at(self, pos):
        return next((row.block_id for row in self.block_rows() if row.rect.collidepoint(pos)), None)

    # --- input --------------------------------------------------------------------------
    def handle_event(self, event):
        """"close" when the player asked to put it away, ("lesson", block id) for a row."""
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            return "close"
        if event.type == pygame.MOUSEMOTION:
            self.mouse = event.pos
        if self.close_button.handle_event(event) == "click":
            return "close"
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            block_id = self._row_at(event.pos)
            if block_id is not None:
                return ("lesson", block_id)
        return None

    def draw(self, surface):
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 210))
        surface.blit(shade, (0, 0))
        card = self.card
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(6))
        pygame.draw.rect(surface, config.ACCENT, card, max(1, px(1)), border_radius=px(6))
        x = card.x + px(PAD)
        width = card.w - 2 * px(PAD)
        y = card.y + px(22)
        draw_text(surface, "Formula help", (x, y), 26, config.TEXT, kind="bold")
        y += px(44)
        y = self._paragraph(surface, "Syntax", SYNTAX, x, y, width)
        y = self._paragraph(surface, "Functions", function_signatures(), x, y, width)
        draw_text(surface, "Examples", (x, y), 18, config.ACCENT, kind="bold")
        y += px(28)
        from ..i18n import translate
        rows = [(translate(label) + ":", formula) for label, formula in EXAMPLES]
        # The formula column follows the widest translated label, whatever face it needs.
        label_w = max(get_font(15).size(text)[0] for text, _ in rows) + px(12)
        for label, formula in rows:
            draw_text(surface, label, (x, y), 15, config.TEXT_DIM, translate=False)
            draw_text(surface, formula, (x + label_w, y), 15, config.TEXT, kind="mono")
            y += px(24)
        y += px(14)
        title = draw_text(surface, "Blocks", (x, y), 18, config.ACCENT, kind="bold")
        draw_text(surface, "Combine with + - * /", (title.right + px(10), y + px(4)), 13,
                  config.TEXT_DIM)
        rows = self.block_rows()
        hovered = self.hovered
        for row in rows:
            hover = row.block_id == hovered
            pygame.draw.rect(surface, config.BUTTON_PLAIN_HOVER if hover else config.BUTTON_PLAIN,
                             row.rect, border_radius=px(4))
            draw_text(surface, row.name, row.name_rect.topleft, ROW_TEXT,
                      config.TEXT if hover else config.TEXT_DIM)
            draw_text(surface, row.template, row.template_rect.topleft, ROW_TEXT, config.TEXT,
                      kind="mono", translate=False)
            draw_text(surface, ARROW, row.arrow_rect.topleft, ROW_TEXT,
                      config.ACCENT if hover else config.TEXT_DIM, translate=False)
        self.content_bottom = rows[-1].rect.bottom
        self.close_button.draw(surface)

    @staticmethod
    def _paragraph(surface, title, text, x, y, width):
        """A titled, wrapped paragraph; returns the y below it."""
        draw_text(surface, title, (x, y), 18, config.ACCENT, kind="bold")
        y += px(26)
        for line in wrap_text(text, TEXT_SIZE, width):
            draw_text(surface, line, (x, y), TEXT_SIZE, config.TEXT_DIM)
            y += px(LINE_H)
        return y + px(14)


__all__ = ["FormulaHelp", "function_signatures"]

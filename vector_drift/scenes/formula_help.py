"""The in-level formula reference: syntax, the function signatures, examples.

Opened from the pause menu's "Formula help" row and drawn over the game like
the pause menu itself. Read only: Esc or Close puts it away. The function list
comes from expr_registry.DOCS, so a new function appears here by itself.
"""

import pygame

from .. import config
from ..config import px
from ..expr_registry import FUNCTIONS, name_doc
from ..ui import Button, draw_text, get_font, wrap_text

CARD_W, CARD_H = 720, 520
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

    def handle_event(self, event):
        """Report "close" when the player asked to put it away."""
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            return "close"
        if self.close_button.handle_event(event) == "click":
            return "close"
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
        self.content_bottom = y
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

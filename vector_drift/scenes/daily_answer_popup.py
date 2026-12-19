"""The daily map's Answer dialog: pay for today's reference answer, then see it.

Three modes, styled like the Hint dialog (hint_popup.py):

* ``"confirm"`` -- "Show today's answer for N coins? (You have M)", Cancel / Show answer
* ``"short"``   -- too few coins: says so, Close only
* ``"answer"``  -- the reference answer with Apply, Close, and under it the
  blocks that make the same answer (one line each, describe())

handle_event only reports what the player asked for -- "confirm", "cancel",
"apply" or "close" -- and the GameScene decides what happens (charging,
filling the editor).
"""

import pygame

from .. import config
from ..config import px
from ..field_blocks import describe_entry
from ..i18n import translate
from ..ui import Button, draw_text, fit_text, get_font, wrap_text

CARD_W = 620
CARD_H = {"confirm": 280, "short": 200, "answer": 280}
PAD = 28
TEXT_SIZE = 17
NOTE_SIZE = 15
LINE_H = 26
BUTTON_W, BUTTON_H = 120, 40
ANSWER_TEXT_SIZE = 16    # mono
ANSWER_LINE_H = 20      # a formula too long for one line puts Fy on a second line
ANSWER_GAP = 12         # least room between the formulas and the Apply button
BLOCKS_GAP = 14         # between the answer row and the blocks heading
BLOCK_LINE_H = 24       # the heading and each block's line
BLOCK_TEXT_SIZE = 15
BLOCK_INDENT = 12       # block lines start where the formula does
BUTTON_GAP = 16         # least room between the last block line and the buttons

COST_NOTE = ("Paying is the only cost: coins you collect and the clear reward still count. "
             "You pay once per day; today's answer stays free after that.")


ANSWER_NOTE = "Today's reference answer. Other force fields can reach the target too."
BLOCKS_HEADING = "Made from these blocks"


def confirm_message(price, balance):
    return f"Show today's answer for {price} coins? (You have {balance})"


def short_message(price):
    return f"You need {price} coins to see today's answer."


class DailyAnswerPopup:
    """One dialog; ``mode`` says which of its three faces is up."""

    def __init__(self, fx, fy, blocks=()):
        self.fx, self.fy = fx, fy
        self.blocks = tuple(blocks)     # the same answer as field blocks (Apply on the Blocks tab)
        self.mode = None
        self.message = ""
        self.card = pygame.Rect(0, 0, px(CARD_W), px(CARD_H["confirm"]))
        bw, bh = px(BUTTON_W), px(BUTTON_H)
        self.cancel_button = Button((0, 0, bw, bh), "Cancel", style="plain", font_size=15)
        self.confirm_button = Button((0, 0, bw, bh), "Show answer", style="danger", font_size=15)
        self.close_button = Button((0, 0, bw, bh), "Close", style="plain", font_size=15)
        self.apply_button = Button((0, 0, px(90), px(32)), "Apply", style="primary", font_size=14)
        self.answer_row = pygame.Rect(0, 0, 0, 0)
        self.blocks_rects = []          # the heading's and each block line's row (answer face)

    # ------------------------------------------------------------------ modes
    def show_confirm(self, price, balance):
        self._set_mode("confirm", confirm_message(price, balance))

    def show_short(self, price):
        self._set_mode("short", short_message(price))

    def show_answer(self):
        self._set_mode("answer", "")

    def _note_height(self):
        return len(wrap_text(ANSWER_NOTE, TEXT_SIZE, px(CARD_W) - 2 * px(PAD))) * px(LINE_H)

    def _card_height(self, mode):
        """CARD_H, or on the answer face with blocks as tall as its block lines need."""
        height = px(CARD_H[mode])
        if mode != "answer" or not self.blocks:
            return height
        row_bottom = px(78) + self._note_height() + px(10) + px(40)
        lines_bottom = row_bottom + px(BLOCKS_GAP) + (len(self.blocks) + 1) * px(BLOCK_LINE_H)
        return max(height, lines_bottom + px(BUTTON_GAP) + px(BUTTON_H) + px(PAD))

    def _set_mode(self, mode, message):
        self.mode, self.message = mode, message
        self.card.size = (px(CARD_W), self._card_height(mode))
        self.card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        gap = px(12)
        row_y = self.card.bottom - px(PAD) - px(BUTTON_H)
        self.cancel_button.rect.topright = (self.card.centerx - gap // 2, row_y)
        self.confirm_button.rect.topleft = (self.card.centerx + gap // 2, row_y)
        if mode == "short":
            self.close_button.rect.midtop = (self.card.centerx, row_y)
        else:
            self.close_button.rect.topright = (self.card.right - px(PAD), row_y)
        # The answer row under its note, Apply at its right end (like a Hint answer).
        width = self.card.width - 2 * px(PAD)
        note_h = self._note_height()
        self.answer_row = pygame.Rect(self.card.x + px(PAD), self.card.y + px(78) + note_h + px(10),
                                      width, px(40))
        self.apply_button.rect.midright = (self.answer_row.right - px(4), self.answer_row.centery)
        # The blocks under the answer row: a heading, then one row per block.
        self.blocks_rects = []
        if mode == "answer" and self.blocks:
            y = self.answer_row.bottom + px(BLOCKS_GAP)
            for _ in range(len(self.blocks) + 1):
                self.blocks_rects.append(pygame.Rect(self.answer_row.x, y, width, px(BLOCK_LINE_H)))
                y += px(BLOCK_LINE_H)

    def answer_text(self):
        return f"Fx = {self.fx}    Fy = {self.fy}"

    def answer_lines(self):
        """The formula on one line, or Fx / Fy when it would run under Apply."""
        one_line = self.answer_text()
        room = self.answer_row.w - px(12 + 4) - self.apply_button.rect.w - px(ANSWER_GAP)
        font = get_font(ANSWER_TEXT_SIZE, "mono")
        if font.size(one_line)[0] <= room:
            return [one_line]
        lines = [f"Fx = {self.fx}", f"Fy = {self.fy}"]
        return [line if font.size(line)[0] <= room
                else fit_text(line, room, ANSWER_TEXT_SIZE, kind="mono") for line in lines]

    def block_lines(self):
        """The heading and one describe() line per block, translated and cut to fit; [] without blocks."""
        if not self.blocks:
            return []
        width = self.card.width - 2 * px(PAD)
        heading = fit_text(translate(BLOCKS_HEADING), width, NOTE_SIZE, translate=False)
        room = width - px(BLOCK_INDENT)
        return [heading] + [fit_text(describe_entry(block), room, BLOCK_TEXT_SIZE,
                                     translate=False) for block in self.blocks]

    # ------------------------------------------------------------------ input
    def buttons(self):
        """(button, action) pairs that take input in the current mode."""
        if self.mode == "confirm":
            return [(self.cancel_button, "cancel"), (self.confirm_button, "confirm")]
        if self.mode == "answer":
            return [(self.apply_button, "apply"), (self.close_button, "close")]
        return [(self.close_button, "close")]

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                return "cancel" if self.mode == "confirm" else "close"
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return {"confirm": "confirm", "short": "close"}.get(self.mode)
            return None
        for button, action in self.buttons():
            if button.handle_event(event) == "click":
                return action
        return None

    # ------------------------------------------------------------------ draw
    def draw(self, surface):
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 200))
        surface.blit(shade, (0, 0))
        card = self.card
        asking = self.mode != "answer"
        edge = config.WARNING if asking else config.ACCENT
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(6))
        pygame.draw.rect(surface, edge, card, width=max(1, px(1)), border_radius=px(6))
        title = {"confirm": "Show today's answer?", "short": "Not enough coins",
                 "answer": "Answer"}[self.mode]
        draw_text(surface, title, (card.x + px(PAD), card.y + px(22)), 26,
                  config.WARNING if asking else config.TEXT, kind="bold")
        x, y = card.x + px(PAD), card.y + px(78)
        if self.mode == "answer":
            self._draw_answer(surface, x, y)
        else:
            draw_text(surface, self.message, (x, y), TEXT_SIZE, config.TEXT)
            if self.mode == "confirm":
                self._draw_paragraph(surface, COST_NOTE, y + px(36), NOTE_SIZE, config.TEXT_DIM)
        for button, _action in self.buttons():
            button.draw(surface)

    def _draw_paragraph(self, surface, text, y, size=TEXT_SIZE, color=config.TEXT):
        for line in wrap_text(text, size, self.card.width - 2 * px(PAD)):
            draw_text(surface, line, (self.card.x + px(PAD), y), size, color)
            y += px(LINE_H)
        return y

    def _draw_answer(self, surface, x, y):
        self._draw_paragraph(surface, ANSWER_NOTE, y)
        row = self.answer_row
        pygame.draw.rect(surface, config.BG, row, border_radius=px(4))
        lines = self.answer_lines()
        line_y = row.centery - (len(lines) - 1) * px(ANSWER_LINE_H) // 2
        for line in lines:
            draw_text(surface, line, (row.x + px(12), line_y), ANSWER_TEXT_SIZE, config.TEXT,
                      kind="mono", anchor="midleft")
            line_y += px(ANSWER_LINE_H)
        lines = self.block_lines()
        for i, (text, rect) in enumerate(zip(lines, self.blocks_rects)):
            if i == 0:
                draw_text(surface, text, rect.midleft, NOTE_SIZE, config.TEXT_DIM,
                          anchor="midleft", translate=False)
            else:
                draw_text(surface, text, (rect.x + px(BLOCK_INDENT), rect.centery),
                          BLOCK_TEXT_SIZE, config.TEXT, anchor="midleft", translate=False)

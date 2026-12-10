"""The Hint nudge: after the first lost life, point out the Hint button once.

Players did not notice the Hint button. On a level with a hint, the first
life lost after entering the level makes the button pulse for DURATION_S
seconds, with a one-line note beside it that fades out at the end. It only
points: it takes no input and pauses nothing.

Once per entry into the level: a Restart, a Retry or coming back from level
select builds a new game scene and with it a new nudge. A multi-section level
is one entry (the nudge belongs to the scene, not to a section). Opening Hint
before that first lost life means the player already found it: no nudge.
"""

import math

import pygame

from .. import config
from ..config import px
from ..ui_fonts import draw_text

DURATION_S = 4.0                # the button pulses this long
FADE_S = 1.0                    # ... and the note fades out over its last second
PULSE_HZ = 1.25                 # ring grows and shrinks this many times a second
RING = (255, 214, 102)          # tutorial_play.POINTER: the colour that points things out
TEXT = "Stuck? Hint can walk you through it."
TEXT_SIZE = 14
NOTE_FILL = (8, 12, 26)
NOTE_ALPHA = 215


class HintNudge:
    """When to show the nudge; the scene decides whether its level qualifies."""

    def __init__(self):
        self.left = 0.0             # seconds still shown (0: not showing)
        self.spent = False          # shown once, or Hint already opened: never again

    @property
    def active(self):
        return self.left > 0.0

    def trigger(self):
        """A life was lost: start the nudge if it has not been used up. True if it starts."""
        if self.spent:
            return False
        self.spent = True
        self.left = DURATION_S
        return True

    def hint_opened(self):
        """The player opened Hint: they found it, so stop and never nudge again."""
        self.spent = True
        self.left = 0.0

    def update(self, dt):
        if self.left > 0.0:
            self.left = max(0.0, self.left - dt)

    @property
    def elapsed(self):
        return DURATION_S - self.left

    @property
    def alpha(self):
        """0..1 opacity of the note: full, then fading out over the last FADE_S."""
        if not self.active:
            return 0.0
        return min(1.0, self.left / FADE_S)

    @property
    def pulse(self):
        """0..1: how far the ring has grown (a smooth in-out, PULSE_HZ times a second)."""
        return 0.5 - 0.5 * math.cos(2.0 * math.pi * PULSE_HZ * self.elapsed)

    # --- drawing ------------------------------------------------------------------
    def draw(self, surface, button_rect):
        """The ring around ``button_rect`` and the note to the right of the panel."""
        if not self.active:
            return
        alpha = self.alpha
        grow = px(3) + round(px(4) * self.pulse)
        ring = button_rect.inflate(grow * 2, grow * 2)
        layer = pygame.Surface(ring.size, pygame.SRCALPHA)
        pygame.draw.rect(layer, (*RING, round(255 * alpha)), layer.get_rect(),
                         max(2, px(2)), border_radius=px(6))
        surface.blit(layer, ring.topleft)
        self._draw_note(surface, button_rect, alpha)

    @staticmethod
    def _draw_note(surface, button_rect, alpha):
        """One line on a dark pill, just right of the panel, level with the button."""
        probe = pygame.Surface((1, 1), pygame.SRCALPHA)
        text_rect = draw_text(probe, TEXT, (0, 0), TEXT_SIZE, RING, kind="bold")
        pad_x, pad_y = px(10), px(5)
        pill = pygame.Rect(0, 0, text_rect.w + 2 * pad_x, text_rect.h + 2 * pad_y)
        pill.midleft = (config.PANEL_W + px(12), button_rect.centery)
        layer = pygame.Surface(pill.size, pygame.SRCALPHA)
        pygame.draw.rect(layer, (*NOTE_FILL, NOTE_ALPHA), layer.get_rect(), border_radius=px(8))
        pygame.draw.rect(layer, (*RING, 160), layer.get_rect(), max(1, px(1)), border_radius=px(8))
        draw_text(layer, TEXT, (pad_x, pad_y), TEXT_SIZE, RING, kind="bold")
        layer.set_alpha(round(255 * alpha))
        surface.blit(layer, pill.topleft)


__all__ = ["HintNudge", "DURATION_S", "FADE_S", "TEXT"]

"""Compact gameplay music display."""

import pygame

from .. import config
from ..config import px
from ..ui import Button, draw_panel_box, draw_text, fit_text
from .game_layout import CONTENT_W, PAD, R


def _clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}:{seconds:02d}"


class FlightRadio:
    def __init__(self, audio):
        self.audio = audio
        self.rect = R(PAD, 654, CONTENT_W, 56)
        button = R(PAD + CONTENT_W - 44, 667, 34, 28)
        self.next_button = Button(button, "»", style="plain", font_size=19)

    def handle_event(self, event):
        if self.next_button.handle_event(event) == "click":
            self.audio.next_radio_track()
            self.audio.play("click")
            return True
        return False

    def draw(self, surface):
        info = self.audio.radio_position()
        # A lightweight audio stub may report no track at all.
        title, elapsed, duration = info if info else (None, 0.0, 0.0)
        rect = self.rect
        left = rect.left + px(10)
        right = self.next_button.rect.left - px(10)
        draw_panel_box(surface, rect, fill=config.BG, radius=6)
        muted = not self.audio.music_on or self.audio.muted or self.audio.music_volume == 0
        draw_text(surface, "Radio muted" if muted else "Radio", (left, rect.top + px(13)),
                  11, config.TEXT_DIM, kind="bold", anchor="midleft")
        clock = f"{_clock(elapsed)} / {_clock(duration)}" if duration else "—"
        draw_text(surface, clock, (right, rect.top + px(13)), 11, config.TEXT_DIM,
                  kind="mono", anchor="midright")
        title = fit_text(title or "No music playing", right - left, 15, kind="bold")
        draw_text(surface, title, (left, rect.top + px(33)), 15, config.TEXT,
                  kind="bold", anchor="midleft")
        bar = pygame.Rect(left, rect.bottom - px(9), rect.width - px(20), px(3))
        pygame.draw.rect(surface, config.PANEL_EDGE, bar, border_radius=px(2))
        if duration > 0 and elapsed > 0:
            bar.w = round(bar.w * min(1, elapsed / duration))
            pygame.draw.rect(surface, config.TEXT_DIM if muted else config.ACCENT, bar, border_radius=px(2))
        self.next_button.draw(surface)

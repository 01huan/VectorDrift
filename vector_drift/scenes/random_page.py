"""Random Drift page: choose a difficulty, then fly a freshly generated map.

Reached from the level select's Random Drift button, next to Daily.  The two
difficulty cards show what their maps are like (level_presets) and how many
of their own maps were cleared; one card is selected at a time (hover or the
arrow keys) and Play (or Enter) starts it with a new random seed.  Back and
Esc return to the level select.
"""

import pygame

from .. import config, render
from ..config import px
from ..image_assets import COIN_BALANCE
from ..level_presets import dynamic_ids, get_preset
from ..ui import Button, draw_coins, draw_text, fit_text, icon_surface, wrap_text
from .base import Scene
from .xp_ui import draw_level_row

# Layout in logical pixels (1280 x 720).
TITLE_Y = 64
SUBTITLE_Y = 106
BODY_TOP = 150              # the choice block is centred between the subtitle ...
BODY_BOTTOM = 600           # ... and the Back button (y 634)
CARD_W, CARD_H, CARD_GAP = 430, 190, 40
CARD_PAD = 24
CARD_TITLE_SIZE = 21
CARD_BLURB_SIZE = 14
PLAY_W, PLAY_H = 240, 54
CARD_PLAY_GAP = 34
PAGE_MAX_W = 1160           # the card row keeps a 60 px margin on each side


def cards_top():
    """Top of the difficulty cards: the cards and Play centred in the page body."""
    block = CARD_H + CARD_PLAY_GAP + PLAY_H
    return BODY_TOP + max(0, (BODY_BOTTOM - BODY_TOP - block) // 2)


def play_top():
    """Top of the Play button, CARD_PLAY_GAP under the cards."""
    return cards_top() + CARD_H + CARD_PLAY_GAP


def card_rects(count):
    """[(index, rect)] of the difficulty cards, centred, in base px.

    Two cards keep their full size; with more they narrow so the row stays
    on the screen.
    """
    if count <= 0:
        return []
    card_w = min(CARD_W, max(1, (PAGE_MAX_W - (count - 1) * CARD_GAP) // count))
    total = count * card_w + (count - 1) * CARD_GAP
    left = (config.BASE_W - total) // 2
    return [(k, pygame.Rect(px(left + k * (card_w + CARD_GAP)), px(cards_top()),
                            px(card_w), px(CARD_H)))
            for k in range(count)]


class RandomDriftScene(Scene):
    music = "menu"

    def __init__(self, manager):
        super().__init__(manager)
        self.background = render.make_space_background((config.WINDOW_W, config.WINDOW_H), seed=5,
                                                       star_count=260)
        self.level_ids = list(dynamic_ids())
        self.cards = card_rects(len(self.level_ids))
        self.selected = 0
        self.hover = None
        self.play_button = Button(
            (config.WINDOW_W // 2 - px(PLAY_W) // 2, px(play_top()), px(PLAY_W), px(PLAY_H)),
            "Play", style="primary", font_size=20)
        self.play_button.enabled = bool(self.level_ids)
        self.back_button = Button((px(40), config.WINDOW_H - px(86), px(180), px(46)), "Back",
                                  style="plain", font_size=17)

    def _start(self, index):
        """Fly a fresh map of the difficulty at ``index`` (a new seed each time)."""
        if not 0 <= index < len(self.level_ids):
            return
        self.audio.play("click")
        from .levels import start_level
        start_level(self.manager, self.level_ids[index])

    def _back(self):
        self.audio.play("click")
        from .levels import LevelSelectScene
        self.manager.switch(LevelSelectScene(self.manager))

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self._back()
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._start(self.selected)
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                if self.level_ids:
                    step = -1 if event.key == pygame.K_LEFT else 1
                    self.selected = (self.selected + step) % len(self.level_ids)
            return
        if event.type == pygame.MOUSEMOTION:
            self.hover = next((k for k, rect in self.cards if rect.collidepoint(event.pos)), None)
            if self.hover is not None:
                self.selected = self.hover
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for k, rect in self.cards:
                if rect.collidepoint(event.pos):
                    self.selected = k
                    return
        if self.play_button.handle_event(event) == "click":
            self._start(self.selected)
            return
        if self.back_button.handle_event(event) == "click":
            self._back()

    def draw(self, surface):
        surface.blit(self.background, (0, 0))
        balance = draw_coins(surface, int(self.session.money), (px(12), px(12)), 16, config.TEXT,
                             icon=COIN_BALANCE)
        draw_level_row(surface, self.session.xp_total, (px(12), balance.bottom + px(8)))
        cx = config.WINDOW_W // 2
        draw_text(surface, "Random Drift", (cx, px(TITLE_Y)), 40, config.TEXT, kind="bold",
                  anchor="center")
        draw_text(surface, "Choose a difficulty", (cx, px(SUBTITLE_Y)), 16, config.TEXT_DIM,
                  anchor="center")
        for k, rect in self.cards:
            self._draw_card(surface, k, rect)
        self.play_button.draw(surface)
        self.back_button.draw(surface)

    def _draw_card(self, surface, index, rect):
        """One difficulty card: its name, what its maps are like, maps cleared."""
        preset = get_preset(self.level_ids[index])
        hover = self.hover == index
        selected = self.selected == index
        pygame.draw.rect(surface, config.EDITOR_LINE_HL if hover else config.PANEL_BG, rect,
                         border_radius=px(6))
        edge = config.ACCENT if (hover or selected) else config.EDITOR_BORDER
        pygame.draw.rect(surface, edge, rect, max(2, px(2)) if (hover or selected) else max(1, px(1)),
                         border_radius=px(6))
        draw_text(surface, fit_text(preset.name, rect.w - 2 * px(CARD_PAD), CARD_TITLE_SIZE, kind="bold"),
                  (rect.x + px(CARD_PAD), rect.y + px(18)), CARD_TITLE_SIZE, config.TEXT, kind="bold")
        y = rect.y + px(58)
        for line in wrap_text(preset.card_blurb, CARD_BLURB_SIZE, rect.w - 2 * px(CARD_PAD))[:2]:
            draw_text(surface, line, (rect.x + px(CARD_PAD), y), CARD_BLURB_SIZE, config.ACCENT)
            y += px(19)
        maps = int(self.session.random_maps_cleared.get(self.level_ids[index], 0))
        status_y = rect.bottom - px(26)
        if maps > 0:
            check = icon_surface("check", px(16), config.SUCCESS)
            surface.blit(check, check.get_rect(midleft=(rect.x + px(CARD_PAD), status_y)))
            draw_text(surface, f"Maps cleared {maps}", (rect.x + px(CARD_PAD + 22), status_y), 14,
                      config.SUCCESS, anchor="midleft")
        else:
            draw_text(surface, "Not cleared yet", (rect.x + px(CARD_PAD), status_y), 14,
                      config.TEXT_DIM, anchor="midleft")
        play = icon_surface("play", px(22), config.ACCENT if (hover or selected) else config.TEXT_DIM)
        surface.blit(play, play.get_rect(center=(rect.right - px(30), rect.centery)))

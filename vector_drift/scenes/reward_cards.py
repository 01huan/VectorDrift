"""The level select's reward cards: the daily check-in and the chests.

Each card dims the screen and shows one card in the middle, styled like the
other dialogs (hint_popup, daily_answer_popup). handle_event only reports
what the player asked for; the LevelSelectScene draws, pays and saves.
No wheel, scrolling list or odds: a press shows the result straight away.
"""

import math

import pygame

from .. import config
from ..config import px
from ..i18n import t, translate, verbatim
from ..image_assets import CHECKIN_ICON, CHEST_ICON, CHEST_SHARD_ICON, COIN_TRADE, XP_ICON
from ..reward_icons import reward_icon
from ..rewards import total_of
from ..ui import Button, draw_text, fit_text

SHADE = (5, 8, 18, 200)
CHECKIN_W, CHECKIN_H = 440, 330
CLOSE_SIZE = 30                     # the ✕ in the top-right corner
POP_S = 0.18                        # a reward's icon grows to full size in this long
POP_FROM = 0.6                      # ... starting from this much of it


def pop_scale(t):
    """How big a just-shown reward icon is ``t`` s in: POP_FROM up to 1 (ease-out)."""
    x = max(0.0, min(1.0, t / POP_S)) if POP_S > 0 else 1.0
    return POP_FROM + (1 - POP_FROM) * (1 - (1 - x) ** 3)


def _ability_name(ability_id):
    from ..abilities import ABILITIES
    ability = ABILITIES.get(ability_id)
    return translate(ability.name) if ability is not None else ability_id


def reward_rows(total, merged=True):
    """One (icon, text) row per thing in ``total`` (a rewards.RewardTotal).

    ``icon`` is an image slot key, or ("ability", id). Abilities are one row
    per kind: "Blink ×2" (``merged``), or "+1 Blink" on the check-in card.
    """
    rows = []
    if total.coins:
        rows.append((COIN_TRADE, t("+{coins} coins", coins=total.coins)))
    if total.shards:
        rows.append((CHEST_SHARD_ICON, t("+{count} Chest Shards", count=total.shards)))
    if total.xp:
        rows.append((XP_ICON, t("+{amount} XP", amount=total.xp)))
    for ability_id, count in total.abilities:
        name = _ability_name(ability_id)
        text = (t("{ability} ×{count}", ability=name, count=count) if merged
                else t("+{count} {ability}", count=count, ability=name))
        rows.append((("ability", ability_id), text))
    return rows


def row_icon(icon, side):
    """The picture of a reward_rows icon at ``side`` px."""
    if isinstance(icon, tuple):
        from ..ability_icons import ability_icon
        return ability_icon(icon[1], side)
    from ..ui_fonts import _icon
    return _icon(icon, side)


def draw_shade(surface):
    shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    shade.fill(SHADE)
    surface.blit(shade, (0, 0))


def draw_card_box(surface, card, edge=config.ACCENT):
    pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(6))
    pygame.draw.rect(surface, edge, card, width=max(1, px(1)), border_radius=px(6))


def draw_close_mark(surface, rect, hover):
    """A ✕ drawn from two strokes (fonts differ in how they draw the glyph)."""
    color = config.TEXT if hover else config.TEXT_DIM
    inset = rect.w * 0.3
    width = max(2, px(2))
    pygame.draw.line(surface, color, (rect.x + inset, rect.y + inset),
                     (rect.right - inset, rect.bottom - inset), width)
    pygame.draw.line(surface, color, (rect.right - inset, rect.y + inset),
                     (rect.x + inset, rect.bottom - inset), width)


class CheckinCard:
    """Daily Check-in: the day and a big Check in button; ✕ or Esc closes it unclaimed."""

    TITLE = "Daily Check-in"

    def __init__(self, day):
        self.day = day
        self.mode = "ask"
        self.card = pygame.Rect(0, 0, px(CHECKIN_W), px(CHECKIN_H))
        self.card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        self.close_rect = pygame.Rect(0, 0, px(CLOSE_SIZE), px(CLOSE_SIZE))
        self.close_rect.topright = (self.card.right - px(10), self.card.y + px(10))
        self.close_hover = False
        self.check_button = Button((0, 0, px(240), px(60)), "Check in", style="primary",
                                   font_size=22)
        self.check_button.rect.midbottom = (self.card.centerx, self.card.bottom - px(36))
        self.claim_button = Button((0, 0, px(180), px(48)), "Claim", style="primary", font_size=19)
        self.claim_button.rect.midbottom = (self.card.centerx, self.card.bottom - px(36))
        self.result = None              # checkin.CheckIn once drawn
        self.t = 0.0                    # seconds since the reward showed

    def show_reward(self, result):
        """Step two: the reward just drawn, and Claim."""
        self.mode, self.result, self.t = "reward", result, 0.0

    def reward_row(self):
        """(icon, text) of the reward drawn."""
        return reward_rows(total_of([self.result.reward]), merged=False)[0]

    def handle_event(self, event):
        """"check_in", "close" or None."""
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                return "close"
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return "check_in" if self.mode == "ask" else "close"
            return None
        if event.type == pygame.MOUSEMOTION:
            self.close_hover = self.close_rect.collidepoint(event.pos)
        if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                and self.close_rect.collidepoint(event.pos)):
            return "close"
        if self.mode == "ask" and self.check_button.handle_event(event) == "click":
            return "check_in"
        if self.mode == "reward" and self.claim_button.handle_event(event) == "click":
            return "close"
        return None

    def update(self, dt):
        self.t += dt

    def draw(self, surface):
        draw_shade(surface)
        card = self.card
        draw_card_box(surface, card)
        draw_close_mark(surface, self.close_rect, self.close_hover)
        icon = reward_icon(CHECKIN_ICON, px(30))
        title = draw_text(surface, self.TITLE, (card.centerx + px(20), card.y + px(40)), 26,
                          config.TEXT, kind="bold", anchor="center")
        surface.blit(icon, icon.get_rect(midright=(title.x - px(10), title.centery)))
        from ..i18n import verbatim
        draw_text(surface, verbatim(self.day.isoformat()), (card.centerx, card.y + px(76)), 16,
                  config.TEXT_DIM, anchor="center")
        if self.mode == "ask":
            big = reward_icon(CHECKIN_ICON, px(96))
            surface.blit(big, big.get_rect(center=(card.centerx, card.y + px(160))))
            self.check_button.draw(surface)
            return
        icon, text = self.reward_row()
        side = max(1, round(px(96) * pop_scale(self.t)))
        picture = row_icon(icon, side)
        surface.blit(picture, picture.get_rect(center=(card.centerx, card.y + px(146))))
        text = fit_text(verbatim(text), card.w - px(40), 26, kind="bold")
        draw_text(surface, text, (card.centerx, card.y + px(214)), 26, config.TEXT, kind="bold",
                  anchor="center")
        self.claim_button.draw(surface)


CHEST_SIZE = 200                    # the chest in the middle of the screen (logical px)
BOB_PX = 7                          # it floats up and down this far ...
BOB_S = 1.6                         # ... once every this many seconds
TAP_TEXT = "Tap to open!"
BLINK_S = 1.0                       # "Tap to open!" fades out and back once a second


class ChestCard:
    """A waiting chest: it floats over the dimmed level select until it is opened.

    It cannot be closed: no ✕, and Esc does nothing. A click on the chest
    (or Enter) opens it.
    """

    def __init__(self, count):
        self.count = count              # chests waiting, this one included
        self.mode = "closed"
        self.t = 0.0

    def chest_rect(self):
        """The chest's click area (it does not move with the float)."""
        rect = pygame.Rect(0, 0, px(CHEST_SIZE), px(CHEST_SIZE))
        rect.center = (config.WINDOW_W // 2, config.WINDOW_H // 2 - px(30))
        return rect

    def bob(self):
        """How far the chest floats above its rest place now (px)."""
        return round(px(BOB_PX) * math.sin(2 * math.pi * self.t / BOB_S))

    def tap_alpha(self):
        """"Tap to open!"'s opacity now: a slow blink, never quite gone."""
        return round(80 + 175 * (0.5 + 0.5 * math.cos(2 * math.pi * self.t / BLINK_S)))

    def handle_event(self, event):
        """"open" or None (Esc is ignored: the chest must be opened)."""
        if self.mode != "closed":
            return None
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER,
                                                          pygame.K_SPACE):
            return "open"
        if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                and self.chest_rect().collidepoint(event.pos)):
            return "open"
        return None

    def update(self, dt):
        self.t += dt

    def draw(self, surface):
        draw_shade(surface)
        rest = self.chest_rect()
        chest = reward_icon(CHEST_ICON, rest.w)
        surface.blit(chest, chest.get_rect(center=(rest.centerx, rest.centery - self.bob())))
        label = pygame.Surface((config.WINDOW_W, px(40)), pygame.SRCALPHA)
        draw_text(label, TAP_TEXT, (label.get_width() // 2, label.get_height() // 2), 24,
                  config.WARNING, kind="bold", anchor="center")
        label.set_alpha(self.tap_alpha())
        surface.blit(label, (0, rest.bottom + px(24)))

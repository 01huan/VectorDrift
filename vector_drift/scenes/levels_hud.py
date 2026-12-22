"""The level select's top-left corner: coins and chest shards, the player level, Check-in.

Three rows from the top left:

1. the coin balance, then the chest shard counter ("N / SHARDS_PER_CHEST")
   right after it, so a longer balance pushes the counter along instead of
   running into it;
2. the player level and its XP bar (xp_ui.draw_level_row);
3. the Check-in button.
"""

import pygame

from .. import config
from ..config import px
from ..i18n import t, verbatim
from ..image_assets import CHECKIN_ICON, CHEST_SHARD_ICON
from ..ui import draw_icon_row, draw_text, get_font

SHARD_GAP = 18          # from the end of the coin balance to the shard counter (logical px)
FONT_SIZE = 16


def shard_text(shards):
    return verbatim(f"{int(shards)} / {config.SHARDS_PER_CHEST}")


def draw_shard_counter(surface, shards, balance_rect):
    """The shard icon and "N / SHARDS_PER_CHEST" on the balance's row, just right of it.

    Returns its rect.
    """
    pos = (balance_rect.right + px(SHARD_GAP), balance_rect.centery)
    return draw_icon_row(surface, [CHEST_SHARD_ICON, (shard_text(shards), config.TEXT)], pos,
                         FONT_SIZE, anchor="midleft")


TIP_SIZE = 14
TIP_PAD = 10
TIP_LINE = 20


def shard_tooltip_lines():
    """What the shard counter's tooltip says: a chest per full set, and where shards come from."""
    return [
        t("Every {count} Chest Shards make a chest.", count=config.SHARDS_PER_CHEST),
        t("Daily check-in: sometimes {a}, {b} or {c} shards",
          **dict(zip("abc", sorted(amount for kind, amount, _w in config.CHECKIN_REWARDS
                                   if kind == "shards")))),
        t("Daily challenge: {count} shards for each day's first clear",
          count=config.SHARDS_DAILY_FIRST_CLEAR),
        t("Level up: {count} shards per level", count=config.SHARDS_PER_LEVEL_UP),
    ]


def tooltip_rect(lines, anchor):
    """Where a tooltip of ``lines`` goes: under ``anchor``, kept on the screen."""
    font = get_font(TIP_SIZE)
    width = max(font.size(line)[0] for line in lines) + 2 * px(TIP_PAD)
    height = len(lines) * px(TIP_LINE) + 2 * px(TIP_PAD) - (px(TIP_LINE) - font.get_height())
    rect = pygame.Rect(anchor.x, anchor.bottom + px(8), width, height)
    rect.right = min(rect.right, config.WINDOW_W - px(8))
    rect.left = max(rect.left, px(8))
    return rect


def draw_tooltip(surface, lines, anchor):
    """A small dark box with ``lines`` under ``anchor``; returns its rect."""
    rect = tooltip_rect(lines, anchor)
    box = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(box, (12, 16, 30, 235), box.get_rect(), border_radius=px(4))
    surface.blit(box, rect)
    pygame.draw.rect(surface, config.PANEL_EDGE, rect, width=max(1, px(1)), border_radius=px(4))
    y = rect.y + px(TIP_PAD)
    for i, line in enumerate(lines):
        draw_text(surface, verbatim(line), (rect.x + px(TIP_PAD), y), TIP_SIZE,
                  config.TEXT if i == 0 else config.TEXT_DIM, kind="bold" if i == 0 else "ui")
        y += px(TIP_LINE)
    return rect


CHECKIN_W, CHECKIN_H = 132, 30      # the Check-in button (logical px)
CHECKIN_GAP = 10                    # from the level row to the button
CHECKIN_LABEL = "Check-in"
CLAIMED_BG = (30, 36, 52)           # today's reward claimed: a darker, quieter button
CLAIMED_TEXT = config.TEXT_FAINT
DOT_R = 5                           # the red "not claimed yet" dot (logical px)
DOT_COLOR = (235, 64, 64)


class CheckinButton:
    """The third row: a calendar icon and "Check-in".

    ``claimed`` (today's reward taken) dims it; the level select asks
    checkin.checked_in every frame, so it lights up again after midnight.
    """

    def __init__(self, top_left=(0, 0)):
        self.rect = pygame.Rect(top_left, (px(CHECKIN_W), px(CHECKIN_H)))
        self.hover = False
        self.claimed = False

    def place(self, top_left):
        self.rect.topleft = top_left

    def handle_event(self, event):
        """"click" when clicked, else None."""
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.rect.collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                return "click"
        return None

    def colors(self):
        """(background, text) for the current state."""
        if self.claimed:
            return CLAIMED_BG, CLAIMED_TEXT
        bg = config.BUTTON_PLAIN_HOVER if self.hover else config.BUTTON_PLAIN
        return bg, (255, 255, 255)

    def draw(self, surface):
        bg, text = self.colors()
        pygame.draw.rect(surface, bg, self.rect, border_radius=px(3))
        if self.claimed:
            pygame.draw.rect(surface, config.PANEL_EDGE, self.rect, width=max(1, px(1)),
                             border_radius=px(3))
        icon_row = draw_icon_row(surface, [CHECKIN_ICON, (CHECKIN_LABEL, text)], self.rect.center,
                                 15, anchor="center")
        dot = self.dot_center()
        if dot is not None:
            pygame.draw.circle(surface, config.BG, dot, px(DOT_R) + max(1, px(2)))
            pygame.draw.circle(surface, DOT_COLOR, dot, px(DOT_R))
        return icon_row

    def dot_center(self):
        """The red dot on the top-right corner while today is not claimed, else None."""
        if self.claimed:
            return None
        return (self.rect.right - px(2), self.rect.top + px(2))


def checkin_button_top(level_row_rect):
    """Where the Check-in button starts: under the level row, at the left margin."""
    return (px(12), level_row_rect.bottom + px(CHECKIN_GAP))


def first_checkin_button_top():
    """checkin_button_top before anything is drawn: the balance row, then the level row."""
    from .xp_ui import level_row_height

    row = get_font(FONT_SIZE, "bold").get_height()
    return (px(12), px(12) + row + px(8) + level_row_height() + px(CHECKIN_GAP))


CLAIMED_NOTICE = "Today's reward claimed"
NOTICE_S = 1.6                      # the notice stays this long ...
NOTICE_FADE_S = 0.3                 # ... the last part of it fading out


class ClaimedNotice:
    """A short note beside the Check-in button: today's reward is already claimed."""

    def __init__(self):
        self.left = 0.0             # seconds still to show

    def show(self):
        self.left = NOTICE_S

    @property
    def visible(self):
        return self.left > 0

    def update(self, dt):
        self.left = max(0.0, self.left - dt)

    def rect(self, button_rect):
        font = get_font(13, "bold")
        from ..i18n import translate
        w = font.size(translate(CLAIMED_NOTICE))[0] + 2 * px(10)
        rect = pygame.Rect(0, 0, w, button_rect.h)
        rect.midleft = (button_rect.right + px(8), button_rect.centery)
        return rect

    def draw(self, surface, button_rect):
        """Drawn while visible; returns its rect, else None."""
        if not self.visible:
            return None
        rect = self.rect(button_rect)
        alpha = round(255 * min(1.0, self.left / NOTICE_FADE_S))
        box = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(box, (12, 16, 30, 230), box.get_rect(), border_radius=px(4))
        pygame.draw.rect(box, config.PANEL_EDGE, box.get_rect(), width=max(1, px(1)),
                         border_radius=px(4))
        draw_text(box, CLAIMED_NOTICE, (rect.w // 2, rect.h // 2), 13, config.TEXT, kind="bold",
                  anchor="center")
        box.set_alpha(alpha)
        surface.blit(box, rect)
        return rect


COUNT_S = 0.5                       # a number counts up to its new value in this long


class CountUp:
    """A shown number that runs up to its new value (ease-out) instead of jumping.

    A smaller new value (shards spent on a chest) is shown at once.
    """

    def __init__(self, value):
        self.start = self.target = int(value)
        self.t = COUNT_S

    def set(self, target):
        target = int(target)
        if target == self.target:
            return
        now = self.value()
        self.start, self.target, self.t = now, target, 0.0
        if target < now:
            self.start, self.t = target, COUNT_S

    def update(self, dt):
        self.t = min(COUNT_S, self.t + dt)

    def value(self):
        x = self.t / COUNT_S if COUNT_S > 0 else 1.0
        eased = 1 - (1 - x) ** 3
        return round(self.start + (self.target - self.start) * eased)


class HudNumbers:
    """What the top-left corner shows: coins and shards counting up, the XP bar growing.

    The shown values follow the session. While ``held`` (a reward card is up)
    they stay where they were, so the change plays once the card is closed.
    """

    def __init__(self, session):
        self.coins = CountUp(int(session.money))
        self.shards = CountUp(int(session.chest_shards or 0))
        xp_total = int(session.xp_total or 0)
        self.xp_from = self.xp_to = xp_total
        self.xp_t = 0.0
        self.held = False

    def hold(self):
        self.held = True

    def release(self):
        self.held = False

    def update(self, dt, session):
        if not self.held:
            self.coins.set(int(session.money))
            self.shards.set(int(session.chest_shards or 0))
            xp_total = int(session.xp_total or 0)
            if xp_total != self.xp_to:
                self.xp_from, self.xp_to, self.xp_t = self.shown_xp_total(), xp_total, 0.0
        self.coins.update(dt)
        self.shards.update(dt)
        self.xp_t += dt

    def shown_xp_total(self):
        """The XP the bar shows now (the end it grows to once it is done)."""
        from .xp_ui import XP_BAR_S
        return self.xp_to if self.xp_t >= XP_BAR_S or self.xp_from == self.xp_to else self.xp_from

    def xp_state(self):
        """(level, fraction filled) of the level row's bar right now."""
        from .xp_ui import xp_bar_state
        return xp_bar_state(self.xp_from, self.xp_to, self.xp_t)

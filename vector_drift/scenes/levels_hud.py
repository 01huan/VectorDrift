"""The level select's top-left corner: coins and chest shards, the player level, Check-in.

Three rows from the top left:

1. the coin balance, then the chest shard counter ("7 / 10") right after it,
   so a longer balance pushes the counter along instead of running into it;
2. the player level and its XP bar (xp_ui.draw_level_row);
3. the Check-in button.
"""

import pygame

from .. import config
from ..config import px
from ..i18n import t, verbatim
from ..image_assets import CHEST_SHARD_ICON
from ..ui import draw_icon_row, draw_text, get_font

SHARD_GAP = 18          # from the end of the coin balance to the shard counter (logical px)
FONT_SIZE = 16


def shard_text(shards):
    return verbatim(f"{int(shards)} / {config.SHARDS_PER_CHEST}")


def draw_shard_counter(surface, shards, balance_rect):
    """The shard icon and "N / 10" on the balance's row, just right of it. Returns its rect."""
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

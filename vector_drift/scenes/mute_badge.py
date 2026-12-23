"""The small "Muted (Ctrl+M)" tab shown on every screen while Ctrl+M silences the game."""

import pygame

from .. import config
from ..config import px
from ..i18n import translate
from ..ui import draw_text, get_font

HEIGHT, PAD, ICON = 18, 8, 11           # logical px
BG = (20, 26, 44)


def badge_rect():
    """Hanging from the middle of the top edge: every screen's own buttons start below it."""
    text_w = get_font(11, "bold").size(translate("Muted (Ctrl+M)"))[0]
    rect = pygame.Rect(0, 0, 2 * px(PAD) + px(ICON) + px(5) + text_w, px(HEIGHT))
    rect.midtop = (config.WINDOW_W // 2, 0)
    return rect


def draw_mute_badge(surface):
    rect = badge_rect()
    corner = px(5)
    for color, width in ((BG, 0), (config.WARNING, max(1, px(1)))):
        pygame.draw.rect(surface, color, rect, width=width, border_top_left_radius=0, border_top_right_radius=0,
                         border_bottom_left_radius=corner, border_bottom_right_radius=corner)
    # A speaker with a line through it.
    side = px(ICON)
    x, y = rect.x + px(PAD), rect.centery - side // 2
    points = [(0, .32), (.28, .32), (.62, .02), (.62, .98), (.28, .68), (0, .68)]
    pygame.draw.polygon(surface, config.WARNING, [(x + round(a * side), y + round(b * side)) for a, b in points])
    pygame.draw.line(surface, BG, (x - 1, y + side), (x + side - 1, y), max(3, px(3)))
    pygame.draw.line(surface, config.WARNING, (x, y + side), (x + side, y), max(1, px(1)))
    draw_text(surface, "Muted (Ctrl+M)", (x + side + px(5), rect.centery), 11, config.TEXT, kind="bold",
              anchor="midleft")

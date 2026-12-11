"""Community level cards: the thumbnail preview, the star row and the card.

Drawn by the Community Levels tab and by the LAN Match map picker, so
both show a level the same way.  ``community_browser`` re-exports them.
"""

from __future__ import annotations

import pygame

from .. import config
from ..community_core import round_half_up
from ..config import px
from ..ui import draw_text, fit_text
from .level_preview import draw_level_preview as _draw_level_preview

# Thumbnail placement inside a card (logical pixels); 4:3 like the map.
_THUMB_W = 120
_THUMB_H = 90
_THUMB_Y = 44


def level_thumb_rect(rect: pygame.Rect) -> pygame.Rect:
    """The 4:3 map thumbnail inside a level card."""
    return pygame.Rect(rect.x + (rect.w - px(_THUMB_W)) // 2, rect.y + px(_THUMB_Y),
                       px(_THUMB_W), px(_THUMB_H))


def draw_level_preview(surface, spec, preview: pygame.Rect) -> None:
    """Draw one level's map thumbnail inside ``preview``.

    Shared by the Community page, the LAN Match map picker and the level
    editor menu, so the same level gets exactly the same picture everywhere;
    the drawing itself lives in ``level_preview``.  ``spec`` None leaves the
    empty thumbnail frame (nothing to draw yet).
    """
    _draw_level_preview(surface, spec, preview)


def level_star_rects(rect: pygame.Rect) -> list:
    """The five rating stars in the bottom-right corner of a level card."""
    size, pitch = px(12), px(15)
    total = pitch * 4 + size
    x = rect.right - px(10) - total
    y = rect.bottom - px(20)
    return [pygame.Rect(x + index * pitch, y, size, px(16)) for index in range(5)]


def draw_level_card(surface, rect, info, spec, *, owner=False, stars=None,
                    show_engagement=True, show_layout=True):
    """One level card's contents (everything but the action buttons).

    Shared by the Community Levels page and the LAN Match map picker: a
    community level looks exactly the same in both.  ``owner`` reserves room
    for the owner buttons, ``stars`` draws the five rating stars when given,
    ``show_engagement`` adds the per-player counters (plays, hearts, ratings)
    that only a community row carries, and ``show_layout`` the layout line
    (off while the map itself is not built yet).
    """
    from ..i18n import t, verbatim_or
    from ..ui_fonts import get_font
    from ..ui_icons import icon_surface

    pygame.draw.rect(surface, config.PANEL_BG, rect, border_radius=px(6))
    pygame.draw.rect(surface, config.PANEL_EDGE, rect, width=max(1, px(1)), border_radius=px(6))
    draw_level_preview(surface, spec, level_thumb_rect(rect))

    name_w = rect.w - px(160) if owner else rect.w - px(100)
    name = fit_text(verbatim_or(info.name, "Community"), max(60, name_w), 14, kind="bold")
    draw_text(surface, name, (rect.x + px(10), rect.y + px(7)), 14, config.TEXT, kind="bold")
    uploader = fit_text(verbatim_or(info.uploader, "—"), rect.w - px(100), 11)
    draw_text(surface, uploader, (rect.x + px(10), rect.y + px(26)), 11, config.TEXT_DIM)
    created = (info.created_at or "")[:10]
    if created:
        draw_text(surface, created, (rect.right - px(10), rect.y + px(27)), 11,
                  config.TEXT_FAINT, anchor="topright")

    layout = t("{time}s · {obstacles} obstacles · {pickups} pickups",
               time=f"{info.time_limit:g}", obstacles=info.obstacle_count,
               pickups=info.pickup_count)
    if not show_engagement:
        if show_layout:
            draw_text(surface, fit_text(layout, rect.w - px(20), 10),
                      (rect.x + px(10), rect.y + px(136)), 10, config.TEXT_DIM)
        return

    # Line A: the layout facts on the left, the engagement summary right.
    # The summary is measured first so the facts use exactly the space
    # that is left: a fixed guess let the facts run under it.
    rating_count = info.rating_count
    avg = info.average_rating
    if rating_count:
        rating_text = f"{avg:.1f} ({rating_count})"
        summary_color = (255, 205, 80)
    else:
        rating_text = "—"
        summary_color = config.TEXT_FAINT
    fav_text = str(info.favorite_count)
    star_icon = icon_surface("star", px(10), summary_color)
    heart_icon = icon_surface("heart", px(10),
                              (224, 90, 126) if info.favorite_count else config.TEXT_FAINT)
    font10 = get_font(10)
    rating_w = font10.size(rating_text)[0]
    fav_w = font10.size(fav_text)[0]
    total_w = rating_w + fav_w + px(10) * 2 + px(8) + px(8)
    cursor_x = rect.right - px(10) - total_w
    if show_layout:
        layout_w = max(px(60), cursor_x - (rect.x + px(10)) - px(6))
        draw_text(surface, fit_text(layout, layout_w, 10),
                  (rect.x + px(10), rect.y + px(136)), 10, config.TEXT_DIM)
    surface.blit(star_icon, star_icon.get_rect(midleft=(cursor_x, rect.y + px(136) + px(5))))
    draw_text(surface, rating_text, (cursor_x + px(12), rect.y + px(136)), 10,
              summary_color)
    heart_x = cursor_x + px(12) + rating_w + px(8)
    surface.blit(heart_icon, heart_icon.get_rect(midleft=(heart_x, rect.y + px(136) + px(5))))
    draw_text(surface, fav_text, (heart_x + px(12), rect.y + px(136)), 10,
              config.TEXT_FAINT if not info.favorite_count else config.TEXT_DIM)

    # Line B: the counters across the card; the rating stars sit in the
    # extra strip below, so the counters never run under them.
    stats = t("plays {plays} · clears {clears} · players {players}",
              plays=info.play_count, clears=info.clear_count,
              players=info.clear_player_count)
    draw_text(surface, fit_text(stats, rect.w - px(20), 10),
              (rect.x + px(10), rect.y + px(150)), 10, config.TEXT_DIM)
    if stars:
        filled = round_half_up(avg) if rating_count else 0
        for index, star in enumerate(stars):
            color = (255, 205, 80) if index < filled else (70, 80, 110)
            icon = icon_surface("star", star.w, color)
            surface.blit(icon, icon.get_rect(center=star.center))

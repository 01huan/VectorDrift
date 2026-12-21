"""Code-drawn icons for the daily check-in and the chests.

chest, chest_shard, checkin (a calendar page) and xp (a star), drawn bright
with a thick dark outline like the coin picture. They stand in until a
picture is dropped into the matching image slot (see image_assets: ui/chest.png,
ui/chest_shard.png, ui/checkin.png, ui/xp.png).

Each icon is drawn SS times larger and smoothed down, then cached per size.
"""

import math

import pygame

SS = 4                                  # supersampling factor
OUTLINE = (52, 30, 22)                  # the dark outline every icon shares
NAMES = ("chest", "chest_shard", "checkin", "xp")

_cache = {}


def _outlined_polygon(surface, fill, points, width):
    pygame.draw.polygon(surface, fill, points)
    pygame.draw.polygon(surface, OUTLINE, points, width)
    for point in points:                # round joints
        pygame.draw.circle(surface, OUTLINE, point, width / 2)


def _outlined_rect(surface, fill, rect, width, radius):
    pygame.draw.rect(surface, fill, rect, border_radius=radius)
    pygame.draw.rect(surface, OUTLINE, rect, width, border_radius=radius)


def _chest(surface, s, w):
    """A wooden chest: a rounded lid, a body, gold bands and a lock."""
    wood, wood_dark, wood_light = (190, 110, 50), (150, 82, 36), (224, 146, 74)
    gold, gold_light = (252, 198, 58), (255, 236, 140)
    body = pygame.Rect(s * 0.10, s * 0.44, s * 0.80, s * 0.44)
    lid = pygame.Rect(s * 0.10, s * 0.16, s * 0.80, s * 0.32)
    _outlined_rect(surface, wood, body, w, round(s * 0.05))
    pygame.draw.rect(surface, wood_dark, (body.x + w, body.bottom - w - s * 0.08,
                                          body.w - 2 * w, s * 0.08))
    _outlined_rect(surface, wood_light, lid, w, round(s * 0.14))
    pygame.draw.line(surface, wood, (lid.x + s * 0.08, lid.y + s * 0.11),
                     (lid.right - s * 0.08, lid.y + s * 0.11), max(1, round(s * 0.03)))
    for x in (s * 0.20, s * 0.69):      # gold bands over lid and body
        band = pygame.Rect(x, s * 0.17, s * 0.11, s * 0.70)
        _outlined_rect(surface, gold, band, max(1, w // 2), 0)
        pygame.draw.line(surface, gold_light, (band.x + s * 0.035, band.y + w),
                         (band.x + s * 0.035, band.bottom - w), max(1, round(s * 0.02)))
    lock = pygame.Rect(0, 0, s * 0.26, s * 0.28)
    lock.center = (s * 0.5, s * 0.48)
    _outlined_rect(surface, gold, lock, max(1, w * 2 // 3), round(s * 0.05))
    pygame.draw.circle(surface, gold_light, (lock.x + s * 0.07, lock.y + s * 0.07), s * 0.03)
    pygame.draw.circle(surface, OUTLINE, (lock.centerx, lock.centery - s * 0.01), s * 0.035)
    pygame.draw.rect(surface, OUTLINE, (lock.centerx - s * 0.015, lock.centery, s * 0.03, s * 0.07))


def _chest_shard(surface, s, w):
    """A cut crystal: a pointed gem with lit and shaded facets."""
    top, right, bottom, left = (s * 0.52, s * 0.08), (s * 0.84, s * 0.42), (s * 0.46, s * 0.92), (s * 0.16, s * 0.46)
    mid = (s * 0.50, s * 0.48)
    pygame.draw.polygon(surface, (120, 200, 255), [top, right, mid])
    pygame.draw.polygon(surface, (70, 140, 235), [right, bottom, mid])
    pygame.draw.polygon(surface, (160, 110, 240), [bottom, left, mid])
    pygame.draw.polygon(surface, (190, 235, 255), [left, top, mid])
    for a, b in ((top, mid), (mid, bottom), (left, mid), (mid, right)):
        pygame.draw.line(surface, (40, 60, 120), a, b, max(1, w // 3))
    points = [top, right, bottom, left]
    pygame.draw.polygon(surface, OUTLINE, points, w)
    for point in points:
        pygame.draw.circle(surface, OUTLINE, point, w / 2)
    pygame.draw.circle(surface, (255, 255, 255), (s * 0.40, s * 0.32), s * 0.04)


def _checkin(surface, s, w):
    """A calendar page: a red header with rings and a green check mark."""
    page = pygame.Rect(s * 0.12, s * 0.16, s * 0.76, s * 0.72)
    _outlined_rect(surface, (250, 248, 240), page, w, round(s * 0.08))
    header = pygame.Rect(page.x, page.y, page.w, s * 0.20)
    pygame.draw.rect(surface, (232, 78, 70), header, border_top_left_radius=round(s * 0.08),
                     border_top_right_radius=round(s * 0.08))
    pygame.draw.rect(surface, OUTLINE, header, w, border_top_left_radius=round(s * 0.08),
                     border_top_right_radius=round(s * 0.08))
    for x in (s * 0.32, s * 0.68):      # binder rings
        ring = pygame.Rect(0, 0, s * 0.08, s * 0.18)
        ring.midbottom = (x, page.y + s * 0.08)
        _outlined_rect(surface, (200, 205, 215), ring, max(1, w // 2), round(s * 0.04))
    check = [(s * 0.30, s * 0.58), (s * 0.45, s * 0.72), (s * 0.72, s * 0.44)]
    pygame.draw.lines(surface, OUTLINE, False, check, round(w * 2.2))
    for point in check:
        pygame.draw.circle(surface, OUTLINE, point, w * 1.1)
    pygame.draw.lines(surface, (70, 200, 100), False, check, round(w * 1.1))
    for point in check:
        pygame.draw.circle(surface, (70, 200, 100), point, w * 0.55)


def _star_points(cx, cy, outer, inner):
    return [(cx + (outer if i % 2 == 0 else inner) * math.sin(i * math.pi / 5),
             cy - (outer if i % 2 == 0 else inner) * math.cos(i * math.pi / 5)) for i in range(10)]


def _xp(surface, s, w):
    """A bright blue star with a lighter heart: experience."""
    c = s / 2
    _outlined_polygon(surface, (80, 170, 255), _star_points(c, c * 1.06, s * 0.44, s * 0.19), w)
    pygame.draw.polygon(surface, (170, 220, 255), _star_points(c, c * 1.06, s * 0.20, s * 0.09))
    pygame.draw.circle(surface, (255, 255, 255), (c - s * 0.07, c - s * 0.02), s * 0.03)


_DRAW = {"chest": _chest, "chest_shard": _chest_shard, "checkin": _checkin, "xp": _xp}


def drawn_icon(name, size):
    """The code-drawn icon ``name`` (one of NAMES) at ``size`` x ``size`` real px, cached."""
    size = max(1, int(size))
    key = (name, size)
    if key not in _cache:
        if name not in _DRAW:
            raise ValueError(name)
        big = pygame.Surface((size * SS, size * SS), pygame.SRCALPHA)
        _DRAW[name](big, size * SS, max(2, round(size * SS * 0.06)))
        _cache[key] = pygame.transform.smoothscale(big, (size, size))
    return _cache[key]


# Image slot (image_assets) -> the drawn icon that stands in for its picture.
SLOT_ICONS = {"ui.chest": "chest", "ui.chest_shard": "chest_shard",
              "ui.checkin": "checkin", "ui.xp": "xp"}


def fallback_icon(key, size):
    """The drawn stand-in for image slot ``key`` at ``size`` px, or None for another slot."""
    name = SLOT_ICONS.get(key)
    return drawn_icon(name, size) if name is not None else None


def reward_icon(key, size):
    """Image slot ``key`` (one of SLOT_ICONS) at ``size`` x ``size`` px.

    The picture when its file is there, else the drawn icon.
    """
    from .image_assets import load_image
    side = max(1, int(size))
    return load_image(key, size_px=(side, side)) or fallback_icon(key, side)

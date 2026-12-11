"""Level thumbnails: the small map picture drawn on level cards.

One renderer for every screen that previews a level (the Community Levels
page, the LAN Match map picker and the level editor menu), so the same level
always looks the same and keeps the map's real proportions:

* the whole level is fitted with one uniform scale and centred in the preview
  rect, both ways (a wide level used to sit on the bottom edge);
* the bounds include every object's own radius, so nothing is cropped and an
  object is always as big relative to the map as it really is;
* a multi-section level is drawn as one continuous route: each section is
  shifted by the camera pans before it, so its start sits exactly where the
  previous section's checkpoint was;
* the drawing is clipped to the preview rect, so a big target or bumper can
  never bleed over the card text.

``spec`` None (a row that is still loading, or invalid data) leaves the empty
frame.
"""

from __future__ import annotations

import math

import pygame

from .. import config
from ..config import px
from ..data_models import section_shift
from ..image_assets import load_image
from .base import map_world_to_screen
from .game_layout import START_MARKER_RADIUS_M

PAD_M = 0.5                  # breathing room around the level, in metres
TARGET_FALLBACK_M = 0.5      # target radius when the data has no usable one

_PICKUP_IMAGES = {
    "shockwave": "pickup.shockwave",
    "extratime": "pickup.extratime",
    "shield": "pickup.shield",
    "life": "pickup.life",
    "money": "pickup.money",
    "unbound": "pickup.unbound",
}


def _point(value):
    """``value`` as a finite ``(x, y)`` pair, or None."""
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError, KeyError, OverflowError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return x, y


def _radius(value, default=0.0):
    """``value`` as a finite, non-negative radius (``default`` otherwise)."""
    try:
        radius = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return radius if math.isfinite(radius) and radius > 0.0 else default


def _tuple_of(value):
    """``value`` as a tuple, or () when it is not iterable."""
    if value is None:
        return ()
    try:
        return tuple(value)
    except (TypeError, ValueError):
        return ()


def _sections(spec):
    """One view per screen: (start, target, target_radius, obstacles, pickups,
    holes, (offset_x, offset_y)).

    A plain level is one view at the origin.  A multi-section level is placed
    in one continuous frame: section k's coordinates are shifted by the pans
    of the sections before it (``section_shift``), so its start lands exactly
    on the previous section's checkpoint.
    """
    sections = getattr(spec, "sections", None)
    try:
        sections = tuple(sections) if sections is not None else ()
    except (TypeError, ValueError):
        sections = ()
    if not sections:
        yield (getattr(spec, "start", None), getattr(spec, "target_center", None),
               getattr(spec, "target_radius", 0.0),
               _tuple_of(getattr(spec, "obstacles", ())),
               _tuple_of(getattr(spec, "pickups", ())),
               _tuple_of(getattr(spec, "holes", ())),
               (0.0, 0.0))
        return
    offset_x = offset_y = 0.0
    for index, section in enumerate(sections):
        yield (getattr(section, "start", None), getattr(section, "target_center", None),
               getattr(section, "target_radius", 0.0),
               _tuple_of(getattr(section, "obstacles", ())),
               _tuple_of(getattr(section, "pickups", ())),
               _tuple_of(getattr(section, "holes", ())), (offset_x, offset_y))
        if index < len(sections) - 1:
            try:
                shift_x, shift_y = section_shift(spec, index)
            except (AttributeError, IndexError, KeyError, TypeError,
                    ValueError, OverflowError):
                break               # unplaceable sections: draw what is known
            offset_x += shift_x
            offset_y += shift_y


def level_points(spec):
    """``(x, y, radius)`` of everything a thumbnail draws, in metres.

    Every object contributes its own extent, not just its centre, so the
    fitted picture never crops a bumper, a pickup, a hole or the target.
    """
    points = []
    for start, target, target_radius, obstacles, pickups, holes, (offset_x, offset_y) in _sections(spec):
        centre = _point(start)
        if centre is not None:
            points.append((centre[0] + offset_x, centre[1] + offset_y, START_MARKER_RADIUS_M))
        centre = _point(target)
        if centre is not None:
            points.append((centre[0] + offset_x, centre[1] + offset_y,
                           _radius(target_radius, TARGET_FALLBACK_M)))
        for obstacle in obstacles:
            centre = _point(getattr(obstacle, "center", None))
            if centre is not None:
                points.append((centre[0] + offset_x, centre[1] + offset_y,
                               _radius(getattr(obstacle, "radius", 0.0))))
        for pickup in pickups:
            centre = _point(getattr(pickup, "center", None))
            if centre is not None:
                points.append((centre[0] + offset_x, centre[1] + offset_y,
                               _radius(getattr(pickup, "radius", 0.0))))
        for hole in holes:
            radius = _radius(getattr(hole, "radius", 0.0))
            for attr in ("black_center", "white_center"):
                centre = _point(getattr(hole, attr, None))
                if centre is not None:
                    points.append((centre[0] + offset_x, centre[1] + offset_y, radius))
    return [point for point in points if all(math.isfinite(value) for value in point)]


def fit_level(points, rect):
    """Fit ``(x, y, radius)`` points into ``rect``.

    Returns ``(minx, miny, scale, off_x, off_y)``: one uniform scale, with the
    leftover room split evenly on both axes, so the level is centred.  No
    points gives an empty, centred fit instead of raising.
    """
    if not points:
        return 0.0, 0.0, 0.0, rect.w / 2.0, rect.h / 2.0
    minx = min(x - radius for x, _y, radius in points) - PAD_M
    maxx = max(x + radius for x, _y, radius in points) + PAD_M
    miny = min(y - radius for _x, y, radius in points) - PAD_M
    maxy = max(y + radius for _x, y, radius in points) + PAD_M
    world_w = maxx - minx
    world_h = maxy - miny
    if not (math.isfinite(world_w) and math.isfinite(world_h)):
        return 0.0, 0.0, 0.0, rect.w / 2.0, rect.h / 2.0   # extreme data: empty fit
    world_w = max(world_w, 1e-6)
    world_h = max(world_h, 1e-6)
    scale = min(rect.w / world_w, rect.h / world_h)
    off_x = (rect.w - world_w * scale) / 2.0
    off_y = (rect.h - world_h * scale) / 2.0
    return minx, miny, scale, off_x, off_y


def _pixels(radius, scale, minimum=1):
    return max(minimum, int(round(radius * scale)))


def _draw_icon(surface, key, center, radius, body, edge):
    """The picture of ``key`` at ``radius``, or a two-tone disc without it."""
    try:
        cx, cy = int(round(center[0])), int(round(center[1]))
    except (TypeError, ValueError, OverflowError):
        return
    img = load_image(key, size_px=(max(1, 2 * radius), max(1, 2 * radius)))
    if img is not None:
        surface.blit(img, img.get_rect(center=(cx, cy)))
        return
    pygame.draw.circle(surface, body, (cx, cy), radius)
    pygame.draw.circle(surface, edge, (cx, cy), radius, 1)


def _draw_objects(surface, spec, at, scale):
    views = list(_sections(spec))
    for _start, _target, _target_radius, obstacles, pickups, holes, (offset_x, offset_y) in views:
        for index, obstacle in enumerate(obstacles):
            centre = _point(getattr(obstacle, "center", None))
            if centre is None:
                continue
            radius = _pixels(_radius(getattr(obstacle, "radius", 0.0)), scale)
            _draw_icon(surface, f"obstacle.rock{(index % 2) + 1:02d}",
                       at(centre[0] + offset_x, centre[1] + offset_y), radius,
                       (130, 130, 150), (180, 180, 200))
        for pickup in pickups:
            centre = _point(getattr(pickup, "center", None))
            if centre is None:
                continue
            radius = _pixels(_radius(getattr(pickup, "radius", 0.0)), scale)
            key = _PICKUP_IMAGES.get(getattr(pickup, "kind", ""), "pickup.shockwave")
            _draw_icon(surface, key, at(centre[0] + offset_x, centre[1] + offset_y),
                       radius, (240, 190, 60), (40, 40, 50))
        for hole in holes:
            radius = _pixels(_radius(getattr(hole, "radius", 0.0)), scale)
            for attr, key, body, edge in (
                    ("black_center", "black_hole.black_hole01", (20, 20, 40), (120, 80, 220)),
                    ("white_center", "white_hole.white_hole01", (240, 240, 255), (180, 180, 220))):
                centre = _point(getattr(hole, attr, None))
                if centre is not None:
                    _draw_icon(surface, key, at(centre[0] + offset_x, centre[1] + offset_y),
                               radius, body, edge)

    # Every screen's target on top: a checkpoint for the sections before the
    # last, the destination planet for the last one.
    last = len(views) - 1
    for index, (_start, target, target_radius, _o, _p, _h, (offset_x, offset_y)) in enumerate(views):
        centre = _point(target)
        if centre is None:
            continue
        radius = _pixels(_radius(target_radius, TARGET_FALLBACK_M), scale, minimum=2)
        key = "target.planet" if index == last else "target.checkpoint"
        _draw_icon(surface, key, at(centre[0] + offset_x, centre[1] + offset_y), radius,
                   (210, 90, 90), (255, 255, 255))

    # The launch pad of the first screen (later starts sit on the checkpoints).
    start = views[0][0] if views else None
    centre = _point(start)
    if centre is not None:
        radius = _pixels(START_MARKER_RADIUS_M, scale, minimum=2)
        _draw_icon(surface, "ui.start_marker", at(*centre), radius,
                   (80, 200, 90), (30, 90, 40))


def draw_level_preview(surface, spec, rect) -> None:
    """Draw ``spec``'s map thumbnail inside ``rect`` (None: the empty frame)."""
    rect = pygame.Rect(rect)
    pygame.draw.rect(surface, (26, 34, 60), rect, border_radius=px(3))
    if spec is not None:
        points = level_points(spec)
        if points:
            minx, miny, scale, off_x, off_y = fit_level(points, rect)
            at = map_world_to_screen(rect, minx, miny, scale, off_x, off_y)
            previous_clip = surface.get_clip()
            surface.set_clip(rect)
            try:
                _draw_objects(surface, spec, at, scale)
            finally:
                surface.set_clip(previous_clip)
    pygame.draw.rect(surface, config.PANEL_EDGE, rect, width=max(1, px(1)),
                     border_radius=px(3))


__all__ = ["draw_level_preview", "fit_level", "level_points"]

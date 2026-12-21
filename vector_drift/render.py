"""Static plot layers: space background, Desmos-style grid, force-field arrows, legend.

Everything with curved or diagonal edges is drawn at a higher resolution and
smoothscaled down, so edges stay soft instead of pixelated.
"""

import math
import random

import numpy as np
import pygame

from . import config
from .config import px
from .ui import get_font
from .ui_fonts import _needs_cjk_font

# Arrow layer is drawn at this multiple and smoothscaled down for anti-aliasing;
# on high-DPI screens the real resolution is already high, so less is needed.
SUPERSAMPLE = 2 if config.UI_SCALE < 1.5 else 1.5
ARROW_SPACING_M = 1.0


def _lerp(c0, c1, t):
    return tuple(round(a + (b - a) * t) for a, b in zip(c0, c1))


# --- arrow geometry -----------------------------------------------------------
def arrow_polygon(start, end, width, head, head_width=None):
    """One polygon (shaft + head) for an arrow from start to end."""
    x0, y0 = start
    x1, y1 = end
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return None
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    head = min(head, length * 0.7)
    bx, by = x1 - ux * head, y1 - uy * head
    hw = width / 2
    hh = head_width / 2 if head_width else max(width * 1.2, head * 0.6)
    return [
        (x0 + nx * hw, y0 + ny * hw), (bx + nx * hw, by + ny * hw), (bx + nx * hh, by + ny * hh),
        (x1, y1),
        (bx - nx * hh, by - ny * hh), (bx - nx * hw, by - ny * hw), (x0 - nx * hw, y0 - ny * hw),
    ]


def draw_arrow(surface, start, end, color, width=2, head=7, head_width=None):
    pts = arrow_polygon(start, end, width, head, head_width)
    if pts:
        pygame.draw.polygon(surface, color, pts)


def draw_smooth_arrow(surface, start, end, color, width=3, head=10, outline=None, k=3):
    """Anti-aliased arrow drawn through a small supersampled surface."""
    try:
        coords = (float(start[0]), float(start[1]), float(end[0]), float(end[1]))
    except (TypeError, ValueError, OverflowError):
        return
    if not all(math.isfinite(v) for v in coords):
        return
    # Cull: giant coordinates (1e12 world -> 5e13 px) would allocate a huge
    # temp surface and crash blit/Rect with C-long overflow. Skip when the
    # arrow is fully off-screen; clamp when partially visible.
    try:
        sw, sh = surface.get_size()
    except (pygame.error, TypeError, ValueError, AttributeError):
        return
    margin = head + width + 8
    cull = config.MAX_PX_CULL
    if (max(coords[0], coords[2]) < -margin or min(coords[0], coords[2]) > sw + margin
            or max(coords[1], coords[3]) < -margin or min(coords[1], coords[3]) > sh + margin):
        return
    start = (min(max(coords[0], -cull), sw + cull), min(max(coords[1], -cull), sh + cull))
    end = (min(max(coords[2], -cull), sw + cull), min(max(coords[3], -cull), sh + cull))
    pad = head + width + 4
    left = math.floor(min(start[0], end[0]) - pad)
    top = math.floor(min(start[1], end[1]) - pad)
    w = math.ceil(abs(end[0] - start[0]) + 2 * pad) + 1
    h = math.ceil(abs(end[1] - start[1]) + 2 * pad) + 1
    if w <= 0 or h <= 0 or w > config.MAX_ARROW_PX or h > config.MAX_ARROW_PX:
        return
    try:
        big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
    except (pygame.error, ValueError, OverflowError, MemoryError):
        return
    s0 = ((start[0] - left) * k, (start[1] - top) * k)
    s1 = ((end[0] - left) * k, (end[1] - top) * k)
    try:
        if outline:
            pts = arrow_polygon(s0, s1, (width + 3) * k, (head + 3) * k)
            if pts:
                pygame.draw.polygon(big, outline, pts)
                pygame.draw.circle(big, outline, s0, (width + 3) * k / 2)
        draw_arrow(big, s0, s1, color, width * k, head * k)
        surface.blit(pygame.transform.smoothscale(big, (w, h)), (left, top))
    except (pygame.error, TypeError, ValueError, OverflowError, MemoryError):
        return


# --- space background -----------------------------------------------------------
_star_sprites = {}


def _star_sprite(radius, sparkle=False):
    key = (radius, sparkle)
    if key in _star_sprites:
        return _star_sprites[key]
    k = 4
    size = int(math.ceil(radius * 6)) + 2
    big = pygame.Surface((size * k, size * k), pygame.SRCALPHA)
    c = size * k / 2
    for i in range(10):
        f = i / 9
        r = radius * k * (2.6 - 1.6 * f)
        alpha = round(18 + 237 * f ** 2.2)
        pygame.draw.circle(big, (*config.STAR, alpha), (c, c), r)
    if sparkle:
        arm = radius * k * 3
        for dx, dy in ((1, 0), (0, 1)):
            pygame.draw.polygon(big, (*config.STAR, 200), [
                (c - dx * arm, c - dy * arm), (c + dy * k, c + dx * k),
                (c + dx * arm, c + dy * arm), (c - dy * k, c - dx * k)])
    sprite = pygame.transform.smoothscale(big, (size, size))
    _star_sprites[key] = sprite
    return sprite


def soft_glow(radius, color, max_alpha=255, extent=2.0, power=2.2):
    """Smooth radial glow (alpha falls off from the center) reaching radius*extent."""
    radius = max(float(radius), 0.5)        # zoomed far out a glow can shrink to nothing
    size = max(2, int(2 * radius * extent))
    c = (size - 1) / 2
    yy, xx = np.mgrid[0:size, 0:size]
    d = np.hypot(xx - c, yy - c) / (radius * extent)
    alpha = np.clip(1.0 - d, 0.0, 1.0) ** power * max_alpha
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    surf.fill((*color, 0))
    pygame.surfarray.pixels_alpha(surf)[:] = alpha.T.astype(np.uint8)
    return surf


def make_space_background(size, seed=7, star_count=150):
    """Vertical gradient + soft gaussian nebula clouds + soft round stars."""
    w, h = size
    rng = random.Random(seed)

    # Gradient + nebula computed at quarter resolution, then smoothscaled up.
    sw, sh = max(1, w // 4), max(1, h // 4)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    top, bottom = np.array((16, 22, 50), np.float32), np.array((7, 10, 26), np.float32)
    img = top + (bottom - top) * (yy / max(1, sh - 1))[..., None]
    palette = [(110, 70, 190), (40, 130, 170), (170, 70, 150), (60, 90, 200)]
    for _ in range(7):
        color = np.array(rng.choice(palette), np.float32)
        cx, cy = rng.uniform(0, sw), rng.uniform(0, sh)
        sigma = rng.uniform(0.10, 0.22) * sh
        strength = rng.uniform(0.18, 0.32)
        blob = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma ** 2))
        img += (color - img) * (blob * strength)[..., None]
    small = pygame.surfarray.make_surface(np.clip(img, 0, 255).astype(np.uint8).transpose(1, 0, 2))
    surf = pygame.transform.smoothscale(small, size)

    for _ in range(star_count):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        roll = rng.random()
        if roll < 0.03:
            sprite = _star_sprite(1.6 * config.UI_SCALE, sparkle=True)
        elif roll < 0.18:
            sprite = _star_sprite(1.3 * config.UI_SCALE)
        else:
            sprite = _star_sprite(0.8 * config.UI_SCALE)
        sprite = sprite.copy()
        sprite.set_alpha(rng.randint(110, 255))
        surf.blit(sprite, sprite.get_rect(center=(x, y)))
    return surf


# --- grid ---------------------------------------------------------------------
PLOT_SPACE_SEED, PLOT_SPACE_STARS = 11, 170
# Minor grid lines (a fifth of the major step) are left out once closer than
# this (logical px), i.e. when the camera zooms far out.
MINOR_GRID_MIN_PX = 7
# Major grid lines, tick labels and field arrows are at least this far apart
# (logical px): zoomed far out they step up to 2, 5, 10, ... m (arrows 2, 4, 8 m).
GRID_MIN_PX = 20
LABEL_MIN_PX = 56
ARROW_MIN_PX = 20


def grid_step(scale, min_px):
    """Smallest of 1, 2, 5, 10, 20, 50, ... m that is at least ``min_px`` px at ``scale`` px/m."""
    step = 1
    if scale <= 0:
        return int(step)
    while step * scale < min_px:
        for k in (2, 2.5, 2):               # 1 -> 2 -> 5 -> 10 -> ...
            step *= k
            if step * scale >= min_px:
                break
    return int(step)


def arrow_spacing(scale):
    """Field-arrow spacing (m) at ``scale`` px/m: 1 m, doubled while closer than ARROW_MIN_PX."""
    spacing = ARROW_SPACING_M
    if scale <= 0:
        return spacing
    while spacing * scale < ARROW_MIN_PX * config.UI_SCALE:
        spacing *= 2
    return spacing


def make_plot_space(viewport):
    """The plot's star background alone (no grid), sized to the plot."""
    return make_space_background((viewport.width, viewport.height),
                                 seed=PLOT_SPACE_SEED, star_count=PLOT_SPACE_STARS)


def make_plot_background(viewport, space=None):
    """Space background + translucent minor/major grid + axes, sized to the plot.

    ``space`` is a ready star background (make_plot_space) to draw on; it is
    copied, never changed.
    """
    w, h = viewport.width, viewport.height
    surf = space.copy() if space is not None else make_plot_space(viewport)
    grid = pygame.Surface((w, h), pygame.SRCALPHA)
    draw_grid(grid, viewport)
    surf.blit(grid, (0, 0))
    return surf


def _grid_lines_for(viewport):
    ox, oy = viewport.left, viewport.top
    s = viewport.scale

    def sx(x):
        return round(viewport.cx - ox + x * s)

    def sy(y):
        return round(viewport.cy - oy - y * s)

    step = grid_step(s, GRID_MIN_PX * config.UI_SCALE)
    max_x = int(viewport.half_w / step) + 1
    max_y = int(viewport.half_h / step) + 1
    minor, major, axis = (130, 160, 230, 22), (130, 160, 230, 52), (180, 200, 245, 170)
    lines = []
    if step / 5 * s >= MINOR_GRID_MIN_PX * config.UI_SCALE:
        lines += [(minor, True, sx(i * step / 5), 1)
                  for i in range(-max_x * 5, max_x * 5 + 1) if i % 5]
        lines += [(minor, False, sy(j * step / 5), 1)
                  for j in range(-max_y * 5, max_y * 5 + 1) if j % 5]
    # The axes are drawn over the major lines at 0, so those are left out.
    lines += [(major, True, sx(i * step), 1) for i in range(-max_x, max_x + 1) if i]
    lines += [(major, False, sy(j * step), 1) for j in range(-max_y, max_y + 1) if j]
    axis_w = max(2, px(1.5))
    lines += [(axis, True, sx(0), axis_w), (axis, False, sy(0), axis_w)]
    return lines


_grid_lines_cache: dict = {}


def grid_lines(viewport):
    """The grid as (color, vertical, position px, width px), plot-local, drawing order.

    Minor/major lines + axes at the viewport's scale; zoomed far out the major
    step grows (grid_step) so the number of lines stays about the same.

    The result is cached by the viewport geometry: the lines only change when
    the camera moves, so a steady camera skips the ~250-tuple rebuild per frame.
    """
    key = (viewport.left, viewport.top, viewport.width, viewport.height,
           viewport.scale, viewport.cx, viewport.cy)
    cached = _grid_lines_cache.get(key)
    if cached is not None:
        return cached
    lines = _grid_lines_for(viewport)
    if len(_grid_lines_cache) >= 16:
        _grid_lines_cache.clear()
    _grid_lines_cache[key] = lines
    return lines


def draw_grid(grid, viewport):
    """Minor/major grid + axes onto ``grid`` (plot-sized, per-pixel alpha), plot-local."""
    w, h = viewport.width, viewport.height
    for color, vertical, pos, width in grid_lines(viewport):
        if vertical:
            pygame.draw.line(grid, color, (pos, 0), (pos, h), width)
        else:
            pygame.draw.line(grid, color, (0, pos), (w, pos), width)


_grid_strips = {}


def _grid_strip(color, vertical, length, width):
    """One grid line on its own small transparent strip, drawn exactly like draw_grid."""
    key = (color, vertical, length, width)
    strip = _grid_strips.get(key)
    if strip is None:
        if len(_grid_strips) > 64:
            _grid_strips.clear()
        pad = width if width > 1 else 0        # a 1 px line fills its strip exactly
        if vertical:
            strip = pygame.Surface((2 * pad + 1, length), pygame.SRCALPHA)
            pygame.draw.line(strip, color, (pad, 0), (pad, length), width)
        else:
            strip = pygame.Surface((length, 2 * pad + 1), pygame.SRCALPHA)
            pygame.draw.line(strip, color, (0, pad), (length, pad), width)
        _grid_strips[key] = strip
    return strip


def blit_grid(surface, viewport):
    """The grid straight onto ``surface`` (plot-sized, any format), line by line.

    Same lines and blending as drawing draw_grid on a layer and blitting it,
    but without a plot-sized layer: only the thin strips the lines cover are
    blended, which is much cheaper on large screens (the zoomed view redraws
    the grid every frame). Only where lines cross can a pixel differ.
    """
    w, h = viewport.width, viewport.height
    for color, vertical, pos, width in grid_lines(viewport):
        pad = width if width > 1 else 0
        if vertical:
            if -width <= pos <= w + width:
                surface.blit(_grid_strip(color, True, h, width), (pos - pad, 0))
        elif -width <= pos <= h + width:
            surface.blit(_grid_strip(color, False, w, width), (0, pos - pad))


def draw_dashed_rect(surface, rect, color, width=2, dash=10, gap=7):
    """Outline ``rect`` (x, y, w, h in px) with a dashed line."""
    x, y, w, h = (float(v) for v in rect)
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
        length = math.hypot(x1 - x0, y1 - y0)
        if length <= 0:
            continue
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        d = 0.0
        while d < length:
            e = min(d + dash, length)
            pygame.draw.line(surface, color, (x0 + ux * d, y0 + uy * d),
                             (x0 + ux * e, y0 + uy * e), width)
            d = e + gap


def make_plot_labels(viewport):
    """Tick labels on a transparent layer, drawn above the arrow field."""
    surf = pygame.Surface((viewport.width, viewport.height), pygame.SRCALPHA)
    draw_plot_labels(surf, viewport)
    return surf


_text_images: dict = {}


def _text_image(text, size=13, color=None, kind="ui"):
    """Rendered text surface, cached: tick labels repeat frame after frame.

    Keyed by the font's identity (the font is kept in the entry, so its id
    cannot be reused) rather than the font object: a stub font from a test
    may be unhashable.  A font cache reset makes a new font, so a stale
    surface is never handed back.
    """
    color = config.TICK_TEXT if color is None else color
    font = get_font(size, kind, cjk=_needs_cjk_font(text))
    key = (id(font), text, color)
    hit = _text_images.get(key)
    if hit is not None and hit[0] is font:
        return hit[1]
    img = font.render(text, True, color)
    if len(_text_images) >= 256:
        _text_images.clear()
    _text_images[key] = (font, img)
    return img


def draw_plot_labels(surf, viewport):
    """Tick labels onto ``surf`` (plot-sized, per-pixel alpha), plot-local pixels."""
    w = viewport.width
    ox, oy = viewport.left, viewport.top
    s = viewport.scale

    def sx(x):
        return round(viewport.cx - ox + x * s)

    def sy(y):
        return round(viewport.cy - oy - y * s)

    def label(text, pos, anchor):
        from .i18n import translate
        img = _text_image(translate(text))
        rect = img.get_rect(**{anchor: pos})
        pygame.draw.rect(surf, (*config.BG, 200), rect.inflate(px(6), 0), border_radius=px(4))
        surf.blit(img, rect)

    # Every other major line (every 2 m on the map), wider apart when zoomed out.
    step = max(2 * grid_step(s, GRID_MIN_PX * config.UI_SCALE),
               grid_step(s, LABEL_MIN_PX * config.UI_SCALE))
    max_x = int(viewport.half_w / step) + 1
    max_y = int(viewport.half_h / step) + 1
    tick, tick_w = px(4), max(2, px(1.5))
    for i in range(-max_x, max_x + 1):
        x = i * step
        if x and abs(x) < viewport.half_w:
            pygame.draw.line(surf, config.AXIS, (sx(x), sy(0) - tick), (sx(x), sy(0) + tick), tick_w)
            label(str(x), (sx(x), sy(0) + px(7)), "midtop")
    for j in range(-max_y, max_y + 1):
        y = j * step
        if y and abs(y) < viewport.half_h:
            pygame.draw.line(surf, config.AXIS, (sx(0) - tick, sy(y)), (sx(0) + tick, sy(y)), tick_w)
            label(str(y), (sx(0) - px(8), sy(y)), "midright")
    label("0", (sx(0) - px(6), sy(0) + px(6)), "topright")
    label("x (m)", (w - px(8), sy(0) - px(6)), "bottomright")
    label("y (m)", (sx(0) + px(8), px(6)), "topleft")


# --- arrows -------------------------------------------------------------------
def field_samples(viewport, field, spacing=ARROW_SPACING_M):
    """Sample points (cell centers, ``spacing`` m apart) with the force at each."""
    nx = int(viewport.half_w / spacing + 1e-6)
    ny = int(viewport.half_h / spacing + 1e-6)
    samples = []
    for i in range(-nx, nx):
        x = (i + 0.5) * spacing
        for j in range(-ny, ny):
            y = (j + 0.5) * spacing
            try:
                fx, fy = field.at(x, y)
            except (ArithmeticError, ValueError, TypeError, OverflowError,
                    RecursionError, MemoryError):
                continue
            if not (math.isfinite(fx) and math.isfinite(fy)):
                continue
            samples.append((x, y, fx, fy))
    return samples


def field_arrow_shape(length_px):
    """(shaft width, head length, head width) in px for a thin, formal field arrow."""
    u = config.UI_SCALE
    head = max(2.5 * u, min(6.5 * u, 0.32 * length_px))
    return 1.3 * u, head, head * 0.85


def make_field_layer(viewport, field, max_mag=None, spacing=ARROW_SPACING_M):
    """Arrow field as a transparent plot-sized surface, plus the largest |F| shown.

    All arrows share one color. Length is linear in |F|, scaled so the largest
    force on screen gets the longest arrow (like a quiver plot).
    ``max_mag`` fixes that scale instead (the map's largest |F|, for the
    zoomed-out view); arrows for larger forces are capped at the longest
    length. ``spacing`` (m) spreads the arrows out for a far zoom; the
    longest arrow grows with it, so a newton keeps the same length relative
    to the spacing.
    """
    k = SUPERSAMPLE
    w, h = viewport.width, viewport.height
    big = pygame.Surface((round(w * k), round(h * k)), pygame.SRCALPHA)
    s = viewport.scale
    cx, cy = w * k / 2, h * k / 2
    color = (*config.ARROW, 235)
    dot = 1.3 * config.UI_SCALE * k

    samples = field_samples(viewport, field, spacing)
    mags = [math.hypot(fx, fy) for _, _, fx, fy in samples]
    if max_mag is None:
        finite = [m for m in mags if math.isfinite(m)]
        max_mag = max(finite) if finite else 0.0
    max_len_px = config.ARROW_MAX_M * spacing / ARROW_SPACING_M * s

    for (x, y, fx, fy), mag in zip(samples, mags):
        qx, qy = cx + x * s * k, cy - y * s * k
        if max_mag <= 1e-12 or not math.isfinite(mag):
            pygame.draw.circle(big, color, (qx, qy), dot)
            continue
        length = max_len_px * min(1.0, mag / max_mag)
        if length < 2.5 * config.UI_SCALE:
            pygame.draw.circle(big, color, (qx, qy), dot * 0.85)
            continue
        width, head, head_w = field_arrow_shape(length)
        ux, uy = fx / mag, -fy / mag
        half = length * k / 2
        draw_arrow(big, (qx - ux * half, qy - uy * half), (qx + ux * half, qy + uy * half),
                   color, width * k, head * k, head_w * k)
    return pygame.transform.smoothscale(big, (w, h)), max_mag


def format_force(value):
    if value >= 1000:
        return f"{value:,.0f} N"
    if value >= 10:
        return f"{value:.1f} N"
    return f"{value:.3g} N"


_legend_arrows: dict = {}


def _legend_arrow(length, width, head, head_w, pad, img_h):
    """The sample arrow bitmap, drawn once per geometry instead of every frame."""
    key = (length, width, head, head_w, pad, img_h)
    arrow = _legend_arrows.get(key)
    if arrow is None:
        k = 3
        big = pygame.Surface(((round(length) + 2 * pad) * k, img_h * k), pygame.SRCALPHA)
        draw_arrow(big, (pad * k, img_h * k / 2), ((pad + length) * k, img_h * k / 2),
                   (*config.ARROW, 235), width * k, head * k, head_w * k)
        arrow = pygame.transform.smoothscale(big, (round(length) + 2 * pad, img_h))
        if len(_legend_arrows) >= 8:
            _legend_arrows.clear()
        _legend_arrows[key] = arrow
    return arrow


def draw_legend(surface, center, max_mag):
    """A full-length sample arrow followed by '= <largest |F| on screen>', centered on `center`."""
    length = config.ARROW_MAX_M * config.PIXELS_PER_METER
    width, head, head_w = field_arrow_shape(length)
    pad, img_h = px(4), px(16)
    arrow = _legend_arrow(length, width, head, head_w, pad, img_h)
    value = format_force(max_mag) if max_mag > 0 else "0 N"
    text = _text_image(f"= {value}", 14, config.TEXT, kind="mono")
    gap = px(6)
    left = center[0] - (arrow.get_width() + gap + text.get_width()) // 2
    surface.blit(arrow, arrow.get_rect(midleft=(left, center[1])))
    surface.blit(text, text.get_rect(midleft=(left + arrow.get_width() + gap, center[1])))

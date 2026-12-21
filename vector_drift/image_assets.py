"""Image asset management for Vector Drift.

Centralised image loading under ``assets/images/`` (PNG; the logo is an SVG).  Every slot has an
:class:`AssetSpec` describing the logical display size (in base logical pixels,
the same coordinate system used by ``config.px``), anchor and scale mode.

Images are loaded *lazily*, scaled once with ``config.UI_SCALE``, and cached.
Missing files or load failures silently return ``None`` so callers can fall
back to the existing pygame code-drawn art.  Nothing is loaded at import time,
so headless test environments and runs without any PNG assets keep working.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import pygame

from . import config
from .config import px

log = logging.getLogger(__name__)

IMAGES_DIR = config.ASSETS_DIR / "images"


# ---------------------------------------------------------------------------
# Asset specification
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AssetSpec:
    """Describes one image slot.

    ``display_w`` / ``display_h`` are in *logical* pixels.  The real pixel size
    is computed exactly once at load time via :func:`config.px`.
    """

    key: str
    path: Path               # relative to assets/images
    display_w: float | None = None   # logical px; None = keep source size
    display_h: float | None = None
    anchor: str = "center"
    scale_mode: str = "fit"          # "fit" | "stretch" | "tile"
    trim: bool = False               # crop see-through margins on load


# ---------------------------------------------------------------------------
# Slot registry (key -> AssetSpec)
# ---------------------------------------------------------------------------

_SPECS: dict[str, AssetSpec] = {}


def register(spec: AssetSpec) -> None:
    _SPECS[spec.key] = spec


def get_spec(key: str) -> AssetSpec | None:
    return _SPECS.get(key)


# Ships (key = f"ship.{ship_id}"): one slot per ship in data_models.SHIPS,
# so a new ship needs only its picture and its SHIPS entry.
def _register_ships() -> None:
    from .data_models import SHIPS

    for _sid in SHIPS:
        register(AssetSpec(f"ship.{_sid}", Path(f"ships/{_sid}.png"), display_w=76, display_h=76))


_register_ships()
# Targets / destination
register(AssetSpec("target.planet", Path("targets/planet.png"), display_w=120, display_h=120))
# Checkpoint (multi-section levels). Without the picture, sprites.draw_checkpoint
# falls back to the code-drawn white square with the ship inside.
register(AssetSpec("target.checkpoint", Path("targets/checkpoint.png"), display_w=120, display_h=120))

# Obstacles: every bumper shows one of these rock pictures, picked at random
# per bumper (sprites.draw_obstacle). To add a look, add obstacles/rock03.png
# and widen the range.
ROCK_KEYS = tuple(f"obstacle.rock{n:02d}" for n in range(1, 3))
for _key in ROCK_KEYS:
    register(AssetSpec(_key, Path(f"obstacles/{_key.split('.', 1)[1]}.png"), display_w=64, display_h=64))

# Pickups (key = f"pickup.{kind}")
register(AssetSpec("pickup.shockwave", Path("pickups/shockwave.png"), display_w=40, display_h=40))
register(AssetSpec("pickup.extratime", Path("pickups/extratime.png"), display_w=40, display_h=40))
register(AssetSpec("pickup.shield", Path("pickups/shield.png"), display_w=40, display_h=40))
register(AssetSpec("pickup.life", Path("pickups/life.png"), display_w=40, display_h=40))
register(AssetSpec("pickup.money", Path("pickups/money.png"), display_w=40, display_h=40))
register(AssetSpec("pickup.unbound", Path("pickups/unbound.png"), display_w=40, display_h=40))
# Ability icons (key = f"ability.{id without 'ability_'}", e.g. ability.boost ->
# abilities/boost.png). One slot per registered ability; an ability without
# its PNG shows a letter avatar instead (ability_icons.draw_ability_icon).
def _register_ability_icons() -> None:
    from .abilities import ABILITIES

    for _aid in ABILITIES:
        _short = _aid[len("ability_"):] if _aid.startswith("ability_") else _aid
        register(AssetSpec(f"ability.{_short}", Path(f"abilities/{_short}.png"),
                           display_w=44, display_h=44))


_register_ability_icons()
# Black/white holes (key = f"black_hole.black_hole{n:02d}" / "white_hole.white_hole{n:02d}")
for _n in range(1, 11):
    register(AssetSpec(f"black_hole.black_hole{_n:02d}", Path(f"black_holes/black_hole{_n:02d}.png"), display_w=48, display_h=48))
    register(AssetSpec(f"white_hole.white_hole{_n:02d}", Path(f"white_holes/white_hole{_n:02d}.png"), display_w=48, display_h=48))
# UI
register(AssetSpec("ui.start_marker", Path("ui/start_marker.png"), display_w=36, display_h=36))
# Game logo (main menu title, level panel header). Drawn at the width each
# screen asks for; the height follows the picture (sprites.draw_logo). An SVG,
# read by pygame (SDL_image) at its own 1980 x 800 size; the empty canvas
# around the drawing is trimmed so the logo keeps the size it had as a PNG.
LOGO = "ui.logo"
register(AssetSpec(LOGO, Path("ui/logo.svg"), display_w=620, trim=True))
# Coins: coin_1 marks the player's balance; coin_2 (the map coin's picture)
# marks prices and coins earned.
COIN_BALANCE = "ui.coin_1"
COIN_TRADE = "ui.coin_2"
register(AssetSpec(COIN_BALANCE, Path("ui/coin_1.png"), display_w=20, display_h=20))
register(AssetSpec(COIN_TRADE, Path("pickups/money.png"), display_w=20, display_h=20))
# Daily check-in and chests. Square pictures with a see-through background
# (chest 512 px, the others 256 px); without one, reward_icons draws the icon.
CHEST_ICON = "ui.chest"
CHEST_SHARD_ICON = "ui.chest_shard"
CHECKIN_ICON = "ui.checkin"
XP_ICON = "ui.xp"
register(AssetSpec(CHEST_ICON, Path("ui/chest.png"), display_w=160, display_h=160))
register(AssetSpec(CHEST_SHARD_ICON, Path("ui/chest_shard.png"), display_w=20, display_h=20))
register(AssetSpec(CHECKIN_ICON, Path("ui/checkin.png"), display_w=20, display_h=20))
register(AssetSpec(XP_ICON, Path("ui/xp.png"), display_w=20, display_h=20))
# Intro story panels (intro_story.toml). Fitted to the window keeping their
# shape (scenes/story.py); without them the panel's scene text is shown.
STORY_PANEL_COUNT = 6
for _n in range(1, STORY_PANEL_COUNT + 1):
    register(AssetSpec(f"story.panel{_n}", Path(f"story/panel{_n}.png")))


# Background (tiled full-screen backdrop)
register(AssetSpec("background.space", Path("background/space.png"), scale_mode="tile"))


# ---------------------------------------------------------------------------
# Lazy loading + cache
# ---------------------------------------------------------------------------

# key -> the PNG as read from disk; None = missing or unreadable (never retried).
_sources: dict[str, pygame.Surface | None] = {}
# (key, width, height) -> that image scaled once to exactly that real-pixel size.
_cache: dict[tuple[str, int, int], pygame.Surface] = {}
# The scaled cache can grow with a moving size (the unbound camera zooms
# continually); a wholesale clear beyond this bound is safe (images are
# re-scaled on the next request).
_CACHE_MAX = 2048


def clear_cache() -> None:
    """Forget every loaded and scaled image (e.g. between tests)."""
    _sources.clear()
    _cache.clear()


def _trimmed(surf: pygame.Surface) -> pygame.Surface:
    """``surf`` cropped to its visible pixels (unchanged when it is all see-through)."""
    box = surf.get_bounding_rect()
    if box.width == 0 or box.height == 0 or box.size == surf.get_size():
        return surf
    return surf.subsurface(box).copy()


def _load_source(key: str) -> pygame.Surface | None:
    """The image for ``key`` as read from disk, or ``None``; read at most once."""
    if key in _sources:
        return _sources[key]
    surf = None
    spec = get_spec(key)
    if spec is None:
        log.warning("no image spec for key %r", key)
    else:
        path = IMAGES_DIR / spec.path
        if not path.exists():
            log.debug("image missing: %s", path)
        else:
            try:
                surf = pygame.image.load(str(path)).convert_alpha()
                if spec.trim:
                    surf = _trimmed(surf)
            except (pygame.error, FileNotFoundError, OSError, ValueError) as exc:
                log.warning("failed to load image %s: %r", path, exc)
    _sources[key] = surf
    return surf


def source_size(key: str) -> tuple[int, int] | None:
    """The picture's own size in pixels (for keeping its aspect), or ``None``."""
    source = _load_source(key)
    return source.get_size() if source is not None else None


def load_image(key: str, size_px: tuple[int, int] | None = None) -> pygame.Surface | None:
    """Load and cache an image for ``key`` at the requested size.

    ``size_px`` is the desired *real* pixel size (already scaled by UI_SCALE).
    If omitted, the spec's logical display size is converted via
    :func:`config.px`.  Each distinct final size is scaled once and cached
    under ``(key, width, height)``.  Returns ``None`` when the file is missing
    or cannot be loaded, so callers can fall back to code-drawn art.
    """
    source = _load_source(key)
    if source is None:
        return None

    # Determine target real-pixel size.
    spec = get_spec(key)
    if size_px is not None:
        target_w, target_h = size_px
    elif spec.display_w is not None and spec.display_h is not None:
        target_w = px(spec.display_w)
        target_h = px(spec.display_h)
    else:
        target_w, target_h = source.get_size()
    try:
        size = (max(1, int(target_w)), max(1, int(target_h)))
    except (TypeError, ValueError, OverflowError) as exc:
        log.warning("bad size %r for image %r: %r", (target_w, target_h), key, exc)
        return source

    cache_key = (key, *size)
    if cache_key in _cache:
        return _cache[cache_key]
    if len(_cache) >= _CACHE_MAX:
        _cache.clear()

    # Scale once per size, cache the result.  Never re-scale per frame.
    surf = source
    try:
        if size != source.get_size():
            surf = pygame.transform.smoothscale(source, size)
    except (pygame.error, ValueError, OverflowError) as exc:
        log.warning("failed to scale image %r to %s: %r", key, size, exc)

    _cache[cache_key] = surf
    return surf

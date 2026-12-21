"""The code-drawn check-in and chest icons (reward_icons.py)."""

import pygame
import pytest

from vector_drift import reward_icons

pytestmark = pytest.mark.usefixtures("pygame_display")


@pytest.mark.parametrize("name", reward_icons.NAMES)
@pytest.mark.parametrize("size", [16, 44, 128])
def test_square_see_through_icon_of_the_size_asked(name, size):
    icon = reward_icons.drawn_icon(name, size)
    assert icon.get_size() == (size, size)
    assert icon.get_flags() & pygame.SRCALPHA
    assert icon.get_at((0, size - 1)).a == 0               # see-through corner
    assert icon.get_bounding_rect().w > size // 2          # something drawn


@pytest.mark.parametrize("name", reward_icons.NAMES)
def test_bright_with_a_dark_outline(name):
    icon = reward_icons.drawn_icon(name, 128)
    pixels = [icon.get_at((x, y)) for x in range(0, 128, 2) for y in range(0, 128, 2)]
    solid = [p for p in pixels if p.a == 255]
    assert any(max(p.r, p.g, p.b) < 70 for p in solid), "no dark outline"
    assert any(max(p.r, p.g, p.b) > 200 for p in solid), "nothing bright"


def test_icons_are_cached_per_size():
    assert reward_icons.drawn_icon("chest", 40) is reward_icons.drawn_icon("chest", 40)
    assert reward_icons.drawn_icon("chest", 40) is not reward_icons.drawn_icon("chest", 41)


def test_unknown_icon_is_an_error():
    with pytest.raises(ValueError):
        reward_icons.drawn_icon("trophy", 20)


# --- image slots --------------------------------------------------------------------
from pathlib import Path  # noqa: E402

from vector_drift import image_assets  # noqa: E402

SLOTS = {image_assets.CHEST_ICON: "ui/chest.png",
         image_assets.CHEST_SHARD_ICON: "ui/chest_shard.png",
         image_assets.CHECKIN_ICON: "ui/checkin.png",
         image_assets.XP_ICON: "ui/xp.png"}


@pytest.mark.parametrize("key, path", SLOTS.items())
def test_slots_are_registered(key, path):
    assert image_assets.get_spec(key).path == Path(path)
    assert reward_icons.SLOT_ICONS[key] in reward_icons.NAMES


@pytest.mark.parametrize("key", SLOTS)
def test_missing_picture_uses_the_drawn_icon(key, monkeypatch, tmp_path):
    monkeypatch.setattr(image_assets, "IMAGES_DIR", tmp_path)
    image_assets.clear_cache()
    try:
        icon = reward_icons.reward_icon(key, 30)
        assert icon is reward_icons.drawn_icon(reward_icons.SLOT_ICONS[key], 30)
    finally:
        image_assets.clear_cache()


def test_a_picture_in_the_slot_wins(monkeypatch, tmp_path):
    (tmp_path / "ui").mkdir()
    picture = pygame.Surface((256, 256), pygame.SRCALPHA)
    picture.fill((255, 0, 255, 255))
    pygame.image.save(picture, str(tmp_path / "ui" / "chest_shard.png"))
    monkeypatch.setattr(image_assets, "IMAGES_DIR", tmp_path)
    image_assets.clear_cache()
    try:
        icon = reward_icons.reward_icon(image_assets.CHEST_SHARD_ICON, 30)
        assert icon.get_size() == (30, 30)
        r, g, b, _a = icon.get_at((15, 15))
        assert r > 240 and g < 10 and b > 240           # the picture's magenta (smoothscaled)
    finally:
        image_assets.clear_cache()


def test_icon_rows_use_the_drawn_icon(monkeypatch, tmp_path):
    from vector_drift.ui_fonts import _icon
    monkeypatch.setattr(image_assets, "IMAGES_DIR", tmp_path)
    image_assets.clear_cache()
    try:
        assert _icon(image_assets.CHEST_SHARD_ICON, 18) is reward_icons.drawn_icon("chest_shard", 18)
    finally:
        image_assets.clear_cache()


def test_other_slots_have_no_drawn_icon():
    assert reward_icons.fallback_icon("ui.coin_1", 20) is None

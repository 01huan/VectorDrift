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

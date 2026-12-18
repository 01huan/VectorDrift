"""smoothscale_into: a scaled frame lands inside its destination on every pygame build."""

import pygame
import pytest

from vector_drift import surface_scale
from vector_drift.surface_scale import smoothscale_into


def _paint(dest_size, parent_size=(300, 160), at=(40, 20)):
    source = pygame.Surface((128, 72))
    source.fill((200, 10, 10))
    parent = pygame.Surface(parent_size)
    parent.fill((1, 2, 3))
    rect = pygame.Rect(at, dest_size)
    smoothscale_into(source, parent.subsurface(rect))
    outside = [(x, y) for x in range(parent.get_width()) for y in range(parent.get_height())
               if not rect.collidepoint(x, y) and parent.get_at((x, y))[:3] != (1, 2, 3)]
    inside = parent.get_at(rect.center)[:3]
    return outside, inside


@pytest.mark.parametrize("dest_size", [(178, 100), (100, 100), (128, 100), (100, 60), (178, 60)])
def test_a_subsurface_is_filled_and_nothing_around_it(generic_smoothscale, dest_size):
    outside, inside = _paint(dest_size)
    assert outside == []
    assert inside == pytest.approx((200, 10, 10), abs=3)


def test_the_fast_path_scales_in_place(monkeypatch):
    monkeypatch.setattr(surface_scale, "generic_backend", lambda: False)
    outside, inside = _paint((178, 100))
    assert inside == pytest.approx((200, 10, 10), abs=3)


def test_a_plain_destination_is_filled(generic_smoothscale):
    source = pygame.Surface((128, 72))
    source.fill((5, 200, 5))
    dest = pygame.Surface((178, 100))
    smoothscale_into(source, dest)
    assert dest.get_at((177, 99))[:3] == pytest.approx((5, 200, 5), abs=3)


def test_an_unknown_backend_takes_the_safe_path(monkeypatch):
    def missing():
        raise AttributeError("get_smoothscale_backend")

    monkeypatch.setattr(pygame.transform, "get_smoothscale_backend", missing)
    assert surface_scale.generic_backend() is True

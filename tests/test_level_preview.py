"""Geometry of the shared level thumbnails (level_preview)."""

import pygame
import pytest

from vector_drift.data_models import LevelSpec, ObstacleSpec, SectionSpec, multi_section_level
from vector_drift.scenes import level_preview

pytestmark = pytest.mark.usefixtures("pygame_display")


def _spec(**kwargs):
    values = dict(id=1, name="t", start=(-7.0, 0.0), target_center=(7.0, 0.0),
                  target_radius=1.0, ship_id="ship01")
    values.update(kwargs)
    return LevelSpec(**values)


def test_fit_centres_a_wide_level_on_both_axes():
    rect = pygame.Rect(0, 0, 120, 90)
    points = [(-7.0, 0.0, 0.45), (7.0, 0.0, 1.0)]
    minx, miny, scale, off_x, off_y = level_preview.fit_level(points, rect)

    left = min(x - r for x, _y, r in points) - level_preview.PAD_M
    right = max(x + r for x, _y, r in points) + level_preview.PAD_M
    bottom = min(y - r for _x, y, r in points) - level_preview.PAD_M
    top = max(y + r for _x, y, r in points) + level_preview.PAD_M

    # Leftover room is split evenly: the level sits in the middle, not on the
    # bottom edge (the old community thumbnail bug).
    assert off_y > 0.0
    screen_left = rect.x + off_x
    screen_right = screen_left + (right - left) * scale
    assert (screen_left + screen_right) / 2 == pytest.approx(rect.centerx)
    screen_top = rect.bottom - off_y - (top - miny) * scale
    screen_bottom = rect.bottom - off_y - (bottom - miny) * scale
    assert (screen_top + screen_bottom) / 2 == pytest.approx(rect.centery)


def test_level_points_include_each_object_radius():
    spec = _spec(obstacles=(ObstacleSpec(center=(0.0, 4.0), radius=2.0),))
    points = level_preview.level_points(spec)
    assert min(x - r for x, _y, r in points) == -7.0 - 0.45
    assert max(x + r for x, _y, r in points) == 7.0 + 1.0
    assert max(y + r for _x, y, r in points) == 4.0 + 2.0


def test_multi_section_levels_are_drawn_as_one_route():
    level = multi_section_level(8, "route", "ship01", (
        SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0), target_radius=1.0),
        SectionSpec(start=(-7.0, 0.0), target_center=(3.0, 0.0), target_radius=1.0),
    ))
    points = level_preview.level_points(level)
    # The pan is (14, 0): section 2 starts on section 1's checkpoint ...
    assert (7.0, 0.0, 0.45) in points
    assert (7.0, 0.0, 1.0) in points
    # ... and the whole route is in the bounds, not just the first screen.
    assert max(x + r for x, _y, r in points) == 3.0 + 14.0 + 1.0


def test_fit_level_with_no_points_is_empty_and_centred():
    rect = pygame.Rect(0, 0, 120, 90)
    assert level_preview.fit_level([], rect) == (0.0, 0.0, 0.0, 60.0, 45.0)


def test_fit_level_with_overflowing_extent_is_empty_and_centred():
    rect = pygame.Rect(0, 0, 120, 90)
    points = [(0.0, 0.0, 1e308), (1e308, 0.0, 1e308)]
    assert level_preview.fit_level(points, rect) == (0.0, 0.0, 0.0, 60.0, 45.0)


def test_world_y_points_up_on_screen():
    from vector_drift.scenes.base import map_world_to_screen

    rect = pygame.Rect(0, 0, 100, 100)
    at = map_world_to_screen(rect, -10.0, -10.0, 1.0, 0.0, 0.0)
    assert at(0.0, 5.0)[1] < at(0.0, -5.0)[1]


def test_none_draws_only_the_frame():
    surface = pygame.Surface((120, 90))
    surface.fill((0, 0, 0))
    level_preview.draw_level_preview(surface, None, surface.get_rect())
    assert surface.get_at((2, 2))[:3] == (26, 34, 60)   # the frame's fill


def test_draw_is_clipped_to_the_preview_rect():
    spec = _spec(obstacles=(ObstacleSpec(center=(0.0, 0.0), radius=100.0),))
    surface = pygame.Surface((300, 200))
    sentinel = (1, 2, 3)
    surface.fill(sentinel)
    rect = pygame.Rect(50, 40, 120, 90)
    level_preview.draw_level_preview(surface, spec, rect)
    assert surface.get_at((rect.right + 10, rect.centery))[:3] == sentinel
    assert surface.get_at((rect.centerx, rect.centery))[:3] != sentinel


def test_non_finite_coordinates_do_not_crash():
    spec = _spec(start=(float("nan"), 0.0), target_center=(float("inf"), 0.0))
    surface = pygame.Surface((120, 90))
    level_preview.draw_level_preview(surface, spec, surface.get_rect())


def test_malformed_sections_do_not_crash():
    from types import SimpleNamespace

    spec = SimpleNamespace(sections=(SimpleNamespace(start=(-7.0, 0.0)),
                                     SimpleNamespace()))
    surface = pygame.Surface((120, 90))
    level_preview.draw_level_preview(surface, spec, surface.get_rect())


def test_non_iterable_props_do_not_crash():
    spec = _spec(obstacles=5, pickups=7, holes=9)
    surface = pygame.Surface((120, 90))
    level_preview.draw_level_preview(surface, spec, surface.get_rect())

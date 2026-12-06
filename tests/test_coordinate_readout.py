"""The hover coordinate readout: mouse pixel -> (x, y) metres -> badge.

The pure mapping and formatting are tested without a display; the drawing
tests use pygame's dummy display (conftest).
"""

import pygame
import pytest

from vector_drift.config import px
from vector_drift.coordinate_readout import (
    draw_coordinate_readout,
    format_coordinate,
    format_point,
    point_under,
)
from vector_drift.coords import Viewport

RECT = (100, 50, 400, 300)              # a plot at (100, 50), 400 x 300 px
VIEW = Viewport(rect=RECT, scale=20.0)  # 20 px per metre; centre (300, 200)


# --- numbers -----------------------------------------------------------------
@pytest.mark.parametrize("value, text", [
    (0, "0.00"), (-0.0, "0.00"), (-0.004, "0.00"), (0.004, "0.00"),
    (1.5, "1.50"), (-2, "-2.00"), (3.14159, "3.14"), (-100.5, "-100.50"),
])
def test_a_coordinate_has_two_decimals_and_never_minus_zero(value, text):
    assert format_coordinate(value) == text


@pytest.mark.parametrize("value", [None, "x", float("nan"), float("inf"), -float("inf")])
def test_an_unreadable_coordinate_is_questioned(value):
    assert format_coordinate(value) == "?"


def test_a_point_is_written_as_a_pair_in_metres():
    assert format_point((1.5, -2)) == "(1.50, -2.00) m"
    assert format_point((-0.0, 0.0)) == "(0.00, 0.00) m"


@pytest.mark.parametrize("point", [
    None, (1,), ("a", 0), (float("nan"), 0), (0, float("inf")), (1, "b"),
])
def test_an_unusable_point_has_no_text(point):
    assert format_point(point) is None


# --- the point under the mouse ------------------------------------------------
def test_the_plot_centre_is_the_world_origin():
    assert point_under((300, 200), VIEW) == pytest.approx((0.0, 0.0))


@pytest.mark.parametrize("world", [(0.0, 0.0), (3.5, -2.25), (-9.9, 7.4)])
def test_a_world_point_maps_back_to_itself(world):
    screen = VIEW.to_screen(*world)
    assert point_under(screen, VIEW) == pytest.approx(world)


def test_the_plot_edges_belong_like_the_lesson_map():
    assert point_under((100, 50), VIEW) == pytest.approx((-10.0, 7.5))
    assert point_under((499.9, 349.9), VIEW) == pytest.approx((9.995, -7.495))
    assert point_under((500, 200), VIEW) is None      # the right edge is outside
    assert point_under((100, 350), VIEW) is None      # so is the bottom edge


@pytest.mark.parametrize("pos", [
    None, (1,), ("a", "b"), (float("nan"), 0), (float("inf"), 0), (-1, -1),
])
def test_positions_off_or_unreadable_have_no_point(pos):
    assert point_under(pos, VIEW) is None


def test_a_zoomed_viewport_maps_through_its_scale():
    zoomed = Viewport(rect=RECT, scale=20.0, zoom=0.5)
    assert zoomed.scale == 10.0
    assert point_under(zoomed.to_screen(4.0, -3.0), zoomed) == pytest.approx((4.0, -3.0))


def test_a_missing_viewport_has_no_point():
    assert point_under((300, 200), None) is None


# --- drawing -----------------------------------------------------------------
def test_the_badge_is_drawn_at_the_plot_corner(pygame_display):
    surface = pygame.Surface((800, 600))
    rect = draw_coordinate_readout(surface, (300, 200), VIEW)
    assert rect is not None
    assert rect.topleft == (RECT[0] + px(10), RECT[1] + px(10))
    assert rect.width > 2 * px(8) and rect.height > 2 * px(4)


def test_no_badge_off_the_plot(pygame_display):
    surface = pygame.Surface((800, 600))
    assert draw_coordinate_readout(surface, (50, 50), VIEW) is None


def test_a_huge_coordinate_is_fitted_inside_the_plot(pygame_display):
    surface = pygame.Surface((800, 600))
    tiny = Viewport(rect=(100, 50, 120, 300), scale=1e-12)
    rect = draw_coordinate_readout(surface, (200, 200), tiny)
    assert rect is not None
    assert rect.right <= 100 + 120

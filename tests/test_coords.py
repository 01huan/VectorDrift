"""Viewport geometry: world <-> screen mapping and camera zoom fitting."""

import pytest

from vector_drift.coords import Viewport, fit_zoom

BOUNDS = (10.0, 7.5)


@pytest.mark.parametrize("zoom", [0, -2, float("nan"), float("inf"), "not a number"])
def test_a_bad_zoom_falls_back_to_the_normal_view(zoom):
    viewport = Viewport((0, 0, 100, 100), scale=10.0, zoom=zoom)
    assert viewport.zoom == 1.0
    assert viewport.half_w == 5.0
    assert viewport.half_h == 5.0


def test_a_smaller_zoom_shows_more_world():
    normal = Viewport((0, 0, 100, 100), scale=10.0)
    zoomed_out = Viewport((0, 0, 100, 100), scale=10.0, zoom=0.5)
    assert zoomed_out.half_w == normal.half_w * 2
    assert zoomed_out.scale == 5.0


def test_world_and_screen_round_trip():
    viewport = Viewport((10, 20, 200, 100), scale=8.0)
    screen = viewport.to_screen(3.5, -2.25)
    assert viewport.to_world(*screen) == pytest.approx((3.5, -2.25))


def test_fit_zoom_is_one_while_the_ship_is_on_the_map():
    for point in [(0.0, 0.0), (10.0, -7.5), (-9.9, 7.4)]:
        assert fit_zoom(point, BOUNDS) == 1.0


@pytest.mark.parametrize("point", [(float("nan"), 0.0), (0.0, float("inf")), ("x", 0.0)])
def test_fit_zoom_ignores_a_non_finite_point(point):
    assert fit_zoom(point, BOUNDS) == 1.0


def test_fit_zoom_zooms_out_to_keep_a_far_ship_visible():
    zoom = fit_zoom((100.0, 0.0), BOUNDS)
    assert 0.0 < zoom < 1.0
    # The ship and the whole map fit inside the visible half extents.
    half_w, half_h = BOUNDS[0] / zoom, BOUNDS[1] / zoom
    assert half_w >= 100.0
    assert half_h >= BOUNDS[1]


def test_fit_zoom_is_monotonic_in_distance():
    zooms = [fit_zoom((x, 0.0), BOUNDS) for x in (11.0, 20.0, 50.0, 200.0)]
    assert zooms == sorted(zooms, reverse=True)

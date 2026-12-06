"""The lesson's mouse readout: mouse pixel -> snapped world point -> text."""

import pytest

from vector_drift.field_readout import (POINT_AT_MAP, UNDEFINED_FORCE, format_number, map_point,
                                        readout_text, snap, world_point)

RECT = (500, 60, 800, 600)      # the whole map, 20 m x 15 m: 40 px a meter
CENTER = (900, 360)


def at(x, y):
    """The pixel of world point (x, y)."""
    return CENTER[0] + 40 * x, CENTER[1] - 40 * y


# --- snapping -------------------------------------------------------------------------------
@pytest.mark.parametrize("value, snapped", [
    (0.0, 0.0), (0.24, 0.0), (0.26, 0.5), (0.74, 0.5), (0.76, 1.0), (2.0, 2.0),
    (-0.24, 0.0), (-0.26, -0.5), (-1.4, -1.5), (-7.5, -7.5),
])
def test_a_coordinate_snaps_to_the_nearest_half_meter(value, snapped):
    assert snap(value) == snapped


def test_halfway_goes_up():
    assert snap(0.25) == 0.5 and snap(-0.25) == 0.0


# --- the point under the mouse ----------------------------------------------------------------
@pytest.mark.parametrize("world", [(0.0, 0.0), (2.0, 1.5), (-3.5, -6.0), (9.5, 7.0), (-10.0, 7.5)])
def test_a_grid_point_is_read_as_itself(world):
    assert map_point(at(*world), RECT) == world


def test_y_points_up():
    assert map_point((900, 160), RECT) == (0.0, 5.0)


def test_a_point_between_grid_points_snaps_to_the_nearest():
    assert map_point(at(1.9, 1.6), RECT) == (2.0, 1.5)
    assert map_point(at(-2.3, 0.2), RECT) == (-2.5, 0.0)


@pytest.mark.parametrize("pos", [(499, 360), (1300, 360), (900, 59), (900, 660), (-1, -1), (0, 0)])
def test_outside_the_map_there_is_no_point(pos):
    assert map_point(pos, RECT) is None


def test_the_map_edges():
    assert map_point((500, 60), RECT) == (-10.0, 7.5)
    assert map_point((1299, 659), RECT) == (10.0, -7.5)


def test_a_world_point_maps_back_to_its_pixel():
    assert world_point((2.0, 1.5), RECT) == pytest.approx(at(2.0, 1.5))


# --- numbers --------------------------------------------------------------------------------
@pytest.mark.parametrize("value, text", [
    (0, "0"), (-0.0, "0"), (-0.001, "0"), (0.004, "0"), (2, "2"), (2.0, "2"), (1.5, "1.5"),
    (-2.0, "-2"), (-0.5, "-0.5"), (0.25, "0.25"), (3.14159, "3.14"), (-1.005e2, "-100.5"),
    (10.0, "10"), (100, "100"), (0.1, "0.1"), (-0.01, "-0.01"),
])
def test_numbers_have_at_most_two_decimals_and_no_needless_zeros(value, text):
    assert format_number(value) == text


# --- the text -------------------------------------------------------------------------------
def test_the_readout():
    assert readout_text((2.0, 1.5), (-2.0, 0.0)) == "At (2, 1.5):  F = (-2, 0)"


def test_minus_zero_shows_as_zero():
    assert readout_text((0.0, -0.5), (-0.0, 0.0)) == "At (0, -0.5):  F = (0, 0)"


def test_without_a_point_it_asks_for_one():
    assert readout_text(None, None) == POINT_AT_MAP == "Point at the map to read the force."


def test_a_point_whose_force_is_undefined_says_so():
    assert readout_text((2.0, 1.5), None) == UNDEFINED_FORCE == "The force cannot be used at that point."


def test_from_mouse_to_text():
    point = map_point(at(2.1, 1.4), RECT)
    assert readout_text(point, (-point[0], 0.0)) == "At (2, 1.5):  F = (-2, 0)"
    assert readout_text(map_point((0, 0), RECT), None) == POINT_AT_MAP

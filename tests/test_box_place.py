"""Where a box floating on the map goes: the first free corner, else the one covering least."""

import subprocess
import sys

import pytest

from vector_drift.box_place import CORNERS, corner_positions, covers, place_box

AREA = (320, 0, 960, 720)           # the plot: x, y, w, h
SIZE = (360, 200)
EDGE = 8

TOP_RIGHT = (320 + 960 - 8 - 360, 8)
BOTTOM_RIGHT = (320 + 960 - 8 - 360, 720 - 8 - 200)
TOP_LEFT = (320 + 8, 8)
BOTTOM_LEFT = (320 + 8, 720 - 8 - 200)


def test_the_module_never_imports_pygame():
    # stdin is not inherited: under pytest capture its handle is invalid on Windows.
    result = subprocess.run(
        [sys.executable, "-c", "import sys, vector_drift.box_place; "
         "sys.exit(1 if 'pygame' in sys.modules else 0)"],
        capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr or "box_place imported pygame"


def test_the_corners_in_their_order():
    assert CORNERS == ("top right", "bottom right", "top left", "bottom left")
    assert corner_positions(AREA, SIZE, EDGE) == [TOP_RIGHT, BOTTOM_RIGHT, TOP_LEFT, BOTTOM_LEFT]


def test_with_nothing_to_avoid_the_top_right_corner():
    assert place_box(AREA, SIZE, EDGE) == TOP_RIGHT


def test_the_first_free_corner_in_order():
    ship = (1100, 100, 30)                          # in the top-right corner
    assert place_box(AREA, SIZE, EDGE, circles=[ship]) == BOTTOM_RIGHT
    target = (1100, 600, 30)                        # and one in the bottom-right
    assert place_box(AREA, SIZE, EDGE, circles=[ship, target]) == TOP_LEFT
    path = [(400, 100)]                             # and a preview point top left
    assert place_box(AREA, SIZE, EDGE, circles=[ship, target], points=path) == BOTTOM_LEFT


def test_a_circle_touching_the_box_counts():
    box = (TOP_RIGHT[0], TOP_RIGHT[1], *SIZE)
    assert covers(box, circles=[(TOP_RIGHT[0] - 10, 100, 12)]) == (True, 0)
    assert covers(box, circles=[(TOP_RIGHT[0] - 10, 100, 9)]) == (False, 0)
    corner = (TOP_RIGHT[0] - 6, TOP_RIGHT[1] + SIZE[1] + 6, 8)      # diagonal: 8.49 away
    assert covers(box, circles=[corner]) == (False, 0)


def test_points_inside_are_counted():
    box = (TOP_RIGHT[0], TOP_RIGHT[1], *SIZE)
    inside = [(TOP_RIGHT[0] + 1, 50), (TOP_RIGHT[0] + 100, 150)]
    assert covers(box, points=inside + [(TOP_RIGHT[0] - 1, 50)]) == (False, 2)


def _everywhere(n_per_corner):
    """``n_per_corner[k]`` preview points in corner k's box."""
    points = []
    for (x, y), n in zip(corner_positions(AREA, SIZE, EDGE), n_per_corner):
        points += [(x + 10 + i, y + 10) for i in range(n)]
    return points


def test_all_covered_the_fewest_points_wins():
    assert place_box(AREA, SIZE, EDGE, points=_everywhere([5, 3, 1, 4])) == TOP_LEFT


def test_all_covered_equal_points_keep_the_corner_order():
    assert place_box(AREA, SIZE, EDGE, points=_everywhere([2, 1, 1, 3])) == BOTTOM_RIGHT


def test_all_covered_missing_the_ship_and_target_comes_before_fewer_points():
    ship = (TOP_RIGHT[0] + 50, 50, 20)
    target = (BOTTOM_RIGHT[0] + 50, BOTTOM_RIGHT[1] + 50, 20)
    rock_left = (TOP_LEFT[0] + 50, 50, 20)
    points = _everywhere([0, 0, 0, 9])              # only bottom left misses both circles
    assert place_box(AREA, SIZE, EDGE, circles=[ship, target, rock_left],
                     points=points) == BOTTOM_LEFT


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_points_that_cannot_be_drawn_are_ignored(bad):
    assert place_box(AREA, SIZE, EDGE, points=[(bad, 100), (100, bad)]) == TOP_RIGHT

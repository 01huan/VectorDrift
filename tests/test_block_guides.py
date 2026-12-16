"""The key geometry of each field block, in world coordinates, for drawing on the map."""

import math
import subprocess
import sys

import pytest

from vector_drift.block_guides import (BOUNDS, GuideCenter, GuideLine, GuideRegion, GuideTurn,
                                       block_guides)
from vector_drift.field_blocks import Block


def _on_line(line, point, tol=1e-9):
    """Whether ``point`` lies on the infinite line through ``line``'s two ends."""
    (x1, y1), (x2, y2) = line.start, line.end
    px_, py_ = point
    return abs((x2 - x1) * (py_ - y1) - (y2 - y1) * (px_ - x1)) <= tol * max(1.0, math.dist(line.start, line.end))


def _inside(point, tol=1e-9):
    (x0, y0), (x1, y1) = BOUNDS
    return x0 - tol <= point[0] <= x1 + tol and y0 - tol <= point[1] <= y1 + tol


def _contains(polygon, point):
    """Ray casting: whether ``point`` is inside ``polygon``."""
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def test_the_map_bounds_are_the_game_world():
    assert BOUNDS == ((-10.0, -7.5), (10.0, 7.5))


def test_push_has_no_guide():
    assert block_guides(Block("push", params={"fx": 3, "fy": 2})) == ()


def test_pull_axis_y_is_the_line_y_equals_mx_plus_c():
    (line,) = block_guides(Block("pull", options={"axis": "y"}, params={"c": 1, "m": 0.5}))
    assert isinstance(line, GuideLine) and line.dashed
    assert _on_line(line, (0, 1)) and _on_line(line, (2, 2))
    assert _inside(line.start) and _inside(line.end)
    assert line.start == pytest.approx((-10.0, -4.0)) and line.end == pytest.approx((10.0, 6.0))


def test_pull_axis_x_is_the_line_x_equals_my_plus_c():
    (line,) = block_guides(Block("pull", options={"axis": "x"}, params={"c": 4, "m": -1}))
    assert _on_line(line, (4, 0)) and _on_line(line, (3, 1))
    ends = {tuple(round(v, 9) for v in line.start), tuple(round(v, 9) for v in line.end)}
    assert ends == {(-3.5, 7.5), (10.0, -6.0)}               # cut at the top and the right edge


def test_a_steep_pull_line_is_cut_at_the_top_and_bottom():
    (line,) = block_guides(Block("pull", options={"axis": "y"}, params={"c": 0, "m": 5}))
    assert _on_line(line, (0, 0)) and _on_line(line, (1, 5))
    assert sorted([line.start[1], line.end[1]]) == pytest.approx([-7.5, 7.5])
    assert sorted([line.start[0], line.end[0]]) == pytest.approx([-1.5, 1.5])


def test_a_line_off_the_map_has_no_guide():
    assert block_guides(Block("pull", options={"axis": "y"}, params={"c": 9})) == ()
    assert block_guides(Block("ramp", options={"var": "y"}, params={"c": -8})) == ()


@pytest.mark.parametrize("var, c, start, end", [
    ("x", 3, (3, -7.5), (3, 7.5)),
    ("y", -2.5, (-10, -2.5), (10, -2.5)),
])
def test_ramp_is_the_line_where_the_force_is_zero(var, c, start, end):
    (line,) = block_guides(Block("ramp", options={"var": var}, params={"c": c, "k": 2}))
    assert isinstance(line, GuideLine) and line.dashed
    assert {tuple(map(float, line.start)), tuple(map(float, line.end))} == {start, end}


@pytest.mark.parametrize("var, side, active, idle", [
    ("x", "above", (5, 0), (-5, 0)),
    ("x", "below", (-5, 0), (5, 0)),
    ("y", "above", (0, 4), (0, -4)),
    ("y", "below", (0, -4), (0, 4)),
])
def test_switch_shades_the_side_where_it_works(var, side, active, idle):
    guides = block_guides(Block("switch", options={"var": var, "side": side}, params={"c": 1}))
    region, line = guides                         # the shading under its line
    assert isinstance(region, GuideRegion) and isinstance(line, GuideLine) and line.dashed
    assert _contains(list(region.polygon), active) and not _contains(list(region.polygon), idle)
    assert all(_inside(p) for p in region.polygon)
    on = (1, 0) if var == "x" else (0, 1)
    assert _on_line(line, on)


def test_the_switch_region_is_the_whole_map_side():
    region, _line = block_guides(Block("switch", options={"var": "x", "side": "above"}, params={"c": 3}))
    xs = sorted({p[0] for p in region.polygon})
    ys = sorted({p[1] for p in region.polygon})
    assert xs == [3.0, 10.0] and ys == [-7.5, 7.5]


def test_a_switch_whose_side_is_off_the_map_shades_nothing():
    guides = block_guides(Block("switch", options={"var": "x", "side": "above"}, params={"c": 10}))
    assert not any(isinstance(g, GuideRegion) for g in guides)
    guides = block_guides(Block("switch", options={"var": "x", "side": "below"}, params={"c": 10}))
    region = next(g for g in guides if isinstance(g, GuideRegion))
    assert _contains(list(region.polygon), (0, 0))


@pytest.mark.parametrize("direction, sign", [("ccw", 1), ("cw", -1)])
def test_swirl_marks_its_center_and_turns_the_way_it_pushes(direction, sign):
    block = Block("swirl", options={"direction": direction}, params={"a": -4, "b": 2.4})
    center, turn = block_guides(block)
    assert isinstance(center, GuideCenter) and center.point == (-4.0, 2.4)
    assert isinstance(turn, GuideTurn) and turn.center == (-4.0, 2.4) and turn.radius > 0
    assert (turn.sweep > 0) == (sign > 0) and abs(turn.sweep) < 360
    # The arrow's tip points the way the field pushes there.
    end = math.radians(turn.start + turn.sweep)
    tip = (turn.center[0] + turn.radius * math.cos(end), turn.center[1] + turn.radius * math.sin(end))
    heading = (-math.sin(end) * sign, math.cos(end) * sign)
    d = 1 if direction == "ccw" else -1
    force = (-d * (tip[1] - 2.4), d * (tip[0] + 4))
    assert force[0] * heading[0] + force[1] * heading[1] > 0


def test_the_arc_end_points_are_on_its_circle():
    _center, turn = block_guides(Block("swirl", params={"a": 1, "b": -2}))
    for x, y in turn.points(12):
        assert math.dist((x, y), (1, -2)) == pytest.approx(turn.radius)
    assert len(turn.points(12)) == 12


def test_every_block_kind_and_option_gives_guides_without_error():
    from vector_drift.field_blocks import BLOCK_IDS, BLOCK_OPTIONS
    import itertools
    for kind in BLOCK_IDS:
        options = BLOCK_OPTIONS[kind]
        for values in itertools.product(*options.values()):
            block_guides(Block(kind, options=dict(zip(options, values))))


def test_the_geometry_needs_no_pygame():
    code = ("import sys, vector_drift.block_guides; "
            "sys.exit(1 if 'pygame' in sys.modules else 0)")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0

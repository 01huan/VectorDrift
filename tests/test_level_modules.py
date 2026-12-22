"""Tests for the procedural generation modules (level_modules)."""

import math
import os
import statistics
from collections import Counter

import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from vector_drift import config
from vector_drift.data import SHIPS, get_level
from vector_drift.level_modules import (
    GENERATORS,
    generate_layout,
)
from vector_drift.level_presets import RANDOM_HARD_PRESET, RANDOM_PRESET, RandomPreset
from vector_drift.level_validator import validate_level
from vector_drift.level_presets import RANDOM_LEVEL_ID
from vector_drift.physics import segment_hits_circle
from dataclasses import replace

TEMPLATES = {t.generator: t
             for t in (*RANDOM_PRESET.templates, *RANDOM_HARD_PRESET.templates)}

ALL_MODULES = ("corridor", "extreme_time", "wormhole_network", "maze",
               "switchback", "ring", "bomb")

# This local preset keeps the bomb module covered on its own, no matter which
# card holds the blast-door theme.
BOMB = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift Bomb",
    generator="bomb",
    time_limit=10.0,
    lives=4,
    target_radius=0.8,
    min_start_target_dist=10.0,
    num_hidden_points=0,
    num_obstacles_min=3,
    num_obstacles_max=6,
    num_direct_blockers=0,
    required_pickup_kinds=("shockwave",),
    pickup_groups=(("money", (1, 2), 0.5), ("life", (1, 1), 0.5)),
)
TEMPLATES["bomb"] = BOMB


def _module_layout(module, seed):
    template = TEMPLATES[module]
    preset = replace(template, templates=(), name=RANDOM_PRESET.name)
    return generate_layout(seed, preset)


def _validate(module, seed, **kwargs):
    template = TEMPLATES[module]
    preset = replace(template, templates=(), name=RANDOM_PRESET.name)
    layout = _module_layout(module, seed)
    args = dict(preset=preset, route=layout.route, segments=layout.segments,
                teleports=layout.teleports, walls=layout.walls,
                generator=layout.module, seed=seed, run_solver=False)
    args.update(kwargs)
    return layout, validate_level(layout.level, **args)


def test_known_modules_are_registered():
    assert set(GENERATORS) == set(ALL_MODULES)


def test_every_module_builds_a_valid_layout():
    for module in ALL_MODULES:
        for seed in (1, 7, 42):
            layout = _module_layout(module, seed)
            assert layout.module == module
            assert layout.level.id == RANDOM_LEVEL_ID
            assert layout.level.name == RANDOM_PRESET.name
            # The module must guarantee a route exists by construction.
            assert layout.segments or layout.route


def test_every_module_layout_validates():
    for module in ALL_MODULES:
        for seed in (1, 7, 42):
            layout, report = _validate(module, seed)
            assert report.ok, f"{module} seed {seed}: {[c.message for c in report.errors]}"
            assert report.generator == module


def test_layouts_are_deterministic_per_seed():
    for module in ALL_MODULES:
        a = _module_layout(module, 123)
        b = _module_layout(module, 123)
        assert a.level.start == b.level.start
        assert a.level.target_center == b.level.target_center
        assert [(o.center, o.radius) for o in a.level.obstacles] == \
               [(o.center, o.radius) for o in b.level.obstacles]
        assert [p.center for p in a.level.pickups] == [p.center for p in b.level.pickups]
        assert a.level.holes == b.level.holes


def test_wormhole_network_chains_teleports_across_gates():
    layout = _module_layout("wormhole_network", 5)
    holes = layout.level.holes
    assert len(holes) == TEMPLATES["wormhole_network"].num_holes
    assert len(layout.teleports) == len(holes)
    # Black holes are placed on the start side, white holes on the target side.
    start_x = layout.level.start[0]
    target_x = layout.level.target_center[0]
    direction = 1.0 if target_x > start_x else -1.0
    for hole in holes:
        if direction > 0:
            assert hole.black_center[0] < hole.white_center[0]
        else:
            assert hole.black_center[0] > hole.white_center[0]
    # The walls are reported for the validator's seal check.
    assert len(layout.walls) == len(holes)
    _, report = _validate("wormhole_network", 5)
    assert report.ok


def test_maze_entrance_and_exit_are_cell_centers():
    cell = 3.0
    layout = _module_layout("maze", 5)
    cols, rows = 6, 5
    x0, y0 = -cell * cols / 2, -cell * rows / 2

    def center(col, row):
        return (x0 + (col + 0.5) * cell, y0 + (row + 0.5) * cell)

    assert layout.level.start == pytest.approx(center(0, 0))
    assert layout.level.target_center == pytest.approx(center(cols - 1, rows - 1))
    route = layout.route
    # BFS path: every step is exactly one cell in one axis.
    for a, b in zip(route, route[1:]):
        assert math.dist(a, b) == pytest.approx(cell)
    _, report = _validate("maze", 5)
    assert report.ok


@pytest.mark.parametrize("seed", (1, 3, 5, 7, 42))
def test_switchback_walls_are_sealed_and_the_route_threads_their_gaps(seed):
    layout = _module_layout("switchback", seed)
    hull = SHIPS[layout.level.ship_id].hull_radius
    gaps = layout.route[1:-1]
    assert len(gaps) >= 2, "a switchback snakes through at least two walls"
    # The snake alternates sides of the corridor, and each gap clears the hull.
    assert all(ay * by < 0 for (_, ay), (_, by) in zip(gaps, gaps[1:]))
    assert all(abs(ay) >= 1.8 for _, ay in gaps)
    wall_rocks = []
    for wx, gap_y in gaps:
        wall = [ob for ob in layout.level.obstacles
                if abs(ob.center[0] - wx) < 1e-9]
        assert len(wall) >= 2, "each gap waypoint belongs to a wall"
        ys = sorted(ob.center[1] for ob in wall)
        # A wall is a sealed vertical line: no ship-sized hole between rocks.
        assert all(b - a <= 2 * (max(ob.radius for ob in wall) + hull)
                   for a, b in zip(ys, ys[1:]))
        # Sealed against a world edge: the nearest rock reaches it.
        edge = config.WORLD_HALF_H
        if abs(ys[0] + edge) < abs(ys[-1] - edge):
            edge = -edge
        nearest = min(wall, key=lambda ob: abs(ob.center[1] - edge))
        assert abs(nearest.center[1] - edge) <= nearest.radius + 1e-9, \
            "the wall must start on (or within one rock of) the world edge"
        # The gap is free and wide enough for the ship.
        assert all(abs(ob.center[1] - gap_y) > ob.radius + hull for ob in wall)
        wall_rocks.extend(wall)
    # The route flies through every gap without clipping a wall.
    for a, b in layout.segments:
        assert not any(segment_hits_circle(a, b, ob.center, ob.radius)
                       for ob in wall_rocks)
    _, report = _validate("switchback", seed)
    assert report.ok, f"switchback seed {seed}: {[c.message for c in report.errors]}"


@pytest.mark.parametrize("seed", (1, 5, 7, 42))
def test_ring_wraps_the_target_with_a_gated_circle(seed):
    layout = _module_layout("ring", seed)
    hull = SHIPS[layout.level.ship_id].hull_radius
    # The route may skirt the ring before entering the gate: it starts at the
    # ship, ends on the planet and goes through the gate on its last leg.
    start, gap, target = layout.route[0], layout.route[-2], layout.route[-1]
    assert target == layout.level.target_center
    assert math.dist(start, target) > math.dist(gap, target)
    ring_r, count = Counter(
        round(math.dist(target, ob.center), 2)
        for ob in layout.level.obstacles).most_common(1)[0]
    # Two gates can skip enough rocks that a small ring keeps only nine; the
    # chord check below is the real seal invariant, this is a sanity floor.
    assert count >= 8, "the ring must have at least eight rocks"
    bucket = [ob for ob in layout.level.obstacles
              if round(math.dist(target, ob.center), 2) == ring_r]
    # A stray obstacle may round onto the ring distance: keep the rocks that
    # share the ring's radius.
    rock_r = Counter(ob.radius for ob in bucket).most_common(1)[0][0]
    ring = [ob for ob in bucket if ob.radius == rock_r]
    assert len(ring) >= 8
    # The gate point is generated exactly on the ring (the route can enter);
    # the opening assertion below is the meaningful check.
    assert math.dist(gap, target) == pytest.approx(ring_r, abs=0.05)
    # The gate is a real opening: the nearest ring rock leaves the ship room.
    assert min(math.dist(gap, ob.center) for ob in ring) > rock_r + hull
    angles = sorted(math.atan2(ob.center[1] - target[1],
                               ob.center[0] - target[0]) for ob in ring)
    angular_gaps = [(b - a) % (2 * math.pi)
                    for a, b in zip(angles, angles[1:] + [angles[0] + 2 * math.pi])]
    step = statistics.median(angular_gaps)   # regular spacing; gates are wider
    wide = [g for g in angular_gaps if g > step * 1.5]
    assert 1 <= len(wide) <= 2, "one or two gates, no missing ring rocks"
    for angular_gap in angular_gaps:
        if angular_gap <= step * 1.5:        # a normal pair of neighbours
            chord = 2 * ring_r * math.sin(angular_gap / 2)
            assert chord <= 1.31, "consecutive ring rocks must stay sealed"
    _, report = _validate("ring", seed)
    assert report.ok, f"ring seed {seed}: {[c.message for c in report.errors]}"


def _direction(point, center):
    return math.atan2(point[1] - center[1], point[0] - center[0])


def _angle_gap(a, b):
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def test_the_ring_gate_is_placed_independently_of_the_start():
    """The gate used to sit on the start's side: a straight line through it."""
    separations = []
    for seed in range(16):
        layout = _module_layout("ring", seed)
        target = layout.level.target_center
        separations.append(_angle_gap(_direction(layout.route[0], target),
                                      _direction(layout.route[-2], target)))
    assert max(separations) > 2.5      # gates across the ring from the start
    assert min(separations) < 0.3      # and gates right next to it
    assert len({round(sep, 1) for sep in separations}) >= 6


@pytest.mark.parametrize("seed", range(8))
def test_the_blast_door_shockwave_always_blasts_the_ring(seed):
    from vector_drift.pickups import SHOCKWAVE_BLAST_RADIUS, obstacles_hit_by_blast

    layout = _module_layout("bomb", seed)
    start, shock, target = layout.route[0], layout.route[-2], layout.route[-1]
    ring_r = Counter(round(math.dist(target, ob.center), 2)
                     for ob in layout.level.obstacles).most_common(1)[0][0]
    # Both the ship and the shockwave stay outside the sealed ring (clear of
    # the rocks, not just of their center line).
    assert math.dist(start, target) > ring_r + 1.0
    assert math.dist(shock, target) > ring_r + 1.0
    # Whatever angle the shockwave was drawn at, its blast hits ring rocks.
    destroyed = obstacles_hit_by_blast(shock, SHOCKWAVE_BLAST_RADIUS,
                                       layout.level.obstacles)[1]
    assert destroyed


def test_the_blast_door_shockwave_is_not_always_on_the_start_target_line():
    offsets = []
    for seed in range(16):
        layout = _module_layout("bomb", seed)
        start, shock, target = layout.route[0], layout.route[-2], layout.route[-1]
        dist = math.dist(start, target) or 1.0
        ux, uy = (target[0] - start[0]) / dist, (target[1] - start[1]) / dist
        vx, vy = shock[0] - target[0], shock[1] - target[1]
        offsets.append(abs(vx * uy - vy * ux))
    assert max(offsets) > 3.0          # the old placement never went past 1.3


@pytest.mark.parametrize("seed", (5, 16, 55, 127))
def test_bomb_module_requires_a_shockwave(seed):
    layout = _module_layout("bomb", seed)
    shocks = [p for p in layout.level.pickups if p.kind == "shockwave"]
    assert shocks, "bomb level must place at least one shockwave"
    # The required shockwave sits outside the ring that seals the target.
    target = layout.level.target_center
    for shock in shocks:
        assert math.dist(shock.center, target) >= 4.0
    # The intended route collects it before entering the ring (the last leg
    # is the one that crosses the ring, by design).
    assert layout.segments[-2][1] == pytest.approx(shocks[0].center)
    assert layout.segments[-1][1] == pytest.approx(target)
    _, report = _validate("bomb", seed)
    assert report.ok
    # The ring is sealed: no plain path reaches the target, the shockwave is
    # the only door.  These seeds used to leave a ship-sized hole in the ring.
    seal = next(c for c in report.checks if c.name == "path_exists")
    assert seal.passed, f"bomb ring not sealed for seed {seed}"


@pytest.mark.parametrize("seed", (1, 5, 7))
def test_the_shipped_blast_door_theme_validates(seed):
    """The card's blast-door template, not only the local BOMB preset."""
    template = next(t for t in (*RANDOM_PRESET.templates, *RANDOM_HARD_PRESET.templates)
                    if t.generator == "bomb")
    preset = replace(template, templates=())
    layout = generate_layout(seed, preset)
    report = validate_level(layout.level, preset=preset, route=layout.route,
                            segments=layout.segments, teleports=layout.teleports,
                            walls=layout.walls, generator=layout.module,
                            seed=seed, run_solver=False)
    assert report.ok, [c.message for c in report.errors]


def test_extreme_time_route_winds_more_than_the_direct_line():
    layout = _module_layout("extreme_time", 5)
    direct = math.dist(layout.level.start, layout.level.target_center)
    winding = sum(math.dist(a, b) for a, b in layout.segments)
    assert winding > direct * 1.05
    _, report = _validate("extreme_time", 5)
    assert report.ok


def test_random_level_offers_every_module():
    from vector_drift.level_presets import (RANDOM_HARD_LEVEL_ID, RANDOM_HARD_PRESET,
                                            RANDOM_PRESET)
    for level_id, preset in ((RANDOM_LEVEL_ID, RANDOM_PRESET),
                             (RANDOM_HARD_LEVEL_ID, RANDOM_HARD_PRESET)):
        seen = set()
        for seed in range(40):
            _, report = generate_random_level_seeded(seed, level_id)
            # A merged level reports every screen's module.
            seen.update(report.metrics["modules"])
            assert report.ok
        # Each card offers exactly the themes of its own pool.
        assert seen == {t.generator for t in preset.templates}


def generate_random_level_seeded(seed, level_id=RANDOM_LEVEL_ID):
    from vector_drift.random_level import generate_random_level
    return generate_random_level(level_id, seed=seed, run_solver=False,
                                 return_report=True)


def test_unknown_module_is_rejected():
    preset = replace(TEMPLATES["corridor"], templates=(), generator="no_such_module")
    with pytest.raises(ValueError):
        generate_layout(1, preset)


def test_get_level_random_level_uses_generation():
    level = get_level(RANDOM_LEVEL_ID, seed=4242)
    assert level.id == RANDOM_LEVEL_ID
    assert level.obstacles is not None

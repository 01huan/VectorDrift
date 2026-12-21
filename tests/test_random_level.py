"""Tests for presets, rules, and the random level (extensibility)."""

import math
from dataclasses import replace

from vector_drift import config
from vector_drift.data import get_level
from vector_drift.level_presets import (
    RANDOM_HARD_LEVEL_ID,
    RANDOM_HARD_PRESET,
    RANDOM_LEVEL_ID,
    RANDOM_PRESET,
    RandomPreset,
    dynamic_ids,
    get_preset,
    is_dynamic_level,
    register_preset,
)
from vector_drift.physics import segment_hits_circle
from vector_drift.random_level import (
    OBSTACLE_RULES,
    generate_random_level,
    generate_with_corridor,
)


def _seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    t = 0.0 if denom <= 0 else ((p[0] - ax) * dx + (p[1] - ay) * dy) / denom
    t = max(0.0, min(1.0, t))
    return math.dist(p, (ax + dx * t, ay + dy * t))



def corridor_clearance(level, segments):
    """Largest corridor half-width the layout actually keeps (m)."""
    worst = float("inf")
    for ob in level.obstacles:
        gap = min(_seg_dist(ob.center, a, b) for a, b in segments)
        worst = min(worst, gap - ob.radius)
    return worst


def _screens(level):
    """Every screen of a level (one per merged template), as plain levels."""
    from vector_drift.data import section_count, section_level
    return [section_level(level, k) for k in range(section_count(level))]


def test_endpoints_keep_distance_L():
    # Each theme against its own minimum, not the pool's lowest one: a card
    # minimum would hide a corridor regression behind the ring's smaller L.
    for template in RANDOM_PRESET.templates:
        preset = replace(RANDOM_PRESET, templates=(template,), max_sections=1)
        for seed in range(5):
            level = generate_random_level(RANDOM_LEVEL_ID, seed=seed, preset=preset)
            assert (math.dist(level.start, level.target_center)
                    >= template.min_start_target_dist - 1e-9), (template.name, seed)


def test_the_measured_split_is_pinned():
    """The Easy/Hard assignment follows the measurements, not chance."""
    easy = {t.generator for t in RANDOM_PRESET.templates}
    hard = {t.generator for t in RANDOM_HARD_PRESET.templates}
    assert "ring" in easy                       # the most open theme measured
    assert {"switchback", "bomb"} <= hard       # Hard cluster, required shockwave


def test_obstacles_avoid_segments_not_infinite_lines():
    # A disc beyond a segment's endpoint must NOT count as blocking:
    # segment (not infinite line) vs circle keeps levels solvable yet dense.
    assert not segment_hits_circle((0, 0), (2, 0), (4, 0), 1.0)
    for seed in range(20):
        level, _, segments = generate_with_corridor(seed=seed)
        for ob in level.obstacles:
            assert not any(
                segment_hits_circle(a, b, ob.center, ob.radius) for a, b in segments
            )


def test_corridor_keeps_configured_clearance():
    for seed in range(20):
        level, _, segments = generate_with_corridor(seed=seed)
        assert corridor_clearance(level, segments) >= (
            min(t.corridor_clearance for t in RANDOM_PRESET.templates) - 1e-9
        )


def test_counts_radii_and_world_bounds():
    corridor_templates = [t for t in RANDOM_PRESET.templates if t.generator == "corridor"]
    for seed in range(20):
        level, report = generate_random_level(seed=seed, return_report=True)
        if report.generator == "corridor":
            assert any(
                template.num_obstacles_min <= len(level.obstacles) <= template.num_obstacles_max
                for template in corridor_templates
                if template.num_obstacles_min is not None
            )
        for ob in level.obstacles:
            x, y = ob.center
            # Obstacles may stick out past the world edge (like the fixed
            # levels' side-poking rocks) but must overlap the world.
            assert abs(x) < config.WORLD_HALF_W + ob.radius
            assert abs(y) < config.WORLD_HALF_H + ob.radius


def test_the_two_random_cards_are_labelled_and_numbered_easy_then_hard():
    from vector_drift.data import level_number

    assert RANDOM_PRESET.name == "Random Drift: Easy"
    assert RANDOM_HARD_PRESET.name == "Random Drift: Hard"
    assert level_number(RANDOM_LEVEL_ID) + 1 == level_number(RANDOM_HARD_LEVEL_ID)
    for level_id, preset in ((RANDOM_LEVEL_ID, RANDOM_PRESET),
                             (RANDOM_HARD_LEVEL_ID, RANDOM_HARD_PRESET)):
        level = generate_random_level(level_id, seed=3, run_solver=False)
        assert (level.id, level.name) == (level_id, preset.name)
        # Every screen comes from the card's own pool.
        pool = {(t.target_radius, t.time_limit) for t in preset.templates}
        assert all((screen.target_radius, screen.time_limit) in pool
                   for screen in _screens(level))


def test_both_random_cards_keep_the_opening_work_small_and_alike():
    """One opening must stay under a second: the work is capped and symmetric.

    Wall-clock time is machine-dependent, so the test pins the work itself:
    one small probe budget on every template, no solver probe (it is
    informational), three screens at most and a single attempt. Measured over
    1,000 seeds per card: Easy mean 0.08 s / max 0.32 s, Hard mean 0.17 s /
    max 0.47 s (0.53 s under load); none over a second
    (docs/level-design-notes.md).
    """
    assert RANDOM_PRESET.max_sections == RANDOM_HARD_PRESET.max_sections == 3
    for preset in (RANDOM_PRESET, RANDOM_HARD_PRESET):
        # One attempt: a retry would multiply the worst opening time.
        assert preset.validation.max_attempts == 1
        assert preset.validation.run_solver is False
        for template in preset.templates:
            profile = template.validation
            assert profile.require_solver_confirmed is False
            assert profile.run_solver is False
            assert profile.solver_particles <= 3
            assert profile.solver_simulations <= 3
            assert profile.solver_max_steps <= 120
            assert profile.trivial_field_max_steps <= 90


def test_same_seed_same_layout_via_get_level():
    a = get_level(RANDOM_LEVEL_ID, seed=123)
    b = get_level(RANDOM_LEVEL_ID, seed=123)
    assert a.start == b.start
    assert a.target_center == b.target_center
    assert [(o.center, o.radius) for o in a.obstacles] == [
        (o.center, o.radius) for o in b.obstacles
    ]


def test_level_spec_fields():
    level = generate_random_level(seed=7)
    assert level.id == RANDOM_PRESET.level_id
    assert level.name == RANDOM_PRESET.name
    screens = _screens(level)
    first = screens[0]
    # The level's own screen fields mirror its first screen, which comes
    # from one complete template.
    assert (level.ship_id, level.target_radius, level.time_limit) == \
        (first.ship_id, first.target_radius, first.time_limit)
    assert any(
        (first.ship_id, first.target_radius, first.time_limit)
        == (template.ship_id, template.target_radius, template.time_limit)
        for template in RANDOM_PRESET.templates
    )
    # The lives are shared by the whole run (one screen's budget).
    assert level.lives == screens[0].lives


def test_random_level_selects_one_complete_template_per_generation():
    templates = (
        RandomPreset(
            level_id=98,
            name="Pickup template",
            time_limit=11.0,
            lives=2,
            num_obstacles=0,
            num_hidden_points=1,
            num_direct_blockers=0,
            pickup_groups=(("life", 1, 0.1),),
        ),
        RandomPreset(
            level_id=98,
            name="Empty template",
            time_limit=17.0,
            lives=4,
            num_obstacles=1,
            num_hidden_points=1,
            num_direct_blockers=0,
            pickup_groups=(),
        ),
    )
    preset = RandomPreset(
        level_id=98,
        name="Multi-template level",
        templates=templates,
    )

    outcomes = set()
    for seed in range(20):
        level = generate_random_level(98, seed=seed, preset=preset)
        again = generate_random_level(98, seed=seed, preset=preset)
        assert level == again
        assert level.id == preset.level_id
        assert level.name == preset.name

        outcome = (
            level.time_limit,
            len(level.obstacles),
            tuple(p.kind for p in level.pickups),
        )
        outcomes.add(outcome)
        # Every screen (one per merged template) uses one complete template.
        for screen in _screens(level):
            if screen.time_limit == 11.0:        # the pickup template
                assert screen.obstacles == ()
                assert tuple(p.kind for p in screen.pickups) == ("life",)
            else:                                # the empty template
                assert screen.time_limit == 17.0
                assert len(screen.obstacles) == 1
                assert screen.pickups == ()

    assert outcomes == {(11.0, 0, ("life",)), (17.0, 1, ())}


# --- extensibility: presets / random level / custom rules -------------------

def test_dynamic_registry_contains_the_two_random_cards():
    assert dynamic_ids() == (RANDOM_LEVEL_ID, RANDOM_HARD_LEVEL_ID)
    assert not is_dynamic_level(8)
    assert is_dynamic_level(RANDOM_LEVEL_ID) and is_dynamic_level(RANDOM_HARD_LEVEL_ID)
    assert not is_dynamic_level(1)


def test_the_random_cards_come_right_after_the_last_campaign_level():
    """Not the last planned slot: the cards right after the fixed levels.

    Their ids stay RANDOM_LEVEL_ID / RANDOM_HARD_LEVEL_ID; only the numbers
    shown move along.
    """
    from vector_drift.data import LEVELS, all_levels, level_number

    assert level_number(RANDOM_LEVEL_ID) == len(LEVELS) + 1
    assert level_number(RANDOM_HARD_LEVEL_ID) == len(LEVELS) + 2
    assert [level.id for level in all_levels()][-2:] == [RANDOM_LEVEL_ID, RANDOM_HARD_LEVEL_ID]


def _card_templates():
    return [t for preset in (RANDOM_PRESET, RANDOM_HARD_PRESET) for t in preset.templates]


def test_random_level_contains_the_original_corridor_templates():
    generators = [t.generator for t in _card_templates()]
    assert generators.count("corridor") == 2
    assert set(generators) == {"corridor", "wormhole_network", "maze",
                               "extreme_time", "switchback", "ring", "bomb"}
    p7, p8 = [t for t in _card_templates() if t.generator == "corridor"]
    assert (p8.num_obstacles, p8.target_radius) != (p7.num_obstacles, p7.target_radius)
    lv8 = generate_random_level(RANDOM_LEVEL_ID, seed=7)
    assert lv8.id == RANDOM_LEVEL_ID
    assert lv8.name == RANDOM_PRESET.name


def test_random_level_ships_all_modules():
    generators = {t.generator for t in _card_templates()}
    assert generators == {"corridor", "wormhole_network", "maze",
                          "extreme_time", "switchback", "ring", "bomb"}


def test_the_blast_door_theme_sits_on_exactly_one_card():
    """The bomb module is back in the rotation, as the blast-door theme."""
    from vector_drift.level_modules import GENERATORS

    assert "bomb" in GENERATORS
    holders = [template
               for preset in (RANDOM_PRESET, RANDOM_HARD_PRESET)
               for template in preset.templates
               if template.generator == "bomb"]
    assert len(holders) == 1, "the blast door must be on exactly one card"
    assert holders[0].required_pickup_kinds == ("shockwave",)


def test_the_cards_share_no_template_and_each_new_theme_has_one_card():
    assert not set(RANDOM_PRESET.templates) & set(RANDOM_HARD_PRESET.templates)
    templates = _card_templates()
    for theme in ("switchback", "ring", "bomb"):
        assert sum(t.generator == theme for t in templates) == 1, \
            f"{theme} must exist exactly once across the two cards"


# --- pickups: every kind is used, and their number stays balanced -----------

def test_random_levels_use_every_kind_of_pickup():
    kinds = set()
    for level_id in (RANDOM_LEVEL_ID, RANDOM_HARD_LEVEL_ID):
        for seed in range(15):
            level = generate_random_level(level_id, seed=seed, run_solver=False)
            for screen in _screens(level):
                kinds.update(p.kind for p in screen.pickups)
    assert kinds == {"shockwave", "extratime", "shield", "life", "money",
                     "unbound"}


def test_random_levels_place_the_unbound_pickup():
    unbound = 0
    screens = 0
    for seed in range(30):
        level = generate_random_level(RANDOM_LEVEL_ID, seed=seed, run_solver=False)
        for screen in _screens(level):
            screens += 1
            unbound += any(p.kind == "unbound" for p in screen.pickups)
    assert screens, "no random screen was generated"
    assert unbound >= screens // 2, "the unbound pickup should be common"


def test_random_levels_keep_the_pickups_in_proportion_to_the_obstacles():
    """Too few pickups make a screen dull, too many make it trivial."""
    for seed in range(30):
        level = generate_random_level(RANDOM_LEVEL_ID, seed=seed, run_solver=False)
        for screen in _screens(level):
            assert screen.pickups, "a screen without any pickup is dull"
            assert len(screen.pickups) <= 12, "too many pickups in one screen"


def test_random_level_layout_respects_own_preset():
    preset = get_preset(RANDOM_LEVEL_ID)
    corridor = [t for t in preset.templates if t.generator == "corridor"]
    assert corridor
    for template in corridor:
        single_template_preset = replace(preset, templates=(template,))
        for seed in range(5):
            level, _, segments = generate_with_corridor(
                seed=seed, level_id=RANDOM_LEVEL_ID, preset=single_template_preset
            )
            assert template.num_obstacles_min <= len(level.obstacles) <= template.num_obstacles_max
            for ob in level.obstacles:
                assert template.obstacle_radius_min <= ob.radius <= template.obstacle_radius_max
                gap = min(_seg_dist(ob.center, a, b) for a, b in segments)
                assert gap - ob.radius >= template.corridor_clearance - 1e-9
            blockers = [o for o in level.obstacles
                        if segment_hits_circle(level.start, level.target_center,
                                               o.center, o.radius)]
            assert len(blockers) >= template.num_direct_blockers


def test_register_preset_rejects_something_that_is_not_a_preset():
    class _NotAPreset:
        level_id = 98

    try:
        register_preset(_NotAPreset())
    except TypeError:
        pass
    else:
        raise AssertionError("expected TypeError")
    # A rejected registration never shows up as a dynamic level.
    assert 98 not in dynamic_ids()
    assert not is_dynamic_level(98)


def test_custom_preset_and_extra_rule_without_core_edits():
    def forbid_top_half(ctx):
        return ctx.center[1] <= 0.0  # y <= 0 only

    custom = RandomPreset(level_id=99, name="Custom", num_obstacles=4,
                          num_direct_blockers=0, extra_rules=(forbid_top_half,))
    register_preset(custom)
    try:
        assert is_dynamic_level(99)
        level = get_level(99, seed=3)
        assert level.id == 99 and len(level.obstacles) == 4
        assert all(o.center[1] <= 0.0 + 1e-9 for o in level.obstacles)
        # Rule pipeline is data: num_direct_blockers=0 disables the blocker rule.
        assert len(OBSTACLE_RULES) == 4
    finally:
        from vector_drift.level_presets import PRESETS
        PRESETS.pop(99, None)
    assert not is_dynamic_level(99)

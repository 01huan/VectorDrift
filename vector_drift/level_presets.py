"""Random-level presets and their optional complete generation templates.

A preset is one complete generation configuration (obstacles, pickups, time
limit, ...).  A preset with ``templates`` is a *pool*: every random level
picks templates from it (as many as ``max_sections`` allows; a theme repeats
only when ``repeat_themes`` is set and the pool is smaller than the draw) and
merges one generated layout per template into a single multi-screen level
(see level_merge.py); ``max_sections`` caps how many screens a level may have.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

# The random level's id is its identity in saves (best time, achievements,
# replays) and never changes. Where it is shown is a separate number:
# data.level_number puts it right after the last campaign level, so adding a
# campaign level moves its number along without handing the new level its
# saves. Fixed ids count up from 1 and editor ids start at 1000, so 998 and
# 999 are free.
RANDOM_LEVEL_ID = 999
# The second random card: same generators, a harder pool of templates. Its id
# stays below the editor range (1000+), next to the original card.
RANDOM_HARD_LEVEL_ID = 998
# Card order on the level select: the easy card first, then the hard one.
# dynamic_ids() returns this order, then any other registered dynamic id.
RANDOM_LEVEL_IDS = (RANDOM_LEVEL_ID, RANDOM_HARD_LEVEL_ID)
# Layout version of the generated random levels, saved with replays: 1 is the
# original single pool (five themes, up to three screens), 2 the two cards
# (999 Easy, 998 Hard, distinct themes only), 3 the two cards with repeated
# themes allowed (both can fill three screens), 4 the expanded pools
# (switchback, ring and blast door themes added), 5 the ring gate and the
# blast-door shockwave placed randomly around the ring instead of on the
# start -> target line.  Bump it whenever a change would make an old seed
# build a different map (a new pool, a template edit, a screen cap, a
# generator change).  The frozen pools keep a version's template data, not the
# generator code: a replay recorded before a generator change can still
# rebuild a different map.
RANDOM_PRESET_VERSION = 5
# Note: the base fields of a card preset (time_limit, lives, target_radius)
# are only the lobby's starting tuning values -- the template chosen for a
# screen overrides them during generation.


@dataclass(frozen=True)
class ValidationProfile:
    """Difficulty heuristics and validator settings for one level template.

    The validator runs fast geometric checks unconditionally, and optionally a
    short AI Solver probe that confirms a non-trivial solution exists under the
    formal physics.  ``require_solver_confirmed=False`` (the default) treats the
    probe as informational: the corridor/maze/ring construction guarantees a
    path, so a failed probe never rejects a level -- set it to ``True`` (or
    pass ``require_solver=True`` to ``generate_random_level``) to make the
    generator retry until the probe succeeds.
    """

    # AI Solver probe.
    run_solver: bool = True
    solver_template: str = "general_poly"
    solver_particles: int = 10
    solver_simulations: int = 16
    solver_max_steps: int | None = 480       # 4 s of flight is plenty to confirm
    require_solver_confirmed: bool = False
    max_attempts: int = 6                    # generation attempts before accepting
    # Difficulty heuristics (warnings/infos, never hard failures).
    reference_speed: float = 6.0             # m/s used for the route-time estimate
    max_route_time_fraction: float = 0.95    # estimated route time vs limit
    min_route_time_fraction: float = 0.05
    max_obstacle_density: float | None = None  # obstacles per m^2 (None = no check)
    trivial_field_max_steps: int = 600       # flight cap of the "too easy" probe


@dataclass(frozen=True)
class RandomPreset:
    """All tunables for one dynamic random level.

    ``templates`` can hold complete RandomPreset configurations. When present,
    generation chooses one configuration and uses it for the whole level.
    Without templates, this preset itself remains the generation config.
    """

    level_id: int
    name: str
    ship_id: str = "ship01"
    time_limit: float = 10.0
    lives: int = 5
    target_radius: float = 1.0
    min_start_target_dist: float = 10.0
    num_hidden_points: int = 7
    # Obstacle count: fixed (num_obstacles) by default, or random in
    # [num_obstacles_min, num_obstacles_max] when either bound is given.
    num_obstacles: int = 10
    num_obstacles_min: int | None = None
    num_obstacles_max: int | None = None
    obstacle_radius_min: float = 0.5
    obstacle_radius_max: float = 1.4
    corridor_clearance: float = 0.9
    start_clearance: float = 1.0
    target_clearance: float = 1.0
    min_obstacle_gap: float = 0.3
    edge_margin: float = 0.5
    endpoint_margin: float = 1.0
    hidden_margin: float = 0.5
    max_endpoint_attempts: int = 100
    max_place_attempts: int = 500
    max_level_attempts: int = 10
    num_direct_blockers: int = 1
    obstacle_kind: str = "bumper"
    restitution: float = 1.0
    # Random pickups live HERE (not in code): one (kind, count, radius)
    # group per pickup type. () = no pickups at all. Adding a new pickup
    # to random levels = appending one tuple here.
    pickup_groups: tuple = ()
    pickup_corridor_max: float = 0.6  # must sit ON the route (m from corridor)
    num_holes: int = 0
    num_wormholes: int = 0
    num_portals: int = 0
    templates: tuple[RandomPreset, ...] = ()
    # How many screens (generated levels) one random level may be merged from.
    # 1 = one screen (no checkpoint); the shipped cards use 3 (four themes
    # each, so three distinct screens are possible).  level_merge samples
    # distinct themes unless repeat_themes lets it draw one twice.
    max_sections: int = 3
    # Allow the same theme on two screens when max_sections asks for more
    # screens than the pool has themes (a card with fewer themes than screens
    # fills every screen).  False keeps the classic cap at the theme count.
    repeat_themes: bool = False
    card_blurb: str = "New maze every visit"
    extra_rules: tuple = field(default=(), compare=False, repr=False)
    # Which generation module builds this template (see level_modules.py).
    generator: str = "corridor"
    # Pickups the level REQUIRES (must be present and reachable); the bomb
    # module marks its shockwave this way.
    required_pickup_kinds: tuple = ()
    # Difficulty heuristics + validator settings.
    validation: ValidationProfile = ValidationProfile()

    def __post_init__(self):
        if any(not isinstance(template, RandomPreset) for template in self.templates):
            raise TypeError("preset.templates must contain RandomPreset instances")
        if any(template.templates for template in self.templates):
            raise ValueError("random-level templates cannot contain nested templates")


_RANDOM_TEMPLATE_1 = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift I",
    ship_id="ship01",
    time_limit=10.0,
    lives=5,
    target_radius=1.0,
    min_start_target_dist=10.0,
    num_hidden_points=7,
    num_obstacles=10,
    num_obstacles_min=5,
    num_obstacles_max=20,
    obstacle_radius_min=0.5,
    obstacle_radius_max=1.4,
    corridor_clearance=0.9,
    start_clearance=1.0,
    target_clearance=1.0,
    min_obstacle_gap=0.3,
    edge_margin=0.5,
    endpoint_margin=1.0,
    hidden_margin=0.5,
    max_endpoint_attempts=100,
    max_place_attempts=500,
    max_level_attempts=10,
    num_direct_blockers=1,
    pickup_groups=(("money", (1, 3), 0.5), ("extratime", (1, 2), 0.5),
                   ("life", (1, 1), 0.5), ("unbound", (1, 1), 0.5)),
    num_holes=2,
    card_blurb="New maze every visit",
)


_RANDOM_TEMPLATE_2 = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift II",
    time_limit=12.0,
    lives=3,
    target_radius=0.8,
    min_start_target_dist=12.0,
    num_hidden_points=4,
    num_obstacles=14,
    num_obstacles_min=10,
    num_obstacles_max=18,
    obstacle_radius_min=0.4,
    obstacle_radius_max=1.0,
    corridor_clearance=0.7,
    start_clearance=1.2,
    target_clearance=1.2,
    min_obstacle_gap=0.4,
    num_direct_blockers=2,
    pickup_groups=(("money", (1, 2), 0.5), ("extratime", (1, 2), 0.5),
                   ("shield", (1, 1), 0.5), ("shockwave", (1, 2), 0.5),
                   ("life", (1, 1), 0.5), ("unbound", (1, 1), 0.5)),
    card_blurb="Denser maze, smaller target; shockwaves, extratime and shields",
)

_RANDOM_WORMHOLE = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift III",
    generator="wormhole_network",
    time_limit=12.0,
    lives=4,
    target_radius=0.9,
    min_start_target_dist=14.0,
    num_hidden_points=0,
    num_obstacles=4,
    num_obstacles_min=3,
    num_obstacles_max=6,
    obstacle_radius_min=0.5,
    obstacle_radius_max=1.0,
    corridor_clearance=1.1,
    min_obstacle_gap=0.4,
    num_direct_blockers=0,
    num_holes=3,
    # The sealed gates leave little room on the flight legs, so the pickups
    # may sit a little further off the route than in the other themes.
    pickup_corridor_max=1.0,
    pickup_groups=(("money", (1, 2), 0.5), ("life", (1, 1), 0.5),
                   ("unbound", (1, 1), 0.5)),
    card_blurb="Wormhole gates: chain the black holes through sealed sectors",
)

_RANDOM_MAZE = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift IV",
    generator="maze",
    time_limit=15.0,
    lives=5,
    target_radius=0.9,
    min_start_target_dist=10.0,
    num_hidden_points=0,
    num_obstacles=0,
    num_direct_blockers=0,
    pickup_groups=(("money", (2, 4), 0.5), ("extratime", (1, 1), 0.5),
                   ("life", (1, 1), 0.5), ("unbound", (1, 1), 0.5)),
    # The maze's 15 s limit makes a full PSO probe expensive and rarely
    # informative; use a cheaper one (the BFS route still guarantees a path).
    validation=ValidationProfile(solver_particles=8, solver_simulations=8,
                                 solver_max_steps=360),
    card_blurb="A sealed maze; find the hidden route to the planet",
)

_RANDOM_EXTREME_TIME = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift V",
    generator="extreme_time",
    time_limit=0.50,
    lives=2,
    target_radius=0.9,
    min_start_target_dist=10.0,
    num_hidden_points=5,
    num_obstacles=9,
    num_obstacles_min=6,
    num_obstacles_max=20,
    obstacle_radius_min=0.45,
    obstacle_radius_max=0.9,
    corridor_clearance=0.7,
    min_obstacle_gap=0.3,
    num_direct_blockers=0,
    pickup_groups=(("extratime", (1, 2), 0.5), ("money", (1, 1), 0.5),
                   ("unbound", (1, 1), 0.5)),
    card_blurb="Extreme time: a fast slalom against the clock",
)

_RANDOM_SWITCHBACK = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift VI",
    generator="switchback",
    time_limit=14.0,
    lives=5,
    target_radius=0.9,
    min_start_target_dist=14.0,
    num_hidden_points=0,
    num_obstacles=5,
    num_obstacles_min=2,
    num_obstacles_max=8,
    obstacle_radius_min=0.5,
    obstacle_radius_max=1.0,
    corridor_clearance=1.0,
    min_obstacle_gap=0.4,
    num_direct_blockers=0,
    pickup_groups=(("money", (1, 3), 0.5), ("extratime", (1, 1), 0.5),
                   ("shield", (1, 1), 0.5), ("life", (1, 1), 0.5),
                   ("unbound", (1, 1), 0.5)),
    card_blurb="A snake of walls: thread every gap",
)

_RANDOM_RING = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift VII",
    generator="ring",
    time_limit=12.0,
    lives=4,
    target_radius=0.9,
    min_start_target_dist=8.0,
    num_hidden_points=0,
    num_obstacles=5,
    num_obstacles_min=2,
    num_obstacles_max=8,
    obstacle_radius_min=0.5,
    obstacle_radius_max=1.0,
    corridor_clearance=0.9,
    min_obstacle_gap=0.4,
    num_direct_blockers=0,
    pickup_groups=(("money", (1, 3), 0.5), ("extratime", (1, 1), 0.5),
                   ("shield", (1, 1), 0.5), ("life", (1, 1), 0.5),
                   ("unbound", (1, 1), 0.5)),
    card_blurb="The planet wears a ring: find its gate",
)

_RANDOM_BLAST_DOOR = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift VIII",
    generator="bomb",
    time_limit=12.0,
    lives=4,
    target_radius=0.8,
    min_start_target_dist=10.0,
    num_hidden_points=0,
    num_obstacles=4,
    num_obstacles_min=2,
    num_obstacles_max=6,
    obstacle_radius_min=0.5,
    obstacle_radius_max=1.0,
    num_direct_blockers=0,
    required_pickup_kinds=("shockwave",),
    pickup_groups=(("money", (1, 2), 0.5), ("extratime", (1, 1), 0.5),
                   ("life", (1, 1), 0.5)),
    card_blurb="Blast the ring open, then fly in",
)

# The two random cards split the template pool by measured difficulty.  The
# fixed-level measurement (tools/measure_random_level.py) counts how many
# simple answers arrive on each theme; the pooled rates of the four-seed run
# (docs/level-design-notes.md has the table and the intervals), constant
# pushes / random single blocks, are: open corridor 3.29 / 2.47 %, dense
# corridor 2.57 / 0.88 %, extreme time 0.00 / 0.23 %, wormhole 0.94 / 0.93 %,
# maze 0.37 / 0.62 %, switchback 0.12 / 0.17 %, ring 2.04 / 4.02 % and blast
# door 0.85 / 0.33 %.
#
# Arrival alone would call extreme time the hardest, but a short clock only
# filters weak answers: the attraction family (1x-32x) reaches every
# extreme-time screen (5 of 5 seeds).  At the cards' short probe cap no such
# field passes a maze or wormhole screen (a wormhole screen can be passed at
# the campaign's longer cap, but needs seconds of flight).  The rule is: Hard
# needs the Hard cluster (constant pushes <= ~1.2 % and random single <=
# ~1.0 %) AND a probe that does not easily confirm the theme; Easy is a theme
# whose simple answers arrive often, or whose attraction probe passes easily.
# One exception overrides the rates: a theme that requires a key pickup is
# Hard, because no answer can reach the target without it.  So Easy keeps the
# two corridors, the extreme clock and the ring (now in the Easy corridor
# band: its gate is placed at random instead of facing the start), and Hard
# keeps the sealed maze, the wormhole network, the switchback (Hard cluster;
# the 120-step card probe confirmed 0 of 5 screens) and the blast door (now
# measured in the Hard cluster as well, and its shockwave is a required key
# element).  The split is data: move a template between the tuples to
# rebalance.
#
# The validation knobs are shared by every card template.  The AI Solver probe
# is OFF on the cards: it is informational (require_solver_confirmed is False)
# and changes no level, so it would only cost opening time.  The trivial-field
# probe (a warning) is capped short and a single generation attempt bounds the
# worst case; together this keeps an opening well under a second.
_CARD_PROBE = ValidationProfile(run_solver=False,
                                solver_particles=3, solver_simulations=3,
                                solver_max_steps=120, trivial_field_max_steps=90,
                                max_attempts=1)
_EASY_TEMPLATES = (replace(_RANDOM_TEMPLATE_1, validation=_CARD_PROBE),
                   replace(_RANDOM_TEMPLATE_2, validation=_CARD_PROBE),
                   replace(_RANDOM_EXTREME_TIME, validation=_CARD_PROBE))
_HARD_TEMPLATES = (replace(_RANDOM_MAZE, validation=_CARD_PROBE),
                   replace(_RANDOM_WORMHOLE, validation=_CARD_PROBE))

RANDOM_PRESET = replace(
    _RANDOM_TEMPLATE_1,
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift: Easy",  # the card name; templates carry their own flavour names
    templates=_EASY_TEMPLATES,
    max_sections=3,
    repeat_themes=True,
    validation=_CARD_PROBE,
    card_blurb="Open corridors, fast clocks",
)

RANDOM_HARD_PRESET = replace(
    _RANDOM_TEMPLATE_2,
    level_id=RANDOM_HARD_LEVEL_ID,
    name="Random Drift: Hard",
    templates=_HARD_TEMPLATES,
    max_sections=3,
    repeat_themes=True,
    validation=_CARD_PROBE,
    card_blurb="Sealed maze, wormhole gates",
)

# The cards of the past layout versions, exactly as they shipped: frozen here
# BEFORE the pools grow below, so a saved replay of that version still rebuilds
# its original map.  Version 2 drew distinct themes only; version 3 allowed a
# repeated theme to fill three screens.
_VERSION_2_CARDS = {
    RANDOM_LEVEL_ID: replace(RANDOM_PRESET, repeat_themes=False),
    RANDOM_HARD_LEVEL_ID: replace(RANDOM_HARD_PRESET, repeat_themes=False),
}
_VERSION_3_CARDS = {
    RANDOM_LEVEL_ID: RANDOM_PRESET,
    RANDOM_HARD_LEVEL_ID: RANDOM_HARD_PRESET,
}

# Version 4: the measured split.  Ring joins Easy; switchback and the blast
# door join Hard (the numbers and the reasons are in the comment above
# _CARD_PROBE).  The blurbs are updated here, after the frozen snapshots.
_EASY_TEMPLATES += (replace(_RANDOM_RING, validation=_CARD_PROBE),)
_HARD_TEMPLATES += (replace(_RANDOM_SWITCHBACK, validation=_CARD_PROBE),
                    replace(_RANDOM_BLAST_DOOR, validation=_CARD_PROBE))
RANDOM_PRESET = replace(RANDOM_PRESET, templates=_EASY_TEMPLATES,
                        card_blurb="Open corridors, fast clocks, ring gates")
RANDOM_HARD_PRESET = replace(
    RANDOM_HARD_PRESET, templates=_HARD_TEMPLATES,
    card_blurb="Sealed maze, wormhole gates, switchbacks, blast doors")

# Version 4 as it shipped, before the ring/blast-door placement change: frozen
# so a saved replay of that version still resolves to its own pool.
_VERSION_4_CARDS = {
    RANDOM_LEVEL_ID: RANDOM_PRESET,
    RANDOM_HARD_LEVEL_ID: RANDOM_HARD_PRESET,
}

PRESETS = {RANDOM_LEVEL_ID: RANDOM_PRESET, RANDOM_HARD_LEVEL_ID: RANDOM_HARD_PRESET}

# The pool version 1 generated from: kept ONLY to rebuild old replays (see
# ReplayRecord.random_version).  It is not registered, so it never shows as a
# card, and its five templates are the original objects, in the original order.
LEGACY_RANDOM_PRESET = replace(
    _RANDOM_TEMPLATE_2,
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift",
    templates=(_RANDOM_TEMPLATE_1, _RANDOM_TEMPLATE_2, _RANDOM_WORMHOLE,
               _RANDOM_MAZE, _RANDOM_EXTREME_TIME),
    max_sections=3,
)


def _frozen_pool(cards, version, level_id):
    """The card of an old layout version for ``level_id`` (only 999 and 998).

    An unknown id raises ValueError instead of silently returning another
    card: a replay must never be shown a map that is not the recorded one.
    """
    preset = cards.get(level_id)
    if preset is None:
        raise ValueError(f"version {version} has no random card {level_id!r}")
    return replace(preset, level_id=level_id)


# Old pools, by the layout version that generated them.  A saved replay of an
# old version is rebuilt from here, so a pool must be added BEFORE
# RANDOM_PRESET_VERSION is bumped: the entry freezes how that version built its
# maps (versions 2 and 3 keep the cards as they were before the pools grew).
_OLD_RANDOM_POOLS = {
    1: lambda level_id: replace(LEGACY_RANDOM_PRESET, level_id=level_id),
    2: lambda level_id: _frozen_pool(_VERSION_2_CARDS, 2, level_id),
    3: lambda level_id: _frozen_pool(_VERSION_3_CARDS, 3, level_id),
    4: lambda level_id: _frozen_pool(_VERSION_4_CARDS, 4, level_id),
}


def random_preset_for_version(version, level_id=RANDOM_LEVEL_ID):
    """The pool a saved replay was built with, or None for the current cards.

    A missing version only happens in old saves, which were all generated by
    pool version 1.  A version that is newer than this build, or older but
    missing from ``_OLD_RANDOM_POOLS``, or unreadable, raises ValueError: the
    replay viewer then shows no map rather than a map that is not the recorded
    one.
    """
    if version is None:
        version = 1                   # only old saves lack the field
    if isinstance(version, bool) or not isinstance(version, int):
        raise ValueError(f"unreadable random pool version {version!r}")
    if version == RANDOM_PRESET_VERSION:
        return None
    resolver = _OLD_RANDOM_POOLS.get(version)
    if resolver is None:
        raise ValueError(f"no saved random pool for replay version {version}")
    return resolver(level_id)


def get_preset(level_id):
    preset = PRESETS.get(level_id)
    if not isinstance(preset, RandomPreset):
        raise KeyError(f"Unknown random preset {level_id}")
    return preset


def register_preset(preset):
    if not isinstance(preset, RandomPreset):
        raise TypeError("preset must be a RandomPreset")
    if not isinstance(preset.level_id, int):
        raise TypeError("preset.level_id must be int")
    PRESETS[preset.level_id] = preset
    return preset


def is_dynamic_level(level_id):
    return isinstance(PRESETS.get(level_id), RandomPreset)


# What a LAN Match host may tune on a generated map.  The values travel with
# the map choice, so every machine rebuilds the same preset; the bounds keep a
# hostile or buggy peer from asking for an unplayable level.
RANDOM_SETTING_BOUNDS = {
    "sections": (1, 3),
    "time_limit": (5.0, 30.0),
    "lives": (1, 9),
    "target_radius": (0.5, 2.0),
}


def sanitize_random_settings(data):
    """Validated random-level settings from the wire (None when empty).

    Every end runs this on the same data, so the sanitized result is what has
    to be deterministic - unknown keys are dropped, numbers clamped.
    """
    if not isinstance(data, dict):
        return None
    out = {}
    templates = data.get("templates")
    if isinstance(templates, (list, tuple)):
        indices = sorted({index for index in templates
                          if isinstance(index, int) and not isinstance(index, bool)
                          and index >= 0})
        if indices:
            out["templates"] = indices
    for key, (low, high) in RANDOM_SETTING_BOUNDS.items():
        value = data.get(key)
        if isinstance(value, bool):
            continue
        try:
            value = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(value):
            continue
        value = max(low, min(high, value))
        out[key] = int(round(value)) if key in ("sections", "lives") else value
    return out or None


def adjusted_preset(preset, settings):
    """``preset`` with a host's tuned templates and parameters applied.

    Overrides go on each template (the template is the generation config once
    the pool picked one), and ``templates`` filters the pool by index.  Both
    ends of a match call this with the same base preset and settings, so they
    generate the same level from the same seed.
    """
    settings = sanitize_random_settings(settings) or {}
    overrides = {key: settings[key] for key in ("time_limit", "lives", "target_radius")
                 if key in settings}
    max_sections = int(settings.get("sections", preset.max_sections))
    templates = tuple(getattr(preset, "templates", ()) or ())
    if not templates:
        return replace(preset, max_sections=max_sections, **overrides)
    wanted = settings.get("templates")
    chosen = (templates if wanted is None
              else tuple(t for i, t in enumerate(templates) if i in wanted))
    chosen = chosen or templates
    if overrides:
        chosen = tuple(replace(template, **overrides) for template in chosen)
    return replace(preset, templates=chosen, max_sections=max_sections)


def random_settings_defaults(preset):
    """The settings a picker starts from for ``preset`` (every template)."""
    return {
        "templates": list(range(len(getattr(preset, "templates", ()) or ()))),
        "sections": int(preset.max_sections),
        "time_limit": float(preset.time_limit),
        "lives": int(preset.lives),
        "target_radius": float(preset.target_radius),
    }


def dynamic_ids():
    """Ids that get_level() can generate, in display order.

    The two Random Drift cards come first, easy before hard; any other
    registered dynamic preset follows in ascending id order.
    """
    ordered = [k for k in RANDOM_LEVEL_IDS
               if isinstance(PRESETS.get(k), RandomPreset)]
    extra = sorted(k for k, preset in PRESETS.items()
                   if isinstance(k, int) and isinstance(preset, RandomPreset)
                   and k not in ordered)
    return tuple(ordered + extra)

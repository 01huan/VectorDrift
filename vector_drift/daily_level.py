"""Daily challenge: one generated map per day, the same for every player.

The map is built answer first: pick a simple force field, fly it on an
empty map, take a point of its path as the target and only then place the
rocks outside that path. So every daily map is solvable by construction and
the chosen force field is its reference answer.

Generation is decided by the day alone: it fixes the generator version
(daily_generator_version) and the seed, so a day has the same map on every
computer. It only uses a ``random.Random(seed)`` and the game's own Flight
with config.DT. No global ``random``, clock or ``hash()``.

Pure logic: no Session, pygame or drawing.
"""

import functools
import logging
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from . import config
from .daily_blocks import blocks_for_field
from .data import SHIPS, LevelSpec, ObstacleSpec, PickupSpec
from .expr_parser import parse_expression
from .field_blocks import Block, compose
from .physics import Flight, ForceField, Outcome
from .physics_core import segment_hits_circle
from .pickups import discs_overlap

log = logging.getLogger(__name__)

DAILY_LEVEL_NAME = "Daily Challenge"
DAILY_SHIP = SHIPS["daybreak"]     # the daily challenge's own ship (same physics as the others)
TARGET_RADIUS = 1.0                 # same as the fixed levels
COIN_RADIUS = 0.45                  # same as the fixed levels

# Fixed offset, not zoneinfo: Windows without tzdata has no "Asia/Taipei",
# and Taiwan has no daylight saving time.
DAILY_TIMEZONE = timezone(timedelta(hours=config.DAILY_UTC_OFFSET_HOURS))


def daily_today(now=None):
    """Today's date in the daily-challenge time zone (UTC+8).

    ``now`` is an aware datetime (for tests); default is the current time.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    return now.astimezone(DAILY_TIMEZONE).date()


def is_daily_level(level_id):
    """True for the daily challenge's level id."""
    return level_id == config.DAILY_LEVEL_ID


def daily_generator_version(day):
    """The generator version that builds ``day``'s map: 2 from config.DAILY_V2_FROM on, else 1.

    The day alone decides, so the maps of the days before the switch, their
    records and their replays stay what they were.
    """
    return 1 if day < date.fromisoformat(config.DAILY_V2_FROM) else 2


def daily_seed(day):
    """Seed of ``day``'s map: YYYYMMDD * 100 + the day's generator version."""
    return (day.year * 10000 + day.month * 100 + day.day) * 100 + daily_generator_version(day)


# --- Force field templates ---------------------------------------------------
# Every reference answer is linear: Fx = a + b*x + c*y, Fy = d + e*x + f*y,
# with "nice" coefficients only. A template fixes which terms exist and
# which of them must be non-zero (constant terms a and d may be 0).
NONZERO_COEFFS = (-3, -2, -1, -0.5, 0.5, 1, 2, 3)
CONSTANT_TERMS = (-3, -2, -1, -0.5, 0, 0.5, 1, 2, 3)
_NEGATIVE = tuple(v for v in NONZERO_COEFFS if v < 0)


def _swing(rng):
    """Fx = a, Fy = d + f*y (f < 0): an up-and-down swing while drifting."""
    a, d, f = rng.choice(CONSTANT_TERMS), rng.choice(CONSTANT_TERMS), rng.choice(_NEGATIVE)
    return a, 0, 0, d, 0, f


def _side_swing(rng):
    """Fx = a + b*x (b < 0), Fy = d: a left-right swing."""
    a, b, d = rng.choice(CONSTANT_TERMS), rng.choice(_NEGATIVE), rng.choice(CONSTANT_TERMS)
    return a, b, 0, d, 0, 0


def _parabola(rng):
    """Fx = a, Fy = d + e*x (e != 0)."""
    a, d, e = rng.choice(CONSTANT_TERMS), rng.choice(CONSTANT_TERMS), rng.choice(NONZERO_COEFFS)
    return a, 0, 0, d, e, 0


def _rotation(rng):
    """Fx = a + c*y, Fy = d + e*x (c and e of opposite signs)."""
    a, d = rng.choice(CONSTANT_TERMS), rng.choice(CONSTANT_TERMS)
    c = rng.choice(NONZERO_COEFFS)
    e = rng.choice(tuple(v for v in NONZERO_COEFFS if v * c < 0))
    return a, 0, c, d, e, 0


def _two_axis(rng):
    """Fx = a + b*x, Fy = d + f*y (b, f != 0, any sign)."""
    a, b = rng.choice(CONSTANT_TERMS), rng.choice(NONZERO_COEFFS)
    d, f = rng.choice(CONSTANT_TERMS), rng.choice(NONZERO_COEFFS)
    return a, b, 0, d, 0, f


# Ordered (rng.choice needs a stable order): name -> coefficient picker.
TEMPLATES = {
    "swing": _swing,
    "side_swing": _side_swing,
    "parabola": _parabola,
    "rotation": _rotation,
    "two_axis": _two_axis,
}


def _number(value):
    """A coefficient as typed: 2 not 2.0, 0.5 not .5."""
    return f"{value:g}"


def format_linear(const, x_coeff, y_coeff):
    """``const + x_coeff*x + y_coeff*y`` the way a player types it.

    Variable terms first, then the constant; 0 terms and coefficient 1 are
    left out; implicit multiplication (``0.5x``); a lone 0 is ``"0"``.
    """
    terms = [(value, name) for value, name in ((x_coeff, "x"), (y_coeff, "y"), (const, ""))
             if value != 0]
    if not terms:
        return "0"
    text = ""
    for i, (value, name) in enumerate(terms):
        size = abs(value)
        body = name if name and size == 1 else _number(size) + name
        if i == 0:
            text = ("-" if value < 0 else "") + body
        else:
            text += (" - " if value < 0 else " + ") + body
    return text


@dataclass(frozen=True)
class DailyField:
    """A reference answer: ``coeffs`` = (a, b, c, d, e, f) and its typed form.

    An answer made of field blocks carries them in ``blocks`` (and has no
    coeffs); without them daily_blocks works them out from the coeffs.
    """

    template: str
    coeffs: tuple
    fx: str
    fy: str
    blocks: tuple = ()

    @functools.lru_cache(maxsize=64)
    def force_field(self):
        """The field exactly as the game builds it from the typed answer.

        Memoized: the same reference answer is built once per generation
        attempt and flown again in the final acceptance check, and
        ``parse_expression`` is itself memoized now.
        """
        return ForceField.from_exprs(parse_expression(self.fx), parse_expression(self.fy))


def _linear_field(template, coeffs):
    """The linear answer with ``coeffs`` = (a, b, c, d, e, f), written as a player types it."""
    a, b, c, d, e, f = coeffs
    return DailyField(template=template, coeffs=(a, b, c, d, e, f),
                      fx=format_linear(a, b, c), fy=format_linear(d, e, f))


def pick_field(rng):
    """Draw a template (uniform), then its coefficients."""
    name = rng.choice(tuple(TEMPLATES))
    return _linear_field(name, TEMPLATES[name](rng))


# --- Version 2 templates ------------------------------------------------------------
# Version 2 draws the template first and then redraws answers inside it until
# one gives a fair route (pick_route), so every template comes up about as
# often; version 1 draws the template again each time, and those whose answers
# mostly leave the map hardly ever appear.

def _linear_template(name, pick_coeffs):
    """A version 2 template whose answer is linear, with ``pick_coeffs(rng)``'s coefficients."""
    return lambda rng: _linear_field(name, pick_coeffs(rng))


# With version 1's coefficients a parabola or a rotation flies off the map
# long before t*, so version 2 draws its own, gentler ones.
GENTLE_PUSHES = (-1, -0.5, 0, 0.5, 1)


def _gentle_parabola(rng):
    """Fx = a, Fy = d + e*x: a wide curve."""
    a = rng.choice((0.5, 1, 1.5, 2))
    d = rng.choice(GENTLE_PUSHES)
    e = rng.choice((-0.2, -0.1, 0.1, 0.2))
    return a, 0, 0, d, e, 0


GENTLE_SPINS = (-0.3, -0.2, -0.1, 0.1, 0.2, 0.3)


def _gentle_rotation(rng):
    """Fx = a + c*y, Fy = d + e*x (c and e of opposite signs): a slow turn."""
    c = rng.choice(GENTLE_SPINS)
    e = rng.choice(tuple(v for v in GENTLE_SPINS if v * c < 0))
    a = rng.choice((0.5, 1, 1.5))
    d = rng.choice(GENTLE_PUSHES)
    return a, 0, c, d, e, 0


# The other version 2 answers are drawn as field blocks and typed the way the
# blocks write them. Every value lies on the blocks' slider grids.
LINE_POSITIONS = (-3, -2, -1, 0, 1, 2, 3)
LINE_SLOPES = (-1, -0.5, 0.5, 1)


def _block_field(template, *blocks):
    """The answer ``blocks`` make together, in their order."""
    fx, fy = compose(blocks)
    return DailyField(template=template, coeffs=(), fx=fx, fy=fy, blocks=blocks)


def _push(fx, fy):
    return Block("push", params={"fx": fx, "fy": fy})


def _draw_pull(rng, axis, slopes, strengths):
    """A Pull along ``axis`` toward a line: its position, tilt and strength, in that order.

    ``slopes`` are the m values: the slope on the y axis (y = mx + c) and the
    slope's reciprocal on the x axis (x = my + c).
    """
    c, m, k = rng.choice(LINE_POSITIONS), rng.choice(slopes), rng.choice(strengths)
    return Block("pull", options={"axis": axis}, params={"c": c, "m": m, "k": k})


def _slanted_swing(rng):
    """Push, then Pull up and down toward the slanted line y = m*x + c."""
    push = _push(rng.choice((0.5, 1)), rng.choice(GENTLE_PUSHES))
    return _block_field("slanted_swing", push,
                        _draw_pull(rng, "y", LINE_SLOPES, (0.5, 1, 1.5, 2)))


def _slanted_side_swing(rng):
    """Push, then Pull left and right toward the slanted line x = m*y + c."""
    push = _push(rng.choice(GENTLE_PUSHES), rng.choice((-0.5, 0.5)))
    return _block_field("slanted_side_swing", push,
                        _draw_pull(rng, "x", LINE_SLOPES, (1, 1.5, 2, 3)))


# (component, variable) of the Switch; up and down along y counts twice.
SWITCH_PLACES = (("fy", "y"), ("fy", "y"), ("fy", "x"), ("fx", "y"))


def _switch_turn(rng):
    """Push, then a Switch that turns the ship on one side of a line only."""
    target, var = rng.choice(SWITCH_PLACES)
    push = _push(rng.choice((0.5, 1)), rng.choice((-1, -0.5, 0.5, 1)))
    side = rng.choice(("above", "below"))
    c = rng.choice((-3, -2, -1, 0, 1, 2))
    k = rng.choice((-1, -0.5, -0.25, 0.25, 0.5, 1))
    return _block_field("switch_turn", push,
                        Block("switch", options={"target": target, "var": var, "side": side},
                              params={"c": c, "k": k}))


def _two_pulls(rng):
    """Push, then a Pull up and down and a Pull left and right, each toward its own line."""
    push = _push(rng.choice((0.5, 1)), rng.choice((-0.5, 0, 0.5)))
    slopes = (-1, -0.5, 0, 0.5, 1)
    return _block_field("two_pulls", push,
                        _draw_pull(rng, "y", slopes, (0.5, 1, 1.5, 2)),
                        _draw_pull(rng, "x", slopes, (0.5, 1, 1.5)))


# name -> picker of a whole DailyField. rng.choice reads the order, so it is
# part of the maps: add new templates at the end only, never reorder.
TEMPLATES_V2 = {
    "swing": _linear_template("swing", _swing),
    "side_swing": _linear_template("side_swing", _side_swing),
    "two_axis": _linear_template("two_axis", _two_axis),
    "parabola": _linear_template("parabola", _gentle_parabola),
    "rotation": _linear_template("rotation", _gentle_rotation),
    "slanted_swing": _slanted_swing,
    "slanted_side_swing": _slanted_side_swing,
    "switch_turn": _switch_turn,
    "two_pulls": _two_pulls,
}


# --- Reference path and target ---------------------------------------------------
START_X = -8.0
START_YS = (-4, -2, 0, 2, 4)
TARGET_TIME_SPAN = (0.4, 0.8)       # t* lies in this part of the time limit
MIN_TARGET_DISTANCE = 6.0           # m from the start
MIN_PATH_BEND = 1.5                 # m the path must stray from the start-target line
FIELD_REDRAWS = 100                 # field draws per attempt before the attempt fails
_FAR_AWAY = (1e6, 1e6)              # target of the probe flight: never reached


def _level(start, target, obstacles=(), pickups=(), time_limit=config.DAILY_TIME_LIMIT,
           target_radius=TARGET_RADIUS, name=DAILY_LEVEL_NAME):
    return LevelSpec(id=config.DAILY_LEVEL_ID, name=name, start=start, target_center=target,
                     target_radius=target_radius, ship_id=DAILY_SHIP.id, time_limit=time_limit,
                     lives=config.DAILY_LIVES, obstacles=tuple(obstacles), pickups=tuple(pickups))


def fly_reference(field, start, steps):
    """Positions of ``field`` flown from rest at ``start`` on an empty map.

    One point per step (index = step), ``steps`` steps at most; shorter when
    the flight left the map (its last point is then the one outside) or
    diverged. Uses the game's own Flight and config.DT.
    """
    probe = _level(start, _FAR_AWAY, time_limit=steps * config.DT, target_radius=0.0)
    flight = Flight(field.force_field(), DAILY_SHIP, probe)
    while flight.running:
        flight.step()
    return tuple(flight.trail)


def point_segment_distance(point, a, b):
    """Distance (m) from ``point`` to the segment a-b."""
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    length2 = dx * dx + dy * dy
    u = 0.0
    if length2 > 0.0:
        u = max(0.0, min(1.0, ((point[0] - ax) * dx + (point[1] - ay) * dy) / length2))
    return math.hypot(point[0] - ax - u * dx, point[1] - ay - u * dy)


def _inside_map(point, margin=0.0):
    return (abs(point[0]) + margin <= config.WORLD_HALF_W
            and abs(point[1]) + margin <= config.WORLD_HALF_H)


def _enters_target_once(path, target):
    """True if the path, once it touches the target circle, stays on it up to t*.

    Touching is Flight's own segment test (target radius + hull), so a path
    that passes through the circle, leaves and comes back is refused: the
    real flight would already end on that first pass.
    """
    hit_radius = TARGET_RADIUS + DAILY_SHIP.hull_radius
    touching = [segment_hits_circle(path[i], path[i + 1], target, hit_radius)
                for i in range(len(path) - 1)]
    try:
        first = touching.index(True)    # the last step always ends on the target
    except ValueError:
        # Defensive: a path with no segment touching the target circle means
        # the route is refused instead of raising ValueError out of generation.
        return False
    return all(touching[first:])


@dataclass(frozen=True)
class ReferenceRoute:
    """The reference answer's path from the start to the target (step t*)."""

    field: DailyField
    start: tuple
    target: tuple
    target_step: int                    # t* in steps of config.DT
    path: tuple                         # path[i] = position after i steps, i <= target_step


def _target_step_range():
    limit = config.DAILY_TIME_LIMIT / config.DT
    return round(TARGET_TIME_SPAN[0] * limit), round(TARGET_TIME_SPAN[1] * limit)


def _draw_route_with(rng, field):
    """Draw a start and t* for ``field``; None when the rules refuse them."""
    start = (START_X, float(rng.choice(START_YS)))
    step = rng.randint(*_target_step_range())
    # Flying past t* changes nothing below, so the flight stops there.
    path = fly_reference(field, start, step)
    if len(path) != step + 1 or not all(_inside_map(p) for p in path):
        return None                     # left the map before t*
    target = path[step]
    if not _inside_map(target, TARGET_RADIUS):
        return None
    if math.dist(start, target) < MIN_TARGET_DISTANCE:
        return None
    if max(point_segment_distance(p, start, target) for p in path) < MIN_PATH_BEND:
        return None                     # too close to a straight line
    if not _enters_target_once(path, target):
        return None
    return ReferenceRoute(field=field, start=start, target=target, target_step=step, path=path)


def _draw_route(rng):
    """One field, start and t*; None when the rules refuse them."""
    return _draw_route_with(rng, pick_field(rng))


def pick_route(rng, redraws=FIELD_REDRAWS, version=1):
    """Draw fields until one gives a fair route; None after ``redraws`` tries.

    Version 1 draws a template for every try; version 2 draws one template
    and redraws only its answer.
    """
    if version == 1:
        draw_route = _draw_route
    else:
        draw_field = TEMPLATES_V2[rng.choice(tuple(TEMPLATES_V2))]

        def draw_route(rng):
            return _draw_route_with(rng, draw_field(rng))

    for _ in range(redraws):
        route = draw_route(rng)
        if route is not None:
            return route
    return None


# --- Rocks -------------------------------------------------------------------------
ROCK_COUNT = (3, 6)
ROCK_RADII = (0.6, 0.8, 1.0)
ROCK_PATH_CLEARANCE = 0.6           # m between a rock (plus hull) and the reference path
ENDPOINT_CLEARANCE = 1.5            # m between a rock's edge and the start / target center
PLACEMENT_DRAWS = 300               # candidate spots per rock before the map is given up


def blocks_line(center, radius, route):
    """True if a rock here stops a ship flying straight from start to target."""
    return (point_segment_distance(center, route.start, route.target)
            < radius + DAILY_SHIP.hull_radius)


def rock_fits(center, radius, route, rocks):
    """The placement rules every rock must meet."""
    if not _inside_map(center, radius):
        return False
    if (math.dist(center, route.start) < radius + ENDPOINT_CLEARANCE
            or math.dist(center, route.target) < radius + ENDPOINT_CLEARANCE):
        return False
    if any(discs_overlap(center, radius, rock.center, rock.radius) for rock in rocks):
        return False
    clearance = radius + DAILY_SHIP.hull_radius + ROCK_PATH_CLEARANCE
    return all(point_segment_distance(center, route.path[i], route.path[i + 1]) >= clearance
               for i in range(len(route.path) - 1))


def _blocker_spot(rng, radius, route):
    """A random spot whose rock would block the start-target line."""
    (sx, sy), (tx, ty) = route.start, route.target
    length = math.dist(route.start, route.target)
    nx, ny = -(ty - sy) / length, (tx - sx) / length
    u = rng.random()
    reach = radius + DAILY_SHIP.hull_radius
    offset = rng.uniform(-reach, reach)
    return sx + u * (tx - sx) + offset * nx, sy + u * (ty - sy) + offset * ny


def _open_spot(rng, radius):
    return (rng.uniform(-config.WORLD_HALF_W + radius, config.WORLD_HALF_W - radius),
            rng.uniform(-config.WORLD_HALF_H + radius, config.WORLD_HALF_H - radius))


def place_rocks(rng, route):
    """3-6 rocks outside the path's safety tube, the first across the straight line.

    None when a rock finds no spot in PLACEMENT_DRAWS tries.
    """
    rocks = []
    for index in range(rng.randint(*ROCK_COUNT)):
        for _ in range(PLACEMENT_DRAWS):
            radius = rng.choice(ROCK_RADII)
            if index == 0:
                center = _blocker_spot(rng, radius, route)
                if not blocks_line(center, radius, route):
                    continue
            else:
                center = _open_spot(rng, radius)
            if rock_fits(center, radius, route, rocks):
                rocks.append(ObstacleSpec(center=center, radius=radius))
                break
        else:
            return None
    return tuple(rocks)


# --- Constant force check ------------------------------------------------------------
CONSTANT_FORCE_SIZES = (0.5, 1.0, 2.0)  # N, pushing straight at the target


def _flies_to_target(field, level):
    flight = Flight(field, DAILY_SHIP, level)
    while flight.running:
        flight.step()
    return flight.outcome is Outcome.REACHED


def constant_force_reaches(level):
    """True if a constant force aimed at the target reaches it on ``level``."""
    (sx, sy), (tx, ty) = level.start, level.target_center
    length = math.dist(level.start, level.target_center)
    ux, uy = (tx - sx) / length, (ty - sy) / length
    return any(_flies_to_target(ForceField(c=size * ux, f=size * uy), level)
               for size in CONSTANT_FORCE_SIZES)


@dataclass(frozen=True)
class Candidate:
    """A map being built: the reference route and what is placed around it."""

    route: ReferenceRoute
    rocks: tuple
    coins: tuple = ()

    def level(self):
        return _level(self.route.start, self.route.target, self.rocks, self.coins)


def build_candidate(rng, version=1):
    """Route, rocks and checks from one rng; None when this attempt fails.

    ``version`` only changes how the route is drawn (pick_route).
    """
    route = pick_route(rng, version=version)
    if route is None:
        return None
    rocks = place_rocks(rng, route)
    if rocks is None:
        return None
    if constant_force_reaches(Candidate(route=route, rocks=rocks).level()):
        return None                     # a plain push would solve it
    coins = place_coins(rng, route, rocks)
    if coins is None:
        return None
    return Candidate(route=route, rocks=rocks, coins=coins)


# --- Coins -----------------------------------------------------------------------------
COIN_COUNT = (1, 2)
COIN_PATH_SPAN = (0.2, 0.9)         # coins sit on the path between these parts of t*
COIN_SPACING = 2.0                  # m between two coins
COIN_START_CLEARANCE = 1.5          # m from the start
COIN_DRAWS = 50                     # path points tried per coin before the map is given up


def coin_fits(center, route, rocks, coins):
    """The placement rules every coin must meet (it already lies on the path)."""
    if any(discs_overlap(center, COIN_RADIUS, rock.center, rock.radius) for rock in rocks):
        return False
    if any(math.dist(center, coin.center) < COIN_SPACING for coin in coins):
        return False
    if math.dist(center, route.start) < COIN_START_CLEARANCE:
        return False
    return not discs_overlap(center, COIN_RADIUS, route.target, TARGET_RADIUS)


def place_coins(rng, route, rocks):
    """1-2 money coins on the reference path; None when one finds no spot."""
    k = route.target_step
    first, last = round(COIN_PATH_SPAN[0] * k), round(COIN_PATH_SPAN[1] * k)
    coins = []
    for _ in range(rng.randint(*COIN_COUNT)):
        for _ in range(COIN_DRAWS):
            center = route.path[rng.randint(first, last)]
            if coin_fits(center, route, rocks, coins):
                coins.append(PickupSpec(center=center, radius=COIN_RADIUS, kind="money"))
                break
        else:
            return None
    return tuple(coins)


# --- The daily map -----------------------------------------------------------------------

@dataclass(frozen=True)
class DailyMap:
    """One day's map and its reference answer (``fx``, ``fy`` as typed).

    ``blocks`` is the same answer as field blocks (daily_blocks), for the
    Answer dialog and the Blocks tab; it flies the same field as fx, fy.
    """

    day: date
    seed: int
    level: LevelSpec
    fx: str
    fy: str
    template: str
    attempts: int                       # attempts used (DAILY_MAX_ATTEMPTS for the fallback)
    is_fallback: bool = False
    blocks: tuple = ()


def _daily_map(day, seed, level, field, attempts, is_fallback=False):
    return DailyMap(day=day, seed=seed, level=level, fx=field.fx, fy=field.fy,
                    template=field.template, attempts=attempts, is_fallback=is_fallback,
                    blocks=blocks_for_field(field))


def generate_daily(day):
    """The map of ``day`` (a datetime.date): the same everywhere, never raises.

    Attempt n (from 0) builds a map from ``random.Random(daily_seed(day) *
    1000 + n)`` and keeps it only if the reference answer, flown on the full
    map, reaches the target. After DAILY_MAX_ATTEMPTS failed attempts, or if
    generation breaks, the hand-checked fallback map is used.
    """
    seed, version = daily_seed(day), daily_generator_version(day)
    try:
        for n in range(config.DAILY_MAX_ATTEMPTS):
            candidate = build_candidate(random.Random(seed * 1000 + n), version)
            if candidate is None:
                continue
            level = candidate.level()
            field = candidate.route.field
            if _flies_to_target(field.force_field(), level):
                return _daily_map(day, seed, level, field, attempts=n + 1)
        log.warning("daily map %s: no map in %d attempts, using the fallback map",
                    day, config.DAILY_MAX_ATTEMPTS)
    except Exception:
        log.exception("daily map %s: generation failed, using the fallback map", day)
    return fallback_map(day)


# Fallback map: F = (1, -y + 2) from (-8, -2); target = its path at step
# FALLBACK_TARGET_STEP. Built by the generator and rounded; tests check that
# it meets every generation rule and that its answer reaches the target.
FALLBACK_FIELD = DailyField(template="swing", coeffs=(1, 0, 0, 2, 0, -1), fx="1", fy="-y + 2")
FALLBACK_TARGET_STEP = 624
FALLBACK_START = (-8.0, -2.0)
FALLBACK_TARGET = (5.54, 0.11)
FALLBACK_ROCKS = (
    ObstacleSpec(center=(0.4, -1.1), radius=0.6),
    ObstacleSpec(center=(8.7, 4.0), radius=1.0),
    ObstacleSpec(center=(-3.6, 3.2), radius=0.6),
    ObstacleSpec(center=(-3.1, 0.8), radius=1.0),
)
FALLBACK_COINS = (
    PickupSpec(center=(-3.81, 5.88), radius=COIN_RADIUS, kind="money"),
    PickupSpec(center=(-1.35, 5.5), radius=COIN_RADIUS, kind="money"),
)


def fallback_map(day):
    """The fixed map used when ``day``'s generation fails."""
    level = _level(FALLBACK_START, FALLBACK_TARGET, FALLBACK_ROCKS, FALLBACK_COINS)
    return _daily_map(day, daily_seed(day), level, FALLBACK_FIELD,
                      attempts=config.DAILY_MAX_ATTEMPTS, is_fallback=True)


@functools.lru_cache(maxsize=4)
def daily_map(day):
    """generate_daily(day), kept in memory: Restart and Retry rebuild it at once."""
    return generate_daily(day)


def replay_daily_day(record):
    """The day a daily replay record was flown on, when its map can be rebuilt.

    The map is rebuilt from the day, so the record must also carry the
    generator version that builds that day's map (daily_generator_version):
    a flight on another version's map cannot be shown on this one. None for
    any other record, a missing or broken day or version, or another version.
    """
    if not isinstance(record, dict) or not is_daily_level(record.get("level_id")):
        return None
    version = record.get("daily_version")
    if isinstance(version, bool) or not isinstance(version, int):
        return None
    try:
        day = date.fromisoformat(record.get("daily_day"))
    except (TypeError, ValueError):
        return None
    return day if version == daily_generator_version(day) else None

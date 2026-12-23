"""Measure how hard a campaign level is to pass (not a test; run it by hand).

    python tools/check_level_design.py --level 10          # the full check (some minutes)
    python tools/check_level_design.py --level 10 --quick  # thinner grids, some seconds
    python tools/check_level_design.py --level 999 --quick --seed 3   # a Random Drift map

For every screen of the level it flies, from hints.toml, the reference answers
(1 do they arrive, 5 does a small change still arrive, 7 how much time is
left), and then large sets of other answers: 2 every constant push, 3 the
level with its key element taken away, 4 every single Push, Pull and Swirl on
a coarse grid, 6 random answers of one or two blocks. Nothing is written and no
window opens.

A generated (Random Drift) level has no reference answer: criteria 1, 5 and 7
are skipped there and 2, 4 and 6 still measure it (3 when the screen has a key
element).  The exit code is 0 for a generated level even when those report NOT
MET (they measure, they do not gate); a fixed level's exit code is 1 unless
every criterion holds.  Give --seed to measure the same layout twice.

Many flights are flown at once by tools/fast_flight.py; every arrival it finds
is flown again by the game's own Flight, and only those that arrive there too count.
"""

import argparse
import math
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")      # config.py must not open SDL video
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from tools import fast_flight  # noqa: E402
from vector_drift import config  # noqa: E402
from vector_drift.data import SHIPS, get_level, section_count, section_level  # noqa: E402
from vector_drift.level_presets import is_dynamic_level  # noqa: E402
from vector_drift.expr_parser import parse_expression  # noqa: E402
from vector_drift.field_blocks import (  # noqa: E402
    BLOCK_IDS, BLOCK_OPTIONS, BLOCK_PARAMS, OPERATORS, Block, block_spec, compose)
from vector_drift.hints import get_hint  # noqa: E402
from vector_drift.physics import Flight, ForceField, Outcome  # noqa: E402

CONSTANT_STEP = 0.5         # criterion 2: Fx and Fy from -10 to 10
COARSE = 4                  # criterion 4: every 4th point of a block's slider grid
RANDOM_ANSWERS = 2000       # criterion 6
RANDOM_LIMIT = 0.03         # ... fewer than this share may arrive
SEED = 20261220
WITHOUT_ANSWERS = 20000     # criterion 3 of a screen without a key element: two blocks, one kind left out
WITHOUT_LIMIT = 5           # ... at most this many may arrive
LUCKY_BOUNCES = 10          # criterion 4 with --lucky: an arrival after this many bounces is luck
SPARE_SECONDS = 1.0         # criterion 7: time left on the clock at arrival
KEY_PICKUPS = ("extratime", "shield", "shockwave", "unbound")      # criterion 3, without a wormhole
CHUNK = 20000               # flights per batch

# The number each option value is in a fast_flight batch, and the name it has there.
_OPTION_NUMBERS = {"axis": ("axis", {"x": 0, "y": 1}), "direction": ("sign", {"ccw": 1.0, "cw": -1.0}),
                   "target": ("target", {"fx": 0, "fy": 1}), "var": ("var", {"x": 0, "y": 1}),
                   "side": ("sign", {"above": 1.0, "below": -1.0})}


# --- flying -------------------------------------------------------------------------------
def fly(level, fx, fy):
    """One flight of the formula pair over a one-screen level with the game's own physics."""
    field = ForceField.from_exprs(parse_expression(fx), parse_expression(fy))
    flight = Flight(field, SHIPS[level.ship_id], level)
    while flight.running:
        flight.step()
    return flight


def arrives(level, blocks):
    return fly(level, *compose(blocks)).outcome is Outcome.REACHED


def to_batch(answers):
    """Answers (equally long lists of Blocks of the same kinds) as a fast_flight batch."""
    batch = []
    for slot in zip(*answers):
        values = {name: np.array([b.params[name] for b in slot]) for name in BLOCK_PARAMS[slot[0].kind]}
        for option in BLOCK_OPTIONS[slot[0].kind]:
            name, numbers = _OPTION_NUMBERS[option]
            values[name] = np.array([numbers[b.options[option]] for b in slot])
        if any(b.op != "+" for b in slot):
            values["op"] = np.array([OPERATORS.index(b.op) for b in slot])
        batch.append((slot[0].kind, values))
    return batch


def from_batch(batch, row):
    """The Blocks of one flight of a batch."""
    blocks = []
    for kind, values in batch:
        options = {}
        for option in BLOCK_OPTIONS[kind]:
            name, numbers = _OPTION_NUMBERS[option]
            options[option] = next(v for v, n in numbers.items() if n == values[name][row])
        op = OPERATORS[int(values["op"][row])] if "op" in values else "+"
        blocks.append(Block(kind, options, {p: float(values[p][row]) for p in BLOCK_PARAMS[kind]}, op))
    return blocks


def arrivals(level, batch):
    """The answers of ``batch`` that arrive, each one confirmed by the game's own Flight."""
    found = []
    size = len(next(iter(batch[0][1].values())))
    for begin in range(0, size, CHUNK):
        part = fast_flight.select(batch, slice(begin, begin + CHUNK))
        try:
            result = fast_flight.fly_batch(level, part)
        except NotImplementedError:
            # The batch simulator cannot fly this level (a shockwave, an
            # Unbound, a rock that is not perfectly elastic...): every answer
            # goes through the game's own Flight instead.  Exact, just slower.
            rows = range(len(next(iter(part[0][1].values()))))
        else:
            rows = np.flatnonzero(result.reached)
        for row in rows:
            blocks = from_batch(part, row)
            if arrives(level, blocks):
                found.append(blocks)
    return found


# --- the sets of answers --------------------------------------------------------------------
def slider(kind, name, every=1):
    """Every ``every``-th value of a block parameter's slider."""
    spec = next(p for p in block_spec(kind).params if p.name == name)
    count = int(round((spec.max - spec.min) / spec.step, 6)) + 1
    return np.round(spec.min + spec.step * np.arange(0, count, every), 10)


def grid(kind, options, **axes):
    """A batch of one block kind over every combination of the given parameter values."""
    mesh = np.meshgrid(*axes.values(), indexing="ij")
    values = {name: m.ravel().astype(float) for name, m in zip(axes, mesh)}
    size = len(next(iter(values.values())))
    for option, value in options.items():
        name, numbers = _OPTION_NUMBERS[option]
        values[name] = np.full(size, numbers[value])
    return (kind, values)


def constant_pushes():
    values = np.arange(-10.0, 10.0 + CONSTANT_STEP / 2, CONSTANT_STEP)
    return [grid("push", {}, fx=values, fy=values)]


def single_block_jobs(every=COARSE):
    """(kind, options, fixed first parameter) pieces that together make criterion 4's grid."""
    for kind in ("push", "pull", "swirl"):
        options = [{}]
        for option, allowed in BLOCK_OPTIONS[kind].items():
            options = [{**o, option: value} for o in options for value in allowed]
        first = BLOCK_PARAMS[kind][0]
        for chosen in options:
            for value in slider(kind, first, every):
                yield kind, chosen, float(value)


def single_block_piece(job, every=COARSE):
    kind, options, value = job
    first, *others = BLOCK_PARAMS[kind]
    return [grid(kind, options, **{first: np.array([value])},
                 **{name: slider(kind, name, every) for name in others})]


def _check_piece(args):
    level, job, every = args
    batch = single_block_piece(job, every)
    # As plain data: a Block cannot be sent back from a worker process.
    found = [[b.to_dict() for b in blocks] for blocks in arrivals(level, batch)]
    return len(next(iter(batch[0][1].values()))), found


def single_blocks(level, every=COARSE, jobs=1):
    """(answers flown, the ones that arrive) for every single Push, Pull and Swirl."""
    work = [(level, job, every) for job in single_block_jobs(every)]
    if jobs > 1:
        with ProcessPoolExecutor(jobs) as pool:
            done = list(pool.map(_check_piece, work))
    else:
        done = [_check_piece(item) for item in work]
    return sum(size for size, _found in done), [[Block.from_dict(b) for b in blocks]
                                              for _size, found in done for blocks in found]


def random_answers(count=RANDOM_ANSWERS, seed=SEED, kinds=BLOCK_IDS, sizes=(1, 2)):
    """``count`` answers of one or two blocks, every slider and option drawn evenly.

    ``kinds`` are the blocks to draw from, ``sizes`` the fewest and the most blocks of an answer.
    """
    rng = random.Random(seed)
    answers = []
    for _ in range(count):
        blocks = []
        for _block in range(rng.randint(*sizes)):
            kind = rng.choice(kinds)
            options = {name: rng.choice(values) for name, values in BLOCK_OPTIONS[kind].items()}
            params = {name: float(rng.choice(slider(kind, name))) for name in BLOCK_PARAMS[kind]}
            blocks.append(Block(kind, options, params))
        answers.append(blocks)
    return answers


def answers_without(kind, count=WITHOUT_ANSWERS, seed=SEED):
    """``count`` random answers of two blocks, none of them a ``kind`` block."""
    return random_answers(count, seed, [k for k in BLOCK_IDS if k != kind], (2, 2))


def answers_that_arrive(level, answers):
    """The answers (lists of Blocks, any kinds) that arrive."""
    groups = {}
    for blocks in answers:
        groups.setdefault(tuple(b.kind for b in blocks), []).append(blocks)
    return [blocks for group in groups.values() for blocks in arrivals(level, to_batch(group))]


def neighbours(blocks):
    """``blocks`` with one slider moved one step up or down, for every slider."""
    for i, block in enumerate(blocks):
        for spec in block_spec(block.kind).params:
            for step in (-spec.step, spec.step):
                value = block.params[spec.name] + step
                if spec.min - 1e-9 <= value <= spec.max + 1e-9:
                    moved = Block(block.kind, block.options, {**block.params, spec.name: value}, block.op)
                    yield [*blocks[:i], moved, *blocks[i + 1:]]


def same_kind_answers(blocks, count, seed=SEED):
    """``count`` answers with the reference's blocks, every slider drawn near it or anywhere.

    Half the sliders keep the reference's value or move a few steps; the rest
    are drawn from the whole slider. It is the set a player tries who found the
    idea but not the numbers.
    """
    rng = random.Random(seed)
    answers = []
    for _ in range(count):
        out = []
        for block in blocks:
            params = {}
            for spec in block_spec(block.kind).params:
                value = block.params[spec.name]
                roll = rng.random()
                if roll < 0.25:
                    value = float(rng.choice(slider(block.kind, spec.name)))
                elif roll < 0.5:
                    value += spec.step * rng.randint(-10, 10)
                params[spec.name] = value
            out.append(Block(block.kind, block.options, params, block.op))
        answers.append(out)
    return answers


# --- the report -------------------------------------------------------------------------------
def without_key_elements(level):
    """[(what is taken away, the level without it)], one kind of wormhole or pickup at a time."""
    found = [("wormhole", replace(level, holes=()))] if level.holes else []
    for kind in KEY_PICKUPS:
        if any(p.kind == kind for p in level.pickups):
            found.append((kind.capitalize(),
                          replace(level, pickups=tuple(p for p in level.pickups if p.kind != kind))))
    return found


def without_key_element(level):
    """The first of without_key_elements, or None when nothing on the screen is a must."""
    return next(iter(without_key_elements(level)), None)


def open_way(level, cell=0.05):
    """Can the ship's center get from the start to the planet past rocks and pickups?

    A flood fill over the map: rocks, black holes and the reach of every pickup
    are closed, speed does not matter. Each circle is made smaller by half a
    cell's diagonal, so a False is a proof: whatever the force, no flight gets
    home without touching one of them. (Two things are left out: a ship that
    flies off the map has lost, and coming out of a white hole.)
    """
    hull = SHIPS[level.ship_id].hull_radius
    slack = cell * math.sqrt(0.5)
    xs = np.arange(-config.WORLD_HALF_W, config.WORLD_HALF_W + cell / 2, cell)
    ys = np.arange(-config.WORLD_HALF_H, config.WORLD_HALF_H + cell / 2, cell)
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    free = np.ones(gx.shape, bool)
    circles = [(o.center, o.radius) for o in (*level.obstacles, *level.pickups)]
    circles += [(h.black_center, h.radius) for h in level.holes]
    for (cx, cy), radius in circles:
        free &= np.hypot(gx - cx, gy - cy) >= radius + hull - slack
    home = np.hypot(gx - level.target_center[0], gy - level.target_center[1]) <= level.target_radius + hull + slack
    start = (int(round((level.start[0] - xs[0]) / cell)), int(round((level.start[1] - ys[0]) / cell)))
    seen, todo = {start}, [start]
    while todo:
        i, j = todo.pop()
        if home[i, j]:
            return True
        for a in (i - 1, i, i + 1):
            for b in (j - 1, j, j + 1):
                if 0 <= a < len(xs) and 0 <= b < len(ys) and free[a, b] and (a, b) not in seen:
                    seen.add((a, b))
                    todo.append((a, b))
    return False


@dataclass(frozen=True)
class Arrival:
    """One reference answer's flight."""
    fx: str
    fy: str
    outcome: Outcome
    time: float
    limit: float                # the clock at arrival: the time limit and what Extratime added
    near: tuple                 # (neighbours that arrive, neighbours)

    @property
    def spare(self):
        return self.limit - self.time


def reference_flights(level, answers):
    flights = []
    for answer in answers:
        flight = fly(level, answer.fx, answer.fy)
        near = [arrives(level, blocks) for blocks in neighbours(list(answer.blocks))]
        flights.append(Arrival(answer.fx, answer.fy, flight.outcome, flight.time,
                               flight.max_steps * config.DT, (sum(near), len(near))))
    return flights


def check_screen(level, answers, *, every=COARSE, count=RANDOM_ANSWERS, near=5000, jobs=1, without=None, lucky=0,
                 timed=False, out=print):
    """Print criteria 1 to 7 for one screen; True if they all hold.

    ``answers`` are the hint's reference answers.  A generated (random) level
    has none: pass None, and criteria 1, 5 and 7 (which need a reference
    answer) are skipped while 2, 3, 4 and 6 still measure the screen.

    ``without``: a block kind; a screen with no key element is then also flown
    with random answers of two blocks that leave that kind out. ``lucky``: how many
    single blocks may arrive if each of them needs LUCKY_BOUNCES bounces or more.
    ``timed``: where the key element is an Extratime, fly criterion 4's whole grid
    and WITHOUT_ANSWERS random answers of two blocks without it too: an Extratime
    closes no way, it only makes the clock long enough.
    """
    checks = []
    answers = tuple(answers or ())

    def line(number, text, holds):
        checks.append(holds)
        out(f"  {number}. {text}: {'ok' if holds else 'NOT MET'}")

    flights = reference_flights(level, answers)
    for flight in flights:
        line(1, f"F = ({flight.fx}, {flight.fy}) {flight.outcome.name}", flight.outcome is Outcome.REACHED)
    constants = constant_pushes()
    found = arrivals(level, constants)
    line(2, f"constant pushes that arrive: {len(found)} of {len(constants[0][1]['fx'])}", not found)
    keys = without_key_elements(level)
    tried = random_answers(count) + [blocks for answer in answers
                                     for blocks in same_kind_answers(list(answer.blocks), near)]
    if keys:
        whole = answers_that_arrive(level, tried)
        for name, bare in keys:                 # with several key elements each one is a must
            found = answers_that_arrive(bare, tried)
            line(3, f"without the {name}: {len(found)} of {len(tried)} answers arrive "
                    f"({len(whole)} do with it)", not found)
        way = open_way(level)
        out(f"     a way past the rocks that touches no {'wormhole' if level.holes else 'pickup'}: "
            f"{'yes' if way else 'none'}")
        name, bare = next((k for k in keys if k[0] == "Extratime"), (None, None))
        if timed and name:
            size, found = single_blocks(bare, every, jobs)
            line(3, f"without the {name}: {len(found)} of {size} single blocks arrive", not found)
            tried = random_answers(WITHOUT_ANSWERS if count >= RANDOM_ANSWERS else 10 * count, sizes=(2, 2))
            found = answers_that_arrive(bare, tried)
            line(3, f"without the {name}: {len(found)} of {len(tried)} answers of two blocks arrive", not found)
    elif without is not None:
        tried = answers_without(without, WITHOUT_ANSWERS if count >= RANDOM_ANSWERS else 10 * count)
        found = answers_that_arrive(level, tried)
        line(3, f"two blocks without a {without.capitalize()}: {len(found)} of {len(tried)} answers arrive",
             len(found) <= WITHOUT_LIMIT)
        for blocks in found[:10]:
            out("       F = ({}, {})".format(*compose(blocks)))
    size, found = single_blocks(level, every, jobs)
    bounces = [fly(level, *compose(blocks)).bounces for blocks in found] if lucky else []
    line(4, f"single blocks that arrive: {len(found)} of {size}",
         len(found) <= lucky and all(n >= LUCKY_BOUNCES for n in bounces))
    for i, blocks in enumerate(found[:10]):
        out("       F = ({}, {})".format(*compose(blocks)) + (f", {bounces[i]} bounces" if lucky else ""))
    for flight in flights:
        good, total = flight.near
        line(5, f"F = ({flight.fx}, {flight.fy}) one step away: {good} of {total} arrive", 2 * good >= total)
    found = answers_that_arrive(level, random_answers(count))
    line(6, f"random answers that arrive: {len(found)} of {count} ({len(found) / count:.2%})",
         len(found) < RANDOM_LIMIT * count)
    for flight in flights:
        line(7, f"F = ({flight.fx}, {flight.fy}) takes {flight.time:.2f} s of {flight.limit:.2f} s",
             flight.spare >= SPARE_SECONDS - 1e-9)
    return all(checks)


def check_level(level_id, seed=None, **options):
    level = get_level(level_id, seed=seed)
    out = options.get("out", print)
    good = True
    for k in range(section_count(level)):
        out(f"{level.name} (id {level_id})" + (f", section {k + 1}" if level.sections else ""))
        hint = get_hint(level_id, k)
        # Generated levels have no hint (the AI Solver is their answer): the
        # reference-answer criteria are skipped, the rest still applies.
        good &= check_screen(section_level(level, k), hint.answers if hint else None, **options)
    return good


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--level", type=int, required=True, help="the level's id (not its number)")
    parser.add_argument("--seed", type=int, help="layout seed for a generated (random) level")
    parser.add_argument("--quick", action="store_true", help="thinner grids: seconds instead of minutes")
    parser.add_argument("--without", choices=BLOCK_IDS, help="on a screen with no key pickup or wormhole, "
                        "also fly 20,000 answers of two blocks without this kind")
    parser.add_argument("--lucky", type=int, default=0, metavar="N", help="let up to N single blocks arrive "
                        f"if each needs {LUCKY_BOUNCES} bounces or more")
    parser.add_argument("--timed", action="store_true", help="where an Extratime is the key element, also fly "
                        "the whole grid of single blocks and 20,000 answers of two blocks without it")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="worker processes")
    args = parser.parse_args(argv)
    options = dict(jobs=max(1, args.jobs), without=args.without, lucky=args.lucky,
                   timed=args.timed)
    if args.quick:
        options.update(every=40, count=200, near=200, jobs=1)
    ok = check_level(args.level, seed=args.seed, **options)
    # A generated level is measured, not gated: simple answers normally arrive
    # there, so "NOT MET" is the expected report, not a failure.
    return 0 if ok or is_dynamic_level(args.level) else 1


if __name__ == "__main__":
    sys.exit(main())

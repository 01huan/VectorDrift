"""Measure the difficulty of a generated level with the fixed-level method.

    python tools/measure_random_level.py --level 999
    python tools/measure_random_level.py --level 998 --seeds 4 --single 500 --random 500 --jobs 4
    python tools/measure_random_level.py --level 998 --template 0 --seeds 4   # one theme alone

For every seed it generates the level (data.get_level), times the opening, and
on every screen flies the full constant-push grid plus uniformly random single
blocks and one-or-two-block answers.  Every arrival found by the batch
simulator is flown again by the game's own Flight, so a count is never a
simulator-only guess.  Prints each seed's arrival rate and the pooled one with
95 % Wilson intervals.

The rates are per answer, not per map: answers within one map share its rocks
and are not independent samples.
"""

import argparse
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")      # config.py must not open SDL video
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import check_level_design as check  # noqa: E402

KEYS = ("constants", "single", "random")
LABELS = {"constants": "constant pushes", "single": "random single blocks",
          "random": "random 1-2 blocks"}


def wilson(hits, n, z=1.96):
    """95 % Wilson interval of ``hits`` out of ``n`` (per answer, not per map)."""
    if n <= 0:
        return 0.0, 0.0
    p = hits / n
    d = 1 + z * z / n
    center = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, center - half), min(1.0, center + half)


def measure_level(level_id, seed, *, single=1000, random=1000, constants=True,
                  template=None):
    """One level's opening time and arrival counts, as a plain dict.

    ``template`` restricts the card to one template of its pool (by index) and
    one screen, which reproduces the per-theme table.

    Keys: ``seed``, ``opened`` (seconds), ``sections``, and one ``[hits, flown]``
    pair per answer space (``constants`` keeps ``[0, 0]`` when switched off).
    """
    from dataclasses import replace

    from vector_drift.data import get_level, section_count, section_level
    from vector_drift.level_presets import get_preset
    from vector_drift.random_level import generate_random_level

    preset = None
    theme = None
    if template is not None:
        base = get_preset(level_id)
        if not 0 <= template < len(base.templates):
            raise ValueError(f"template must be 0..{len(base.templates) - 1} "
                             f"for level {level_id}")
        theme = base.templates[template].name
        preset = replace(base, templates=(base.templates[template],), max_sections=1)
    started = time.perf_counter()
    level = (generate_random_level(level_id, seed=seed, preset=preset)
             if preset is not None else get_level(level_id, seed=seed))
    opened = time.perf_counter() - started
    counts = {key: [0, 0] for key in KEYS}
    for index in range(section_count(level)):
        screen = section_level(level, index)
        if constants:
            grid = check.constant_pushes()
            counts["constants"][0] += len(check.arrivals(screen, grid))
            counts["constants"][1] += len(grid[0][1]["fx"])
        singles = check.random_answers(single, sizes=(1, 1))
        counts["single"][0] += len(check.answers_that_arrive(screen, singles))
        counts["single"][1] += len(singles)
        randoms = check.random_answers(random)
        counts["random"][0] += len(check.answers_that_arrive(screen, randoms))
        counts["random"][1] += len(randoms)
    return {"seed": seed, "opened": opened, "sections": section_count(level),
            "theme": theme, **counts}


def _task(task):
    level_id, seed, single, random, constants, template = task
    return measure_level(level_id, seed, single=single, random=random,
                         constants=constants, template=template)


def _rate(hits, flown):
    lo, hi = wilson(hits, flown)
    return f"{hits}/{flown} = {100 * hits / flown:.2f}% [{100 * lo:.2f}-{100 * hi:.2f}]"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--level", type=int, required=True,
                        help="the level's id (999 Easy, 998 Hard, ...)")
    parser.add_argument("--seeds", type=int, default=3, help="generated layouts to measure")
    parser.add_argument("--single", type=int, default=1000,
                        help="random single blocks per screen")
    parser.add_argument("--random", type=int, default=1000,
                        help="random one-or-two-block answers per screen")
    parser.add_argument("--no-constants", action="store_true",
                        help="skip the full constant-push grid (1,681 per screen)")
    parser.add_argument("--template", type=int,
                        help="measure one template of the card alone (index in its pool), "
                             "as the per-theme table does")
    parser.add_argument("--jobs", type=int, default=1, help="worker processes")
    args = parser.parse_args(argv)
    if args.template is not None:
        from vector_drift.level_presets import get_preset
        try:
            count = len(get_preset(args.level).templates)
        except KeyError:
            parser.error(f"level {args.level} is not a generated level")
        if not 0 <= args.template < count:
            parser.error(f"--template must be 0..{count - 1} for level {args.level}")

    tasks = [(args.level, seed, args.single, args.random, not args.no_constants,
              args.template) for seed in range(max(1, args.seeds))]
    if args.jobs > 1:
        with ProcessPoolExecutor(args.jobs) as pool:
            rows = list(pool.map(_task, tasks))
    else:
        rows = [_task(task) for task in tasks]

    pooled = {key: [0, 0] for key in KEYS}
    for row in rows:
        parts = [f"{LABELS[key]} {_rate(*row[key])}" for key in KEYS if row[key][1]]
        theme = f"[{row['theme']}] " if row["theme"] else ""
        print(f"seed {row['seed']}: {theme}opened {row['opened']:.2f} s, "
              f"{row['sections']} screen(s) | " + " | ".join(parts), flush=True)
        for key in KEYS:
            pooled[key][0] += row[key][0]
            pooled[key][1] += row[key][1]
    openings = [row["opened"] for row in rows]
    print(f"opening: mean {sum(openings) / len(openings):.2f} s, "
          f"p95 {sorted(openings)[max(0, math.ceil(0.95 * len(openings)) - 1)]:.2f} s, "
          f"max {max(openings):.2f} s")
    for key in KEYS:
        if pooled[key][1]:
            print(f"POOLED {LABELS[key]}: {_rate(*pooled[key])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

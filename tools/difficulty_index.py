"""The difficulty index of the campaign levels (not a test; run it by hand).

    python tools/difficulty_index.py                 # every campaign level, in campaign order
    python tools/difficulty_index.py --level 18      # one level, by id

It measures how complex a level's reference answer is and how hard it is to
hit by chance. For every screen it takes the first reference answer of
hints.toml (and its blocks) and adds up

    S = 1.0 blocks + 0.4 nz + 0.4 frac + 2 (1 - near) + 2 luck + 0.5 key + 0.7 timed

- blocks: how many blocks the answer has
- nz:     how many of their sliders are not zero
- frac:   how many of their sliders are not whole numbers
- near:   the share of criterion 5's neighbours (one slider one step away) that
          still arrive, 1 when there are none
- luck:   1 - log10(rand + 1) / log10(214), where rand is how many of criterion
          6's 2,000 random answers (the fixed seed of check_level_design) arrive;
          First Drift, the easiest level, lets 213 of them in and scores 0
- key:    1 when the screen has a pickup (a coin does not count) or a wormhole
- timed:  1 when the answer flies longer than the time limit, so it needs an Extratime

A level scores its hardest screen plus 0.4 for every screen after the first.
The index only sees how complex the answer is and how hard it is to guess, not
how hard the idea is to have.
"""

import argparse
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import check_level_design as check  # noqa: E402
from vector_drift import data  # noqa: E402
from vector_drift.data import get_level, level_number, section_count, section_level  # noqa: E402
from vector_drift.field_blocks import Block  # noqa: E402
from vector_drift.hints import get_hint  # noqa: E402

LUCK_BASE = math.log10(214)         # First Drift: 213 of the 2,000 random answers arrive
SECTION_BONUS = 0.4                 # per screen after the first
WEIGHTS = {"blocks": 1.0, "nz": 0.4, "frac": 0.4, "near": 2.0, "luck": 2.0, "key": 0.5, "timed": 0.7}


@dataclass(frozen=True)
class SectionScore:
    """The parts of one screen's index."""
    blocks: int
    nz: int
    frac: int
    near: float             # share of the neighbours that arrive
    rand: int               # random answers that arrive
    key: int
    timed: int

    @property
    def luck(self):
        return 1.0 - math.log10(self.rand + 1) / LUCK_BASE

    @property
    def total(self):
        w = WEIGHTS
        return (w["blocks"] * self.blocks + w["nz"] * self.nz + w["frac"] * self.frac
                + w["near"] * (1.0 - self.near) + w["luck"] * self.luck + w["key"] * self.key
                + w["timed"] * self.timed)


def _sliders(blocks):
    values = []
    for block in blocks:
        if not isinstance(block, Block):
            raise ValueError(f"the index counts the sliders of plain blocks only, not {block!r}")
        values += list(block.params.values())
    return values


def has_key(level):
    """A pickup that is not a coin, or a wormhole."""
    return bool(level.holes) or any(p.kind != "money" for p in level.pickups)


def section_score(level, answer, count=check.RANDOM_ANSWERS):
    """The index parts of one screen (a one-screen level) for a reference answer with blocks."""
    blocks = list(answer.blocks)
    sliders = _sliders(blocks)
    near = [check.arrives(level, moved) for moved in check.neighbours(blocks)]
    rand = len(check.answers_that_arrive(level, check.random_answers(count)))
    flight = check.fly(level, answer.fx, answer.fy)
    return SectionScore(
        blocks=len(blocks),
        nz=sum(1 for v in sliders if abs(v) > 1e-9),
        frac=sum(1 for v in sliders if abs(v - round(v)) > 1e-9),
        near=sum(near) / len(near) if near else 1.0,
        rand=rand,
        key=int(has_key(level)),
        timed=int(flight.time > level.time_limit + 1e-9),
    )


def level_index(totals):
    """A level's index from the totals of its screens."""
    return round(max(totals) + SECTION_BONUS * (len(totals) - 1), 2)


def _score_one(args):
    level_id, k, count = args
    level = get_level(level_id)
    return section_score(section_level(level, k), get_hint(level_id, k).answers[0], count)


def level_scores(level_id, count=check.RANDOM_ANSWERS, jobs=1):
    """The SectionScores of every screen of a campaign level."""
    work = [(level_id, k, count) for k in range(section_count(get_level(level_id)))]
    return _map(work, jobs)


def campaign_scores(count=check.RANDOM_ANSWERS, jobs=1):
    """[(level id, [SectionScore, ...]), ...] for every campaign level, in campaign order."""
    work = [(level.id, k, count) for level in data.LEVELS for k in range(section_count(level))]
    scores = _map(work, jobs)
    out = {}
    for (level_id, _k, _count), score in zip(work, scores):
        out.setdefault(level_id, []).append(score)
    return list(out.items())


def _map(work, jobs):
    if jobs > 1 and len(work) > 1:
        with ProcessPoolExecutor(min(jobs, len(work))) as pool:
            return list(pool.map(_score_one, work))
    return [_score_one(item) for item in work]


def table(rows, out=print):
    """Print a table of (level id, [SectionScore, ...]) rows, with the step from the level before."""
    out(f"{'No.':>3}  {'id':>4}  {'name':<18} {'sections':<26} {'index':>6}  {'step':>6}")
    previous = None
    for level_id, scores in rows:
        index = level_index([s.total for s in scores])
        step = "" if previous is None else f"{index - previous:+.2f}"
        sections = " / ".join(f"{s.total:.2f}" for s in scores)
        number = level_number(level_id)
        out(f"{number if number else '-':>3}  {level_id:>4}  {get_level(level_id).name:<18} "
            f"{sections:<26} {index:>6.2f}  {step:>6}")
        previous = index


def detail(level_id, scores, out=print):
    """Print the parts of every screen of one level."""
    for k, s in enumerate(scores, start=1):
        out(f"  section {k}: blocks {s.blocks}, nz {s.nz}, frac {s.frac}, near {s.near:.2f}, "
            f"rand {s.rand} (luck {s.luck:.2f}), key {s.key}, timed {s.timed}: {s.total:.2f}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--level", type=int, help="one level's id (default: every campaign level)")
    parser.add_argument("--quick", action="store_true", help="200 random answers instead of 2,000 "
                        "(the numbers are then not the index, only a quick look)")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="worker processes")
    args = parser.parse_args(argv)
    count = 200 if args.quick else check.RANDOM_ANSWERS
    jobs = max(1, args.jobs)
    if args.level is not None:
        scores = level_scores(args.level, count, jobs)
        table([(args.level, scores)])
        detail(args.level, scores)
    else:
        table(campaign_scores(count, jobs))
    return 0


if __name__ == "__main__":
    sys.exit(main())

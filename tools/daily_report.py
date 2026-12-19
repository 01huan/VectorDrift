"""Report the template mix and the timing of a run of daily maps (not a test; run it by hand).

    python tools/daily_report.py --from 2027-01-01 --days 1000 --version 2
    python tools/daily_report.py --from 2026-01-01 --days 400 --version 1

Every day is built by the generator version asked for, whatever
config.DAILY_V2_FROM says. Prints how many days each template got, the
fallback maps, the generation attempts, the time per day, the longest formula
and the most blocks in one answer. Generation only: no window, nothing is
written.
"""

import argparse
import math
import os
import sys
import time
from collections import Counter
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")      # config.py must not open SDL video
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vector_drift import config  # noqa: E402
from vector_drift.daily_level import TEMPLATES, TEMPLATES_V2, generate_daily  # noqa: E402

TEMPLATE_NAMES = {1: tuple(TEMPLATES), 2: tuple(TEMPLATES_V2)}


@contextmanager
def generator_version(version):
    """Build every day with ``version`` inside the with block; the real switch day comes back after."""
    before = config.DAILY_V2_FROM
    config.DAILY_V2_FROM = (date.max if version == 1 else date.min).isoformat()
    try:
        yield
    finally:
        config.DAILY_V2_FROM = before


def percentile(values, share):
    """The smallest value that at least ``share`` of ``values`` do not exceed."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def report(start, days, version, out=print):
    """Build ``days`` maps from ``start`` on and print their numbers."""
    maps, seconds = [], []
    with generator_version(version):
        for offset in range(days):
            began = time.perf_counter()
            maps.append(generate_daily(start + timedelta(days=offset)))
            seconds.append(time.perf_counter() - began)
    built = [daily for daily in maps if not daily.is_fallback]
    templates = Counter(daily.template for daily in built)
    attempts = [daily.attempts for daily in maps]

    out(f"Days:            {days} ({start} .. {start + timedelta(days=days - 1)}), "
        f"generator version {version}")
    out(f"Fallback maps:   {days - len(built)}")
    out("Templates:")
    for name in TEMPLATE_NAMES[version]:
        out(f"  {name:<20}{templates[name]:>5}  ({templates[name] / days:.1%})")
    out(f"Attempts:        average {sum(attempts) / days:.2f}, max {max(attempts)}")
    out(f"Seconds per day: average {sum(seconds) / days:.2f}, "
        f"p95 {percentile(seconds, 0.95):.2f}, max {max(seconds):.2f}")
    out(f"Longest formula: {max(len(text) for daily in maps for text in (daily.fx, daily.fy))} "
        "characters")
    out(f"Most blocks:     {max(len(daily.blocks) for daily in maps)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="start", type=date.fromisoformat, required=True,
                        help="first day, YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=365, help="number of days (default 365)")
    parser.add_argument("--version", type=int, choices=sorted(TEMPLATE_NAMES), default=2,
                        help="generator version (default 2)")
    args = parser.parse_args(argv)
    if args.days < 1:
        parser.error("--days must be at least 1")
    report(args.start, args.days, args.version)
    return 0


if __name__ == "__main__":
    sys.exit(main())

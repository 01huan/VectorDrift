"""The version 1 daily maps, pinned: 2026-01-01 to 2026-12-19, every field exact.

tests/data/daily_v1_maps.json was written by the version 1 generator before
version 2 existed. A failure here means the map, the record or the replay of
a day already played has changed: fix the generator, never the file.
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from vector_drift.daily_level import daily_map, generate_daily

PINNED_PATH = Path(__file__).resolve().parent / "data" / "daily_v1_maps.json"
PINNED = json.loads(PINNED_PATH.read_text(encoding="utf-8"))
FIRST, LAST = date(2026, 1, 1), date(2026, 12, 19)
MONTHS = sorted({entry["day"][:7] for entry in PINNED})


def pinned_entry(daily):
    """A DailyMap as the JSON data of the pinned file."""
    level = daily.level
    return {
        "day": daily.day.isoformat(),
        "fx": daily.fx,
        "fy": daily.fy,
        "template": daily.template,
        "attempts": daily.attempts,
        "is_fallback": daily.is_fallback,
        "start": list(level.start),
        "target": list(level.target_center),
        "target_radius": level.target_radius,
        "rocks": [{"center": list(rock.center), "radius": rock.radius}
                  for rock in level.obstacles],
        "pickups": [{"center": list(pickup.center), "kind": pickup.kind}
                    for pickup in level.pickups],
    }


def test_the_pinned_file_holds_every_day():
    days = [FIRST + timedelta(days=n) for n in range((LAST - FIRST).days + 1)]
    assert len(days) == 353
    assert [entry["day"] for entry in PINNED] == [day.isoformat() for day in days]


@pytest.mark.parametrize("month", MONTHS)
def test_the_version_1_maps_never_change(month):
    daily_map.cache_clear()
    for expected in (entry for entry in PINNED if entry["day"].startswith(month)):
        assert pinned_entry(generate_daily(date.fromisoformat(expected["day"]))) == expected

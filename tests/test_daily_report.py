"""tools/daily_report.py: a short run for each generator version."""

from datetime import date

import pytest

from tools import daily_report
from vector_drift import config
from vector_drift.daily_level import TEMPLATES, TEMPLATES_V2, daily_generator_version


@pytest.mark.parametrize("version, templates", [(1, TEMPLATES), (2, TEMPLATES_V2)])
def test_a_short_report_counts_every_day(version, templates, capsys):
    before = config.DAILY_V2_FROM

    assert daily_report.main(["--from", "2027-01-01", "--days", "3",
                              "--version", str(version)]) == 0

    text = capsys.readouterr().out
    assert f"3 (2027-01-01 .. 2027-01-03), generator version {version}" in text
    assert "Fallback maps:   0" in text
    for label in ("Attempts:", "Seconds per day:", "Longest formula:", "Most blocks:"):
        assert label in text
    rows = [line.split() for line in text.splitlines() if line.startswith("  ")]
    assert [row[0] for row in rows] == list(templates)
    assert sum(int(row[1]) for row in rows) == 3
    assert config.DAILY_V2_FROM == before


def test_the_percentile_is_one_of_the_values():
    values = list(range(100, 0, -1))
    assert daily_report.percentile(values, 0.95) == 95
    assert daily_report.percentile([3.0], 0.95) == 3.0


def test_the_version_asked_for_only_lasts_for_the_report(monkeypatch):
    monkeypatch.setattr(config, "DAILY_V2_FROM", "2026-06-15")
    with pytest.raises(RuntimeError):
        with daily_report.generator_version(2):
            assert daily_generator_version(date(2026, 1, 1)) == 2
            raise RuntimeError
    with daily_report.generator_version(1):
        assert daily_generator_version(date(2030, 1, 1)) == 1
    assert daily_generator_version(date(2026, 1, 1)) == 1
    assert daily_generator_version(date(2030, 1, 1)) == 2

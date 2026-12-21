"""tools/measure_random_level.py: the fixed-level measurement on a generated level."""

from vector_drift.level_presets import RANDOM_LEVEL_ID


def test_measure_level_times_the_opening_and_counts_answers():
    from tools.measure_random_level import measure_level

    row = measure_level(RANDOM_LEVEL_ID, seed=0, single=2, random=2, constants=False)
    assert row["sections"] >= 1
    assert row["opened"] >= 0.0
    assert row["constants"] == [0, 0]                 # switched off
    assert row["single"][1] == 2 * row["sections"]    # two answers per screen
    assert row["random"][1] == 2 * row["sections"]
    assert 0 <= row["single"][0] <= row["single"][1]


def test_the_wilson_interval_brackets_the_rate():
    from tools.measure_random_level import wilson

    lo, hi = wilson(50, 1000)
    assert lo < 0.05 < hi
    assert (lo, hi) == wilson(50, 1000)                 # deterministic
    assert wilson(5, 100)[1] - wilson(5, 100)[0] > hi - lo   # wider with fewer answers
    assert wilson(0, 1000)[0] == 0.0
    assert wilson(3, 0) == (0.0, 0.0)


def test_an_out_of_range_template_is_refused():
    import pytest

    from tools.measure_random_level import measure_level

    with pytest.raises(ValueError):
        measure_level(RANDOM_LEVEL_ID, seed=0, template=99)


def test_one_template_can_be_measured_alone():
    from tools.measure_random_level import measure_level

    row = measure_level(RANDOM_LEVEL_ID, seed=0, single=1, random=1,
                        constants=False, template=0)
    assert row["sections"] == 1                 # one screen, one theme
    assert row["single"][1] == 1 and row["random"][1] == 1


def test_the_script_measures_one_generated_level(capsys):
    from tools.measure_random_level import main

    assert main(["--level", str(RANDOM_LEVEL_ID), "--seeds", "1",
                 "--single", "2", "--random", "2", "--no-constants"]) == 0
    out = capsys.readouterr().out
    assert "seed 0: opened" in out
    assert "POOLED random single blocks" in out
    assert "POOLED constant pushes" not in out

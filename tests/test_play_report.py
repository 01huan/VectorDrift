"""tools/play_report.py: the numbers it reads from a hand-written play log."""

import json

import pytest

from tools import play_report


def _line(t, event, **fields):
    return json.dumps({"v": 1, "t": f"2026-12-{t}", "event": event, **fields})


def _visit(code, level, kind="campaign"):
    return {"visit": code, "level": level, "kind": kind, "section": 0}


A, B, C = _visit("aaaa0001", 1), _visit("bbbb0002", 1), _visit("cccc0003", 1)
D = _visit("dddd0004", 999, kind="random")

LOG = [
    _line("10T09:00:00", "app_start"),
    _line("10T09:00:01", "screen", name="MenuScene"),
    # Visit A: a miss, a blocked launch, then the clear.
    _line("10T09:00:02", "level_enter", tab="text", level_number=1, **A),
    _line("10T09:00:03", "launch", fx="1", fy="0", tab="text", preview=True, **A),
    _line("10T09:00:05", "flight_end", result="OUT_OF_BOUNDS", time=2.0, final=True, **A),
    _line("10T09:00:06", "launch_blocked", fx="x +", fy="0", errors=["Unexpected end", None],
          tab="text", **A),
    _line("10T09:00:07", "launch", fx="5", fy="0", tab="text", preview=True, **A),
    _line("10T09:00:10", "flight_end", result="REACHED", time=3.2, final=True, **A),
    _line("10T09:00:42", "level_leave", duration=40.0, **A),
    "this is not json {",
    # Visit B: Blocks tab, a Hint, a launch never finished (Restart builds C first).
    _line("10T09:01:00", "level_enter", tab="blocks", level_number=1, **B),
    _line("10T09:01:01", "hint_open", **B),
    _line("10T09:01:02", "launch", fx="2", fy="0", tab="blocks", preview=True, **B),
    _line("10T09:01:03", "level_enter", tab="text", level_number=1, **C),
    _line("10T09:01:03", "level_leave", duration=20.0, **B),
    # Visit C: a block lesson over the pause menu, the answer, a checkpoint, a time-up,
    # and no level_leave (the game was killed).
    _line("10T09:01:10", "lesson_page", lesson="Field Blocks", page="constant", source="pause"),
    _line("10T09:01:20", "answer_seen", **C),
    _line("10T09:01:21", "launch", fx="3", fy="1", tab="text", preview=False, **C),
    _line("10T09:01:25", "flight_end", result="REACHED", time=4.0, final=False, **C),
    _line("10T09:01:26", "launch", fx="3", fy="1", tab="text", preview=False, **C),
    _line("10T09:01:36", "flight_end", result="TIMEOUT", time=10.0, final=True, **C),
    "",
    # Visit D: the random level, two blocked launches.
    _line("11T10:00:00", "level_enter", tab="text", level_number=16, **D),
    _line("11T10:00:01", "launch_blocked", fx="x +", fy="q", errors=["Unexpected end", "Unknown name 'q'"],
          tab="text", **D),
    _line("11T10:00:02", "launch_blocked", fx="1", fy="q", errors=[None, "Unknown name 'q'"], tab="text", **D),
    _line("11T10:00:07", "level_leave", duration=5.0, **D),
    "[1, 2]",
    _line("11T10:01:00", "screen", name="LessonScene"),
    _line("11T10:01:00", "lesson_page", lesson="What is a vector field?", page=1, source="tutorial"),
    _line("11T10:01:30", "lesson_cleared", lesson="What is a vector field?", page=1),
    _line("11T10:02:00", "screen", name="MenuScene"),
]


@pytest.fixture
def log_file(tmp_path):
    path = tmp_path / "play_log.jsonl"
    path.write_text("\n".join(LOG) + "\n", encoding="utf-8")
    return path


def _report(path):
    entries, skipped = play_report.read_entries(play_report.log_files(path))
    return play_report.summarize(entries), skipped


# --- reading ----------------------------------------------------------------------------

def test_broken_lines_are_skipped_and_counted(log_file):
    entries, skipped = play_report.read_entries([log_file])
    assert skipped == 2                     # not JSON, not an object; blank lines are not counted
    assert len(entries) == len([line for line in LOG if line.startswith("{")])


def test_the_older_file_is_read_first(tmp_path):
    path = tmp_path / "play_log.jsonl"
    path.write_text(_line("12T00:00:02", "app_start") + "\n", encoding="utf-8")
    (tmp_path / "play_log.1.jsonl").write_text(_line("12T00:00:01", "screen", name="Old") + "\n",
                                                encoding="utf-8")
    entries, _ = play_report.read_entries(play_report.log_files(path))
    assert [e["event"] for e in entries] == ["screen", "app_start"]


# --- one row per level ------------------------------------------------------------------

def test_the_campaign_row_counts(log_file):
    report, _ = _report(log_file)
    row = report.rows["Level 1"]
    assert row.visits == 3
    assert row.cleared == 1
    assert row.launches == 5
    assert row.blocked == 1
    assert dict(row.failures) == {"OUT_OF_BOUNDS": 1, "TIMEOUT": 1}
    assert row.abandoned == 1                   # B's launch never ended
    assert row.launches_to_clear == [2]         # A cleared on its second launch
    assert row.median_duration() == 30.0        # A 40 s, B 20 s; C never left
    assert row.share("hint") == pytest.approx(1 / 3)
    assert row.share("answer") == pytest.approx(1 / 3)
    assert row.share("blocks") == pytest.approx(1 / 3)
    assert row.share("lesson") == pytest.approx(1 / 3)     # C: the lesson came while C was on screen


def _row_of(lines):
    return play_report.summarize([json.loads(line) for line in lines]).rows["Level 1"]


def test_entering_on_the_blocks_tab_alone_does_not_count_as_using_it():
    # The game remembers the last tab: this visit opened on Blocks, then launched from Text.
    E = _visit("eeee0005", 1)
    row = _row_of([
        _line("13T09:00:00", "level_enter", tab="blocks", level_number=1, **E),
        _line("13T09:00:05", "launch", fx="1", fy="0", tab="text", preview=True, **E),
        _line("13T09:00:07", "flight_end", result="OUT_OF_BOUNDS", time=2.0, final=True, **E),
    ])
    assert row.visits == 1
    assert row.share("blocks") == 0


def test_a_blocked_launch_from_the_blocks_tab_counts_as_using_it():
    F = _visit("ffff0006", 1)
    row = _row_of([
        _line("13T10:00:00", "level_enter", tab="text", level_number=1, **F),
        _line("13T10:00:05", "launch_blocked", fx="x +", fy="0", errors=["Unexpected end", None],
              tab="blocks", **F),
    ])
    assert row.visits == 1
    assert row.share("blocks") == 1


def test_other_kinds_share_one_row(log_file):
    report, _ = _report(log_file)
    assert list(report.rows) == ["Level 1", "Random"]
    row = report.rows["Random"]
    assert (row.visits, row.cleared, row.launches, row.blocked) == (1, 0, 0, 2)
    assert row.median_duration() == 5.0


def test_overall_errors_screens_and_lessons(log_file):
    report, _ = _report(log_file)
    assert report.errors.most_common(5) == [("Unexpected end", 2), ("Unknown name 'q'", 2)]
    assert report.screens == {"MenuScene": 2, "LessonScene": 1}
    assert report.lesson_pages == {("Field Blocks", "constant", "pause"): 1,
                                   ("What is a vector field?", 1, "tutorial"): 1}
    assert report.lesson_cleared == {("What is a vector field?", 1): 1}


def test_since_drops_earlier_days(log_file, capsys):
    assert play_report.main(["--file", str(log_file), "--since", "2026-12-11"]) == 0
    out = capsys.readouterr().out
    assert "Random" in out and "Level 1" not in out


# --- the printed report -----------------------------------------------------------------

def test_the_report_prints_every_section(log_file, capsys):
    assert play_report.main(["--file", str(log_file)]) == 0
    out = capsys.readouterr().out
    for text in ("Level 1", "Random", "33%", "Unexpected end", "Unknown name 'q'", "LessonScene",
                 "What is a vector field?", "Skipped 2 broken line(s)."):
        assert text in out, text


def test_one_level_lists_each_launch_with_its_result(log_file, capsys):
    assert play_report.main(["--file", str(log_file), "--level", "1"]) == 0
    out = capsys.readouterr().out
    rows = [line for line in out.splitlines() if line.startswith("2026-")]
    assert len(rows) == 6                       # 5 launches + 1 blocked
    text = "\n".join(rows)
    for result in ("OUT_OF_BOUNDS", "REACHED", "TIMEOUT", "abandoned", "blocked: Unexpected end"):
        assert result in text, result
    assert "REACHED (checkpoint)" in text


def test_one_level_lists_a_grouped_level_too(log_file, capsys):
    # The random/daily/custom/community levels share one row each, but --level
    # still finds their launches by the number shown on screen.
    assert play_report.main(["--file", str(log_file), "--level", "16"]) == 0
    out = capsys.readouterr().out
    rows = [line for line in out.splitlines() if line.startswith("2026-")]
    assert len(rows) == 2                       # the two blocked launches of D
    assert "blocked: Unexpected end" in out
    assert "blocked: Unknown name 'q'" in out


def test_no_log_file_is_explained_not_an_error(tmp_path, capsys):
    assert play_report.main(["--file", str(tmp_path / "missing.jsonl")]) == 0
    assert "No play log" in capsys.readouterr().out


def test_the_default_file_is_in_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(play_report.Path, "home", classmethod(lambda cls: tmp_path))
    assert play_report.default_file() == tmp_path / ".vector_drift" / "play_log.jsonl"

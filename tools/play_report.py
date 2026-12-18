"""Summarize the local play log (not a test; run it by hand).

    python tools/play_report.py                         # ~/.vector_drift/play_log.jsonl
    python tools/play_report.py --since 2026-12-20      # from that day on
    python tools/play_report.py --level 3               # every launch on level 3
    python tools/play_report.py --file other.jsonl

The log (vector_drift/play_log.py) is one JSON object per line; a full log
moved aside as play_log.1.jsonl is read first. Broken lines are skipped and
counted. Events of one visit to a level share its "visit" code, so they are
paired by code, never by their order in the file. Reads only: the log is
never changed.

One row per level, by the number shown on screen; the random levels, the
daily map, the player's own levels and community levels each share a row.
  Visits     screens of the level (each Restart is a new visit)
  Clears     visits that reached the last planet; Rate = Clears / Visits
  Launches   launches; Blocked = launch attempts the formulas stopped
  Timeout / Out / Diverged / Stopped
             missed flights by result (Stopped: the player pressed stop)
  Quit       launches left without a result (Restart, menu, answer, ...)
  To clear   launches a clearing visit needed, the clearing one included
  Median s   median time on the level screen (visits that left normally)
  Hint / Answer / Blocks / Lesson
             share of visits that: opened the Hint; saw an answer; launched,
             or tried to, from the Blocks tab; opened a block lesson from the
             paused level
"""

import argparse
import json
import statistics
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

GROUP_ROWS = {"random": "Random", "daily": "Daily", "custom": "Custom", "community": "Community"}
FAILURES = (("TIMEOUT", "Timeout"), ("OUT_OF_BOUNDS", "Out"), ("DIVERGED", "Diverged"),
            ("ABORTED", "Stopped"))
SHARES = (("hint", "Hint"), ("answer", "Answer"), ("blocks", "Blocks"), ("lesson", "Lesson"))
TOP_ERRORS = 5


def default_file():
    return Path.home() / ".vector_drift" / "play_log.jsonl"


def log_files(path):
    """The files to read, oldest first: play_log.1.jsonl (when there is one), then the log."""
    path = Path(path)
    older = path.with_name(f"{path.stem}.1{path.suffix}")
    return [p for p in (older, path) if p.is_file()]


def read_entries(paths):
    """(entries, skipped): every event object in ``paths``, and how many lines were broken."""
    entries, skipped = [], 0
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    skipped += 1
                    continue
                if not isinstance(entry, dict) or not isinstance(entry.get("event"), str):
                    skipped += 1
                    continue
                entries.append(entry)
    return entries, skipped


def since(entries, day):
    """The entries from ``day`` (a date) on."""
    start = day.isoformat()
    return [e for e in entries if str(e.get("t", ""))[:10] >= start]


# --- visits -------------------------------------------------------------------------------

@dataclass
class Visit:
    code: str
    level: object = None
    kind: str = "campaign"
    number: object = None
    launches: int = 0
    blocked: int = 0
    failures: Counter = field(default_factory=Counter)
    abandoned: int = 0
    to_clear: int | None = None         # launches up to the first clear
    duration: float | None = None
    used: set = field(default_factory=set)      # "hint", "answer", "blocks", "lesson"
    flying: bool = False                # a launch waits for its flight_end


def _visits(entries):
    """Visit code -> Visit, in the order the visits began; lesson pages opened from
    the pause menu count for the level on screen then (the latest level_enter)."""
    visits, current = {}, None
    for entry in entries:
        event = entry["event"]
        if event == "lesson_page":
            if entry.get("source") == "pause" and current in visits:
                visits[current].used.add("lesson")
            continue
        code = entry.get("visit")
        if not isinstance(code, str):
            continue
        visit = visits.get(code)
        if visit is None:
            visit = visits[code] = Visit(code)
        if visit.level is None:
            visit.level, visit.kind = entry.get("level"), entry.get("kind") or "campaign"
        if event in ("launch", "launch_blocked") and entry.get("tab") == "blocks":
            visit.used.add("blocks")
        if event == "level_enter":
            visit.number = entry.get("level_number")
            current = code
        elif event == "launch":
            if visit.flying:
                visit.abandoned += 1
            visit.launches += 1
            visit.flying = True
        elif event == "launch_blocked":
            visit.blocked += 1
        elif event == "flight_end":
            visit.flying = False
            result = entry.get("result")
            if result == "REACHED":
                if entry.get("final") and visit.to_clear is None:
                    visit.to_clear = visit.launches
            else:
                visit.failures[result] += 1
        elif event == "hint_open":
            visit.used.add("hint")
        elif event == "answer_seen":
            visit.used.add("answer")
        elif event == "level_leave":
            if isinstance(entry.get("duration"), (int, float)):
                visit.duration = float(entry["duration"])
            if current == code:
                current = None
    for visit in visits.values():
        if visit.flying:
            visit.abandoned += 1
            visit.flying = False
    return visits


def _numbers(visits):
    """Level id -> the number shown for it, from any visit that entered it."""
    numbers = {}
    for visit in visits.values():
        if visit.number is not None:
            numbers.setdefault(visit.level, visit.number)
    return numbers


def _row_key(visit, numbers):
    """(sort key, row label) of the row ``visit`` belongs to."""
    if visit.kind in GROUP_ROWS:
        return (1, list(GROUP_ROWS).index(visit.kind), 0), GROUP_ROWS[visit.kind]
    number = numbers.get(visit.level)
    if isinstance(number, int):
        return (0, number, 0), f"Level {number}"
    return (0, 10 ** 9, str(visit.level)), f"Level id {visit.level}"


# --- the report ---------------------------------------------------------------------------

@dataclass
class Row:
    visits: int = 0
    cleared: int = 0
    launches: int = 0
    blocked: int = 0
    failures: Counter = field(default_factory=Counter)
    abandoned: int = 0
    launches_to_clear: list = field(default_factory=list)
    durations: list = field(default_factory=list)
    used: Counter = field(default_factory=Counter)

    def add(self, visit):
        self.visits += 1
        self.cleared += visit.to_clear is not None
        self.launches += visit.launches
        self.blocked += visit.blocked
        self.failures.update(visit.failures)
        self.abandoned += visit.abandoned
        if visit.to_clear is not None:
            self.launches_to_clear.append(visit.to_clear)
        if visit.duration is not None:
            self.durations.append(visit.duration)
        self.used.update(visit.used)

    def share(self, what):
        return self.used[what] / self.visits if self.visits else 0.0

    def median_duration(self):
        return statistics.median(self.durations) if self.durations else None


@dataclass
class Report:
    rows: dict                          # label -> Row, in display order
    errors: Counter                     # parser message -> times it blocked a launch
    screens: Counter                    # screen class name -> times opened
    lesson_pages: Counter               # (lesson, page, source) -> times opened
    lesson_cleared: Counter             # (lesson, page) -> first clears


def summarize(entries):
    visits = _visits(entries)
    numbers = _numbers(visits)
    keyed = {}
    for visit in visits.values():
        key, label = _row_key(visit, numbers)
        keyed.setdefault((key, label), Row()).add(visit)
    rows = {label: row for (_key, label), row in sorted(keyed.items(), key=lambda item: item[0][0])}
    errors, screens, pages, cleared = Counter(), Counter(), Counter(), Counter()
    for entry in entries:
        event = entry["event"]
        if event == "launch_blocked":
            errors.update(e for e in entry.get("errors") or () if isinstance(e, str) and e)
        elif event == "screen":
            screens[str(entry.get("name"))] += 1
        elif event == "lesson_page":
            pages[(entry.get("lesson"), entry.get("page"), entry.get("source"))] += 1
        elif event == "lesson_cleared":
            cleared[(entry.get("lesson"), entry.get("page"))] += 1
    return Report(rows, errors, screens, pages, cleared)


def level_launches(entries, number):
    """Every launch and blocked launch on the level shown as ``number``, with its result."""
    visits = _visits(entries)
    numbers = _numbers(visits)
    wanted = {code for code, visit in visits.items()
              if visit.kind not in GROUP_ROWS and numbers.get(visit.level) == number}
    rows, waiting = [], {}
    for entry in entries:
        code = entry.get("visit")
        if code not in wanted:
            continue
        event = entry["event"]
        if event in ("launch", "launch_blocked"):
            if code in waiting:
                waiting.pop(code)["result"] = "abandoned"
            row = {"t": entry.get("t", ""), "visit": code, "tab": entry.get("tab", ""),
                   "fx": entry.get("fx", ""), "fy": entry.get("fy", "")}
            if event == "launch":
                row["result"] = "abandoned"
                waiting[code] = row
            else:
                first = next((e for e in entry.get("errors") or () if e), "")
                row["result"] = f"blocked: {first}" if first else "blocked"
            rows.append(row)
        elif event == "flight_end" and code in waiting:
            result = str(entry.get("result"))
            if result == "REACHED" and not entry.get("final"):
                result = "REACHED (checkpoint)"
            waiting.pop(code)["result"] = result
    return rows


# --- printing -----------------------------------------------------------------------------

def table(headers, rows, left=1):
    """Plain text: the first ``left`` columns left-aligned (text), the others right-aligned."""
    cells = [list(map(str, headers))] + [[str(c) for c in row] for row in rows]
    widths = [max(len(row[i]) for row in cells) for i in range(len(headers))]

    def line(row):
        return "  ".join(c.ljust(w) if i < left else c.rjust(w)
                         for i, (c, w) in enumerate(zip(row, widths))).rstrip()

    rule = "  ".join("-" * w for w in widths)
    return "\n".join([line(cells[0]), rule] + [line(row) for row in cells[1:]])


def _percent(value):
    return f"{round(value * 100)}%"


def _level_table(report):
    headers = (["Level", "Visits", "Clears", "Rate", "Launches", "Blocked"]
               + [label for _result, label in FAILURES]
               + ["Other", "Quit", "To clear", "Median s"] + [label for _what, label in SHARES])
    rows = []
    for label, row in report.rows.items():
        known = sum(row.failures[result] for result, _label in FAILURES)
        median = row.median_duration()
        to_clear = row.launches_to_clear
        rows.append([label, row.visits, row.cleared, _percent(row.cleared / row.visits) if row.visits else "-",
                     row.launches, row.blocked]
                    + [row.failures[result] for result, _label in FAILURES]
                    + [sum(row.failures.values()) - known, row.abandoned,
                       f"{sum(to_clear) / len(to_clear):.1f}" if to_clear else "-",
                       f"{median:.0f}" if median is not None else "-"]
                    + [_percent(row.share(what)) for what, _label in SHARES])
    return table(headers, rows)


def print_report(report, out=print):
    if not report.rows:
        out("No level visits in the log.")
    else:
        out(_level_table(report))
    out("")
    out("Most common formula errors")
    if report.errors:
        out(table(["Error", "Times"], [[message, count] for message, count in
                                       sorted(report.errors.items(), key=lambda i: (-i[1], i[0]))[:TOP_ERRORS]]))
    else:
        out("(none)")
    out("")
    out("Screens opened")
    if report.screens:
        out(table(["Screen", "Times"], sorted(report.screens.items(), key=lambda i: (-i[1], i[0]))))
    else:
        out("(none)")
    out("")
    out("Lesson pages")
    if report.lesson_pages:
        rows = [[lesson, page, source, count, report.lesson_cleared.get((lesson, page), 0)]
                for (lesson, page, source), count in
                sorted(report.lesson_pages.items(), key=lambda i: (str(i[0][0]), str(i[0][1]), str(i[0][2])))]
        out(table(["Lesson", "Page", "From", "Opened", "Cleared"], rows, left=3))
    else:
        out("(none)")


def print_level(entries, number, out=print):
    rows = level_launches(entries, number)
    out(f"Level {number}: launches")
    if not rows:
        out("(none)")
        return
    out(table(["Time", "Visit", "Tab", "Fx", "Fy", "Result"],
              [[r["t"], r["visit"], r["tab"], r["fx"], r["fy"], r["result"]] for r in rows], left=6))


def main(argv=None, out=print):
    parser = argparse.ArgumentParser(description="Summarize the Vector Drift play log.")
    parser.add_argument("--file", type=Path, default=None,
                        help="the log to read (default: ~/.vector_drift/play_log.jsonl)")
    parser.add_argument("--since", type=date.fromisoformat, default=None, metavar="YYYY-MM-DD",
                        help="only events from this day on")
    parser.add_argument("--level", type=int, default=None, metavar="N",
                        help="list every launch on the level shown as N")
    args = parser.parse_args(argv)
    path = args.file if args.file is not None else default_file()
    files = log_files(path)
    if not files:
        out(f"No play log at {path}. Play with Settings > Data > Log: On, then run this again.")
        return 0
    entries, skipped = read_entries(files)
    if args.since is not None:
        entries = since(entries, args.since)
    if args.level is not None:
        print_level(entries, args.level, out)
    else:
        print_report(summarize(entries), out)
    if skipped:
        out("")
        out(f"Skipped {skipped} broken line(s).")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")     # formulas may hold any text
    raise SystemExit(main())

"""Cloud Match (versus) rules and wire format - no pygame, no sockets.

A match puts two to four players on the same map, each with the level's own
lives, under one shared clock: the TOTAL time (5 minutes by default), which
counts thinking and editing, not only the simulated flight.  The first player
to clear the level can leave at once - the others keep playing - and when the
match ends (everyone done, or the clock out) the ranking is by clear time,
then by lives left.

This module holds what every end must agree on:

* :class:`MapChoice`  - which map the match is played on (level id + seed,
  or a daily challenge day);
* :class:`MatchClock` - the shared countdown;
* :class:`MatchState` - the host-side referee (clears, lives, the ranking);
* :class:`Snapshot`   - the state one player sends the others;
* the message encoder/decoder for the line protocol.

The transport lives in ``versus_net``; the screens in ``scenes/versus*``.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass

from . import config

PROTOCOL_VERSION = 2
MAX_PLAYERS = config.VERSUS_MAX_PLAYERS
MATCH_DURATION = config.VERSUS_MATCH_SECONDS
MAX_MESSAGE_BYTES = config.VERSUS_MAX_MESSAGE

# Seat 0 is the host; guests take 1, 2, ...
HOST_SEAT = 0

# Snapshot phases of one player (the same names the player states use).
SETUP, FLIGHT, CLEARED, ELIMINATED = "setup", "flight", "cleared", "eliminated"
WAITING = "waiting"

# Why a match ended / how a player finished.
CLEAR, TIMEOUT, NO_LIVES, LEFT = "clear", "timeout", "no_lives", "left"
PLAYING = "playing"
# Latency slack for a clear reported just before the deadline (or a claim
# that is a little ahead of the host's clock).
CLEAR_GRACE_S = 0.5


def other_seats(seat, seats):
    """Every seat but ``seat``, in order."""
    return tuple(s for s in seats if s != seat)


# --------------------------------------------------------------------- maps
@dataclass(frozen=True)
class MapChoice:
    """The map every player uses: a built-in level id, plus what it needs.

    ``seed`` is the layout seed of a generated level (Random Drift),
    ``daily_day`` the ISO day of a daily challenge.  Every player must build
    exactly the same map, so whatever the map depends on travels with it.
    """
    level_id: int
    seed: int | None = None
    daily_day: str | None = None

    def to_dict(self):
        return {"level_id": self.level_id, "seed": self.seed, "daily_day": self.daily_day}

    @classmethod
    def from_dict(cls, data):
        """Build from a message, rejecting anything malformed."""
        if not isinstance(data, dict):
            raise ValueError("map must be an object")
        level_id = data.get("level_id")
        if isinstance(level_id, bool) or not isinstance(level_id, int):
            raise ValueError("map.level_id must be an integer")
        seed = data.get("seed")
        if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
            raise ValueError("map.seed must be an integer or null")
        day = data.get("daily_day")
        if day is not None and not isinstance(day, str):
            raise ValueError("map.daily_day must be a string or null")
        return cls(level_id=level_id, seed=seed, daily_day=day)


def load_level(choice):
    """The LevelSpec for ``choice`` - the same on every machine.

    Daily maps depend on the day, generated maps on the seed, fixed levels on
    nothing; every branch is deterministic, so all ends get the same map.
    """
    from . import daily_level
    from .data import get_level

    if choice.level_id == config.DAILY_LEVEL_ID:
        day = daily_level.daily_today()
        if choice.daily_day:
            try:
                from datetime import date
                day = date.fromisoformat(choice.daily_day)
            except ValueError:
                pass
        return daily_level.daily_map(day).level
    return get_level(choice.level_id, seed=choice.seed)


def selectable_maps():
    """Level ids the lobby offers, in order: campaign, Random Drift, Daily."""
    from .data import all_levels

    ids = [lv.id for lv in all_levels()]
    if config.DAILY_LEVEL_ID not in ids:
        ids.append(config.DAILY_LEVEL_ID)
    return ids


def map_label(choice):
    """Short name of the map for the lobby (never generates a random layout)."""
    from . import daily_level
    from .data import all_levels

    if choice.level_id == config.DAILY_LEVEL_ID:
        day = choice.daily_day or daily_level.daily_today().isoformat()
        return f"Daily {day}"
    for level in all_levels():
        if level.id == choice.level_id:
            return level.name
    return f"Level {choice.level_id}"


def map_with_level(level_id, previous=None):
    """A MapChoice for ``level_id``, keeping the day/seed where they matter.

    Generated maps need a seed: the previous one is kept when it was for the
    same level, otherwise a fresh random one is drawn.  Daily maps always
    carry today's day.  Fixed levels carry neither.
    """
    import random

    from . import daily_level
    from .level_presets import is_dynamic_level

    if level_id == config.DAILY_LEVEL_ID:
        return MapChoice(level_id, daily_day=daily_level.daily_today().isoformat())
    if is_dynamic_level(level_id):
        seed = None
        if previous is not None and previous.level_id == level_id and previous.seed is not None:
            seed = previous.seed
        if seed is None:
            seed = random.SystemRandom().randint(0, 2 ** 31 - 1)
        return MapChoice(level_id, seed=seed)
    return MapChoice(level_id)


# --------------------------------------------------------------------- clock
class MatchClock:
    """The shared countdown of one match, in seconds.

    ``now`` is injectable (time.monotonic by default) so rules can be tested
    with a fake clock.  The host starts it and is the authority; the guests
    follow the host's remaining time from the state messages.
    """

    def __init__(self, duration=MATCH_DURATION, now=time.monotonic):
        self.duration = float(duration)
        self._now = now
        self._deadline = None

    @property
    def started(self):
        return self._deadline is not None

    def start(self, remaining=None):
        """Start (or restart) with ``remaining`` seconds left (default: full)."""
        left = self.duration if remaining is None else float(remaining)
        left = max(0.0, min(self.duration, left))
        self._deadline = self._now() + left
        return left

    def reset(self):
        self._deadline = None

    def remaining(self):
        if self._deadline is None:
            return self.duration
        return max(0.0, self._deadline - self._now())

    def elapsed(self):
        return self.duration - self.remaining()

    def expired(self):
        return self._deadline is not None and self.remaining() <= 0.0


def fmt_match_clock(remaining):
    """Seconds as M:SS (the match clock), rounded up so 0 only shows at the end.

    e.g. 299.4 -> '5:00', 299.0 -> '4:59', 0.2 -> '0:01'.
    """
    try:
        value = max(0.0, float(remaining))
    except (TypeError, ValueError):
        value = 0.0
    total = int(math.ceil(value - 1e-9))
    return f"{total // 60}:{total % 60:02d}"


# --------------------------------------------------------------------- ranking
@dataclass(frozen=True)
class RankEntry:
    """One row of the final ranking."""
    rank: int
    seat: int
    name: str
    status: str                 # cleared | playing | eliminated | left
    clear_time: float | None   # seconds into the match when this seat cleared
    lives: int

    def to_dict(self):
        return {"rank": self.rank, "seat": self.seat, "name": self.name,
                "status": self.status, "clear_time": self.clear_time, "lives": self.lives}

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("ranking entry must be an object")
        seat, rank = data.get("seat"), data.get("rank")
        if isinstance(seat, bool) or not isinstance(seat, int) or not 0 <= seat < MAX_PLAYERS:
            raise ValueError("ranking entry needs a seat")
        if isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
            raise ValueError("ranking entry needs a rank")
        status = data.get("status")
        if status not in (CLEARED, PLAYING, ELIMINATED, LEFT):
            status = PLAYING
        return cls(rank=rank, seat=seat, name=str(data.get("name") or "Player")[:24],
                   status=status, clear_time=_finite_or_none(data.get("clear_time")),
                   lives=max(0, int(data.get("lives") or 0)))


def rank_entries(seats, names, cleared=None, eliminated=(), left=(), lives=None):
    """The final ranking: finishers by clear time, then by lives left.

    ``cleared`` maps seat -> seconds into the match at the clear (None when
    unknown); ``eliminated`` and ``left`` are sets of seats; ``lives`` maps
    seat -> lives left.  Ties fall back to the seat order, so the ranking is
    always total and deterministic.
    """
    cleared = cleared or {}
    lives = lives or {}
    seats = tuple(seats)
    rows = []
    for seat in seats:
        if seat in cleared:
            status = CLEARED
        elif seat in left:
            status = LEFT
        elif seat in eliminated:
            status = ELIMINATED
        else:
            status = PLAYING
        rows.append((seat, str(names.get(seat) or "Player")[:24], status,
                     cleared.get(seat), max(0, int(lives.get(seat, 0) or 0))))
    rows.sort(key=lambda row: (0 if row[2] == CLEARED else 1,
                               row[3] if row[3] is not None else 0.0,
                               -row[4], row[0]))
    return tuple(RankEntry(rank=index, seat=seat, name=name, status=status,
                           clear_time=clear_time, lives=left_lives)
                 for index, (seat, name, status, clear_time, left_lives)
                 in enumerate(rows, start=1))


class MatchState:
    """Host-side referee: who cleared when, who is out, who left.

    The host ticks it with its clock; the ranking is computed when the match
    ends.  Guests never own one: they follow the host's ``result`` message.
    """

    def __init__(self, clock, seats):
        self.clock = clock
        self.seats = tuple(seats)
        self.cleared = {}          # seat -> seconds into the match at the clear
        self.eliminated = set()
        self.left = set()

    def _elapsed(self, remaining):
        duration = self.clock.duration
        claimed = _finite_or_none(remaining)
        if claimed is None:
            return max(0.0, self.clock.elapsed())
        return max(0.0, duration - max(0.0, min(duration, claimed)))

    def claim_clear(self, seat, remaining=None):
        """Record a clear; False when it does not count (unknown, left, too late).

        The clear time comes from the reported remaining match time.  It is
        capped at the host's own remaining time (plus a latency grace) so a
        client cannot claim more time than the host had, and a clear sent just
        before the deadline still counts if its message arrives a moment
        after it.
        """
        if seat not in self.seats or seat in self.cleared or seat in self.left:
            return False
        claimed = _finite_or_none(remaining)
        if claimed is not None:
            claimed = max(0.0, claimed)
            host_left = max(0.0, self.clock.remaining())
            claimed = min(claimed, host_left + CLEAR_GRACE_S)
        if self.clock.expired() and not (claimed is not None and claimed > 0.0):
            return False
        self.cleared[seat] = self._elapsed(claimed)
        return True

    def declare_eliminated(self, seat):
        if seat in self.seats:
            self.eliminated.add(seat)

    def declare_left(self, seat):
        if seat in self.seats:
            self.left.add(seat)

    def resolved(self):
        """Every seat cleared, ran out of lives or left."""
        return set(self.seats) <= (set(self.cleared) | self.eliminated | self.left)

    def active(self):
        """Seats still playing (not cleared, eliminated or gone)."""
        return set(self.seats) - set(self.cleared) - self.eliminated - self.left

    def ranking(self, names, lives=None):
        return rank_entries(self.seats, names, self.cleared, self.eliminated,
                            self.left, lives)


# --------------------------------------------------------------------- snapshot
def _finite(value, default=0.0):
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return value if math.isfinite(value) else default


def _finite_or_none(value):
    """A finite float, or None for a missing/garbage value."""
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def _point_list(value, limit=32):
    """Wire points ([[x, y], ...]) as a tuple of finite (x, y) pairs."""
    points = []
    if isinstance(value, (list, tuple)):
        for item in value[:limit]:
            try:
                points.append((_finite(item[0]), _finite(item[1])))
            except (TypeError, IndexError, KeyError):
                continue
    return tuple(points)


def _short_text(value):
    if not isinstance(value, str):
        return ""
    return value[:config.MAX_EXPR_TEXT_LEN]


@dataclass(frozen=True)
class Snapshot:
    """One player's visible state, sent to everyone else.

    It carries what the other players' half of the split screen needs: their
    formulas, where their ship is, their lives, section and phase.  The host
    also includes the match clock it owns.
    """
    seat: int
    fx: str = ""
    fy: str = ""
    phase: str = SETUP
    x: float = 0.0
    y: float = 0.0
    heading: float = 0.0
    lives: int = 0
    section: int = 0
    time_left: float = 0.0
    attempts: int = 0
    valid: bool = True
    match_left: float | None = None
    taken: tuple = ()            # centers of pickups this player already consumed
    destroyed: tuple = ()        # centers of rocks this player's shockwaves destroyed

    def to_dict(self):
        data = {"type": "state", "seat": self.seat, "fx": self.fx, "fy": self.fy,
                "phase": self.phase, "x": self.x, "y": self.y, "heading": self.heading,
                "lives": self.lives, "section": self.section, "time_left": self.time_left,
                "attempts": self.attempts, "valid": self.valid,
                "taken": [[c[0], c[1]] for c in self.taken],
                "destroyed": [[c[0], c[1]] for c in self.destroyed]}
        if self.match_left is not None:
            data["match_left"] = self.match_left
        return data

    @classmethod
    def from_dict(cls, data):
        """Build from a message; bad numbers are clamped, never trusted."""
        if not isinstance(data, dict):
            raise ValueError("state must be an object")
        seat = data.get("seat")
        if isinstance(seat, bool) or not isinstance(seat, int) or not 0 <= seat < MAX_PLAYERS:
            raise ValueError("state.seat is not a seat")
        phase = data.get("phase")
        if phase not in (SETUP, FLIGHT, CLEARED, ELIMINATED, WAITING):
            phase = SETUP
        lives = data.get("lives")
        lives = int(lives) if isinstance(lives, int) and not isinstance(lives, bool) else 0
        section = data.get("section")
        section = int(section) if isinstance(section, int) and not isinstance(section, bool) else 0
        attempts = data.get("attempts")
        attempts = int(attempts) if isinstance(attempts, int) and not isinstance(attempts, bool) else 0
        match_left = data.get("match_left")
        match_left = None if match_left is None else max(0.0, _finite(match_left))
        return cls(
            seat=seat, fx=_short_text(data.get("fx")), fy=_short_text(data.get("fy")),
            phase=phase, x=_finite(data.get("x")), y=_finite(data.get("y")),
            heading=_finite(data.get("heading")),
            lives=max(0, min(lives, 999)), section=max(0, min(section, 99)),
            time_left=max(0.0, _finite(data.get("time_left"))),
            attempts=max(0, attempts), valid=bool(data.get("valid", True)),
            match_left=match_left, taken=_point_list(data.get("taken")),
            destroyed=_point_list(data.get("destroyed")),
        )


# --------------------------------------------------------------------- wire
def encode_message(message):
    """One protocol message as a line of UTF-8 JSON (``\\n`` terminated)."""
    if not isinstance(message, dict):
        raise TypeError("a protocol message is a dict")
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_MESSAGE_BYTES:
        raise ValueError("protocol message too long")
    return data + b"\n"


def decode_message(line):
    """A received line as a message dict, or None when it is not one.

    Anything malformed is dropped (None): the link must survive a stray byte
    or an old peer, and the caller only ever sees well-formed messages.
    """
    try:
        if isinstance(line, bytes):
            line = line.decode("utf-8", "replace")
        message = json.loads(line)
    except (UnicodeError, ValueError, TypeError):
        return None
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        return None
    return message


__all__ = [
    "PROTOCOL_VERSION", "MAX_PLAYERS", "MATCH_DURATION", "MAX_MESSAGE_BYTES", "HOST_SEAT",
    "SETUP", "FLIGHT", "CLEARED", "ELIMINATED", "WAITING", "PLAYING",
    "CLEAR", "TIMEOUT", "NO_LIVES", "LEFT", "other_seats",
    "MapChoice", "load_level", "selectable_maps", "map_label", "map_with_level",
    "MatchClock", "fmt_match_clock", "RankEntry", "rank_entries", "MatchState",
    "Snapshot", "encode_message", "decode_message",
]

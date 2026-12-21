"""LAN Match (versus) rules and wire format - no pygame, no sockets.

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

PROTOCOL_VERSION = 5             # 5: two Random Drift cards (999 Easy, 998 Hard)
# 4: the host's trajectory preview choice travels with the match.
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
SHARED_LEVEL_ID = -1        # a map that came over the wire keeps this neutral id


@dataclass(frozen=True)
class MapChoice:
    """The map every player uses: a built-in level id, plus what it needs.

    ``seed`` is the layout seed of a generated level (Random Drift),
    ``daily_day`` the ISO day of a daily challenge.  A player-made or
    community level travels as ``snapshot`` (its full level data) with its
    ``label``: the other machines do not have the level, so the map has to
    carry it.  A generated level also carries the host's ``random_settings``
    (chosen templates and parameters), so every machine builds the same
    layout from the same seed.  Every player must build exactly the same
    map, so whatever the map depends on travels with it.
    """
    level_id: int
    seed: int | None = None
    daily_day: str | None = None
    snapshot: dict | None = None
    label: str | None = None
    random_settings: dict | None = None

    def to_dict(self):
        data = {"level_id": self.level_id, "seed": self.seed, "daily_day": self.daily_day}
        if self.snapshot is not None:
            data["snapshot"] = self.snapshot
            data["label"] = self.label
        if self.random_settings is not None:
            data["random"] = self.random_settings
        return data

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
        if seed is None:
            from .level_presets import is_dynamic_level
            if is_dynamic_level(level_id):
                # A generated map without its seed differs on every machine.
                raise ValueError("map.seed is required for a generated level")
        day = data.get("daily_day")
        if day is not None and not isinstance(day, str):
            raise ValueError("map.daily_day must be a string or null")
        snapshot = data.get("snapshot")
        if snapshot is not None and not isinstance(snapshot, dict):
            raise ValueError("map.snapshot must be an object or null")
        label = data.get("label")
        if label is not None and not isinstance(label, str):
            raise ValueError("map.label must be a string or null")
        random_settings = data.get("random")
        if random_settings is not None:
            from .level_presets import sanitize_random_settings
            random_settings = sanitize_random_settings(random_settings)
            if random_settings is not None and seed is None:
                # Without the seed every machine would draw a different
                # layout from the same tuning: that is a desync, not a map.
                raise ValueError("map.seed is required with random settings")
        return cls(level_id=level_id, seed=seed, daily_day=day, snapshot=snapshot,
                   label=label[:80] if label else None, random_settings=random_settings)

    def __hash__(self):
        snapshot = (json.dumps(self.snapshot, sort_keys=True, default=str)
                    if self.snapshot is not None else None)
        settings = (json.dumps(self.random_settings, sort_keys=True)
                    if self.random_settings is not None else None)
        return hash((self.level_id, self.seed, self.daily_day, self.label,
                     snapshot, settings))


def load_level(choice):
    """The LevelSpec for ``choice`` - the same on every machine.

    Daily maps depend on the day, generated maps on the seed, fixed levels on
    nothing; a shared custom/community level rebuilds from its snapshot.
    Every branch is deterministic, so all ends get the same map.
    """
    from . import daily_level
    from .data import get_level
    from .level_presets import adjusted_preset, get_preset, is_dynamic_level

    if choice.snapshot is not None:
        from dataclasses import replace

        from .data_serialization import custom_level_from_snapshot
        # The snapshot's id is the sender's local id: it could name a built-in
        # level here, so the shared map gets a neutral id of its own.
        level = replace(custom_level_from_snapshot(choice.snapshot), id=SHARED_LEVEL_ID)
        validate_shared_level(level)
        return level
    if choice.level_id == config.DAILY_LEVEL_ID:
        day = daily_level.daily_today()
        if choice.daily_day:
            try:
                from datetime import date
                day = date.fromisoformat(choice.daily_day)
            except ValueError:
                pass
        return daily_level.daily_map(day).level
    if is_dynamic_level(choice.level_id) and choice.seed is None:
        raise ValueError("a generated level needs a seed")
    if choice.random_settings is not None and is_dynamic_level(choice.level_id):
        # The host tuned the generated level: rebuild its preset from the
        # settings that travelled with the map, then generate from the seed.
        from .random_level import generate_random_level
        preset = adjusted_preset(get_preset(choice.level_id), choice.random_settings)
        return generate_random_level(choice.level_id, seed=choice.seed, preset=preset)
    return get_level(choice.level_id, seed=choice.seed)


def validate_shared_level(level):
    """Reject a peer-supplied level that could not be played safely.

    The snapshot parser checks the shape; this checks the meaning (finite
    points, sane radii, time limits and lives) for the level and every
    section, obstacle, pickup and hole, because the physics and the renderer
    assume real numbers.
    """
    def point(value, what):
        if not isinstance(value, (tuple, list)) or len(value) != 2:
            raise ValueError(f"shared level: bad {what}")
        for axis in value:
            if (isinstance(axis, bool) or not isinstance(axis, (int, float))
                    or not math.isfinite(axis) or abs(axis) > 100.0):
                raise ValueError(f"shared level: bad {what}")

    def radius(value, what):
        value = _finite_or_none(value)
        if value is None or not 0.01 <= value <= 5.0:
            raise ValueError(f"shared level: bad {what} radius")

    def limit(value, what):
        value = _finite_or_none(value)
        if value is None or not 0.1 <= value <= 120.0:
            raise ValueError(f"shared level: bad {what} time limit")

    def props(items, what):
        for item in items or ():
            center = getattr(item, "center", None)
            if center is not None:
                point(center, what)
                radius(getattr(item, "radius", None), what)

    name = getattr(level, "name", "")
    if not isinstance(name, str) or len(name) > 80:
        raise ValueError("shared level: bad name")
    point(level.start, "start")
    point(level.target_center, "target")
    radius(level.target_radius, "target")
    limit(level.time_limit, "level")
    lives = getattr(level, "lives", None)
    if isinstance(lives, bool) or not isinstance(lives, int) or not 1 <= lives <= 99:
        raise ValueError("shared level: bad lives")
    for section in getattr(level, "sections", ()) or ():
        point(section.start, "section start")
        point(section.target_center, "section target")
        radius(section.target_radius, "section target")
        limit(section.time_limit, "section")
        props(section.obstacles, "section rock")
        props(section.pickups, "section pickup")
        props(section.holes, "section hole")
    props(level.obstacles, "rock")
    props(level.pickups, "pickup")

    def holes(items, what):
        for hole in items or ():
            point(getattr(hole, "black_center", None), what)
            point(getattr(hole, "white_center", None), what)
            radius(getattr(hole, "radius", None), what)

    holes(level.holes, "hole")
    for section in getattr(level, "sections", ()) or ():
        holes(section.holes, "section hole")
    return level


def selectable_maps():
    """Level ids the lobby offers, in order: campaign, Random Drift, Daily."""
    from .data import all_levels

    ids = [lv.id for lv in all_levels()]
    if config.DAILY_LEVEL_ID not in ids:
        ids.append(config.DAILY_LEVEL_ID)
    return ids


# The lobby's map categories, in tab order.
MAP_CATEGORIES = ("fixed", "random", "custom", "community")


def selectable_map_categories(session=None, previous=None):
    """Every map a LAN Match can use, grouped by category.

    ``fixed`` holds the campaign levels and the Daily challenge, ``random``
    the generated levels, ``custom`` the player's own levels and ``community``
    the levels downloaded this session.  Custom and community levels travel as
    snapshots so the other machines can build them too.  ``previous`` keeps a
    generated map's seed and tuning while the lobby cycles through the list.
    """
    from .data import COMMUNITY_LEVELS, LEVELS, custom_level_to_snapshot
    from .level_presets import dynamic_ids

    fixed = [map_with_level(level.id, previous=previous) for level in LEVELS]
    daily = map_with_level(config.DAILY_LEVEL_ID, previous=previous)
    if daily.level_id not in {choice.level_id for choice in fixed}:
        fixed.append(daily)
    random_choices = [map_with_level(level_id, previous=previous)
                      for level_id in dynamic_ids()]
    custom = [MapChoice(level.id, snapshot=custom_level_to_snapshot(level),
                        label=level.name)
              for level in sorted(getattr(session, "custom_levels", None) or (),
                                  key=lambda lv: lv.id)]
    community = [MapChoice(level_id, snapshot=custom_level_to_snapshot(level),
                           label=level.name)
                 for level_id, level in sorted(COMMUNITY_LEVELS.items())]
    return {"fixed": fixed, "random": random_choices,
            "custom": custom, "community": community}


def selectable_map_choices(session=None, previous=None):
    """Every map a LAN Match can use, in category order (flat list)."""
    categories = selectable_map_categories(session, previous)
    return [choice for category in MAP_CATEGORIES for choice in categories[category]]


def random_summary(settings):
    """A compact description of tuned random-level settings ('' when none)."""
    if not isinstance(settings, dict) or not settings:
        return ""
    from .i18n import t

    parts = []
    if settings.get("sections"):
        parts.append(f"{int(settings['sections'])}×")
    if settings.get("time_limit"):
        parts.append(t("{seconds}s", seconds=f"{float(settings['time_limit']):.0f}"))
    if settings.get("lives"):
        parts.append(t("{count} lives", count=int(settings["lives"])))
    return " · ".join(parts)


def map_label(choice):
    """Short name of the map for the lobby (never generates a random layout)."""
    from . import daily_level
    from .data import all_levels, level_number
    from .i18n import t

    if choice.label:
        return choice.label
    if choice.snapshot is not None:
        name = choice.snapshot.get("name")
        return str(name) if name else t("Custom level")
    if choice.level_id == config.DAILY_LEVEL_ID:
        day = choice.daily_day or daily_level.daily_today().isoformat()
        return f"Daily {day}"
    for level in all_levels():
        if level.id == choice.level_id:
            summary = random_summary(choice.random_settings)
            name = t(level.name)
            return f"{name} · {summary}" if summary else name
    return t("Campaign level {level}", level=level_number(choice.level_id))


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
        settings = None
        if previous is not None and previous.level_id == level_id:
            seed = previous.seed
            settings = previous.random_settings
        if seed is None:
            seed = random.SystemRandom().randint(0, 2 ** 31 - 1)
        return MapChoice(level_id, seed=seed, random_settings=settings)
    return MapChoice(level_id)


# --------------------------------------------------------------------- clock
class MatchClock:
    """The shared countdown of one match, in seconds.

    ``now`` is injectable (time.monotonic by default) so rules can be tested
    with a fake clock.  The host starts it and is the authority; the guests
    follow the host's remaining time from the state messages.
    """

    def __init__(self, duration=MATCH_DURATION, now=time.monotonic):
        self.duration = _finite(duration, float(MATCH_DURATION))
        self.duration = max(1.0, self.duration)
        self._now = now
        self._deadline = None

    @property
    def started(self):
        return self._deadline is not None

    def start(self, remaining=None):
        """Start (or restart) with ``remaining`` seconds left (default: full)."""
        left = self.duration if remaining is None else _finite(remaining, 0.0)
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
    # _finite also survives a huge int (float(10**400) raises OverflowError)
    # and Infinity/NaN, which would break int(math.ceil(...)).
    value = max(0.0, _finite(remaining, 0.0))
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
                   lives=_safe_count(data.get("lives")))


def rank_entries(seats, names, cleared=None, eliminated=(), left=(), lives=None):
    """The final ranking: finishers by clear time, then by lives left.

    ``cleared`` maps seat -> seconds into the match at the clear (None when
    unknown); ``eliminated`` and ``left`` are sets of seats; ``lives`` maps
    seat -> lives left.  Ties fall back to the seat order, so the ranking is
    always total and deterministic.
    """
    cleared = {seat: _finite_or_none(value) if value is not None else None
               for seat, value in (cleared or {}).items()}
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
                     cleared.get(seat), _safe_count(lives.get(seat, 0))))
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
        if seat not in self.seats or seat in self.cleared or seat in self.left or seat in self.eliminated:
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


def _safe_count(value):
    """A non-negative int from the wire: Infinity/NaN/garbage become 0."""
    return max(0, int(_finite(value, 0.0)))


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
    from .text_safety import safe_text
    return safe_text(value[:config.MAX_EXPR_TEXT_LEN])


def wire_preview(value):
    """The host's trajectory preview choice from the wire: only a real True is on.

    Missing (an old peer), a string, a number or any other value reads as off,
    the match default: the choice is a yes/no, never truthy text.
    """
    return value is True


@dataclass(frozen=True)
class Snapshot:
    """One player's visible state, sent to everyone else.

    It carries what the opponent window shows of a player: their formulas,
    where their ship is, their lives, section and phase.  The host also
    includes the match clock it owns.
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
        match_left = _finite_or_none(data.get("match_left"))
        match_left = None if match_left is None else max(0.0, match_left)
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
    except (UnicodeError, ValueError, TypeError, RecursionError, MemoryError):
        return None
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        return None
    return message


__all__ = [
    "PROTOCOL_VERSION", "MAX_PLAYERS", "MATCH_DURATION", "MAX_MESSAGE_BYTES", "HOST_SEAT",
    "SETUP", "FLIGHT", "CLEARED", "ELIMINATED", "WAITING", "PLAYING",
    "CLEAR", "TIMEOUT", "NO_LIVES", "LEFT", "other_seats",
    "MapChoice", "load_level", "validate_shared_level", "selectable_maps", "map_label",
    "MAP_CATEGORIES", "selectable_map_categories", "selectable_map_choices",
    "map_with_level", "random_summary", "SHARED_LEVEL_ID",
    "MatchClock", "fmt_match_clock", "RankEntry", "rank_entries", "MatchState",
    "Snapshot", "encode_message", "decode_message", "wire_preview",
]

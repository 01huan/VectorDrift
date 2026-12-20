"""Data models for the account subsystem."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Set

from ..replay import newest_records


def _section_field(value: Any) -> Optional[int]:
    """A saved coin key's section index (>= 0), or None when it is broken."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _finite_float(value: Any) -> Optional[float]:
    """Return ``value`` as a float, or None when it is not a finite number."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _finite_json(value: Any) -> Any:
    """Return a copy of a JSON-like value with non-finite floats removed.

    ``jsonb`` rejects ``NaN``/``Infinity``, so the free-form fields (``stats``,
    ``replays``) are cleaned recursively: a non-finite number becomes None and
    containers keep their shape.  Finite values are returned unchanged.
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {
            str(key) if isinstance(key, float) and not math.isfinite(key) else key:
            _finite_json(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_finite_json(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_finite_json(item) for item in value)
    return value


def _sorted_ids(values: Any) -> list:
    """Sorted ids for a row; non-finite numbers are dropped.

    A damaged set can mix types (a number next to a ship name), which plain
    ``sorted`` refuses: fall back to sorting by text instead of raising.
    """
    items = []
    for item in (values or ()):
        if isinstance(item, float) and not math.isfinite(item):
            continue
        items.append(_finite_json(item))
    try:
        return sorted(items)
    except TypeError:
        return sorted(items, key=str)


@dataclass
class AccountUser:
    id: str
    email: Optional[str] = None
    name: Optional[str] = None          # 註冊時輸入的帳號名稱（顯示用，非登入信箱）
    email_confirmed: bool = False
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None


class ReplaysPropertiesMixin:
    """Back-compat aliases for the launch/replay records stored in ``replays``."""

    @property
    def launch_records(self):
        return self.replays

    @launch_records.setter
    def launch_records(self, value):
        self.replays = list(value or [])

    @property
    def replay_records(self):
        return self.replays

    @replay_records.setter
    def replay_records(self, value):
        self.replays = list(value or [])

    @property
    def launches(self):
        return self.replays

    @launches.setter
    def launches(self, value):
        self.replays = list(value or [])


@dataclass
class PlayerProfile(ReplaysPropertiesMixin):
    user_id: str
    display_name: Optional[str] = None
    money: int = 0
    owned_ships: Set[str] = field(default_factory=lambda: {"ship01"})
    purchased_items: Set[str] = field(default_factory=set)
    records: Dict[int, float] = field(default_factory=dict)
    # (level_id, (x, y)) or (level_id, (x, y), section) past the first section
    collected_money_pickups: Set[tuple] = field(default_factory=set)
    stats: Dict[str, Any] = field(default_factory=dict)
    updated_at: Optional[str] = None
    replays: list = field(default_factory=list)


    def to_row(self) -> dict:
        # NaN/Infinity are not valid jsonb: PostgreSQL rejects the whole row,
        # so one bad value would make every later cloud save fail.  Drop,
        # clamp or null them instead of emitting them.
        records = {}
        for key, value in self.records.items():
            number = _finite_float(value)
            if number is not None:
                records[str(key)] = number
        pickups = []
        for key in self.collected_money_pickups:
            # (level_id, (x, y)) or, past a level's first section,
            # (level_id, (x, y), section): section 0 keeps the old shape.
            try:
                lid, coord = int(key[0]), key[1]
                section = int(key[2]) if len(key) > 2 else 0
            except (TypeError, ValueError, IndexError, OverflowError):
                continue
            x, y = _finite_float(coord[0]), _finite_float(coord[1])
            if x is None or y is None:
                continue
            pickups.append([lid, [x, y], section] if section > 0 else [lid, [x, y]])
        try:
            money = int(self.money)
        except (TypeError, ValueError, OverflowError):
            money = 0
        row = {
            "id": self.user_id,
            "display_name": self.display_name if isinstance(self.display_name, str) else None,
            "money": money,
            "owned_ships": _sorted_ids(self.owned_ships),
            "purchased_items": _sorted_ids(self.purchased_items),
            "records": records,
            "collected_money_pickups": pickups,
            "stats": _finite_json(self.stats),
            "replays": _finite_json(newest_records(self.replays)),
        }
        # The schema declares updated_at not null default now(): an explicit
        # JSON null would override the default, so leave the key out instead.
        if self.updated_at is not None:
            row["updated_at"] = str(self.updated_at)
        return row

    @staticmethod
    def from_row(row: dict, user_id: str) -> "PlayerProfile":
        """Build a profile from a stored row, tolerating a damaged one.

        The row may come from an old save or a public cloud table, so every
        container is type-checked: a corrupt field falls back to its default
        instead of breaking login.
        """
        row = row if isinstance(row, dict) else {}

        records_raw = row.get("records")
        records: Dict[int, float] = {}
        if isinstance(records_raw, dict):
            for k, v in records_raw.items():
                number = _finite_float(v)
                if number is None:
                    continue
                try:
                    records[int(k)] = number
                except (TypeError, ValueError, OverflowError):
                    continue

        pickups_raw = row.get("collected_money_pickups")
        pickups: Set[tuple] = set()
        for item in (pickups_raw if isinstance(pickups_raw, (list, tuple)) else ()):
            try:
                lid = int(item[0])
                coord = item[1]
                x = _finite_float(coord[0])
                y = _finite_float(coord[1])
            except (TypeError, ValueError, IndexError, KeyError, OverflowError):
                continue
            if x is None or y is None:
                continue
            section = _section_field(item[2]) if len(item) > 2 else 0
            if section is None:
                continue
            pickups.add((lid, (x, y), section) if section > 0 else (lid, (x, y)))

        def _string_set(value):
            # A bare string is one id, not an iterable of characters.
            if isinstance(value, str):
                return {value}
            try:
                source = list(value) if value else []
            except TypeError:
                return set()
            items = set()
            for item in source:
                # A stored list can carry a non-finite number; it is no id.
                if isinstance(item, float) and not math.isfinite(item):
                    continue
                try:
                    items.add(item)
                except TypeError:
                    # An unhashable entry (nested list/dict) is no id either.
                    continue
            return items

        try:
            money = int(row.get("money") or 0)
        except (TypeError, ValueError, OverflowError):
            money = 0

        stats = row.get("stats")
        replays = (row.get("replays") or row.get("launch_records")
                   or row.get("replay_records") or row.get("launches"))
        display_name = row.get("display_name")
        updated_at = row.get("updated_at")
        return PlayerProfile(
            user_id=user_id,
            display_name=display_name if isinstance(display_name, str) else None,
            money=money,
            owned_ships=_string_set(row.get("owned_ships")) or {"ship01"},
            purchased_items=_string_set(row.get("purchased_items")),
            records=records,
            collected_money_pickups=pickups,
            stats=_finite_json(stats) if isinstance(stats, dict) else {},
            replays=_finite_json(list(replays)) if isinstance(replays, (list, tuple)) else [],
            updated_at=str(updated_at) if updated_at is not None else None,
        )

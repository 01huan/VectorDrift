"""Data models for the account subsystem."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Set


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
    collected_money_pickups: Set[tuple[int, tuple[float, float]]] = field(default_factory=set)
    stats: Dict[str, Any] = field(default_factory=dict)
    updated_at: Optional[str] = None
    replays: list = field(default_factory=list)


    def to_row(self) -> dict:
        return {
            "id": self.user_id,
            "display_name": self.display_name,
            "money": int(self.money),
            "owned_ships": sorted(self.owned_ships),
            "purchased_items": sorted(self.purchased_items),
            "records": {str(k): float(v) for k, v in self.records.items()},
            "collected_money_pickups": [
                [int(lid), [float(c[0]), float(c[1])]] for (lid, c) in self.collected_money_pickups
            ],
            "stats": self.stats,
            "replays": list((self.replays or [])[-10:]),
            "updated_at": self.updated_at,
        }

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
                try:
                    records[int(k)] = float(v)
                except (TypeError, ValueError, OverflowError):
                    continue

        pickups_raw = row.get("collected_money_pickups")
        pickups: Set[tuple[int, tuple[float, float]]] = set()
        for item in (pickups_raw if isinstance(pickups_raw, (list, tuple)) else ()):
            try:
                lid = int(item[0])
                coord = item[1]
                pickups.add((lid, (float(coord[0]), float(coord[1]))))
            except (TypeError, ValueError, IndexError, KeyError):
                continue

        def _string_set(value):
            # A bare string is one id, not an iterable of characters.
            if isinstance(value, str):
                return {value}
            try:
                return set(value) if value else set()
            except TypeError:
                return set()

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
            stats=stats if isinstance(stats, dict) else {},
            replays=list(replays) if isinstance(replays, (list, tuple)) else [],
            updated_at=str(updated_at) if updated_at is not None else None,
        )

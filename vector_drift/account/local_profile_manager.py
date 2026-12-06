"""Local persistence for guest (non-authenticated) profiles."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Optional

from .errors import ProfileError
from .models import PlayerProfile
from .persistence import atomic_write_text, default_dir

# The last written content per path, as a JSON fingerprint (the row without
# updated_at): LocalProfileManager.save() skips a save whose game data equals
# it.  A string cannot be mutated by a caller after the save, unlike the
# profile object it came from.
_last_written: dict = {}

log = logging.getLogger(__name__)


def _fingerprint(row: dict) -> str:
    """The comparable content of a profile row (the timestamp is not content)."""
    return json.dumps({key: value for key, value in row.items() if key != "updated_at"},
                      sort_keys=True, ensure_ascii=False, default=str)


def _storage_path() -> Path:
    return default_dir() / "guest_profile.json"


class LocalProfileManager:
    def __init__(self, path: Optional[Path] = None) -> None:
        # The default (~/.vector_drift) is resolved lazily so merely
        # constructing the manager does not create the folder.
        self._path: Optional[Path] = Path(path) if path is not None else None

    @property
    def path(self) -> Path:
        if self._path is None:
            self._path = _storage_path()
        return self._path

    def exists(self) -> bool:
        return self.path.exists()

    def save(self, profile_or_session: Any = None) -> None:
        profile = self._coerce(profile_or_session)
        if profile is None:
            return
        row = profile.to_row()
        fingerprint = _fingerprint(row)
        if _last_written.get(self.path) == fingerprint:
            return  # nothing changed since the last write: skip it
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, json.dumps(row, ensure_ascii=False))
            _last_written[self.path] = fingerprint
        except OSError as exc:
            raise ProfileError(f"Failed to save local profile: {exc}") from exc

    def save_profile(self, profile: PlayerProfile) -> None:
        self.save(profile)

    def save_session(self, session: Any) -> None:
        from .integration import session_to_profile
        try:
            profile = session_to_profile(session, "guest")
        except Exception:
            return
        self.save(profile)

    def load(self) -> Optional[PlayerProfile]:
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError:
            return None
        except ValueError:              # bad JSON or bad UTF-8
            self._keep_unreadable()
            return None
        if not isinstance(data, dict):
            self._keep_unreadable()
            return None
        try:
            return PlayerProfile.from_row(data, data.get("id") or "guest")
        except Exception:
            self._keep_unreadable()
            return None

    def _keep_unreadable(self) -> None:
        """Copy a save that cannot be read next to it before it is replaced.

        The game then starts as a new guest and its next save overwrites the
        file, so without the copy a damaged save would be gone for good.  The
        copy is named after its content, so loading the same file again does
        not pile up copies.  Best-effort: a failed copy never blocks a load.
        """
        try:
            raw = self.path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()[:8]
            backup = self.path.with_name(f"{self.path.name}.corrupt-{digest}")
            if not backup.exists():
                backup.write_bytes(raw)
                log.warning("unreadable guest save kept as %s", backup)
        except OSError as exc:
            log.warning("could not keep the unreadable guest save: %s", exc)

    def clear(self) -> None:
        try:
            if self.path.exists():
                self.path.unlink()
        except OSError:
            pass
        _last_written.pop(self.path, None)

    def delete_profile(self) -> None:
        self.clear()

    @staticmethod
    def _coerce(value: Any) -> Optional[PlayerProfile]:
        if value is None:
            return None
        if isinstance(value, PlayerProfile):
            return value
        if hasattr(value, "money") and hasattr(value, "records"):
            try:
                from .integration import session_to_profile
                return session_to_profile(value, "guest")
            except Exception:
                return None
        if isinstance(value, dict):
            try:
                return PlayerProfile.from_row(value, value.get("id") or "guest")
            except Exception:
                return None
        return None






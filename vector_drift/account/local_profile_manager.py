"""Local persistence for guest (non-authenticated) profiles."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .errors import ProfileError
from .models import PlayerProfile
from .persistence import atomic_write_text, default_dir
from .profile_manager import _ts_gte

# The last written content per path: (JSON fingerprint of the row without
# updated_at, updated_at).  LocalProfileManager.save() skips a save whose game
# data equals it, unless the save carries an older timestamp (a migration or a
# mirror whose date must not look newer than it is).  A tuple cannot be mutated
# by a caller after the save, unlike the profile object it came from.
_last_written: dict = {}

# Paths holding a save that could not be read and could not be moved or
# copied aside.  save() must never overwrite one of them: the file may be the
# only copy of the player's progress.  Entries clear as soon as a quarantine
# succeeds.
_unsafe_to_overwrite: set = set()

log = logging.getLogger(__name__)


def _fingerprint(row: dict) -> str:
    """The comparable content of a profile row (the timestamp is not content)."""
    return json.dumps({key: value for key, value in row.items() if key != "updated_at"},
                      sort_keys=True, ensure_ascii=False, default=str)


def _nothing_to_add(fingerprint: str, updated_at, stored: tuple) -> bool:
    """True when ``stored`` already holds this content and is not older.

    A save that would only refresh updated_at is skipped: unchanged data must
    not look newer than it is.  An older timestamp is still written, so a
    migration (or a mirror whose date is not trusted) can restore the real one.
    """
    stored_fingerprint, stored_updated_at = stored
    if stored_fingerprint != fingerprint:
        return False
    if updated_at == stored_updated_at:
        return True
    return _ts_gte(updated_at, stored_updated_at)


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
        if self.path in _unsafe_to_overwrite:
            # Last chance to keep the only copy of an unreadable save.
            self._quarantine_unreadable()
            if self.path in _unsafe_to_overwrite:
                raise ProfileError(
                    f"Refusing to overwrite the unreadable local profile: {self.path}")
        row = profile.to_row()
        fingerprint = _fingerprint(row)
        last = _last_written.get(self.path)
        if last is not None and self.path.exists() and _nothing_to_add(
                fingerprint, row.get("updated_at"), last):
            return  # nothing changed since the last write: skip it
        on_disk = self._read_row()
        if on_disk is not None and _nothing_to_add(
                fingerprint, row.get("updated_at"),
                (_fingerprint(on_disk), on_disk.get("updated_at"))):
            # The file already holds this content: rewriting it would only
            # refresh updated_at.  A save made at sign-in would then make
            # unchanged local data look newer than the cloud profile it is
            # compared against, and the stale local copy would win.
            _last_written[self.path] = (_fingerprint(on_disk), on_disk.get("updated_at"))
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, json.dumps(row, ensure_ascii=False))
            _last_written[self.path] = (fingerprint, row.get("updated_at"))
        except OSError as exc:
            raise ProfileError(f"Failed to save local profile: {exc}") from exc

    def _read_row(self) -> Optional[dict]:
        """The save already on disk as a row, or None when unreadable.

        Best-effort: an unreadable or damaged file gives None and the save
        proceeds as before.
        """
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
        return data if isinstance(data, dict) else None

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
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:       # new player: nothing saved yet
            return None
        except OSError as exc:           # the save exists but cannot be read
            log.warning("could not read the guest save %s: %s", self.path, exc)
            self._quarantine_unreadable()
            return None
        except ValueError:              # bad UTF-8
            self._keep_unreadable()
            return None
        # The file is readable again: a later save must not quarantine it.
        # (A parse failure below re-adds the mark if the copy also fails.)
        _unsafe_to_overwrite.discard(self.path)
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):     # bad JSON or bad UTF-8, too deep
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
            _unsafe_to_overwrite.discard(self.path)
        except OSError as exc:
            log.warning("could not keep the unreadable guest save: %s", exc)
            _unsafe_to_overwrite.add(self.path)

    def _quarantine_unreadable(self) -> Optional[Path]:
        """Move a save that cannot be read aside before it can be replaced.

        The game continues as a new guest and its next save writes a fresh
        file, so the unreadable one must be preserved first.  A rename is
        preferred: it needs no read permission on the file and leaves nothing
        at the original path for the next save to overwrite.  If the rename is
        refused, a copy is kept instead.  If neither works the path is
        remembered so save() refuses to destroy the only copy.
        """
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        backup = self.path.with_name(f"{self.path.name}.unreadable-{stamp}")
        try:
            self.path.rename(backup)
        except FileNotFoundError:       # gone already: nothing to protect
            _unsafe_to_overwrite.discard(self.path)
            return None
        except OSError as move_exc:
            try:
                raw = self.path.read_bytes()
            except FileNotFoundError:
                _unsafe_to_overwrite.discard(self.path)
                return None
            except OSError as read_exc:
                log.warning("could not keep the unreadable guest save %s: %s (%s)",
                            self.path, move_exc, read_exc)
                _unsafe_to_overwrite.add(self.path)
                return None
            backup = self.path.with_name(
                f"{self.path.name}.unreadable-{hashlib.sha256(raw).hexdigest()[:8]}")
            try:
                if not backup.exists():
                    backup.write_bytes(raw)
            except OSError as exc:
                log.warning("could not keep the unreadable guest save %s: %s",
                            self.path, exc)
                _unsafe_to_overwrite.add(self.path)
                return None
        _unsafe_to_overwrite.discard(self.path)
        _last_written.pop(self.path, None)   # the next save must write again
        log.warning("unreadable guest save kept as %s", backup)
        return backup

    def clear(self) -> None:
        try:
            if self.path.exists():
                self.path.unlink()
        except OSError:
            pass
        _last_written.pop(self.path, None)
        _unsafe_to_overwrite.discard(self.path)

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






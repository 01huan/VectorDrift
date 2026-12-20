"""Local persistence of auth session (refresh token only, never password)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .errors import AccountError
from .persistence import atomic_write_text, default_dir

# Auth callbacks run on SDK threads while the game saves or clears the same
# file: every operation goes through this one lock so operations cannot
# interleave.  save() is still a blind overwrite of a whole snapshot, so a
# caller that must not lose a newer rotation uses merge() instead.
_lock = threading.RLock()


def _storage_path() -> Path:
    return default_dir() / "account_session.json"


class SessionManager:
    def __init__(self, path: Optional[Path] = None) -> None:
        self._path = path or _storage_path()

    def save(self, data: Dict[str, Any],
             unless: Optional[Callable[[], bool]] = None) -> None:
        """Write the session; ``unless`` is re-checked under the lock first.

        A caller that must lose to a sign-out passes a predicate such as
        ``lambda: epoch != current_epoch()``: the check cannot be raced
        between the decision and the write.
        """
        with _lock:
            if unless is not None and unless():
                return
            self._save(data)

    def _save(self, data: Dict[str, Any]) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(
                self._path,
                json.dumps(data, ensure_ascii=False),
                private=True,
            )
        except OSError as exc:
            raise AccountError(f"Failed to save session: {exc}") from exc

    def load(self) -> Optional[Dict[str, Any]]:
        """The saved session, or None when it is missing or unreadable.

        Only a JSON object counts: a damaged file holding a list or a scalar
        must not reach the restore code as if it were a session.
        """
        with _lock:
            return self._load()

    def _load(self) -> Optional[Dict[str, Any]]:
        if not self._path.exists():
            return None
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            return None
        return data if isinstance(data, dict) else None

    def merge(self, unless: Optional[Callable[[], bool]] = None, **fields: Any) -> None:
        """Update the saved session in one locked read-modify-write.

        Only the given fields change: a token rotation must keep the saved
        user_id/email, and a None value never erases a known one.  ``unless``
        is re-checked under the lock, so a callback that must not write after
        a sign-out (``signed_out.is_set``) can never resurrect the session.
        """
        changed = {key: value for key, value in fields.items() if value is not None}
        if not changed:
            return
        with _lock:
            if unless is not None and unless():
                return
            data = self._load() or {}
            data.update(changed)
            self._save(data)

    def clear(self) -> None:
        with _lock:
            try:
                if self._path.exists():
                    self._path.unlink()
            except OSError:
                pass

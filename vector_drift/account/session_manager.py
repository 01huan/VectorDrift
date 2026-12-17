"""Local persistence of auth session (refresh token only, never password)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from .errors import AccountError
from .persistence import atomic_write_text, default_dir


def _storage_path() -> Path:
    return default_dir() / "account_session.json"


class SessionManager:
    def __init__(self, path: Optional[Path] = None) -> None:
        self._path = path or _storage_path()

    def save(self, data: Dict[str, Any]) -> None:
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
        if not self._path.exists():
            return None
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def clear(self) -> None:
        try:
            if self._path.exists():
                self._path.unlink()
        except OSError:
            pass

"""A local record of what happened while playing on this computer.

Each event is one JSON line in ``~/.vector_drift/play_log.jsonl`` (UTF-8):
``{"v": 1, "t": "2026-12-17T14:03:22", "event": "launch", ...fields}``.
It records what happened on this computer, not who played: there is no
player id. The file is never uploaded and is not part of the cloud save;
tools/play_report.py reads it. Deleting the file clears it.

Writing must never stop the game: every failure (full disk, no permission,
a value JSON cannot hold) is swallowed, with one warning per PlayLog. The
file is opened, appended to and closed for every event, which takes far less
than a millisecond, so it runs on the main thread. A file over MAX_BYTES
becomes ``play_log.1.jsonl`` (replacing the older one) and a new file starts.
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

FORMAT_VERSION = 1
MAX_TEXT = 500                      # longest string kept in a field (characters)
MAX_BYTES = 10 * 1024 * 1024        # a larger file is moved aside before the next write


def _clip(value):
    """``value`` with every string cut to MAX_TEXT characters (lists and dicts too)."""
    if isinstance(value, str):
        return value[:MAX_TEXT]
    if isinstance(value, (list, tuple)):
        return [_clip(item) for item in value]
    if isinstance(value, dict):
        return {key: _clip(item) for key, item in value.items()}
    return value


def rotated_path(path):
    """Where a full log goes: play_log.jsonl -> play_log.1.jsonl."""
    path = Path(path)
    return path.with_name(f"{path.stem}.1{path.suffix}")


class PlayLog:
    max_bytes = MAX_BYTES

    def __init__(self, path, enabled=lambda: True):
        self.path = Path(path)
        self.enabled = enabled          # enabled() -> False: nothing is written
        self._warned = False

    def record(self, event, /, **fields):
        """Append one event; True when it was written. Never raises."""
        try:
            if not self.enabled():
                return False
            entry = {"v": FORMAT_VERSION, "t": datetime.now().isoformat(timespec="seconds"),
                     "event": event}
            for key, value in fields.items():
                entry.setdefault(key, _clip(value))
            line = json.dumps(entry, ensure_ascii=False, allow_nan=False) + "\n"
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._rotate()
            with open(self.path, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(line)
            return True
        except Exception:               # noqa: BLE001 - the log must never stop the game
            if not self._warned:
                self._warned = True
                log.warning("could not write the play log %s", self.path, exc_info=True)
            return False

    def _rotate(self):
        try:
            size = self.path.stat().st_size
        except FileNotFoundError:
            return
        if size > self.max_bytes:
            os.replace(self.path, rotated_path(self.path))

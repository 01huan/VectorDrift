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
Each event is one O_APPEND write, so concurrent writers never interleave a
line; writers in one process are serialized, and on Windows a one-byte file
lock covers the CRT's seek-then-write. Rotation is not locked across
processes: two processes rotating at once can move a just-written event into
the rotated file, so concurrent writers should not share a log that rotates.
"""

import json
import logging
import os
import threading
from datetime import datetime
from pathlib import Path

try:
    import msvcrt                       # Windows: lock around the append
except ImportError:                     # POSIX: O_APPEND writes are already atomic
    msvcrt = None

log = logging.getLogger(__name__)

FORMAT_VERSION = 1
MAX_TEXT = 500                      # longest string kept in a field (characters)
MAX_BYTES = 10 * 1024 * 1024        # a larger file is moved aside before the next write

# Rotation and append must stay together within one process: without this,
# two threads could rotate between each other's stat and write.  Across
# processes the single O_APPEND write (plus the Windows lock) keeps lines whole.
_WRITE_LOCK = threading.Lock()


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
            data = line.encode("utf-8")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with _WRITE_LOCK:
                self._rotate()
                self._append(data)
            return True
        except Exception:               # noqa: BLE001 - the log must never stop the game
            if not self._warned:
                self._warned = True
                log.warning("could not write the play log %s", self.path, exc_info=True)
            return False

    def _append(self, data):
        """Append one encoded line whole, even while other writers append."""
        # "ab" opens with O_APPEND; one os.write per event keeps the line
        # together (a buffered text write could interleave or lose it).
        with open(self.path, "ab") as handle:
            fd = handle.fileno()
            if msvcrt is not None:
                # Windows' CRT seeks to the end just before writing, so two
                # processes can still overwrite each other: lock byte 0.
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
            try:
                os.write(fd, data)
            finally:
                if msvcrt is not None:
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

    def _rotate(self):
        """Move a full log aside; a failed move never drops the event."""
        try:
            size = self.path.stat().st_size
        except OSError:
            return
        if size > self.max_bytes:
            try:
                os.replace(self.path, rotated_path(self.path))
            except OSError:
                # Another process may have rotated it first, or the file is
                # locked: keep appending to the current file anyway.
                pass

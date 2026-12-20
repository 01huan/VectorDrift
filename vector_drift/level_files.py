"""Level files: export and import a level as JSON.

The editor already serializes a level for the community upload; this module
turns the same document into a plain ``.json`` file so a level can be backed
up or shared offline, and reads it back.  An imported file is untrusted input
(it may come from another player), so it goes through
:func:`vector_drift.data_public.level_spec_from_public` - the validator used
for community levels - before it can reach the editor.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from .data_public import level_spec_from_public
from .data_serialization import custom_level_to_snapshot

LEVEL_FILE_SUFFIX = ".json"
# Generous: the validator caps object counts and coordinates, so a real level
# is a few KiB.  The cap only stops a broken/hostile file from being loaded
# into memory whole.
LEVEL_FILE_MAX_BYTES = 2 * 1024 * 1024

_INVALID_FILE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Windows names a device from the part of a file name before the first dot,
# extension or not: "CON.json" is still the console.
_RESERVED_NAMES = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])$", re.IGNORECASE)


class FileDialogUnavailable(RuntimeError):
    """No native file dialog on this system (e.g. tkinter is not installed)."""


def safe_file_stem(name):
    """A portable file name (no extension) for a level called ``name``."""
    stem = _INVALID_FILE_CHARS.sub("_", str(name or ""))
    stem = " ".join(stem.split()).strip(" .")
    stem = stem[:60].rstrip(" .") or "level"
    # Windows names a device from the part before the first dot (and ignores
    # trailing spaces there): "CON.json" and "CON .txt" are still the console.
    head, dot, rest = stem.partition(".")
    if _RESERVED_NAMES.match(head.rstrip(" .")):
        stem = head.rstrip(" .") + "_" + dot + rest
    return stem


def level_file_text(level):
    """The JSON document written by Export (the community level_data shape)."""
    return json.dumps(custom_level_to_snapshot(level), ensure_ascii=False, indent=2)


def parse_level_file(text, level_id):
    """Validate an imported level document and return a ``LevelSpec``.

    ``level_id`` is the local id handed to the validator; the id stored in the
    file is ignored on purpose, exactly as for community uploads.  Raises
    ``ValueError`` with a readable message for bad JSON or invalid level data.
    """
    if not isinstance(text, str):
        raise ValueError("level file must be text")
    if len(text) > LEVEL_FILE_MAX_BYTES:
        raise ValueError("level file is too large")
    if text.startswith("\ufeff"):        # a UTF-8 BOM (Notepad, PowerShell)
        text = text[1:]
    try:
        raw = json.loads(text)
    except RecursionError as exc:        # deeply nested arrays
        raise ValueError("not valid JSON (too deeply nested)") from exc
    except ValueError as exc:
        raise ValueError(f"not valid JSON ({exc})") from exc
    try:
        spec = level_spec_from_public(raw, level_id)
    except (TypeError, OverflowError) as exc:
        # The validator covers normal bad input itself, but a JSON integer
        # too large for a float, or an unexpected container, can still escape.
        raise ValueError(f"invalid level data ({exc})") from exc
    try:
        spec.name.encode("utf-8")
    except UnicodeEncodeError as exc:     # lone surrogate: cannot be drawn or saved
        raise ValueError("name contains characters that cannot be displayed") from exc
    return spec


def read_level_file(path, level_id):
    """Read and validate a level file; returns a ``LevelSpec``."""
    path = Path(path)
    if path.stat().st_size > LEVEL_FILE_MAX_BYTES:
        raise ValueError("level file is too large")
    # utf-8-sig accepts plain UTF-8 too, and strips the BOM some editors add.
    return parse_level_file(path.read_text(encoding="utf-8-sig"), level_id)


def write_level_text(text, path):
    """Write already-serialized level JSON to ``path``; returns the path.

    The text goes through a temporary file first, so an interrupted write can
    never leave a half-written level behind.
    """
    path = Path(path)
    if path.suffix.lower() != LEVEL_FILE_SUFFIX:
        path = path.with_name(path.name + LEVEL_FILE_SUFFIX)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return path


def write_level_file(level, path):
    """Write ``level`` to ``path`` (adding ``.json`` when missing); returns it."""
    return write_level_text(level_file_text(level), path)


def _ui_text(key):
    """Translate a dialog title (i18n is imported lazily, like tkinter)."""
    from .i18n import t

    return t(key)


def _dialog_root():
    """A hidden, topmost Tk root so the dialog opens above the game window."""
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:  # noqa: BLE001 - not every Tk build supports attributes
        pass
    return root


def ask_open_level_path():
    """Ask for a level file to import; ``None`` when the player cancels."""
    try:
        from tkinter import filedialog

        root = _dialog_root()
        try:
            chosen = filedialog.askopenfilename(
                parent=root,
                title=_ui_text("Import level"),
                filetypes=[("Vector Drift level", f"*{LEVEL_FILE_SUFFIX}"),
                           ("All files", "*.*")],
            )
        finally:
            root.destroy()
    except Exception as exc:  # noqa: BLE001 - no tkinter/display: report, never crash
        raise FileDialogUnavailable(str(exc)) from exc
    return Path(chosen) if chosen else None


def ask_save_level_path(default_name="level"):
    """Ask where to export a level; ``None`` when the player cancels."""
    try:
        from tkinter import filedialog

        root = _dialog_root()
        try:
            chosen = filedialog.asksaveasfilename(
                parent=root,
                title=_ui_text("Export level"),
                defaultextension=LEVEL_FILE_SUFFIX,
                initialfile=f"{safe_file_stem(default_name)}{LEVEL_FILE_SUFFIX}",
                filetypes=[("Vector Drift level", f"*{LEVEL_FILE_SUFFIX}"),
                           ("All files", "*.*")],
            )
        finally:
            root.destroy()
    except Exception as exc:  # noqa: BLE001 - no tkinter/display: report, never crash
        raise FileDialogUnavailable(str(exc)) from exc
    return Path(chosen) if chosen else None


__all__ = [
    "LEVEL_FILE_SUFFIX", "LEVEL_FILE_MAX_BYTES", "FileDialogUnavailable",
    "safe_file_stem", "level_file_text", "parse_level_file",
    "read_level_file", "write_level_text", "write_level_file",
    "ask_open_level_path", "ask_save_level_path",
]

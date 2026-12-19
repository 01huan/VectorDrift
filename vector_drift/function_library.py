"""The Block Workshop's library: the force functions the player saved.

A saved function is a named pair of expressions (``Fx`` and ``Fy``) the player
wrote in the Block Workshop.  The library belongs to the player profile (the
local file and the cloud profile), so the functions survive a restart just
like the custom levels do.

Functions that came from the Community carry their origin with them
(``source="community"`` and ``community_id``), so the game can attribute the
usage statistics to the published row and the lab can show where a function
came from.

The module only knows about the data: the lab screen and the blocks menu
(a saved function is a block) use it to store, list and restore the functions.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from typing import Any, Iterable, Optional
from .community_function_browse import (
    MAX_DESCRIPTION_LEN,
    normalize_tags,
    parse_tags,
)

# A name is short enough to fit in a list row and a button.
MAX_NAME_LEN = 40
# How many functions one player may keep.
MAX_FUNCTIONS = 60
DEFAULT_NAME = "Untitled"
# Stored origin fields are short ids, not free text.
MAX_SOURCE_LEN = 40
MAX_COMMUNITY_ID_LEN = 80


@dataclass(frozen=True)
class SavedFunction:
    """A named pair of force expressions.

    ``source`` is ``"community"`` for a function imported from the Community
    page and ``None`` for one the player wrote.  ``community_id`` is the
    community row UUID an imported function came from (``None`` otherwise);
    it is what lets the game attribute usage to the published function.
    """

    id: str
    name: str
    fx: str
    fy: str
    description: str = ""
    tags: tuple = ()
    source: Optional[str] = None
    community_id: Optional[str] = None
    # The blocks it was made from (builder.BlockList.to_dicts), when it was
    # written on the Blocks tab; () for a typed function. Loading it restores
    # the blocks, so a function made of blocks stays made of blocks.
    blocks: tuple = ()

    @property
    def from_community(self) -> bool:
        """True when the function was imported from the Community page."""
        return self.source == "community" or bool(self.community_id)

    def to_row(self) -> dict:
        """The plain data written into the player profile."""
        row = {"id": self.id, "name": self.name, "fx": self.fx, "fy": self.fy}
        if self.description:
            row["description"] = self.description
        if self.tags:
            row["tags"] = list(self.tags)
        if self.source:
            row["source"] = self.source
        if self.community_id:
            row["community_id"] = self.community_id
        if self.blocks:
            row["blocks"] = [dict(entry) for entry in self.blocks]
        return row

    @staticmethod
    def from_row(row: Any) -> Optional["SavedFunction"]:
        """Read one profile row; None when the row is not a function."""
        if not isinstance(row, dict):
            return None
        fx, fy = row.get("fx"), row.get("fy")
        if not isinstance(fx, str) or not isinstance(fy, str):
            return None
        raw_id = row.get("id")
        fid = str(raw_id) if isinstance(raw_id, (str, int)) and str(raw_id) else new_id()
        raw_blocks = row.get("blocks")
        blocks = (tuple(dict(entry) for entry in raw_blocks if isinstance(entry, dict))
                  if isinstance(raw_blocks, list) else ())
        return SavedFunction(
            id=fid, name=clean_name(row.get("name")), fx=fx, fy=fy,
            description=clean_description(row.get("description")),
            tags=clean_tags(row.get("tags")),
            source=clean_source(row.get("source")),
            community_id=clean_community_id(row.get("community_id")),
            blocks=blocks,
        )


def new_id() -> str:
    """A fresh id for a new function."""
    return uuid.uuid4().hex


def clean_name(name: Any) -> str:
    """A usable name: one line, not too long, never empty."""
    if not isinstance(name, str):
        name = ""
    name = " ".join(name.split())          # line breaks and runs of spaces become one space
    name = name[:MAX_NAME_LEN]
    return name or DEFAULT_NAME


def clean_description(description: Any) -> str:
    """A usable description: whitespace-collapsed, never too long."""
    if not isinstance(description, str):
        return ""
    return " ".join(description.split())[:MAX_DESCRIPTION_LEN]


def clean_tags(tags: Any) -> tuple:
    """A usable tag list: normalised, de-duplicated, capped."""
    if tags is None:
        return ()
    if isinstance(tags, str):
        return parse_tags(tags)
    return normalize_tags(tags)


def _clean_origin(value: Any, limit: int) -> Optional[str]:
    """A stored origin field: a short non-empty string, else None."""
    if not isinstance(value, str):
        return None
    value = value.strip()[:limit]
    return value or None


def clean_source(source: Any) -> Optional[str]:
    """A usable ``source`` marker ("community", ...), or None."""
    return _clean_origin(source, MAX_SOURCE_LEN)


def clean_community_id(community_id: Any) -> Optional[str]:
    """A usable community row id, or None."""
    return _clean_origin(community_id, MAX_COMMUNITY_ID_LEN)


def make_function(name: Any, fx: Any, fy: Any, *,
                  description: Any = "", tags: Any = (),
                  source: Optional[str] = None,
                  community_id: Optional[str] = None,
                  blocks: Any = ()) -> SavedFunction:
    """A new saved function with a fresh id."""
    return SavedFunction(id=new_id(), name=clean_name(name),
                         fx="" if fx is None else str(fx),
                         fy="" if fy is None else str(fy),
                         description=clean_description(description),
                         tags=clean_tags(tags),
                         source=clean_source(source),
                         community_id=clean_community_id(community_id),
                         blocks=tuple(blocks or ()))


def find_function(functions: Iterable[SavedFunction], fid: Any) -> Optional[SavedFunction]:
    """The function with this id, or None."""
    if not fid:
        return None
    for function in functions or ():
        if function.id == fid:
            return function
    return None


def name_taken(name: Any, functions: Iterable[SavedFunction], exclude_id: Any = None) -> bool:
    """True when another function in ``functions`` already uses ``name``.

    Comparison ignores case and repeated whitespace.  ``exclude_id`` skips
    the function being edited, whose own name is never a conflict with
    itself.
    """
    key = clean_name(name).casefold()
    wanted = str(exclude_id) if exclude_id is not None else None
    for function in functions or ():
        if wanted is not None and str(getattr(function, "id", "")) == wanted:
            continue
        if clean_name(getattr(function, "name", "")).casefold() == key:
            return True
    return False


def unique_name(name: Any, functions: Iterable[SavedFunction]) -> str:
    """A name that does not collide with another function in the library.

    ``"Vortex"`` stays ``"Vortex"`` when it is free; otherwise the first free
    ``"Vortex (2)"``, ``"Vortex (3)"`` ... is returned.  Existing functions
    are never renamed or overwritten.
    """
    base = clean_name(name)
    taken = {clean_name(getattr(function, "name", "")).casefold() for function in functions or ()}

    def with_suffix(suffix):
        tail = f" ({suffix})"
        return f"{base[:MAX_NAME_LEN - len(tail)].rstrip()}{tail}"

    if base.casefold() not in taken:
        return base
    for suffix in range(2, 1000):
        candidate = with_suffix(suffix)
        if candidate.casefold() not in taken:
            return candidate
    return with_suffix(new_id()[:4])


def library(session: Any) -> list:
    """The player's saved functions in ``session.function_library`` (SavedFunction objects).

    Plain profile rows are read as functions; broken entries are skipped.
    """
    functions = []
    for item in getattr(session, "function_library", ()) or ():
        if isinstance(item, SavedFunction):
            functions.append(item)
        elif isinstance(item, dict):
            function = SavedFunction.from_row(item)
            if function is not None:
                functions.append(function)
    return functions


def function_ids_in(entries: Any) -> set:
    """Every saved-function id a blocks list refers to (nested entries included).

    The nesting is walked with an explicit stack, so a profile that nests
    functions thousands deep is read instead of raising RecursionError.
    """
    ids, stack = set(), list(entries or ())
    while stack:
        entry = stack.pop()
        if not isinstance(entry, dict):
            continue
        group = entry.get("group")
        if isinstance(group, dict):      # an operator group holds two slots
            stack.extend(side for side in (group.get("left"), group.get("right"))
                         if isinstance(side, dict))
            continue
        function = entry.get("function")
        if not isinstance(function, dict):
            continue
        if isinstance(function.get("id"), str) and function["id"]:
            ids.add(function["id"])
        nested = function.get("entries")
        if isinstance(nested, list):
            stack.extend(nested)
    return ids


def functions_using(functions: Iterable[SavedFunction], function_id: Any) -> list:
    """The functions in ``functions`` whose blocks refer to ``function_id``.

    Nested entries count too (a function used inside another one), so
    deleting a function warns about everything that depends on it.
    """
    if not function_id:
        return []
    return [function for function in functions or ()
            if function.id != function_id
            and function_id in function_ids_in(getattr(function, "blocks", ()))]


def library_to_rows(functions: Iterable[SavedFunction]) -> list:
    """The library as plain rows for the player profile."""
    return [function.to_row() for function in (functions or ())]


def library_from_rows(rows: Any) -> list:
    """Profile rows -> a list of functions.

    Broken rows are skipped and duplicate ids get a new one, so a damaged
    profile can never break the lab.
    """
    functions, seen = [], set()
    for row in (rows if isinstance(rows, list) else ()):
        function = SavedFunction.from_row(row)
        if function is None:
            continue
        if function.id in seen:
            function = replace(function, id=new_id())
        seen.add(function.id)
        functions.append(function)
    return functions[:MAX_FUNCTIONS]


@dataclass(frozen=True)
class SaveFunctionResult:
    """Outcome of writing a named formula pair into the player's library."""

    ok: bool
    message: str
    function: Optional[SavedFunction] = None


def save_current_function(session: Any, name: Any, fx: Any, fy: Any, *,
                          description: Any = "", tags: Any = (),
                          blocks: Any = ()) -> SaveFunctionResult:
    """Store ``fx``/``fy`` as a new named function in ``session.function_library``.

    This is the data-side operation shared by the game screen and the win
    screen, so both save the formulas the player just used the same way the
    Block Workshop does.  The rules are the lab's rules: the formulas must parse,
    one name per player, and at most ``MAX_FUNCTIONS`` entries.  Only the data
    changes here; the calling scene persists the profile afterwards, so this
    module stays free of account I/O.
    """
    from .expr_parser import diagnose_expression

    fx = "" if fx is None else str(fx)
    fy = "" if fy is None else str(fy)
    if diagnose_expression(fx)[1] is not None or diagnose_expression(fy)[1] is not None:
        return SaveFunctionResult(False, "Fix the formulas before saving.")

    # The library normally holds SavedFunction objects, but tolerate plain
    # rows too (library() does the same).
    functions = []
    for item in getattr(session, "function_library", ()) or ():
        function = item if isinstance(item, SavedFunction) else SavedFunction.from_row(item)
        if function is not None:
            functions.append(function)

    clean = clean_name(name)
    if name_taken(clean, functions):
        return SaveFunctionResult(
            False, f"A function called “{clean}” already exists in your library.")
    if len(functions) >= MAX_FUNCTIONS:
        return SaveFunctionResult(
            False, f"The library holds at most {MAX_FUNCTIONS} functions.")

    saved = make_function(clean, fx, fy, description=description, tags=tags,
                          blocks=blocks)
    session.function_library = functions + [saved]
    return SaveFunctionResult(True, f"Saved “{saved.name}” to the Block Workshop.", saved)


__all__ = [
    "SavedFunction", "MAX_NAME_LEN", "MAX_FUNCTIONS", "DEFAULT_NAME",
    "MAX_SOURCE_LEN", "MAX_COMMUNITY_ID_LEN",
    "new_id", "clean_name", "clean_description", "clean_tags",
    "clean_source", "clean_community_id",
    "make_function", "find_function", "name_taken", "unique_name",
    "function_ids_in", "functions_using",
    "library", "library_to_rows", "library_from_rows",
    "SaveFunctionResult", "save_current_function",
]

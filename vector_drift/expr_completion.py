"""Identifier completion for the formula editor.

The editor asks :func:`completions_for` what the player may be typing at the
cursor.  The answer is a :class:`CompletionSet`: the character range the
chosen entry replaces and the matching functions/constants, each with the
signature and one-line help from :mod:`expr_registry`.

Only the identifier that ends at the cursor is completed.  ``x`` and ``y``
(the variables) are not listed: they are one character long and a popup for
them would appear on almost every keystroke.
"""

from dataclasses import dataclass

from .expr_registry import CONSTANTS, FUNCTIONS, name_doc

MAX_COMPLETIONS = 8


@dataclass(frozen=True)
class Completion:
    """One autocomplete entry: the name, its call form and a one-line help."""

    name: str
    signature: str
    summary: str


@dataclass(frozen=True)
class CompletionSet:
    """The entries offered at a cursor and the text they replace.

    ``start`` and ``end`` are columns in the line; ``end`` is the cursor, so
    the typed prefix is ``line[start:end]``.
    """

    start: int
    end: int
    items: tuple[Completion, ...]


def _is_word_char(ch):
    """A character the expression lexer reads inside a name (ASCII only)."""
    return ch.isascii() and (ch.isalnum() or ch == "_")


def identifier_span(text, col):
    """(start, end) of the identifier ending at ``col``, or None.

    The cursor must be at the end of the run: completing in the middle of a
    name would replace text the player is not editing.  A leading number is
    not part of the name (``2x`` completes ``x``), matching the lexer's
    ``[A-Za-z_][A-Za-z_0-9]*``.
    """
    if col <= 0 or col > len(text):
        return None
    if not _is_word_char(text[col - 1]):
        return None
    if col < len(text) and _is_word_char(text[col]):
        return None
    start = col
    while start > 0 and _is_word_char(text[start - 1]):
        start -= 1
    while start < col and text[start].isdigit():
        start += 1
    if start == col or not (text[start].isalpha() or text[start] == "_"):
        return None
    return start, col


def completions_for(text, col, limit=MAX_COMPLETIONS):
    """The completions for the identifier ending at ``col``, or None.

    Matching is prefix-only and case-insensitive (the language lowercases
    names), and an exact name is listed first.  ``limit`` bounds the popup;
    the registry can grow through ``register_function``.
    """
    span = identifier_span(text, col)
    if span is None:
        return None
    start, end = span
    prefix = text[start:end].lower()
    entries = []
    # No order needed here: the final sort below is total (name breaks ties).
    for name in set(FUNCTIONS) | set(CONSTANTS):
        if not name.startswith(prefix):
            continue
        doc = name_doc(name)
        entries.append(Completion(name, doc.signature, doc.summary))
    if not entries:
        return None
    entries.sort(key=lambda entry: (entry.name != prefix, entry.name))
    return CompletionSet(start, end, tuple(entries[:limit]))


def insertion_for(completion, following=""):
    """(text, selection) inserted when ``completion`` is applied.

    ``following`` is the rest of the line after the typed prefix.  When a
    ``(`` already follows, only the name is completed (the existing brackets
    stay).  Otherwise the full signature is inserted and its argument list is
    selected, so typing replaces the placeholders: ``sqrt(x)`` with ``x``
    selected, ``log(x, base)`` with ``x, base`` selected (typing ``x`` alone
    leaves the valid one-argument call).  ``selection`` is a (start, end)
    range inside the inserted text.
    """
    if following.lstrip().startswith("("):
        return completion.name, None
    signature = completion.signature
    open_at = signature.find("(")
    close_at = signature.rfind(")")
    if open_at < 0 or close_at <= open_at:
        return signature, None
    start, end = open_at + 1, close_at
    while start < end and signature[start].isspace():
        start += 1
    while end > start and signature[end - 1].isspace():
        end -= 1
    if end <= start:
        return signature, None
    return signature, (start, end)


__all__ = [
    "MAX_COMPLETIONS", "Completion", "CompletionSet",
    "completions_for", "identifier_span", "insertion_for",
]

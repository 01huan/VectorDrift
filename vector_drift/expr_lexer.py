"""Tokenizer for the expression language.

Turns text into tokens and inserts the implicit multiplications the language
allows (``2x``, ``2(x+1)``, ``(x+1)y``, ``2pi``, ``2sin(x)``).  A run of
letters that is no name splits into the names it is made of, longest first:
``ax`` is a*x, ``pix`` is pi*x and ``asin(x)`` is a*sin(x).
"""

import math
import re
import unicodedata
from dataclasses import dataclass, field

from .expr_errors import ParseError
from .config import MAX_EXPR_RESULT as MAX_ABS_RESULT, MAX_NUMBER_DIGITS
from .expr_registry import CONSTANTS, FUNCTIONS

_NUMBER_RE = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)")
_DIGITS_RE = re.compile(r"\d+")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
# Superscript digits pass str.isdigit() but are no number: x² means x^2.
_SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁻"

# Tokens that end/start an atom for implicit multiplication.  The constants
# come from the registry: adding one there must not silently break ``2tau``.
_ATOM_WORDS = frozenset({"x", "y"}) | frozenset(CONSTANTS)


@dataclass(frozen=True)
class Token:
    kind: str
    value: object
    pos: int
    # True for a '*' the lexer put in (2x): sin^2(x) must not read as sin^2*(x).
    implicit: bool = field(default=False, compare=False)


def _significant_digits(raw: str) -> int:
    """Count significant digits so tiny fractions aren't mis-killed.

    e.g. ``0.00000000000000000001`` has 20 chars but a single significant
    digit (1e-20) and must be accepted; ``999...9`` (20 nines) stays rejected
    via the magnitude check.
    """
    # The number regex accepts every Unicode decimal digit, but only ASCII
    # zeros are stripped below: write them all as ASCII first (the Arabic-Indic
    # zero is no compatibility character, so NFKC alone would not do it).
    text = "".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch
                   for ch in raw)
    s = text.replace(".", "").lstrip("0")
    if not s:
        return 1  # literal is zero
    # Strip exponent suffix if a future _NUMBER_RE ever captures one.
    for sep in ("e", "E"):
        if sep in text:
            s = s.split(sep)[0].lstrip("0") or "1"
            break
    return len(s)


def ends_atom(token):
    if token.kind == "num":
        return True
    if token.kind == "op" and token.value in (")", "}"):
        return True
    if token.kind == "ident":
        # A single letter may be a parameter (a(x + 1) is a*(x + 1)); one
        # that is not fails as an unknown symbol before the product matters.
        return token.value in _ATOM_WORDS or len(token.value) == 1
    return False


def starts_atom(token):
    if token.kind == "num":
        return True
    if token.kind == "op" and token.value in ("(", "{"):
        return True
    if token.kind == "ident":
        # Any name: an unknown one then fails as "Unknown symbol" (2e3 like
        # x3) instead of an "Unexpected token" after the number.
        return True
    return False


def _read_number(text, i):
    """Read the number at ``text[i:]``; return (Token, end_pos)."""
    n = len(text)
    match = _NUMBER_RE.match(text, i)
    if not match:
        raise ParseError("Invalid number", i)

    end = match.end()
    if end < n and text[end] == ".":
        raise ParseError("Invalid number (two decimal points)", i)

    raw = match.group()
    if _significant_digits(raw) > MAX_NUMBER_DIGITS:
        raise ParseError("Number too large", i)
    try:
        value = float(raw)
    except (ValueError, OverflowError) as exc:
        raise ParseError("Number too large", i) from exc
    if not math.isfinite(value) or abs(value) > MAX_ABS_RESULT:
        raise ParseError("Number too large", i)
    return Token("num", value, i), end


def _known_words():
    """Names a run of letters splits into (read now: functions can be added)."""
    return {"x", "y"} | set(CONSTANTS) | set(FUNCTIONS)


def _split_word(word, known):
    """``word`` as the names it is made of, longest first: [(offset, name)].

    A letter that starts no name stands alone (a parameter, or an unknown
    symbol); a digit stands alone too, for the caller to report.
    """
    pieces = []
    j = 0
    while j < len(word):
        name = max((w for w in known if word.startswith(w, j)), key=len, default=word[j])
        pieces.append((j, name))
        j += len(name)
    return pieces


def name_pieces(word):
    """The names a run of letters (and digits) is read as: [(offset, name)].

    ``word`` is lowercase.  A known name, or one with an underscore, stays
    whole; anything else splits as :func:`_split_word` does.  The editor
    colors and underlines by these pieces, so it shows what the lexer reads.
    """
    known = _known_words()
    if word in known or "_" in word:
        return [(0, word)]
    return _split_word(word, known)


def is_unknown_call(pieces):
    """True when pieces right before '(' are no function: cot(x), ab(x + 1).

    cot(x) is no c*o*t*(x): a name before '(' is meant as a function, unless
    it ends in one (xsin(x)) or is made of x, y and constants (pix(x + 1)).
    """
    known = _known_words()
    return (len(pieces) > 1 and pieces[-1][1] not in FUNCTIONS
            and any(name not in known for _j, name in pieces))


def _read_ident(text, i):
    """Read the name(s) at ``text[i:]``; return ([Token, ...], end_pos)."""
    match = _IDENT_RE.match(text, i)
    if not match:
        raise ParseError(f"Unexpected character '{text[i]}'", i)
    word, end = match.group().lower(), match.end()
    pieces = name_pieces(word)
    if end < len(text) and text[end] == "(" and is_unknown_call(pieces):
        raise ParseError(f"Unknown function '{word}'", i)

    tokens = []
    for j, name in pieces:
        if name.isdigit():
            previous = tokens[-1]
            if previous.value in FUNCTIONS:
                raise ParseError(f"Use brackets: {previous.value}(x)", previous.pos)
            # x2: a number after a letter is neither 2x nor x^2 for sure.
            digits = _DIGITS_RE.match(word, j).group()
            raise ParseError(f"Write {digits}{previous.value} or {previous.value}^{digits}",
                             previous.pos)
        tokens.append(Token("ident", name, i + j))
    return tokens, end


def tokenize(text):
    """Tokens of ``text``, with positions in ``text`` itself.

    Whitespace means nothing: it is dropped before reading, so ``1 000`` is
    1000 and ``2 x`` is ``2x``.  Positions (in tokens and in errors) still
    point into the text as typed, so the editor underlines the right place.
    """
    kept = [i for i, ch in enumerate(text) if not ch.isspace()]
    compact = "".join(text[i] for i in kept)

    def typed(pos):
        return kept[pos] if pos < len(kept) else len(text)

    try:
        tokens = _tokenize_compact(compact)
    except ParseError as exc:
        raise ParseError(exc.message, typed(exc.pos)) from None
    return [Token(t.kind, t.value, typed(t.pos), t.implicit) for t in tokens]


def _tokenize_compact(text):
    """Tokenize ``text`` that holds no whitespace."""
    tokens = []
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]

        if ch in _SUPERSCRIPTS:
            raise ParseError("Use ^ for powers, e.g. x^2", i)

        if ch.isdigit() or ch == ".":
            token, i = _read_number(text, i)
            tokens.append(token)
            continue

        if ch.isalpha() or ch == "_":
            words, i = _read_ident(text, i)
            tokens.extend(words)
            continue

        if ch == "*" and i + 1 < n and text[i + 1] == "*":
            tokens.append(Token("op", "^", i))
            i += 2
            continue

        if ch in "+-−*/^(),{}":
            value = "-" if ch == "−" else ch
            tokens.append(Token("op", value, i))
            i += 1
            continue

        if ch == "=":
            raise ParseError("Enter only the expression, without '='", i)

        raise ParseError(f"Unexpected character '{ch}'", i)

    # Insert implicit multiplication: 2x, 2(x+1), (x+1)y, 2pi, 2sin(x).
    expanded = []
    for token in tokens:
        if expanded and ends_atom(expanded[-1]) and starts_atom(token):
            expanded.append(Token("op", "*", token.pos, implicit=True))
        expanded.append(token)

    expanded.append(Token("eof", None, n))
    return expanded


# Backward-compatible private alias.
_tokenize = tokenize


__all__ = [
    "Token", "_Token", "_tokenize", "tokenize", "_significant_digits",
    "ends_atom", "starts_atom", "name_pieces", "is_unknown_call",
    "_NUMBER_RE", "_IDENT_RE",
]

# Private alias used by older imports.
_Token = Token

"""Syntax coloring and error underlining for the code editor."""

import re

import pygame

from . import config
from .config import px
from .expr_lexer import is_unknown_call, name_pieces

_TOKEN_RE = re.compile(r"(\s+)|(\d+\.?\d*|\.\d*)|([A-Za-z_][A-Za-z_0-9]*)|([+\-*/−])|(.)")
_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


def _word_chunks(word):
    """``word`` cut where the lexer cuts it: ax is a and x, so x looks like x."""
    out = []
    for offset, name in name_pieces(word.lower()):
        chunk = word[offset:offset + len(name)]
        if name.isdigit():
            color = config.SYN_NUMBER
        elif name in ("x", "y"):
            color = config.SYN_VARIABLE
        else:
            color = config.SYN_IDENT
        if out and out[-1][1] == color:
            out[-1] = (out[-1][0] + chunk, color)
        else:
            out.append((chunk, color))
    return out


_highlight_cache: dict = {}
_HIGHLIGHT_CACHE_MAX = 1024


def _cached(cache: dict, limit: int, key, build):
    """``build()`` once per ``key``, keeping at most ``limit`` entries.

    The editor redraws every line on every frame, so anything derived from a
    line's text would otherwise be recomputed 60 times a second while typing;
    the results are immutable and only read, so sharing them is safe.
    """
    cached = cache.get(key)
    if cached is not None:
        return cached
    if len(cache) >= limit:
        cache.clear()
    result = build()
    cache[key] = result
    return result


def highlight(text):
    """Split text into (chunk, color) pairs for syntax coloring.

    Cached by the line text: the editor re-highlights every line on every
    frame while typing, and the returned pairs are only read.
    """
    def build():
        out = []
        for m in _TOKEN_RE.finditer(text):
            ws, num, word, op, _other = m.groups()
            if ws:
                color = config.SYN_PLAIN
            elif num:
                color = config.SYN_NUMBER
            elif word:
                out.extend(_word_chunks(word))
                continue
            elif op:
                color = config.SYN_OPERATOR
            else:
                color = config.SYN_PLAIN
            out.append((m.group(), color))
        return tuple(out)

    return _cached(_highlight_cache, _HIGHLIGHT_CACHE_MAX, text, build)


_error_span_cache: dict = {}


def error_span(text, pos):
    """(start, end) character range to underline for an error at `pos`."""
    if pos is None:
        return None
    return _cached(_error_span_cache, _HIGHLIGHT_CACHE_MAX, (text, pos),
                   lambda: _error_span(text, pos))


def _error_span(text, pos):
    if pos >= len(text):
        return len(text), len(text) + 1
    span = _name_span(text, pos)
    if span is not None:
        return span
    m = _TOKEN_RE.match(text, pos)
    end = m.end() if m and not m.group(1) else pos + 1
    return pos, max(end, pos + 1)


def _name_span(text, pos):
    """The name an error at ``pos`` is about, inside a run of letters.

    In ``xyz`` the unknown symbol is z alone; in ``x2`` it is x2; before
    '(' a run that is no function (``ab(x)``) is wrong as a whole.
    """
    for m in _WORD_RE.finditer(text):
        if m.start() <= pos < m.end():
            break
    else:
        return None
    pieces = name_pieces(m.group().lower())
    if text[m.end():].lstrip().startswith("(") and is_unknown_call(pieces):
        return m.start(), m.end()
    for k, (offset, name) in enumerate(pieces):
        if m.start() + offset == pos:
            end = pos + len(name)
            for _offset, after in pieces[k + 1:]:
                if not after.isdigit():
                    break
                end += len(after)
            return pos, end
    return None


def _dim(color, f=0.5, bg=config.EDITOR_BG):
    return tuple(round(b + (c - b) * f) for c, b in zip(color, bg))


def draw_squiggle(surface, x0, x1, y, color=config.SQUIGGLE):
    amp, step = 1.5 * config.UI_SCALE, max(2, px(2))
    pts = []
    x, up = x0, True
    while x <= x1:
        pts.append((x, y - amp if up else y + amp))
        x += step
        up = not up
    if len(pts) >= 2:
        for dy in range(max(2, px(2))):
            pygame.draw.aalines(surface, color, False, [(qx, qy + dy * 0.7) for qx, qy in pts])

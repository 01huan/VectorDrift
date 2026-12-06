"""Formula parameters: single letters such as ``a`` in ``a*(5 - x)``.

On the game screen each parameter gets a slider; the formula is checked and
flown with the slider values, and everything that keeps a formula (replays,
saved functions, the win screen) gets it with the values written in, so the
saved text parses on its own: ``a*(5 - x)`` with a = 1.5 is kept as
``(1.5)*(5 - x)``.
"""

from .expr_errors import ParseError
from .expr_lexer import tokenize
from .expr_registry import CONSTANTS, FUNCTIONS

MAX_PARAMS = 3                 # one slider row each in the editor's footer
PARAM_MIN, PARAM_MAX = -10.0, 10.0
PARAM_STEP = 0.1
PARAM_DEFAULT = 1.0
TOO_MANY = f"At most {MAX_PARAMS} parameters"

_RESERVED = frozenset({"x", "y"}) | frozenset(CONSTANTS) | frozenset(FUNCTIONS)


def is_param_name(name):
    """A single ASCII letter that is not x, y or a constant (e)."""
    return (len(name) == 1 and name.isascii() and name.isalpha()
            and name.lower() not in _RESERVED)


def _param_tokens(text):
    """The parameter tokens of ``text``, in order ([] when it does not tokenize)."""
    try:
        tokens = tokenize(text)
    except ParseError:
        return []
    return [t for t in tokens if t.kind == "ident" and is_param_name(t.value)]


def find_params(*texts):
    """The parameter names used in ``texts``, in order of first use."""
    names = []
    for text in texts:
        for token in _param_tokens(text):
            if token.value not in names:
                names.append(token.value)
    return names


def first_extra_param(text, allowed):
    """Position in ``text`` of the first parameter not in ``allowed``, or None."""
    for token in _param_tokens(text):
        if token.value not in allowed:
            return token.pos
    return None


def clamp(value):
    """A slider value: within the range and on the step grid."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return PARAM_DEFAULT
    if value != value:              # NaN
        return PARAM_DEFAULT
    value = min(PARAM_MAX, max(PARAM_MIN, value))
    return round(round(value / PARAM_STEP) * PARAM_STEP, 6)


def format_value(value):
    """A slider value as typed: 1.5, -2, 0.1 (never an exponent)."""
    text = f"{clamp(value):.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def substitute(text, values):
    """``text`` with every parameter in ``values`` written as its number.

    Each one becomes ``(value)`` so the meaning never changes: ``2a``,
    ``a^2`` and ``-a^2`` stay 2*a, a^2 and -(a^2). Text that does not
    tokenize, and parameters without a value, are left as they are.
    """
    out = text
    for token in reversed(_param_tokens(text)):
        if token.value in values:
            out = out[:token.pos] + f"({format_value(values[token.value])})" + out[token.pos + 1:]
    return out


__all__ = [
    "MAX_PARAMS", "PARAM_MIN", "PARAM_MAX", "PARAM_STEP", "PARAM_DEFAULT", "TOO_MANY",
    "is_param_name", "find_params", "first_extra_param", "clamp", "format_value", "substitute",
]

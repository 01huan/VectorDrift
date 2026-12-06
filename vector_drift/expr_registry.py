"""Built-in constants and functions of the expression language.

The dicts are intentionally module-level and mutable: ``register_function``
extends ``FUNCTIONS`` in place, and the lexer/parser/evaluator all read the
same objects (so tests may patch ``vector_drift.expr_parser.FUNCTIONS``).
``DOCS`` holds the editor's help for each name (its call signature and a
one-line summary), so a new function is documented next to its definition.
"""

import math
import re
from dataclasses import dataclass
from typing import Callable

def _cot(u):
    return math.cos(u) / math.sin(u)


def _sec(u):
    return 1 / math.cos(u)


def _csc(u):
    return 1 / math.sin(u)


CONSTANTS = {
    "pi": math.pi,
    "e": math.e,
}

FUNCTIONS: dict[str, Callable] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "cot": _cot,
    "sec": _sec,
    "csc": _csc,
    "arcsin": math.asin,
    "arccos": math.acos,
    "arctan": math.atan,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "exp": math.exp,
    "log": math.log,
    "ln": math.log,
    "log10": math.log10,
    "sqrt": math.sqrt,
    "abs": abs,
    "floor": math.floor,
    "ceil": math.ceil,
    "min": min,
    "max": max,
}

# sin^-1(x) is arcsin(x), as in maths books.
INVERSES = {"sin": "arcsin", "cos": "arccos", "tan": "arctan"}

# sin^2(x) is sin(x)^2: functions whose powers are written that way.
POWER_FUNCTIONS = frozenset({"sin", "cos", "tan", "cot", "sec", "csc", "sinh", "cosh", "tanh",
                             "log", "ln", "log10"})


@dataclass(frozen=True)
class NameDoc:
    """What the formula editor shows for one function or constant.

    ``signature`` is the call form (``sin(x)``, ``log(x, base)``, ``pi``) and
    ``summary`` a one-line explanation.  The autocomplete lists the signature
    and selects its argument list when it inserts it.
    """

    signature: str
    summary: str


# Editor help for the built-in names, kept beside the functions themselves.
DOCS: dict[str, NameDoc] = {
    "sin": NameDoc("sin(x)", "Sine of x, in radians."),
    "cos": NameDoc("cos(x)", "Cosine of x, in radians."),
    "tan": NameDoc("tan(x)", "Tangent of x, in radians."),
    "cot": NameDoc("cot(x)", "Cotangent of x: 1 / tan(x)."),
    "sec": NameDoc("sec(x)", "Secant of x: 1 / cos(x)."),
    "csc": NameDoc("csc(x)", "Cosecant of x: 1 / sin(x)."),
    "arcsin": NameDoc("arcsin(x)", "Inverse sine: the angle whose sine is x."),
    "arccos": NameDoc("arccos(x)", "Inverse cosine: the angle whose cosine is x."),
    "arctan": NameDoc("arctan(x)", "Inverse tangent: the angle whose tangent is x."),
    "sinh": NameDoc("sinh(x)", "Hyperbolic sine of x."),
    "cosh": NameDoc("cosh(x)", "Hyperbolic cosine of x."),
    "tanh": NameDoc("tanh(x)", "Hyperbolic tangent of x."),
    "exp": NameDoc("exp(x)", "e raised to the power x."),
    "log": NameDoc("log(x, base)", "Logarithm of x; base e unless a base is given."),
    "ln": NameDoc("ln(x)", "Natural logarithm (base e) of x."),
    "log10": NameDoc("log10(x)", "Base-10 logarithm of x."),
    "sqrt": NameDoc("sqrt(x)", "Square root of x."),
    "abs": NameDoc("abs(x)", "Absolute value of x."),
    "floor": NameDoc("floor(x)", "Largest whole number not above x."),
    "ceil": NameDoc("ceil(x)", "Smallest whole number not below x."),
    "min": NameDoc("min(a, b)", "The smaller of a and b."),
    "max": NameDoc("max(a, b)", "The larger of a and b."),
    "pi": NameDoc("pi", "The circle constant (3.14159...)."),
    "e": NameDoc("e", "Euler's number (2.71828...)."),
}


def name_doc(name):
    """The signature and help of ``name``, with a generic fallback.

    A function registered without documentation still completes: it gets
    ``name(x)`` so the editor can insert its brackets.  An unknown name is
    returned as itself with no help.
    """
    doc = DOCS.get(name)
    if doc is not None:
        return doc
    if name in FUNCTIONS:
        return NameDoc(f"{name}(x)", "")
    return NameDoc(name, "")


# Validate the argument count for built-in functions.
expected_args = {
    "sin": 1,
    "cos": 1,
    "tan": 1,
    "cot": 1,
    "sec": 1,
    "csc": 1,
    "arcsin": 1,
    "arccos": 1,
    "arctan": 1,
    "sinh": 1,
    "cosh": 1,
    "tanh": 1,
    "exp": 1,
    "log": (1, 2),
    "ln": 1,
    "log10": 1,
    "sqrt": 1,
    "abs": 1,
    "floor": 1,
    "ceil": 1,
    "min": 2,
    "max": 2,
}


def register_function(name, function, signature=None, summary=""):
    """Register a custom mathematical function.

    Example:
        register_function("cube", lambda value: value ** 3)
        expr = parse_expression("cube(x)")

    ``signature`` and ``summary`` are optional editor help, shown by the
    formula editor's autocomplete; the signature defaults to ``name(x)``.
    """
    if not isinstance(name, str) or not re.fullmatch(
        r"[A-Za-z_][A-Za-z_0-9]*", name
    ):
        raise ValueError("Invalid function name")

    name = name.lower()

    if name in {"x", "y"} or name in CONSTANTS:
        raise ValueError("Function name conflicts with a variable or constant")

    if not callable(function):
        raise TypeError("function must be callable")

    FUNCTIONS[name] = function
    if signature is not None or summary:
        DOCS[name] = NameDoc(signature or f"{name}(x)", summary)


__all__ = ["CONSTANTS", "DOCS", "FUNCTIONS", "INVERSES", "NameDoc", "POWER_FUNCTIONS",
           "expected_args", "name_doc", "register_function"]

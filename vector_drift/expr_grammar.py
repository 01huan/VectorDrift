"""Recursive-descent grammar for the expression language.

Produces the tuple node tree evaluated by :mod:`vector_drift.expr_evaluator`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from decimal import Decimal
from functools import lru_cache

from .expr_errors import ParseError
from .expr_evaluator import Expression
from .expr_lexer import tokenize
from .config import MAX_EXPR_TEXT_LEN as MAX_TEXT_LEN
from .expr_registry import CONSTANTS, FUNCTIONS, INVERSES, POWER_FUNCTIONS, expected_args

# The inverse functions before they were spelled arcsin, arccos and arctan.
_OLD_INVERSES = {"asin": "arcsin", "acos": "arccos", "atan": "arctan"}


def _number_text(value):
    """A number as the player typed it (no exponent): 2, 0.5."""
    text = format(Decimal(repr(float(value))), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


class Parser:
    def __init__(self, text, params=None):
        self.text = text
        self.tokens = tokenize(text)
        self.i = 0
        # Formula parameters (the game's sliders): name -> value.
        # Never ask params for its truth value: a numpy array, for one,
        # refuses to answer that (and Parser is public too).
        if params is None:
            self.params = {}
        else:
            try:
                self.params = dict(params)
            except (TypeError, ValueError) as exc:
                raise ParseError(
                    "Formula parameters must be a mapping", 0) from exc

    def peek(self):
        return self.tokens[self.i]

    def advance(self):
        token = self.peek()
        self.i += 1
        return token

    def accept(self, value):
        token = self.peek()
        if token.kind == "op" and token.value == value:
            return self.advance()
        return None

    def expect(self, value):
        token = self.accept(value)
        if token is None:
            raise ParseError(f"Expected '{value}'", self.peek().pos)
        return token

    def parse(self):
        if self.peek().kind == "eof":
            return ("num", 0.0)

        node = self.expression()

        if self.peek().kind != "eof":
            token = self.peek()
            raise ParseError(
                f"Unexpected token '{token.value}'", token.pos
            )

        return node

    # expression := term (('+' | '-') term)*
    def expression(self):
        node = self.term()

        while self.peek().kind == "op" and self.peek().value in ("+", "-"):
            op = self.advance().value
            right = self.term()
            node = ("binary", op, node, right)

        return node

    # term := unary (('*' | '/') unary)*
    def term(self):
        node = self.unary()

        while self.peek().kind == "op" and self.peek().value in ("*", "/"):
            op = self.advance().value
            right = self.unary()
            node = ("binary", op, node, right)

        return node

    # -x^2 means -(x^2); x^-2 is also valid.
    def unary(self):
        if self.accept("+"):
            return self.unary()

        if self.accept("-"):
            return ("neg", self.unary())

        return self.power()

    # power := atom ['^' unary]
    # Right associative: x^2^3 == x^(2^3).
    def power(self):
        node = self.atom()

        if self.accept("^"):
            node = ("binary", "^", node, self.unary())

        return node

    def atom(self):
        token = self.advance()

        if token.kind == "num":
            return ("num", token.value)

        if token.kind == "op" and token.value in ("(", "{"):
            node = self.expression()
            self.expect(")" if token.value == "(" else "}")
            return node

        if token.kind == "ident":
            name = token.value

            if name == "x" or name == "y":
                return ("var", name)

            if name in CONSTANTS:
                return ("num", CONSTANTS[name])

            if name in self.params:
                try:
                    value = float(self.params[name])
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ParseError(
                        f"Formula parameter '{name}' must be a finite number",
                        token.pos,
                    ) from exc
                if not math.isfinite(value):
                    raise ParseError(
                        f"Formula parameter '{name}' must be a finite number",
                        token.pos,
                    )
                return ("num", value)

            if name not in FUNCTIONS:
                old = self._old_inverse(token)
                if old:
                    raise ParseError(f"Inverse: write {_OLD_INVERSES[old]}(x)", token.pos)
                raise ParseError(f"Unknown symbol '{name}'", token.pos)

            return self._function(token)

        if token.kind == "eof":
            raise ParseError("Expression ends unexpectedly", token.pos)

        raise ParseError(
            f"Unexpected token '{token.value}'", token.pos
        )

    def _old_inverse(self, token):
        """'asin' when ``token`` is the a of asin(x) typed as one word, else None.

        asin(x) reads as a*sin(x); without a parameter a, the player most
        likely meant the old name of arcsin.
        """
        if token.value != "a" or self.i + 1 >= len(self.tokens):
            return None
        star, after = self.tokens[self.i], self.tokens[self.i + 1]
        if not (star.implicit and after.kind == "ident" and after.pos == token.pos + 1):
            return None
        old = "a" + str(after.value)
        return old if old in _OLD_INVERSES else None

    def _function(self, token):
        """A function, maybe with a power: sin(x), sin^2(x), sin^-1(x).

        As in maths books, sin^k(x) is sin(x)^k for k = 1, 2, 3, ... and
        sin^-1(x) is arcsin(x).  Any other power is written after the call.
        """
        name = token.value
        if not self.accept("^"):
            return self._function_call(token, name)
        k_pos = self.peek().pos
        k, k_text = self._function_power()
        written = f"{name}^{k_text}"
        if k == -1 and name in INVERSES:
            node, k = self._function_call(token, written, INVERSES[name]), None
        elif k is not None and k >= 1 and k == int(k) and name in POWER_FUNCTIONS:
            node = self._function_call(token, written)
        elif k == -1:
            raise ParseError(f"No inverse for '{name}'", k_pos)
        else:
            raise ParseError(f"Write {name}(x)^{k_text}", k_pos)
        return node if k is None else ("binary", "^", node, ("num", float(k)))

    def _function_power(self):
        """Read the k of sin^k: (number or None, k as written).

        k may be bracketed, as in sin^(-1) and LaTeX's sin^{-1}; anything
        but a plain number gives None.
        """
        close = None
        if self.accept("("):
            close = ")"
        elif self.accept("{"):
            close = "}"
        sign = "-" if self.accept("-") else ""
        token = self.peek()
        if token.kind == "num":
            self.advance()
            if close is None or self.accept(close):
                return float(sign + "1") * token.value, sign + _number_text(token.value)
        elif token.kind == "ident" and close is None:
            return None, sign + token.value
        return None, "(...)"

    def _function_call(self, token, written=None, name=None):
        """The call of ``token``'s function (or ``name``), written ``written``."""
        name = name or token.value
        written = written or name
        # sin^2(x): the lexer put a '*' between 2 and (, as it does in 2(x).
        star = self.peek()
        if star.kind == "op" and star.value == "*" and star.implicit:
            self.advance()
        if not self.accept("("):
            raise ParseError(f"Use brackets: {written}(x)", token.pos)
        args = []

        if not (
            self.peek().kind == "op"
            and self.peek().value == ")"
        ):
            args.append(self.expression())

            while self.accept(","):
                args.append(self.expression())

        self.expect(")")

        # Reject empty function calls such as sin().
        if not args:
            raise ParseError(
                f"Function '{name}' requires at least one argument",
                token.pos,
            )

        if name in expected_args:
            expected = expected_args[name]

            if isinstance(expected, int):
                valid_count = len(args) == expected
            else:
                minimum, maximum = expected
                valid_count = (
                    len(args) >= minimum
                    and (maximum is None or len(args) <= maximum)
                )

            if not valid_count:
                raise ParseError(
                    f"Invalid number of arguments for '{name}'",
                    token.pos,
                )

        return ("call", name, tuple(args))


def _param_position(text, name):
    """Where ``name`` first appears as a token in ``text`` (0 when unknown)."""
    try:
        for token in tokenize(text):
            if token.kind == "ident" and token.value == name:
                return token.pos
    except ParseError:
        pass
    return 0


def _param_cache_key(text, params):
    """The validated parameters as a hashable, sorted (name, value) tuple.

    Parameters read as literal numbers, so a name must be text and a value
    must convert to a finite float; anything else is a ParseError pointing at
    the name in ``text``.
    """
    if params is None:
        return ()
    if not isinstance(params, Mapping):
        raise ParseError("Formula parameters must be a mapping", 0)
    try:
        items = list(params.items())
    except (TypeError, ValueError) as exc:
        raise ParseError("Formula parameters must be a mapping", 0) from exc
    key = []
    for name, value in items:
        if not isinstance(name, str):
            raise ParseError(f"Formula parameter name {name!r} must be text", 0)
        pos = _param_position(text, name)
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            number = None
        if number is None or not math.isfinite(number):
            raise ParseError(
                f"Formula parameter '{name}' must be a finite number", pos)
        key.append((name, number))
    try:
        return tuple(sorted(key))
    except TypeError as exc:  # defensive: names are text and values floats
        raise ParseError("Formula parameters must be hashable", 0) from exc


@lru_cache(maxsize=1024)
def _parse_expression_cached(text: str, params: tuple = ()):
    return _parse_expression(text, params)


# Longer texts are parsed without being kept: the memo is bounded by count,
# and one 5000-character entry holds a tree of megabytes (1024 of them would
# be hundreds of MB).  Long formulas are rarely repeated verbatim anyway -
# the solver's candidates are all different - while the short ones the HUD
# and the editor re-parse every frame stay cached.
_PARSE_CACHE_MAX_TEXT = 256


def _parse_expression(text: str, params: tuple = ()):
    if len(text) > MAX_TEXT_LEN:
        raise ParseError("Expression too long", MAX_TEXT_LEN)
    return Expression(Parser(text, dict(params)).parse())


def parse_expression(text, params=None):
    """Parse a general expression into an Expression object.

    ``params`` maps parameter names (the game's slider letters) to values;
    each one then reads as that number.

    Parsed expressions are memoized (bounded LRU): the same expression text
    is re-parsed on every call today (validation, solver, daily generation),
    and a parsed ``Expression`` is immutable, so sharing it is safe.
    """
    if not isinstance(text, str):
        raise ParseError("Expression must be text", 0)
    key = _param_cache_key(text, params)
    try:
        if len(text) > _PARSE_CACHE_MAX_TEXT:
            return _parse_expression(text, key)
        return _parse_expression_cached(text, key)
    except RecursionError as exc:
        raise ParseError("Expression is nested too deeply", 0) from exc


def try_parse_expression(text):
    """Return (Expression, None) or (None, error message)."""
    try:
        return parse_expression(text), None
    except ParseError as exc:
        return None, exc.message


# Backward-compatible private alias.
_Parser = Parser


__all__ = ["Parser", "_Parser", "parse_expression", "try_parse_expression"]

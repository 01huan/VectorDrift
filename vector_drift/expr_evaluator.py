"""Evaluation of parsed expression nodes.

Also defines :class:`Expression`, the public value object returned by the
parser, because evaluation is the only thing it does.
"""

import math
from dataclasses import dataclass

from .expr_errors import EvaluationError
from .config import MAX_EXPR_RESULT as MAX_ABS_RESULT
from .expr_registry import FUNCTIONS

_LOG10_MAX_RESULT = math.log10(MAX_ABS_RESULT)
# Above this the float exponential itself overflows; anything smaller is a
# cheap, finite intermediate (even if the final result is later rejected).
_MAX_EXP_ARG = 709.0


@dataclass(frozen=True)
class Expression:
    """A parsed expression that can be evaluated for any x and y."""

    _node: tuple

    def evaluate(self, x=0.0, y=0.0):
        try:
            result = evaluate_node(self._node, {"x": x, "y": y})
            result = float(result)
        except EvaluationError:
            raise
        except (ArithmeticError, LookupError, ValueError, TypeError,
                RecursionError, MemoryError) as exc:
            # LookupError: a function registered at parse time was removed
            # from the registry since (the registry is mutable).
            raise EvaluationError(
                f"Cannot evaluate expression: {exc}"
            ) from exc

        if not math.isfinite(result) or abs(result) > MAX_ABS_RESULT:
            raise EvaluationError("Expression produced a non-finite value")

        return result

    __call__ = evaluate


def _evaluate_power(a, b):
    # Pre-check via log10 so 10^1e9 (OverflowError) and huge-but-finite
    # results (tunneling REACHED + pygame crash) both become diverged.
    try:
        if b == 0:
            return 1.0
        if a == 0:
            if b < 0:
                raise ZeroDivisionError("0.0 cannot be raised to a negative power")
            return 0.0
        abs_a = abs(a)
        if abs_a == 1.0:
            if a == 1.0:
                return 1.0
            # (-1)^b: only integer exponents are real-valued.
            if not math.isfinite(b) or b != math.floor(b):
                raise ValueError("Negative base with non-integer exponent")
            return 1.0 if int(math.fmod(abs(b), 2.0)) == 0 else -1.0
        if a < 0.0 and (not math.isfinite(b) or b != math.floor(b)):
            # (-2)^2.5 has no real value; CPython returns a complex number
            # that float() then rejects, so say what is wrong here.
            raise ValueError("Negative base with non-integer exponent")
        if not (math.isfinite(a) and math.isfinite(b)):
            result = a ** b
            if not math.isfinite(result):
                raise OverflowError("Result is not finite")
            if abs(float(result)) > MAX_ABS_RESULT:
                raise OverflowError("Result too large")
            return result
        log10_mag = math.log10(abs_a) * b
    except (ValueError, OverflowError, ZeroDivisionError):
        raise
    if log10_mag > _LOG10_MAX_RESULT:
        raise OverflowError("Result too large")
    # No underflow clamp: Python's pow already returns 0.0 (or a subnormal)
    # for tiny results, and clamping at 1e-308 would lose subnormals.
    result = a ** b
    if not math.isfinite(result):
        raise OverflowError("Result is not finite")
    if abs(float(result)) > MAX_ABS_RESULT:
        raise OverflowError("Result too large")
    return result


def evaluate_node(node, variables):
    kind = node[0]

    if kind == "num":
        return node[1]

    if kind == "var":
        return variables[node[1]]

    if kind == "neg":
        return -evaluate_node(node[1], variables)

    if kind == "binary":
        op, left, right = node[1], node[2], node[3]
        a = evaluate_node(left, variables)
        b = evaluate_node(right, variables)

        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            if b == 0:
                raise ZeroDivisionError("division by zero")
            return a / b
        if op == "^":
            return _evaluate_power(a, b)

    if kind == "call":
        name, args = node[1], node[2]
        values = [evaluate_node(arg, variables) for arg in args]
        # Fast-path guard for exp-family: avoid the float overflow of the
        # exponential itself (exp(1e9)).  Smaller intermediates stay legal
        # even when the final result is later rejected by the MAX_ABS_RESULT
        # check, so a cancelling product such as exp(100)*0 still evaluates.
        if name == "exp" and len(values) == 1:
            try:
                v = float(values[0])
            except (TypeError, ValueError, OverflowError):
                pass
            else:
                if math.isfinite(v) and v > _MAX_EXP_ARG:
                    raise OverflowError("Result too large")
        return FUNCTIONS[name](*values)

    raise EvaluationError(f"Unknown expression node: {kind}")


# Backward-compatible private alias.
_evaluate = evaluate_node


__all__ = ["Expression", "evaluate_node", "_evaluate"]

"""Evaluation of parsed expression nodes.

Also defines :class:`Expression`, the public value object returned by the
parser, because evaluation is the only thing it does.

A parsed node tree is compiled once into nested closures
(:func:`compile_node`): evaluating it then costs one Python call per
operation, with the node kind and the operator resolved up front.  The tuple
tree itself is kept (``Expression._node``) for the static analysis that walks
it, such as the singularity analysis in :mod:`vector_drift.expr_analysis`.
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
    """A parsed expression that can be evaluated for any x and y.

    ``_node`` is the parsed tuple tree (kept for static analysis) and
    ``_compiled`` its closure form, built once here.  ``_compiled`` is not a
    dataclass field: equality, hashing and repr stay those of the tree.
    """

    _node: tuple

    def __post_init__(self):
        try:
            compiled = compile_node(self._node)
        except (ArithmeticError, LookupError, ValueError, TypeError,
                RecursionError, MemoryError):
            # A malformed or pathologically deep tree keeps working through
            # the interpreter, which raises the same error at evaluation
            # time (evaluate() turns it into an EvaluationError there).
            compiled = None
        object.__setattr__(self, "_compiled", compiled)

    def __getstate__(self):
        # _compiled is a closure, which cannot be pickled; the tree can, and
        # it is the whole value of the expression.
        return {"_node": self._node}

    def __setstate__(self, state):
        object.__setattr__(self, "_node", state["_node"])
        self.__post_init__()

    def _evaluate_raw(self, x=0.0, y=0.0):
        """The node's value at (x, y), before the float and ceiling checks.

        Uses the compiled closure when there is one; the node interpreter is
        the reference and the fallback for trees too deep to compile.
        """
        compiled = self._compiled
        if compiled is None:
            return evaluate_node(self._node, {"x": x, "y": y})
        return compiled(x, y)

    def evaluate(self, x=0.0, y=0.0):
        try:
            result = float(self._evaluate_raw(x, y))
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


def _guard_exp(value):
    """Reject an exp() argument whose exponential would overflow.

    Avoids the float overflow of the exponential itself (exp(1e9)).  Smaller
    intermediates stay legal even when the final result is later rejected by
    the MAX_ABS_RESULT check, so a cancelling product such as exp(100)*0
    still evaluates.
    """
    try:
        v = float(value)
    except (TypeError, ValueError, OverflowError):
        return
    if math.isfinite(v) and v > _MAX_EXP_ARG:
        raise OverflowError("Result too large")


def compile_node(node):
    """Compile a node tree into a closure ``f(x, y)``.

    The closure computes exactly what :func:`evaluate_node` computes for
    ``variables = {"x": x, "y": y}`` - including which exception each failure
    raises - but the node kind and, for operators, the operation are resolved
    here once instead of on every evaluation.

    Trees too deep for this recursion raise RecursionError; callers that need
    to keep such trees working (Expression) fall back to the interpreter.
    """
    kind = node[0]

    if kind == "num":
        value = node[1]
        return lambda x, y: value

    if kind == "var":
        name = node[1]
        if name == "x":
            return lambda x, y: x
        if name == "y":
            return lambda x, y: y

        def variable(x, y):
            raise KeyError(name)
        return variable

    if kind == "neg":
        operand = compile_node(node[1])
        return lambda x, y: -operand(x, y)

    if kind == "binary":
        op = node[1]
        left = compile_node(node[2])
        right = compile_node(node[3])

        if op == "+":
            return lambda x, y: left(x, y) + right(x, y)
        if op == "-":
            return lambda x, y: left(x, y) - right(x, y)
        if op == "*":
            return lambda x, y: left(x, y) * right(x, y)
        if op == "/":
            def divide(x, y):
                a = left(x, y)
                b = right(x, y)
                if b == 0:
                    raise ZeroDivisionError("division by zero")
                return a / b
            return divide
        if op == "^":
            def power(x, y):
                a = left(x, y)
                b = right(x, y)
                return _evaluate_power(a, b)
            return power

        def unknown_binary(x, y):
            # evaluate_node evaluates both sides before it finds no operation.
            left(x, y)
            right(x, y)
            raise EvaluationError("Unknown expression node: binary")
        return unknown_binary

    if kind == "call":
        name = node[1]
        args = tuple(compile_node(arg) for arg in node[2])

        if name == "exp" and len(args) == 1:
            arg = args[0]

            def exponential(x, y):
                value = arg(x, y)
                _guard_exp(value)
                return FUNCTIONS[name](value)
            return exponential

        if len(args) == 1:
            arg = args[0]

            def call_one(x, y):
                # Like evaluate_node: the argument is evaluated before the
                # function is looked up (a removed function is only an error
                # once its arguments are fine).
                value = arg(x, y)
                return FUNCTIONS[name](value)
            return call_one

        if len(args) == 2:
            first, second = args

            def call_two(x, y):
                a = first(x, y)
                b = second(x, y)
                return FUNCTIONS[name](a, b)
            return call_two

        def call_many(x, y):
            values = [arg(x, y) for arg in args]
            return FUNCTIONS[name](*values)
        return call_many

    def unknown(x, y):
        raise EvaluationError(f"Unknown expression node: {kind}")
    return unknown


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
        if name == "exp" and len(values) == 1:
            _guard_exp(values[0])
        return FUNCTIONS[name](*values)

    raise EvaluationError(f"Unknown expression node: {kind}")


# Backward-compatible private alias.
_evaluate = evaluate_node


__all__ = ["Expression", "compile_node", "evaluate_node", "_evaluate"]

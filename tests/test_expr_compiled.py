"""The compiled closure must compute exactly what the node interpreter does."""
import pickle

import pytest

from vector_drift.expr_errors import EvaluationError
from vector_drift.expr_evaluator import evaluate_node
from vector_drift.expr_parser import parse_expression
from vector_drift.expr_registry import FUNCTIONS

POINTS = [(0.0, 0.0), (0.7, -0.3), (-2.5, 4.0), (1e6, -1e6)]

EXPRESSIONS = [
    "",
    "x - y + 1",
    "-(x^2) + 3*y",
    "sin(x) - cos(y)",
    "log(abs(x) + 1, 2)",
    "min(x, y)^2 / (x^2 + y^2)",
    "exp(x) / 1000",
    "tan(x) + 1/tan(y)",          # undefined at some points
    "sqrt(x) + arcsin(y)",        # domain edges at some points
]


@pytest.mark.parametrize("text", EXPRESSIONS)
def test_compiled_expression_matches_the_interpreter(text):
    expr = parse_expression(text)
    for x, y in POINTS:
        try:
            expected = evaluate_node(expr._node, {"x": x, "y": y})
        except Exception as exc:      # the same failure, with the same message
            with pytest.raises(type(exc)) as info:
                expr._evaluate_raw(x, y)
            assert str(info.value) == str(exc)
        else:
            assert repr(expr._evaluate_raw(x, y)) == repr(expected)


def test_compiled_calls_use_the_live_registry():
    # FUNCTIONS is mutable: replacing a function after parsing must be seen
    # by the compiled call, exactly as by the interpreter.
    FUNCTIONS["late_fn"] = lambda value: value + 1
    try:
        expr = parse_expression("late_fn(x)")
        FUNCTIONS["late_fn"] = lambda value: value * 2
        assert expr.evaluate(3.0) == 6.0
    finally:
        FUNCTIONS.pop("late_fn", None)


def test_expression_survives_a_pickle_round_trip():
    # The compiled closure is not picklable, but the tree (the value) is.
    expr = parse_expression("sin(x) - y")

    clone = pickle.loads(pickle.dumps(expr))

    assert clone == expr
    assert clone.evaluate(0.5, 2.0) == expr.evaluate(0.5, 2.0)


def test_a_tree_too_deep_to_compile_still_parses_and_fails_at_evaluation():
    expr = parse_expression("x+" * 2499 + "x")

    with pytest.raises(EvaluationError):
        expr.evaluate(1.0)

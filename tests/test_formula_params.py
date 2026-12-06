"""Formula parameters: a*(5 - x) gets a slider for a on the game screen."""

import math

import pytest

from vector_drift.expr_parser import ParseError, diagnose_expression, parse_expression
from vector_drift.formula_params import (
    PARAM_MAX, PARAM_MIN, clamp, find_params, first_extra_param, format_value, is_param_name,
    substitute,
)


# --- the parser --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text, params, x, expected",
    [
        ("a*(5 - x)", {"a": 2}, 1, 8),
        ("a(x + 1)", {"a": 3}, 1, 6),
        ("2a", {"a": 1.5}, 0, 3),
        ("-a^2", {"a": 3}, 0, -9),
        ("a + b", {"a": 1, "b": 2}, 0, 3),
        ("A*x", {"a": 4}, 2, 8),
    ],
)
def test_a_parameter_reads_as_its_value(text, params, x, expected):
    assert parse_expression(text, params).evaluate(x, 0) == pytest.approx(expected)


def test_without_a_value_a_parameter_is_still_an_unknown_symbol():
    with pytest.raises(ParseError) as exc_info:
        parse_expression("a*x")
    assert exc_info.value.message == "Unknown symbol 'a'"
    expr, error, pos = diagnose_expression("2*b", {"a": 1})
    assert expr is None and error == "Unknown symbol 'b'" and pos == 2


def test_values_are_part_of_the_parse_cache_key():
    assert parse_expression("a", {"a": 1}).evaluate() == 1
    assert parse_expression("a", {"a": 2}).evaluate() == 2


# --- names, values and substitution ------------------------------------------------------
@pytest.mark.parametrize("name, ok", [("a", True), ("k", True), ("A", True), ("x", False),
                                      ("y", False), ("e", False), ("ab", False), ("pi", False),
                                      ("é", False)])
def test_parameter_names_are_single_letters_other_than_x_y_and_e(name, ok):
    assert is_param_name(name) is ok


def test_find_params_lists_names_in_order_of_first_use():
    assert find_params("b*x + a", "a*y + c + B") == ["b", "a", "c"]
    assert find_params("sin(x) + e + pi*y") == []
    assert find_params("a +* (", "k") == ["a", "k"]       # a syntax error still shows its letters
    assert find_params("1.2.3 + a") == []                   # text that does not tokenize: none


def test_first_extra_param_points_at_the_letter_past_the_limit():
    assert first_extra_param("a + b + c + d", {"a": 1, "b": 1, "c": 1}) == 12
    assert first_extra_param("a + b", {"a": 1, "b": 1}) is None


@pytest.mark.parametrize("value, expected", [(1.0, 1.0), (2.345, 2.3), (-0.06, -0.1),
                                             (99, PARAM_MAX), (-99, PARAM_MIN), ("x", 1.0),
                                             (float("nan"), 1.0)])
def test_clamp_keeps_values_on_the_slider(value, expected):
    assert clamp(value) == pytest.approx(expected)


@pytest.mark.parametrize("value, text", [(1.0, "1"), (-2.5, "-2.5"), (0.1, "0.1"), (0.0, "0"),
                                         (-0.0, "0"), (10, "10"), (0.30000000000000004, "0.3")])
def test_values_are_written_as_typed(value, text):
    assert format_value(value) == text
    assert "e" not in format_value(value)


@pytest.mark.parametrize(
    "text, values, typed",
    [
        ("a*(5 - x)", {"a": 1.5}, "(1.5)*(5 - x)"),
        ("2a", {"a": -2}, "2(-2)"),
        ("-a^2 + b", {"a": 3, "b": 0.5}, "-(3)^2 + (0.5)"),
        ("a + q", {"a": 1}, "(1) + q"),
        ("1.2.3 a", {"a": 1}, "1.2.3 a"),
    ],
)
def test_substitute_writes_each_value_in_brackets(text, values, typed):
    assert substitute(text, values) == typed


@pytest.mark.parametrize("text", ["2a", "-a^2", "a(x + 1)", "x^a", "a/b - b*a", "A*x"])
def test_substituted_text_means_the_same_as_the_parameters(text):
    values = {"a": -1.5, "b": 2}
    with_params = parse_expression(text, values).evaluate(1.25, 0.5)
    typed = parse_expression(substitute(text, values)).evaluate(1.25, 0.5)
    assert typed == pytest.approx(with_params)


def test_math_is_unchanged_for_formulas_without_letters():
    assert parse_expression("2pi*x", {}).evaluate(1, 0) == pytest.approx(2 * math.pi)

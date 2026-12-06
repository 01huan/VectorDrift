
import math

import pytest

import vector_drift.expr_parser as ep
from vector_drift.expr_parser import (
    Expression,
    EvaluationError,
    ParseError,
    diagnose_expression,
    parse_expression,
    register_function,
    try_parse_expression,
)


# ============================================================
# General expression parser
# ============================================================

@pytest.mark.parametrize(
    "text, x, y, expected",
    [
        ("", 0, 0, 0),
        ("   ", 0, 0, 0),
        ("42", 0, 0, 42),
        (".5", 0, 0, 0.5),
        ("1.25", 0, 0, 1.25),
        ("x", 3, 4, 3),
        ("y", 3, 4, 4),
        ("X + Y", 3, 4, 7),
        ("2x", 3, 4, 6),
        ("2*x", 3, 4, 6),
        ("2 x", 3, 4, 6),
        ("-x", 3, 4, -3),
        ("+y", 3, 4, 4),
        ("x + y + 1", 3, 4, 8),
        ("x - y", 3, 4, -1),
        ("2x - 3y + 5", 3, 4, -1),
        ("2(x + 1)", 3, 4, 8),
        ("(x + y) * 2", 3, 4, 14),
        ("(x + 1)(y + 1)", 3, 4, 20),
        ("2pi", 0, 0, 2 * math.pi),
        ("2e", 0, 0, 2 * math.e),
        ("pi", 0, 0, math.pi),
        ("e", 0, 0, math.e),
        ("1 / 2", 0, 0, 0.5),
        ("2^3", 0, 0, 8),
        ("2**3", 0, 0, 8),
        ("x^2", 3, 4, 9),
        ("x**2", 3, 4, 9),
        ("-x^2", 3, 4, -9),
        ("(-x)^2", 3, 4, 9),
        ("2^3^2", 0, 0, 512),
        ("x^-2", 2, 0, 0.25),
        ("2 + 3 * 4", 0, 0, 14),
        ("(2 + 3) * 4", 0, 0, 20),
        ("--x", 3, 0, 3),
        ("x + -y", 3, 4, -1),
        ("x - -y", 3, 4, 7),
        ("−x", 3, 0, -3),
    ],
)
def test_parse_expression_evaluate(text, x, y, expected):
    expr = parse_expression(text)

    assert isinstance(expr, Expression)
    assert expr.evaluate(x, y) == pytest.approx(expected)


def test_expression_is_callable():
    expr = parse_expression("2x - y + 1")

    assert expr(3, 4) == pytest.approx(3)
    assert expr.evaluate(x=3, y=4) == pytest.approx(3)


# ============================================================
# Arithmetic precedence and associativity
# ============================================================

@pytest.mark.parametrize(
    "text, expected",
    [
        ("2 + 3 * 4", 14),
        ("(2 + 3) * 4", 20),
        ("2 * 3 + 4", 10),
        ("8 / 4 * 2", 4),
        ("10 - 3 - 2", 5),
        ("2^3^2", 512),
        ("-2^2", -4),
        ("(-2)^2", 4),
        ("2^-2", 0.25),
        ("2**3", 8),
    ],
)
def test_operator_precedence(text, expected):
    assert parse_expression(text).evaluate() == pytest.approx(expected)


# ============================================================
# Built-in functions and constants
# ============================================================

@pytest.mark.parametrize(
    "text, x, y, expected",
    [
        ("sin(x)", math.pi / 2, 0, 1),
        ("cos(x)", 0, 0, 1),
        ("tan(x)", 0, 0, 0),
        ("asin(x)", 1, 0, math.pi / 2),
        ("acos(x)", 1, 0, 0),
        ("atan(x)", 1, 0, math.pi / 4),
        ("sinh(x)", 0, 0, 0),
        ("cosh(x)", 0, 0, 1),
        ("tanh(x)", 0, 0, 0),
        ("exp(x)", 0, 0, 1),
        ("log(x)", 1, 0, 0),
        ("log(8, 2)", 0, 0, 3),
        ("ln(e)", 0, 0, 1),
        ("log10(100)", 0, 0, 2),
        ("sqrt(x)", 9, 0, 3),
        ("abs(y)", 0, -5, 5),
        ("floor(x)", 2.9, 0, 2),
        ("ceil(x)", 2.1, 0, 3),
        ("min(x, y)", 3, 4, 3),
        ("max(x, y)", 3, 4, 4),
        ("sqrt(x^2 + y^2)", 3, 4, 5),
        ("sin(pi / 2)", 0, 0, 1),
        ("2sin(pi / 2)", 0, 0, 2),
    ],
)
def test_builtin_functions(text, x, y, expected):
    expr = parse_expression(text)

    assert expr.evaluate(x, y) == pytest.approx(expected)


# ============================================================
# Syntax errors
# ============================================================

@pytest.mark.parametrize(
    "text, message, pos",
    [
        ("@", "Unexpected character '@'", 0),
        ("x = 1", "Enter only the expression, without '='", 2),
        ("z", "Unknown symbol 'z'", 0),
        ("unknown(x)", "Unknown symbol 'unknown'", 0),
        ("sin()", "Function 'sin' requires at least one argument", 0),
        ("sin(1, 2)", "Invalid number of arguments for 'sin'", 0),
        ("sqrt(1, 2)", "Invalid number of arguments for 'sqrt'", 0),
        ("log()", "Function 'log' requires at least one argument", 0),
        ("min(1)", "Invalid number of arguments for 'min'", 0),
        ("max(1, 2, 3)", "Invalid number of arguments for 'max'", 0),
        ("(x + 1", "Expected ')'", 6),
        ("x + )", "Unexpected token ')'", 4),
        ("2 + * 3", "Unexpected token '*'", 4),
        ("1.2.3", "Invalid number (two decimal points)", 0),
        ("1,5", "Unexpected token ','", 1),
        ("x #", "Unexpected character '#'", 2),
    ],
)
def test_parse_expression_syntax_errors(text, message, pos):
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == message
    assert exc_info.value.pos == pos


def test_try_parse_expression_success():
    expr, error = try_parse_expression("x^2 + y^2")

    assert error is None
    assert isinstance(expr, Expression)
    assert expr.evaluate(3, 4) == pytest.approx(25)


@pytest.mark.parametrize(
    "text, message",
    [
        ("z", "Unknown symbol 'z'"),
        ("sin()", "Function 'sin' requires at least one argument"),
        ("x = 1", "Enter only the expression, without '='"),
    ],
)
def test_try_parse_expression_failure(text, message):
    expr, error = try_parse_expression(text)

    assert expr is None
    assert error == message


def test_diagnose_expression_success():
    expr, error, pos = diagnose_expression("x^2 + y^2")

    assert isinstance(expr, Expression)
    assert error is None
    assert pos is None


def test_diagnose_expression_failure():
    expr, error, pos = diagnose_expression("x + )")

    assert expr is None
    assert error == "Unexpected token ')'"
    assert pos == 4


# ============================================================
# Evaluation errors
# ============================================================

@pytest.mark.parametrize(
    "text, x, y",
    [
        ("1 / 0", 0, 0),
        ("1 / (x - 1)", 1, 0),
        ("sqrt(-1)", 0, 0),
        ("log(-1)", 0, 0),
        ("asin(2)", 0, 0),
        ("10^10000 * 10^10000", 0, 0),
        ("10^10000", 0, 0),
    ],
)
def test_evaluation_errors(text, x, y):
    expr = parse_expression(text)

    with pytest.raises(EvaluationError):
        expr.evaluate(x, y)


def test_expression_rejects_non_finite_variable_result():
    expr = parse_expression("x")

    with pytest.raises(EvaluationError, match="non-finite"):
        expr.evaluate(float("inf"), 0)


def test_expression_evaluation_does_not_fail_during_parsing():
    expr = parse_expression("1 / x")

    with pytest.raises(EvaluationError):
        expr.evaluate(0, 0)


# ============================================================
# Custom functions
# ============================================================

def test_register_custom_function():
    name = "test_cube_function"

    register_function(name, lambda value: value ** 3)

    try:
        expr = parse_expression(f"{name}(x)")

        assert expr.evaluate(3, 0) == pytest.approx(27)
    finally:
        ep.FUNCTIONS.pop(name, None)


def test_a_function_removed_after_parsing_is_an_evaluation_error():
    register_function("temp_fn", lambda value: value)
    try:
        expr = parse_expression("temp_fn(x)")
    finally:
        ep.FUNCTIONS.pop("temp_fn", None)
    with pytest.raises(EvaluationError):
        expr.evaluate(1.0)


def test_register_function_rejects_invalid_name():
    with pytest.raises(ValueError, match="Invalid function name"):
        register_function("bad-name", lambda x: x)


def test_register_function_rejects_variable_name():
    with pytest.raises(ValueError, match="conflicts"):
        register_function("x", lambda x: x)


def test_register_function_rejects_constant_name():
    with pytest.raises(ValueError, match="conflicts"):
        register_function("pi", lambda x: x)


def test_register_function_requires_callable():
    with pytest.raises(TypeError, match="callable"):
        register_function("not_callable", 123)


# ============================================================
# Numeric overflow and finite results
# ============================================================


def test_expression_result_is_float():
    expr = parse_expression("2^3")

    assert expr.evaluate() == 8.0
    assert isinstance(expr.evaluate(), float)


# ============================================================
# Huge-finite / overflow guards (tan(pi/2), 10^1e9, giant literals)
# ============================================================

def test_tan_pi_over_2_diverges():
    # math.tan(pi/2) == 1.6e16: finite, so isfinite() alone cannot stop it.
    expr = parse_expression("tan(pi/2)")

    with pytest.raises(EvaluationError):
        expr.evaluate()


def test_power_overflow_diverges():
    with pytest.raises(EvaluationError):
        parse_expression("10^1000000000").evaluate()


def test_huge_power_result_diverges():
    # 9^40 ~= 1e38: finite but far beyond any sane force.
    with pytest.raises(EvaluationError):
        parse_expression("9^40").evaluate()


def test_giant_literal_rejected_at_parse():
    with pytest.raises(ParseError):
        parse_expression("99999999999999999999*x")


def test_long_literal_rejected_at_parse():
    with pytest.raises(ParseError):
        parse_expression("9" * 100 + "*x")


def test_overlong_text_rejected_at_parse():
    with pytest.raises(ParseError):
        parse_expression("x+" * 300)


def test_deeply_nested_rejected_at_parse():
    with pytest.raises(ParseError):
        parse_expression("sin(" * 200 + "x" + ")" * 200)


# ============================================================
# Boundary coverage (report section 2.3)
# ============================================================


def test_tiny_fraction_not_miskilled_by_digit_limit():
    # 0.00000000000000000001 is 1e-20: single significant digit, must parse.
    expr = parse_expression("0.00000000000000000001*x")

    assert expr.evaluate(2.0) == pytest.approx(2e-20)


def test_significant_digit_boundary():
    # 20 significant nines -> digit-count rejects; 13 nines (9e12) ->
    # magnitude ceiling rejects; 12 nines (9.99e11) stays legal.
    with pytest.raises(ParseError):
        parse_expression("9" * 20 + "*x")
    with pytest.raises(ParseError):
        parse_expression("9" * 13 + "*x")
    expr = parse_expression("9" * 12 + "*x")

    assert expr.evaluate(1.0) == pytest.approx(float("9" * 12))

def test_text_length_boundary():
    from vector_drift import config

    ok = "x+" * 2499 + "x"  # 4999 chars
    bad = "x+" * 2500 + "x"  # 5001 chars

    assert len(ok) == config.MAX_EXPR_TEXT_LEN - 1
    parse_expression(ok)
    with pytest.raises(ParseError):
        parse_expression(bad)

def test_negative_base_fractional_exponent_diverges():
    with pytest.raises(EvaluationError):
        parse_expression("(-1)^0.5").evaluate()


def test_tiny_power_result_clamps_to_zero():
    assert parse_expression("10^-400").evaluate() == 0.0


def test_exp_overflow_diverges_without_materialising():
    with pytest.raises(EvaluationError):
        parse_expression("exp(100)").evaluate()
    # Intermediate-guarded but still legal: final result within ceiling.
    # (Parser has no scientific notation, so divide by a 6-digit literal.)
    assert parse_expression("exp(10)/100000").evaluate() == pytest.approx(0.22026465794806717)


def test_linear_backstop_rejects_huge_coefficient():
    with pytest.raises(ParseError):
        parse_expression("1000000000000000*x")


def test_power_keeps_a_subnormal_result():
    # 1e-310 is below the normal range but still representable.
    assert parse_expression("x^1").evaluate(1e-310) == pytest.approx(1e-310)


def test_exp_cancellation_is_not_rejected_early():
    # The intermediate exp(100) is huge, but the final result is not.
    assert parse_expression("exp(100)*0").evaluate() == 0.0


def test_singular_parts_handles_a_very_deep_expression():
    from vector_drift.expr_parser import singular_parts

    # Parses fine (the length limit allows it), but the tree is deeper than
    # the interpreter's recursion limit: the static analysis must give up
    # quietly instead of raising RecursionError during a flight setup.
    expr = parse_expression("x+" * 2499 + "x")
    assert singular_parts(expr) == ()


def test_zero_power_is_not_a_singular_part():
    from vector_drift.expr_parser import singular_parts

    # x^0 is never infinite, so x is not a pole of 1/(x^0).
    assert singular_parts(parse_expression("1/(x^0)")) == ()
    # ...while a negative power really is a pole at x = 0.
    assert parse_expression("x") in singular_parts(parse_expression("1/(x^-1)"))


# ============================================================
# Scientific notation is not part of the language
# ============================================================

SCI_MESSAGE = (
    "Scientific notation is not supported: write the number in full "
    "(e.g. 0.00001), or 2*e for a multiple of e"
)


@pytest.mark.parametrize(
    "text, pos",
    [
        ("1e-5", 1),
        ("1e5", 1),
        ("2.5E+3", 3),
        ("1e−5", 1),
        (".5e2", 2),
        ("3e5x", 1),
        ("2*1e-5", 3),
        ("2.5e-1", 3),
        ("2e3", 1),
        ("2e.5", 1),
        ("x + 10E2", 6),
    ],
)
def test_scientific_notation_is_one_clear_error(text, pos):
    # Before: 1e-5 silently read as 1*e - 5 and 2e3 failed on token 'e3'.
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == SCI_MESSAGE
    assert exc_info.value.pos == pos
    assert text[pos] in "eE"


@pytest.mark.parametrize(
    "text, x, y, expected",
    [
        ("2e", 0, 0, 2 * math.e),
        ("2E", 0, 0, 2 * math.e),
        ("2e-x", 1, 0, 2 * math.e - 1),
        ("2e*x", 2, 0, 4 * math.e),
        ("2e(x+1)", 1, 0, 4 * math.e),
        ("2e - 5", 0, 0, 2 * math.e - 5),
        ("2e -5", 0, 0, 2 * math.e - 5),
        ("2 e-5", 0, 0, 2 * math.e - 5),
        ("e-5", 0, 0, math.e - 5),
        ("-e", 0, 0, -math.e),
        ("x^2e", 2, 0, 4 * math.e),
        ("2e-", None, None, None),
    ],
)
def test_e_after_a_number_still_means_the_constant(text, x, y, expected):
    if expected is None:
        # Not scientific notation: the usual syntax error, not the new one.
        with pytest.raises(ParseError) as exc_info:
            parse_expression(text)
        assert exc_info.value.message != SCI_MESSAGE
        return
    assert parse_expression(text).evaluate(x, y) == pytest.approx(expected)


def test_unknown_name_after_a_number_is_unchanged():
    with pytest.raises(ParseError) as exc_info:
        parse_expression("2ex")

    assert exc_info.value.message == "Unexpected token 'ex'"
    assert exc_info.value.pos == 1


def test_scientific_notation_reports_through_every_entry_point():
    expr, error = try_parse_expression("1e-5")
    assert expr is None and error == SCI_MESSAGE

    expr, error, pos = diagnose_expression("2*1e-5")
    assert expr is None and error == SCI_MESSAGE and pos == 3

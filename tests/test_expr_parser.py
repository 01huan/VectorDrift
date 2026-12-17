
import math

import numpy as np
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
        ("cot(x)", math.pi / 4, 0, 1),
        ("sec(x)", 0, 0, 1),
        ("csc(x)", math.pi / 2, 0, 1),
        ("arcsin(x)", 1, 0, math.pi / 2),
        ("arccos(x)", 1, 0, 0),
        ("arctan(x)", 1, 0, math.pi / 4),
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
        ("unknown(x)", "Unknown function 'unknown'", 0),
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
        ("arcsin(2)", 0, 0),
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


@pytest.mark.parametrize("text, pole", [("cot(x)", "sin(x)"), ("csc(2x)", "sin(2x)"),
                                        ("sec(y)", "cos(y)"), ("tan(x)", "cos(x)")])
def test_trig_poles_are_singular_parts(text, pole):
    from vector_drift.expr_parser import singular_parts

    assert parse_expression(pole) in singular_parts(parse_expression(text))


@pytest.mark.parametrize("text", ["cot(0)", "csc(0)", "cot(pi)", "sec(pi/2)"])
def test_cot_sec_csc_diverge_at_their_poles(text):
    with pytest.raises(EvaluationError):
        parse_expression(text).evaluate()


def test_zero_power_is_not_a_singular_part():
    from vector_drift.expr_parser import singular_parts

    # x^0 is never infinite, so x is not a pole of 1/(x^0).
    assert singular_parts(parse_expression("1/(x^0)")) == ()
    # ...while a negative power really is a pole at x = 0.
    assert parse_expression("x") in singular_parts(parse_expression("1/(x^-1)"))


# ============================================================
# e is always Euler's number: there is no scientific notation
# ============================================================

@pytest.mark.parametrize(
    "text, same_as, expected",
    [
        ("1e-5", "e-5", math.e - 5),
        ("2e-5", "2*e-5", 2 * math.e - 5),
        ("2e-3", "2*e-3", 2 * math.e - 3),
        ("2 e", "2*e", 2 * math.e),
        ("2E", "2*e", 2 * math.e),
    ],
)
def test_e_after_a_number_is_euler_s_number(text, same_as, expected):
    value = parse_expression(text).evaluate()
    assert value == pytest.approx(parse_expression(same_as).evaluate())
    assert value == pytest.approx(expected)


@pytest.mark.parametrize("text, message, pos",
                         [("2e3", "Write 3e or e^3", 1), ("x3", "Write 3x or x^3", 0)])
def test_a_number_after_a_name_says_how_to_write_it(text, message, pos):
    # 2e3 is no scientific notation: it fails like x3 does.
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == message
    assert exc_info.value.pos == pos


@pytest.mark.parametrize("text", ["10^-5", "10**-5"])
def test_powers_of_ten_are_written_with_a_power(text):
    assert parse_expression(text).evaluate() == pytest.approx(0.00001)


# ============================================================
# Whitespace is ignored
# ============================================================

@pytest.mark.parametrize(
    "text, x, y, expected",
    [
        ("1 000", 0, 0, 1000),
        ("2 3", 0, 0, 23),
        ("1 000 000*x", 2, 0, 2000000),
        ("x + 2 .5", 1, 0, 3.5),
        ("1 . 5", 0, 0, 1.5),
        ("2	3", 0, 0, 23),
        ("2　3", 0, 0, 23),
        ("2 x", 5, 0, 10),
        ("2 (3)", 0, 0, 6),
        ("2 pi", 0, 0, 2 * math.pi),
        ("s i n(x)", math.pi / 2, 0, 1),
        ("x * * 2", 3, 0, 9),
        ("  - x  ", 4, 0, -4),
    ],
)
def test_whitespace_is_ignored(text, x, y, expected):
    # Before: 1 000 read as the product 1*000 = 0 and 2 3 as 6.
    assert parse_expression(text).evaluate(x, y) == pytest.approx(expected)


def test_names_parted_by_whitespace_join_and_multiply():
    assert parse_expression("x y").evaluate(3, 4) == pytest.approx(12)


@pytest.mark.parametrize(
    "text, message, pos",
    [
        ("x  =  1", "Enter only the expression, without '='", 3),
        ("x +   #", "Unexpected character '#'", 6),
        ("2 +  *  3", "Unexpected token '*'", 5),
        ("(x  +  1", "Expected ')'", 8),
        ("x²", "Use ^ for powers, e.g. x^2", 1),
        ("  1 .2 .3", "Invalid number (two decimal points)", 2),
        ("sin(  )", "Function 'sin' requires at least one argument", 0),
    ],
)
def test_error_positions_point_into_the_text_as_typed(text, message, pos):
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == message
    assert exc_info.value.pos == pos


@pytest.mark.parametrize("text, pos", [("x²", 1), ("2y³ + 1", 2), ("x⁻¹", 1)])
def test_superscript_powers_point_at_the_caret(text, pos):
    # Before: x² failed as "Invalid number", which did not say what to type.
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == "Use ^ for powers, e.g. x^2"
    assert exc_info.value.pos == pos


# ============================================================
# Function powers: sin^2(x) is sin(x)^2, sin^-1(x) is arcsin(x)
# ============================================================

@pytest.mark.parametrize(
    "text, same_as",
    [
        ("sin^2(x)", "sin(x)^2"),
        ("cos^3(x)", "cos(x)^3"),
        ("cot^2(x)", "1/tan(x)^2"),
        ("sec^2(x)", "1/cos(x)^2"),
        ("csc^2(x)", "1/sin(x)^2"),
        ("tan^1(x)", "tan(x)"),
        ("sinh^2(x)", "sinh(x)^2"),
        ("ln^2(x + 1)", "ln(x + 1)^2"),
        ("log^2(x + 1, 2)", "log(x + 1, 2)^2"),
        ("log10^2(x + 1)", "log10(x + 1)^2"),
        ("-sin^2(x)", "-(sin(x)^2)"),
        ("2sin^2(x)", "2*sin(x)^2"),
        ("sin^2(x)^3", "(sin(x)^2)^3"),
        ("sin^2(x) + cos^2(x)", "1"),
        ("sin ^ 2 ( x )", "sin(x)^2"),
        ("sin^-1(x)", "arcsin(x)"),
        ("cos^-1(x)", "arccos(x)"),
        ("tan^-1(x)", "arctan(x)"),
        ("sin^(-1)(x)", "arcsin(x)"),
        ("sin^{-1}(x)", "arcsin(x)"),
        ("sin^{2}(x)", "sin(x)^2"),
        ("sin^(2)(x)", "sin(x)^2"),
    ],
)
def test_a_power_on_a_function_name_is_written_as_in_maths_books(text, same_as):
    for x in (0.3, 0.7, -0.5):
        assert parse_expression(text).evaluate(x, 0) == pytest.approx(
            parse_expression(same_as).evaluate(x, 0))


@pytest.mark.parametrize(
    "text, message, pos",
    [
        ("sin^-2(x)", "Write sin(x)^-2", 4),
        ("sin^0.5(x)", "Write sin(x)^0.5", 4),
        ("sin^2.0000001(x)", "Write sin(x)^2.0000001", 4),
        ("sin^0(x)", "Write sin(x)^0", 4),
        ("sin^(1 + 1)(x)", "Write sin(x)^(...)", 4),
        ("sin^x(x)", "Write sin(x)^x", 4),
        ("sqrt^2(x)", "Write sqrt(x)^2", 5),
        ("exp^2(x)", "Write exp(x)^2", 4),
        ("sinh^-1(x)", "No inverse for 'sinh'", 5),
        ("ln^{-1}(x)", "No inverse for 'ln'", 3),
        ("sin^2x", "Use brackets: sin^2(x)", 0),
        ("sin^-1 x", "Use brackets: sin^-1(x)", 0),
        ("sin", "Use brackets: sin(x)", 0),
        ("2 + cos", "Use brackets: cos(x)", 4),
    ],
)
def test_other_function_powers_say_how_to_write_them(text, message, pos):
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == message
    assert exc_info.value.pos == pos


@pytest.mark.parametrize("old, new", [("asin", "arcsin"), ("acos", "arccos"), ("atan", "arctan")])
def test_the_old_inverse_names_point_to_the_new_ones(old, new):
    with pytest.raises(ParseError) as exc_info:
        parse_expression(f"{old}(x)")

    assert exc_info.value.message == f"Inverse: write {new}(x)"
    assert exc_info.value.pos == 0


@pytest.mark.parametrize(
    "text, same_as",
    [("{x + 1}*2", "(x + 1)*2"), ("x^{2}", "x^2"), ("2{x}", "2*x"), ("{x}{y}", "x*y"),
     ("{(x)}", "x")],
)
def test_curly_brackets_group_like_round_ones(text, same_as):
    assert parse_expression(text).evaluate(1.5, -2) == pytest.approx(
        parse_expression(same_as).evaluate(1.5, -2))


@pytest.mark.parametrize("text, message, pos", [("(x}", "Expected ')'", 2), ("{x)", "Expected '}'", 2)])
def test_brackets_must_match_their_kind(text, message, pos):
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == message
    assert exc_info.value.pos == pos


def test_a_one_letter_custom_function_is_still_a_call():
    register_function("f", lambda value: value + 1)
    try:
        assert parse_expression("f(x)").evaluate(2, 0) == pytest.approx(3)
    finally:
        ep.FUNCTIONS.pop("f", None)


# ============================================================
# A run of letters is the product of the names it is made of
# ============================================================

@pytest.mark.parametrize(
    "text, same_as",
    [
        ("xy", "x*y"),
        ("2xy", "2*x*y"),
        ("yx^2", "y*x^2"),
        ("pix", "pi*x"),
        ("2pixy", "2*pi*x*y"),
        ("ex", "e*x"),
        ("xe", "x*e"),
        ("epi", "e*pi"),
        ("XY", "x*y"),
        ("xsin(x)", "x*sin(x)"),
        ("ysin^2(x)", "y*sin(x)^2"),
        ("xy(x + 1)", "x*y*(x + 1)"),
        ("pi(x + 1)", "pi*(x + 1)"),
        ("sinh(x)", "sinh(x)"),
        ("exp(x)", "exp(x)"),
        ("arcsin(x / 9)", "arcsin(x / 9)"),
    ],
)
def test_a_run_of_letters_splits_into_names_longest_first(text, same_as):
    assert parse_expression(text).evaluate(0.5, 2) == pytest.approx(
        parse_expression(same_as).evaluate(0.5, 2))


@pytest.mark.parametrize(
    "text, same_as",
    [
        ("ax", "a*x"),
        ("2ab", "2*a*b"),
        ("asin(x)", "a*sin(x)"),
        ("a sin(x)", "a*sin(x)"),
        ("acosh(x)", "a*cosh(x)"),
        ("bmax(x, y)", "b*max(x, y)"),
    ],
)
def test_parameters_multiply_too(text, same_as):
    params = {"a": 2, "b": -3}
    assert parse_expression(text, params).evaluate(0.5, 2) == pytest.approx(
        parse_expression(same_as, params).evaluate(0.5, 2))


@pytest.mark.parametrize(
    "text, message, pos",
    [
        ("tanh2(x)", "Unknown function 'tanh2'", 0),
        ("2 + log2(x)", "Unknown function 'log2'", 4),
        ("ab(x + 1)", "Unknown function 'ab'", 0),
        ("sinx", "Use brackets: sin(x)", 0),
        ("sin x", "Use brackets: sin(x)", 0),
        ("2sin2x", "Use brackets: sin(x)", 1),
        ("lnx", "Use brackets: ln(x)", 0),
        ("log10x", "Use brackets: log10(x)", 0),
        ("arcsinx", "Use brackets: arcsin(x)", 0),
        ("pi2", "Write 2pi or pi^2", 0),
        ("xy10", "Write 10y or y^10", 1),
        ("xyz", "Unknown symbol 'z'", 2),
        ("sec", "Use brackets: sec(x)", 0),
        ("cotx", "Use brackets: cot(x)", 0),
        ("x_y", "Unknown symbol 'x_y'", 0),
    ],
)
def test_letters_that_make_no_product_are_errors(text, message, pos):
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == message
    assert exc_info.value.pos == pos


@pytest.mark.parametrize("text, new", [("asin(x)", "arcsin"), ("2acos(x)", "arccos"),
                                       ("atan(y)", "arctan")])
def test_without_a_parameter_a_the_old_inverse_names_point_to_the_new_ones(text, new):
    with pytest.raises(ParseError) as exc_info:
        parse_expression(text)

    assert exc_info.value.message == f"Inverse: write {new}(x)"
    assert exc_info.value.pos == text.index("a")


def test_spaced_a_sin_is_not_taken_for_the_old_inverse():
    with pytest.raises(ParseError) as exc_info:
        parse_expression("a sin(x)")

    assert exc_info.value.message == "Unknown symbol 'a'"


def test_a_name_added_later_is_read_whole():
    register_function("cube", lambda value: value ** 3)
    try:
        assert parse_expression("cube(x)").evaluate(2, 0) == pytest.approx(8)
        assert parse_expression("xcube(x)").evaluate(2, 0) == pytest.approx(16)
    finally:
        ep.FUNCTIONS.pop("cube", None)


# ============================================================
# Formula parameters are validated before they reach the cache
# ============================================================

@pytest.mark.parametrize(
    "value",
    ["zzz", [1], {"n": 1}, None, float("nan"), float("inf"), float("-inf"), 10 ** 400],
)
def test_a_parameter_value_that_is_not_a_finite_number_is_a_parse_error(value):
    with pytest.raises(ParseError) as exc_info:
        parse_expression("a*x", {"a": value})

    assert "a" in exc_info.value.message


@pytest.mark.parametrize("name", [1, None, ("a",)])
def test_a_parameter_name_that_is_not_text_is_a_parse_error(name):
    with pytest.raises(ParseError):
        parse_expression("a*x", {name: 1})


def test_parameters_must_be_a_mapping():
    with pytest.raises(ParseError):
        parse_expression("x", "ab")


def test_a_parameter_error_points_at_the_name_in_the_text():
    with pytest.raises(ParseError) as exc_info:
        parse_expression("x + b", {"b": "zzz"})

    assert exc_info.value.pos == 4


def test_diagnose_expression_reports_a_parameter_error_instead_of_raising():
    expr, error, pos = diagnose_expression("a*x", {"a": "zzz"})

    assert expr is None
    assert "a" in error
    assert pos == 0


def test_numeric_parameter_values_still_parse():
    for value in (2, 2.5, "2"):
        expected = float(value) * 3
        assert parse_expression("a*x", {"a": value}).evaluate(3, 0) == pytest.approx(expected)


def test_the_parser_reports_a_bad_parameter_value():
    with pytest.raises(ParseError):
        ep.Parser("a*x", {"a": [1]}).parse()


@pytest.mark.parametrize(
    "params",
    [
        np.array([1, 2]),      # multi-element: its truth value is ambiguous
        np.array(1.5),         # 0-d
        np.array([1.5]),       # one element
        object(),              # not a mapping at all
    ],
)
def test_params_that_are_not_mappings_are_parse_errors(params):
    with pytest.raises(ParseError):
        parse_expression("x", params)

    expr, error, pos = diagnose_expression("x", params)
    assert expr is None
    assert error == "Formula parameters must be a mapping"
    assert pos == 0


def test_params_is_never_asked_for_its_truth_value():
    class LoudMapping(dict):
        def __bool__(self):
            raise ValueError("the truth value is ambiguous")

    assert parse_expression("a*x", LoudMapping({"a": 2})).evaluate(3, 0) == pytest.approx(6)


def test_a_multi_element_array_parameter_value_is_a_parse_error():
    with pytest.raises(ParseError):
        parse_expression("a*x", {"a": np.array([1, 2])})

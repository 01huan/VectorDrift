"""Extensible mathematical expression parser.

Supported:
    2x, 2*x, -x, x/2, 1/2x
    x + y + 1
    (x + y) * 2
    x^2, x**2, -x^2
    sin(x), sqrt(x^2 + y^2), log(x), abs(y)
    pi, e
    Custom functions via register_function()

Variables: x, y
No eval() or arbitrary Python code execution.

The implementation is split into small modules:

* ``expr_registry``  -- constants, built-in functions, register_function
* ``expr_lexer``     -- tokenizer + implicit multiplication
* ``expr_grammar``   -- recursive-descent parser
* ``expr_evaluator`` -- node evaluation + the Expression value object
* ``expr_analysis``  -- diagnostics + singularity analysis
* ``config`` / ``expr_errors`` -- shared limits and exceptions

This module keeps the historical public import path: callers import the
language from here.
"""

from .expr_analysis import diagnose_expression, singular_parts
from .expr_errors import EvaluationError, ParseError
from .expr_evaluator import Expression
from .expr_grammar import Parser, parse_expression, try_parse_expression
from .expr_registry import (
    CONSTANTS,
    FUNCTIONS,
    register_function,
)


__all__ = [
    "Expression", "ParseError", "EvaluationError",
    "parse_expression", "try_parse_expression", "diagnose_expression",
    "register_function", "singular_parts",
    "CONSTANTS", "FUNCTIONS", "Parser",
]

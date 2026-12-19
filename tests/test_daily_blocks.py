"""A daily answer turned into blocks (daily_blocks.blocks_for_field).

Every answer the generator can draw is checked, not a random sample: the
coefficient rules of each template in daily_level give 9072 answers.
"""

import itertools
import random

import pytest

from vector_drift.daily_blocks import blocks_for_field
from vector_drift.daily_level import (CONSTANT_TERMS, NONZERO_COEFFS, TEMPLATES, DailyField,
                                      format_linear)
from vector_drift.expr_parser import parse_expression
from vector_drift.field_blocks import MAX_BLOCKS, Block, compose
from vector_drift.physics import ForceField

NEGATIVE = tuple(v for v in NONZERO_COEFFS if v < 0)
TOLERANCE = 1e-9

_points = random.Random(20261218)
POINTS = tuple((_points.uniform(-12, 12), _points.uniform(-7, 7)) for _ in range(20))


def _swing():
    for a, d, f in itertools.product(CONSTANT_TERMS, CONSTANT_TERMS, NEGATIVE):
        yield a, 0, 0, d, 0, f


def _side_swing():
    for a, b, d in itertools.product(CONSTANT_TERMS, NEGATIVE, CONSTANT_TERMS):
        yield a, b, 0, d, 0, 0


def _parabola():
    for a, d, e in itertools.product(CONSTANT_TERMS, CONSTANT_TERMS, NONZERO_COEFFS):
        yield a, 0, 0, d, e, 0


def _rotation():
    for a, d, c in itertools.product(CONSTANT_TERMS, CONSTANT_TERMS, NONZERO_COEFFS):
        for e in NONZERO_COEFFS:
            if e * c < 0:
                yield a, 0, c, d, e, 0


def _two_axis():
    for a, b, d, f in itertools.product(CONSTANT_TERMS, NONZERO_COEFFS, CONSTANT_TERMS,
                                        NONZERO_COEFFS):
        yield a, b, 0, d, 0, f


ENUMERATORS = {"swing": _swing, "side_swing": _side_swing, "parabola": _parabola,
               "rotation": _rotation, "two_axis": _two_axis}
EXPECTED_COUNTS = {"swing": 324, "side_swing": 324, "parabola": 648, "rotation": 2592,
                   "two_axis": 5184}


def _field(template, coeffs):
    a, b, c, d, e, f = coeffs
    return DailyField(template=template, coeffs=coeffs,
                      fx=format_linear(a, b, c), fy=format_linear(d, e, f))


def _all_fields(template):
    return [_field(template, coeffs) for coeffs in ENUMERATORS[template]()]


def _expected(template, coeffs):
    """The mapping table, written out independently: [(kind, options, params), ...]."""
    a, b, c, d, e, f = coeffs
    out = []
    if a or d:
        out.append(("push", {}, {"fx": a, "fy": d}))

    def axis_block(axis, coeff):
        if coeff < 0:
            return ("pull", {"axis": axis}, {"c": 0, "m": 0, "k": -coeff})
        return ("ramp", {"target": "f" + axis, "var": axis}, {"c": 0, "k": coeff})

    if template == "swing":
        out.append(axis_block("y", f))
    elif template == "side_swing":
        out.append(axis_block("x", b))
    elif template == "parabola":
        out.append(("ramp", {"target": "fy", "var": "x"}, {"c": 0, "k": e}))
    elif template == "rotation":
        if e > 0:
            out.append(("swirl", {"direction": "ccw"}, {"a": 0, "b": 0, "sx": -c, "sy": e}))
        else:
            out.append(("swirl", {"direction": "cw"}, {"a": 0, "b": 0, "sx": c, "sy": -e}))
    else:
        out.append(axis_block("x", b))
        out.append(axis_block("y", f))
    return out


def test_the_enumeration_matches_the_generator_templates():
    assert set(ENUMERATORS) == set(TEMPLATES)
    counts = {name: len(set(ENUMERATORS[name]())) for name in ENUMERATORS}
    assert counts == EXPECTED_COUNTS
    assert sum(counts.values()) == 9072


@pytest.mark.parametrize("template", sorted(ENUMERATORS))
def test_every_answer_becomes_at_most_max_blocks_with_the_same_force(template):
    for field in _all_fields(template):
        blocks = blocks_for_field(field)
        assert isinstance(blocks, tuple)
        assert 1 <= len(blocks) <= min(3, MAX_BLOCKS), field
        fx, fy = compose(blocks)
        composed = ForceField.from_exprs(parse_expression(fx), parse_expression(fy))
        original = ForceField.from_exprs(parse_expression(field.fx), parse_expression(field.fy))
        for x, y in POINTS:
            (ax, ay), (bx, by) = composed.at(x, y), original.at(x, y)
            assert abs(ax - bx) < TOLERANCE and abs(ay - by) < TOLERANCE, (field, fx, fy)


@pytest.mark.parametrize("template", sorted(ENUMERATORS))
def test_every_answer_follows_the_mapping_table_unsnapped(template):
    for field in _all_fields(template):
        blocks = blocks_for_field(field)
        expected = _expected(template, field.coeffs)
        assert [b.kind for b in blocks] == [kind for kind, _, _ in expected], field
        for block, (kind, options, params) in zip(blocks, expected):
            for name, value in options.items():
                assert block.options[name] == value, (field, block)
            # Block snaps its parameters to the slider grid: none may have moved.
            for name, value in params.items():
                assert block.params[name] == value, (field, block, name)


def test_push_only_when_a_constant_term_is_there():
    without = blocks_for_field(_field("two_axis", (0, -1, 0, 0, 0, 2)))
    assert [b.kind for b in without] == ["pull", "ramp"]
    with_fy = blocks_for_field(_field("parabola", (0, 0, 0, 0.5, -3, 0)))
    assert [b.kind for b in with_fy] == ["push", "ramp"]
    assert dict(with_fy[0].params) == {"fx": 0.0, "fy": 0.5}


def test_an_answer_that_carries_its_blocks_keeps_them():
    own = (Block("push", params={"fx": 1, "fy": -0.5}),
           Block("pull", options={"axis": "y"}, params={"c": 2, "m": 0.5, "k": 1.5}))
    fx, fy = compose(own)
    field = DailyField(template="of_its_own", coeffs=(), fx=fx, fy=fy, blocks=own)
    assert blocks_for_field(field) == own
    assert blocks_for_field(DailyField("of_its_own", (), fx, fy, blocks=list(own))) == own


def test_an_unknown_template_raises():
    with pytest.raises(ValueError):
        blocks_for_field(DailyField(template="spiral", coeffs=(0,) * 6, fx="0", fy="0"))

"""Every answer the version 2 templates can draw, not a random sample.

A scripted rng walks the real template functions through every choice they
offer, so the values, the order of the draws and the answers checked here are
the generator's own.
"""

from vector_drift.daily_blocks import blocks_for_field
from vector_drift.daily_level import TEMPLATES_V2
from vector_drift.expr_parser import parse_expression
from vector_drift.field_blocks import MAX_BLOCKS, Block, compose
from vector_drift.physics import ForceField

TOLERANCE = 1e-9
GRID = tuple((x, y) for x in (-11.5, -8.0, -3.0, 0.0, 2.5, 7.25, 12.0)
             for y in (-7.0, -2.0, 0.0, 1.5, 6.75))


class _ScriptedRng:
    """choice() follows ``path`` (then always the first value) and remembers what it was offered."""

    def __init__(self, path):
        self.path, self.offered, self.picks = path, [], []

    def choice(self, values):
        step = len(self.picks)
        index = self.path[step] if step < len(self.path) else 0
        self.offered.append(tuple(values))
        self.picks.append(values[index])
        return values[index]


def every_answer(template):
    """(offered, picks, DailyField) for every sequence of choices of ``template``."""
    path = []
    while True:
        rng = _ScriptedRng(path)
        field = TEMPLATES_V2[template](rng)
        yield rng.offered, tuple(rng.picks), field
        path = (path + [0] * len(rng.offered))[:len(rng.offered)]
        while path and path[-1] + 1 == len(rng.offered[len(path) - 1]):
            path.pop()
        if not path:
            return
        path[-1] += 1


def _force(fx, fy):
    return ForceField.from_exprs(parse_expression(fx), parse_expression(fy))


def _assert_same_force(field, force, where):
    """``field`` (a ForceField) is ``force(x, y)`` on the whole grid."""
    for x, y in GRID:
        (ax, ay), (bx, by) = field.at(x, y), force(x, y)
        assert abs(ax - bx) <= TOLERANCE and abs(ay - by) <= TOLERANCE, (where, x, y)


def _assert_blocks(blocks, expected):
    """The blocks are ``expected`` = [(kind, options, params), ...], no parameter snapped."""
    assert len(blocks) <= MAX_BLOCKS
    assert [block.kind for block in blocks] == [kind for kind, _, _ in expected]
    for block, (_kind, options, params) in zip(blocks, expected):
        assert dict(block.options) == options, block
        assert dict(block.params) == params, block
        assert Block.from_dict(block.to_dict()) == block


def _push(fx, fy):
    return [("push", {}, {"fx": fx, "fy": fy})] if fx or fy else []


# --- Linear answers with gentle coefficients --------------------------------------------

def test_every_parabola_answer():
    count = 0
    for offered, (a, d, e), field in every_answer("parabola"):
        count += 1
        assert offered == [(0.5, 1, 1.5, 2), (-1, -0.5, 0, 0.5, 1), (-0.2, -0.1, 0.1, 0.2)]
        assert field.coeffs == (a, 0, 0, d, e, 0)
        blocks = blocks_for_field(field)
        _assert_blocks(blocks, _push(a, d) + [
            ("ramp", {"target": "fy", "var": "x"}, {"c": 0, "k": e})])
        for text in ((field.fx, field.fy), compose(blocks)):
            _assert_same_force(_force(*text), lambda x, y: (a, d + e * x), text)
    assert count == 80


def test_every_rotation_answer():
    sizes = (-0.3, -0.2, -0.1, 0.1, 0.2, 0.3)
    count = 0
    for offered, (c, e, a, d), field in every_answer("rotation"):
        count += 1
        assert offered == [sizes, sizes[3:] if c < 0 else sizes[:3],
                           (0.5, 1, 1.5), (-1, -0.5, 0, 0.5, 1)]
        assert field.coeffs == (a, 0, c, d, e, 0)
        blocks = blocks_for_field(field)
        _assert_blocks(blocks, _push(a, d) + [
            ("swirl", {"direction": "ccw" if e > 0 else "cw"},
             {"a": 0, "b": 0, "sx": abs(c), "sy": abs(e)})])
        for text in ((field.fx, field.fy), compose(blocks)):
            _assert_same_force(_force(*text), lambda x, y: (a + c * y, d + e * x), text)
    assert count == 270

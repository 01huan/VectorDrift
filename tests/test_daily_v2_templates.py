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


def _pull(axis, c, m, k):
    return ("pull", {"axis": axis}, {"c": c, "m": m, "k": k})


def _assert_block_answer(template, field, expected, force):
    """An answer made of blocks: ``expected`` blocks, their formula and ``force(x, y)``."""
    assert (field.template, field.coeffs) == (template, ())
    assert blocks_for_field(field) == field.blocks
    _assert_blocks(field.blocks, expected)
    assert compose(field.blocks) == (field.fx, field.fy)
    if force is not None:
        _assert_same_force(_force(field.fx, field.fy), force, (field.fx, field.fy))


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


# --- Answers made of blocks --------------------------------------------------------------

def test_every_slanted_swing_answer():
    count = 0
    for offered, (fx, fy, c, m, k), field in every_answer("slanted_swing"):
        count += 1
        assert offered == [(0.5, 1), (-1, -0.5, 0, 0.5, 1), (-3, -2, -1, 0, 1, 2, 3),
                           (-1, -0.5, 0.5, 1), (0.5, 1, 1.5, 2)]
        _assert_block_answer("slanted_swing", field, _push(fx, fy) + [_pull("y", c, m, k)],
                             lambda x, y: (fx, fy + k * (c + m * x - y)))
    assert count == 1120


def test_every_slanted_side_swing_answer():
    count = 0
    for offered, (fx, fy, c, m, k), field in every_answer("slanted_side_swing"):
        count += 1
        assert offered == [(-1, -0.5, 0, 0.5, 1), (-0.5, 0.5), (-3, -2, -1, 0, 1, 2, 3),
                           (-1, -0.5, 0.5, 1), (1, 1.5, 2, 3)]
        _assert_block_answer("slanted_side_swing", field, _push(fx, fy) + [_pull("x", c, m, k)],
                             lambda x, y: (fx + k * (c + m * y - x), fy))
    assert count == 1120


def test_every_switch_turn_answer():
    count, seen = 0, set()
    for offered, picks, field in every_answer("switch_turn"):
        (target, var), fx, fy, side, c, k = picks
        count += 1
        seen.add(picks)
        assert offered == [(("fy", "y"), ("fy", "y"), ("fy", "x"), ("fx", "y")),
                           (0.5, 1), (-1, -0.5, 0.5, 1), ("above", "below"),
                           (-3, -2, -1, 0, 1, 2), (-1, -0.5, -0.25, 0.25, 0.5, 1)]

        def force(x, y):
            past = (x if var == "x" else y) - c
            added = k * ((past if side == "above" else -past) + abs(past))
            return (fx + added, fy) if target == "fx" else (fx, fy + added)

        _assert_block_answer("switch_turn", field, _push(fx, fy) + [
            ("switch", {"target": target, "var": var, "side": side}, {"c": c, "k": k})], force)
    # ("fy", "y") is offered twice on purpose: it is drawn twice as often.
    assert (count, len(seen)) == (4 * 2 * 4 * 2 * 6 * 6, 3 * 2 * 4 * 2 * 6 * 6)


def test_every_two_pulls_answer():
    """Blocks and formula of all 88200 answers; the force of every 176th (about 500)."""
    places, slopes = (-3, -2, -1, 0, 1, 2, 3), (-1, -0.5, 0, 0.5, 1)
    count = 0
    for offered, (fx, fy, cy, my, ky, cx, mx, kx), field in every_answer("two_pulls"):
        count += 1
        assert offered == [(0.5, 1), (-0.5, 0, 0.5), places, slopes, (0.5, 1, 1.5, 2),
                           places, slopes, (0.5, 1, 1.5)]

        def force(x, y):
            return fx + kx * (cx + mx * y - x), fy + ky * (cy + my * x - y)

        _assert_block_answer("two_pulls", field,
                             _push(fx, fy) + [_pull("y", cy, my, ky), _pull("x", cx, mx, kx)],
                             force if count % 176 == 0 else None)
    assert count == 88200

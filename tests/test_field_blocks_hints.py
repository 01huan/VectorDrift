"""Every Hint answer can be built from field blocks.

The Builder must be able to build each fixed level's reference answer, so a
player who is not good at algebra always has a way through. For every answer
in hints.toml this checks that BLOCK_ANSWERS has its blocks, that they give
the same force as the answer, and that their formula flies home.

Adding a fixed level: write its answers' blocks here too. If an answer uses a
form no block can write, either pick another answer or add a block.
"""

import random

import pytest

from vector_drift.data import SHIPS, default_ship_id, get_level, section_level
from vector_drift.expr_parser import parse_expression
from vector_drift.field_blocks import Block, compose
from vector_drift.hints import hint_sections, load_hints
from vector_drift.physics import Flight, ForceField, Outcome

POINTS = 50
SEED = 20261210
TOLERANCE = 1e-9


def push(fx, fy):
    return Block("push", params={"fx": fx, "fy": fy})


def pull(axis, c, m, k):
    return Block("pull", options={"axis": axis}, params={"c": c, "m": m, "k": k})


def swirl(a, b, sx=1, sy=1, direction="ccw"):
    return Block("swirl", options={"direction": direction}, params={"a": a, "b": b, "sx": sx, "sy": sy})


def ramp(target, var, c, k):
    return Block("ramp", options={"target": target, "var": var}, params={"c": c, "k": k})


def switch(target, var, side, c, k):
    return Block("switch", options={"target": target, "var": var, "side": side},
                 params={"c": c, "k": k})


# (level id, section index (0-based; one-screen levels are 0), answer index (0-based)) -> blocks.
BLOCK_ANSWERS = {
    (1, 0, 0): [push(5, 0)],
    (2, 0, 0): [swirl(-6, 0)],
    (3, 0, 0): [push(3, 0), pull("y", 0, -0.5, 2)],                     # top Shockwave
    (3, 0, 1): [push(3, 0), pull("y", 0, 0.5, 2)],                      # bottom Shockwave
    (4, 0, 0): [push(2, 0), pull("y", 0.5, -0.25, 2)],
    (4, 0, 1): [push(3, 0), pull("y", 0.5, -0.25, 3)],
    (5, 0, 0): [swirl(-6.7, 0, sx=2, sy=1)],                            # under the rocks
    (5, 0, 1): [swirl(-6.7, 0, sx=2, sy=1, direction="cw")],            # over the rocks
    (6, 0, 0): [pull("x", 0, 0, 0.25), pull("y", -6, 0, 1)],            # under the wall
    (6, 0, 1): [pull("x", 0, 0, 0.25), pull("y", 6, 0, 1)],             # over the wall
    (7, 0, 0): [swirl(6, 0)],                                           # top Shield
    (7, 0, 1): [swirl(6, 0, direction="cw")],                           # bottom Shield
    (8, 0, 0): [push(5, 0)],
    (8, 1, 0): [push(5, 0)],
    (9, 0, 0): [swirl(0, -4.5)],                                        # right side
    (9, 0, 1): [swirl(0, -4.5, direction="cw")],                        # left side
    (9, 1, 0): [pull("x", 0, 0.5, 2), push(0, 2)],
    (10, 0, 0): [push(2, 0), pull("y", 0, -0.5, 3)],
    (10, 1, 0): [swirl(-6, -2.5)],
    (11, 0, 0): [pull("x", 0, 0, 0.25), pull("y", 6, 0, 1)],
    (11, 1, 0): [pull("x", 0, 0, 0.25), pull("y", -6, 0, 1)],
    (11, 2, 0): [pull("x", 0, 0, 0.5), pull("y", 6, 0, 1)],
    (12, 0, 0): [switch("fx", "x", "below", 0, 1), switch("fy", "x", "above", 0, -10)],
    (12, 1, 0): [switch("fx", "x", "below", 3, 1), switch("fy", "x", "above", 3, -10)],
    (13, 0, 0): [switch("fx", "y", "above", 0, -4), switch("fy", "y", "below", 0, 1)],
    (13, 1, 0): [switch("fx", "y", "above", -1, 10), switch("fy", "y", "below", -1, 1)],
    (13, 2, 0): [swirl(-7, 2.5, direction="cw")],
    (14, 0, 0): [pull("x", 4, 0, 1), switch("fy", "x", "above", 10, 0.25)],
    (14, 1, 0): [ramp("fx", "y", -7, 1), push(0, 2)],
    (14, 2, 0): [switch("fx", "x", "above", -2, 1), push(0, 3)],
}

# Answers whose blocks are not written yet (a new level's hint, say). Strict:
# the checks fail again once the blocks are in BLOCK_ANSWERS, so drop the key here.
BLOCKS_PENDING = set()

# (level id, section index, answer index, answer) for every answer in hints.toml.
ANSWERS = [(level_id, k, i, answer)
           for level_id, hint in sorted(load_hints().items())
           for k, section_hint in enumerate(hint_sections(hint))
           for i, answer in enumerate(section_hint.answers)]


def _where(level_id, k, i):
    section = f" section {k + 1}" if get_level(level_id).sections else ""
    return f"level {level_id}{section} answer {i + 1}"


def _case(case):
    level_id, k, i, _answer = case
    marks = ()
    if (level_id, k, i) in BLOCKS_PENDING:
        marks = pytest.mark.xfail(reason=f"{_where(level_id, k, i)}: blocks not written yet",
                                  strict=True)
    return pytest.param(case, id=_where(level_id, k, i).replace(" ", "-"), marks=marks)


CASES = [_case(case) for case in ANSWERS]


def _blocks(level_id, k, i):
    key = (level_id, k, i)
    assert key in BLOCK_ANSWERS, (
        f"{_where(level_id, k, i)} has no blocks: add BLOCK_ANSWERS[{key}] in "
        f"tests/test_field_blocks_hints.py (or put {key} in BLOCKS_PENDING for now)")
    return BLOCK_ANSWERS[key]


def _field(fx_text, fy_text):
    return ForceField.from_exprs(parse_expression(fx_text), parse_expression(fy_text))


@pytest.mark.parametrize("case", CASES)
def test_every_hint_answer_has_its_blocks(case):
    level_id, k, i, _answer = case
    assert _blocks(level_id, k, i)


@pytest.mark.parametrize("case", CASES)
def test_the_blocks_give_the_same_force_as_the_answer(case):
    level_id, k, i, answer = case
    fx_text, fy_text = compose(_blocks(level_id, k, i))
    built, hinted = _field(fx_text, fy_text), _field(answer.fx, answer.fy)
    rng = random.Random(SEED)
    for _ in range(POINTS):
        x, y = rng.uniform(-10.0, 10.0), rng.uniform(-7.5, 7.5)
        bx, by = built.at(x, y)
        hx, hy = hinted.at(x, y)
        assert abs(bx - hx) < TOLERANCE and abs(by - hy) < TOLERANCE, (
            f"{_where(level_id, k, i)} at ({x:.3f}, {y:.3f}): blocks give F = ({fx_text}, {fy_text}) "
            f"= ({bx}, {by}), the answer F = ({answer.fx}, {answer.fy}) = ({hx}, {hy})")


@pytest.mark.parametrize("case", CASES)
def test_the_blocks_formula_flies_home(case):
    """From the section's own start, with the level's ship, like test_hints does."""
    level_id, k, i, _answer = case
    fx_text, fy_text = compose(_blocks(level_id, k, i))
    level = section_level(get_level(level_id), k)
    flight = Flight(_field(fx_text, fy_text), SHIPS[default_ship_id(level_id)], level)
    while flight.running:
        flight.step()
    assert flight.outcome is Outcome.REACHED, (
        f"{_where(level_id, k, i)}: Fx = {fx_text}, Fy = {fy_text} ends {flight.outcome.name}")


def test_no_blocks_are_kept_for_answers_that_no_longer_exist():
    answers = {(level_id, k, i) for level_id, k, i, _answer in ANSWERS}
    assert set(BLOCK_ANSWERS) <= answers, sorted(set(BLOCK_ANSWERS) - answers)
    assert BLOCKS_PENDING <= answers, sorted(BLOCKS_PENDING - answers)
    assert not BLOCKS_PENDING & set(BLOCK_ANSWERS), "a pending answer already has blocks"

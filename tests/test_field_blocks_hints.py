"""Every Hint answer can be built from field blocks.

The Builder must be able to build each fixed level's reference answer, so a
player who is not good at algebra always has a way through, and Apply on
the Blocks tab loads an answer's blocks. For every answer in hints.toml this
checks that it has its `blocks`, that they give the same force as the
answer, and that their formula flies home.

Adding a fixed level: give each of its answers a `blocks` list in
hints.toml. If an answer uses a form no block can write, either pick another
answer or add a block.
"""

import random

import pytest

from vector_drift.data import SHIPS, default_ship_id, get_level, section_level
from vector_drift.expr_parser import parse_expression
from vector_drift.field_blocks import compose
from vector_drift.hints import hint_sections, load_hints
from vector_drift.physics import Flight, ForceField, Outcome

POINTS = 50
SEED = 20261210
TOLERANCE = 1e-9

# Answers whose blocks are not written yet (a new level's hint, say). Strict:
# the checks fail again once the answer has its blocks, so drop the key here.
# Keys: (level id, section index (0-based; one-screen levels are 0), answer index (0-based)).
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


def _blocks(level_id, k, i, answer):
    key = (level_id, k, i)
    assert answer.blocks, (
        f"{_where(level_id, k, i)} has no blocks: give it a `blocks` list in hints.toml "
        f"(or put {key} in BLOCKS_PENDING in tests/test_field_blocks_hints.py for now)")
    return answer.blocks


def _field(fx_text, fy_text):
    return ForceField.from_exprs(parse_expression(fx_text), parse_expression(fy_text))


@pytest.mark.parametrize("case", CASES)
def test_every_hint_answer_has_its_blocks(case):
    level_id, k, i, answer = case
    assert _blocks(level_id, k, i, answer)


@pytest.mark.parametrize("case", CASES)
def test_the_blocks_give_the_same_force_as_the_answer(case):
    level_id, k, i, answer = case
    fx_text, fy_text = compose(_blocks(level_id, k, i, answer))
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
    level_id, k, i, answer = case
    fx_text, fy_text = compose(_blocks(level_id, k, i, answer))
    level = section_level(get_level(level_id), k)
    flight = Flight(_field(fx_text, fy_text), SHIPS[default_ship_id(level_id)], level)
    while flight.running:
        flight.step()
    assert flight.outcome is Outcome.REACHED, (
        f"{_where(level_id, k, i)}: Fx = {fx_text}, Fy = {fy_text} ends {flight.outcome.name}")


def test_pending_answers_still_exist():
    answers = {(level_id, k, i) for level_id, k, i, _answer in ANSWERS}
    assert BLOCKS_PENDING <= answers, sorted(BLOCKS_PENDING - answers)

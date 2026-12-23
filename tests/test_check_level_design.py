"""tools/check_level_design.py and the batch simulator it uses, tools/fast_flight.py."""

from dataclasses import replace

import numpy as np
import pytest

from tools import check_level_design as check
from tools import fast_flight
from vector_drift import config
from vector_drift.data import PickupSpec, get_level, section_level
from vector_drift.field_blocks import Block
from vector_drift.hints import get_hint
from vector_drift.physics import Outcome

NAMES = {fast_flight.REACHED: Outcome.REACHED, fast_flight.TIMEOUT: Outcome.TIMEOUT,
         fast_flight.OUT_OF_BOUNDS: Outcome.OUT_OF_BOUNDS, fast_flight.DIVERGED: Outcome.DIVERGED}


def push(fx, fy):
    return Block("push", {}, {"fx": fx, "fy": fy})


# --- the batch simulator ------------------------------------------------------------------
@pytest.mark.parametrize("level_id, section", [(4, 0), (5, 0), (7, 0), (10, 1), (3, 0), (9, 1), (6, 0), (14, 0)],
                         ids=["wormhole", "Extratime", "Shield", "Shield and walls", "two Shockwaves",
                              "Shockwave", "two Unbounds", "Unbound"])
def test_the_batch_simulator_flies_like_the_game(level_id, section):
    level = section_level(get_level(level_id), section)
    answers = check.random_answers(80) + [
        blocks for answer in get_hint(level_id, section).answers if answer.blocks
        for blocks in check.same_kind_answers(list(answer.blocks), 40)]
    groups = {}
    for blocks in answers:
        groups.setdefault(tuple(b.kind for b in blocks), []).append(blocks)
    bounced = 0
    for group in groups.values():
        result = fast_flight.fly_batch(level, check.to_batch(group))
        for i, blocks in enumerate(group):
            flight = check.fly(level, *check.compose(blocks))
            assert NAMES[int(result.outcome[i])] is flight.outcome, blocks
            assert result.steps[i] == round(flight.time / config.DT), blocks
            assert (result.bounces[i], result.teleports[i]) == (flight.bounces, flight.teleports), blocks
            bounced += flight.bounces > 0
    assert bounced > 10


@pytest.mark.parametrize("op", ["-", "*"])
def test_the_batch_simulator_joins_blocks_with_their_operators(op):
    level = get_level(4)                                # a wall and a wormhole
    answers = check.random_answers(120)
    pairs = [[a, Block(b.kind, b.options, b.params, op)] for a, b in
             ((x[0], y[0]) for x, y in zip(answers, answers[1:]))]
    groups = {}
    for blocks in pairs:
        groups.setdefault(tuple(b.kind for b in blocks), []).append(blocks)
    ends = set()
    for group in groups.values():
        batch = check.to_batch(group)
        result = fast_flight.fly_batch(level, batch)
        for i, blocks in enumerate(group):
            assert check.from_batch(batch, i) == blocks
            flight = check.fly(level, *check.compose(blocks))
            assert NAMES[int(result.outcome[i])] is flight.outcome, blocks
            assert result.steps[i] == round(flight.time / config.DT), blocks
            ends.add(flight.outcome)
    assert len(ends) > 1


def test_the_batch_simulator_refuses_what_it_does_not_know():
    one = check.to_batch([[push(1.0, 0.0)]])
    with pytest.raises(NotImplementedError):
        fast_flight.fly_batch(get_level(10), one)       # a whole two-section level
    divided = check.to_batch([[push(1.0, 0.0), Block("push", {}, {"fx": 2.0, "fy": 0.0}, "/")]])
    with pytest.raises(NotImplementedError):
        fast_flight.fly_batch(get_level(1), divided)    # a division may have points of infinite force
    life = replace(get_level(1), pickups=(PickupSpec(center=(0.0, 3.0), kind="mystery"),))
    with pytest.raises(NotImplementedError):
        fast_flight.fly_batch(life, one)                # a pickup kind it cannot simulate


def test_a_life_pickup_changes_nothing_in_flight():
    # A life pickup only restores a life: the flight is the same with and without it.
    from dataclasses import replace

    from vector_drift.data import PickupSpec

    one = check.to_batch([[push(1.0, 0.0)]])
    plain = get_level(1)
    with_life = replace(plain, pickups=(PickupSpec(center=(0.0, 0.0), kind="life"),))
    a = fast_flight.fly_batch(plain, one)
    b = fast_flight.fly_batch(with_life, one)
    assert (a.outcome[0], a.steps[0], a.bounces[0]) == (b.outcome[0], b.steps[0], b.bounces[0])
    assert b.taken[0, 0]                 # it was on the way and was taken ...


def test_the_batch_simulator_ends_a_flight_that_gets_too_fast_like_the_game():
    # With an Unbound a strong swirl flies farther and farther out, until one step is too long.
    level = replace(get_level(6), obstacles=(), target_center=(0.0, -7.0),
                    pickups=(PickupSpec(center=(-7.0, 0.0), kind="unbound"),))
    swirl = [Block("swirl", {"direction": "ccw"}, {"a": -8.0, "b": 0.0, "sx": 10.0, "sy": 10.0})]
    result = fast_flight.fly_batch(level, check.to_batch([swirl]))
    flight = check.fly(level, *check.compose(swirl))
    assert flight.outcome is Outcome.DIVERGED and int(result.outcome[0]) == fast_flight.DIVERGED
    assert result.steps[0] == round(flight.time / config.DT)


# --- the sets of answers ------------------------------------------------------------------
def test_the_constant_grid_is_every_half_step_from_minus_ten_to_ten():
    _kind, values = check.constant_pushes()[0]
    assert sorted(set(values["fx"])) == [x / 2 for x in range(-20, 21)]
    assert len(values["fx"]) == 41 * 41


def test_the_single_block_grid_takes_every_fourth_slider_step():
    assert check.COARSE == 4
    fx = check.slider("push", "fx", check.COARSE)
    assert fx[0] == -10.0 and np.allclose(np.diff(fx), 0.4)
    k = check.slider("pull", "k", check.COARSE)
    assert k[0] == 0.05 and np.allclose(np.diff(k), 0.2)
    kinds = {(kind, *options.values()) for kind, options, _value in check.single_block_jobs()}
    assert kinds == {("push",), ("pull", "x"), ("pull", "y"), ("swirl", "ccw"), ("swirl", "cw")}


def test_random_answers_are_the_same_every_time():
    first = check.random_answers(50)
    assert first == check.random_answers(50) != check.random_answers(50, seed=1)
    assert {len(blocks) for blocks in first} == {1, 2}


def test_answers_without_a_block_kind_are_two_other_blocks():
    answers = check.answers_without("ramp", 200)
    assert {len(blocks) for blocks in answers} == {2}
    assert {b.kind for blocks in answers for b in blocks} == {"push", "pull", "swirl", "switch"}


def test_neighbours_move_one_slider_by_one_step():
    assert sorted(b.params["fx"] + b.params["fy"] for (b,) in check.neighbours([push(1.0, 2.0)])) == \
        pytest.approx([2.9, 2.9, 3.1, 3.1])
    # A slider at its end has only one way to go.
    assert len(list(check.neighbours([push(10.0, 0.0)]))) == 3


def test_arrivals_finds_the_constant_answers_of_level_one():
    found = check.arrivals(get_level(1), check.constant_pushes())
    assert found and all(check.arrives(get_level(1), blocks) for blocks in found)


# --- the ways through the rocks -------------------------------------------------------------
def test_open_way_sees_what_closes_a_level():
    assert check.open_way(get_level(1))                             # nothing in the way
    assert not check.open_way(get_level(3))                         # the closed ring of First Blast
    shield = get_level(7)                                           # two 0.3 m slits at the map's edges
    assert check.open_way(shield)
    assert not check.open_way(replace(shield, obstacles=shield.obstacles + (
        replace(shield.obstacles[0], center=(0.0, 7.2)), replace(shield.obstacles[0], center=(0.0, -7.2)))))


@pytest.mark.parametrize("level_id, section, name", [
    (1, 0, None), (3, 0, "Shockwave"), (4, 0, "wormhole"), (5, 0, "Extratime"), (6, 0, "Unbound"),
    (7, 0, "Shield"), (14, 2, "wormhole")])
def test_the_key_element_is_named_and_taken_away(level_id, section, name):
    level = section_level(get_level(level_id), section)
    key = check.without_key_element(level)
    if name is None:
        assert key is None
        return
    assert key[0] == name
    gone = len(level.holes) + len(level.pickups) - len(key[1].holes) - len(key[1].pickups)
    assert gone == (1 if name in ("wormhole", "Extratime") else len(level.pickups))


def test_every_key_element_of_a_screen_is_taken_away_on_its_own(capsys):
    level = section_level(get_level(14), 1)             # Boomerang, section 2: a Shockwave, then a Shield
    keys = check.without_key_elements(level)
    assert [name for name, _bare in keys] == ["Shield", "Shockwave"]
    assert [[p.kind for p in bare.pickups] for _name, bare in keys] == [["shockwave"], ["shield"]]
    assert check.without_key_element(level) == keys[0]
    assert check.without_key_elements(get_level(1)) == []
    check.check_screen(level, get_hint(14, 1).answers[:1], every=200, count=20, near=20)
    out = capsys.readouterr().out
    assert "  3. without the Shield: " in out and "  3. without the Shockwave: " in out


# --- the script ---------------------------------------------------------------------------
def test_a_level_without_reference_answers_skips_the_answer_criteria(capsys):
    # A generated level has no Hint answer: 1, 5 and 7 cannot run.
    check.check_screen(get_level(4), None, every=200, count=5, near=5)
    out = capsys.readouterr().out
    assert [line[2] for line in out.splitlines() if line[2:3].isdigit()] == list("2346")


def test_a_generated_level_is_measured_without_a_hint(capsys):
    from vector_drift.hints import get_hint
    from vector_drift.level_presets import RANDOM_LEVEL_ID

    assert get_hint(RANDOM_LEVEL_ID) is None       # random levels use the AI Solver
    check.check_level(RANDOM_LEVEL_ID, seed=3, every=400, count=2, near=2, jobs=1)
    out = capsys.readouterr().out
    assert "Random Drift: Easy" in out
    numbers = {line[2] for line in out.splitlines() if line[2:3].isdigit()}
    assert {"2", "4", "6"} <= numbers
    assert not {"1", "5", "7"} & numbers           # no reference answer to check


def test_the_quick_report_names_all_seven_criteria(capsys):
    # Section 2 of Shortcut is an old level that was not made for these criteria:
    # only the report's shape is checked, not its verdicts.
    check.check_screen(section_level(get_level(10), 1), get_hint(10, 1).answers[:1],
                       every=80, count=20, near=20)
    out = capsys.readouterr().out
    assert [line[2] for line in out.splitlines() if line[2:3].isdigit()] == list("1234567")
    assert "without the Shield" in out


def test_a_screen_without_a_key_element_can_be_flown_without_a_block_kind(capsys):
    def report(**options):
        check.check_screen(get_level(15), get_hint(15).answers, every=80, count=20, near=20, **options)
        return capsys.readouterr().out
    assert "  3. " not in report()                              # First Pull has no key element
    assert "  3. two blocks without a Pull: " in report(without="pull")


def test_the_script_wants_a_level():
    with pytest.raises(SystemExit):
        check.main([])


def test_the_quick_check_of_a_level_that_meets_every_criterion(capsys):
    assert check.main(["--level", "18", "--quick"]) == 0        # Winding Road, both sections
    out = capsys.readouterr().out
    assert "section 1" in out and "section 2" in out
    assert "NOT MET" not in out and out.count(": ok") >= 14


def test_lucky_bounces_can_be_allowed_for_a_single_block(monkeypatch, capsys):
    # One of the swirls that arrive at Borrowed Time by bouncing off its rocks.
    level = get_level(16)
    lucky = [Block("swirl", {"direction": "cw"}, {"a": -7.6, "b": -10.0, "sx": 4.45, "sy": 9.85})]
    bounces = check.fly(level, *check.compose(lucky)).bounces
    monkeypatch.setattr(check, "LUCKY_BOUNCES", bounces + 1)
    monkeypatch.setattr(check, "single_blocks", lambda *args: (7, [lucky]))

    def report(**options):
        check.check_screen(level, get_hint(16).answers, count=20, near=20, **options)
        return next(line for line in capsys.readouterr().out.splitlines() if line.startswith("  4. "))
    assert report() == "  4. single blocks that arrive: 1 of 7: NOT MET"
    assert report(lucky=1).endswith("NOT MET")                  # too few bounces to be luck
    monkeypatch.setattr(check, "LUCKY_BOUNCES", bounces)
    assert report(lucky=1).endswith(": ok")
    assert report(lucky=0).endswith("NOT MET")                  # more of them than allowed


def test_a_screen_against_the_clock_can_be_flown_without_its_extratime(capsys):
    def report(level_id, **options):
        check.check_screen(get_level(level_id), get_hint(level_id).answers, every=80, count=20, near=20, **options)
        return [line for line in capsys.readouterr().out.splitlines() if line.startswith("  3. ")]
    assert len(report(16)) == 1                                 # Borrowed Time, as before
    assert [line.split(": ")[1].split(" of ")[0] for line in report(16, timed=True)] == ["0", "0", "0"]
    assert len(report(7, timed=True)) == 1                      # First Shield has no Extratime

"""Field blocks: the five blocks of field_blocks.toml, Block instances and their formulas."""

import copy
import json
import random
import re
import subprocess
import sys
import tomllib
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from vector_drift import field_blocks as fb
from vector_drift.expr_parser import diagnose_expression, parse_expression
from vector_drift.field_blocks import (Block, BlockError, FieldBlockFormatError, FunctionRef,
                                       describe, load_blocks, parse_blocks)
from vector_drift.physics_core import ForceField

ROOT = Path(__file__).resolve().parent.parent


def _data():
    with open(fb.BLOCKS_PATH, "rb") as f:
        return tomllib.load(f)


def _param(spec, name):
    return next(p for p in spec.params if p.name == name)


def _option(spec, name):
    return next(o for o in spec.options if o.name == name)


# --- 1. the five blocks in TOML -------------------------------------------------------------

def test_the_module_never_imports_pygame():
    code = ("import sys; import vector_drift.field_blocks as fb; fb.blocks(); "
            "sys.exit(1 if 'pygame' in sys.modules else 0)")
    # stdin is not inherited: under pytest capture its handle is invalid on Windows.
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                            text=True, stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr or "field_blocks imported pygame"


def test_there_are_exactly_the_five_blocks_in_order():
    assert tuple(fb.blocks()) == ("push", "pull", "swirl", "ramp", "switch")
    assert fb.BLOCK_IDS == ("push", "pull", "swirl", "ramp", "switch")


@pytest.mark.parametrize("block_id, name, summary", [
    ("push", "Push", "The same force everywhere."),
    ("pull", "Pull", "Pulls the ship toward a line, harder the farther away it is."),
    ("swirl", "Swirl", "Turns the ship around a center point."),
    ("ramp", "Ramp", "A force that grows steadily along x or y."),
    ("switch", "Switch", "A ramp that only works on one side of a line."),
])
def test_names_and_summaries(block_id, name, summary):
    spec = fb.block_spec(block_id)
    assert (spec.id, spec.name, spec.summary) == (block_id, name, summary)


@pytest.mark.parametrize("block_id, params", [
    ("push", ("fx", "fy")),
    ("pull", ("c", "m", "k")),
    ("swirl", ("a", "b", "sx", "sy")),
    ("ramp", ("c", "k")),
    ("switch", ("c", "k")),
])
def test_each_block_has_the_params_of_its_template(block_id, params):
    assert tuple(p.name for p in fb.block_spec(block_id).params) == params
    assert all(p.label.strip() for p in fb.block_spec(block_id).params)


# (block, param): (min, max, step, default)
RANGES = {
    ("push", "fx"): (-10, 10, 0.1, 3), ("push", "fy"): (-10, 10, 0.1, 0),
    ("pull", "c"): (-10, 10, 0.1, 0), ("pull", "m"): (-5, 5, 0.05, 0), ("pull", "k"): (0.05, 10, 0.05, 1),
    ("swirl", "a"): (-10, 10, 0.1, 0), ("swirl", "b"): (-10, 10, 0.1, 0),
    ("swirl", "sx"): (0.05, 10, 0.05, 1), ("swirl", "sy"): (0.05, 10, 0.05, 1),
    ("ramp", "c"): (-10, 10, 0.1, 0), ("ramp", "k"): (-10, 10, 0.05, 1),
    ("switch", "c"): (-10, 10, 0.1, 0), ("switch", "k"): (-10, 10, 0.05, 1),
}


@pytest.mark.parametrize("key", sorted(RANGES), ids=lambda k: f"{k[0]}-{k[1]}")
def test_param_ranges_steps_and_defaults(key):
    p = _param(fb.block_spec(key[0]), key[1])
    assert (p.min, p.max, p.step, p.default) == pytest.approx(RANGES[key])


@pytest.mark.parametrize("block_id, option, values, default", [
    ("pull", "axis", ("x", "y"), "y"),
    ("swirl", "direction", ("ccw", "cw"), "ccw"),
    ("ramp", "target", ("fx", "fy"), "fx"),
    ("ramp", "var", ("x", "y"), "x"),
    ("switch", "target", ("fx", "fy"), "fx"),
    ("switch", "var", ("x", "y"), "x"),
    ("switch", "side", ("above", "below"), "above"),
])
def test_options_their_values_and_defaults(block_id, option, values, default):
    o = _option(fb.block_spec(block_id), option)
    assert tuple(v for v, _label in o.values) == values
    assert o.default == default
    assert o.label.strip() and all(label.strip() for _v, label in o.values)


def test_push_has_no_options():
    assert fb.block_spec("push").options == ()


# --- validation ----------------------------------------------------------------------------

def _broken(edit):
    data = copy.deepcopy(_data())
    edit(data)
    return data


@pytest.mark.parametrize("edit, message", [
    (lambda d: d["block"].pop("ramp"), "block 'ramp' is missing"),
    (lambda d: d["block"].__setitem__("magnet", copy.deepcopy(d["block"]["push"])),
     "unknown block 'magnet'"),
    (lambda d: d["block"]["swirl"].pop("summary"), "block swirl: 'summary'"),
    (lambda d: d["block"]["pull"]["param"].pop("m"), "block pull param m: missing"),
    (lambda d: d["block"]["pull"]["param"].__setitem__("q", dict(d["block"]["pull"]["param"]["k"])),
     "block pull param q: not a parameter of this block"),
    (lambda d: d["block"]["push"]["param"]["fx"].__setitem__("min", 10), "block push param fx: 'min'"),
    (lambda d: d["block"]["ramp"]["param"]["k"].__setitem__("step", 0), "block ramp param k: 'step'"),
    (lambda d: d["block"]["switch"]["param"]["c"].__setitem__("default", 11),
     "block switch param c: 'default'"),
    (lambda d: d["block"]["pull"]["param"]["m"].__setitem__("default", 0.03),
     "block pull param m: 'default'"),
    (lambda d: d["block"]["swirl"]["param"]["a"].pop("label"), "block swirl param a: 'label'"),
    (lambda d: d["block"]["pull"]["option"].pop("axis"), "block pull option axis: missing"),
    (lambda d: d["block"]["swirl"]["option"]["direction"]["values"].pop("cw"),
     "block swirl option direction: 'values'"),
    (lambda d: d["block"]["switch"]["option"]["side"].__setitem__("default", "left"),
     "block switch option side: 'default'"),
    (lambda d: d["block"]["push"].__setitem__("option", {"axis": {"label": "Axis"}}),
     "block push option axis: not an option of this block"),
])
def test_bad_block_data_names_the_block_and_the_field(edit, message):
    with pytest.raises(FieldBlockFormatError, match=message.replace("(", r"\(").replace(")", r"\)")):
        parse_blocks(_broken(edit))


def test_a_bad_toml_file_is_rejected(tmp_path):
    path = tmp_path / "field_blocks.toml"
    path.write_text("[block.push\n", encoding="utf-8")
    with pytest.raises(FieldBlockFormatError, match="field_blocks.toml"):
        load_blocks(path)


def test_the_shipped_file_loads():
    assert set(load_blocks()) == set(fb.BLOCK_IDS)


# --- 2. Block instances ------------------------------------------------------------------------

def test_a_new_block_takes_every_default():
    swirl = Block("swirl")
    assert swirl.kind == "swirl"
    assert dict(swirl.options) == {"direction": "ccw"}
    assert dict(swirl.params) == {"a": 0.0, "b": 0.0, "sx": 1.0, "sy": 1.0}
    assert dict(Block("push").params) == {"fx": 3.0, "fy": 0.0}
    assert dict(Block("switch").options) == {"target": "fx", "var": "x", "side": "above"}


def test_given_values_replace_the_defaults():
    pull = Block("pull", options={"axis": "x"}, params={"c": 4, "k": 2})
    assert dict(pull.options) == {"axis": "x"}
    assert dict(pull.params) == {"c": 4.0, "m": 0.0, "k": 2.0}


@pytest.mark.parametrize("kind, name, given, kept", [
    ("push", "fx", 25, 10.0),           # above the range
    ("push", "fy", -12.5, -10.0),       # below it
    ("pull", "k", 0.0, 0.05),           # Pull only pulls: never 0 or less
    ("pull", "k", -3, 0.05),
    ("swirl", "sx", 100, 10.0),
    ("ramp", "k", -11, -10.0),          # Ramp may push away
])
def test_params_are_clamped_to_their_range(kind, name, given, kept):
    assert Block(kind, params={name: given}).params[name] == kept


@pytest.mark.parametrize("kind, name, given, kept", [
    ("push", "fx", 2.34, 2.3),
    ("push", "fx", 2.36, 2.4),
    ("pull", "m", 0.26, 0.25),
    ("pull", "m", 0.03, 0.05),
    ("swirl", "a", -6.71, -6.7),
    ("switch", "k", 0.24, 0.25),
    ("pull", "k", 1.234, 1.25),
])
def test_params_are_snapped_to_the_step_grid(kind, name, given, kept):
    assert Block(kind, params={name: given}).params[name] == kept


def test_snapped_values_have_no_float_noise_and_no_negative_zero():
    assert Block("push", params={"fx": 0.7}).params["fx"] == 0.7
    assert repr(Block("push", params={"fx": 0.3}).params["fx"]) == "0.3"
    value = Block("push", params={"fy": -0.04}).params["fy"]
    assert value == 0.0 and str(value) == "0.0"


@pytest.mark.parametrize("kwargs, message", [
    (dict(kind="magnet"), "unknown block kind 'magnet'"),
    (dict(kind="pull", options={"axis": "z"}), "pull option axis: 'z' is not one of"),
    (dict(kind="swirl", options={"spin": "cw"}), "swirl has no option 'spin'"),
    (dict(kind="push", options={"axis": "x"}), "push has no option 'axis'"),
    (dict(kind="ramp", params={"m": 1}), "ramp has no param 'm'"),
    (dict(kind="ramp", params={"k": "2"}), "ramp param k: must be a number"),
    (dict(kind="ramp", params={"k": True}), "ramp param k: must be a number"),
    (dict(kind="ramp", params={"k": float("nan")}), "ramp param k: must be a finite number"),
])
def test_bad_kinds_options_and_params_are_rejected(kwargs, message):
    with pytest.raises(BlockError, match=message):
        Block(**kwargs)


def test_an_unparsable_saved_formula_is_rejected_at_load():
    from vector_drift.field_blocks import FunctionRef, compose

    with pytest.raises(BlockError, match="not a valid formula"):
        FunctionRef.from_dict({"function": {"name": "f", "fx": "x +", "fy": "0"}})
    # The function's own parameter letters are valid symbols.
    ref = FunctionRef.from_dict({"function": {"name": "f", "fx": "a*x + b", "fy": "0"}})
    assert dict(ref.params) == {"a": 1.0, "b": 1.0}
    # The direct constructor is unchanged: only saved data is validated.
    assert compose([FunctionRef("f", "x +", "0")]) == ("x +", "0")


def test_an_overlong_saved_formula_is_rejected_before_it_is_read():
    from vector_drift.config import MAX_EXPR_TEXT_LEN

    huge = {"function": {"name": "huge", "fx": "a" * (MAX_EXPR_TEXT_LEN + 1), "fy": "0"}}
    with pytest.raises(BlockError, match="longer than"):
        fb.FunctionRef.from_dict(huge)      # before: find_params/substitute took seconds


def test_mixed_type_unknown_keys_are_a_block_error_not_a_type_error():
    with pytest.raises(BlockError, match="unknown keys"):
        Block.from_dict({"kind": "push", 1: 2, "a": 3})
    with pytest.raises(BlockError, match="unknown keys"):
        fb.FunctionRef.from_dict({1: 2, "a": 3})
    with pytest.raises(BlockError, match="unknown keys"):
        fb.FunctionRef.from_dict({"function": {"name": "f", "fx": "x", "fy": "0", 1: 2, "a": 3}})


def test_a_huge_integer_param_is_a_block_error_not_an_overflow():
    huge = 10 ** 1000                       # JSON can carry this; float() cannot
    with pytest.raises(BlockError, match="push param fx: must be a finite number"):
        Block("push", params={"fx": huge})
    with pytest.raises(BlockError, match="push param fx: must be a finite number"):
        Block.from_dict({"kind": "push", "params": {"fx": huge}})


def test_a_block_cannot_be_changed():
    block = Block("push")
    with pytest.raises(FrozenInstanceError):
        block.kind = "pull"
    with pytest.raises(TypeError):
        block.params["fx"] = 1.0
    with pytest.raises(TypeError):
        Block("pull").options["axis"] = "x"


def test_blocks_with_the_same_values_are_equal():
    assert Block("pull", params={"k": 2}) == Block("pull", params={"k": 2.0}, options={"axis": "y"})
    assert Block("pull", params={"k": 2}) != Block("pull", params={"k": 3})
    assert len({Block("swirl"), Block("swirl", params={"sx": 1})}) == 1      # usable in sets


# --- combining operators ----------------------------------------------------------------------

def test_the_operator_defaults_to_add_and_is_validated():
    assert Block("push").op == "+"
    assert Block("push", op="*").op == "*"
    assert FunctionRef("f", "x", "y").op == "+"
    assert FunctionRef("f", "x", "y", op="/").op == "/"
    for bad in ("^", "%", "", None, 3):
        with pytest.raises(BlockError, match="unknown operator"):
            Block("push", op=bad)
        with pytest.raises(BlockError, match="unknown operator"):
            FunctionRef("f", "x", "y", op=bad)


def test_the_operator_is_part_of_equality_and_hashing():
    assert Block("push", op="*") != Block("push")
    assert Block("push", op="*") == Block("push", op="*")
    assert FunctionRef("f", "x", "y", op="*") != FunctionRef("f", "x", "y")
    assert len({Block("push"), Block("push", op="*")}) == 2


def test_an_operator_survives_a_round_trip_but_a_default_is_not_written():
    block = Block("push", params={"fx": 2}, op="*")
    assert block.to_dict()["op"] == "*"
    assert Block.from_dict(block.to_dict()) == block
    assert "op" not in Block("push").to_dict()
    assert Block.from_dict({"kind": "push"}).op == "+"
    ref = FunctionRef("f", "x", "y", op="/")
    assert ref.to_dict()["function"]["op"] == "/"
    assert FunctionRef.from_dict(ref.to_dict()) == ref
    assert "op" not in FunctionRef("f", "x", "y").to_dict()["function"]


# --- 2b. operator groups (the brackets of a field) -----------------------------------------------

def test_a_group_combines_its_two_slots():
    group = fb.Group(combine="*", left=Block("push", params={"fx": 2}),
                     right=Block("push", params={"fx": 3}))
    assert fb.compose([group]) == ("2 * 3", "0")
    assert fb.compose([group, Block("push", params={"fx": 1})]) == ("2 * 3 + 1", "0")


def test_a_group_is_bracketed_inside_another():
    inner = fb.Group(combine="+", left=Block("push", params={"fx": 1}),
                     right=Block("push", params={"fx": 2}))
    outer = fb.Group(combine="*", left=inner, right=Block("push", params={"fx": 3}))
    assert fb.compose([outer]) == ("(1 + 2) * 3", "0")


def test_a_group_with_an_empty_slot_is_the_other_side():
    assert fb.compose([fb.Group(combine="*", left=Block("push", params={"fx": 2}))]) == ("2", "0")
    assert fb.compose([fb.Group(combine="/", right=Block("push", params={"fx": 2}))]) == ("2", "0")
    assert fb.compose([fb.Group()]) == ("0", "0")


def test_a_group_round_trips_and_bad_slots_are_left_empty():
    group = fb.Group(combine="/", left=Block("push"),
                     right=fb.Group(combine="*", left=Block("swirl")))
    assert fb.entry_from_dict(group.to_dict()) == group
    assert fb.Group.from_dict({"group": {"left": {"kind": "nope"}, "right": 3}}) == fb.Group()
    ref = fb.FunctionRef("f", "x", "0", entries=[group.to_dict()])
    assert fb.FunctionRef.from_dict(ref.to_dict()).entries == (group,)


def test_the_depth_cap_counts_empty_groups_too():
    entry = fb.Group()
    for _ in range(fb.MAX_GROUP_DEPTH - 1):
        entry = fb.Group(left=entry)
    assert fb.entry_from_dict(entry.to_dict()) == entry
    with pytest.raises(BlockError, match="nest"):
        fb.Group(left=entry)


def test_a_group_at_the_depth_cap_round_trips():
    entry = Block("push")
    for _ in range(fb.MAX_GROUP_DEPTH):
        entry = fb.Group(left=entry)
    assert fb.entry_from_dict(entry.to_dict()) == entry
    nested = fb.FunctionRef("f", "3", "0", entries=[entry.to_dict()])
    assert fb.FunctionRef.from_dict(nested.to_dict()).entries == (entry,)


def test_a_function_at_the_group_depth_cap_keeps_its_own_groups():
    function = fb.FunctionRef("f", "3", "0", entries=[fb.Group(left=Block("push"))])
    entry = function
    for _ in range(fb.MAX_GROUP_DEPTH - 1):
        entry = fb.Group(left=entry)
    outer = fb.Group(left=entry)         # the function sits at the cap
    assert fb.entry_from_dict(outer.to_dict()) == outer


def test_a_group_validates_its_operator_sides_and_depth():
    with pytest.raises(BlockError, match="unknown operator"):
        fb.Group(combine="^")
    with pytest.raises(BlockError, match="unknown operator"):
        fb.Group(op="%")
    with pytest.raises(BlockError, match="holds blocks"):
        fb.Group(left="push")
    entry = Block("push")
    for _ in range(fb.MAX_GROUP_DEPTH):
        entry = fb.Group(left=entry)
    with pytest.raises(BlockError, match="nest"):
        fb.Group(left=entry)


def test_describe_entry_names_a_groups_parts():
    group = fb.Group(combine="*", left=Block("push"), right=Block("swirl"))
    assert fb.describe_entry(group) == "(Push * Swirl)"
    # An empty slot leaves the other side as it is, as compose does.
    assert fb.describe_entry(fb.Group(combine="-", right=Block("push"))) == "Push"
    assert fb.describe_entry(fb.Group(combine="/", left=Block("swirl"))) == "Swirl"
    assert fb.describe_entry(fb.Group()) == "…"


# --- 3. saving and restoring blocks ---------------------------------------------------------------

def test_to_dict_is_plain_json_data():
    data = Block("switch", options={"side": "below"}, params={"c": 3, "k": -10}).to_dict()
    assert data == {"kind": "switch",
                    "options": {"target": "fx", "var": "x", "side": "below"},
                    "params": {"c": 3.0, "k": -10.0}}
    assert json.loads(json.dumps(data)) == data
    assert type(data["options"]) is dict and type(data["params"]) is dict


@pytest.mark.parametrize("block", [
    Block("push", params={"fx": -2.5, "fy": 7}),
    Block("pull", options={"axis": "x"}, params={"c": 4, "m": 0.5, "k": 0.25}),
    Block("swirl", options={"direction": "cw"}, params={"a": -6.7, "b": 2.5, "sx": 2, "sy": 0.5}),
    Block("ramp", options={"target": "fy", "var": "y"}, params={"c": -7, "k": -0.5}),
    Block("switch", options={"target": "fy", "var": "y", "side": "below"}, params={"c": -1, "k": 10}),
], ids=lambda b: b.kind)
def test_a_block_survives_a_round_trip(block):
    assert Block.from_dict(block.to_dict()) == block
    assert Block.from_dict(json.loads(json.dumps(block.to_dict()))) == block


def test_from_dict_fills_missing_params_and_options_with_defaults():
    assert Block.from_dict({"kind": "pull", "params": {"k": 2}}) == Block("pull", params={"k": 2})
    assert Block.from_dict({"kind": "swirl"}) == Block("swirl")


def test_from_dict_clamps_and_snaps_like_a_new_block():
    assert Block.from_dict({"kind": "push", "params": {"fx": 99, "fy": 1.234}}).params == \
        {"fx": 10.0, "fy": 1.2}


@pytest.mark.parametrize("data, message", [
    ({"kind": "magnet"}, "unknown block kind 'magnet'"),
    ({"kind": "swirl", "options": {"direction": "up"}}, "swirl option direction: 'up' is not one of"),
    ({"kind": "swirl", "options": {"spin": "cw"}}, "swirl has no option 'spin'"),
    ({"params": {}}, "a saved block needs a 'kind'"),
    ({"kind": "push", "options": ["x"]}, "push: 'options' must be a table"),
    ({"kind": "push", "params": 3}, "push: 'params' must be a table"),
    ({"kind": "push", "colour": "red"}, "push: unknown keys"),
    ("push", "a saved block must be a table"),
])
def test_from_dict_rejects_unknown_kinds_options_and_bad_shapes(data, message):
    with pytest.raises(BlockError, match=message):
        Block.from_dict(data)


# --- 4. one-line descriptions ------------------------------------------------------------------

@pytest.mark.parametrize("block, text", [
    # the spec's examples
    (Block("swirl", params={"a": -6}), "Swirl around (-6, 0), counterclockwise"),
    (Block("pull", params={"c": 0.5, "m": -0.25}), "Pull toward y = 0.5 - 0.25x"),
    (Block("switch", params={"c": 3}), "Switch: only where x > 3, on Fx"),
    # push always gives both components
    (Block("push", params={"fx": 5, "fy": 0}), "Push: Fx = 5, Fy = 0"),
    (Block("push", params={"fx": -2.5, "fy": 0.7}), "Push: Fx = -2.5, Fy = 0.7"),
    # pull: the line, then the strength when it is not 1
    (Block("pull", params={"c": 6}), "Pull toward y = 6"),
    (Block("pull", params={"c": 0, "m": 0.5, "k": 2}), "Pull toward y = 0.5x, strength 2"),
    (Block("pull", options={"axis": "x"}, params={"c": 4}), "Pull toward x = 4"),
    (Block("pull", options={"axis": "x"}, params={"m": -1, "k": 0.25}),
     "Pull toward x = -y, strength 0.25"),
    (Block("pull"), "Pull toward y = 0"),
    # swirl: centre, direction, strengths when not both 1
    (Block("swirl", options={"direction": "cw"}, params={"a": 6, "b": -2.5}),
     "Swirl around (6, -2.5), clockwise"),
    (Block("swirl", params={"a": -6.7, "sx": 2}),
     "Swirl around (-6.7, 0), counterclockwise, strength sx 2, sy 1"),
    # ramp: where it is zero, always the component it acts on, then the strength when not 1
    (Block("ramp"), "Ramp: grows along x, zero at x = 0, on Fx"),
    (Block("ramp", options={"var": "y"}, params={"c": -7}), "Ramp: grows along y, zero at y = -7, on Fx"),
    (Block("ramp", options={"target": "fy"}, params={"c": 3, "k": -0.5}),
     "Ramp: grows along x, zero at x = 3, on Fy, strength -0.5"),
    # switch: the side, always the component it acts on, then the strength when not 1
    (Block("switch", options={"side": "below", "var": "y"}, params={"c": -1}),
     "Switch: only where y < -1, on Fx"),
    (Block("switch", options={"target": "fy"}, params={"c": 10, "k": 0.25}),
     "Switch: only where x > 10, on Fy, strength 0.25"),
    (Block("switch", options={"target": "fy"}, params={"k": -10}),
     "Switch: only where x > 0, on Fy, strength -10"),
])
def test_describe_reads_as_one_line_of_english(block, text):
    assert describe(block) == text
    assert "\n" not in text


@pytest.mark.parametrize("kind", ["ramp", "switch"])
@pytest.mark.parametrize("target, name", [("fx", "Fx"), ("fy", "Fy")])
def test_describe_always_names_the_component_of_ramp_and_switch(kind, target, name):
    # Two Switch blocks of one field (level 12) must read apart in the Builder's list.
    assert f"on {name}" in describe(Block(kind, options={"target": target}))


@pytest.mark.parametrize("direction, turn", [("ccw", "counterclockwise"), ("cw", "clockwise")])
def test_describe_always_names_the_direction_of_swirl(direction, turn):
    assert describe(Block("swirl", options={"direction": direction})).endswith(f", {turn}")


# --- 5. each block's own Fx and Fy terms ---------------------------------------------------------

def swirl(a=0, b=0, sx=1, sy=1, direction="ccw"):
    return Block("swirl", options={"direction": direction}, params={"a": a, "b": b, "sx": sx, "sy": sy})


def push(fx, fy):
    return Block("push", params={"fx": fx, "fy": fy})


def pull(axis, c, m, k):
    return Block("pull", options={"axis": axis}, params={"c": c, "m": m, "k": k})


def ramp(target, var, c, k):
    return Block("ramp", options={"target": target, "var": var}, params={"c": c, "k": k})


def switch(target, var, side, c, k):
    return Block("switch", options={"target": target, "var": var, "side": side},
                 params={"c": c, "k": k})


# --- 4b. labels that depend on another option -----------------------------------------------------

def test_the_pull_slope_label_says_inverse_when_the_pull_is_sideways():
    # y = mx + c makes m the slope; x = my + c makes it the slope's reciprocal.
    assert fb.param_label(pull("y", 0, 0.5, 1), "m") == "Line slope (m)"
    assert fb.param_label(pull("x", 0, 0.5, 1), "m") == fb.INVERSE_SLOPE_LABEL
    # The other parameters keep their one label.
    assert fb.param_label(pull("x", 0, 0.5, 1), "c") == _param(fb.block_spec("pull"), "c").label
    assert fb.param_label(pull("y", 0, 0.5, 1), "k") == _param(fb.block_spec("pull"), "k").label


def test_the_switch_side_labels_turn_with_the_switched_variable():
    def labels(var):
        block = switch("fx", var, "above", 0, 1)
        return [fb.option_value_label(block, "side", side) for side in ("above", "below")]

    assert labels("y") == ["Above the line (greater than c)", "Below the line (less than c)"]
    assert labels("x") == [fb.SIDE_LABELS_ON_X["above"], fb.SIDE_LABELS_ON_X["below"]]
    assert labels("x") == ["Right of the line (greater than c)", "Left of the line (less than c)"]
    # Options without such a dependence keep the TOML's labels.
    axis_values = dict(next(o for o in fb.block_spec("pull").options if o.name == "axis").values)
    assert fb.option_value_label(pull("x", 0, 0, 1), "axis", "x") == axis_values["x"]


def test_an_unknown_param_or_option_value_is_a_key_error():
    with pytest.raises(KeyError):
        fb.param_label(pull("x", 0, 0, 1), "q")
    with pytest.raises(KeyError):
        fb.option_value_label(switch("fx", "x", "above", 0, 1), "spin", "above")
    with pytest.raises(KeyError):
        fb.option_value_label(switch("fx", "x", "above", 0, 1), "side", "left")


@pytest.mark.parametrize("value, text", [
    (0.5, "0.5"), (0.50, "0.5"), (6.70, "6.7"), (2.00, "2"), (2, "2"), (-3, "-3"), (0.25, "0.25"),
    (-0.0, "0"), (0.0, "0"), (-0.001, "0"), (1.005, "1"), (10, "10"), (-6.7, "-6.7"), (0.125, "0.12"),
])
def test_rule_1_numbers_have_at_most_two_decimals_and_no_minus_zero(value, text):
    assert fb.fmt_number(value) == text


@pytest.mark.parametrize("block, fx, fy", [
    # rule 2: coefficient 1 left out, -1 only a minus
    (swirl(), "-y", "x"),
    (swirl(direction="cw"), "y", "-x"),
    (ramp("fx", "x", 0, 1), "x", None),
    (ramp("fy", "y", 0, -1), None, "-y"),
    # rule 3: shifts are variable first, constant second
    (swirl(a=-6), "-y", "x + 6"),
    (swirl(a=3), "-y", "x - 3"),
    (ramp("fx", "y", -7, 1), "y + 7", None),
    # rule 4: pull is constant, other variable, its own variable
    (pull("y", 0.5, -0.25, 1), None, "0.5 - 0.25x - y"),
    (pull("y", 6, 0, 1), None, "6 - y"),
    (pull("x", 4, 0, 1), "4 - x", None),
    (pull("x", 0, 0.5, 1), "0.5y - x", None),
    # rule 5: a coefficient goes into a one-term expression, else in front of brackets
    (pull("x", 0, 0, 0.25), "-0.25x", None),
    (swirl(a=-6.7, direction="cw"), "y", "-(x + 6.7)"),
    (pull("y", 0, -0.5, 2), None, "2(-0.5x - y)"),
    (ramp("fy", "x", 3, -0.5), None, "-0.5(x - 3)"),
    (swirl(sx=2), "-2y", "x"),
    # push: a zero component writes no term
    (push(5, 0), "5", None),
    (push(0, -1.5), None, "-1.5"),
    (push(0, 0), None, None),
    # a zero strength writes no term
    (ramp("fx", "x", 2, 0), None, None),
    (switch("fy", "y", "above", 1, 0), None, None),
    # switch
    (switch("fx", "x", "below", 0, 1), "-x + abs(x)", None),
    (switch("fy", "x", "above", 0, -10), None, "-10(x + abs(x))"),
    (switch("fx", "x", "above", -2, 1), "(x + 2) + abs(x + 2)", None),
    (switch("fx", "y", "below", -1, -1), "-(-(y + 1) + abs(y + 1))", None),
])
def test_each_block_writes_its_own_terms(block, fx, fy):
    assert fb.block_terms(block) == (fx, fy)


# The standard answer table: rows with a single block (sx = sy = 1 unless given).
SINGLE_BLOCK_GOLDEN = [
    ("1", [push(5, 0)], "5", "0"),
    ("2", [swirl(a=-6, b=0)], "-y", "x + 6"),
    ("5 down", [swirl(a=-6.7, b=0, sx=2, sy=1)], "-2y", "x + 6.7"),
    ("5 up", [swirl(a=-6.7, b=0, sx=2, sy=1, direction="cw")], "2y", "-(x + 6.7)"),
    ("7 up", [swirl(a=6, b=0)], "-y", "x - 6"),
    ("7 down", [swirl(a=6, b=0, direction="cw")], "y", "-(x - 6)"),
    ("9 (1)", [swirl(a=0, b=-4.5)], "-(y + 4.5)", "x"),
    ("9 (1) left", [swirl(a=0, b=-4.5, direction="cw")], "y + 4.5", "-x"),
    ("10 (2)", [swirl(a=-6, b=-2.5)], "-(y + 2.5)", "x + 6"),
    ("13 (3)", [swirl(a=-7, b=2.5, direction="cw")], "y - 2.5", "-(x + 7)"),
]


@pytest.mark.parametrize("name, blocks, fx, fy", SINGLE_BLOCK_GOLDEN, ids=[r[0] for r in SINGLE_BLOCK_GOLDEN])
def test_single_block_golden_answers(name, blocks, fx, fy):
    (block,) = blocks
    got_fx, got_fy = fb.block_terms(block)
    assert (got_fx or "0", got_fy or "0") == (fx, fy)


# --- 6. joining several blocks into one formula ----------------------------------------------------

def _force(fx_text, fy_text):
    return ForceField.from_exprs(parse_expression(fx_text), parse_expression(fy_text))


# The standard answer table: rows with several blocks, then the three mixed examples.
MULTI_BLOCK_GOLDEN = [
    ("3 top", [push(3, 0), pull("y", 0, -0.5, 2)], "3", "2(-0.5x - y)"),
    ("3 bottom", [push(3, 0), pull("y", 0, 0.5, 2)], "3", "2(0.5x - y)"),
    ("4 first", [push(2, 0), pull("y", 0.5, -0.25, 2)], "2", "2(0.5 - 0.25x - y)"),
    ("4 second", [push(3, 0), pull("y", 0.5, -0.25, 3)], "3", "3(0.5 - 0.25x - y)"),
    ("6 down", [pull("x", 0, 0, 0.25), pull("y", -6, 0, 1)], "-0.25x", "-6 - y"),
    ("6 up", [pull("x", 0, 0, 0.25), pull("y", 6, 0, 1)], "-0.25x", "6 - y"),
    ("9 (2)", [pull("x", 0, 0.5, 2), push(0, 2)], "2(0.5y - x)", "2"),
    ("10 (1)", [push(2, 0), pull("y", 0, -0.5, 3)], "2", "3(-0.5x - y)"),
    ("11 (3)", [pull("x", 0, 0, 0.5), pull("y", 6, 0, 1)], "-0.5x", "6 - y"),
    ("12 (1)", [switch("fx", "x", "below", 0, 1), switch("fy", "x", "above", 0, -10)],
     "-x + abs(x)", "-10(x + abs(x))"),
    ("12 (2)", [switch("fx", "x", "below", 3, 1), switch("fy", "x", "above", 3, -10)],
     "-(x - 3) + abs(x - 3)", "-10((x - 3) + abs(x - 3))"),
    ("13 (1)", [switch("fx", "y", "above", 0, -4), switch("fy", "y", "below", 0, 1)],
     "-4(y + abs(y))", "-y + abs(y)"),
    ("13 (2)", [switch("fx", "y", "above", -1, 10), switch("fy", "y", "below", -1, 1)],
     "10((y + 1) + abs(y + 1))", "-(y + 1) + abs(y + 1)"),
    ("14 (1)", [pull("x", 4, 0, 1), switch("fy", "x", "above", 10, 0.25)],
     "4 - x", "0.25((x - 10) + abs(x - 10))"),
    ("14 (2)", [ramp("fx", "y", -7, 1), push(0, 2)], "y + 7", "2"),
    ("14 (3)", [switch("fx", "x", "above", -2, 1), push(0, 3)], "(x + 2) + abs(x + 2)", "3"),
    ("mixed: minus, several terms", [push(2, 0), switch("fx", "y", "below", -1, 1)],
     "2 + (-(y + 1) + abs(y + 1))", "0"),
    ("mixed: minus, one term", [pull("x", 0, 0, 0.25), swirl(a=1, b=2, sx=1, sy=0.5),
                                ramp("fy", "x", 3, -0.5)],
     "-0.25x - (y - 2)", "0.5(x - 1) - 0.5(x - 3)"),
    ("mixed: plus, several terms", [push(-3, -1.5), ramp("fy", "y", 2, 1)], "-3", "-1.5 + y - 2"),
]
GOLDEN = SINGLE_BLOCK_GOLDEN + MULTI_BLOCK_GOLDEN


@pytest.mark.parametrize("name, blocks, fx, fy", GOLDEN, ids=[r[0] for r in GOLDEN])
def test_compose_writes_the_standard_answers_exactly(name, blocks, fx, fy):
    assert fb.compose(blocks) == (fx, fy)


@pytest.mark.parametrize("name, blocks, fx, fy", GOLDEN, ids=[r[0] for r in GOLDEN])
def test_rule_7_every_standard_answer_parses_without_problems(name, blocks, fx, fy):
    for text in fb.compose(blocks):
        parse_expression(text)
        _expr, error, _pos = diagnose_expression(text)
        assert error is None, (text, error)


def test_no_blocks_or_no_terms_write_zero():
    assert fb.compose([]) == ("0", "0")
    assert fb.compose([push(0, 0)]) == ("0", "0")
    assert fb.compose([push(4, 0)]) == ("4", "0")


def test_rule_6_joins_terms_in_block_order():
    assert fb.compose([push(1, 0), ramp("fx", "x", 0, 1)]) == ("1 + x", "0")
    assert fb.compose([ramp("fx", "x", 0, 1), push(1, 0)]) == ("x + 1", "0")
    assert fb.compose([push(1, 0), push(-2, 0)]) == ("1 - 2", "0")        # never merged


def _with(block, op):
    return fb.with_operator(block, op)


def test_other_operators_combine_blocks_in_order():
    assert fb.compose([push(2, 0), _with(push(3, 0), "*")]) == ("2 * 3", "0")
    assert fb.compose([push(1, 0), push(2, 0), _with(push(3, 0), "*")]) == ("(1 + 2) * 3", "0")
    assert fb.compose([push(1, 0), _with(push(2, 0), "*"), push(3, 0)]) == ("1 * 2 + 3", "0")
    assert fb.compose([push(6, 0), _with(push(2, 0), "/")]) == ("6 / 2", "0")
    assert fb.compose([push(6, 0), _with(push(2, 0), "/"),
                       _with(push(3, 0), "/")]) == ("6 / 2 / 3", "0")
    assert fb.compose([push(1, 0), _with(push(2, 0), "-"),
                       _with(push(3, 0), "-")]) == ("1 - 2 - 3", "0")


def test_a_very_long_operator_chain_does_not_recurse():
    blocks = [push(1, 0)] + [_with(push(1, 0), "*") for _ in range(2000)]
    fx, fy = fb.compose(blocks)
    assert fx.count("*") == 2000 and fy == "0"


def test_a_product_denominator_is_bracketed():
    assert fb.compose([push(4, 0), _with(swirl(b=0, sx=2), "/")]) == ("4 / (-2y)", "x")
    assert fb.compose([push(4, 0), _with(push(2, 0), "/")]) == ("4 / 2", "0")


def test_the_first_blocks_operator_is_unused():
    assert fb.compose([_with(push(2, 0), "*")]) == ("2", "0")
    assert fb.compose([_with(push(2, 0), "/"), push(4, 0)]) == ("2 + 4", "0")


def test_an_entry_with_no_term_leaves_its_component_alone():
    # Pull writes only Fy: multiplying by it keeps the Push's Fx as it was.
    assert fb.compose([push(2, 3), _with(pull("y", 0, 0, 2), "*")]) == ("2", "3 * -2y")


def test_a_saved_function_is_bracketed_when_an_operator_needs_it():
    ref = FunctionRef("f", "x - 2", "0")
    assert fb.compose([push(3, 0), _with(ref, "*")]) == ("3 * (x - 2)", "0")
    assert fb.compose([ref, _with(push(3, 0), "*")]) == ("(x - 2) * 3", "0")
    assert fb.compose([push(1, 0), _with(FunctionRef("f", "x + 2", "0"), "/")]) == \
        ("1 / (x + 2)", "0")


def _spec_force(block, x, y):
    """The force table of the spec, written out directly."""
    p, o = block.params, block.options
    fx = fy = 0.0
    if block.kind == "push":
        fx, fy = p["fx"], p["fy"]
    elif block.kind == "pull":
        if o["axis"] == "x":
            fx = p["k"] * (p["c"] + p["m"] * y - x)
        else:
            fy = p["k"] * (p["c"] + p["m"] * x - y)
    elif block.kind == "swirl":
        d = 1 if o["direction"] == "ccw" else -1
        fx, fy = -d * p["sx"] * (y - p["b"]), d * p["sy"] * (x - p["a"])
    else:
        v = x if o["var"] == "x" else y
        u = v - p["c"]
        if block.kind == "ramp":
            value = p["k"] * u
        elif o["side"] == "above":
            value = p["k"] * (u + abs(u))
        else:
            value = p["k"] * (-u + abs(u))
        fx, fy = (value, 0.0) if o["target"] == "fx" else (0.0, value)
    return fx, fy


def _random_block(rng):
    kind = rng.choice(fb.BLOCK_IDS)
    spec = fb.block_spec(kind)
    options = {o.name: rng.choice([v for v, _label in o.values]) for o in spec.options}
    params = {}
    for p in spec.params:
        n = round((p.max - p.min) / p.step)
        params[p.name] = rng.choice([p.min, p.max, 0.0 if p.min <= 0 <= p.max else p.min,
                                     p.min + rng.randint(0, n) * p.step])
    return Block(kind, options=options, params=params)


@pytest.mark.parametrize("seed", range(60))
def test_any_composed_formula_parses_and_is_the_sum_of_its_blocks(seed):
    rng = random.Random(seed)
    blocks = [_random_block(rng) for _ in range(rng.randint(1, 4))]
    fx_text, fy_text = fb.compose(blocks)
    for text in (fx_text, fy_text):
        assert diagnose_expression(text)[1] is None, text
    field = _force(fx_text, fy_text)
    for _ in range(20):
        x, y = rng.uniform(-10, 10), rng.uniform(-7.5, 7.5)
        want = [sum(f) for f in zip(*(_spec_force(b, x, y) for b in blocks))]
        assert field.at(x, y) == pytest.approx(want, abs=1e-9), (blocks, fx_text, fy_text)


def _chain(groups):
    """Left to right: [(op, value), ...], the first op unused, None when empty."""
    total = None
    for op, value in groups:
        if total is None:
            total = value
        elif op == "+":
            total += value
        elif op == "-":
            total -= value
        elif op == "*":
            total *= value
        else:
            total /= value
    return 0.0 if total is None else total


@pytest.mark.parametrize("seed", range(40))
def test_any_operator_chain_parses_and_combines_each_component(seed):
    rng = random.Random(seed)
    blocks = [fb.with_operator(_random_block(rng), rng.choice(fb.OPERATORS))
              for _ in range(rng.randint(1, 4))]
    fx_text, fy_text = fb.compose(blocks)
    for text in (fx_text, fy_text):
        assert diagnose_expression(text)[1] is None, (text, blocks)
    field = _force(fx_text, fy_text)
    for _ in range(20):
        x, y = rng.uniform(-10, 10), rng.uniform(-7.5, 7.5)
        want, skip = [], False
        for c, k in (("fx", 0), ("fy", 1)):
            groups = [(b.op, _spec_force(b, x, y)[k]) for b in blocks if fb._entry_exprs(b)[c]]
            if any(op == "/" and abs(value) < 1e-9 for op, value in groups[1:]):
                skip = True
                break
            want.append(_chain(groups))
        if skip:
            continue
        assert field.at(x, y) == pytest.approx(want, rel=1e-9, abs=1e-9), \
            (blocks, fx_text, fy_text)


# --- 7. the formula templates the formula help lists -----------------------------------------------

TEMPLATE_CASES = [
    # (block, {template letter: value}, component an "F" template stands for)
    (push(2, 3), {"a": 2, "b": 3}, None),
    (pull("y", 1, 0.5, 2), {"c": 1, "m": 0.5, "k": 2}, None),
    (swirl(a=1, b=2, sx=3, sy=4), {"a": 1, "b": 2, "sx": 3, "sy": 4}, None),
    (ramp("fx", "x", 1, 2), {"c": 1, "k": 2}, "fx"),
    (ramp("fy", "x", 1, 2), {"c": 1, "k": 2}, "fy"),
    (switch("fx", "x", "above", 1, 2), {"c": 1, "k": 2}, "fx"),
    (switch("fy", "x", "above", 1, 2), {"c": 1, "k": 2}, "fy"),
]


def _fill_template(text, values):
    """A template's right side with its letters replaced by numbers.

    Whole names are matched, so abs stays a function, sx and sy are their own
    parameters, and mx becomes m times x instead of an unknown name.
    """
    def name(match):
        word = match.group(0)
        if word in ("x", "y", "abs"):
            return word
        if word == "mx":
            return f"{values['m']}x"
        return str(values[word])
    return re.sub(r"[A-Za-z]+", name, text)


def test_every_block_has_a_formula_template():
    assert tuple(fb.BLOCK_TEMPLATES) == fb.BLOCK_IDS
    for block_id, lines in fb.BLOCK_TEMPLATES.items():
        assert isinstance(lines, tuple) and lines, block_id
        for line in lines:
            assert line.split(" = ", 1)[0] in ("Fx", "Fy", "F"), (block_id, line)
    assert "BLOCK_TEMPLATES" in fb.__all__


@pytest.mark.parametrize("block, values, target", TEMPLATE_CASES)
def test_a_filled_template_is_what_the_block_writes(block, values, target):
    fx_text, fy_text = fb.compose([block])
    want = {"fx": parse_expression(fx_text), "fy": parse_expression(fy_text)}
    for line in fb.BLOCK_TEMPLATES[block.kind]:
        left, right = line.split(" = ", 1)
        component = {"Fx": "fx", "Fy": "fy", "F": target}[left]
        got = parse_expression(_fill_template(right, values))
        for x, y in [(0, 0), (2.5, -1), (-3, 4), (1, 1), (-0.5, -6)]:
            assert got.evaluate(x, y) == pytest.approx(want[component].evaluate(x, y)), (line, x, y)

"""Field blocks: the five blocks of field_blocks.toml, Block instances and their formulas."""

import copy
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from vector_drift import field_blocks as fb
from vector_drift.field_blocks import FieldBlockFormatError, load_blocks, parse_blocks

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
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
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

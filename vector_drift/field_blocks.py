"""Field blocks: build a force field from a few pieces instead of typing it.

Five blocks (Push, Pull, Swirl, Ramp, Switch) each write their own terms to Fx
and Fy; a list of them is joined with + by default, or with the operator each
one carries (-, *, /). A Group combines two entries with one operator and two
slots, each holding a block, a function or another Group: it is how a field is
bracketed. The block lessons in the Tutorial and the block Builder use the
same blocks. field_blocks.toml holds the content (names, summaries, parameter
ranges, labels); the formulas are logic and live here, guarded by tests.

A FunctionRef is a saved Block Workshop function used the same way: the lab is
where a function becomes a block, and its Fx / Fy join the field as one more
group. compose() takes blocks and FunctionRefs together.

Pure Python: no pygame, so everything here is tested directly.
"""

import math
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

from .i18n import t

BLOCKS_PATH = Path(__file__).resolve().parent / "field_blocks.toml"

BLOCK_IDS = ("push", "pull", "swirl", "ramp", "switch")

# How one block joins the block before it in a field: added (the default),
# subtracted, multiplied or divided, component by component.
OPERATORS = ("+", "-", "*", "/")

# The numeric parameters each block's formula uses, in display order.
BLOCK_PARAMS = {
    "push": ("fx", "fy"),
    "pull": ("c", "m", "k"),
    "swirl": ("a", "b", "sx", "sy"),
    "ramp": ("c", "k"),
    "switch": ("c", "k"),
}

# The options each block's formula understands, with their allowed values.
BLOCK_OPTIONS = {
    "push": {},
    "pull": {"axis": ("x", "y")},
    "swirl": {"direction": ("ccw", "cw")},
    "ramp": {"target": ("fx", "fy"), "var": ("x", "y")},
    "switch": {"target": ("fx", "fy"), "var": ("x", "y"), "side": ("above", "below")},
}

GRID_TOLERANCE = 1e-9           # a default counts as on the step grid this close
MAX_BLOCKS = 4                  # the most blocks one field (the Builder, a Hint answer) holds
MAX_ENTRY_DEPTH = 8            # saved functions nested this deep, no deeper (a profile may be)
MAX_GROUP_DEPTH = 6            # operator groups nested this deep, no deeper


class FieldBlockFormatError(ValueError):
    """field_blocks.toml is malformed; the message names the block and the field."""


@dataclass(frozen=True)
class ParamSpec:
    name: str
    label: str
    min: float
    max: float
    step: float
    default: float


@dataclass(frozen=True)
class OptionSpec:
    name: str
    label: str
    values: tuple                   # ((value, label), ...) in the order of BLOCK_OPTIONS
    default: str


@dataclass(frozen=True)
class BlockSpec:
    id: str
    name: str
    summary: str
    params: tuple                   # tuple[ParamSpec, ...] in the order of BLOCK_PARAMS
    options: tuple                  # tuple[OptionSpec, ...] in the order of BLOCK_OPTIONS


# --- reading and checking the TOML ------------------------------------------------------------

def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _on_grid(value, start, step):
    steps = (value - start) / step
    return abs(steps - round(steps)) <= GRID_TOLERANCE


def _parse_param(where, name, entry):
    where = f"{where} param {name}"
    if not isinstance(entry, dict):
        raise FieldBlockFormatError(f"{where}: must be a table")
    unknown = set(entry) - {"label", "min", "max", "step", "default"}
    if unknown:
        raise FieldBlockFormatError(f"{where}: unknown keys {sorted(unknown)}")
    if not _text(entry.get("label")):
        raise FieldBlockFormatError(f"{where}: 'label' must be a non-empty string")
    for key in ("min", "max", "step", "default"):
        if not _number(entry.get(key)):
            raise FieldBlockFormatError(f"{where}: '{key}' must be a number")
    low, high, step, default = (float(entry[k]) for k in ("min", "max", "step", "default"))
    if not low < high:
        raise FieldBlockFormatError(f"{where}: 'min' ({low:g}) must be less than 'max' ({high:g})")
    if not step > 0:
        raise FieldBlockFormatError(f"{where}: 'step' must be greater than 0")
    if not low <= default <= high:
        raise FieldBlockFormatError(f"{where}: 'default' ({default:g}) must be within "
                                    f"[{low:g}, {high:g}]")
    if not _on_grid(default, low, step):
        raise FieldBlockFormatError(f"{where}: 'default' ({default:g}) must be on the step grid "
                                    f"({low:g} + n * {step:g})")
    return ParamSpec(name, entry["label"], low, high, step, default)


def _parse_option(where, name, entry, allowed):
    where = f"{where} option {name}"
    if not isinstance(entry, dict):
        raise FieldBlockFormatError(f"{where}: must be a table")
    unknown = set(entry) - {"label", "default", "values"}
    if unknown:
        raise FieldBlockFormatError(f"{where}: unknown keys {sorted(unknown)}")
    if not _text(entry.get("label")):
        raise FieldBlockFormatError(f"{where}: 'label' must be a non-empty string")
    values = entry.get("values")
    if not isinstance(values, dict) or set(values) != set(allowed):
        raise FieldBlockFormatError(f"{where}: 'values' must give a label for exactly "
                                    f"{list(allowed)}")
    for value in allowed:
        if not _text(values[value]):
            raise FieldBlockFormatError(f"{where}: 'values' {value} must be a non-empty string")
    if entry.get("default") not in allowed:
        raise FieldBlockFormatError(f"{where}: 'default' must be one of {list(allowed)}")
    return OptionSpec(name, entry["label"], tuple((v, values[v]) for v in allowed), entry["default"])


def _parse_block(block_id, entry):
    where = f"field_blocks.toml block {block_id}"
    if not isinstance(entry, dict):
        raise FieldBlockFormatError(f"{where}: must be a table")
    unknown = set(entry) - {"name", "summary", "param", "option"}
    if unknown:
        raise FieldBlockFormatError(f"{where}: unknown keys {sorted(unknown)}")
    for key in ("name", "summary"):
        if not _text(entry.get(key)):
            raise FieldBlockFormatError(f"{where}: '{key}' must be a non-empty string")

    params = entry.get("param", {})
    if not isinstance(params, dict):
        raise FieldBlockFormatError(f"{where}: 'param' must be a table of [param.<name>] entries")
    for name in params:
        if name not in BLOCK_PARAMS[block_id]:
            raise FieldBlockFormatError(f"{where} param {name}: not a parameter of this block "
                                        f"(it has {list(BLOCK_PARAMS[block_id])})")
    for name in BLOCK_PARAMS[block_id]:
        if name not in params:
            raise FieldBlockFormatError(f"{where} param {name}: missing")

    options = entry.get("option", {})
    if not isinstance(options, dict):
        raise FieldBlockFormatError(f"{where}: 'option' must be a table of [option.<name>] entries")
    allowed = BLOCK_OPTIONS[block_id]
    for name in options:
        if name not in allowed:
            raise FieldBlockFormatError(f"{where} option {name}: not an option of this block "
                                        f"(it has {list(allowed) or 'none'})")
    for name in allowed:
        if name not in options:
            raise FieldBlockFormatError(f"{where} option {name}: missing")

    return BlockSpec(
        id=block_id,
        name=entry["name"],
        summary=entry["summary"],
        params=tuple(_parse_param(where, n, params[n]) for n in BLOCK_PARAMS[block_id]),
        options=tuple(_parse_option(where, n, options[n], allowed[n]) for n in allowed),
    )


def parse_blocks(data):
    """Check parsed TOML data and return {block id: BlockSpec} in BLOCK_IDS order."""
    unknown = set(data) - {"block"}
    if unknown:
        raise FieldBlockFormatError(f"field_blocks.toml: unknown top-level keys {sorted(unknown)}")
    entries = data.get("block", {})
    if not isinstance(entries, dict):
        raise FieldBlockFormatError("field_blocks.toml: 'block' must be a table of [block.<id>] entries")
    for block_id in entries:
        if block_id not in BLOCK_IDS:
            raise FieldBlockFormatError(f"field_blocks.toml: unknown block '{block_id}' "
                                        f"(the blocks are {list(BLOCK_IDS)})")
    for block_id in BLOCK_IDS:
        if block_id not in entries:
            raise FieldBlockFormatError(f"field_blocks.toml: block '{block_id}' is missing")
    return {block_id: _parse_block(block_id, entries[block_id]) for block_id in BLOCK_IDS}


def load_blocks(path=BLOCKS_PATH):
    """Read and check a blocks file; returns {block id: BlockSpec}."""
    with open(path, "rb") as f:
        try:
            data = tomllib.load(f)
        except tomllib.TOMLDecodeError as exc:
            raise FieldBlockFormatError(f"{Path(path).name}: {exc}") from None
    return parse_blocks(data)


@lru_cache(maxsize=1)
def blocks():
    """The shipped blocks, {block id: BlockSpec}, read once."""
    return load_blocks()


def block_spec(block_id):
    """The BlockSpec of ``block_id``; KeyError for an unknown id."""
    return blocks()[block_id]


# Labels that depend on the block's other options: m is the slope of y = mx + c
# but the reciprocal of the slope of x = my + c, and above/below a line turn
# into right/left of it when the variable is x.
INVERSE_SLOPE_LABEL = "Line inverse slope (m)"
SIDE_LABELS_ON_X = {"above": "Right of the line (greater than c)",
                    "below": "Left of the line (less than c)"}


def param_label(block, name):
    """The label of parameter ``name`` as ``block`` reads it now (KeyError: no such param).

    Only Pull depends on an option: its m tilts the line it pulls toward,
    which is the slope when it pulls up and down (y = mx + c) and the
    slope's reciprocal when it pulls left and right (x = my + c).
    """
    for param in block_spec(block.kind).params:
        if param.name == name:
            if block.kind == "pull" and name == "m" and block.options["axis"] == "x":
                return INVERSE_SLOPE_LABEL
            return param.label
    raise KeyError(f"{block.kind} has no param {name!r}")


def option_value_label(block, name, value):
    """The label of option ``name`` = ``value`` as ``block`` reads it now.

    KeyError for an option the block does not have or a value it does not take.
    A Switch along x works right of its line where one along y says above.
    """
    option = next((o for o in block_spec(block.kind).options if o.name == name), None)
    if option is None:
        raise KeyError(f"{block.kind} has no option {name!r}")
    labels = dict(option.values)
    if value not in labels:
        raise KeyError(f"{block.kind} option {name} has no value {value!r}")
    if block.kind == "switch" and name == "side" and block.options["var"] == "x":
        return SIDE_LABELS_ON_X.get(value, labels[value])
    return labels[value]


# --- Block instances ---------------------------------------------------------------------------

class BlockError(ValueError):
    """A block was given an unknown kind, option, option value or parameter."""


def snap(value, spec):
    """``value`` clamped to the spec's range and moved to the nearest point of its step grid.

    The grid starts at ``min``. A max that is not on the grid is never passed:
    the value stays on the last grid point below it. The result is rounded so
    0.1-steps read 0.3, not 0.30000000000000004, and is never -0.0.
    """
    value = min(max(float(value), spec.min), spec.max)
    n = round((value - spec.min) / spec.step)
    snapped = spec.min + n * spec.step
    if snapped > spec.max + 1e-12:
        snapped -= spec.step
    snapped = round(min(max(snapped, spec.min), spec.max), 10)
    return snapped + 0.0            # -0.0 + 0.0 is 0.0


@dataclass(frozen=True)
class Block:
    """One block the player placed: its kind, option values and numeric parameters.

    Missing options and parameters take their defaults from field_blocks.toml.
    Numbers are clamped to their range and snapped to their step grid, so a
    Block always holds values a slider could show. An unknown kind, option,
    option value or parameter raises BlockError. ``options`` and ``params``
    are read-only mappings in the order of BLOCK_OPTIONS and BLOCK_PARAMS.

    ``op`` is how this block joins the one before it in a blocks list (compose):
    one of OPERATORS, "+" by default. The first block's op is unused.
    """

    kind: str
    options: object = None          # {option name: value}
    params: object = None           # {param name: float}
    op: str = "+"

    def __post_init__(self):
        if self.kind not in BLOCK_IDS:
            raise BlockError(f"unknown block kind {self.kind!r} (the blocks are {list(BLOCK_IDS)})")
        if self.op not in OPERATORS:
            raise BlockError(f"unknown operator {self.op!r} (the operators are {list(OPERATORS)})")
        spec = block_spec(self.kind)
        object.__setattr__(self, "options", MappingProxyType(self._checked_options(spec)))
        object.__setattr__(self, "params", MappingProxyType(self._checked_params(spec)))

    def _checked_options(self, spec):
        given = dict(self.options or {})
        for name in given:
            if name not in BLOCK_OPTIONS[self.kind]:
                raise BlockError(f"{self.kind} has no option {name!r} "
                                 f"(it has {list(BLOCK_OPTIONS[self.kind]) or 'none'})")
        options = {}
        for option in spec.options:
            value = given.get(option.name, option.default)
            allowed = BLOCK_OPTIONS[self.kind][option.name]
            if value not in allowed:
                raise BlockError(f"{self.kind} option {option.name}: {value!r} is not one of "
                                 f"{list(allowed)}")
            options[option.name] = value
        return options

    def _checked_params(self, spec):
        given = dict(self.params or {})
        for name in given:
            if name not in BLOCK_PARAMS[self.kind]:
                raise BlockError(f"{self.kind} has no param {name!r} "
                                 f"(it has {list(BLOCK_PARAMS[self.kind])})")
        params = {}
        for param in spec.params:
            value = given.get(param.name, param.default)
            if not _number(value):
                raise BlockError(f"{self.kind} param {param.name}: must be a number, not {value!r}")
            try:
                finite = math.isfinite(value)
            except OverflowError:              # an int too large for a float
                finite = False
            if not finite:
                raise BlockError(f"{self.kind} param {param.name}: must be a finite number")
            params[param.name] = snap(value, param)
        return params

    def __hash__(self):
        return hash((self.kind, tuple(self.options.items()), tuple(self.params.items()), self.op))

    # --- saving and restoring (the Builder keeps a half-built field) --------------------
    def to_dict(self):
        """Plain JSON data: {"kind": ..., "options": {...}, "params": {...}}, and
        "op" when it is not the default "+"."""
        data = {"kind": self.kind, "options": dict(self.options), "params": dict(self.params)}
        if self.op != "+":
            data["op"] = self.op
        return data

    @classmethod
    def from_dict(cls, data):
        """The Block ``to_dict`` saved.

        Missing options and params take their defaults, numbers are clamped
        and snapped as usual; an unknown kind, option or option value, or data
        of the wrong shape, raises BlockError. A missing "op" is "+".
        """
        if not isinstance(data, dict):
            raise BlockError(f"a saved block must be a table, not {data!r}")
        if "kind" not in data:
            raise BlockError("a saved block needs a 'kind'")
        kind = data["kind"]
        unknown = set(data) - {"kind", "options", "params", "op"}
        if unknown:
            raise BlockError(f"{kind}: unknown keys {sorted(unknown, key=repr)}")
        for key in ("options", "params"):
            if not isinstance(data.get(key, {}), dict):
                raise BlockError(f"{kind}: {key!r} must be a table")
        return cls(kind, options=data.get("options"), params=data.get("params"),
                   op=data.get("op", "+"))


@dataclass(frozen=True)
class FunctionRef:
    """A saved Block Workshop function used like a block: its Fx / Fy join the field.

    The formulas are a snapshot taken when the function was added: editing
    the saved function later does not change a field that already uses it.
    ``params`` holds this use's values for the function's variables (the
    game's single-letter parameters): the blocks panel gives each one a
    slider and compose() writes the values into the formula. The saved
    function itself is never changed by them.

    ``op`` is how this entry joins the one before it in a blocks list, as for
    Block; the first entry's op is unused.
    """

    name: str
    fx: str
    fy: str
    params: object = None          # {variable: value}
    function_id: str = ""          # the saved function it came from (BlockList.refresh)
    entries: tuple = ()            # what that function is made of (Block / FunctionRef each)
    op: str = "+"

    def __post_init__(self):
        if self.op not in OPERATORS:
            raise BlockError(f"unknown operator {self.op!r} (the operators are {list(OPERATORS)})")
        object.__setattr__(self, "params", MappingProxyType(self._checked_params()))
        object.__setattr__(self, "entries", self._checked_entries())

    def _checked_params(self):
        from .formula_params import PARAM_DEFAULT, clamp, find_params

        given = dict(self.params or {})
        return {name: clamp(given.get(name, PARAM_DEFAULT))
                for name in find_params(self.fx, self.fy)}

    def _checked_entries(self):
        return _read_entries(self.entries, 0)

    def __hash__(self):
        return hash((self.name, self.fx, self.fy, tuple(self.params.items()),
                     self.function_id, self.entries, self.op))

    def to_dict(self):
        """Plain JSON data: {"function": {"name": ..., "fx": ..., "fy": ...,
        "params": ..., "id": ...}}, with "op" when it is not the default "+"."""
        function = {"name": self.name, "fx": self.fx, "fy": self.fy}
        if self.params:
            function["params"] = dict(self.params)
        if self.function_id:
            function["id"] = self.function_id
        if self.entries:
            function["entries"] = [entry.to_dict() for entry in self.entries]
        if self.op != "+":
            function["op"] = self.op
        return {"function": function}

    @classmethod
    def from_dict(cls, data, depth=0):
        """The FunctionRef ``to_dict`` saved; broken data raises BlockError.

        ``depth`` is how many saved functions already contain this one: entries
        nested past MAX_ENTRY_DEPTH are dropped like other broken entries, so a
        profile can never recurse without bound.
        """
        from .config import MAX_EXPR_TEXT_LEN
        from .expr_analysis import diagnose_expression
        from .formula_params import find_params

        if not isinstance(data, dict):
            raise BlockError(f"a saved function entry must be a table, not {data!r}")
        unknown = set(data) - {"function"}
        if unknown:
            raise BlockError(f"saved function entry: unknown keys {sorted(unknown, key=repr)}")
        function = data.get("function")
        if not isinstance(function, dict):
            raise BlockError("a saved function entry needs a 'function' table")
        unknown = set(function) - {"name", "fx", "fy", "params", "id", "entries", "op"}
        if unknown:
            raise BlockError(f"saved function: unknown keys {sorted(unknown, key=repr)}")
        for key in ("name", "fx", "fy"):
            if not isinstance(function.get(key), str):
                raise BlockError(f"saved function: {key!r} must be a string")
        for key in ("fx", "fy"):
            if len(function[key]) > MAX_EXPR_TEXT_LEN:
                raise BlockError(f"saved function: {key!r} is longer than "
                                 f"{MAX_EXPR_TEXT_LEN} characters")
        values = {name: 1.0 for name in find_params(function["fx"], function["fy"])}
        for key in ("fx", "fy"):
            try:
                error = diagnose_expression(function[key], values)[1]
            except (RecursionError, MemoryError):
                error = "too complex"
            if error is not None:
                raise BlockError(f"saved function: {key!r} is not a valid formula ({error})")
        params = function.get("params", {})
        if not isinstance(params, dict):
            raise BlockError("saved function: 'params' must be a table")
        function_id = function.get("id", "")
        if not isinstance(function_id, str):
            raise BlockError("saved function: 'id' must be a string")
        entries = function.get("entries", [])
        if not isinstance(entries, list):
            raise BlockError("saved function: 'entries' must be a list")
        return cls(function["name"], function["fx"], function["fy"], params=params,
                   function_id=function_id, entries=_read_entries(entries, depth + 1),
                   op=function.get("op", "+"))


@dataclass(frozen=True)
class Group:
    """Two entries combined by one operator: the brackets of a blocks formula.

    ``left`` and ``right`` are a Block, a FunctionRef or another Group (None:
    an empty slot), combined with ``combine``: +, -, * or /. ``op`` is how the
    group joins the entry before it in the list that holds it, as for every
    entry; the first entry's op is unused. Groups nest at most
    MAX_GROUP_DEPTH deep.
    """

    combine: str = "+"
    left: object = None
    right: object = None
    op: str = "+"

    def __post_init__(self):
        for op in (self.combine, self.op):
            if op not in OPERATORS:
                raise BlockError(f"unknown operator {op!r} (the operators are {list(OPERATORS)})")
        for side in (self.left, self.right):
            if side is not None and not isinstance(side, (Block, FunctionRef, Group)):
                raise BlockError(f"a group holds blocks, functions or groups, not {side!r}")
        if _entry_depth(self) > MAX_GROUP_DEPTH:
            raise BlockError(f"groups nest at most {MAX_GROUP_DEPTH} deep")

    def __hash__(self):
        return hash((self.combine, self.left, self.right, self.op))

    def to_dict(self):
        """Plain JSON data: {"group": {"combine": ..., "left": ..., "right": ...}},
        with "op" when it is not the default "+"."""
        data = {"combine": self.combine,
                "left": None if self.left is None else self.left.to_dict(),
                "right": None if self.right is None else self.right.to_dict()}
        if self.op != "+":
            data["op"] = self.op
        return {"group": data}

    @classmethod
    def from_dict(cls, data, depth=0, group_depth=0):
        """The Group ``to_dict`` saved.

        A slot that is broken or nested past MAX_GROUP_DEPTH is left empty
        (like a broken entry elsewhere), never a crash.
        """
        if not isinstance(data, dict):
            raise BlockError(f"a saved group must be a table, not {data!r}")
        unknown = set(data) - {"group"}
        if unknown:
            raise BlockError(f"a saved group has unknown keys {sorted(unknown, key=repr)}")
        group = data.get("group")
        if not isinstance(group, dict):
            raise BlockError("a saved group needs a 'group' table")
        unknown = set(group) - {"combine", "left", "right", "op"}
        if unknown:
            raise BlockError(f"saved group: unknown keys {sorted(unknown, key=repr)}")
        combine = group.get("combine", "+")
        if combine not in OPERATORS:
            raise BlockError(f"saved group: unknown operator {combine!r} "
                             f"(the operators are {list(OPERATORS)})")
        op = group.get("op", "+")
        if op not in OPERATORS:
            raise BlockError(f"saved group: unknown operator {op!r} "
                             f"(the operators are {list(OPERATORS)})")
        return cls(combine=combine,
                   left=_read_slot(group.get("left"), depth, group_depth + 1),
                   right=_read_slot(group.get("right"), depth, group_depth + 1),
                   op=op)


def _read_slot(data, depth, group_depth):
    """One group slot from saved data: an entry, or None when empty, broken or too deep.

    ``group_depth`` counts the group layers above the slot, on its own: a group
    inside a saved function gets the same MAX_GROUP_DEPTH as one at the top.
    """
    if data is None or group_depth > MAX_GROUP_DEPTH:
        return None
    try:
        entry = entry_from_dict(data, depth, group_depth)
    except (BlockError, RecursionError, MemoryError):
        return None
    return None if group_depth + _entry_depth(entry) > MAX_GROUP_DEPTH else entry


def _entry_depth(entry):
    """How many group layers ``entry`` holds, itself included (a block or function is 0).

    A group counts even when its slots are empty, so a chain of empty groups cannot
    slip past the cap. A saved function is not entered: what it holds has its own cap.
    """
    depth, stack = 0, [(entry, 0)]
    while stack:
        item, layers = stack.pop()
        if isinstance(item, Group):
            layers += 1
            depth = max(depth, layers)
            stack.extend((side, layers) for side in (item.left, item.right) if side is not None)
    return depth


def _read_entries(entries, depth):
    """The Block / FunctionRef / Group entries of saved data, at nesting ``depth``.

    Entries past MAX_ENTRY_DEPTH are dropped like broken ones (recursion and
    running out of memory count as broken): a JSON-valid profile must never
    crash the lab.
    """
    if depth >= MAX_ENTRY_DEPTH:
        return ()
    try:
        items = list(entries or ())
    except TypeError:               # a public caller passed a number, not a list
        raise BlockError("blocks entries must be a list") from None
    kept = []
    for data in items:
        try:
            if isinstance(data, dict):
                kept.append(entry_from_dict(data, depth))
            elif isinstance(data, (Block, FunctionRef, Group)):
                kept.append(data)
        except (BlockError, RecursionError, MemoryError):
            continue
    return tuple(kept)


def entry_from_dict(data, depth=0, group_depth=0):
    """One blocks-list entry from its ``to_dict`` data: a Block, FunctionRef or Group.

    ``depth`` counts saved functions nested around it, ``group_depth`` operator
    groups; each has its own cap.
    """
    if isinstance(data, dict) and "group" in data:
        return Group.from_dict(data, depth=depth, group_depth=group_depth)
    if isinstance(data, dict) and "function" in data:
        return FunctionRef.from_dict(data, depth=depth)
    return Block.from_dict(data)


def with_operator(entry, op):
    """``entry`` (a Block, FunctionRef or Group) with its combine operator set to ``op``."""
    from dataclasses import replace

    if op not in OPERATORS:
        raise BlockError(f"unknown operator {op!r} (the operators are {list(OPERATORS)})")
    return replace(entry, op=op)


# --- writing numbers and terms -------------------------------------------------------------------

def fmt_number(value):
    """At most two decimals, no trailing zeros, never -0: 0.50 -> 0.5, 2.00 -> 2, -0.001 -> 0."""
    text = f"{round(float(value), 2):.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _times(coef, var):
    """``coef`` times a variable: 1 and -1 leave only the sign (y, -x, 0.25x)."""
    if coef == 1:
        return var
    if coef == -1:
        return f"-{var}"
    return f"{fmt_number(coef)}{var}"


def _sum(terms):
    """Join already-written terms with + / -, dropping the empty ones; '0' if none is left."""
    out = ""
    for term in terms:
        if not term:
            continue
        if not out:
            out = term
        elif term.startswith("-"):
            out += f" - {term[1:]}"
        else:
            out += f" + {term}"
    return out or "0"


# --- each block's own terms --------------------------------------------------------------------------
#
# An expression is a list of monomials (coefficient, body), written in order:
# body "" is a constant, otherwise a variable ("x") or a bracketed or
# function part ("(x - 3)", "abs(x - 3)"). Keeping each block's expression
# as its own group (never expanding or collecting like terms) lets players
# see which block wrote what.

def _monomial(coef, body):
    """One monomial as text: 5, -0.25x, y, -(x + 6.7), abs(x)."""
    if not body:
        return fmt_number(coef)
    return _times(coef, body)


def _render(expr):
    return _sum([_monomial(coef, body) for coef, body in expr])


def _scale(expr, k):
    """``k`` times ``expr`` (rule 5).

    Into a one-term expression the coefficient is multiplied (0.25 * -x is
    -0.25x, -1 * (x + 6.7) stays one bracket: -(x + 6.7)); a longer one is
    bracketed with the coefficient in front, 1 left out and -1 a bare minus:
    2(-0.5x - y), -(x + 6.7), -10((x - 3) + abs(x - 3)). Zero writes nothing.
    """
    if k == 0 or not expr:
        return []
    if len(expr) == 1:
        coef, body = expr[0]
        return [(round(coef * k, 10), body)]
    if k == 1:
        return list(expr)
    return [(k, f"({_render(expr)})")]


def _shift(var, center):
    """var - center, variable first (rule 3): x + 6, x - 3, or just x."""
    return [(1.0, var)] + ([(-center, "")] if center else [])


def _block_exprs(block):
    """{"fx": expr, "fy": expr}: what ``block`` adds to each component (empty: nothing)."""
    p, o = block.params, block.options
    out = {"fx": [], "fy": []}
    kind = block.kind
    if kind == "push":
        out["fx"] = [(p["fx"], "")] if p["fx"] else []
        out["fy"] = [(p["fy"], "")] if p["fy"] else []
    elif kind == "pull":
        # k(c + m*other - self): the target position minus where the ship is (rule 4).
        own = o["axis"]
        other = "y" if own == "x" else "x"
        inner = ([(p["c"], "")] if p["c"] else []) + ([(p["m"], other)] if p["m"] else []) + [(-1.0, own)]
        out["f" + own] = _scale(inner, p["k"])
    elif kind == "swirl":
        d = 1.0 if o["direction"] == "ccw" else -1.0
        out["fx"] = _scale(_shift("y", p["b"]), -d * p["sx"])
        out["fy"] = _scale(_shift("x", p["a"]), d * p["sy"])
    elif kind == "ramp":
        out[o["target"]] = _scale(_shift(o["var"], p["c"]), p["k"])
    else:                               # switch
        shifted = _shift(o["var"], p["c"])
        body = _render(shifted) if len(shifted) == 1 else f"({_render(shifted)})"
        sign = 1.0 if o["side"] == "above" else -1.0
        inner = [(sign, body), (1.0, f"abs({_render(shifted)})")]
        out[o["target"]] = _scale(inner, p["k"])
    return out


def block_terms(block):
    """(Fx text, Fy text) this one block adds; None for a component it does not touch."""
    exprs = _block_exprs(block)
    return tuple(_render(exprs[c]) if exprs[c] else None for c in ("fx", "fy"))


# --- joining blocks into one formula ----------------------------------------------------------------

def _join(groups):
    """Several entries' expressions on one component (rule 6), each kept as its own group.

    A group is a list of monomials (a block's) or the text of a saved
    function's formula. The first goes as it is. A later one is joined with
    " + ", or, when it starts with a minus and is one term, with " - "; one
    with several terms is bracketed after " + " ((2 + (-(y + 1) + abs(y + 1)))).
    A saved function's text is always bracketed unless it goes first: its
    shape (a sum, a division) is not known here.
    """
    out = ""
    for group in groups:
        if isinstance(group, str):
            if not out:
                out = group
            else:
                out += f" + ({group})"
            continue
        text = _render(group)
        if not out:
            out = text
        elif not text.startswith("-"):
            out += f" + {text}"
        elif len(group) == 1:
            out += f" - {text[1:]}"
        else:
            out += f" + ({text})"
    return out or "0"


def _entry_exprs(entry):
    """{"fx": group, "fy": group}: what ``entry`` writes to each component (empty: nothing).

    A FunctionRef's variables are written as this use's values
    (formula_params.substitute), so the field flies what the sliders say. A
    Group combines its two slots with its own operator, as one bracketed text.
    """
    if isinstance(entry, Group):
        return _group_exprs(entry)
    if isinstance(entry, FunctionRef):
        from .formula_params import substitute

        def group(text):
            text = (text or "").strip()
            if text in ("", "0"):
                return ""
            return substitute(text, entry.params)

        return {"fx": group(entry.fx), "fy": group(entry.fy)}
    return _block_exprs(entry)


_OPERATOR_PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2}


def _operator(entry):
    """How ``entry`` joins the ones before it: its op, "+" when it has none."""
    return getattr(entry, "op", "+")


def compose(blocks):
    """(Fx text, Fy text) of ``blocks`` together, in their order; "0" for a component with no term.

    ``blocks`` are field_blocks.Block, FunctionRef or Group entries. Every entry
    keeps its own group (nothing is expanded or collected), so the formula
    shows how each one is written. Each entry's ``op`` says how it joins the
    one before it, component by component: + (the default), -, * or /. The
    op of the first entry that writes into a component is unused (there is
    nothing before it there), and an entry that writes nothing into a
    component leaves it as it was.
    The texts of the blocks always parse (expr_parser.parse_expression)
    without problems; a saved function's text is the one it was saved with.
    """
    parts = [(_operator(entry), _entry_exprs(entry)) for entry in blocks]
    return tuple(_compose_component([(op, exprs[c]) for op, exprs in parts if exprs[c]])
                 for c in ("fx", "fy"))


def _compose_component(groups):
    """One component's formula from [(operator, group), ...]; the first operator is unused."""
    if not groups:
        return "0"
    if all(op == "+" for op, _group in groups[1:]):
        return _join([group for _op, group in groups])       # the old sum, written as before
    node = ("leaf", groups[0][1])
    for op, group in groups[1:]:
        node = ("op", op, node, ("leaf", group))
    return _write_node(node)


def _group_exprs(group):
    """{"fx": text, "fy": text} of one Group: its two slots combined with its operator.

    Each component is combined on its own; an empty slot leaves the other one
    as it is, as in compose(). The result is text, so the group reads as one
    bracketed piece in the list that holds it.
    """
    sides = [_entry_exprs(side) if side is not None else {} for side in (group.left, group.right)]
    out = {}
    for c in ("fx", "fy"):
        parts = []
        for k, side in enumerate(sides):
            text = side.get(c, "")
            if text:
                parts.append(("+" if k == 0 else group.combine, text))
        out[c] = _compose_component(parts) if parts else ""
    return out


def _group_priority(group):
    """How tightly a group binds: 3 for an atom, 2 for a product, 1 for a sum.

    One monomial is not always an atom: 2y and 5.2(x + 10) are products, so as
    a denominator they need brackets (a / (2y), not a / 2y, which is (a / 2)y).
    """
    if isinstance(group, str):
        return 1        # a saved function's formula: its shape is not known here
    if len(group) != 1:
        return 1        # several terms: a sum
    coef, body = group[0]
    if not body or coef in (1, -1):
        return 3        # 5, x, -y, abs(x), (x + 1): a sign or nothing in front
    return 2            # 2y, 5.2(x + 10)


def _group_text(group):
    return group if isinstance(group, str) else _render(group)


def _bracket(text, priority, minimum):
    return f"({text})" if priority < minimum else text


def _write_node(node):
    """The formula of one combine chain, bracketed wherever the operators need it.

    The tree is a left spine (each operator's right side is one leaf), so it is
    walked with a loop, never recursion: a profile may hold thousands of entries.
    """
    spine = []
    while node[0] == "op":
        spine.append((node[1], node[3]))
        node = node[2]
    group = node[1]
    text, level = _group_text(group), _group_priority(group)
    for op, right in reversed(spine):
        right_group = right[1]
        right_text = _group_text(right_group)
        right_level = _group_priority(right_group)
        left_text = _bracket(text, level, _OPERATOR_PRECEDENCE[op])
        if op == "+":
            right_text = _bracket(right_text, right_level, 1)
            if right_text.startswith("-"):
                # a + -b reads a - b; a + (-b + c) reads a - b + c (the same value)
                text = f"{left_text} - {right_text[1:]}"
            else:
                text = f"{left_text} + {right_text}"
        elif op == "-":
            right_text = _bracket(right_text, right_level, 2)
            if right_text.startswith("-"):
                text = f"{left_text} + {right_text[1:]}"
            else:
                text = f"{left_text} - {right_text}"
        else:
            right_text = _bracket(right_text, right_level, 3 if op == "/" else 2)
            text = f"{left_text} {op} {right_text}"
        level = _OPERATOR_PRECEDENCE[op]
    return text


# --- one-line descriptions -------------------------------------------------------------------------

def _line(c, m, var):
    """The line c + m * var as players read it: 0.5 - 0.25x, 6, 0.5x, 0."""
    return _sum([fmt_number(c) if c else "", _times(m, var) if m else ""])


# Every sentence describe() writes, as English templates and catalog keys of
# their own (i18n.t): numbers, x, y, Fx and Fy are filled in and never translated.
PUSH_TEXT = "Push: Fx = {fx}, Fy = {fy}"
PULL_TEXT = "Pull toward {axis} = {line}"
SWIRL_TEXT = {"ccw": "Swirl around ({a}, {b}), counterclockwise",
              "cw": "Swirl around ({a}, {b}), clockwise"}
SWIRL_STRENGTH_TEXT = ", strength sx {sx}, sy {sy}"
RAMP_TEXT = "Ramp: grows along {var}, zero at {var} = {c}"
SWITCH_TEXT = {"above": "Switch: only where {var} > {c}",
               "below": "Switch: only where {var} < {c}"}
TARGET_TEXT = ", on {component}"
STRENGTH_TEXT = ", strength {k}"
FUNCTION_TEXT = "Function “{name}”: Fx = {fx}, Fy = {fy}"
DESCRIBE_TEMPLATES = (PUSH_TEXT, PULL_TEXT, *SWIRL_TEXT.values(), SWIRL_STRENGTH_TEXT,
                      RAMP_TEXT, *SWITCH_TEXT.values(), TARGET_TEXT, STRENGTH_TEXT,
                      FUNCTION_TEXT)


def _strength(block):
    """", strength k" in the current language, or "" when k is at its default (1)."""
    default = next(p.default for p in block_spec(block.kind).params if p.name == "k")
    k = block.params["k"]
    return "" if k == default else t(STRENGTH_TEXT, k=fmt_number(k))


def describe(block):
    """One line for a block in the current language, for the lessons and the Builder's list.

    "Swirl around (-6, 0), counterclockwise", "Pull toward y = 0.5 - 0.25x",
    "Switch: only where x > 3, on Fx". A strength of 1 is left out; Push
    always gives both components, Ramp and Switch always the component they
    act on, Swirl always its direction. The sentences are DESCRIBE_TEMPLATES,
    translated by i18n.t; the numbers, x, y, Fx and Fy are never translated.
    """
    p, o = block.params, block.options
    kind = block.kind
    if kind == "push":
        return t(PUSH_TEXT, fx=fmt_number(p["fx"]), fy=fmt_number(p["fy"]))
    if kind == "pull":
        axis = o["axis"]
        other = "y" if axis == "x" else "x"
        return t(PULL_TEXT, axis=axis, line=_line(p["c"], p["m"], other)) + _strength(block)
    if kind == "swirl":
        text = t(SWIRL_TEXT[o["direction"]], a=fmt_number(p["a"]), b=fmt_number(p["b"]))
        if (p["sx"], p["sy"]) != (1.0, 1.0):
            text += t(SWIRL_STRENGTH_TEXT, sx=fmt_number(p["sx"]), sy=fmt_number(p["sy"]))
        return text
    var = o["var"]
    # Always the component: two blocks of one field may differ only there.
    target = t(TARGET_TEXT, component="Fx" if o["target"] == "fx" else "Fy")
    if kind == "ramp":
        text = t(RAMP_TEXT, var=var, c=fmt_number(p["c"]))
    else:
        text = t(SWITCH_TEXT[o["side"]], var=var, c=fmt_number(p["c"]))
    return text + target + _strength(block)


def _entry_name(entry):
    """A short name for an entry in a group's line: a block's name, a function's, a group's."""
    if entry is None:
        return "…"
    if isinstance(entry, Block):
        return t(block_spec(entry.kind).name)
    if isinstance(entry, FunctionRef):
        return entry.name
    return describe_entry(entry)


def describe_entry(entry):
    """describe() for a block; a saved function's name and formulas for a FunctionRef;
    a short "(left combine right)" for a Group."""
    if isinstance(entry, Group):
        if entry.left is None:
            return _entry_name(entry.right)
        if entry.right is None:
            return _entry_name(entry.left)
        return f"({_entry_name(entry.left)} {entry.combine} {_entry_name(entry.right)})"
    if isinstance(entry, FunctionRef):
        return t(FUNCTION_TEXT, name=entry.name, fx=entry.fx, fy=entry.fy)
    return describe(entry)


# --- formula templates ---------------------------------------------------------------------------

# What each block writes, with letters for its parameters, for the formula
# help's Blocks list. One common setting each: Pull toward a line y = mx + c,
# Swirl counterclockwise, Switch on the "greater than" side; the lessons show
# the others. Ramp and Switch act on Fx or Fy, so their left side is just F.
# Formulas, not sentences: never translated.
BLOCK_TEMPLATES = {
    "push": ("Fx = a", "Fy = b"),
    "pull": ("Fy = k(c + mx - y)",),
    "swirl": ("Fx = -sx(y - b)", "Fy = sy(x - a)"),
    "ramp": ("F = k(x - c)",),
    "switch": ("F = k((x - c) + abs(x - c))",),
}


__all__ = [
    "BLOCKS_PATH", "BLOCK_IDS", "BLOCK_PARAMS", "BLOCK_OPTIONS", "MAX_BLOCKS",
    "MAX_GROUP_DEPTH", "OPERATORS", "FieldBlockFormatError", "ParamSpec", "OptionSpec",
    "BlockSpec", "parse_blocks", "load_blocks", "blocks", "block_spec",
    "param_label", "option_value_label", "INVERSE_SLOPE_LABEL", "SIDE_LABELS_ON_X",
    "BlockError", "Block", "FunctionRef", "Group", "entry_from_dict", "with_operator", "snap",
    "fmt_number", "describe", "describe_entry", "DESCRIBE_TEMPLATES", "block_terms", "compose",
    "BLOCK_TEMPLATES",
]

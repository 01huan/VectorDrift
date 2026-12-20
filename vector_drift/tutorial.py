"""Tutorial mode data, read from tutorial.toml.

The Basics walkthrough (scenes/tutorial_basics.py), the element demos
(scenes/field_guide.py, in the tutorial screen's popup), the lesson
"What is a vector field?" ([lesson]) and the lesson "Field Blocks"
([blocks_lesson]) take every text and every map from here, so the
scenes hold no tutorial content of their own. Each map becomes an ordinary
LevelSpec and each force an ordinary ForceField: the tutorial flies the same
physics as the game.
"""

import tomllib
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from .data_models import (HoleSpec, LevelSpec, ObstacleSpec, PickupSpec, SectionSpec,
                          multi_section_level)
from .hints import LevelHint

TUTORIAL_PATH = Path(__file__).resolve().parent / "tutorial.toml"
TUTORIAL_LEVEL_ID = 0           # never a campaign, random or custom level id
TUTORIAL_SHIP_ID = "ship01"
# A map without a planet still needs a target for the physics: one far off
# that nothing can reach (the scenes do not draw it).
NO_TARGET = (1.0e6, 1.0e6)
STEP_KINDS = ("play", "demo", "card")
# The Basics page list's version, saved with the progress: a save from an
# older list is moved onto the matching page instead of skipping new ones.
BASICS_VERSION = 2
POINTS = ("", "ship", "start", "hint")
PICKUP_KINDS = ("shockwave", "extratime", "shield", "unbound", "money", "life")
ICONS = ("rock", "holes", "planet", "launch", "checkpoint") + PICKUP_KINDS
PAGE_KINDS = ("read", "examples", "try")
BLOCK_PAGE_KINDS = ("block",)
MAP_KEYS = ("start", "target", "target_radius", "time_limit", "obstacles", "pickups", "holes")
SECTION_KEYS = MAP_KEYS + ("section",)   # a map may chain more screens after it


class TutorialFormatError(ValueError):
    """tutorial.toml is malformed; the message says where."""


@dataclass(frozen=True)
class TutorialMap:
    start: tuple
    target: tuple | None
    target_radius: float = 1.0
    time_limit: float = 10.0
    obstacles: tuple = ()           # ObstacleSpec
    pickups: tuple = ()             # PickupSpec
    holes: tuple = ()               # HoleSpec
    sections: tuple = ()            # TutorialMap: the screens after this one

    @property
    def has_target(self):
        return self.target is not None

    def level(self, name="Tutorial"):
        """This map as a level: one screen, or screens chained by checkpoints."""
        if not self.sections:
            return LevelSpec(id=TUTORIAL_LEVEL_ID, name=name, start=self.start,
                             target_center=self.target if self.has_target else NO_TARGET,
                             target_radius=self.target_radius if self.has_target else 0.01,
                             ship_id=TUTORIAL_SHIP_ID, time_limit=self.time_limit,
                             obstacles=self.obstacles, pickups=self.pickups, holes=self.holes)
        screens = (self, *self.sections)
        specs = []
        for n, screen in enumerate(screens, start=1):
            if not screen.has_target:
                raise ValueError(f"tutorial map section {n}: no target")
            specs.append(SectionSpec(start=screen.start, target_center=screen.target,
                                     target_radius=screen.target_radius,
                                     time_limit=screen.time_limit,
                                     obstacles=screen.obstacles, pickups=screen.pickups,
                                     holes=screen.holes))
        return multi_section_level(TUTORIAL_LEVEL_ID, name, TUTORIAL_SHIP_ID, specs)


@dataclass(frozen=True)
class Beat:
    launch: bool
    point: str
    text: str


@dataclass(frozen=True)
class BasicsStep:
    kind: str                       # "play" | "demo" | "card"
    title: str
    text: str
    map: TutorialMap
    placeholders: tuple = ()        # play: grey hints on the empty lines
    success: str = ""               # play: shown on arrival
    blocks: bool = False            # play: build the field on the Blocks tab instead of typing
    force: tuple = ()               # demo: ("Fx", "Fy"), read only
    beats: tuple = ()               # demo: Beat per caption
    point: str = ""                 # card: what the arrow marks
    button: str = ""                # card: its one button
    hint: LevelHint | None = None   # card: a demo Hint the player can open


@dataclass(frozen=True)
class GuidePart:
    text: str
    force: tuple                    # ("Fx", "Fy")
    cap: float                      # s: the clip stops here (or when the flight ends)
    map: TutorialMap
    show_timer: bool = False


@dataclass(frozen=True)
class GuideItem:
    name: str
    icon: str
    parts: tuple


@dataclass(frozen=True)
class GuideCategory:
    name: str
    items: tuple


@dataclass(frozen=True)
class LessonExample:
    label: str                      # its button
    part: GuidePart                 # the flight, as an element demo flies it


@dataclass(frozen=True)
class LessonPage:
    kind: str                       # "read" | "examples" | "try"
    title: str
    text: str
    force: tuple = ()               # read: the field shown; try: the editor's first formulas
    examples: tuple = ()            # examples: LessonExample
    map: TutorialMap | None = None  # try: where (and how long) the ship flies
    success: str = ""               # try: shown once the task is done


@dataclass(frozen=True)
class BlockPage:
    """A page of the lesson "Field Blocks": one block to adjust on a map with a planet."""
    kind: str                       # "block"
    id: str                         # fixed: the record of cleared pages uses it, not the page's place
    title: str
    text: str
    goal: str
    map: TutorialMap
    fixed: tuple                    # field_blocks.Block: always there, read only
    block: object                   # field_blocks.Block: the one the player adjusts, as it starts
    editable: tuple                 # the names of its params and options the player may change
    solution: object                # field_blocks.Block: ``block`` at the reference solution


@dataclass(frozen=True)
class Lesson:
    title: str
    pages: tuple                    # LessonPage


@dataclass(frozen=True)
class Tutorial:
    basics: tuple                   # BasicsStep
    guide: tuple                    # GuideCategory
    lesson: Lesson
    blocks_lesson: Lesson | None = None


def migrate_basics_progress(progress):
    """A Basics progress dict from an older page list, moved onto the current one.

    The old four-page Basics ended on Help with 4 saved.  The Blocks page now
    sits before Help, so such a save reopens there (3) instead of skipping it.
    Every other save is kept as it is; a missing dict reads as empty.
    """
    progress = dict(progress) if isinstance(progress, dict) else {}
    saved = progress.get("basics", 0)
    version = progress.get("basics_version", 1)
    if not isinstance(version, int) or isinstance(version, bool):
        version = 1                     # a damaged stored value reads as the oldest save
    if (isinstance(saved, int) and not isinstance(saved, bool)
            and saved == 4 and version < BASICS_VERSION):
        progress["basics"] = 3
        progress["basics_version"] = BASICS_VERSION
    return progress


# --- checks -------------------------------------------------------------------
def _table(where, entry):
    if not isinstance(entry, dict):
        raise TutorialFormatError(f"{where}: must be a table")
    return entry


def _only(where, entry, allowed):
    unknown = set(entry) - set(allowed)
    if unknown:
        raise TutorialFormatError(f"{where}: unknown keys {sorted(unknown)}")


def _text(where, entry, key, required=True):
    value = entry.get(key, "")
    if not isinstance(value, str):
        raise TutorialFormatError(f"{where}: '{key}' must be a string")
    if required and not value.strip():
        raise TutorialFormatError(f"{where}: '{key}' is missing or empty")
    return value


def _number(where, entry, key, default=None, positive=True):
    value = entry.get(key, default)
    if value is None:
        raise TutorialFormatError(f"{where}: missing '{key}'")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TutorialFormatError(f"{where}: '{key}' must be a number")
    if positive and value <= 0:
        raise TutorialFormatError(f"{where}: '{key}' must be positive")
    return float(value)


def _point(where, value):
    if (not isinstance(value, list) or len(value) != 2
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in value)):
        raise TutorialFormatError(f"{where}: must be [x, y]")
    return (float(value[0]), float(value[1]))


def _force(where, entry):
    value = entry.get("force")
    if not isinstance(value, list) or len(value) != 2 or not all(isinstance(v, str) for v in value):
        raise TutorialFormatError(f"{where}: 'force' must be [\"Fx\", \"Fy\"]")
    from .expr_parser import diagnose_expression
    for text in value:
        expr, err, _pos = diagnose_expression(text)
        if expr is None:
            raise TutorialFormatError(f"{where}: force {text!r}: {err}")
    return tuple(value)


def _list(where, entry, key):
    value = entry.get(key, [])
    if not isinstance(value, list):
        raise TutorialFormatError(f"{where}: '{key}' must be a list")
    return value


def _parse_map(where, entry, nested=False):
    entry = _table(where, entry)
    _only(where, entry, MAP_KEYS if nested else SECTION_KEYS)
    obstacles = []
    for n, ob in enumerate(_list(where, entry, "obstacles"), start=1):
        at = f"{where} obstacle {n}"
        ob = _table(at, ob)
        _only(at, ob, ("center", "radius"))
        obstacles.append(ObstacleSpec(center=_point(f"{at} center", ob.get("center")),
                                      radius=_number(at, ob, "radius")))
    pickups = []
    for n, pk in enumerate(_list(where, entry, "pickups"), start=1):
        at = f"{where} pickup {n}"
        pk = _table(at, pk)
        _only(at, pk, ("center", "kind"))
        kind = pk.get("kind")
        if kind not in PICKUP_KINDS:
            raise TutorialFormatError(f"{at}: 'kind' must be one of {list(PICKUP_KINDS)}")
        pickups.append(PickupSpec(center=_point(f"{at} center", pk.get("center")), kind=kind))
    holes = []
    for n, hole in enumerate(_list(where, entry, "holes"), start=1):
        at = f"{where} hole {n}"
        hole = _table(at, hole)
        _only(at, hole, ("black", "white", "radius"))
        holes.append(HoleSpec.from_centers(_point(f"{at} black", hole.get("black")),
                                           _point(f"{at} white", hole.get("white")),
                                           _number(at, hole, "radius", 0.5)))
    target = entry.get("target")
    sections = tuple(_parse_map(f"{where} section {n}", section, nested=True)
                     for n, section in enumerate(_list(where, entry, "section"), start=1))
    tutorial_map = TutorialMap(
        start=_point(f"{where} start", entry.get("start")),
        target=None if target is None else _point(f"{where} target", target),
        target_radius=_number(where, entry, "target_radius", 1.0),
        time_limit=_number(where, entry, "time_limit", 10.0),
        obstacles=tuple(obstacles), pickups=tuple(pickups), holes=tuple(holes),
        sections=sections)
    if sections:
        for n, screen in enumerate((tutorial_map, *sections), start=1):
            if not screen.has_target:
                raise TutorialFormatError(
                    f"{where}: section {n} needs a 'target' (a checkpoint or the planet)")
    return tutorial_map


def _parse_step(n, entry):
    where = f"tutorial.toml basics step {n}"
    entry = _table(where, entry)
    kind = entry.get("kind")
    if kind not in STEP_KINDS:
        raise TutorialFormatError(f"{where}: 'kind' must be one of {list(STEP_KINDS)}")
    common = ("kind", "title", "text", "map")
    extra = {"play": ("placeholders", "success", "blocks"), "demo": ("force", "beat"),
             "card": ("point", "button", "hint")}[kind]
    _only(where, entry, common + extra)
    step = dict(kind=kind, title=_text(where, entry, "title"),
                text=_text(where, entry, "text", required=kind != "demo"),
                map=_parse_map(f"{where} map", entry.get("map")))
    if kind == "play":
        holders = entry.get("placeholders", [])
        if not isinstance(holders, list) or not all(isinstance(h, str) for h in holders):
            raise TutorialFormatError(f"{where}: 'placeholders' must be a list of strings")
        blocks = entry.get("blocks", False)
        if not isinstance(blocks, bool):
            raise TutorialFormatError(f"{where}: 'blocks' must be true or false")
        step.update(placeholders=tuple(holders), success=_text(where, entry, "success"),
                    blocks=blocks)
    elif kind == "demo":
        beats = []
        for k, beat in enumerate(_list(where, entry, "beat"), start=1):
            at = f"{where} beat {k}"
            beat = _table(at, beat)
            _only(at, beat, ("launch", "point", "text"))
            if not isinstance(beat.get("launch"), bool):
                raise TutorialFormatError(f"{at}: 'launch' must be true or false")
            point = beat.get("point", "")
            if point not in POINTS:
                raise TutorialFormatError(f"{at}: 'point' must be one of {list(POINTS)}")
            beats.append(Beat(beat["launch"], point, _text(at, beat, "text")))
        if not beats:
            raise TutorialFormatError(f"{where}: needs at least one beat")
        step.update(force=_force(where, entry), beats=tuple(beats))
    else:
        point = entry.get("point", "")
        if point not in POINTS:
            raise TutorialFormatError(f"{where}: 'point' must be one of {list(POINTS)}")
        step.update(point=point, button=_text(where, entry, "button"),
                    hint=_parse_step_hint(where, entry))
    return BasicsStep(**step)


def _parse_step_hint(where, entry):
    """The demo Hint a card step can open: pages and a note, nothing to apply."""
    hint = entry.get("hint")
    if hint is None:
        return None
    where = f"{where} hint"
    hint = _table(where, hint)
    _only(where, hint, ("steps", "answer_note"))
    steps = hint.get("steps")
    if (not isinstance(steps, list) or not steps
            or not all(isinstance(s, str) and s.strip() for s in steps)):
        raise TutorialFormatError(f"{where}: 'steps' must be a non-empty list of non-empty strings")
    return LevelHint(level_id=TUTORIAL_LEVEL_ID, steps=tuple(steps),
                     answer_note=_text(where, hint, "answer_note"), answers=())


def _parse_part(where, entry):
    entry = _table(where, entry)
    _only(where, entry, ("text", "force", "cap", "show_timer") + SECTION_KEYS)
    show_timer = entry.get("show_timer", False)
    if not isinstance(show_timer, bool):
        raise TutorialFormatError(f"{where}: 'show_timer' must be true or false")
    return GuidePart(text=_text(where, entry, "text"), force=_force(where, entry),
                     cap=_number(where, entry, "cap"),
                     map=_parse_map(where, {k: entry[k] for k in SECTION_KEYS if k in entry}),
                     show_timer=show_timer)


def _parse_guide(data):
    categories = []
    for n, cat in enumerate(_list("tutorial.toml guide", data, "category"), start=1):
        where = f"tutorial.toml guide category {n}"
        cat = _table(where, cat)
        _only(where, cat, ("name", "item"))
        items = []
        for k, item in enumerate(_list(where, cat, "item"), start=1):
            at = f"{where} item {k}"
            item = _table(at, item)
            _only(at, item, ("name", "icon", "part"))
            if item.get("icon") not in ICONS:
                raise TutorialFormatError(f"{at}: 'icon' must be one of {list(ICONS)}")
            parts = tuple(_parse_part(f"{at} part {j}", part)
                          for j, part in enumerate(_list(at, item, "part"), start=1))
            if not parts:
                raise TutorialFormatError(f"{at}: needs at least one part")
            items.append(GuideItem(_text(at, item, "name"), item["icon"], parts))
        if not items:
            raise TutorialFormatError(f"{where}: needs at least one item")
        categories.append(GuideCategory(_text(where, cat, "name"), tuple(items)))
    if not categories:
        raise TutorialFormatError("tutorial.toml: needs at least one guide category")
    return tuple(categories)


def _parse_example(where, entry):
    entry = _table(where, entry)
    _only(where, entry, ("label", "force", "start", "cap", "text"))
    cap = _number(where, entry, "cap")
    fly_map = TutorialMap(start=_point(f"{where} start", entry.get("start")), target=None)
    # The clip ends at its cap, never because the flight ran out of time.
    fly_map = replace(fly_map, time_limit=max(fly_map.time_limit, cap))
    return LessonExample(_text(where, entry, "label"),
                         GuidePart(text=_text(where, entry, "text"), force=_force(where, entry),
                                   cap=cap, map=fly_map))


def _parse_page(n, entry):
    where = f"tutorial.toml lesson page {n}"
    entry = _table(where, entry)
    kind = entry.get("kind")
    if kind not in PAGE_KINDS:
        raise TutorialFormatError(f"{where}: 'kind' must be one of {list(PAGE_KINDS)}")
    extra = {"read": ("force",), "examples": ("example",),
             "try": ("force", "map", "success")}[kind]
    _only(where, entry, ("kind", "title", "text") + extra)
    page = dict(kind=kind, title=_text(where, entry, "title"), text=_text(where, entry, "text"))
    if "force" in extra:
        page["force"] = _force(where, entry)
    if kind == "examples":
        page["examples"] = tuple(_parse_example(f"{where} example {k}", example)
                                 for k, example in enumerate(_list(where, entry, "example"), start=1))
        if not page["examples"]:
            raise TutorialFormatError(f"{where}: needs at least one example")
    elif kind == "try":
        at = f"{where} map"
        fly_map = _table(at, entry.get("map"))
        _only(at, fly_map, ("start", "time_limit"))
        _number(at, fly_map, "time_limit")          # no default here: the page says how long
        page["map"] = _parse_map(at, fly_map)
        page["success"] = _text(where, entry, "success", required=False)
    return LessonPage(**page)


def _parse_lesson(data):
    where = "tutorial.toml lesson"
    data = _table(where, data)
    _only(where, data, ("title", "page"))
    pages = tuple(_parse_page(n, page) for n, page in enumerate(_list(where, data, "page"), start=1))
    if not pages:
        raise TutorialFormatError(f"{where}: needs at least one page")
    return Lesson(_text(where, data, "title"), pages)


def _block(where, entry):
    """A saved block (field_blocks.Block.from_dict's format) as a Block."""
    from .field_blocks import Block, BlockError
    if not isinstance(entry, dict):
        raise TutorialFormatError(f"{where}: must be a table")
    try:
        return Block.from_dict(entry)
    except BlockError as exc:
        raise TutorialFormatError(f"{where}: {exc}") from None


def _block_names(block):
    from .field_blocks import BLOCK_OPTIONS, BLOCK_PARAMS
    return BLOCK_PARAMS[block.kind], BLOCK_OPTIONS[block.kind]


def _editable(where, entry, block):
    names = entry.get("editable")
    where = f"{where} editable"
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise TutorialFormatError(f"{where}: must be a list of names")
    if not names:
        raise TutorialFormatError(f"{where}: needs at least one name")
    params, options = _block_names(block)
    for name in names:
        if name != "op" and name not in params and name not in options:
            raise TutorialFormatError(f"{where}: {name!r} is not a parameter or option of {block.kind}")
        if names.count(name) > 1:
            raise TutorialFormatError(f"{where}: {name!r} is listed twice")
    return tuple(names)


def _solution(where, entry, block):
    """``block`` with the reference solution's values: each in range and on the step grid."""
    from .field_blocks import GRID_TOLERANCE, OPERATORS, Block, block_spec, fmt_number
    values = entry.get("solution")
    where = f"{where} solution"
    if not isinstance(values, dict):
        raise TutorialFormatError(f"{where}: must be a table")
    spec = block_spec(block.kind)
    params = {p.name: p for p in spec.params}
    options = {o.name: o for o in spec.options}
    new_params, new_options, new_op = dict(block.params), dict(block.options), block.op
    for name, value in values.items():
        if name == "op":
            if value not in OPERATORS:
                raise TutorialFormatError(f"{where}: op must be one of {list(OPERATORS)}")
            new_op = value
        elif name in options:
            allowed = [v for v, _label in options[name].values]
            if value not in allowed:
                raise TutorialFormatError(f"{where}: {name} must be one of {allowed}")
            new_options[name] = value
        elif name in params:
            p = params[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TutorialFormatError(f"{where}: {name} must be a number")
            if not p.min - GRID_TOLERANCE <= value <= p.max + GRID_TOLERANCE:
                raise TutorialFormatError(f"{where}: {name} = {fmt_number(value)} is outside "
                                          f"[{fmt_number(p.min)}, {fmt_number(p.max)}]")
            steps = (value - p.min) / p.step
            if abs(steps - round(steps)) > 1e-6:
                raise TutorialFormatError(f"{where}: {name} = {value:g} is not on the step grid "
                                          f"(step {fmt_number(p.step)})")
            new_params[name] = float(value)
        else:
            raise TutorialFormatError(f"{where}: {name!r} is not a parameter or option of {block.kind}")
    return Block(block.kind, options=new_options, params=new_params, op=new_op)


def _parse_block_page(n, entry):
    where = f"tutorial.toml blocks_lesson page {n}"
    entry = _table(where, entry)
    kind = entry.get("kind")
    if kind not in BLOCK_PAGE_KINDS:
        raise TutorialFormatError(f"{where}: 'kind' must be one of {list(BLOCK_PAGE_KINDS)}")
    _only(where, entry, ("kind", "id", "title", "text", "goal", "map", "fixed", "block", "editable",
                         "solution"))
    for key in ("map", "block", "editable", "solution"):
        if key not in entry:
            raise TutorialFormatError(f"{where}: missing '{key}'")
    block = _block(f"{where} block", entry["block"])
    fixed = tuple(_block(f"{where} fixed {k}", b)
                  for k, b in enumerate(_list(where, entry, "fixed"), start=1))
    editable = _editable(where, entry, block)
    solution = _solution(where, entry, block)
    # The first block's operator is unused, so with nothing fixed there is
    # nothing for the player (or the solution) to combine the block with.
    if "op" in editable and not fixed:
        raise TutorialFormatError(f"{where} editable: 'op' needs a fixed block before it")
    if solution.op != block.op and not fixed:
        raise TutorialFormatError(f"{where} solution: 'op' needs a fixed block before it")
    return BlockPage(kind=kind, id=_text(where, entry, "id").strip(), title=_text(where, entry, "title"), text=_text(where, entry, "text"),
                     goal=_text(where, entry, "goal"), map=_parse_map(f"{where} map", entry["map"]),
                     fixed=fixed, block=block, editable=editable, solution=solution)


def _parse_blocks_lesson(data):
    where = "tutorial.toml blocks_lesson"
    data = _table(where, data)
    _only(where, data, ("title", "page"))
    title = _text(where, data, "title")
    pages = tuple(_parse_block_page(n, page)
                  for n, page in enumerate(_list(where, data, "page"), start=1))
    if not pages:
        raise TutorialFormatError(f"{where}: needs at least one page")
    first = {}
    for n, page in enumerate(pages, start=1):
        if page.id in first:
            raise TutorialFormatError(f"{where} page {n}: id {page.id!r} is already used by page "
                                      f"{first[page.id]}")
        first[page.id] = n
    return Lesson(title, pages)


def parse_tutorial(data):
    """Check parsed TOML data and return the Tutorial."""
    _only("tutorial.toml", data, ("basics", "guide", "lesson", "blocks_lesson"))
    basics = _table("tutorial.toml basics", data.get("basics", {}))
    _only("tutorial.toml basics", basics, ("step",))
    steps = tuple(_parse_step(n, s) for n, s in enumerate(_list("tutorial.toml basics", basics, "step"),
                                                           start=1))
    if not steps:
        raise TutorialFormatError("tutorial.toml: needs at least one basics step")
    guide = _table("tutorial.toml guide", data.get("guide", {}))
    _only("tutorial.toml guide", guide, ("category",))
    blocks = data.get("blocks_lesson")
    return Tutorial(basics=steps, guide=_parse_guide(guide), lesson=_parse_lesson(data.get("lesson")),
                    blocks_lesson=None if blocks is None else _parse_blocks_lesson(blocks))


def load_tutorial(path=TUTORIAL_PATH):
    with open(path, "rb") as f:
        try:
            data = tomllib.load(f)
        except tomllib.TOMLDecodeError as exc:
            raise TutorialFormatError(f"{Path(path).name}: {exc}") from None
    return parse_tutorial(data)


@lru_cache(maxsize=1)
def tutorial():
    """The tutorial (read once)."""
    return load_tutorial()


def force_field(force):
    """("Fx", "Fy") formulas as the game's ForceField."""
    from .expr_parser import diagnose_expression
    from .physics import ForceField
    fx, _, _ = diagnose_expression(force[0])
    fy, _, _ = diagnose_expression(force[1])
    return ForceField.from_exprs(fx, fy)

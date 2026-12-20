"""tutorial.toml: its format, and every map flown by the real engine.

The expected results are the ones written in the tutorial spec (ship01,
1 kg, dt = 1/120 s): each check flies the map from the data file with the
game's own Flight and compares.
"""

import math
from dataclasses import replace

import pytest

from vector_drift import config
from vector_drift.data_models import SHIPS, section_count
from vector_drift.physics import Flight, Outcome
from vector_drift.tutorial import (NO_TARGET, TUTORIAL_LEVEL_ID, TutorialFormatError, force_field,
                                   parse_tutorial, tutorial)

SHIP = SHIPS["ship01"]


def fly(level, force, start=None, cap=None, watch=None):
    """Fly ``level`` with ``force`` until it ends or ``cap`` seconds pass."""
    flight = Flight(force_field(force), SHIP, level, start=start)
    limit = round(cap / flight.dt) if cap else 10 ** 7
    while flight.running and flight.steps < limit:
        before = (flight.x, flight.y, flight.vx, flight.vy)
        flight.step()
        if watch:
            watch(flight, before)
    return flight


def step(n):
    return tutorial().basics[n - 1]


def item(name):
    for cat in tutorial().guide:
        for it in cat.items:
            if it.name == name:
                return it
    raise KeyError(name)


# --- format -------------------------------------------------------------------
def test_ship_is_the_one_the_spec_was_flown_with():
    assert SHIP.mass == 1.0 and config.DT == pytest.approx(1 / 120)


def test_basics_has_five_steps_in_order():
    assert [s.kind for s in tutorial().basics] == ["play", "demo", "demo", "play", "card"]
    assert [s.title for s in tutorial().basics] == ["Fly home", "Time's up", "Out of bounds",
                                                    "Blocks", "Help"]


def test_guide_categories_and_items():
    guide = tutorial().guide
    assert [c.name for c in guide] == ["Obstacles", "Portals", "Pickups", "Map"]
    assert [i.name for i in guide[2].items] == ["Shockwave", "Extratime", "Unbound", "Shield",
                                               "Money", "Life"]
    assert [i.name for i in guide[3].items] == ["Checkpoint", "Planet", "Launch point"]
    assert len(item("Shield").parts) == 2


def test_shared_guide_texts_match_the_hover_notes():
    """The tutorial and the in-game hover notes say the same thing."""
    from vector_drift import object_guide

    assert item("Money").parts[0].text == object_guide.PICKUP_GUIDES["money"].text
    assert item("Life").parts[0].text == object_guide.PICKUP_GUIDES["life"].text
    assert item("Checkpoint").parts[0].text == object_guide.CHECKPOINT_GUIDE.text
    assert item("Planet").parts[0].text == object_guide.PLANET_GUIDE.text
    assert item("Launch point").parts[0].text == object_guide.LAUNCH_GUIDE.text


def test_no_ability_in_the_guide():
    names = {i.name for c in tutorial().guide for i in c.items}
    assert not names & {"Boost", "Shield Pulse", "Magnet", "Time Freeze"}


def test_texts_match_the_spec():
    assert step(1).placeholders == ("5", "0")
    assert step(1).success == "Home! Reach the planet to clear a level."
    assert "Type **5** in the Fx box" in step(1).text
    assert "Press **Tab** (or click the Fy box) and type **0**" in step(1).text
    assert "lights up once both lines have a formula" in step(1).text
    assert step(2).beats[1].text == "It flew on from where it stopped."
    assert step(2).beats[0].text.endswith("the next launch starts right here, at rest.")
    assert not hasattr(step(2), "show_lives")
    assert step(3).beats[0].text == "Out of bounds. The ship left the map."
    assert step(4).blocks and step(4).placeholders == ("5", "0")
    assert "On a level, the **Blocks** tab on the editor" in step(4).text
    assert "Click **+ Add block**, pick **Push**" in step(4).text
    assert step(4).success == "Home! The block wrote the formulas for you."
    assert step(5).button == "Start playing" and step(5).point == "hint"
    assert step(5).hint is not None and step(5).hint.steps and not step(5).hint.answers
    assert item("Shockwave").parts[0].text == "Blasts every rock within 3 m."
    assert item("Extratime").parts[0].show_timer


def test_basics_1_says_what_the_mass_means_for_the_force():
    text = step(1).text
    assert ("The ship starts at rest and follows the arrows. "
            "Your ship has a mass of 1 kg, so a force of 1 N gives it 1 m/s² of acceleration.\n"
            "Type **5** in the Fx box") in text
    assert len(text.splitlines()) == 3


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_every_tutorial_text_is_in_the_catalogs(language):
    """A one-character drift in a long key would silently fall back to English."""
    from vector_drift import i18n
    texts = []
    for s in tutorial().basics:
        texts += [s.text, s.success, *(b.text for b in s.beats)]
        if s.hint is not None:
            texts += [*s.hint.steps, s.hint.answer_note]
    for cat in tutorial().guide:
        texts.append(cat.name)
        for it in cat.items:
            texts += [it.name, *(p.text for p in it.parts)]
    catalog = i18n._CATALOGS[language]
    assert [t for t in texts if t and t not in catalog] == []


def test_maps_are_ordinary_tutorial_levels():
    level = step(1).map.level()
    assert level.id == TUTORIAL_LEVEL_ID and level.ship_id == "ship01"
    assert level.start == (-7.0, 0.0) and level.target_center == (7.0, 0.0)
    guide_level = item("Rock").parts[0].map.level()
    assert not item("Rock").parts[0].map.has_target
    assert guide_level.target_center == NO_TARGET


def test_tutorial_level_id_is_not_a_game_level():
    from vector_drift.data import all_levels, is_custom_map
    from vector_drift.hints import get_hint
    from vector_drift.level_presets import is_dynamic_level
    assert TUTORIAL_LEVEL_ID not in {lv.id for lv in all_levels()}
    assert not is_dynamic_level(TUTORIAL_LEVEL_ID) and not is_custom_map(TUTORIAL_LEVEL_ID)
    assert get_hint(TUTORIAL_LEVEL_ID) is None


@pytest.mark.parametrize("data, message", [
    ({"basics": {"step": []}, "guide": {}}, "basics step"),
    ({"basics": {"step": [{"kind": "fly"}]}, "guide": {}}, "'kind'"),
    ({"basics": {"step": [{"kind": "play", "title": "t", "text": "x", "success": "y",
                           "map": {"start": [0, 0]}, "blocks": "yes"}]}, "guide": {}},
     "'blocks'"),
    ({"extra": 1}, "unknown keys"),
    # A typo inside a map table is reported too, not silently ignored.
    ({"basics": {"step": [{"kind": "demo", "title": "t", "force": ["0", "0"],
                           "map": {"start": [0, 0], "obstacle": []},
                           "beat": [{"launch": True, "text": "x"}]}]}}, "unknown keys"),
])
def test_bad_files_are_reported(data, message):
    with pytest.raises(TutorialFormatError, match=message):
        parse_tutorial(data)


def test_a_bad_force_is_reported():
    data = {"basics": {"step": [{"kind": "demo", "title": "t", "force": ["1 +", "0"],
                                 "map": {"start": [0, 0]},
                                 "beat": [{"launch": True, "text": "x"}]}]}}
    with pytest.raises(TutorialFormatError, match="force"):
        parse_tutorial(data)


def test_a_sectioned_map_needs_a_target_on_every_screen():
    data = {"basics": {"step": [{"kind": "card", "title": "t", "text": "x", "button": "ok",
                                 "map": {"start": [0, 0], "target": [1, 0],
                                         "section": [{"start": [1, 0]}]}}]}}
    with pytest.raises(TutorialFormatError, match="section 2 needs a 'target'"):
        parse_tutorial(data)


# --- Basics, flown ------------------------------------------------------------------
def test_basics_1_fx5_reaches_the_planet():
    flight = fly(step(1).map.level(), ("5", "0"))
    assert flight.outcome is Outcome.REACHED
    assert flight.time == pytest.approx(2.3, abs=0.05)


def test_basics_4_fx5_reaches_the_planet():
    flight = fly(step(4).map.level(), ("5", "0"))
    assert flight.outcome is Outcome.REACHED


def test_basics_2_times_out_then_flies_on_from_there():
    s = step(2)
    assert s.force == ("1", "0") and s.map.time_limit == 4.0
    first = fly(s.map.level(), s.force)
    assert first.outcome is Outcome.TIMEOUT and first.time == pytest.approx(4.0)
    assert first.x == pytest.approx(1.02, abs=0.01) and first.y == pytest.approx(0.0)
    second = fly(s.map.level(), s.force, start=(first.x, first.y))
    assert second.outcome is Outcome.REACHED
    assert second.time == pytest.approx(3.1, abs=0.05)


def test_basics_3_goes_out_of_bounds_at_the_top():
    s = step(3)
    assert s.force == ("0", "5") and s.map.time_limit == 10.0
    flight = fly(s.map.level(), s.force)
    assert flight.outcome is Outcome.OUT_OF_BOUNDS
    assert flight.time == pytest.approx(1.73, abs=0.02)
    assert flight.y > config.WORLD_HALF_H


# --- Field guide, flown -------------------------------------------------------------
def test_rock_bounces_the_ship_upward():
    part = item("Rock").parts[0]
    hits = []
    flight = fly(part.map.level(), part.force, cap=part.cap,
                 watch=lambda f, b: hits.append((f.time, b[3], f.vy)) if f.bounces and not hits else None)
    assert flight.running and part.cap == 2.3
    t, vy_before, vy_after = hits[0]
    assert t == pytest.approx(1.6, abs=0.05)
    assert vy_after > 0 >= vy_before - 1e-9               # pushed up off the rock's top half
    free = fly(part.map.level(), part.force)
    assert free.outcome is Outcome.OUT_OF_BOUNDS and free.time == pytest.approx(2.53, abs=0.02)


def test_rock_bounce_keeps_the_speed():
    part = item("Rock").parts[0]
    speeds = []

    def watch(f, before):
        if f.bounces and not speeds:
            speeds.append((math.hypot(before[2], before[3]), math.hypot(f.vx, f.vy)))
    fly(part.map.level(), part.force, cap=part.cap, watch=watch)
    before, after = speeds[0]
    assert after == pytest.approx(before, rel=0.03)


def test_holes_teleport_at_the_same_speed():
    part = item("Black / white hole").parts[0]
    seen = []

    def watch(f, before):
        if f.teleports and not seen:
            seen.append((before, (f.x, f.y, f.vx, f.vy)))
    flight = fly(part.map.level(), part.force, cap=part.cap, watch=watch)
    assert flight.running and flight.teleports == 1 and flight.bounces == 0
    (bx, _by, bvx, bvy), (ax, _ay, avx, avy) = seen[0]
    assert bx < -2.5 and ax > 2.5                         # jumped from x = -3 to x = 3
    assert math.hypot(avx, avy) == pytest.approx(math.hypot(bvx, bvy), rel=0.02)
    assert flight.trail_breaks                            # the trail is not joined


def test_shockwave_clears_the_near_rocks_only():
    part = item("Shockwave").parts[0]
    flight = fly(part.map.level(), part.force, cap=part.cap)
    assert flight.running and flight.bounces == 0
    assert [o.center for o in flight.obstacle_specs] == [(5.5, 2.5)]
    assert flight.x > 2.2 and flight.y == pytest.approx(0.0)   # flew over (2.2, 0)
    assert any(e["kind"] == "shockwave" for e in flight.pickup_events)


def test_extratime_adds_three_seconds():
    part = item("Extratime").parts[0]
    level = part.map.level()
    assert level.time_limit == 3.0 and part.cap == 3.5
    flight = fly(level, part.force, cap=part.cap)
    assert flight.running                                 # still flying past the old 3 s
    assert flight.max_steps * flight.dt == pytest.approx(6.0)
    assert [e["kind"] for e in flight.pickup_events] == ["extratime"]


def test_unbound_flies_past_the_top_edge():
    part = item("Unbound").parts[0]
    flight = fly(part.map.level(), part.force, cap=part.cap)
    assert flight.running and flight.unbound
    assert flight.outcome is not Outcome.OUT_OF_BOUNDS
    assert flight.y > config.WORLD_HALF_H


def test_planet_clip_reaches_the_planet_within_its_cap():
    part = item("Planet").parts[0]
    flight = fly(part.map.level(), part.force, cap=part.cap)
    assert flight.outcome is Outcome.REACHED
    assert flight.time < part.cap


def test_checkpoint_clip_chains_two_screens():
    """The clip's map is a real multi-screen level: checkpoint first, planet after."""
    part = item("Checkpoint").parts[0]
    level = part.map.level()
    assert section_count(level) == 2
    first, second = level.sections
    assert first.target_center == part.map.target
    assert second.start == first.target_center          # no pan: the checkpoint stays put
    flight = fly(level, part.force, cap=part.cap)
    assert flight.outcome is Outcome.REACHED
    assert flight.time < part.cap


def test_launch_point_clip_starts_at_the_pad_from_rest():
    part = item("Launch point").parts[0]
    flight = fly(part.map.level(), part.force, cap=part.cap)
    assert flight.running                       # no target: still flying at the cap
    assert flight.trail[0] == part.map.start
    assert flight.y > part.map.start[1]          # pushed up from the pad


def test_shield_passes_through_one_rock():
    part = item("Shield").parts[0]
    ys = []

    def watch(f, before):
        if before[0] < 0 <= f.x:
            ys.append(f.y)
    flight = fly(part.map.level(), part.force, cap=part.cap, watch=watch)
    assert flight.running and flight.bounces == 0
    assert ys and ys[0] == pytest.approx(0.0)
    assert flight.vy == pytest.approx(0.0)


def test_shield_bounces_off_the_map_edge_once():
    part = item("Shield").parts[1]
    flips = []

    def watch(f, before):
        if before[3] > 0 >= f.vy:
            flips.append((f.time, f.y))
    flight = fly(part.map.level(), part.force, cap=part.cap, watch=watch)
    assert flight.running
    assert len(flips) == 1
    assert flips[0][0] == pytest.approx(1.7, abs=0.05)
    assert flips[0][1] > config.WORLD_HALF_H - 0.5        # at the top edge
    bare = replace(part.map.level(), pickups=())
    no_shield = fly(bare, part.force)
    assert no_shield.outcome is Outcome.OUT_OF_BOUNDS and no_shield.time == pytest.approx(1.7, abs=0.05)

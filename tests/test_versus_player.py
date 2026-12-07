"""Cloud Match players: flight rules, lives, sections and the opponent mirror."""

from vector_drift.data import SHIPS, get_level
from vector_drift.data_models import SectionSpec, multi_section_level
from vector_drift.versus_match import CLEARED, ELIMINATED, FLIGHT, SETUP, Snapshot
from vector_drift.versus_player import OpponentView, VersusPlayer


def make_player(level_id=1, level=None):
    level = level if level is not None else get_level(level_id)
    player = VersusPlayer(level, 0)
    player.bind_ship(SHIPS.get(level.ship_id, SHIPS["ship01"]))
    return player


def fly_until_done(player, frames=3600):
    """Advance the flight until it ends; returns every event seen."""
    events = []
    for _ in range(frames):
        events.extend(player.update(1 / 60))
        if player.phase != FLIGHT:
            break
    return events


def test_an_invalid_formula_blocks_the_launch():
    player = make_player()
    assert player.set_formulas("x+", "0") is False
    assert player.launch() is False
    assert player.phase == SETUP


def test_the_campaign_answer_clears_level_one():
    player = make_player(1)
    assert player.set_formulas("5", "0")
    assert player.launch()
    assert player.phase == FLIGHT
    events = fly_until_done(player)
    assert player.phase == CLEARED
    assert {"kind": "cleared"} in events


def test_a_missed_launch_costs_a_life_and_resets_the_start():
    player = make_player(1)
    level = player.full_level
    player.set_formulas("-1000", "0")     # flung out of the map at once, away from the target
    assert player.launch()
    events = fly_until_done(player)
    assert player.lives == level.lives - 1
    assert player.phase == SETUP
    assert any(event["kind"] == "life_lost" for event in events)
    assert player.launch_pos == tuple(level.start)


def test_running_out_of_lives_eliminates_the_player():
    player = make_player(1)
    player.set_formulas("-1000", "0")
    for _ in range(player.max_lives):
        assert player.launch()
        fly_until_done(player)
    assert player.phase == ELIMINATED
    assert player.lives == 0
    assert player.launch() is False


def test_a_timeout_resumes_from_where_the_ship_stopped():
    player = make_player(1)
    # A spring around (-8, 0): the ship oscillates on the far left of the map
    # for the whole launch time limit, never near the target.
    player.set_formulas("-(x+8)", "-y")
    assert player.launch()
    events = fly_until_done(player)
    assert any(event["kind"] == "life_lost" for event in events)
    assert player.phase == SETUP
    # The ship stopped on the map, so the next launch continues from there,
    # not from the level start.
    assert player.launch_pos != tuple(player.level.start)
    assert abs(player.launch_pos[0]) <= 10.0 and abs(player.launch_pos[1]) <= 7.5
    assert player.launch()
    assert player.flight.trail[0] == player.launch_pos


def test_reaching_a_checkpoint_moves_to_the_next_section_and_restores_a_life():
    sections = (
        SectionSpec(start=(0.0, 0.0), target_center=(2.0, 0.0), target_radius=1.0, time_limit=10.0),
        SectionSpec(start=(0.0, 0.0), target_center=(2.0, 0.0), target_radius=1.0, time_limit=10.0),
    )
    level = multi_section_level(42, "Two screens", "ship01", sections, lives=2)
    player = make_player(level=level)
    player.lives = 1
    player.set_formulas("5", "0")
    assert player.launch()
    events = fly_until_done(player)
    assert {"kind": "checkpoint"} in events
    assert player.section_index == 1
    assert player.lives == 2
    assert player.phase == SETUP
    # The second screen is a new launch from its own start.
    assert player.launch_pos == tuple(player.level.start)
    assert player.launch()
    fly_until_done(player)
    assert player.phase == CLEARED


def test_snapshot_reports_the_local_state():
    player = make_player(1)
    player.set_formulas("5", "0")
    player.launch()
    snap = player.snapshot(match_left=123.0)
    assert snap.seat == 0
    assert snap.phase == FLIGHT
    assert snap.fx == "5" and snap.fy == "0"
    assert snap.lives == player.lives
    assert snap.match_left == 123.0
    assert snap.attempts == 1


def test_opponent_view_mirrors_formulas_and_position():
    level = get_level(1)
    view = OpponentView(level)
    view.apply(Snapshot(seat=1, fx="-y", fy="x", phase=SETUP, x=1.0, y=2.0,
                        lives=3, section=0, attempts=0))
    assert (view.fx_text, view.fy_text) == ("-y", "x")
    assert view.pos == (1.0, 2.0)
    assert view.lives == 3
    assert view.field is not None


def test_opponent_trail_resets_on_a_new_attempt_and_a_new_section():
    level = get_level(1)
    view = OpponentView(level)
    for x in (0.0, 0.5, 1.0):
        view.apply(Snapshot(seat=1, phase=FLIGHT, x=x, y=0.0, attempts=1, section=0))
    assert len(view.trail) == 3
    view.apply(Snapshot(seat=1, phase=FLIGHT, x=1.0, y=0.0, attempts=2, section=0))
    assert len(view.trail) == 1
    view.apply(Snapshot(seat=1, phase=FLIGHT, x=1.0, y=0.0, attempts=2, section=1))
    assert view.trail == [(1.0, 0.0)]   # a new screen restarts the path at the ship


def test_opponent_view_eases_toward_the_reported_position():
    level = get_level(1)
    view = OpponentView(level)
    view.apply(Snapshot(seat=1, phase=SETUP, x=5.0, y=0.0))
    view.update(1.0)
    assert view.pos == (5.0, 0.0)      # setup snaps (not a flight)
    view.apply(Snapshot(seat=1, phase=FLIGHT, x=9.0, y=0.0))
    view.update(0.016)
    assert 5.0 < view.pos[0] < 9.0     # flight glides

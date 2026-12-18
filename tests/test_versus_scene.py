"""LAN Match scene: split layout, editor, roster, ranking and lobby return."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.versus import (RESUME_TIMEOUT_S, UNCLAIMED_TIMEOUT_S,
                                        WATCHDOG_S, VersusScene)
from vector_drift.versus_match import HOST_SEAT, MapChoice, RankEntry

pytestmark = pytest.mark.usefixtures("pygame_display")


class FakeLinkBase:
    def __init__(self):
        self.sent = []
        self.inbox = []
        self.error = None

    def poll(self):
        messages, self.inbox = self.inbox, []
        return messages

    def push(self, message):
        self.inbox.append(message)

    def close(self):
        pass


class FakeGuestLink(FakeLinkBase):
    role = "guest"

    def __init__(self):
        super().__init__()
        self.connected = True

    def send(self, message):
        self.sent.append(message)
        return True

    def close(self):
        self.connected = False


class FakeServerLink(FakeLinkBase):
    role = "host"

    def __init__(self, seats=(1,)):
        super().__init__()
        self._seats = {seat: True for seat in seats}

    def send(self, seat, message):
        self.sent.append((seat, message))
        return True

    def broadcast(self, message, exclude=None):
        self.sent.append(("all", message))
        return len(self._seats)

    def seats(self):
        return tuple(sorted(self._seats))

    def connected(self, seat):
        return self._seats.get(seat, False)

    def drop(self, seat):
        self._seats.pop(seat, None)

    def take_joins(self):
        return []


def manager(preferences=None):
    audio = SimpleNamespace(play=lambda *a, **k: None, set_music=lambda *a, **k: None)
    return SceneManager(audio, preferences=preferences)


def make_scene(seat=HOST_SEAT, now=None, map_choice=None, preferences=None, names=None,
               preview=None):
    link = FakeServerLink() if seat == HOST_SEAT else FakeGuestLink()
    kwargs = {} if now is None else {"now": now}
    if preview is not None:
        kwargs["preview_enabled"] = preview
    scene = VersusScene(manager(preferences), link, map_choice or MapChoice(1), seat,
                        names or {0: "Alice", 1: "Bob"}, **kwargs)
    return scene, link


def draw(scene):
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    return surface


def test_the_match_builds_and_draws():
    scene, _ = make_scene()
    draw(scene)
    assert scene._window.width > 0 and scene.me_pane.height > 0
    assert scene.me_editor.enabled


def test_f2_hides_and_shows_the_opponent_window():
    scene, _ = make_scene()
    assert scene._window_visible
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F2))
    assert not scene._window_visible
    draw(scene)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F2))
    assert scene._window_visible


def test_dragging_the_window_title_bar_moves_it():
    scene, _ = make_scene()
    before = scene._window.topleft
    start = (scene._window.x + 20, scene._window.y + 5)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=start))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION,
                                         pos=(start[0] - 60, start[1] - 40),
                                         buttons=(1, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1,
                                         pos=(start[0] - 60, start[1] - 40)))
    assert scene._window.x < before[0]
    assert scene._window.y < before[1]


def test_typing_updates_the_field_and_goes_on_the_wire():
    scene, link = make_scene(seat=1)
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="5"))
    assert scene.me.fx_text == "5"
    assert any(m.get("type") == "state" and m.get("fx") == "5" for m in link.sent)


def _clear_level_one(scene):
    scene.me_editor.set_lines(["5", "0"], record=False)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    for _ in range(3000):
        scene.update(1 / 60)
        if scene.me.phase == "cleared":
            return
    raise AssertionError("level 1 was not cleared")


def test_clearing_first_keeps_the_match_alive_for_the_others():
    scene, _ = make_scene()
    _clear_level_one(scene)
    assert scene.ranking is None          # the other player is still flying


def test_the_match_ends_when_the_others_are_done():
    scene, link = make_scene()
    _clear_level_one(scene)
    link.inbox.append((1, {"type": "event", "seat": 1, "kind": "left"}))
    scene.update(1 / 60)
    assert scene.ranking is not None
    assert scene.ranking[0].seat == 0
    assert scene.ranking[0].status == "cleared"
    results = [m for target, m in link.sent
               if target == "all" and m.get("type") == "result"]
    assert results
    draw(scene)


def test_a_silent_player_is_timed_out_from_the_start():
    now = [0.0]
    scene, _ = make_scene(now=lambda: now[0])
    now[0] += WATCHDOG_S + 0.1
    scene.update(1 / 60)
    assert 1 in scene.departed         # it never sent a single message


def test_the_watchdog_does_not_drop_guests_after_the_result():
    now = [0.0]
    scene, link = make_scene(now=lambda: now[0])
    _clear_level_one(scene)
    link.inbox.append((1, {"type": "event", "seat": 1, "kind": "cleared",
                          "remaining": 100.0}))
    scene.update(1 / 60)
    assert scene.ranking is not None
    now[0] += WATCHDOG_S + 1.0
    scene.update(1 / 60)
    assert scene.departed == set()          # the result card keeps the roster
    assert link.seats() == (1,)


def test_a_closed_guest_socket_is_still_dropped_after_the_result():
    now = [0.0]
    scene, link = make_scene(now=lambda: now[0])
    _clear_level_one(scene)
    link.inbox.append((1, {"type": "event", "seat": 1, "kind": "cleared",
                          "remaining": 100.0}))
    scene.update(1 / 60)
    assert scene.ranking is not None
    link._seats[1] = False                   # the socket really closed
    scene.update(1 / 60)
    assert 1 in scene.departed


def test_the_last_player_standing_ends_the_match():
    scene, link = make_scene()
    link._seats[1] = False        # the guest's socket closed (seat still listed)
    scene.update(1 / 60)
    assert 1 in scene.departed
    assert scene.ranking is not None
    assert scene.ranking[0].seat == 0


def test_the_guest_mirrors_the_host_and_follows_the_ranking():
    now = [50.0]
    scene, _ = make_scene(seat=1, now=lambda: now[0])
    scene._on_message({"type": "state", "seat": 0, "fx": "2x", "fy": "-y",
                       "phase": "flight", "x": 1.0, "y": 2.0, "heading": 0.1,
                       "lives": 4, "section": 0, "time_left": 7.0, "attempts": 1,
                       "valid": True, "match_left": 240.0})
    assert scene.others[0].fx_text == "2x"
    assert scene._remaining() == pytest.approx(240.0)
    now[0] += 40.0
    assert scene._remaining() == pytest.approx(200.0)
    entry = RankEntry(rank=1, seat=0, name="Alice", status="cleared",
                      clear_time=30.0, lives=3)
    scene._on_message({"type": "result", "reason": "clear",
                       "ranking": [entry.to_dict()]})
    assert scene.ranking is not None
    assert scene.ranking[0].seat == 0
    draw(scene)


def test_a_guest_clock_only_follows_the_host():
    now = [50.0]
    scene, _ = make_scene(seat=1, now=lambda: now[0])
    scene._on_message({"type": "state", "seat": 2, "phase": "flight", "match_left": 5.0})
    assert scene._remaining() == pytest.approx(scene.duration)   # a guest cannot skew it
    scene._on_message({"type": "state", "seat": 0, "phase": "flight", "match_left": 240.0})
    assert scene._remaining() == pytest.approx(240.0)


def test_clicking_your_own_roster_chip_changes_nothing():
    scene, _ = make_scene(names={0: "Alice", 1: "Bob", 2: "Cara"})
    watched = scene.watched
    chips = dict(scene._roster_chips())
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=chips[0].center))
    assert scene.watched == watched


def test_a_player_who_left_is_no_longer_watchable():
    scene, _ = make_scene(names={0: "Alice", 1: "Bob", 2: "Cara"})
    assert scene.watched == 1
    scene._on_message({"type": "event", "seat": 1, "kind": "left"})
    assert 1 not in scene.others
    assert scene.watched == 2


def test_the_menu_shows_the_standing_so_far():
    scene, _ = make_scene(seat=1, names={0: "Alice", 1: "Bob"})
    scene._on_message({"type": "event", "seat": 0, "kind": "cleared", "clear_time": 30.0})
    ranking = scene._provisional_ranking()
    assert ranking[0].seat == 0
    assert ranking[0].status == "cleared"
    assert ranking[0].clear_time == 30.0


def test_a_guest_link_loss_awards_nothing():
    scene, link = make_scene(seat=1)
    link.connected = False
    scene.update(1 / 60)
    assert scene.ranking is None          # the guest never awards itself a win
    assert scene._connection_lost
    draw(scene)                           # the neutral connection-lost card


def test_a_guest_whose_clock_runs_out_gives_up_on_a_missing_result():
    now = [50.0]
    scene, _ = make_scene(seat=1, now=lambda: now[0])
    scene._on_message({"type": "state", "seat": 0, "phase": "flight", "match_left": 0.5})
    now[0] += 1.0
    scene.update(1 / 60)
    assert not scene._connection_lost
    now[0] += 4.0
    scene.update(1 / 60)
    assert scene._connection_lost
    assert scene._lost_reason == "timeout"


def test_enter_launches_and_stops_a_flight():
    scene, _ = make_scene()
    scene.me_editor.set_lines(["5", "0"], record=False)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert scene.me.phase == "flight"
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    scene.update(1 / 60)
    assert scene.me.phase != "flight"


def test_the_run_button_is_drawn_in_the_local_editor_header():
    scene, _ = make_scene()
    assert scene.me_editor.header_rect.contains(scene.run_button.rect)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    enabled = surface.get_at(scene.run_button.rect.center)
    scene.run_button.enabled = False
    scene.draw(surface)
    assert surface.get_at(scene.run_button.rect.center) != enabled


def test_the_roster_switches_the_watched_player():
    scene, _ = make_scene(names={0: "Alice", 1: "Bob", 2: "Cara"})
    assert scene.watched == 1
    chips = dict(scene._roster_chips())
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=chips[2].center))
    assert scene.watched == 2
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F3))
    assert scene.watched == 1


def test_a_mirrored_pane_with_wormholes_and_another_section_draws():
    from vector_drift.data_models import HoleSpec

    scene, _ = make_scene(map_choice=MapChoice(8), names={0: "Alice", 1: "Bob", 2: "Cara"})
    watched = scene.others[scene.watched]
    scene.me.holes = [HoleSpec(black_center=(0.0, 0.0), white_center=(3.0, 2.0), radius=0.5)]
    watched.section = 1                              # the mirror of another screen
    watched.taken = ((0.0, 0.0),)                     # a consumed pickup
    watched.destroyed = ((1.0, 1.0),)                 # a rock their shockwave removed
    draw(scene)


def test_resizing_the_window_with_the_wheel():
    scene, _ = make_scene()
    before = scene._window.w
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=scene._window.center,
                                         rel=(0, 0), buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1))
    assert scene._window.w > before
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-1))
    assert scene._window.w == before


def test_the_window_habit_is_remembered_locally(tmp_path):
    from vector_drift.preferences import GamePreferences

    settings = tmp_path / "settings.json"
    scene, _ = make_scene(preferences=GamePreferences(settings))
    start = (scene._window.x + 20, scene._window.y + 5)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=start))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION,
                                         pos=(start[0] - 60, start[1] + 40),
                                         buttons=(1, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1,
                                         pos=(start[0] - 60, start[1] + 40)))
    pos = scene._window.topleft
    saved = GamePreferences(settings)          # what the next launch reads
    again, _ = make_scene(preferences=saved)
    assert again._window.topleft == pos
    again._toggle_window()                     # shown or hidden is part of it
    assert GamePreferences(settings).versus_window["visible"] is False


def test_rematch_goes_back_to_the_lobby():
    scene, _ = make_scene()
    _clear_level_one(scene)
    scene._on_message({"type": "event", "seat": 1, "kind": "left"})
    scene.update(1 / 60)
    assert scene.ranking is not None
    scene._rematch_clicked()
    lobby = scene.manager.scene
    assert lobby.__class__.__name__ == "VersusLobbyScene"
    assert lobby.mode == "ready"
    assert scene.link is None                 # handed over, not closed


def test_a_guest_returns_to_the_lobby_when_told():
    scene, _ = make_scene(seat=1)
    scene._on_message({"type": "lobby"})
    lobby = scene.manager.scene
    assert lobby.__class__.__name__ == "VersusLobbyScene"
    assert lobby.mode == "ready"


# ---------------------------------------------------------------- migration
def _migrate_state(left_old_host=True):
    return {"duration": 300.0, "remaining": 200.0, "players": [
        {"seat": 0, "name": "Alice", "clear": None, "eliminated": False,
         "left": left_old_host, "lives": 3},
        {"seat": 1, "name": "Bob", "clear": None, "eliminated": False,
         "left": False, "lives": 2},
        {"seat": 2, "name": "Cara", "clear": None, "eliminated": False,
         "left": False, "lives": 4},
    ]}


def make_migrated_host(now, state=None, names=None):
    """Cara (old seat 2) takes the host role over: new seats Alice 1, Bob 2."""
    scene, _ = make_scene(seat=2, now=now,
                          names=names or {0: "Alice", 1: "Bob", 2: "Cara"})
    relay = FakeServerLink(seats=())
    scene._migration_server = relay
    scene._on_migrate({"type": "migrate", "host": 2, "address": "10.0.0.2:47613",
                       "state": state if state is not None else _migrate_state()})
    return scene, relay


def test_a_migration_renumbers_the_seats_and_takes_the_relay():
    scene, relay = make_migrated_host(lambda: 0.0)
    assert scene.is_host and scene.seat == 0
    assert scene.link is relay
    assert scene.names == {0: "Cara", 1: "Alice", 2: "Bob"}
    # The old host left in the handover state: it is not an active player any more.
    assert 1 in scene.departed and 1 in scene.match.left


def test_a_malformed_migration_state_changes_nothing():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0], state={"players": 5})
    assert not scene.is_host
    assert scene.match is None
    assert not scene._migrated
    assert scene.link is not relay         # the relay is still only a listener
    assert scene._migration_server is relay


def test_an_unclaimed_player_is_not_elected_host_and_a_dead_probe_retries():
    now = [0.0]
    state = {"duration": 300.0, "remaining": 200.0, "players": [
        {"seat": 0, "name": "Alice", "left": True, "lives": 3},
        {"seat": 1, "name": "Bob", "left": False, "lives": 2},
        {"seat": 2, "name": "Cara", "left": False, "lives": 4},
        {"seat": 3, "name": "Dan", "left": False, "lives": 5},
    ]}
    scene, relay = make_migrated_host(
        lambda: now[0], state=state,
        names={0: "Alice", 1: "Bob", 2: "Cara", 3: "Dan"})
    assert scene._other_active_seats() == []       # nobody resumed yet
    relay._seats.update({1: True, 3: True})
    scene._on_resume(1, {"type": "resume", "seat_was": 1, "name": "Bob"})
    scene._on_resume(3, {"type": "resume", "seat_was": 3, "name": "Dan"})
    assert scene._other_active_seats() == [2, 3]
    # The first candidate never answers: the handover retries the other one.
    scene._migration = {"seat": 2, "deadline": now[0] - 1.0, "address": None,
                        "tried": set()}
    assert scene._retry_migration() is True
    assert scene._migration["seat"] == 3
    assert any(m.get("type") == "migrate_probe" and m.get("seat") == 3
               for _seat, m in relay.sent)


def test_a_new_host_does_not_watch_the_player_who_left():
    scene, _relay = make_migrated_host(lambda: 0.0)
    assert 1 in scene.departed
    assert scene.watched == 2             # Bob, not the old host


def test_an_unhashable_resume_seat_is_denied():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    relay._seats[1] = True
    scene._on_resume(1, {"type": "resume", "seat_was": []})
    denied = [m for seat, m in relay.sent if seat == 1 and m.get("type") == "resume_denied"]
    assert denied
    assert scene._seat_map == {}


def test_an_unclaimed_connection_is_never_mistaken_for_a_player():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    relay._seats[1] = True                 # connected, but it never sent resume
    scene._on_seat_gone(1)                 # its socket dies
    # Seat 1 is Alice: she may be gone already, but the unclaimed connection
    # must not have been renamed into her (or anyone else).
    assert 2 not in scene.departed         # Bob was not kicked by it
    assert scene._seat_map == {}


def test_a_resume_claims_a_seat_once_and_only_for_a_live_player():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    relay._seats.update({1: True, 3: True})
    scene._on_resume(1, {"type": "resume", "seat_was": 1, "name": "Bob"})
    assert scene._seat_map == {1: 2}
    ok = [m for seat, m in relay.sent if seat == 1 and m.get("type") == "resume_ok"]
    assert ok and ok[0]["seat"] == 2
    # The same identity cannot be claimed twice (from another connection)...
    scene._on_resume(3, {"type": "resume", "seat_was": 1, "name": "Bob"})
    denied = [m for seat, m in relay.sent if seat == 3 and m.get("type") == "resume_denied"]
    assert denied
    # ...and a player already marked left cannot come back as a ghost.
    scene._on_resume(3, {"type": "resume", "seat_was": 0, "name": "Alice"})
    assert [m for seat, m in relay.sent if seat == 3 and m.get("type") == "resume_ok"] == []


def test_the_heard_watchdog_is_keyed_by_connection_not_identity():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    relay._seats[1] = True
    scene._on_resume(1, {"type": "resume", "seat_was": 1, "name": "Bob"})
    scene._on_remote_event({"type": "event", "seat": 2, "kind": "launch"}, from_seat=1)
    assert set(scene._heard) == {1}        # transport 1, never identity 2
    assert 2 not in scene._heard


def test_a_player_who_never_reconnects_times_out():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    assert 2 not in scene.match.left
    now[0] += RESUME_TIMEOUT_S + 0.1
    scene._update_identity_watchdog()
    assert 2 in scene.match.left          # Bob never resumed: declared gone
    assert 2 in scene.departed


def test_an_unclaimed_connection_times_out_without_touching_players():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    relay._seats[3] = True
    scene._unclaimed[3] = now[0]
    now[0] += UNCLAIMED_TIMEOUT_S + 0.1
    scene._update_identity_watchdog()
    assert 3 not in relay.seats()
    assert 3 not in scene.departed


def test_the_new_host_takes_a_resuming_player_over_its_relay():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    relay._seats[1] = True
    relay.inbox.append((1, {"type": "resume", "seat_was": 1, "name": "Bob"}))
    scene.update(1 / 60)
    assert scene._seat_map == {1: 2}
    assert scene._claimed == {0, 2}
    assert [m for seat, m in relay.sent if seat == 1 and m.get("type") == "resume_ok"]


def test_a_dead_unclaimed_connection_is_dropped_without_blaming_a_player():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    relay._seats[3] = True
    scene.update(1 / 60)
    assert 3 in scene._unclaimed            # seen, waiting for its resume
    relay._seats[3] = False
    scene.update(1 / 60)
    assert 3 not in scene._unclaimed
    assert 2 not in scene.departed          # Bob was not renamed into it


def test_a_seat_map_from_a_migrated_lobby_keeps_identities_apart():
    link = FakeServerLink(seats=(1, 2))
    scene = VersusScene(manager(), link, MapChoice(1), HOST_SEAT,
                        {0: "Alice", 1: "Bob"}, seat_map={2: 1})
    assert scene._identity_of(1) is None    # transport 1 is not Bob
    scene._on_seat_gone(1)                  # an unclaimed connection dies
    assert scene.departed == set()
    assert scene.match.left == set()
    assert scene._seat_map == {2: 1}
    assert scene._identity_map == {1: 2}


def test_a_migrated_match_lobby_is_renumbered_even_without_resumes():
    now = [0.0]
    scene, relay = make_migrated_host(lambda: now[0])
    relay._seats[2] = True             # unclaimed connection numbered like Bob's identity
    scene._back_to_lobby(announce=False)
    lobby = scene.manager.scene
    assert lobby.__class__.__name__ == "VersusLobbyScene"
    assert lobby._renumbered          # the handover happened, seat_map or not
    assert lobby._identity_of(2) is None
    assert 2 not in lobby.players      # no phantom player with no connection
    assert lobby._transport_of(2) is None


def test_a_resume_for_a_seat_marked_left_is_refused_on_the_guest():
    now = [0.0]
    scene, _ = make_scene(seat=1, now=lambda: now[0])
    scene._resuming = {"deadline": now[0] + 8.0, "sent": True, "seat_was": 1}
    scene._apply_resume({"seat": 1,
                         "players": [{"seat": 0, "name": "Alice"},
                                     {"seat": 1, "name": "Bob"}],
                         "standing": {"left": [1]}})
    assert scene._connection_lost          # never resumes a ghost
    assert scene._resuming is None


def test_a_denied_resume_stops_waiting():
    now = [0.0]
    scene, link = make_scene(seat=1, now=lambda: now[0])
    scene._resuming = {"deadline": now[0] + 8.0, "sent": True, "seat_was": 1}
    link.inbox.append({"type": "resume_denied"})
    scene._poll_resume()
    assert scene._connection_lost
    assert scene._resuming is None


def test_rematch_carries_the_preview_choice_back_to_the_lobby():
    scene, _ = make_scene(preview=True)
    _clear_level_one(scene)
    scene._on_message({"type": "event", "seat": 1, "kind": "left"})
    scene.update(1 / 60)
    scene._rematch_clicked()
    lobby = scene.manager.scene
    assert lobby.__class__.__name__ == "VersusLobbyScene"
    assert lobby.preview_enabled


# ---------------------------------------------------------------- preview choice
def test_the_migration_state_carries_the_preview_choice():
    scene, _ = make_scene(preview=True)
    assert scene._migration_state()["preview"] is True


def test_a_new_host_keeps_the_preview_choice():
    state = _migrate_state()
    state["preview"] = True
    scene, _relay = make_migrated_host(lambda: 0.0, state=state)
    assert scene.preview_enabled


def test_a_resuming_guest_learns_the_preview_choice():
    now = [0.0]
    scene, _ = make_scene(seat=1, now=lambda: now[0])
    scene._resuming = {"deadline": now[0] + 8.0, "sent": True, "seat_was": 1}
    scene._apply_resume({"seat": 1,
                         "players": [{"seat": 0, "name": "Alice"},
                                     {"seat": 1, "name": "Bob"}],
                         "preview": True})
    assert scene.preview_enabled


def test_opening_the_menu_mid_drag_lets_go_of_the_window():
    # Esc while the title bar is held: the button-up goes to the menu, so the
    # window must not keep following a mouse that is no longer pressed.
    scene, _ = make_scene()
    start = (scene._window.x + 20, scene._window.y + 5)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=start))
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=start))
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert not scene._pause
    before = scene._window.topleft
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(start[0] - 200, start[1] - 100),
                                         rel=(0, 0), buttons=(0, 0, 0)))
    assert scene._window.topleft == before

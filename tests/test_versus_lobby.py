"""LAN Match lobby: nickname, seats, handshake, ready-up and errors."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.versus_lobby import VersusLobbyScene, player_name
from vector_drift.versus_match import HOST_SEAT, MapChoice, PROTOCOL_VERSION

pytestmark = pytest.mark.usefixtures("pygame_display")


@pytest.fixture(autouse=True)
def _clean_community_registry():
    """Keep the session community registry from leaking across tests.

    Picking a community level registers it globally (exactly like playing
    one does).  Without this snapshot the tests would depend on their order.
    """
    from vector_drift import data

    levels = dict(data.COMMUNITY_LEVELS)
    remote = dict(data.COMMUNITY_REMOTE_IDS)
    by_remote = dict(data._COMMUNITY_IDS_BY_REMOTE)
    yield
    data.COMMUNITY_LEVELS.clear()
    data.COMMUNITY_LEVELS.update(levels)
    data.COMMUNITY_REMOTE_IDS.clear()
    data.COMMUNITY_REMOTE_IDS.update(remote)
    data._COMMUNITY_IDS_BY_REMOTE.clear()
    data._COMMUNITY_IDS_BY_REMOTE.update(by_remote)


class FakeGuestLink:
    role = "guest"

    def __init__(self, connected=True, waiting=False):
        self.connected = connected
        self.waiting = waiting
        self.error = None
        self.sent = []
        self.inbox = []

    def send(self, message):
        self.sent.append(message)
        return True

    def poll(self):
        messages, self.inbox = self.inbox, []
        return messages

    def close(self):
        self.connected = False


class FakeServerLink:
    role = "host"

    def __init__(self, seats=(1,)):
        self.error = None
        self.sent = []              # ("all", msg) or (seat, msg)
        self.inbox = []             # (seat, msg)
        self._seats = {seat: True for seat in seats}
        self.joins = []

    def broadcast(self, message, exclude=None):
        self.sent.append(("all", message))
        return len(self._seats)

    def send(self, seat, message):
        self.sent.append((seat, message))
        return True

    def poll(self):
        messages, self.inbox = self.inbox, []
        return messages

    def seats(self):
        return tuple(sorted(self._seats))

    def connected(self, seat):
        return self._seats.get(seat, False)

    def drop(self, seat):
        self._seats.pop(seat, None)

    def take_joins(self):
        joins, self.joins = self.joins, []
        return joins

    def close(self):
        self._seats.clear()


def manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, set_music=lambda *a, **k: None)
    return SceneManager(audio)


def make_lobby(mode="choose", nickname="Alice"):
    mgr = manager()
    scene = VersusLobbyScene(mgr)
    mgr.switch(scene)
    scene.nick_input.set_text(nickname)
    if mode == "host":
        scene.seat = HOST_SEAT
        scene.mode = "host"
        scene.players = {HOST_SEAT: {"name": nickname, "ready": False}}
        scene.peer = FakeServerLink()
    elif mode == "join":
        scene.seat = None
        scene.mode = "join"
        scene.peer = FakeGuestLink()
    elif mode == "ready":
        scene.seat = 1
        scene.mode = "ready"
        scene.players = {0: {"name": "Alice", "ready": False},
                         1: {"name": nickname, "ready": False}}
        scene.peer = FakeGuestLink()
    return scene


def test_hosting_needs_a_nickname():
    scene = make_lobby(nickname="")
    scene._start_hosting()
    assert scene.mode == "choose"
    assert scene.peer is None


def test_the_host_welcomes_a_joining_player():
    scene = make_lobby("host")
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION, "name": "Bob"},
                      seat=1)
    welcomes = [message for target, message in scene.peer.sent
                if target == 1 and message.get("type") == "welcome"]
    assert welcomes
    assert welcomes[0]["seat"] == 1
    assert welcomes[0]["map"] == scene.map_choice.to_dict()
    assert scene.mode == "ready"
    assert scene.players[1]["name"] == "Bob"


def test_a_second_guest_joins_the_same_match():
    scene = make_lobby("host")
    scene.peer._seats[2] = True
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION, "name": "Bob"}, seat=1)
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION, "name": "Cara"}, seat=2)
    assert sorted(scene.players) == [0, 1, 2]
    assert scene.players[2]["name"] == "Cara"


def test_a_version_mismatch_is_refused():
    scene = make_lobby("host")
    scene._on_message({"type": "join", "protocol": 99, "name": "Bob"}, seat=1)
    assert scene.players.get(1) is None


def test_the_guest_introduces_itself_exactly_once():
    scene = make_lobby("join")
    scene.update(1 / 60)
    scene.update(1 / 60)
    joins = [m for m in scene.peer.sent if m.get("type") == "join"]
    assert len(joins) == 1
    assert joins[0]["name"] == "Alice"
    assert joins[0]["protocol"] == PROTOCOL_VERSION


def test_the_guest_follows_the_welcome():
    scene = make_lobby("join")
    scene._on_message({"type": "welcome", "protocol": PROTOCOL_VERSION, "seat": 2,
                       "name": "Alice", "map": {"level_id": 3, "seed": None,
                                                "daily_day": None},
                       "players": [{"seat": 0, "name": "Alice", "ready": False},
                                   {"seat": 2, "name": "Bob", "ready": False}]})
    assert scene.mode == "ready"
    assert scene.seat == 2
    assert scene.map_choice == MapChoice(3)
    assert scene.players[0]["name"] == "Alice"


def test_the_host_map_changes_and_is_announced():
    scene = make_lobby("host")
    scene.players = {}
    before = scene.map_choice.level_id
    scene._cycle_map(1)
    assert scene.map_choice.level_id != before
    assert scene.peer.sent[-1][1]["type"] == "map"


def test_a_guest_panel_follows_the_hosts_generated_map():
    from vector_drift.level_presets import RANDOM_HARD_LEVEL_ID, RANDOM_LEVEL_ID

    scene = make_lobby("join")
    hard = {"level_id": RANDOM_HARD_LEVEL_ID, "seed": 7, "daily_day": None,
            "random": {"templates": [0], "sections": 2, "time_limit": 9.0}}
    scene._on_message({"type": "welcome", "protocol": PROTOCOL_VERSION, "seat": 2,
                       "name": "Alice", "map": hard, "players": []})
    assert scene.random_level_id == RANDOM_HARD_LEVEL_ID
    assert scene.random_settings["time_limit"] == 9.0
    scene._on_message({"type": "map", "map": {"level_id": RANDOM_LEVEL_ID,
                                             "seed": 8, "daily_day": None}})
    assert scene.random_level_id == RANDOM_LEVEL_ID
    assert scene.map_choice.level_id == RANDOM_LEVEL_ID


def test_everyone_ready_starts_the_match():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": False}}
    scene._on_message({"type": "ready", "ready": True}, seat=1)
    assert scene.peer is None
    assert scene.manager.scene.__class__.__name__ == "VersusScene"


def test_one_player_is_not_enough_to_start():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True}}
    scene._maybe_start()
    assert scene.peer is not None


def test_a_start_with_an_unknown_map_never_opens_a_match():
    scene = make_lobby("ready")
    link = scene.peer
    scene._on_message({"type": "start", "map": {"level_id": 987654}, "duration": 300})
    assert scene.manager.scene is scene     # still the lobby, on the same map
    assert scene.error
    assert not link.connected              # the mismatched link is closed


def test_a_start_before_the_welcome_is_ignored():
    scene = make_lobby("join")
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300})
    assert scene.manager.scene is scene
    assert scene.seat is None


def test_a_guest_cannot_rewrite_the_hosts_lobby():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._on_message({"type": "players",
                       "players": [{"seat": 0, "name": "Hacked", "ready": True}]}, seat=1)
    assert scene.players[0]["name"] == "Alice"
    before = scene.map_choice
    scene._on_message({"type": "map", "map": {"level_id": 3}}, seat=1)
    assert scene.map_choice == before


def test_a_waiting_guest_link_is_not_torn_down():
    scene = make_lobby("join")
    scene.peer = FakeGuestLink(connected=False, waiting=True)
    scene.update(1 / 60)
    assert scene.peer is not None
    scene.peer.waiting = False
    scene.update(1 / 60)
    assert scene.peer is None


def test_the_host_can_change_the_match_time():
    scene = make_lobby("host")
    scene.players = {}
    before = scene.duration
    scene._cycle_duration(1)
    assert scene.duration == before + 30
    assert scene.peer.sent[-1][1]["type"] == "duration"
    scene._cycle_duration(-1)
    assert scene.duration == before


def test_the_guest_follows_the_match_time():
    scene = make_lobby("join")
    scene._on_message({"type": "duration", "duration": 120.0}, seat=0)
    assert scene.duration == 120.0


def test_leaving_the_room_keeps_the_join_screen():
    scene = make_lobby("ready")
    scene._leave_room()
    assert scene.mode == "join"
    assert scene.peer is None
    assert scene.seat is None


def test_a_player_level_travels_as_a_snapshot():
    import json
    from dataclasses import replace

    from vector_drift.data import get_level
    from vector_drift.versus_match import MAX_MESSAGE_BYTES, load_level, selectable_map_choices

    level = replace(get_level(1), id=1000, name="My Level")
    choices = selectable_map_choices(SimpleNamespace(custom_levels=[level]))
    custom = next(c for c in choices if c.level_id == 1000 and c.snapshot is not None)
    assert custom.label == "My Level"
    assert len(json.dumps(custom.to_dict())) < MAX_MESSAGE_BYTES
    built = load_level(custom)
    assert built.id == -1                    # a neutral id, never a local level
    assert built.name == "My Level"


def test_a_leaving_guest_is_removed_and_the_others_are_told():
    scene = make_lobby("host")
    scene.mode = "ready"
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": False}}
    scene.peer._seats[1] = False
    before = len(scene.peer.sent)
    scene.update(1 / 60)
    assert 1 not in scene.players
    assert any(m.get("type") == "players" for _t, m in scene.peer.sent[before:])


def test_player_name_starts_from_the_profile():
    assert player_name(SimpleNamespace(display_name=None)) == ""
    assert player_name(SimpleNamespace(display_name="Ada")) == "Ada"
    assert player_name(SimpleNamespace(display_name="Ada",
                                       versus_nickname="The Architect")) == "The Architect"


def test_the_lobby_draws_every_mode():
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    for mode in ("choose", "join", "host", "ready"):
        scene = make_lobby(mode)
        scene.draw(surface)
        scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(10, 10)))
        scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))


# ---------------------------------------------------------------- identities
def test_a_new_connection_never_overwrites_a_migrated_player():
    scene = make_lobby("host")
    scene.seat_map = {2: 1}                 # transport 2 is Bob (identity 1)
    scene._identity_map = {1: 2}
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": False}}
    scene.peer._seats.update({1: True, 2: True})
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION,
                       "name": "Cara"}, seat=1)       # a new TCP connection
    assert scene.players[1]["name"] == "Bob"          # Bob keeps his seat
    assert scene.players[2]["name"] == "Cara"         # Cara gets a free one
    welcomes = [m for target, m in scene.peer.sent
                if target == 1 and m.get("type") == "welcome"]
    assert welcomes and welcomes[0]["seat"] == 2
    # Now Bob's connection drops: only Bob is removed (Cara and Alice stay).
    scene.peer._seats[2] = False
    scene.update(1 / 60)
    assert 1 not in scene.players
    assert 0 in scene.players and 2 in scene.players


def test_an_unclaimed_connection_leaving_does_not_remove_a_player():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": False}}
    scene._pending[2] = 0.0               # connected, never introduced itself
    scene.peer._seats[2] = False
    scene.update(1 / 60)
    assert 1 in scene.players


# ---------------------------------------------------------------- start
class FlakyServerLink(FakeServerLink):
    def __init__(self, seats=(1,), failing=()):
        super().__init__(seats)
        self.failing = set(failing)

    def send(self, seat, message):
        if seat in self.failing:
            return False
        return super().send(seat, message)


def test_a_partial_start_is_rolled_back():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": True},
                     2: {"name": "Cara", "ready": True}}
    scene.peer = FlakyServerLink(seats=(1, 2), failing={2})
    scene._host_start()
    assert scene.manager.scene is scene          # no half-started match
    assert scene.error
    assert not scene._started
    to_bob = [m for target, m in scene.peer.sent if target == 1]
    assert to_bob[0]["type"] == "start"
    assert to_bob[-1]["type"] == "lobby"          # told to come back


def test_a_start_refuses_connections_that_never_joined():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": True}}
    peer = scene.peer
    peer._seats[2] = True                  # connected, but it never introduced itself
    scene._pending[2] = 0.0
    scene._host_start()
    assert 2 not in peer.seats()           # refused before the match opened
    assert scene.manager.scene.__class__.__name__ == "VersusScene"


def test_a_guest_waits_one_poll_batch_before_opening_the_match():
    scene = make_lobby("ready")
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300,
                       "players": [{"seat": 0, "name": "Alice", "ready": True},
                                   {"seat": 1, "name": "Alice", "ready": True}]})
    assert scene._start_pending
    scene.update(1 / 60)
    assert scene.manager.scene.__class__.__name__ == "VersusScene"


def test_a_refused_start_cancels_the_pending_one():
    scene = make_lobby("ready")
    players = [{"seat": 0, "name": "Alice", "ready": True},
               {"seat": 1, "name": "Alice", "ready": True}]
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300,
                       "players": players})
    assert scene._start_pending
    scene._on_message({"type": "start", "map": {"level_id": 987654}, "duration": 300})
    assert not scene._start_pending
    scene.update(1 / 60)
    assert scene.manager.scene is scene
    assert scene.error


def test_a_rolled_back_start_keeps_the_guest_in_the_lobby():
    scene = make_lobby("ready")
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300,
                       "players": [{"seat": 0, "name": "Alice", "ready": True},
                                   {"seat": 1, "name": "Alice", "ready": True}]})
    scene._on_message({"type": "lobby",
                       "players": [{"seat": 0, "name": "Alice", "ready": False},
                                   {"seat": 1, "name": "Alice", "ready": False}]})
    scene.update(1 / 60)
    assert scene.manager.scene is scene
    assert scene.mode == "ready"
    assert not scene._start_pending


def test_a_start_waits_for_a_reconnecting_player():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": True}}
    scene.peer = FakeServerLink(seats=())         # Bob has no connection
    scene._host_start()
    assert scene.manager.scene is scene
    assert scene.error
    assert not scene._started


def test_a_silent_connection_never_removes_a_migrated_player():
    scene = make_lobby("host")
    scene.seat_map = {2: 1}                 # transport 2 is Bob (identity 1)
    scene._identity_map = {1: 2}
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": False}}
    scene.peer._seats.update({1: True, 2: True})
    scene._pending[1] = 0.0                 # an old silent connection
    scene.update(1 / 60)                   # its join timeout fires
    assert 1 in scene.players              # Bob is not renamed into it
    assert scene.seat_map == {2: 1}
    assert scene._identity_map == {1: 2}


def test_an_unclaimed_connection_cannot_ready_a_player():
    scene = VersusLobbyScene(manager(), peer=FakeServerLink(seats=(1, 2, 3)),
                             seat=0, names={0: "Alice", 1: "Bob", 2: "Cara"},
                             seat_map={1: 2, 3: 1})
    scene._on_message({"type": "ready", "ready": True}, seat=2)   # transport 2 owns nobody
    assert scene.players[2]["ready"] is False
    scene._on_message({"type": "ready", "ready": True}, seat=3)   # transport 3 is Bob
    assert scene.players[1]["ready"] is True


def test_a_failed_match_open_sends_the_guests_back(monkeypatch):
    from vector_drift.scenes import versus as versus_module

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(versus_module, "VersusScene", boom)
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": True}}
    scene._host_start()
    assert scene.manager.scene is scene
    assert scene.peer is not None
    assert not scene._started
    to_bob = [m for target, m in scene.peer.sent if target == 1]
    assert to_bob[0]["type"] == "start"
    assert to_bob[-1]["type"] == "lobby"      # told to come back


def test_a_lobby_message_before_the_welcome_is_ignored():
    scene = make_lobby("join")             # seat is None
    scene._on_message({"type": "lobby", "players": [{"seat": 0, "name": "Alice"}]})
    assert scene.seat is None
    assert None not in scene.players
    assert scene.mode == "join"
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def test_an_oversized_map_is_not_sent():
    scene = make_lobby("host")
    before = scene.map_choice
    big = MapChoice(1000, snapshot={"name": "x" * 70000})
    assert scene._select_map_choice(big) is False
    assert scene.map_choice == before
    assert scene.error == "This map is too big to send"


def test_the_ready_screen_leaves_room_for_the_error_and_the_button():
    from vector_drift.config import px

    scene = make_lobby("ready")
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert scene.time_prev_button.rect.bottom <= scene.card.y + px(250)
    # A 15 px line is about 21 px tall: the whole line stays above the button.
    assert scene.card.y + px(374) + px(21) < scene.ready_button.rect.top


# ---------------------------------------------------------------- preview choice
def test_the_host_can_toggle_the_trajectory_preview():
    scene = make_lobby("host")
    scene.players = {}
    assert not scene.preview_enabled
    scene._toggle_preview()
    assert scene.preview_enabled
    assert scene.peer.sent[-1][1] == {"type": "preview", "enabled": True}
    scene._toggle_preview()
    assert not scene.preview_enabled


def test_clicking_the_preview_button_toggles_it():
    scene = make_lobby("host")
    scene.mode = "ready"
    scene.players = {}
    rect = scene.preview_button.rect
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
    assert scene.preview_enabled
    assert any(m.get("type") == "preview" for _target, m in scene.peer.sent)


def test_a_guest_cannot_toggle_the_preview():
    scene = make_lobby("ready")               # seat 1, the guest
    scene._toggle_preview()
    assert not scene.preview_enabled
    assert not any(m.get("type") == "preview" for m in scene.peer.sent)


def test_the_preview_is_locked_once_someone_is_ready():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": True}}
    scene._toggle_preview()
    assert not scene.preview_enabled


def test_the_guest_follows_the_preview_choice():
    scene = make_lobby("join")
    scene._on_message({"type": "preview", "enabled": True})
    assert scene.preview_enabled
    scene._on_message({"type": "preview", "enabled": "false"})   # not a real no
    assert not scene.preview_enabled


def test_the_welcome_and_start_carry_the_preview():
    host = make_lobby("host")
    host.preview_enabled = True
    host._on_message({"type": "join", "protocol": PROTOCOL_VERSION, "name": "Bob"}, seat=1)
    welcome = next(m for target, m in host.peer.sent
                   if target == 1 and m.get("type") == "welcome")
    assert welcome["preview"] is True
    host.players = {0: {"name": "Alice", "ready": True},
                    1: {"name": "Bob", "ready": True}}
    peer = FakeServerLink()
    host.peer = peer
    host._host_start()
    start = next(m for _target, m in peer.sent if m.get("type") == "start")
    assert start["preview"] is True


def test_the_guest_reads_the_preview_from_the_welcome():
    scene = make_lobby("join")
    scene._on_message({"type": "welcome", "protocol": PROTOCOL_VERSION, "seat": 2,
                       "map": {"level_id": 1}, "duration": 300, "preview": True,
                       "players": [{"seat": 0, "name": "Alice", "ready": False}]})
    assert scene.preview_enabled


def test_the_preview_button_is_the_hosts_to_click():
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    host = make_lobby("host")
    host.mode = "ready"
    host.players = {}
    host._draw_preview_choice(surface)
    assert host.preview_button.enabled
    guest = make_lobby("ready")
    guest._draw_preview_choice(surface)
    assert not guest.preview_button.enabled


def test_the_guest_reads_the_preview_from_the_start():
    scene = make_lobby("ready")
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300,
                       "preview": True,
                       "players": [{"seat": 0, "name": "Alice", "ready": True},
                                   {"seat": 1, "name": "Bob", "ready": True}]})
    assert scene.preview_enabled
    scene.update(1 / 60)
    match = scene.manager.scene
    assert match.__class__.__name__ == "VersusScene"
    assert match.preview_enabled


# ---------------------------------------------------------------- match time
def test_the_welcome_carries_the_match_time():
    scene = make_lobby("host")
    scene.duration = 123.0
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION,
                       "name": "Bob"}, seat=1)
    welcome = next(m for target, m in scene.peer.sent
                   if target == 1 and m.get("type") == "welcome")
    assert welcome["duration"] == 123.0


@pytest.mark.parametrize("value", [float("inf"), float("nan"), "soon", None])
def test_a_bad_match_time_from_the_wire_is_ignored(value):
    scene = make_lobby("join")
    scene._join_sent = True
    before = scene.duration
    scene._on_message({"type": "welcome", "protocol": PROTOCOL_VERSION, "seat": 2,
                       "map": {"level_id": 1}, "duration": value,
                       "players": [{"seat": 0, "name": "Alice", "ready": False}]})
    assert scene.duration == before


def test_the_host_can_switch_to_random_and_tune_it():
    from vector_drift.level_presets import RANDOM_LEVEL_ID, get_preset

    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._select_category("random")
    assert scene.map_choice.level_id == RANDOM_LEVEL_ID
    assert scene.map_choice.random_settings
    before = scene.map_choice.random_settings["time_limit"]
    scene._step_random_param("time_limit", 1)
    assert scene.map_choice.random_settings["time_limit"] == before + 1
    for index in range(1, len(get_preset(scene.random_level_id).templates)):
        scene._toggle_template(index)
    assert scene.map_choice.random_settings["templates"] == [0]
    scene._toggle_template(0)             # the last template cannot be removed
    assert scene.map_choice.random_settings["templates"] == [0]
    # The tuning is on the wire with the map, so every machine builds it.
    last_map = [m for target, m in scene.peer.sent if m.get("type") == "map"][-1]
    assert last_map["map"]["random"] == scene.map_choice.random_settings
    assert MapChoice.from_dict(last_map["map"]) == scene.map_choice


def test_each_random_card_keeps_its_own_tuning():
    """Switching cards loads the other card's tuning; it does not leak or reset."""
    from vector_drift.level_presets import RANDOM_HARD_LEVEL_ID, RANDOM_LEVEL_ID

    def card(level_id):
        return next(c for c in scene.map_categories["random"] if c.level_id == level_id)

    scene = make_lobby("host")
    scene.players = {}
    scene._select_category("random")
    assert scene.random_level_id == RANDOM_LEVEL_ID
    scene._step_random_param("time_limit", 1)
    easy_limit = scene.random_settings["time_limit"]
    scene._select_map_choice(card(RANDOM_HARD_LEVEL_ID))
    assert scene.random_level_id == RANDOM_HARD_LEVEL_ID
    assert scene.random_settings["time_limit"] != easy_limit   # its own defaults
    hard_limit = scene.random_settings["time_limit"]
    scene._step_random_param("time_limit", 1)
    scene._select_map_choice(card(RANDOM_LEVEL_ID))
    assert scene.random_level_id == RANDOM_LEVEL_ID
    assert scene.random_settings["time_limit"] == easy_limit   # restored
    scene._select_map_choice(card(RANDOM_HARD_LEVEL_ID))
    assert scene.random_settings["time_limit"] == hard_limit + 1


def test_the_map_categories_group_every_source(monkeypatch):
    from dataclasses import replace

    from vector_drift import data
    from vector_drift.data import get_level

    scene = make_lobby("host")
    mine = replace(get_level(1), id=1000, name="Mine")
    scene.session.custom_levels = [mine]
    community = replace(get_level(1), id=-77, name="Theirs")
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {-77: community})
    scene._rebuild_maps()
    assert set(scene.map_categories) == {"fixed", "random", "custom", "community"}
    assert any(choice.level_id == 1000 for choice in scene.map_categories["custom"])
    assert any(choice.level_id == -77 for choice in scene.map_categories["community"])
    assert any(choice.level_id == 999 for choice in scene.map_categories["random"])
    assert any(choice.level_id == 998 for choice in scene.map_categories["random"])


def test_a_community_level_can_be_selected_as_the_map(monkeypatch):
    """The Community category is a real map source, not just a label."""
    from dataclasses import replace

    from vector_drift import data
    from vector_drift.account import community as community_module
    from vector_drift.data import get_level
    from vector_drift.versus_match import load_level

    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_success([]))
    scene = make_lobby("host")
    scene.players = {}
    community = replace(get_level(1), id=-77, name="Theirs")
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {-77: community})
    scene._rebuild_maps()
    scene._select_category("community")
    # The category opens the Community page itself for browsing.
    assert scene.community_picker is not None
    # Picking a card on that page is what selects the map.
    assert scene._pick_community_map(-77)
    assert scene.map_choice.level_id == -77
    assert scene.map_choice.snapshot is not None
    # Everyone rebuilds the map from the snapshot that travels with it.
    assert load_level(scene.map_choice).name == "Theirs"


def test_the_map_picker_draws_and_lists_clicks(monkeypatch):
    from vector_drift.account import community as community_module

    # The picker refreshes the community category from the cloud; keep the
    # test offline with an empty answer.
    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_success([]))
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    assert scene.picker_open
    scene._select_category("random")
    scene.draw(surface)
    actions = {action[0] for action, _rect in scene._picker_hits}
    assert "template" in actions and "param" in actions
    for category in ("fixed", "custom", "community"):
        scene._select_category(category)
        scene._close_community_picker()   # the grid behind the hosted page
        scene.draw(surface)


def _capture_map_cards(monkeypatch):
    """Every draw_level_card call made by the picker, as (info, spec, kwargs)."""
    from vector_drift.scenes import community_browser as browser_module

    captured = []
    original = browser_module.draw_level_card

    def spy(surface, rect, info, spec, **kwargs):
        captured.append((info, spec, kwargs))
        return original(surface, rect, info, spec, **kwargs)

    monkeypatch.setattr(browser_module, "draw_level_card", spy)
    return captured


def _open_picker_offline(scene, monkeypatch):
    """Open the picker with the community refresh answered by no one."""
    from vector_drift.account import community as community_module

    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: None)
    scene._open_picker()


def test_the_map_picker_shows_community_cards_with_their_row_data(monkeypatch):
    """A community map is drawn as the same card as on the Community page."""
    from dataclasses import replace

    from vector_drift import data
    from vector_drift.data import get_level

    level = replace(get_level(1), id=-77, name="Theirs")
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {-77: level})
    monkeypatch.setattr(data, "COMMUNITY_ROWS", {-77: {
        "id": "row-77", "user_id": "u2", "uploader_name": "Bob",
        "level_name": "Theirs", "created_at": "2026-12-01T10:00:00Z",
        "level_data": data.custom_level_to_snapshot(level),
        "play_count": 7, "clear_count": 2, "clear_players": ["a", "b"],
        "favorite_count": 4, "rating_count": 2, "rating_total": 9}})
    captured = _capture_map_cards(monkeypatch)
    scene = make_lobby("host")
    scene.players = {}
    _open_picker_offline(scene, monkeypatch)
    scene._select_category("community")
    scene._close_community_picker()      # the grid behind the hosted page
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    info, spec, kwargs = captured[0]
    assert info.uploader == "Bob"
    assert info.play_count == 7 and info.favorite_count == 4
    assert kwargs["show_engagement"] is True
    assert spec is not None             # the thumbnail is built from the map


def test_a_fixed_map_card_has_no_engagement_counters(monkeypatch):
    captured = _capture_map_cards(monkeypatch)
    scene = make_lobby("host")
    scene.players = {}
    _open_picker_offline(scene, monkeypatch)
    scene._select_category("fixed")
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    info, spec, kwargs = captured[0]
    assert kwargs["show_engagement"] is False
    assert spec is not None             # fixed levels preview at once


def test_clicking_a_map_card_selects_that_map(monkeypatch):
    from dataclasses import replace

    from vector_drift import data
    from vector_drift.data import get_level

    levels = {-(77 + index): replace(get_level(1 + index), id=-(77 + index),
                                    name=f"Theirs {index}")
              for index in range(2)}
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", levels)
    scene = make_lobby("host")
    scene.players = {}
    _open_picker_offline(scene, monkeypatch)
    scene._select_category("community")
    scene._close_community_picker()      # the grid behind the hosted page
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    cards = [rect for action, rect in scene._picker_hits if action[0] == "select"]
    assert len(cards) == 2
    target = scene.map_categories["community"][1]
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=cards[1].center))
    assert scene.map_choice == target
    sent = [message for _seat, message in scene.peer.sent if message.get("type") == "map"]
    assert sent and sent[-1]["map"]["level_id"] == target.level_id


def test_the_picker_layout_keeps_cards_clear_of_the_controls(monkeypatch):
    from dataclasses import replace

    from vector_drift import data
    from vector_drift.data import get_level

    monkeypatch.setattr(data, "COMMUNITY_LEVELS",
                        {-77: replace(get_level(2), id=-77, name="Theirs")})
    scene = make_lobby("host")
    scene.players = {}
    scene.session.custom_levels = [replace(get_level(1), id=1000, name="Mine")]
    _open_picker_offline(scene, monkeypatch)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    for category in ("fixed", "random", "custom", "community"):
        scene._select_category(category)
        scene._close_community_picker()  # the grid behind the hosted page
        scene.draw(surface)
        cards = [rect for action, rect in scene._picker_hits if action[0] == "select"]
        assert cards, category
        for rect in cards:
            assert scene.picker_card.contains(rect)
            assert not rect.colliderect(scene.picker_done.rect)
        for index, first in enumerate(cards):
            for second in cards[index + 1:]:
                assert not first.colliderect(second)


def test_the_picker_card_geometry_matches_the_community_page():
    """The shared card renderer assumes exactly the Community card size."""
    from vector_drift.scenes import community_browser as browser_module
    from vector_drift.scenes import versus_lobby as vl

    assert (vl.PICKER_CARD_W, vl.PICKER_CARD_H) == (browser_module._CARD_W,
                                                   browser_module._CARD_H)


def test_the_picker_pages_through_community_cards(monkeypatch):
    from dataclasses import replace

    from vector_drift import data
    from vector_drift.data import get_level

    levels = {-(200 + index): replace(get_level(1 + index % 12), id=-(200 + index),
                                     name=f"Theirs {index}")
              for index in range(9)}
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", levels)
    scene = make_lobby("host")
    scene.players = {}
    _open_picker_offline(scene, monkeypatch)
    scene._select_category("community")
    scene._close_community_picker()      # the grid behind the hosted page
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    # The next-page arrow turns the page...
    next_rect = next(rect for action, rect in scene._picker_hits if action == ("page", 1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=next_rect.center))
    assert scene._picker_page == 1
    # ...and so does the wheel (back, then forward again).
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, y=1))
    assert scene._picker_page == 0
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, y=-1))
    scene.draw(surface)
    assert scene._picker_page == 1
    rect = next(rect for action, rect in scene._picker_hits
                if action == ("select", 8))
    target = scene.map_categories["community"][8]
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=rect.center))
    assert scene.map_choice == target
    # Switching away and back keeps the selected map's page in view.
    scene._select_category("fixed")
    scene._select_category("community")
    assert scene._picker_page == 1


def test_daily_and_random_cards_hide_the_layout_line(monkeypatch):
    captured = _capture_map_cards(monkeypatch)
    scene = make_lobby("host")
    scene.players = {}
    _open_picker_offline(scene, monkeypatch)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene._select_category("random")
    scene.draw(surface)
    assert captured[0][2]["show_layout"] is False
    captured.clear()
    scene._select_category("fixed")
    choices = scene.map_categories["fixed"]
    daily_index = next(index for index, choice in enumerate(choices)
                       if choice.level_id == config.DAILY_LEVEL_ID)
    scene._picker_page = daily_index // scene._picker_per_page
    scene.draw(surface)
    daily = [entry for entry in captured if str(entry[0].name).startswith("Daily")]
    assert daily and daily[0][2]["show_layout"] is False


def test_the_map_labels_are_translated(monkeypatch, tmp_path):
    from vector_drift import i18n
    from vector_drift.versus_match import MapChoice

    prefs = i18n.LanguagePreferences(tmp_path / "settings.json",
                                     system_locale=lambda: "zh_TW")
    monkeypatch.setattr(i18n, "_preferences", prefs)
    scene = make_lobby("host")
    assert scene._map_uploader(MapChoice(1)) == i18n.t("Built-in")
    assert scene._map_uploader(MapChoice(1)) != "Built-in"
    daily = MapChoice(config.DAILY_LEVEL_ID, daily_day="2026-12-09")
    expected = i18n.translate("Daily 2026-12-09")
    assert expected != "Daily 2026-12-09"      # the pattern really translates it
    assert scene._map_card_info(daily, None).name == expected


def test_tuning_a_random_map_refreshes_its_card(monkeypatch):
    captured = _capture_map_cards(monkeypatch)
    scene = make_lobby("host")
    scene.players = {}
    _open_picker_offline(scene, monkeypatch)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))

    def card_name():
        # The card of the generated map the tuning belongs to (there are two).
        return next(info.name for info, _spec, _kwargs in captured
                    if info.row_id == str(scene.random_level_id))

    scene._select_category("random")
    scene.draw(surface)
    before = card_name()
    value = float(scene.random_settings["time_limit"])
    captured.clear()
    scene._step_random_param("time_limit", 1)
    scene.draw(surface)
    after = card_name()
    assert before != after
    assert f"{value:.0f}" in before and f"{value + 1:.0f}" in after


def test_map_spec_counts_sum_over_sections():
    from vector_drift.data import LevelSpec, ObstacleSpec, PickupSpec, SectionSpec

    section = SectionSpec(
        start=(-7.0, 0.0), target_center=(7.0, 0.0), target_radius=1.0, time_limit=9.0,
        obstacles=(ObstacleSpec(center=(0.0, 0.0), radius=0.5),),
        pickups=(PickupSpec(center=(1.0, 0.0), radius=0.45, kind="life"),))
    spec = LevelSpec(id=1000, name="Multi", start=(-7.0, 0.0), target_center=(7.0, 0.0),
                     target_radius=1.0, ship_id="ship01", time_limit=10.0,
                     sections=(section, section))
    assert VersusLobbyScene._spec_counts(spec) == (9.0, 2, 2)
    assert VersusLobbyScene._spec_counts(None) == (0.0, 0, 0)


def test_a_cloud_refresh_keeps_the_page_on_the_selected_map(monkeypatch):
    from vector_drift import data

    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {})
    rows = [{"id": f"refresh-{index}", "user_id": "u2", "uploader_name": "Bob",
             "level_name": f"Fresh {index}", "created_at": "2026-01-01T00:00:00Z",
             "level_data": {"name": f"Fresh {index}", "start": [-7.0, 0.0],
                            "target_center": [7.0, 0.0], "target_radius": 1.0,
                            "time_limit": 10.0}}
            for index in range(9)]
    scene = make_lobby("host")
    scene.players = {}
    _open_picker_offline(scene, monkeypatch)
    data.register_downloaded_community_levels(rows)
    scene.map_category = "community"
    scene._rebuild_maps()
    scene.map_choice = scene.map_categories["community"][8]
    scene._picker_page = 0
    scene._picker_hits = [("stale", pygame.Rect(0, 0, 1, 1))]
    scene._community_rows = rows
    scene._community_fetch = "loaded"
    scene._apply_community_rows()
    choices = scene.map_categories["community"]
    assert scene._picker_page == choices.index(scene.map_choice) // scene._picker_per_page
    assert scene._picker_hits == []


def test_opening_the_picker_refreshes_community_levels_from_the_cloud(monkeypatch):
    """LAN Match refreshes the community maps instead of trusting the cache."""
    from vector_drift import data
    from vector_drift.account import community as community_module

    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {})
    row = {"id": "remote-fresh-1", "user_id": "u2", "uploader_name": "Bob",
           "level_name": "Fresh", "created_at": "2026-01-01T00:00:00Z",
           "level_data": {"name": "Fresh", "start": [-7.0, 0.0],
                          "target_center": [7.0, 0.0], "target_radius": 1.0,
                          "time_limit": 10.0}}
    calls = []

    def fetch(on_success=None, on_error=None):
        calls.append(True)
        if on_success:
            on_success([row])

    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    assert calls                        # the cloud was asked, cache or not
    level_id = data.community_level_id("remote-fresh-1")
    # The callback only stashes the rows; the main thread applies them.
    assert level_id not in data.COMMUNITY_LEVELS
    scene.update(1 / 60)
    assert any(choice.level_id == level_id
               for choice in scene.map_categories["community"])
    # A later open refreshes again instead of reusing the first answer.
    scene._open_picker()
    assert len(calls) == 2


def test_the_picker_shows_while_community_levels_load(monkeypatch):
    from vector_drift.account import community as community_module

    calls = []
    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: calls.append(True))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    scene.map_category = "community"
    assert scene._community_status_text() == "Refreshing community levels…"
    scene._open_picker()                # still in flight: no second request
    assert calls == [True]


def test_a_failed_cloud_refresh_keeps_the_downloaded_community_levels(monkeypatch):
    from vector_drift import data
    from vector_drift.account import community as community_module
    from vector_drift.data import get_level

    cached = get_level(1)
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {-77: cached})
    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_error(RuntimeError("offline")))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    scene.map_category = "community"
    assert any(choice.level_id == -77 for choice in scene.map_categories["community"])
    assert scene._community_status_text() == "Could not refresh community levels"


# --------------------------------------------- the hosted Community page
def _community_rows(count=3):
    """Raw public rows, as the Community fetch returns them."""
    return [{"id": f"row-{index}", "user_id": "u2", "uploader_name": "Bob",
             "level_name": f"Map {index}", "created_at": f"2026-01-0{index + 1}T00:00:00Z",
             "level_data": {"name": f"Map {index}", "start": [-7.0, 0.0],
                            "target_center": [7.0, 0.0], "target_radius": 1.0,
                            "time_limit": 10.0}}
            for index in range(count)]


def _open_community_picker(monkeypatch, rows=None):
    """A hosting lobby with the Community page open over its picker."""
    from vector_drift.account import community as community_module

    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_success(
                            _community_rows() if rows is None else rows))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    scene._select_category("community")
    return scene, scene.community_picker


def test_the_community_category_opens_the_community_page(monkeypatch):
    """Picking a community map shows the Community page itself, not a copy."""
    from vector_drift.scenes.community_levels import CommunityLevelsScene
    from vector_drift.scenes.versus_community_picker import VersusCommunityPickerScene

    scene, page = _open_community_picker(monkeypatch)
    assert isinstance(page, VersusCommunityPickerScene)
    assert isinstance(page, CommunityLevelsScene)
    # The whole browsing experience is there: search fields, sort, filters.
    assert page.name_input is not None and page.uploader_input is not None
    assert page.sort_menu is not None and page.sort_dir_button is not None
    assert page.min_plays_input is not None
    assert page.pickup_button is not None


def test_the_community_picker_searches_and_sorts_like_the_page(monkeypatch):
    scene, page = _open_community_picker(monkeypatch)
    page.name_input.set_text("Map 2")
    page._on_filter_changed()
    page._rebuild()
    # The exact match leads the fuzzy result, as on the Community page.
    assert page._filtered[0][1].name == "Map 2"
    # Clearing the search shows every level again, reordered by the sort.
    page.name_input.clear()
    page._on_filter_changed()
    page.sort_key = "oldest"
    page.descending = False
    page._rebuild()
    assert [info.name for _row, info in page._filtered] == ["Map 0", "Map 1", "Map 2"]


def test_picking_a_card_on_the_community_page_selects_the_lan_map(monkeypatch):
    from vector_drift import data

    scene, page = _open_community_picker(monkeypatch)
    row = _community_rows()[1]
    page._primary_action(row)
    assert scene.community_picker is None       # back to the lobby picker
    level_id = data.community_level_id(row["id"])
    assert scene.map_choice.level_id == level_id
    assert scene.map_choice.snapshot is not None
    assert scene.map_choice.label == "Map 1"
    sent = [message for _seat, message in scene.peer.sent if message.get("type") == "map"]
    assert sent and sent[-1]["map"]["level_id"] == level_id


def test_back_from_the_community_page_returns_to_the_picker(monkeypatch):
    scene, page = _open_community_picker(monkeypatch)
    page._go_back()
    assert scene.community_picker is None
    assert scene.picker_open


def test_escape_leaves_the_community_page_for_the_picker(monkeypatch):
    scene, _page = _open_community_picker(monkeypatch)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    assert scene.community_picker is None


def test_the_functions_tab_is_disabled_while_picking_a_map(monkeypatch):
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    _scene, page = _open_community_picker(monkeypatch)
    page.draw(surface)
    assert page.kind == "levels"
    assert not page.tab_functions.enabled
    # A real click on the tab is ignored: the map picker stays on Levels.
    event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=page.tab_functions.rect.center)
    assert page.tab_functions.handle_event(event) == "disabled"
    page.handle_event(event)
    assert page.kind == "levels"


def test_the_picker_search_never_overwrites_the_community_page_state(monkeypatch):
    from vector_drift.account import community as community_module

    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_success(_community_rows()))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene.session.community_state = {"levels": {"name_query": "kept"}}
    scene._open_picker()
    scene._select_category("community")
    page = scene.community_picker
    # Restoring the picker's own state never touched the page's state.
    assert scene.session.community_state == {"levels": {"name_query": "kept"}}
    page.name_input.set_text("picker only")
    page._on_filter_changed()
    assert scene.session.community_state == {"levels": {"name_query": "kept"}}
    assert scene._community_picker_state["levels"]["name_query"] == "picker only"


def test_the_picker_keeps_its_search_and_sort_across_reopens(monkeypatch):
    """Restoring a saved search must not overwrite it with half a state."""
    scene, page = _open_community_picker(monkeypatch)
    page.name_input.set_text("Map")
    page.sort_key = "oldest"
    page.descending = False
    page._on_filter_changed()
    page._go_back()
    scene._select_category("community")
    again = scene.community_picker
    assert again.name_input.text == "Map"
    assert again.sort_key == "oldest"
    assert again.descending is False
    # The restore itself is not a user edit: reopening again keeps it.
    again._go_back()
    scene._select_category("community")
    third = scene.community_picker
    assert third.name_input.text == "Map"
    assert third.sort_key == "oldest"
    assert third.descending is False


def test_a_community_map_too_big_for_the_wire_keeps_the_page_open(monkeypatch):
    scene, page = _open_community_picker(monkeypatch)
    before = scene.map_choice
    monkeypatch.setattr(scene, "_map_fits", lambda choice: False)
    page._primary_action(_community_rows()[1])
    assert scene.community_picker is page      # stayed on the page
    assert scene.map_choice == before          # the map did not change
    assert "too big" in page.status


def test_the_back_button_returns_to_the_picker(monkeypatch):
    scene, page = _open_community_picker(monkeypatch)
    page.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                        pos=page.back_button.rect.center))
    assert scene.community_picker is None


def test_cached_community_levels_stay_browsable_offline(monkeypatch):
    """LAN Match works offline: the session's levels outlive a failed refresh."""
    from vector_drift import data
    from vector_drift.account import community as community_module

    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_error(RuntimeError("offline")))
    data.register_downloaded_community_levels(_community_rows())
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    scene._select_category("community")
    page = scene.community_picker
    # The fetch thread only asked for the fallback: the main thread applies it.
    assert page.levels == []
    page.update(1 / 60)
    page._rebuild()
    assert [info.name for _row, info in page._filtered] == ["Map 2", "Map 1", "Map 0"]
    assert "offline" in page.status


def test_a_click_on_the_hosted_page_never_reaches_the_picker(monkeypatch):
    scene, page = _open_community_picker(monkeypatch)
    picker_events = []
    monkeypatch.setattr(scene, "_picker_event", lambda event: picker_events.append(event))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                         pos=page.back_button.rect.center))
    assert scene.community_picker is None      # the page's Back was handled
    assert picker_events == []                 # and the picker underneath saw nothing


def test_an_invalid_row_on_the_community_page_is_reported_not_raised(monkeypatch):
    scene, page = _open_community_picker(monkeypatch)
    page._primary_action({"id": "broken", "level_data": {"name": "Broken"}})
    assert scene.community_picker is page      # stayed on the page
    assert "Invalid level data" in page.status
    # A row that is not even an object is reported the same way.
    page._primary_action("not a row")
    assert scene.community_picker is page
    assert "Invalid level data" in page.status


def test_reopening_the_picker_with_community_selected_shows_the_page(monkeypatch):
    from vector_drift.account import community as community_module

    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_success([]))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    scene._select_category("community")
    scene._close_community_picker()
    scene.picker_open = False
    scene._open_picker()
    assert scene.community_picker is not None


def test_escape_with_the_sort_menu_open_only_closes_the_menu(monkeypatch):
    scene, page = _open_community_picker(monkeypatch)
    page.sort_menu.open = True
    page.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    assert scene.community_picker is page      # the page stayed
    assert not page.sort_menu.open            # only the menu closed


@pytest.mark.parametrize("kind", ["start", "welcome"])
def test_map_fits_checks_the_start_and_welcome_messages(monkeypatch, kind):
    """A map that fits the map message but not start/welcome is rejected."""
    from vector_drift import versus_match

    original = versus_match.encode_message

    def fake(message):
        if message.get("type") == kind:
            raise ValueError("protocol message too long")
        return original(message)

    monkeypatch.setattr(versus_match, "encode_message", fake)
    scene = make_lobby("host")
    # The map message alone fits; the messages carrying the roster do not.
    original({"type": "map", "map": scene.map_choice.to_dict()})
    assert scene._map_fits(scene.map_choice) is False

"""Cloud Match scene: split layout, editor, roster, ranking and lobby return."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.versus import VersusScene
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


def manager(preferences=None):
    audio = SimpleNamespace(play=lambda *a, **k: None, set_music=lambda *a, **k: None)
    return SceneManager(audio, preferences=preferences)


def make_scene(seat=HOST_SEAT, now=None, map_choice=None, preferences=None, names=None):
    link = FakeServerLink() if seat == HOST_SEAT else FakeGuestLink()
    kwargs = {} if now is None else {"now": now}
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

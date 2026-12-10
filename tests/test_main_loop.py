"""The frame loop in main.py."""

import pygame

import main


class _FakeClock:
    def tick(self, fps):
        return 16


class _FakeDisplay:
    def __init__(self):
        self.canvas = object()
        self.presents = 0

    def event(self, event):
        return event

    def present(self):
        self.presents += 1


class _FakeManager:
    """Mimics SceneManager: QUIT quits, and touching the scene after that is a bug."""

    def __init__(self):
        self.running = True
        self.calls = []

    def handle_event(self, event):
        self.calls.append("event")
        if event.type == pygame.QUIT:
            self.quit()

    def quit(self):
        self.calls.append("quit")
        self.running = False

    def update(self, dt):
        self.calls.append("update")
        if not self.running:
            raise RuntimeError("the scene was used after quit")

    def draw(self, surface):
        self.calls.append("draw")


def _events(monkeypatch, *frames):
    """Feed pygame.event.get one event list per frame, in order."""
    frames = iter(frames)
    monkeypatch.setattr(pygame.event, "get", lambda: next(frames))


def test_quit_event_ends_the_loop_without_an_extra_frame(monkeypatch):
    # On QUIT the scene is already exited; updating or drawing it again can
    # raise, and the error path would then quit (save_progress + on_exit) a
    # second time.
    _events(monkeypatch, [pygame.event.Event(pygame.QUIT)])

    manager, display = _FakeManager(), _FakeDisplay()
    main.run_loop(manager, display, _FakeClock(), 60)

    assert manager.calls == ["event", "quit"]
    assert display.presents == 0


def test_a_normal_frame_still_updates_draws_and_presents(monkeypatch):
    _events(monkeypatch,
            [pygame.event.Event(pygame.NOEVENT)],
            [pygame.event.Event(pygame.QUIT)])

    manager, display = _FakeManager(), _FakeDisplay()
    main.run_loop(manager, display, _FakeClock(), 60)

    assert manager.calls == ["event", "update", "draw", "event", "quit"]
    assert display.presents == 1


def test_focus_gain_still_detaches_the_ime(monkeypatch):
    from vector_drift import desktop

    calls = []
    monkeypatch.setattr(desktop, "disable_ime", lambda: calls.append("ime"))
    _events(monkeypatch,
            [pygame.event.Event(pygame.WINDOWFOCUSGAINED)],
            [pygame.event.Event(pygame.QUIT)])

    main.run_loop(_FakeManager(), _FakeDisplay(), _FakeClock(), 60)

    assert calls == ["ime"]


def test_an_error_in_a_frame_still_quits_exactly_once(monkeypatch):
    _events(monkeypatch, [])

    class _BrokenManager(_FakeManager):
        def update(self, dt):
            self.calls.append("update")
            raise RuntimeError("boom")

    manager, display = _BrokenManager(), _FakeDisplay()
    main.run_loop(manager, display, _FakeClock(), 60)

    assert manager.calls == ["update", "quit"]
    assert display.presents == 0

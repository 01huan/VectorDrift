"""LAN Match transport: real loopback sockets, seats, clean shutdown, bad input."""

import socket
import threading
import time

import pytest

from vector_drift import versus_net
from vector_drift.versus_net import VersusGuest, VersusServer, parse_address


def wait_until(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def drain(messages, timeout=5.0):
    """Collect from a poll() function until something arrives (or the timeout)."""
    got = []
    end = time.monotonic() + timeout
    while time.monotonic() < end and not got:
        got.extend(messages())
        if not got:
            time.sleep(0.01)
    return got


@pytest.fixture
def pair():
    server = VersusServer(port=0, max_players=4)
    guest = VersusGuest("127.0.0.1", server.port, timeout=5.0)
    assert wait_until(lambda: server.seats() and guest.connected)
    yield server, guest
    guest.close()
    server.close()


def test_local_ip_is_a_usable_string():
    ip = versus_net.local_ip()
    assert isinstance(ip, str) and ip.count(".") == 3


@pytest.mark.parametrize("text, expected", [
    ("192.168.1.5", ("192.168.1.5", 47613)),
    ("192.168.1.5:5000", ("192.168.1.5", 5000)),
    (" 10.0.0.2 ", ("10.0.0.2", 47613)),
    ("[::1]:5000", ("::1", 5000)),
])
def test_parse_address(text, expected):
    assert parse_address(text) == expected


@pytest.mark.parametrize("text", ["", "host:abc", "host:0", "host:70000", ":5000", "[::1"])
def test_parse_address_rejects_bad_input(text):
    with pytest.raises(ValueError):
        parse_address(text)


def test_messages_travel_both_ways_over_a_real_socket(pair):
    server, guest = pair
    seat = server.seats()[0]
    assert server.send(seat, {"type": "welcome", "name": "host"})
    assert guest.send({"type": "join", "name": "guest"})
    assert drain(guest.poll)[0] == {"type": "welcome", "name": "host"}
    assert drain(server.poll)[0] == (seat, {"type": "join", "name": "guest"})


def test_closing_one_side_is_seen_by_the_other(pair):
    server, guest = pair
    seat = server.seats()[0]
    guest.close()
    assert wait_until(lambda: not server.connected(seat))
    assert server.send(seat, {"type": "late"}) is False


def test_two_guests_get_their_own_seats():
    server = VersusServer(port=0)
    first = VersusGuest("127.0.0.1", server.port)
    assert wait_until(lambda: server.seats() == (1,) and first.connected)
    second = VersusGuest("127.0.0.1", server.port)
    try:
        assert wait_until(lambda: server.seats() == (1, 2) and second.connected)
        assert server.send(2, {"type": "hello", "to": 2})
        assert server.send(1, {"type": "hello", "to": 1})
        assert drain(first.poll)[0]["to"] == 1
        assert drain(second.poll)[0]["to"] == 2
        # A freed seat is reused by the next player.
        server.drop(1)
        third = VersusGuest("127.0.0.1", server.port)
        try:
            assert wait_until(lambda: server.seats() == (1, 2) and third.connected)
        finally:
            third.close()
    finally:
        first.close()
        second.close()
        server.close()


def test_a_host_can_own_its_port_only_once():
    first = VersusServer(port=0)
    try:
        second = VersusServer(port=first.port)
        assert second.error
        assert not second.waiting
    finally:
        first.close()


def test_a_guest_reports_a_refused_connection():
    server = VersusServer(port=0)
    port = server.port
    server.close()
    guest = VersusGuest("127.0.0.1", port, timeout=2.0)
    try:
        assert wait_until(lambda: guest.error is not None)
        assert not guest.connected
    finally:
        guest.close()


@pytest.mark.parametrize("host", ["\x00", "\ud800"])
def test_a_guest_reports_an_unusable_host_address(host):
    guest = VersusGuest(host, 47613, timeout=1.0)
    try:
        assert wait_until(lambda: guest.error is not None)
        assert not guest.waiting
        assert not guest.connected
    finally:
        guest.close()


def test_garbage_and_oversized_lines_do_not_crash_the_link(pair):
    server, guest = pair
    seat = server.seats()[0]
    # A non-JSON line is dropped, a good one after it still arrives.
    guest._link._sock.sendall(b"this is not json\n")
    guest._link._sock.sendall(b'{"type": "ok"}\n')
    assert drain(server.poll) == [(seat, {"type": "ok"})]


def test_an_oversized_line_closes_the_link(pair):
    from vector_drift.versus_match import MAX_MESSAGE_BYTES

    server, guest = pair
    seat = server.seats()[0]
    guest._link._sock.sendall(b"x" * (MAX_MESSAGE_BYTES + 10) + b"\n")
    assert wait_until(lambda: not server.connected(seat))


def test_a_full_server_tells_the_extra_player():
    server = VersusServer(port=0, max_players=2)
    first = VersusGuest("127.0.0.1", server.port)
    assert wait_until(lambda: server.seats() == (1,) and first.connected)
    second = VersusGuest("127.0.0.1", server.port)
    try:
        messages = drain(second.poll)
        assert messages and messages[0].get("error") == "full"
    finally:
        first.close()
        second.close()
        server.close()


class _GatedLock:
    """A lock wrapper that parks one thread at its next acquire.

    Used to force the exact interleaving "accept() returned, close() ran,
    only then the accept loop takes the lock" without any sleeps.
    """

    def __init__(self, inner, thread):
        self._inner = inner
        self._thread = thread
        self.reached = threading.Event()
        self.released = threading.Event()

    def acquire(self, *args):
        if threading.current_thread() is self._thread and not self.reached.is_set():
            self.reached.set()
            self.released.wait(5.0)
        return self._inner.acquire(*args)

    def release(self):
        return self._inner.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc_info):
        self.release()


def test_a_connection_accepted_while_closing_is_closed_not_leaked():
    server = VersusServer(port=0, max_players=4)
    gate = _GatedLock(server._lock, server._thread)
    server._lock = gate
    client = socket.create_connection(("127.0.0.1", server.port), timeout=5.0)
    try:
        # The accept loop accepted the connection and is about to take the
        # lock; keep it parked there while close() finishes.
        assert gate.reached.wait(5.0), "the accept loop never reached the lock"
        server.close()
        gate.released.set()
        server._thread.join(5.0)
        assert not server._thread.is_alive()

        # No link may survive the close, and the accepted socket is closed.
        assert server.seats() == ()
        client.settimeout(5.0)
        try:
            data = client.recv(1)
        except ConnectionResetError:
            data = b""              # a reset also means the server closed its side
        assert data == b""
    finally:
        gate.released.set()
        client.close()
        server.close()


def test_a_flooded_inbox_is_bounded_and_fails_the_link(monkeypatch):
    from vector_drift.versus_match import encode_message

    monkeypatch.setattr(versus_net.LineLink, "INBOX_LIMIT", 3)
    ours, theirs = socket.socketpair()
    link = versus_net.LineLink(ours)
    try:
        for i in range(50):
            try:
                theirs.sendall(encode_message({"type": "spam", "n": i}))
            except OSError:
                break           # the link already failed and closed its side
        assert wait_until(lambda: not link.connected)
        assert link.error is not None
        assert link._inbox.qsize() <= 3
    finally:
        link.close()
        theirs.close()


def test_a_small_inbox_still_carries_polled_traffic(monkeypatch):
    from vector_drift.versus_match import encode_message

    monkeypatch.setattr(versus_net.LineLink, "INBOX_LIMIT", 4)
    ours, theirs = socket.socketpair()
    link = versus_net.LineLink(ours)
    try:
        for i in range(10):
            theirs.sendall(encode_message({"type": "tick", "n": i}))
            assert drain(link.poll) == [{"type": "tick", "n": i}]
        assert link.connected
    finally:
        link.close()
        theirs.close()

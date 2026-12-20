"""TCP link for LAN Match: the LAN transport behind the versus screens.

One player hosts (the game listens on ``config.VERSUS_PORT``), the others
join by IP address - up to ``config.VERSUS_MAX_PLAYERS`` in one match.  The
host owns one link per guest (a star: guests talk to the host, the host
relays), and every link speaks the same line protocol: one JSON message per
line, encoded and validated by :mod:`vector_drift.versus_match`.

Correctness rules this module keeps:

* the frame loop never blocks on the network - sockets live on background
  threads and the game only polls queues;
* a broken link can never crash a match - every socket error becomes an
  ``error`` string and ``connected`` turns False;
* closing is idempotent and shuts the socket down first, so the reader and
  accept threads leave promptly instead of lingering;
* a socket that connects while its owner is closing is closed at once, never
  leaked with a reader thread attached.

Every background thread is a daemon with a bounded lifetime (a pending
connect is capped by its timeout even where the OS will not unblock it).

The host and the guests expose the same small vocabulary - ``error``,
``send``/``poll`` (host: per seat), ``connected``, ``waiting``, ``close`` -
so the lobby and the match scene do not care which one they hold.
"""

from __future__ import annotations

import queue
import socket
import sys
import threading
import time

from . import config
from .versus_match import MAX_MESSAGE_BYTES, decode_message, encode_message

RECV_BYTES = 4096


def local_ip():
    """This machine's LAN IPv4 address, as the other players should type it.

    A UDP socket connected to a public address only asks the routing table
    which interface would be used - no packet is sent.  Falls back to the
    host name, then to localhost, when the machine has no route.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            ip = probe.getsockname()[0]
            if ip and not ip.startswith("0."):
                return ip
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip:
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def parse_address(text, default_port=None):
    """(host, port) from "192.168.1.5", "192.168.1.5:5000" or "[::1]:5000".

    Raises ValueError for an empty host or a port that is not 1-65535.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("no address")
    port = default_port if default_port is not None else config.VERSUS_PORT
    host = text
    if text.startswith("["):
        end = text.find("]")
        if end < 0:
            raise ValueError("bad address")
        host = text[1:end]
        rest = text[end + 1:]
        if not rest.startswith(":"):
            # A bracketed IPv6 host comes with its port: [::1]:5000.  Without
            # one the text is ambiguous, not an address (the tests hold this
            # too).
            raise ValueError("bad address")
        port = rest[1:]
    elif text.count(":") == 1:
        host, port = text.split(":", 1)
    try:
        port = int(port)
    except (TypeError, ValueError):
        raise ValueError("bad port") from None
    if not host:
        raise ValueError("no host")
    if not 1 <= port <= 65535:
        raise ValueError("bad port")
    return host, port


def _close_socket(sock):
    """Shut a socket down and close it, ignoring the error when it already is."""
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass


class LineLink:
    """One connected socket: reader and writer threads around it.

    Incoming messages are queued for :meth:`poll`, outgoing ones for the
    writer thread: the game thread is never blocked by the network, even when
    a peer stops reading and the TCP buffers fill up.
    """

    OUTBOX_LIMIT = 512          # queued messages; a peer this far behind is dead
    INBOX_LIMIT = 512           # queued messages; a peer this far ahead is flooding

    def __init__(self, sock):
        self._sock = sock
        self._inbox = queue.Queue(maxsize=self.INBOX_LIMIT)
        self._outbox = queue.Queue(maxsize=self.OUTBOX_LIMIT)
        self._closed = threading.Event()
        self.error = None
        self._reader = threading.Thread(target=self._read_loop, name="versus-reader",
                                        daemon=True)
        self._writer = threading.Thread(target=self._write_loop, name="versus-writer",
                                        daemon=True)
        self._reader.start()
        self._writer.start()

    # --- state ---------------------------------------------------------------
    @property
    def connected(self):
        return not self._closed.is_set()

    @property
    def closed(self):
        return self._closed.is_set()

    def _fail(self, message):
        """Remember the first error; a later one is only a consequence."""
        if self.error is None:
            self.error = message
        self._closed.set()

    # --- io ------------------------------------------------------------------
    def send(self, message):
        """Queue one protocol message; False when it could not be queued."""
        if not self.connected:
            return False
        try:
            data = encode_message(message)
        except (TypeError, ValueError):
            return False
        try:
            self._outbox.put_nowait(data)
            return True
        except queue.Full:
            self._fail("Connection lost (the other side stopped reading)")
            self._shutdown()
            return False

    def _write_loop(self):
        """Send queued messages off the game thread."""
        try:
            while not self._closed.is_set():
                data = self._outbox.get()
                if data is None:
                    return
                self._sock.sendall(data)
        except OSError as exc:
            if not self._closed.is_set():
                self._fail(f"Connection lost ({exc})")
        finally:
            self._closed.set()
            self._shutdown()

    def poll(self):
        """Every message received since the last poll, in order."""
        messages = []
        while True:
            try:
                messages.append(self._inbox.get_nowait())
            except queue.Empty:
                return messages

    def flush(self, timeout=0.5):
        """Wait (briefly) until the queued messages went out.

        Used before a deliberate close (a migration handover) so the last
        message is delivered instead of being cut by the shutdown.
        """
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._outbox.empty():
                time.sleep(0.03)        # let the writer finish the last sendall
                return True
            time.sleep(0.005)
        return False

    def _read_loop(self):
        buffer = b""
        try:
            while not self._closed.is_set():
                chunk = self._sock.recv(RECV_BYTES)
                if not chunk:
                    break                       # the other side closed
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if len(line) > MAX_MESSAGE_BYTES:
                        self._fail("Protocol error: message too long")
                        return
                    message = decode_message(line)
                    if message is not None:
                        try:
                            self._inbox.put_nowait(message)
                        except queue.Full:
                            self._fail("Protocol error: too many queued messages")
                            return
                if len(buffer) > MAX_MESSAGE_BYTES:
                    self._fail("Protocol error: message too long")
                    break
        except OSError as exc:
            if not self._closed.is_set():
                self._fail(f"Connection lost ({exc})")
        finally:
            self._closed.set()
            self._shutdown()

    def _shutdown(self):
        """Shut the socket down (idempotent): unblocks recv/send in every thread."""
        _close_socket(self._sock)
        # Wake the writer if it is waiting for a message: it only checks
        # _closed after get() returns, so it would wait forever otherwise (a
        # peer that just closed its side, a protocol error).
        try:
            self._outbox.put_nowait(None)
        except queue.Full:
            pass

    def close(self):
        """Close now (idempotent): both threads exit on the shutdown."""
        self._closed.set()
        try:
            self._outbox.put_nowait(None)
        except queue.Full:
            pass
        self._shutdown()
        for thread in (self._reader, self._writer):
            if thread is not threading.current_thread():
                thread.join(timeout=0.5)


class VersusServer:
    """The hosting side: one listener and one link per guest seat.

    Seat 0 is the host itself (no link); guests take the lowest free seat,
    so a player who leaves frees their seat for a newcomer.
    """

    role = "host"

    def __init__(self, port=config.VERSUS_PORT, max_players=config.VERSUS_MAX_PLAYERS):
        self.error = None
        self._links = {}                 # seat -> LineLink
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._joins = queue.Queue()
        self.max_players = max(2, int(max_players))
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if sys.platform == "win32":
                # SO_REUSEADDR on Windows lets two sockets bind one port:
                # exclusive use makes a second host fail loudly instead.
                self._server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._server.bind(("0.0.0.0", int(port)))
            self._server.listen(max(1, self.max_players - 1))
        except OSError as exc:
            self._server.close()
            self.error = f"Could not host on port {port} ({exc})"
            self._closed.set()
            self.port = int(port)
            return
        self.port = self._server.getsockname()[1]
        self._thread = threading.Thread(target=self._accept_loop, name="versus-host",
                                        daemon=True)
        self._thread.start()

    def _accept_loop(self):
        while not self._closed.is_set():
            try:
                sock, _addr = self._server.accept()
            except OSError as exc:
                if not self._closed.is_set():
                    self.error = f"Could not accept a connection ({exc})"
                return
            with self._lock:
                if self._closed.is_set():
                    # close() may have run between accept() and this lock:
                    # re-check under it, so the link is never inserted after
                    # close() already cleared the table.
                    _close_socket(sock)
                    return
                free = [s for s in range(1, self.max_players) if s not in self._links]
                if not free:
                    # Tell the extra player why, then refuse.
                    try:
                        sock.sendall(encode_message({"type": "error", "error": "full"}))
                    except OSError:
                        pass
                    _close_socket(sock)
                    continue
                seat = free[0]
                self._links[seat] = LineLink(sock)
            self._joins.put(seat)

    # --- seats ---------------------------------------------------------------
    def take_joins(self):
        """Seats whose link was just established (the lobby greets them).

        A seat that was already dropped since is skipped: its queued join
        must not resurrect a player who is gone.
        """
        seats = []
        while True:
            try:
                seat = self._joins.get_nowait()
            except queue.Empty:
                break
            if self.connected(seat) and seat not in seats:
                seats.append(seat)
        return sorted(seats)

    def seats(self):
        with self._lock:
            return tuple(sorted(self._links))

    def connected(self, seat):
        with self._lock:
            link = self._links.get(seat)
        return link is not None and link.connected

    @property
    def waiting(self):
        """True while the listener still takes players (not closed, not full)."""
        with self._lock:
            full = len(self._links) >= self.max_players - 1
        return not self._closed.is_set() and not full

    # --- io ------------------------------------------------------------------
    def poll(self):
        """[(seat, message)] from every guest, seat by seat then in arrival order."""
        with self._lock:
            links = dict(self._links)
        messages = []
        for seat, link in sorted(links.items()):
            for message in link.poll():
                messages.append((seat, message))
        return messages

    def send(self, seat, message):
        with self._lock:
            link = self._links.get(seat)
        return link.send(message) if link is not None else False

    def broadcast(self, message, exclude=None):
        """Send to every guest but ``exclude``; returns how many got it."""
        sent = 0
        for seat in self.seats():
            if seat != exclude and self.send(seat, message):
                sent += 1
        return sent

    def flush(self, timeout=0.5):
        """Wait (briefly) until every guest got its queued messages."""
        with self._lock:
            links = list(self._links.values())
        for link in links:
            link.flush(timeout)

    def drop(self, seat):
        """Close and forget one guest's link (it left or was lost)."""
        with self._lock:
            link = self._links.pop(seat, None)
        if link is not None:
            link.close()

    def close(self):
        self._closed.set()
        _close_socket(self._server)
        with self._lock:
            links = list(self._links.values())
            self._links.clear()
        for link in links:
            link.close()


class VersusGuest:
    """The joining side: connects to a host address and owns that link."""

    role = "guest"

    def __init__(self, host, port=config.VERSUS_PORT, timeout=config.VERSUS_CONNECT_TIMEOUT):
        self.error = None
        self._link = None
        self._sock = None
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._address = (str(host), int(port))
        self._timeout = timeout
        self._thread = threading.Thread(target=self._connect_loop, name="versus-guest",
                                        daemon=True)
        self._thread.start()

    def _connect_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        with self._lock:
            if self._closed.is_set():
                sock.close()
                return
            self._sock = sock
        try:
            sock.settimeout(self._timeout)
            sock.connect(self._address)
        except (OSError, TypeError, ValueError, UnicodeError) as exc:
            # A NUL byte or a lone surrogate in the host name is not an
            # OSError: the thread must still report it instead of dying.
            if not self._closed.is_set():
                self.error = f"Could not connect to {self._address[0]}:{self._address[1]} ({exc})"
            _close_socket(sock)
            return
        if self._closed.is_set():
            _close_socket(sock)
            return
        try:
            sock.settimeout(None)
        except OSError:
            pass
        link = LineLink(sock)
        with self._lock:
            if self._closed.is_set():
                link.close()                # closed while we were connecting
                return
            self._link = link

    @property
    def connected(self):
        return self._link is not None and self._link.connected

    @property
    def waiting(self):
        """True until the connection attempt finishes (or fails)."""
        return self._link is None and self.error is None and not self._closed.is_set()

    def send(self, message):
        return self._link.send(message) if self._link is not None else False

    def poll(self):
        return self._link.poll() if self._link is not None else []

    def flush(self, timeout=0.5):
        """Wait (briefly) until the queued messages went out."""
        link = self._link
        return link.flush(timeout) if link is not None else True

    def close(self):
        self._closed.set()
        with self._lock:
            sock, link = self._sock, self._link
        _close_socket(sock)          # unblocks a pending connect where the OS allows
        if link is not None:
            link.close()


__all__ = ["local_ip", "parse_address", "LineLink", "VersusServer", "VersusGuest"]

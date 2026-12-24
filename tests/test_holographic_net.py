"""The socket handle the network stages keep (issue #26): a request's connection writes its socket into the
request's holder as soon as ``connect()`` returns, and ``cut()`` ends the read the caller has stopped waiting for.
No provider here — the opener, a holder and one local server are the whole subject; the provider-level behaviour is
the drip tests in the rerank and embeddings files. What a cut leaves is asserted by CATEGORY, not by type: the
maintainer asked (#26) to accept both ConnectionAbortedError (Windows) and RemoteDisconnected / BadStatusLine where
a shutdown reads as EOF, and the Windows CI added a fourth — a cut that lands while the request is still going out
is `URLError(BrokenPipeError(10058))`. Where the shutdown lands and which OS it runs on decides the type; that the
read ENDS with the caller's deadline is the property. Both tests therefore wait for the server to have the whole
request and cut from the read phase only — not because production always cuts after the send (the maintainer's
note: the deadline can arrive during a slow send or a handshake; the category above covers that case too), but
because a cut mid-send measures a different signal than the header read these tests are about. The last six tests are two sets: the gaps of the review — cancellation that arrives before the socket, the CONNECT read inside
super().connect(), and the fd moving into the SSLSocket at the wrap — and the proxy gap (a Windows
gateway, 2026-12-04): the opener urllib builds reads the proxies once and keeps them for its life, so a loopback
address was sent to a proxy that has since been switched off; the stages' opener leaves it out, and every other
host keeps the proxy.
"""

from __future__ import annotations

import http.client
import json
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from hermes_plugin_holographic import net

_CERT = Path(__file__).parent / "fixtures" / "tls_cert.pem"
_KEY = Path(__file__).parent / "fixtures" / "tls_key.pem"


class _Server:
    """One connection per request: reads it, then answers as the mode dictates. ``stall`` never answers, ``drip``
    sends the response one byte every *drip* seconds — each read succeeds on its own (drip < the socket timeout),
    so the reader never times out and only a cut ends it; at 0.2 s the status line is still arriving at the 0.5 s
    deadline, so the shutdown reads as an unfinished line (BadStatusLine / RemoteDisconnected), not as a clean
    EOF. ``answer`` replies at once."""

    def __init__(self, mode: str, drip: float = 0.2):
        self.mode = mode
        self.drip = drip
        self.note: OSError | None = None  # what a cut left on this side: recorded, never swallowed
        self.stop = threading.Event()
        self.received = threading.Event()  # the whole request body is read: the worker is in its read phase now
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        self.srv.settimeout(0.2)
        while not self.stop.is_set():
            try:
                conn, _ = self.srv.accept()
            except socket.timeout:
                continue
            try:
                conn.settimeout(10)
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                length = 0
                for line in data.split(b"\r\n"):
                    if line.lower().startswith(b"content-length:"):
                        length = int(line.split(b":")[1])
                _, _, sent = data.partition(b"\r\n\r\n")
                while len(sent) < length:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    sent += chunk
                self.received.set()  # the send has landed — from here the worker only waits for the answer
                if self.mode == "stall":
                    self.stop.wait(60)
                elif self.mode == "drip":
                    answer = (b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                              b"Content-Length: 13\r\nX-Slow: " + b"a" * 200 + b"\r\n\r\n" + b'{"results":[]}')
                    for byte in answer:
                        conn.sendall(bytes([byte]))
                        if self.stop.wait(self.drip):
                            break
                elif self.mode == "answer":
                    conn.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n'
                                 b'Content-Length: 13\r\n\r\n{"results":[]}')
            except OSError as exc:
                self.note = exc  # the shutdown ends the connection mid-write: expected, and kept, not swallowed
            finally:
                conn.close()
        self.srv.close()

    def close(self):
        self.stop.set()
        self.thread.join(5)


class _TLSServer:
    """A local https endpoint for the phases between the TCP connection and the first header byte: it accepts,
    sits on the handshake for *handshake_delay* seconds (the client is inside ``wrap_socket`` then), reads the
    request and answers like ``_Server`` — ``drip`` one byte every *drip* seconds."""

    def __init__(self, mode: str = "drip", drip: float = 0.03, handshake_delay: float = 0.0):
        self.mode = mode
        self.drip = drip
        self.handshake_delay = handshake_delay
        self.note: OSError | None = None
        self.sent = 0  # diagnostics for the assertions below: how far the answer got, and when it started
        self.drip_start: float | None = None
        self.answer_len = 0
        self.stop = threading.Event()
        self.received = threading.Event()
        self.hello = threading.Event()  # the client's first handshake bytes came: it waits for ours from here on
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(_CERT, _KEY)
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        self.srv.settimeout(0.2)
        while not self.stop.is_set():
            try:
                conn, _ = self.srv.accept()
            except socket.timeout:
                continue
            try:
                if conn.recv(1, socket.MSG_PEEK):
                    self.hello.set()
                if self.handshake_delay:
                    self.stop.wait(self.handshake_delay)
                tls = self.ctx.wrap_socket(conn, server_side=True)
            except OSError as exc:
                self.note = exc  # a cut during the handshake ends it here: expected
                conn.close()
                continue
            with tls:
                try:
                    tls.settimeout(10)
                    data = b""
                    while b"\r\n\r\n" not in data:
                        chunk = tls.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    head, _, body = data.partition(b"\r\n\r\n")
                    length = next((int(line.split(b":")[1]) for line in head.split(b"\r\n")
                                   if line.lower().startswith(b"content-length:")), 0)
                    while len(body) < length:  # closing with the body unread resets the connection, the answer with it
                        chunk = tls.recv(4096)
                        if not chunk:
                            break
                        body += chunk
                    self.received.set()
                    answer = (b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                              b"Content-Length: 13\r\nX-Slow: " + b"a" * 200 + b"\r\n\r\n" + b'{"results":[]}')
                    self.answer_len = len(answer)
                    if self.mode == "drip":
                        self.drip_start = time.perf_counter()
                        for byte in answer:
                            tls.sendall(bytes([byte]))
                            self.sent += 1
                            if self.stop.wait(self.drip):
                                break
                    else:
                        tls.sendall(answer)
                except OSError as exc:
                    self.note = exc  # the shutdown ends the connection mid-write: expected, and kept
        self.srv.close()

    def close(self):
        self.stop.set()
        self.thread.join(5)


def _request(port: int):
    return urllib.request.Request(f"http://127.0.0.1:{port}/v1", data=b'{"a":1}',
                                  headers={"Content-Type": "application/json"}, method="POST")


def _read(opener, request, box):
    """What the worker thread does; whatever it raises is what the worker would record."""
    try:
        with opener.open(request, timeout=2.0) as response:
            response.read()
        box["ok"] = True
    except BaseException as exc:  # noqa: BLE001 - the worker records every failure, we assert on it
        box["error"] = exc


# The category of what a cut leaves: a broken socket (OSError — ConnectionAbortedError, the Windows
# URLError(BrokenPipeError(10058)) of a cut during the send, ConnectionResetError) or a broken answer line
# (HTTPException — RemoteDisconnected, BadStatusLine). The type itself is a detail of timing and OS, and a test
# pinned to types fails where the fix works (the Windows CI run of this file).
_BROKEN = (OSError, http.client.HTTPException)


def test_the_holder_gets_the_socket_while_the_worker_waits_for_headers_and_cut_ends_it():
    """The socket must reach the holder while the worker waits for an answer that never comes — the phase nothing
    else bounds (issue #26) — and the read must then end, woken by the cut or by its own socket timeout.

    WHICH of the two wakes it is a platform detail, and the test does not pin it: Linux's shutdown() unblocks the
    blocked reader at once; Windows' does not wake a thread sitting in recv while no data arrives — measured here,
    it ended at the 2 s socket timeout of _read, 1.5 s after the cut — and the reader sees the shutdown at its next
    byte instead. That is exactly #33's picture: the stall row read 1.0x with and without the shutdown (a socket
    timeout bounds a stall either way), while the drip row needed the shutdown (28.1x -> 1.2x). The drip test below
    is where the cut is the ONLY thing that can end the read."""
    server = _Server("stall")
    try:
        request = _request(server.port)
        held = net.wire(request)
        box = {}
        t = threading.Thread(target=_read, args=(net.opener(), request, box), daemon=True)
        t.start()
        # connect() ran before the send, so by the time the server has the request the socket is in the holder:
        # no polling, and no cut landing mid-send (on Windows that is URLError(BrokenPipeError(10058)) — and
        # production cuts at its deadline, long after the send).
        assert server.received.wait(2.0), "the server has the whole request"
        assert "sock" in held, "connect() must hand the socket over before the first header byte (issue #26)"
        t.join(0.5)  # the caller's deadline
        assert t.is_alive(), "the read is waiting for a status line that never comes"
        net.cut(held)
        t.join(3)  # dead by the cut or by _read's 2 s socket timeout — never past both
        assert not t.is_alive(), "the read must end: woken by the cut or bounded by its socket timeout"
        assert isinstance(box["error"], _BROKEN), f"a cut must break the read, got {box.get('error')!r}"
    finally:
        server.close()


def test_a_dripped_header_read_is_cut_off_at_the_caller_deadline():
    """The maintainer's drip-headers case: each byte arrives inside the socket timeout, so only the shutdown stops
    the read — the type it raises is a detail of the OS, that it ENDS at the deadline is the point."""
    server = _Server("drip")
    try:
        request = _request(server.port)
        held = net.wire(request)
        box = {}
        t = threading.Thread(target=_read, args=(net.opener(), request, box), daemon=True)
        t.start()
        assert server.received.wait(2.0), "the server has the whole request"
        assert "sock" in held, "the socket is in the holder before the first status-line byte"
        t.join(0.5)  # the caller's deadline: a couple of the 0.2 s drip's bytes have arrived
        assert t.is_alive(), "at the deadline the status line is still coming in a byte at a time"
        start = time.perf_counter()
        net.cut(held)
        t.join(2)
        assert not t.is_alive(), "the shutdown must end the header read"
        assert time.perf_counter() - start < 1.0
        assert isinstance(box["error"], _BROKEN), f"a cut must break the read, got {box.get('error')!r}"
    finally:
        server.close()


def test_cut_with_no_socket_or_after_the_worker_ended_is_harmless():
    """Nothing to cut (still connecting, or the name lookup — no socket yet) and a socket the worker already
    closed must both be a no-op: the callers call cut() on every deadline, whatever the request was doing."""
    net.cut(None)
    net.cut({})
    server = _Server("answer")
    try:
        request = _request(server.port)
        held = net.wire(request)
        box = {}
        t = threading.Thread(target=_read, args=(net.opener(), request, box), daemon=True)
        t.start()
        t.join(2)
        assert box.get("ok") is True, f"the fast server must answer, got {box.get('error')!r}"
        net.cut(held)  # its socket is closed already: must not raise
    finally:
        server.close()


def _https_request(port: int):
    return urllib.request.Request(f"https://127.0.0.1:{port}/v1", data=b'{"a":1}',
                                  headers={"Content-Type": "application/json"}, method="POST")


def _https_opener():
    """``net.opener`` with one difference: a context that trusts the fixture's self-signed certificate —
    production trusts the system CAs, a localhost test must trust its own. Everything else under test (the
    handlers, ``_TLSConn``, the holder, ``cut``) is production's; without the trust these tests would pass by
    failing the handshake instead of by the cut."""
    ctx = ssl.create_default_context(cafile=_CERT)
    opener = urllib.request.OpenerDirector()
    opener.add_handler(net._HTTP())
    opener.add_handler(net._HTTPS(context=ctx))
    return opener


def test_a_cut_that_precedes_the_socket_still_stops_the_request(monkeypatch):
    """The cut can arrive BEFORE the socket exists — the maintainer's reproducer: a connection slower than the
    caller's wait (0.5 s here against a 0.2 s deadline). Cancellation must be retained, not lost with the empty
    holder: a socket published after the caller's deadline has to be refused, so the request stops instead of
    starting. Without that the worker goes on into the header phase and lives its whole drip — a second after
    the cut it is still alive."""
    server = _Server("drip", drip=0.03)
    real_create = socket.create_connection  # HTTPConnection.__init__ binds this per instance, at connect time

    def slow_create(*args, **kwargs):
        time.sleep(0.5)
        return real_create(*args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", slow_create)
    try:
        request = _request(server.port)
        held = net.wire(request)
        box = {}
        t = threading.Thread(target=_read, args=(net.opener(), request, box), daemon=True)
        t.start()
        time.sleep(0.2)  # the caller's deadline: the connection is still being made
        assert "sock" not in held, "no socket exists yet — that is the point of the test"
        net.cut(held)
        t.join(1.5)  # the socket arrives at ~0.5 s: it must be refused there, not read from
        assert not t.is_alive(), "a socket published after the caller's deadline must not be read from (issue #26)"
        assert isinstance(box.get("error"), _BROKEN), f"the request must stop, got {box.get('error')!r}"
    finally:
        server.close()


def test_the_connect_response_is_inside_the_cuts_reach():
    """Through an https proxy the CONNECT response is read INSIDE super().connect() — before connect() returns and
    before any socket reaches the holder, so a cut during that read used to be lost with it. The socket is
    published at creation instead, where the TCP connection already exists and the tunnel read has not started."""
    server = _Server("drip", drip=0.03)
    try:
        request = urllib.request.Request("https://example.com/v1", data=b'{"a":1}',
                                         headers={"Content-Type": "application/json"}, method="POST")
        held = net.wire(request)
        conn = net._TLSConn("127.0.0.1", server.port, timeout=0.5, holder=held)
        conn.set_tunnel("example.com", 443)
        box = {}

        def tunnel():
            try:
                conn.connect()
                box["connected"] = True
            except BaseException as exc:  # noqa: BLE001 - a cut ends the connect: we assert on it
                box["error"] = exc
            finally:
                conn.close()

        t = threading.Thread(target=tunnel, daemon=True)
        t.start()
        assert server.received.wait(2.0), "the proxy has the CONNECT request"
        t.join(0.5)  # the caller's deadline: the response is still coming a byte at a time
        assert t.is_alive(), "the tunnel read is still waiting for the rest of the response"
        assert "sock" in held, "the TCP socket must be in the holder while the CONNECT response is read"
        net.cut(held)
        t.join(1.0)
        assert not t.is_alive(), "the cut must end the CONNECT read (issue #26)"
        assert isinstance(box.get("error"), _BROKEN), f"got {box.get('error')!r}"
    finally:
        server.close()


def test_a_cut_during_the_tls_handshake_stops_the_request():
    """The caller's wait can end while the server is still silent in the TLS handshake; the request must end with it,
    not when the server answers or the socket times out. The server here stays silent for longer than both the wait
    below and the 2 s socket timeout of ``_read``, so only the cut can end the request in time. With a server that
    answered after 0.5 s this test passed without the cut doing anything, and failed on a slow Windows runner."""
    server = _TLSServer("drip", drip=0.03, handshake_delay=10)
    try:
        request = _https_request(server.port)
        held = net.wire(request)
        box = {}
        t = threading.Thread(target=_read, args=(_https_opener(), request, box), daemon=True)
        t.start()
        assert server.hello.wait(2.0), "the client has started the handshake"
        assert t.is_alive() and "sock" in held, "the socket must be reachable while the handshake runs (issue #26)"
        net.cut(held)
        t.join(1.0)
        assert not t.is_alive(), "the cut must end the handshake"
        assert isinstance(box.get("error"), _BROKEN), f"got {box.get('error')!r}"
    finally:
        server.close()


def test_a_cut_between_two_steps_of_the_handshake_is_an_ordinary_broken_connection():
    """The cut can land when the worker has just looked for it and goes on with the handshake. What the worker then
    meets must be a broken connection, as in every other phase: SSLSocket.shutdown() takes the TLS object away, and
    the worker died of an AttributeError there."""
    class _CutRightAfterTheLook(dict):
        done = False

        def get(self, key, default=None):
            value = super().get(key, default)
            if key == "cancelled" and not self.done and not self["lock"].locked():
                self.done = True
                net.cut(self)
            return value

    server = _TLSServer("drip", drip=0.03, handshake_delay=10)
    try:
        request = _https_request(server.port)
        held = request.holder = _CutRightAfterTheLook(net.wire(request))
        box = {}
        t = threading.Thread(target=_read, args=(_https_opener(), request, box), daemon=True)
        t.start()
        t.join(1.5)
        assert held.done, "the cut has landed in the handshake"
        assert not t.is_alive(), "the cut must end the handshake"
        assert isinstance(box.get("error"), _BROKEN), f"got {box.get('error')!r}"
    finally:
        server.close()


def test_a_slow_handshake_nobody_cut_still_gets_its_answer():
    """A server that takes several of our slices to answer the handshake is slow, not broken: the request goes on to
    its answer, and the socket keeps the caller's timeout for the reads that follow."""
    server = _TLSServer("answer", handshake_delay=4 * net.HANDSHAKE_SLICE)
    try:
        request = _https_request(server.port)
        held = net.wire(request)
        with _https_opener().open(request, timeout=5.0) as response:
            timeout = held["sock"].gettimeout()
            assert response.status == 200 and response.read().startswith(b'{"results"')
        assert timeout == 5.0
    finally:
        server.close()


def test_a_silent_handshake_ends_at_the_socket_timeout():
    """Nobody cuts and the server never answers: the timeout bounds the whole handshake, not each slice of it."""
    server = _TLSServer("answer", handshake_delay=10)
    try:
        t0 = time.perf_counter()
        with pytest.raises(urllib.error.URLError) as caught:
            _https_opener().open(_https_request(server.port), timeout=0.5)
        took = time.perf_counter() - t0
        assert isinstance(caught.value.reason, TimeoutError), f"got {caught.value!r}"
        assert 0.4 < took < 2.0, f"ended after {took:.2f} s with a timeout of 0.5 s"
    finally:
        server.close()


@pytest.mark.parametrize("case", ["not trusted", "another name"])
def test_a_wrong_certificate_is_refused_before_the_request_goes_out(case, monkeypatch):
    """The handshake is started by our code now, so the check of the certificate has to stay in it: neither a
    certificate nobody vouches for nor one made out to another host may receive the request."""
    server = _TLSServer("answer")
    real_create = socket.create_connection
    monkeypatch.setattr(socket, "create_connection",  # stands for the DNS: every name leads to the test's server
                        lambda address, *args, **kwargs: real_create(("127.0.0.1", server.port), *args, **kwargs))
    try:
        if case == "not trusted":
            opener, request = urllib.request.OpenerDirector(), _https_request(server.port)
            opener.add_handler(net._HTTPS())  # the default context: the system CAs, no proxy of this machine
        else:
            opener = _https_opener()
            request = urllib.request.Request(f"https://other.example:{server.port}/v1", data=b"{}", method="POST")
        with pytest.raises(urllib.error.URLError) as caught:
            opener.open(request, timeout=2.0)
        assert isinstance(caught.value.reason, ssl.SSLCertVerificationError), f"got {caught.value!r}"
        assert not server.received.is_set()
    finally:
        server.close()


def test_after_the_handshake_the_cut_reaches_the_wrapped_socket():
    """The fd moves into the SSLSocket at wrap_socket (ssl.SSLSocket._create detaches it from the TCP socket), so
    the holder must be refreshed to the wrapped socket: keeping the pre-handshake object would mean fd=-1 there
    and cut() would silently find nothing — in the very phase #26 is about, the header read after the handshake.

    What the cut leaves is asserted as a bounded END, never as a parser outcome (the maintainer, #42): the outcome
    is a detail of how many bytes arrived before the shutdown. An EOF after a COMPLETE status line is not an error
    to http.client at all — _read_headers ends on b'' as happily as on the blank line, HTTPResponse even accepts
    b'HTTP/1.1 200' without CRLF, and a bodyless success records box['ok'] (ubuntu CI saw exactly that); an EOF
    mid-line raises RemoteDisconnected / BadStatusLine, a shutdown the reader observes raises OSError (BrokenPipe
    locally). Any of the three passes the outcome check below; only a record outside them would be a surprise.
    The drip is sized so the cut comes at 0.5 s while the status line (17 bytes, ending at 0.85 s with this drip)
    is still coming — the read can only end because the cut ended it."""
    server = _TLSServer("drip", drip=0.05)
    try:
        t0 = time.perf_counter()
        request = _https_request(server.port)
        held = net.wire(request)
        box = {}
        t = threading.Thread(target=_read, args=(_https_opener(), request, box), daemon=True)
        t.start()
        assert server.received.wait(2.0), "the server has the whole request"
        t_rcv = time.perf_counter()
        assert isinstance(held.get("sock"), ssl.SSLSocket), \
            f"after the wrap the holder must hold the socket the request reads from, got {held.get('sock')!r}"
        t.join(0.5)  # the deadline: the header phase is dripping
        assert t.is_alive(), "at the deadline the headers are still coming a byte at a time"
        net.cut(held)
        t_cut = time.perf_counter()
        t.join(1.0)
        t_end = time.perf_counter()
        state = (f"rcv=+{t_rcv - t0:.2f}s cut=+{t_cut - t0:.2f}s end=+{t_end - t0:.2f}s | server: "
                 f"{server.sent}/{server.answer_len} bytes, drip_start="
                 f"{f'+{server.drip_start - t0:.2f}s' if server.drip_start else 'never'}, "
                 f"stop={server.stop.is_set()}, note={server.note!r}")
        assert not t.is_alive(), f"the cut must reach the wrapped socket; {state}"
        # The END is the property (the maintainer's #42 note): which of the three records comes out is a detail of
        # timing and OS — an EOF can be a valid bodyless success here, and requiring an exception made this flaky.
        assert box.get("ok") or isinstance(box.get("error"), _BROKEN), f"unexpected outcome: box={box!r}; {state}"
    finally:
        server.close()


def _closed_port() -> int:
    """A loopback port nobody listens on: bound to reserve it, released at once."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _dead_proxies(monkeypatch) -> None:
    """What urllib's ProxyHandler reads when it is built after this: a proxy that is down, and no address the
    registry lets through — read through the two functions the handler calls, as the gateway read them when it
    started. An opener built BEFORE this keeps whatever it read then: that is the gateway's own case."""
    dead = f"http://127.0.0.1:{_closed_port()}"
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"http": dead, "https": dead})
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: False)


def test_a_loopback_address_is_not_sent_to_the_proxy_the_opener_read(monkeypatch):
    """urllib's ProxyHandler reads the proxies once, when its opener is built — on Windows the system proxy among
    them — and keeps them for the opener's life. A gateway that started while such a proxy was on and outlived it
    (reported 2026-12-04: a local proxy on 127.0.0.1:10809, switched off in the afternoon) then fails every request
    to its own loopback embeddings server with ``cannot reach the endpoint (ConnectionRefusedError)`` while a
    direct connection works — and the probes that show it working all ran in fresh processes, which read no proxy.
    urllib's own opener, built under that proxy, is refused; the stages' opener, built the same way, reaches the
    local server: a loopback address is not sent to a proxy at all."""
    server = _Server("answer")
    try:
        _dead_proxies(monkeypatch)
        url = f"http://127.0.0.1:{server.port}/v1/embeddings"
        try:
            urllib.request.build_opener().open(url, timeout=5)
            raised = None
        except urllib.error.URLError as exc:
            raised = exc
        assert raised is not None and isinstance(raised.reason, ConnectionRefusedError), (
            f"urllib's opener must go through the proxy it read — the failure being modelled — got {raised!r}")
        assert not server.received.is_set(), "that request went to the dead proxy, not to the local server"
        with net.opener().open(url, timeout=5) as response:
            assert response.status == 200 and response.read().startswith(b'{"results"')
        assert server.received.is_set(), "the stages' opener reached the local server"
    finally:
        server.close()


def test_every_other_host_is_still_sent_to_the_proxy(monkeypatch):
    """The proxies are read and kept as urllib keeps them, for every host but a loopback one. The proxy here is a
    listener on this machine, and the address asked for is in the documentation range (192.0.2.1: never routed): a
    request sent through a proxy connects to the proxy, not to its address — the listener sees the request line."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    proxy = f"http://127.0.0.1:{listener.getsockname()[1]}"
    outcome = {}

    def fetch():
        try:  # the listener answers nothing and closes: however the request ends is not the point
            net.opener().open("http://192.0.2.1:9/", timeout=5)
            outcome["answered"] = True
        except (urllib.error.URLError, http.client.HTTPException) as exc:
            outcome["error"] = exc

    try:
        monkeypatch.setattr(urllib.request, "getproxies", lambda: {"http": proxy, "https": proxy})
        monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: False)
        thread = threading.Thread(target=fetch, daemon=True)
        thread.start()
        listener.settimeout(5)
        connection, _ = listener.accept()  # only a request sent to the proxy arrives here
        line = connection.recv(256)
        connection.close()
        thread.join(5)
        assert line.startswith(b"GET http://192.0.2.1:9/ HTTP/1."), f"the proxy was dialled, with what came: {line!r}"
    finally:
        listener.close()


class _Vectors(BaseHTTPRequestHandler):
    """An embeddings endpoint in the OpenAI shape: one unit vector per text."""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        out = json.dumps({"object": "list", "model": body["model"],
                          "data": [{"object": "embedding", "index": i, "embedding": [1.0, 0.0, 0.0]}
                                   for i, _ in enumerate(body["input"])]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


def test_the_stages_reach_a_loopback_endpoint_under_the_proxy_the_opener_read(monkeypatch):
    """embeddings and rerank send through ``net.opener()`` — the tools and the tests wrap that one object, so there
    is no second opener to keep in step; the proxy is left out inside it. Their openers are replaced here by the
    same opener built under the dead proxy, as the gateway's own was: the loopback endpoints are reached all the
    same. The rerank server's cut-off answer is no ranking, but it is an answer, and it landed."""
    from hermes_plugin_holographic import embeddings, rerank

    ranker = _Server("answer")  # the rerank shape of an answer, {"results": []}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Vectors)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _dead_proxies(monkeypatch)
        for stage in (embeddings, rerank):
            monkeypatch.setattr(stage, "_OPENER", net.opener(stage._NoRedirect))
        working = embeddings.Embedder(embeddings.Settings(
            {"embedding_url": f"http://127.0.0.1:{server.server_address[1]}/v1", "embedding_model": "small",
             "embedding_timeout": 5}))
        assert working._local, "a loopback address is a local endpoint"
        vectors = working.embed(["a text", "another one"])
        assert vectors and len(vectors) == 2, f"the loopback endpoint must be reached without the proxy: {working.unavailable()}"
        rescorer = rerank.Rescorer(rerank.settings_from(
            {"rerank": "on", "rerank_url": f"http://127.0.0.1:{ranker.port}/v1/rerank", "rerank_model": "fake-reranker"}))
        assert rescorer.scores("a query", ["a first document", "a second one"]) is None
        assert ranker.received.is_set(), "the rerank request reached the local server"
    finally:
        server.shutdown()
        server.server_close()
        ranker.close()

"""The socket of an in-flight request, kept where the caller can reach it: cancellation instead of a join (#26).

``urllib`` offers no way to stop a read from outside — a timeout only decides *when* to stop, and a caller-side
``response.close()`` waits for the worker in ``read()`` (measured: 2.0 s for a 21-byte body at ``rerank_timeout``
0.5, removed in PR #10). ``asyncio`` cancels by construction but has no HTTP client in the standard library, and
writing one over ``open_connection`` is a lot of new code on the path every turn takes — the maintainer's answer
on #26, which also refused ``httpx``: one stdlib client, no dependency on whatever the environment happens to
provide.

So the connection publishes its socket to the request's holder the moment the socket exists — inside
``_create_connection``, i.e. before the proxy's CONNECT read and the TLS handshake, both of which happen before
``connect()`` returns — and when the caller's wait ends, the caller shuts it down from its own thread. The
publication and :func:`cut` share the holder's lock, so a cut landing before the socket exists is RETAINED: a
socket that appears afterwards is closed and refused instead of read from, and no request starts after its
caller gave up. At the TLS wrap the fd moves into the ``SSLSocket`` (``wrap_socket`` detaches it from the TCP
socket), so the wrapped socket is published in its place, and before the handshake: ``http.client`` does both in one
``wrap_socket`` call, and until that call returned a cut found only the detached socket (fd -1). It ended nothing,
and the worker waited for as long as the server took to answer the handshake, or for the socket timeout.
:class:`_StagedTLS` wraps, publishes and shakes hands as three steps. A cut between the wrap and the publication is
retained and refuses the socket there.

The handshake itself runs in slices of :data:`HANDSHAKE_SLICE`: on Windows a shutdown does not wake a thread waiting
for bytes that do not come (see :func:`cut`), so the worker looks for the cut between the slices.

The worker then ends with the caller's deadline *because the read under it ends*, not because several defences
hold: in the header phase — where ``http.client`` has no overall deadline and every byte resets the socket
timeout — a server dripping one byte per 0.2 s held a worker 28x past a 0.5 s ``rerank_timeout``, and 1.2-1.3x
with this shutdown (the numbers of #26; the run is ``tools/issue26_worker_lifetime.py``).

Not covered, by construction: DNS. The name is resolved before a socket exists, so nothing here can reach it and
no timeout of ours applies — the OS resolver bounds it (measured: 22.9 ms for an address that does not exist).
The exception ends at the lookup: a cut that arrives during it still applies to the socket the lookup produces.

Mechanics: ``AbstractHTTPHandler.do_open`` builds the connection itself and passes any extra keyword straight to
its constructor, so the handler hands it the holder taken off the request. One holder per request, no global
state, and nothing is swallowed silently — :func:`cut` and the publication log what they find (module logger,
debug level: every branch of theirs is an expected race).
"""

from __future__ import annotations

import http.client
import ipaddress
import logging
import socket
import ssl
import threading
import time
import urllib.request

logger = logging.getLogger(__name__)

HANDSHAKE_SLICE = 0.1  # seconds: how long a TLS handshake can go on after a cut where the shutdown does not wake it


def _publish(holder: dict | None, sock: socket.socket | None) -> None:
    """Hand the request's socket over — the one place where a socket becomes reachable by :func:`cut`.

    Called at creation (the socket exists; the CONNECT read and the TLS handshake have not run yet), after the TLS
    wrap (the fd then belongs to the wrapped socket) and after ``connect()`` returns. Every call takes the
    holder's lock — the lock :func:`cut` takes — so no order loses the cancellation: a socket published after
    the caller's deadline is closed and refused, and the connection stops instead of sending anything.
    """
    if holder is None or sock is None:
        return
    lock = holder.get("lock")
    if lock is None:  # not a holder wire() made: nothing can cancel it, publish as plain state
        holder["sock"] = sock
        return
    with lock:
        if not holder.get("cancelled"):
            holder["sock"] = sock
            return
    logger.debug("net: the socket arrived after the caller's deadline — closing it and stopping the request")
    try:
        sock.close()
    except OSError as exc:
        logger.debug("net: closing the late socket failed: %r", exc)
    raise ConnectionAbortedError("the caller's deadline passed before the connection was ready")


class _Keeper:
    """A connection that keeps its socket in the request's holder (the module's whole point)."""

    sock: socket.socket | None  # HTTPConnection's; annotated because this mixin does not inherit from it

    def __init__(self, *args, holder: dict | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.holder = holder
        # HTTPConnection.__init__ just set self._create_connection = socket.create_connection ("an instance
        # variable to allow unit tests to replace it"): wrap it here, so the socket is published the moment it
        # is connected — before TCP_NODELAY, before a proxy's CONNECT response is read, before the handshake.
        create = self._create_connection

        def _create(address, timeout, source_address):  # HTTPConnection.connect passes all three, positionally
            sock = create(address, timeout, source_address)
            _publish(self.holder, sock)
            return sock

        self._create_connection = _create

    def connect(self):
        super().connect()
        # Once more, the same object: a cut that came while connecting refuses the connection here, before the
        # request goes out.
        _publish(self.holder, self.sock)
        if self.holder is not None:
            # Connected (TCP, a proxy's CONNECT, TLS): the request goes out next, so from here on the time is the
            # server's — what rerank measures its speed by; a timeout before this point says nothing of the speed.
            self.holder["connected"] = time.perf_counter()


class _Conn(_Keeper, http.client.HTTPConnection):
    """Plain http."""


class _StagedTLS(http.client.HTTPSConnection):
    """``HTTPSConnection`` whose ``connect()`` publishes the wrapped socket before the handshake, not after it."""

    holder: dict | None  # _Keeper's

    def connect(self):
        http.client.HTTPConnection.connect(self)  # TCP and a proxy's CONNECT; HTTPSConnection's own would shake hands
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self._tunnel_host or self.host,
                                              do_handshake_on_connect=False)
        _publish(self.holder, self.sock)
        _handshake(self.sock, self.holder)


def _handshake(sock: ssl.SSLSocket, holder: dict | None) -> None:
    """``do_handshake()`` within the socket's own timeout, as the standard library bounds it, in slices: a handshake
    that timed out waiting for bytes goes on from the same place when it is called again."""
    timeout = sock.gettimeout()
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        left = HANDSHAKE_SLICE if deadline is None else deadline - time.monotonic()
        sock.settimeout(min(HANDSHAKE_SLICE, max(left, 0.001)))  # 0 would make the socket non-blocking
        try:
            sock.do_handshake()
            break
        except TimeoutError:
            if holder is not None and holder.get("cancelled"):
                raise ConnectionAbortedError("the caller's deadline passed during the TLS handshake") from None
            if deadline is not None and time.monotonic() >= deadline:
                raise
    sock.settimeout(timeout)


class _TLSConn(_Keeper, _StagedTLS):
    """https."""


class _HTTP(urllib.request.HTTPHandler):
    """``http_open`` with our connection class instead of http.client's own."""

    def http_open(self, req):
        return self.do_open(_Conn, req, holder=getattr(req, "holder", None))


class _HTTPS(urllib.request.HTTPSHandler):
    """``https_open``, the same, keeping the context the default handler was built with."""

    def https_open(self, req):
        return self.do_open(_TLSConn, req, context=self._context, holder=getattr(req, "holder", None))


def loopback(host: str) -> bool:
    """Whether a request's host — as urllib gives it: with its port, maybe with a user name before an ``@`` — is this
    machine: 127.0.0.0/8, ``::1``, ``localhost``."""
    host = (host or "").rsplit("@", 1)[-1].lower()
    if host.startswith("["):  # [::1]:8127
        host = host[1:].split("]", 1)[0]
    elif host.count(":") == 1:  # 127.0.0.1:8127; a bare IPv6 address comes bracketed
        host = host.split(":", 1)[0]
    host = host.rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:  # a name, an empty host
        return False


class _ProxyHandler(urllib.request.ProxyHandler):
    """urllib's ProxyHandler, minus the proxy for an address on this machine. The proxies are read once, when the
    opener is built — on Windows the system proxy among them — and kept for its life: a process that started while
    a proxy was on and outlived it sends every request there, to 127.0.0.1 included, and once the proxy is off all
    of them are refused (``cannot reach the endpoint (ConnectionRefusedError)`` while a direct connection works). A
    loopback address never needs a proxy, so it is not sent to one; every other host keeps urllib's behaviour, and
    the opener stays the one place the tools and the tests wrap."""
    handler_order = 100  # in front of the HTTP handlers, as urllib's own

    def proxy_open(self, req, proxy, type):
        if loopback(req.host):
            return None  # not this handler's request: the HTTP handler connects itself
        return super().proxy_open(req, proxy, type)


def opener(*handlers):
    """The one opener the network stages use: their handlers plus the two above. Everything else stays urllib's —
    cookies, the error pages — and the proxies are urllib's too (``HTTPS_PROXY`` / ``NO_PROXY``, the system proxy on
    Windows), read through :class:`_ProxyHandler`: as urllib reads them, minus a loopback address. ``build_opener``
    only replaces the defaults a passed handler is an instance of."""
    return urllib.request.build_opener(_ProxyHandler(), _HTTP(), _HTTPS(), *handlers)


def wire(request: urllib.request.Request) -> dict:
    """Give *request* the holder its connection fills with the socket; returned for :func:`cut`."""
    holder: dict = {"lock": threading.Lock(), "cancelled": False}
    request.holder = holder
    return holder


def cut(holder: dict | None) -> None:
    """The caller's wait is over: end the read the worker is standing in.

    A holder with no socket yet is not a no-op: the cancellation is retained (``cancelled``, under the holder's
    lock), so a socket that appears afterwards — a connection still in progress, a name still being resolved —
    is refused by :func:`_publish` instead of read from. Only DNS itself stays out of reach: no socket exists
    there to shut down.

    A cut during the TLS handshake ends it: at once where the shutdown wakes the worker (Linux), within
    :data:`HANDSHAKE_SLICE` where it does not (Windows), as the handshake looks at ``cancelled`` between its slices.

    A socket the worker has already closed raises, and is logged rather than silently ignored: it ended on its
    own between the caller's ``is_alive()`` and this call.

    Platform note, measured (Windows CI of #42): this shutdown does NOT wake a thread blocked in ``recv`` while
    nothing arrives — that read ends at the socket timeout the stage already sets (``rerank_timeout`` /
    ``embedding_timeout``), and the shutdown is observed at the next byte that does arrive. On Linux it unblocks
    the blocked reader at once. So a *stall* is bounded by the socket timeout either way (the 1.0x stall rows of
    #33) — this cut is what bounds a server that keeps dripping, where no single read ever times out (28x).
    """
    if not holder:
        return
    lock = holder.get("lock")
    if lock is None:  # not a holder wire() made: nothing to retain, only a socket to end
        sock = holder.pop("sock", None)
    else:
        with lock:
            holder["cancelled"] = True
            sock = holder.get("sock")
    if sock is None:
        logger.debug("net: cut with no socket yet — the cancellation is retained for a late one")
        return
    try:
        # The OS-level shutdown only: SSLSocket.shutdown() first drops its TLS object, and a worker between two calls on
        # the socket would find none (AttributeError in the handshake) or go on without encryption in send().
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError as exc:
        logger.debug("net: cut found the socket already gone: %r", exc)
"""The spare endpoint shares the message's time (review of PR #209, 0.46.0).

The requirement: a message's search by meaning waits for its vector no longer than `embedding_timeout`, spare or no
spare. The spare was asked with a fresh full timeout after the first endpoint used up its own, so `embedding_timeout:
6` let one recall wait 12 seconds — past the 8 seconds Hermes gives a memory provider's recall — and the default 3 s
plus a 3 s rerank became 9. A first endpoint that fails at once still leaves the spare the rest of the time."""
from __future__ import annotations

import time

import pytest

np = pytest.importorskip("numpy")

from hermes_plugin_holographic import embeddings  # noqa: E402
from test_holographic_embedding_spare import (  # noqa: E402
    FIRST, LATER, SPARE, WITH_SPARE, TwoServers, _embedded, _fill, _provider, _recalled, _vectored)

TIMEOUT = 1.0


class HangingServers(TwoServers):
    """As TwoServers; a host in `hanging` answers nothing for longer than any timeout here."""

    def __init__(self):
        super().__init__()
        self.hanging: set[str] = set()

    def open(self, request, timeout=None):
        if request.full_url.split("/")[2] in self.hanging:
            self.requests.append((request.full_url.split("/")[2], None, None, None))
            time.sleep(4 * TIMEOUT)
        return super().open(request, timeout)


@pytest.fixture
def servers(monkeypatch):
    fake = HangingServers()
    monkeypatch.setattr(embeddings, "_OPENER", fake)
    monkeypatch.setenv("FIRST_KEY", "sk-first-not-real")
    monkeypatch.setenv("SPARE_KEY", "sk-or-spare-not-real")
    return fake


def test_a_message_waits_no_longer_than_embedding_timeout_with_both_endpoints_hanging(tmp_path, servers):
    p = _provider(tmp_path, **WITH_SPARE, embedding_timeout=TIMEOUT)
    fact = _fill(p)
    _embedded(p)
    assert _vectored(p, fact)
    servers.requests.clear()
    servers.hanging |= {FIRST, SPARE}
    started = time.monotonic()
    p.prefetch(LATER)
    waited = time.monotonic() - started
    assert waited < 1.5 * TIMEOUT, f"recall waited {waited:.2f} s for embedding_timeout {TIMEOUT} s"
    p.shutdown()


def test_a_first_endpoint_that_fails_at_once_still_leaves_the_spare_its_time(tmp_path, servers):
    p = _provider(tmp_path, **WITH_SPARE, embedding_timeout=TIMEOUT)
    fact = _fill(p)
    _embedded(p)
    servers.requests.clear()
    servers.down.add(FIRST)  # HTTP 429 at once
    assert _recalled(p, fact, LATER)
    assert servers.hosts() == [FIRST, SPARE]
    p.shutdown()

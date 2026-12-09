"""0.46.0: a spare embeddings endpoint of the same model (embedding_fallback_url / _model / _key_env).

The requirement (a family assistant, 2026-12-10): the OpenAI balance ran out at night and search by meaning went
words-only until a person topped it up. With a spare endpoint serving the same model (openai/text-embedding-3-small
through OpenRouter), a message still finds its fact by meaning while the first endpoint is out, fact vectors keep
being made, and every vector stays in the one index of the first endpoint's model — nothing is made again when the
first endpoint is back. A fake endpoint stands in for both servers and answers by host."""
from __future__ import annotations

import json
import urllib.error
import zlib

import pytest

np = pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider, embeddings  # noqa: E402

DIM = 64
FIRST, SPARE = "first.example.net", "spare.example.org"
ON = {"embeddings": "on", "embedding_url": f"https://{FIRST}/v1", "embedding_model": "fake-1",
      "embedding_key_env": "FIRST_KEY"}
WITH_SPARE = {**ON, "embedding_fallback_url": f"https://{SPARE}/api/v1", "embedding_fallback_model": "vendor/fake-1",
              "embedding_fallback_key_env": "SPARE_KEY"}
FACT = "The nightly backup runs from the OES box at 2 am."
PARAPHRASE = "Which machine copies our data while we sleep?"
# a second wording: the endpoint keeps a message's vector for a while, and an answer from that cache proves nothing
LATER = "Which machine archives our data while we sleep?"
QUOTA = json.dumps({"error": {"message": "You exceeded your current quota.", "type": "insufficient_quota",
                              "code": "insufficient_quota"}}).encode()
# As in test_holographic_v0140_embeddings: a text's vector is the sum of the concepts it names, so a paraphrase that
# shares no word with its fact lands on its concepts; each filler fact has a concept of its own, so the fact stands out.
CONCEPTS = [("backup", "copies", "archive", "data"), ("nightly", "night", "sleep"), ("box", "machine", "server")]
FILLERS = ["apple", "brick", "cloud", "daisy", "eagle", "fjord", "grape", "harbor", "igloo", "jungle", "kettle", "lemon",
           "maple", "nectar", "orbit", "pepper", "quartz", "raven", "saddle", "tulip", "umber", "velvet", "walnut",
           "yarrow", "zephyr"]


def fake_vector(text: str) -> list[float]:
    low, v = text.lower(), np.zeros(DIM)
    for i, words in enumerate(CONCEPTS):
        if any(w in low for w in words):
            v[i] = 1.0
    for j, word in enumerate(FILLERS):
        if word in low:
            v[len(CONCEPTS) + j] = 1.0
    for token in "".join(c if c.isalnum() else " " for c in low).split():
        v[40 + zlib.crc32(token.encode()) % 24] += 0.35
    return [float(x) for x in v]


class _Response:
    def __init__(self, body: bytes):
        self.body, self.at = body, 0

    def read(self, n=-1):
        piece = self.body[self.at:] if n is None or n < 0 else self.body[self.at:self.at + n]
        self.at += len(piece)
        return piece

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass


class TwoServers:
    """Both endpoints: records (host, model, key, inputs); a host in `down` answers HTTP 429 with an empty balance."""

    def __init__(self):
        self.requests: list[tuple] = []
        self.down: set[str] = set()

    def hosts(self) -> list[str]:
        return [r[0] for r in self.requests]

    def open(self, request, timeout=None):
        host = request.full_url.split("/")[2]
        body = json.loads(request.data)
        self.requests.append((host, body["model"], request.get_header("Authorization"), body["input"]))
        if host in self.down:
            raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {}, _Response(QUOTA))
        data = [{"object": "embedding", "index": i, "embedding": fake_vector(t)} for i, t in enumerate(body["input"])]
        return _Response(json.dumps({"data": data, "model": body["model"]}).encode())


@pytest.fixture
def servers(monkeypatch):
    fake = TwoServers()
    monkeypatch.setattr(embeddings, "_OPENER", fake)
    monkeypatch.setenv("FIRST_KEY", "sk-first-not-real")
    monkeypatch.setenv("SPARE_KEY", "sk-or-spare-not-real")
    return fake


def _provider(tmp_path, **config):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64, **config})
    p.initialize(session_id="s1")
    return p


def _fill(p) -> int:
    for i, w in enumerate(FILLERS):
        p._store.add_fact(f"The {w} note number {i} is kept on the {w} shelf")
    return p._store.add_fact(FACT)


def _embedded(p) -> None:
    """After-turn work until every fact has its vector (a turn sends a budget's worth)."""
    for _ in range(6):
        p.sync_turn("x", "y")


def _vectored(p, fact_id) -> bool:
    """The fact has its vector (asserting a recall here instead would hide it from the next prefetch: a fact just
    offered is not offered again at once)."""
    return bool(p._store.read("SELECT 1 FROM fact_embeddings WHERE fact_id = ?", (fact_id,)))


def _models(p) -> set:
    return {r[0] for r in p._store.read("SELECT model FROM fact_embeddings")}


def _recalled(p, fact_id, question=PARAPHRASE) -> bool:
    return f"#{fact_id} " in p.prefetch(question)


def test_empty_balance_message_still_found_by_meaning_through_the_spare(tmp_path, servers):
    p = _provider(tmp_path, **WITH_SPARE)
    fact = _fill(p)
    _embedded(p)  # fact vectors from the first endpoint
    assert set(servers.hosts()) == {FIRST} and _vectored(p, fact)
    servers.requests.clear()
    servers.down.add(FIRST)
    assert _recalled(p, fact, LATER)  # no shared word: only meaning can find it
    assert servers.hosts() == [FIRST, SPARE]  # the first failed, the spare answered in the same call
    host, model, auth, _ = servers.requests[1]
    assert (model, auth) == ("vendor/fake-1", "Bearer sk-or-spare-not-real")
    p.shutdown()


def test_fact_vectors_made_by_the_spare_join_the_first_endpoints_index(tmp_path, servers):
    p = _provider(tmp_path, **WITH_SPARE)
    servers.down.add(FIRST)
    fact = _fill(p)
    p.sync_turn("x", "y")  # the first endpoint fails on the facts and is paused; nothing is sent twice this turn
    assert servers.hosts() == [FIRST] and _models(p) == set()
    servers.requests.clear()
    _embedded(p)
    assert servers.hosts() and set(servers.hosts()) == {SPARE}  # paused: straight to the spare, no retry of the first
    assert _models(p) == {embeddings.Settings(ON).tag}  # one index: the first endpoint's model
    servers.down.clear()
    assert _recalled(p, fact)
    p.shutdown()


def test_first_endpoint_back_after_its_pause_spare_left_alone(tmp_path, servers, monkeypatch):
    p = _provider(tmp_path, **WITH_SPARE)
    _fill(p)
    _embedded(p)
    servers.down.add(FIRST)
    p.prefetch(PARAPHRASE)
    assert "spare endpoint in use" in p._embedder.status()
    servers.down.clear()
    later = embeddings._now() + 3600
    monkeypatch.setattr(embeddings, "_now", lambda: later)
    servers.requests.clear()
    p.prefetch("which machine copies the data")
    assert servers.hosts() == [FIRST]
    assert p._embedder.status() == "ready"
    p.shutdown()


def test_no_key_for_the_first_endpoint_uses_the_spare(tmp_path, servers, monkeypatch, caplog):
    monkeypatch.delenv("FIRST_KEY")
    p = _provider(tmp_path, **WITH_SPARE)
    assert "cannot run" not in caplog.text  # the start does not say "words only" while the spare works
    fact = _fill(p)
    _embedded(p)
    assert _recalled(p, fact)
    assert set(servers.hosts()) == {SPARE}
    assert p._embedder.status() == "unavailable: FIRST_KEY is not set; spare endpoint in use"
    stats = json.loads(p.handle_tool_call("fact_store", {"action": "stats"}))["search_by_meaning"]
    assert stats["spare"] == f"https://{SPARE}/api/v1/vendor/fake-1"
    assert "sk-" not in json.dumps(stats)
    p.shutdown()


def test_both_down_is_words_only_as_before(tmp_path, servers):
    p = _provider(tmp_path, **WITH_SPARE)
    fact = _fill(p)
    _embedded(p)
    assert _vectored(p, fact)
    servers.down.update({FIRST, SPARE})
    assert not _recalled(p, fact, LATER)
    assert f"#{fact} " in p.prefetch("when does the nightly backup run?")  # words still find it
    p.shutdown()


def test_without_spare_a_failed_endpoint_is_words_only(tmp_path, servers):
    p = _provider(tmp_path, **ON)
    fact = _fill(p)
    _embedded(p)
    assert _vectored(p, fact)
    servers.down.add(FIRST)
    assert not _recalled(p, fact, LATER)
    assert SPARE not in servers.hosts()
    assert isinstance(p._embedder, embeddings.Embedder)
    p.shutdown()


def test_spare_settings():
    first = embeddings.Settings(ON)
    assert embeddings.spare_settings_from(ON, first) is None
    assert embeddings.spare_settings_from(WITH_SPARE, None) is None
    same = {**ON, "embedding_fallback_url": f"https://{FIRST}/v1/"}
    assert embeddings.spare_settings_from(same, first) is None  # the same address and model is no spare
    bare = embeddings.spare_settings_from({**ON, "embedding_fallback_url": f"https://{SPARE}/v1"}, first)
    assert (bare.model, bare.key_env, bare.timeout) == ("fake-1", "FIRST_KEY", first.timeout)
    spare = embeddings.spare_settings_from(WITH_SPARE, first)
    assert (spare.url, spare.model, spare.key_env) == (f"https://{SPARE}/api/v1", "vendor/fake-1", "SPARE_KEY")

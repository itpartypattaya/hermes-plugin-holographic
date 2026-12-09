"""0.47.0: a reserve model with vectors of its own (embedding_reserve_url / _model / _key_env).

The requirement (a family assistant, 2026-12-10): the first model (Google gemini-embedding-2) has a spare endpoint of
the same model (OpenRouter google/gemini-embedding-2), and a third endpoint serves ANOTHER model (OpenAI
text-embedding-3-small) whose vectors live in another space. When neither endpoint of the first model can answer (no
key, or paused after an error), a message is still found by meaning: its vector is asked of the reserve model and
compared with the reserve model's own fact vectors — never with the first model's, which are in another space and
would point at the wrong fact. Fact vectors are kept for both models after each turn, so the reserve is ready before
it is needed; the first model's vectors are never overwritten by the reserve's. Without the new keys nothing changes.

Fake servers answer by host. The reserve's space is the first one's with its concept axes moved by three places: a
message's reserve vector compared with the first model's fact vectors lands on a decoy fact that shares no word with
the message, so mixing the two spaces shows as a wrong recall."""
from __future__ import annotations

import json
import urllib.error

import pytest

np = pytest.importorskip("numpy")

from hermes_plugin_holographic import embeddings  # noqa: E402
from test_holographic_embedding_spare import (FIRST, LATER, ON, PARAPHRASE, QUOTA, SPARE, WITH_SPARE,  # noqa: E402
                                              _Response, _embedded, _fill, _provider, fake_vector)

RESERVE = "reserve.example.com"
WITH_RESERVE = {**WITH_SPARE, "embedding_reserve_url": f"https://{RESERVE}/v1",
                "embedding_reserve_model": "other-small", "embedding_reserve_key_env": "RESERVE_KEY"}
RESERVE_TAG = f"https://{RESERVE}/v1/other-small"
# Words of three filler facts (apple, brick, cloud: axes 3, 4, 5 of the first space). The reserve moves the concepts
# of the backup fact (axes 0, 1, 2) onto exactly these axes, so in a mixed comparison this fact is the closest.
DECOY = "Apple, brick and cloud are the three Wi-Fi names."
SHIFT = 3


def reserve_vector(text: str) -> list[float]:
    """Another model: the first space's 40 concept axes moved by SHIFT places (the word-hash axes stay)."""
    v = np.asarray(fake_vector(text))
    v[:40] = np.roll(v[:40], SHIFT)
    return [float(x) for x in v]


class ThreeServers:
    """First, spare and reserve endpoints: records (host, model, key, inputs); a host in `down` answers HTTP 429 with
    an empty balance."""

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
        make = reserve_vector if host == RESERVE else fake_vector
        data = [{"object": "embedding", "index": i, "embedding": make(t)} for i, t in enumerate(body["input"])]
        return _Response(json.dumps({"data": data, "model": body["model"]}).encode())


@pytest.fixture
def servers(monkeypatch):
    fake = ThreeServers()
    monkeypatch.setattr(embeddings, "_OPENER", fake)
    monkeypatch.setenv("FIRST_KEY", "sk-first-not-real")
    monkeypatch.setenv("SPARE_KEY", "sk-or-spare-not-real")
    monkeypatch.setenv("RESERVE_KEY", "sk-reserve-not-real")
    return fake


def _rows(p, table: str) -> dict:
    return {fact_id: model for fact_id, model in p._store.read(f"SELECT fact_id, model FROM {table}")}


def _offered(p, question: str) -> str:
    return p.prefetch(question)


def _fill_with_decoy(p) -> tuple[int, int]:
    fact = _fill(p)
    return fact, p._store.add_fact(DECOY)


def test_first_model_down_message_found_through_the_reserve_models_own_vectors(tmp_path, servers):
    p = _provider(tmp_path, **WITH_RESERVE)
    fact, decoy = _fill_with_decoy(p)
    _embedded(p)
    first_tag = embeddings.Settings(ON).tag
    # both indexes are full, each under its own model, and the first model's vectors were not overwritten
    assert set(_rows(p, embeddings.VECTORS).values()) == {first_tag}
    assert set(_rows(p, embeddings.RESERVE_VECTORS).values()) == {RESERVE_TAG}
    assert fact in _rows(p, embeddings.VECTORS) and fact in _rows(p, embeddings.RESERVE_VECTORS)
    servers.down.update({FIRST, SPARE})
    p.prefetch("what is the weather in town today")  # both endpoints of the first model fail and are paused
    servers.requests.clear()
    block = _offered(p, LATER)  # no shared word: only meaning can find it
    assert f"#{fact} " in block
    assert f"#{decoy} " not in block  # the reserve's vector met the reserve's index, not the first model's
    assert servers.hosts() == [RESERVE]  # paused: neither endpoint of the first model is asked before the reply
    host, model, auth, _ = servers.requests[0]
    assert (model, auth) == ("other-small", "Bearer sk-reserve-not-real")
    p.shutdown()


def test_reserve_vector_never_compared_with_the_first_models_index(tmp_path, servers, monkeypatch):
    """The reserve made no fact vector yet (no key while the turns ran): with the first model down, the message gets
    no meaning at all rather than a reserve vector compared with the first model's vectors (the decoy)."""
    monkeypatch.delenv("RESERVE_KEY")
    p = _provider(tmp_path, **WITH_RESERVE)
    fact, decoy = _fill_with_decoy(p)
    _embedded(p)
    assert _rows(p, embeddings.RESERVE_VECTORS) == {}
    monkeypatch.setenv("RESERVE_KEY", "sk-reserve-not-real")
    servers.down.update({FIRST, SPARE})
    p.prefetch("what is the weather in town today")
    servers.requests.clear()
    block = _offered(p, LATER)
    assert f"#{decoy} " not in block and f"#{fact} " not in block
    assert RESERVE not in servers.hosts()  # no reserve vector of the fact: the message is not worth a call
    p.shutdown()


def test_first_model_up_reserve_not_asked_before_a_reply(tmp_path, servers):
    p = _provider(tmp_path, **WITH_RESERVE)
    fact, decoy = _fill_with_decoy(p)
    _embedded(p)
    assert fact in _rows(p, embeddings.RESERVE_VECTORS)  # the reserve is fed after turns, ready before it is needed
    servers.requests.clear()
    block = _offered(p, LATER)
    assert f"#{fact} " in block and f"#{decoy} " not in block
    assert servers.hosts() == [FIRST]
    p.shutdown()


def test_reserve_fact_vectors_made_while_the_first_model_is_out(tmp_path, servers):
    """The first model has no balance from the start: its paused endpoints get nothing, the reserve keeps up, and the
    first model's index stays empty rather than holding the reserve's vectors under its tag."""
    servers.down.update({FIRST, SPARE})
    p = _provider(tmp_path, **WITH_RESERVE)
    fact, decoy = _fill_with_decoy(p)
    _embedded(p)
    assert _rows(p, embeddings.VECTORS) == {}
    reserve = _rows(p, embeddings.RESERVE_VECTORS)
    assert fact in reserve and set(reserve.values()) == {RESERVE_TAG}
    servers.requests.clear()
    block = _offered(p, LATER)
    assert f"#{fact} " in block and f"#{decoy} " not in block
    assert servers.hosts() == [RESERVE]
    p.shutdown()


def test_first_models_floor_is_not_applied_to_the_reserve(tmp_path, servers):
    """embedding_min_score is a calibration of the first model's similarities: a floor no fake similarity reaches
    keeps the first model from offering anything, while the reserve, another model, judges by its own standout."""
    p = _provider(tmp_path, **{**WITH_RESERVE, "embedding_min_score": 0.99})
    fact, decoy = _fill_with_decoy(p)
    _embedded(p)
    assert f"#{fact} " not in _offered(p, LATER)  # the first model, under its floor
    servers.down.update({FIRST, SPARE})
    p.prefetch("what is the weather in town today")
    block = _offered(p, "Which machine keeps our data while we sleep?")
    assert f"#{fact} " in block and f"#{decoy} " not in block
    p.shutdown()


def test_stats_show_the_reserve(tmp_path, servers):
    p = _provider(tmp_path, **WITH_RESERVE)
    _fill_with_decoy(p)
    _embedded(p)
    stats = json.loads(p.handle_tool_call("fact_store", {"action": "stats"}))["search_by_meaning"]
    reserve = stats["reserve"]
    assert reserve["model"] == RESERVE_TAG and reserve["status"] == "ready"
    assert reserve["facts_with_vector"] == stats["facts_with_vector"] > 0
    assert "sk-" not in json.dumps(stats)
    servers.down.update({FIRST, SPARE})
    p.prefetch("what is the weather in town today")
    stats = json.loads(p.handle_tool_call("fact_store", {"action": "stats"}))["search_by_meaning"]
    assert stats["status"].endswith("reserve model in use")
    p.shutdown()


def test_forget_takes_the_reserve_vector_and_removing_the_reserve_drops_its_vectors(tmp_path, servers):
    p = _provider(tmp_path, **WITH_RESERVE)
    fact, decoy = _fill_with_decoy(p)
    _embedded(p)
    assert decoy in _rows(p, embeddings.RESERVE_VECTORS)
    p.handle_tool_call("fact_store", {"action": "remove", "fact_id": decoy})
    assert decoy not in _rows(p, embeddings.RESERVE_VECTORS)
    assert decoy not in _rows(p, embeddings.VECTORS)
    p.shutdown()
    # the reserve taken out of the config: no vector of a model no longer used stays in the file
    p = _provider(tmp_path, **WITH_SPARE)
    assert _rows(p, embeddings.RESERVE_VECTORS) == {}
    assert fact in _rows(p, embeddings.VECTORS)
    p.shutdown()


def test_no_key_for_either_endpoint_of_the_first_model_start_does_not_say_words_only(tmp_path, servers,
                                                                                       monkeypatch, caplog):
    monkeypatch.delenv("FIRST_KEY")
    monkeypatch.delenv("SPARE_KEY")
    p = _provider(tmp_path, **WITH_RESERVE)
    assert "words only" not in caplog.text
    assert "reserve model" in caplog.text
    fact, _ = _fill_with_decoy(p)
    _embedded(p)
    assert f"#{fact} " in _offered(p, PARAPHRASE)
    assert set(servers.hosts()) == {RESERVE}
    p.shutdown()


def test_reserve_settings():
    first = embeddings.Settings({**ON, "embedding_min_score": 0.6, "embedding_dimensions": 256,
                                 "embedding_space": "v2", "embedding_floor_admits": "on", "embedding_timeout": 2.0})
    config = {**ON, "embedding_min_score": 0.6, "embedding_dimensions": 256, "embedding_space": "v2",
              "embedding_floor_admits": "on", "embedding_timeout": 2.0}
    assert embeddings.reserve_settings_from(config, first) is None  # not set
    assert embeddings.reserve_settings_from(WITH_RESERVE, None) is None  # embeddings off
    reserve = embeddings.reserve_settings_from({**config, "embedding_reserve_url": f"https://{RESERVE}/v1",
                                                "embedding_reserve_model": "other-small",
                                                "embedding_reserve_key_env": "RESERVE_KEY"}, first)
    assert (reserve.url, reserve.model, reserve.key_env) == (f"https://{RESERVE}/v1", "other-small", "RESERVE_KEY")
    # the first model's calibration and identity are not carried over; the request settings are
    assert (reserve.min_score, reserve.dimensions, reserve.space, reserve.floor_admits) == (None, None, "", False)
    assert reserve.timeout == 2.0 and reserve.tag == RESERVE_TAG
    bare = embeddings.reserve_settings_from({**ON, "embedding_reserve_url": "https://api.openai.com/v1"}, first)
    assert (bare.model, bare.key_env) == ("text-embedding-3-small", "OPENAI_API_KEY")  # the keys' usual defaults
    same = {**ON, "embedding_reserve_url": f"https://{FIRST}/v1/", "embedding_reserve_model": "fake-1",
            "embedding_reserve_key_env": "FIRST_KEY"}
    assert embeddings.reserve_settings_from(same, embeddings.Settings(ON)) is None  # the first model is no reserve


def test_reserve_vectors_survive_the_first_models_catch_up(tmp_path, servers, monkeypatch):
    """fact_embeddings holds one vector per fact, and a vector of another tag there is overwritten by the next catch-up
    (so 40 OpenAI vectors of a store went when it moved to gemini-embedding-2, 2026-12-10). The reserve's vectors,
    made while the first model was out, must stay — the same rows, not made again — when the first model is back and
    makes its own."""
    servers.down.update({FIRST, SPARE})
    p = _provider(tmp_path, **WITH_RESERVE)
    fact, _ = _fill_with_decoy(p)
    _embedded(p)
    before = {r[0]: tuple(r[1:]) for r in p._store.read(
        f"SELECT fact_id, model, text_hash, revision FROM {embeddings.RESERVE_VECTORS}")}
    assert fact in before and _rows(p, embeddings.VECTORS) == {}
    servers.down.clear()
    later = embeddings._now() + 3600  # the first model's pause is over
    monkeypatch.setattr(embeddings, "_now", lambda: later)
    servers.requests.clear()
    _embedded(p)
    assert FIRST in servers.hosts() and RESERVE not in servers.hosts()  # nothing of the reserve made again
    first = _rows(p, embeddings.VECTORS)
    assert fact in first and set(first.values()) == {embeddings.Settings(ON).tag}
    after = {r[0]: tuple(r[1:]) for r in p._store.read(
        f"SELECT fact_id, model, text_hash, revision FROM {embeddings.RESERVE_VECTORS}")}
    assert after == before
    p.shutdown()


# 0.47.1 — review of 0.47.0 (Codex, 2026-12-10)


def test_spare_in_use_is_not_called_reserve_in_use(tmp_path, servers):
    """With the first endpoint down but its spare answering, the first model still serves recall: stats must say the
    spare is in use, not the reserve."""
    p = _provider(tmp_path, **WITH_RESERVE)
    _fill_with_decoy(p)
    _embedded(p)
    servers.down.add(FIRST)
    p.prefetch("what is the weather in town today")
    status = json.loads(p.handle_tool_call("fact_store", {"action": "stats"}))["search_by_meaning"]["status"]
    assert "spare endpoint in use" in status and "reserve model" not in status
    p.shutdown()


def test_a_slow_first_model_does_not_take_the_reserves_turn(tmp_path, servers, monkeypatch):
    """The first model's measured speed lets not even one fact fit in what is left of the turn: the reserve, another
    endpoint, still gets its turn instead of the whole catch-up ending."""
    p = _provider(tmp_path, **WITH_RESERVE)
    fact, _ = _fill_with_decoy(p)
    monkeypatch.setattr(p._embedder, "fact_batch", lambda *a, **k: 0)
    p.sync_turn("x", "y")
    assert _rows(p, embeddings.VECTORS) == {}
    assert fact in _rows(p, embeddings.RESERVE_VECTORS)
    p.shutdown()

"""search_meaning_reserve: when the words fill the whole limit, up to N tail slots go to the store's closest
meaning facts (words-first kept). Off by default — the reviewed words-first splice, unchanged.

The case is the compressed similarity band of the 2026-12-04 measurement: a model whose similarities all sit
high and close. The fact asked for shares no word with the query, so only meaning can bring it; the words'
facts sit at a cosine just under the semantic top, so beyond_words' bar (the best word fact's cosine + 0.06)
is never cleared, and by_meaning's fill never runs on a full pool. The fake endpoint of the 0.14.0 tests
answers with vectors of a chosen cosine: the word facts at 0.84, the asked fact at 0.85 — a bar of 0.90
nothing beats, while the floor alone admits.
"""
from __future__ import annotations

import json
import math

import pytest

np = pytest.importorskip("numpy")

from hermes_plugin_holographic import embeddings  # noqa: E402
import test_holographic_v0140_embeddings as base  # noqa: E402

QUERY = "nightly backup schedule"
ASKED = base.PARAPHRASE  # "Which machine copies our data while we sleep?" — shares no word with QUERY
ASKED2 = "A machine copies our data as we sleep"  # a second paraphrase, same vector as ASKED
WORD_COS, ASKED_COS, FLOOR = 0.84, 0.85, 0.82
COUNT = 10  # the default limit: the word pool fills it exactly


def _crafted(text: str) -> list[float]:
    """The message's vector is the first axis; a fact's is at its chosen cosine to it, each on an axis of its own."""
    vector = [0.0] * base.DIM
    if text == QUERY:
        vector[0] = 1.0
        return vector
    if "machine copies" in text.lower():
        cosine, axis = ASKED_COS, 2
    else:
        cosine, axis = WORD_COS, 1
    vector[0], vector[axis] = cosine, math.sqrt(1.0 - cosine * cosine)
    return vector


@pytest.fixture
def endpoint(monkeypatch):
    fake = base.FakeEndpoint()
    monkeypatch.setattr(embeddings, "_OPENER", fake)
    monkeypatch.setenv("TEST_EMBEDDINGS_KEY", "test-key")
    monkeypatch.setattr(base, "fake_vector", _crafted)
    return fake


def _store(tmp_path, name: str, words: int = COUNT, **config):
    settings = {"embedding_min_score": FLOOR, "embedding_floor_admits": "on"}
    settings.update(config)
    p = base._provider(tmp_path, name, **base.ON, **settings)
    for i in range(words):
        p._store.add_fact(f"The backup note number {i} runs on shelf {i}")
    asked = p._store.add_fact(ASKED)
    p.sync_turn("hello", "hi")  # after the turn: a vector for every fact
    return p, asked


def _search(p, **args):
    return json.loads(p.handle_tool_call("fact_store", {"action": "search", "query": QUERY, **args}))


def test_off_by_default_the_full_word_pool_hides_the_paraphrase(tmp_path, endpoint):
    """The case as it stands: the pool is full, beyond_words' bar is 0.90, nothing beats it, the store's
    closest meaning fact stays hidden. The reserve off changes nothing — the reviewed splice."""
    p, asked = _store(tmp_path, "off.db")
    out = _search(p)
    assert out["count"] == COUNT and asked not in [f["fact_id"] for f in out["results"]]
    assert all(f.get("match") != "meaning" for f in out["results"])


def test_the_reserve_gives_the_tail_slot_to_the_closest_meaning_fact(tmp_path, endpoint):
    """Words-first kept: the words' own tail yields, the asked fact takes the last slot as a meaning match."""
    p, asked = _store(tmp_path, "reserve.db", search_meaning_reserve=2)
    out = _search(p)
    ids = [f["fact_id"] for f in out["results"]]
    assert len(ids) == COUNT and ids[-1] == asked
    assert out["results"][-1]["match"] == "meaning" and all(f.get("match") != "meaning" for f in out["results"][:-1])
    # the words' head stays as the blend ranked it: the tail (the lowest-ranked word facts) is what yielded
    whole = _search(p)  # a second run must not drift: the splice is stateless
    assert [f["fact_id"] for f in whole["results"]] == ids


def test_two_meaning_facts_take_two_slots(tmp_path, endpoint):
    p, asked = _store(tmp_path, "two.db", search_meaning_reserve=2)
    asked2 = p._store.add_fact(ASKED2)
    p.sync_turn("hello", "hi")  # a vector for the fact added meanwhile
    out = _search(p)
    ids = [f["fact_id"] for f in out["results"]]
    assert len(ids) == COUNT and ids[-2:] == [asked, asked2]
    assert all(f["match"] == "meaning" for f in out["results"][-2:])


def test_nothing_reaches_the_floor_the_pool_stays_whole(tmp_path, endpoint):
    """A floor the facts do not reach admits no one: no empty slots are given away."""
    p, asked = _store(tmp_path, "unreachable.db", search_meaning_reserve=2, embedding_min_score=0.9)
    out = _search(p)
    assert out["count"] == COUNT and asked not in [f["fact_id"] for f in out["results"]]


def test_a_short_pool_keeps_the_fill_path_and_the_reserve_does_not_double_apply(tmp_path, endpoint):
    p, asked = _store(tmp_path, "short.db", words=3, search_meaning_reserve=2)
    out = _search(p)
    ids = [f["fact_id"] for f in out["results"]]
    assert asked in ids and len(ids) == 4  # 3 words + the asked fact by the fill; the reserve adds nothing
    assert all(f["match"] == "meaning" for f in out["results"] if f["fact_id"] == asked)


def test_the_setting_parses_and_clamps(tmp_path, endpoint):
    p, _ = _store(tmp_path, "parse.db", search_meaning_reserve="3", words=1)
    assert p._search_meaning_reserve == 3
    bad, _ = _store(tmp_path, "bad.db", search_meaning_reserve="abc", words=1)
    assert bad._search_meaning_reserve == 0
    high, _ = _store(tmp_path, "high.db", search_meaning_reserve="99", words=1)
    assert high._search_meaning_reserve == 10

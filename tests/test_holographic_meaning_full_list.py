"""PR #249: fact_store search by meaning when the words fill the whole limit and the model's similarities sit in a
narrow band (e5-large: every fact at 0.74-0.85). The fact asked for shares no word with the query and is the store's
closest, yet it can never be 0.06 closer than the best word fact. With embedding_floor_admits on and a floor set, being
at or above the floor and closer than the words is enough; the words' facts all stay.

The fake endpoint of the 0.14.0 tests answers with vectors of a chosen cosine to the query.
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
COUNT = 10  # the default limit: the word facts fill it exactly
FLOOR = {"embedding_floor_admits": "on", "embedding_min_score": 0.82}


@pytest.fixture
def band(monkeypatch):
    """Cosine of each fact to the query, by a piece of its text; 0.84 for the rest (the words' facts)."""
    cosines = {"machine copies": 0.85}

    def crafted(text):
        vector = [0.0] * base.DIM
        if text.startswith(("nightly", "Where does")):
            vector[0] = 1.0
            return vector
        cosine = next((c for piece, c in cosines.items() if piece in text), 0.84)
        vector[0], vector[1] = cosine, math.sqrt(1.0 - cosine * cosine)
        return vector

    monkeypatch.setattr(embeddings, "_OPENER", base.FakeEndpoint())
    monkeypatch.setenv("TEST_EMBEDDINGS_KEY", "test-key")
    monkeypatch.setattr(base, "fake_vector", crafted)
    return cosines


@pytest.fixture
def store(tmp_path, band):
    made = []

    def make(asked=ASKED, words=COUNT, text="The backup note number {} runs on shelf {}", **config):
        p = base._provider(tmp_path, f"{len(made)}.db", **base.ON, **config)
        made.append(p)
        held = [p._store.add_fact(text.format(i, i)) for i in range(words)]
        asked_id = p._store.add_fact(asked)
        p.sync_turn("hello", "hi")  # after the turn: a vector for every fact
        assert len(base._vectors(p)) == words + 1
        return p, held, asked_id
    yield make
    for p in made:
        p.shutdown()


def _search(p, query=QUERY, **args):
    found = json.loads(p.handle_tool_call("fact_store", {"action": "search", "query": query, **args}))["results"]
    return ([f["fact_id"] for f in found if f.get("match") != "meaning"],
            [f["fact_id"] for f in found if f.get("match") == "meaning"])


def test_the_closest_fact_comes_after_a_full_list_of_words(store):
    p, held, asked = store(**FLOOR)
    words, meaning = _search(p)
    assert sorted(words) == sorted(held) and meaning == [asked]


def test_a_list_of_one_keeps_its_word_fact(store):
    p, held, asked = store(**FLOOR)
    words, meaning = _search(p, limit=1)
    assert len(words) == 1 and words[0] in held and meaning == [asked]


@pytest.mark.parametrize("config", [
    {},
    {"embedding_min_score": 0.82},  # a floor, not the whole test
    {"embedding_floor_admits": "on"},  # no floor to rely on
])
def test_without_the_floor_as_the_whole_test_the_bar_stays(store, config):
    p, held, _ = store(**config)
    words, meaning = _search(p)
    assert sorted(words) == sorted(held) and meaning == []


def test_a_fact_under_the_floor_stays_out(store):
    p, held, _ = store(embedding_floor_admits="on", embedding_min_score=0.86)
    words, meaning = _search(p)
    assert sorted(words) == sorted(held) and meaning == []


def test_a_fact_no_closer_than_the_words_stays_out(store, band):
    band["machine copies"] = 0.83  # above the floor, under the words' 0.84
    p, held, _ = store(**FLOOR)
    words, meaning = _search(p)
    assert sorted(words) == sorted(held) and meaning == []


def test_a_fact_about_somebody_else_stays_out(store, band):
    band["Lena"] = 0.85
    p, held, _ = store(asked="Lena hides hers under the mat", text="Peter wrote backup key note {} on shelf {}", **FLOOR)
    words, meaning = _search(p, "Where does Peter keep the backup key")
    assert sorted(words) == sorted(held) and meaning == []


def test_a_short_list_is_filled_as_before(store):
    p, held, asked = store(words=3, **FLOOR)
    words, meaning = _search(p)
    assert sorted(words) == sorted(held) and meaning == [asked]

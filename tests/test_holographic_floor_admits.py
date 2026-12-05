"""embedding_floor_admits: with a floor set (embedding_min_score), the floor alone admits a fact to recall and to
search by meaning. Off by default — then the z bar (sqrt(2 ln N) + margin) decides, as before.

The case is a model whose similarities all sit high and close. Measured 2026-12-04 with e5-large on a store about one
subject (471 facts): a message was 0.74-0.85 from every fact, so the fact asked for — the closest, at 0.85 — stood
3.2 standard deviations above the message's mean where the bar was 3.95, and nothing came by meaning. The fake
endpoint of the 0.14.0 tests answers here with vectors of a chosen cosine to the message: the fact asked for at
0.845, the rest spread evenly over 0.74-0.82."""
from __future__ import annotations

import json
import math
import re

import pytest

np = pytest.importorskip("numpy")

from hermes_plugin_holographic import embeddings  # noqa: E402
import test_holographic_v0140_embeddings as base  # noqa: E402

ASKED = 0.845  # the cosine of the fact asked for
BAND = [0.74 + 0.08 * (i + 0.5) / 25 for i in range(25)]  # of the 25 others, evenly over 0.74-0.82
IDS = list(range(1, 27))
ASKED_ID = IDS[-1]
FLOOR = 0.82


def _meaning(floor_admits: bool) -> embeddings.Meaning:
    return embeddings.Meaning(IDS, BAND + [ASKED], 0.3, None, floor_admits)


def test_the_z_bar_holds_the_closest_fact_back_and_the_floor_alone_lets_it_in():
    """The shape of the measurement: the fact asked for is the closest by a wide margin in cosine and still not far
    enough in standard deviations, because every other fact is close too. Nothing changes for a message without a
    floor, and a floor the fact does not reach admits it no more than before."""
    plain, admitting = _meaning(False), _meaning(True)
    for margin in (embeddings.RECALL_MARGIN, embeddings.SEARCH_MARGIN):
        assert plain.z(ASKED_ID) < embeddings.z_bar(len(IDS), margin), "the case: the closest fact is under the bar"
        assert not plain.standout(ASKED_ID, margin, FLOOR), "with the floor set alone the bar still holds it back"
        assert admitting.standout(ASKED_ID, margin, FLOOR), "with embedding_floor_admits on the floor admits it"
        assert not admitting.standout(ASKED_ID, margin, 0.9), "a floor the fact does not reach: no"
        assert admitting.standout(ASKED_ID, margin, None) is False
        assert plain.standout(ASKED_ID, margin, None) is False  # no floor: the switch changes nothing
        for other in IDS[:-1]:
            assert not plain.standout(other, margin, FLOOR) and not admitting.standout(other, margin, FLOOR)


@pytest.mark.parametrize("value, on", [
    (None, False), ("off", False), ("no", False), ("maybe", False), (0, False), (False, False),
    ("on", True), (True, True), ("yes", True), ("YES", True), ("1", True), (1, True),
])
def test_the_setting_is_off_unless_asked_for(value, on):
    assert embeddings.Settings({} if value is None else {"embedding_floor_admits": value}).floor_admits is on


def _crafted(text: str) -> list[float]:
    """The message's vector is the first axis; a fact's is at its chosen cosine to it, each on an axis of its own."""
    vector = [0.0] * base.DIM
    if "machine copies" in text.lower():
        vector[0] = 1.0
        return vector
    if "OES box" in text:
        cosine, axis = ASKED, 1
    else:
        number = int(re.search(r"number (\d+)", text).group(1))
        cosine, axis = BAND[number], 2 + number
    vector[0], vector[axis] = cosine, math.sqrt(1.0 - cosine * cosine)
    return vector


@pytest.fixture
def endpoint(monkeypatch):
    fake = base.FakeEndpoint()
    monkeypatch.setattr(embeddings, "_OPENER", fake)
    monkeypatch.setenv("TEST_EMBEDDINGS_KEY", "test-key")
    monkeypatch.setattr(base, "fake_vector", _crafted)
    return fake


def _provider(tmp_path, name: str, **config):
    p = base._provider(tmp_path, name, **base.ON, **config)
    _, (asked,) = base._fill(p, base.BACKUP)  # the paraphrase shares no word with it: only meaning can bring it
    p.sync_turn("hello", "hi")  # after the turn: a vector for every fact
    return p, asked


def test_a_paraphrase_is_recalled_by_meaning_only_when_the_floor_admits(tmp_path, endpoint):
    held, asked = _provider(tmp_path, "held.db", embedding_min_score=FLOOR)
    admitting, _ = _provider(tmp_path, "admitting.db", embedding_min_score=FLOOR, embedding_floor_admits="on")
    unreachable, _ = _provider(tmp_path, "unreachable.db", embedding_min_score=0.9, embedding_floor_admits="on")
    for p in (held, admitting, unreachable):
        meaning = p._meaning_of(base.PARAPHRASE, before_turn=True)
        assert meaning.sims[asked] == pytest.approx(ASKED, abs=1e-6)  # the closest, by far, in cosine
        found = p._retriever.by_meaning(meaning, exclude=set(), limit=3, margin=embeddings.RECALL_MARGIN,
                                        min_score=p._embedding.min_score)
        assert len(found) == (1 if p is admitting else 0)

    assert base._by_meaning(held.prefetch(base.PARAPHRASE)) == []  # the bar holds it back, as before
    block = admitting.prefetch(base.PARAPHRASE)
    assert base._by_meaning(block) == [line for line in block.splitlines() if f"#{asked} " in line]
    assert base._by_meaning(unreachable.prefetch(base.PARAPHRASE)) == []  # a floor above the fact: no

    def by_meaning(p) -> list[int]:
        found = json.loads(p.handle_tool_call("fact_store", {"action": "search", "query": base.PARAPHRASE}))["results"]
        return [f["fact_id"] for f in found if f.get("match") == "meaning"]

    assert by_meaning(held) == [] and by_meaning(admitting) == [asked] and by_meaning(unreachable) == []
    for p in (held, admitting, unreachable):
        p.shutdown()

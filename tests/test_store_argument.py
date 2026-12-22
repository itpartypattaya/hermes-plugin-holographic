"""Review 2026-12-22, findings 20 and 21: a fact number of one store never touches another store's fact.

Requirement: the store received from my PC and the agent's own store both number facts from 1. A write about a
received fact changes that one or nothing. When the received store is gone from the configuration, a call that still
names it is refused before anything is read or changed (21). A merge that takes in a number I was shown only from the
received store is refused, as a change of it is (20): there is no unmerge."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from test_bridge_f4 import QUESTION, SECRET, SHARED, STORE, make_received
from test_bridge_f4 import provider as f4_provider
from test_bridge_f4 import turn as f4_turn

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.store import MemoryStore

TWIN = "Mirela waters the fern each Sunday"


@pytest.fixture
def home(_isolated_hermes_home):
    yield _isolated_hermes_home
    MemoryStore._shared.clear()


def _dump(store) -> list:
    return [[tuple(r) for r in store.read(f"SELECT * FROM {table}")]
            for table in ("facts", "fact_versions", "forgotten", "fact_merges", "fact_confirmations")]


CALLS = [("fact_store", {"action": "forget", "fact_id": 2}),
         ("fact_store", {"action": "remove", "fact_id": 2}),
         ("fact_store", {"action": "change", "fact_id": 2, "content": "Mirela sold the fern"}),
         ("fact_store", {"action": "update", "fact_id": 2, "content": "Mirela sold the fern"}),
         ("fact_store", {"action": "merge", "fact_id": 1, "from": [2]}),
         ("fact_store", {"action": "add", "content": "Mirela bought a palm"}),
         ("fact_store", {"action": "search", "query": "fern"}),
         ("fact_store", {"action": "history", "fact_id": 2}),
         ("fact_feedback", {"action": "unhelpful", "fact_id": 2})]


@pytest.mark.parametrize("tool, args", CALLS, ids=[a["action"] for _, a in CALLS])
def test_a_store_that_is_not_configured_any_more_is_refused(tmp_path, tool, args):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64})
    p.initialize(session_id="s1")
    for text in (SHARED, TWIN):
        p._store.add_fact(text)
    before = _dump(p._store)
    answer = p.handle_tool_call(tool, {**args, "store": "received:pc"})
    assert "Nothing was read or changed" in json.loads(answer)["error"]
    assert "fern" not in answer
    assert _dump(p._store) == before
    # without a store, or with an empty one, the call is about the agent's own store as always
    for own in ({}, {"store": ""}, {"store": None}):
        found = json.loads(p.handle_tool_call("fact_store", {"action": "search", "query": "fern", **own}))
        assert len(found["results"]) == 2
    p.shutdown()
    MemoryStore._shared.clear()


@pytest.mark.parametrize("from_", [[1], 1, [3, 1]], ids=["list", "number", "among others"])
def test_a_merge_of_a_number_shown_only_from_the_received_store_is_refused(home, from_):
    rid, = make_received(home, SECRET)
    p = f4_provider(home)
    one, two, three = (p._store.add_fact(t) for t in (SHARED, TWIN, "Mirela waters the fern on Sundays"))
    assert rid == one == 1
    f4_turn(p)
    assert f"{STORE}#1" in p.prefetch(QUESTION)
    before = _dump(p._store)
    answer = json.loads(p.handle_tool_call("fact_store", {"action": "merge", "fact_id": two, "from": from_}))
    assert f'store: "{STORE}"' in answer.get("error", ""), answer
    assert _dump(p._store) == before
    # once the usual store has shown its own #1, the merge is what it says
    p.handle_tool_call("fact_store", {"action": "search", "query": "fern"})
    done = json.loads(p.handle_tool_call("fact_store", {"action": "merge", "fact_id": two, "from": from_}))
    assert one in done.get("merged", []), done
    p.shutdown()

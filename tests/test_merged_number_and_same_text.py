"""Review 2026-12-22, findings 38 and 39: what the agent tells the person about a fact that is not where it was.

Requirements, in the person's words:
- a fact that was merged is not "perhaps forgotten": the agent is told which fact holds it now, whatever it tried to do
  with the old number, and nothing is changed (38);
- I asked to forget a text, and the same text is still kept in another fact's history: I am told, with the number, so
  that I can have it deleted too (39)."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.store import MemoryStore

ELM, OAK = "Tola Venn lives on Elm street", "Tola Venn lives on Oak street"


@pytest.fixture
def p(tmp_path):
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64})
    provider.initialize(session_id="s1")
    yield provider
    provider.shutdown()
    MemoryStore._shared.clear()


def _call(p, tool="fact_store", **args):
    return json.loads(p.handle_tool_call(tool, args))


def _add(p, text) -> int:
    return _call(p, action="add", content=text)["fact_id"]


# -- 38 ----------------------------------------------------------------------------------------------------------------

CALLS = {
    "change": {"action": "change", "content": OAK}, "correct": {"action": "correct", "content": OAK},
    "correct the date": {"action": "correct", "valid_from": "2024-01-01"},
    "end": {"action": "end"}, "revert": {"action": "revert"}, "update": {"action": "update", "content": OAK},
    "keywords": {"action": "update", "keywords": ["home"]}, "helpful": {"tool": "fact_feedback", "action": "helpful"},
    "confirmed": {"tool": "fact_feedback", "action": "confirmed"},
}


@pytest.mark.parametrize("call", list(CALLS))
@pytest.mark.parametrize("conditional", [False, True])
def test_a_merged_number_names_the_fact_that_holds_it(p, call, conditional):
    first, copy = _add(p, "Tola Venn lives in the house on Elm street"), _add(p, ELM)
    _call(p, action="merge", fact_id=first, accept_loss=True, **{"from": [copy]})
    root = _add(p, "Tola Venn lives on Elm street in Luma")  # and merged once more: the last one is named
    _call(p, action="merge", fact_id=root, accept_loss=True, **{"from": [first]})
    before = _call(p, action="history", fact_id=root)
    args = dict(CALLS[call])
    if conditional:
        args["expect"] = {str(copy): p._store.head_versions([copy])[copy][0]}
    error = _call(p, args.pop("tool", "fact_store"), fact_id=copy, **args)["error"]
    assert f"#{copy} was merged into #{root}" in error and "nothing was changed" in error.lower(), error
    assert "forgotten" not in error and "does not exist" not in error, error
    assert _call(p, action="history", fact_id=root) == before


def test_so_does_an_add_that_supersedes_it(p):
    keep, copy = _add(p, "Tola Venn lives in the house on Elm street"), _add(p, ELM)
    _call(p, action="merge", fact_id=keep, accept_loss=True, **{"from": [copy]})
    error = _call(p, action="add", content=OAK, supersedes=copy)["error"]
    assert f"#{copy} was merged into #{keep}" in error and "Not stored" in error, error
    assert [f["fact_id"] for f in p._store.list_facts()] == [keep]


def test_a_number_nobody_knows_is_said_as_before(p):
    fact = _add(p, ELM)
    _call(p, action="forget", fact_id=fact)
    for number in (fact, 999):
        assert "does not exist (it may have been forgotten)" in _call(p, action="end", fact_id=number)["error"]


# -- 39 ----------------------------------------------------------------------------------------------------------------

def test_forget_names_the_fact_whose_history_keeps_the_text(p):
    moved = _add(p, ELM)
    _call(p, action="correct", fact_id=moved, content=OAK)
    again = _add(p, ELM)
    answer = _call(p, action="forget", fact_id=again)
    assert answer["forgotten"] is True and answer["same_text_in"] == [moved]
    assert f"#{moved}" in answer["hint"] and "history" in answer["hint"]
    assert ELM not in json.dumps(answer), "the text itself is not repeated"
    assert ELM in json.dumps(_call(p, action="history", fact_id=moved)), "what the answer says is so"
    assert "same_text_in" not in _call(p, action="forget", fact_id=moved)


def test_an_earlier_text_of_the_forgotten_fact_counts_too_and_a_merged_copy_deleted_with_it_does_not(p):
    keep, copy = _add(p, ELM), _add(p, "Tola Venn has a house on Elm street")
    _call(p, action="merge", fact_id=keep, accept_loss=True, **{"from": [copy]})
    _call(p, action="correct", fact_id=keep, content=OAK)
    current = _add(p, ELM)
    answer = _call(p, action="forget", fact_id=keep)
    assert answer["merged_copies"] == [copy] and answer["same_text_in"] == [current]


def test_an_ordinary_forget_answers_as_before(p):
    fact = _add(p, ELM)
    _add(p, OAK)
    assert set(_call(p, action="forget", fact_id=fact)) == {"fact_id", "forgotten", "versions", "scrub", "hint"}

"""Review 2026-12-22, findings 22-25: a date fix and an undo keep what they should, and say what they do not.

Requirements, in the person's words:
- I merged two facts that say the same, then fixed the start date: the merged copy's words are still that fact, and do
  not come back as a new one; undoing the date fix changes nothing in that either (22);
- when I undo a change and another fact had been merged into the text I take back, I am told that fact left the present
  with it, and can have it back (23);
- my own words the memory once took ("I updated my passport in March") come back when I undo a change of them; a
  password does not (24);
- how often a text was shown and marked helpful is counted for that text, not for the one an undo brings back or a
  change puts in its place (25)."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.store import MemoryStore

LIVES, RESIDES = "Orin Vale lives in Luma", "Orin Vale resides in Luma"


@pytest.fixture
def make(tmp_path):
    made = []

    def provider(session="s1", **init):
        p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64})
        p.initialize(session_id=session, **init)
        made.append(p)
        return p
    yield provider
    for p in made:
        p.shutdown()
    MemoryStore._shared.clear()


@pytest.fixture
def p(make):
    return make()


def _call(p, tool="fact_store", **args):
    answer = json.loads(p.handle_tool_call(tool, args))
    assert "error" not in answer, answer
    return answer


def _current(p) -> dict[int, str]:
    return {r["fact_id"]: r["content"] for r in _call(p, action="list")["facts"]}


# -- 22: a date fix -----------------------------------------------------------------------------------------------------

def _merged(p) -> tuple[int, int]:
    keep, copy = (_call(p, action="add", content=t, origin="said")["fact_id"] for t in (LIVES, RESIDES))
    assert _call(p, action="merge", fact_id=keep, **{"from": [copy]})["merged"] == [copy]
    return keep, copy


def test_a_merged_copy_stays_the_same_fact_after_a_date_fix_and_its_undo(p):
    keep, copy = _merged(p)
    for step in ({"action": "correct", "valid_from": "2024-05-01"}, {"action": "correct", "valid_from": "2024-06-01"},
                 {"action": "revert"}, {"action": "revert"}):
        _call(p, fact_id=keep, **step)
        again = _call(p, action="add", content=RESIDES)
        assert (again["status"], again["fact_id"], again.get("merged_from")) == ("exists", keep, copy), step
        assert _current(p) == {keep: LIVES}
    assert [c["fact_id"] for c in _call(p, action="history", fact_id=keep)["merged_from"]] == [copy]


def test_a_copy_merged_after_the_date_fix_survives_its_undo(p):
    keep = _call(p, action="add", content=LIVES)["fact_id"]
    _call(p, action="correct", fact_id=keep, valid_from="2024-05-01")
    copy = _call(p, action="add", content=RESIDES)["fact_id"]
    _call(p, action="merge", fact_id=keep, **{"from": [copy]})
    undone = _call(p, action="revert", fact_id=keep)
    assert "merged_copies_left" not in undone  # it says the same text: nothing left the present
    assert _call(p, action="add", content=RESIDES)["fact_id"] == keep and _current(p) == {keep: LIVES}


def test_one_person_still_raises_trust_once_after_a_date_fix(p, make):
    keep, copy = (_call(p, action="add", content=t)["fact_id"] for t in (LIVES, RESIDES))
    ann = {"user_id": "ann"}
    later = make("s2", **ann)
    _call(later, "fact_feedback", action="confirmed", fact_id=copy)
    _call(later, action="merge", fact_id=keep, **{"from": [copy]})
    _call(later, action="correct", fact_id=keep, valid_from="2024-05-01")
    trust = later._store.read("SELECT trust_score FROM facts")[0][0]
    third = make("s3", **ann)
    assert _call(third, "fact_feedback", action="confirmed", fact_id=keep)["trust_score"] == trust


def test_after_a_new_text_the_copy_is_the_past_as_before(p):
    keep, _ = _merged(p)
    _call(p, action="correct", fact_id=keep, valid_from="2024-05-01")
    _call(p, action="change", fact_id=keep, content="Orin Vale lives in Vela")
    again = _call(p, action="add", content=RESIDES)
    assert (again["status"], again["fact_id"]) == ("past_version", keep)


# -- 23: a revert past a merge --------------------------------------------------------------------------------------------

def test_a_revert_names_the_copies_that_leave_the_present_with_the_text(p):
    keep = _call(p, action="add", content="Orin Vale lives in Vela")["fact_id"]
    _call(p, action="change", fact_id=keep, content=LIVES)
    copy = _call(p, action="add", content=RESIDES)["fact_id"]
    _call(p, action="merge", fact_id=keep, **{"from": [copy]})
    undone = _call(p, action="revert", fact_id=keep)
    assert undone["status"] == "reverted" and undone["merged_copies_left"] == [copy]
    assert f"#{copy}" in undone["hint"] and "add" in undone["hint"]
    # nothing of it is lost: its history is there, and its text can be a fact again
    assert [v["content"] for v in _call(p, action="history", fact_id=copy)["versions"]] == [RESIDES]
    back = _call(p, action="add", content=RESIDES)
    assert back["status"] == "added" and RESIDES in _current(p).values()


def test_undoing_a_resume_names_them_too(p):
    keep = _call(p, action="add", content="Orin Vale lives in Vela")["fact_id"]
    _call(p, action="end", fact_id=keep)
    _call(p, action="change", fact_id=keep, content=LIVES)
    copy = _call(p, action="add", content=RESIDES)["fact_id"]
    _call(p, action="merge", fact_id=keep, **{"from": [copy]})
    undone = _call(p, action="revert", fact_id=keep)
    assert undone["ended"] and undone["merged_copies_left"] == [copy] and f"#{copy}" in undone["hint"]


def test_a_revert_with_no_merge_answers_as_before(p):
    keep, _ = _merged(p)  # merged into the text the revert brings back: it stays that fact's
    _call(p, action="change", fact_id=keep, content="Orin Vale lives in Vela")
    undone = _call(p, action="revert", fact_id=keep)
    assert set(undone) == {"fact_id", "status", "current_version", "version_id"}
    assert _call(p, action="add", content=RESIDES)["fact_id"] == keep


# -- 24: the person's own words ---------------------------------------------------------------------------------------------

MINE = "I updated my passport in March as you asked."


@pytest.mark.parametrize("origin", ["said", "confirmed"])
@pytest.mark.parametrize("leave", [{"action": "change", "content": "The passport is valid until 2036"},
                                   {"action": "end"}], ids=["change", "end"])
def test_the_persons_own_words_come_back(p, origin, leave):
    fact = _call(p, action="add", content=MINE, origin=origin)["fact_id"]
    _call(p, fact_id=fact, **leave)
    assert _call(p, action="revert", fact_id=fact)["status"] == "reverted"
    assert _current(p) == {fact: MINE}


@pytest.mark.parametrize("content, origin", [("Wi-Fi password: Qwerty1234", "said"), (MINE, "inferred"), (MINE, None)],
                         ids=["a password", "the agent's report", "nobody knows whose"])
def test_what_the_screen_refuses_whoever_said_it_does_not(p, content, origin):
    fact = p._store.add_fact_status(content, source={"via": "tool", "origin": origin})[0]  # stored before the rule
    p._store.change_fact(fact, "The router stands in the hall")
    answer = json.loads(p.handle_tool_call("fact_store", {"action": "revert", "fact_id": fact}))
    assert answer["error"].startswith("not reverted") and _current(p) == {fact: "The router stands in the hall"}


def test_the_bridge_brings_the_persons_words_back_and_no_password(tmp_path):
    from test_bridge_f1 import OTHER, PAIR, _begin
    from test_bridge_f2 import _add, _one, _op, _open, _revision, _state
    store = _open(tmp_path / "received.db")
    store.bridge_identify(PAIR, create=True)
    assert _begin(store)["result"] == "epoch"
    try:
        kept = _add(store, 1, MINE, origin="said")["fact_id"]
        first = _state(store, kept)
        assert _one(store, _op("change", 2, kept, first, revision=_revision(OTHER)))["result"] == "changed"
        back = _one(store, _op("revert", 3, kept, _state(store, kept), restore_of=first["version_id"]))
        assert back["result"] == "reverted" and back["target"]["version_id"] == first["version_id"]
        secret = store.add_fact_status("Wi-Fi password: Qwerty1234", source={"via": "bridge", "origin": "said"})[0]
        first = _state(store, secret)
        store.change_fact(secret, "The router stands in the hall")
        answer = _one(store, _op("revert", 4, secret, _state(store, secret), restore_of=first["version_id"]))
        assert answer["result"] == "screened"
    finally:
        store.close()
        MemoryStore._shared.clear()


# -- 25: whose counts -------------------------------------------------------------------------------------------------------

def _counts(p, fact) -> tuple:
    p._flush_counts()
    return tuple(p._store.read("SELECT retrieval_count, helpful_count, unhelpful_count FROM facts WHERE fact_id = ?",
                               (fact,))[0])


def _shown(p, query="Orin Vale"):
    assert _call(p, action="search", query=query)["results"]


def test_a_revert_to_another_text_starts_its_counts_over(p):
    fact = _call(p, action="add", content=LIVES)["fact_id"]
    _call(p, action="change", fact_id=fact, content="Orin Vale lives in Vela")
    _shown(p)
    _call(p, "fact_feedback", action="helpful", fact_id=fact)
    assert _counts(p, fact) == (1, 1, 0), "the fixture: the text the revert takes away was shown and marked"
    _call(p, action="revert", fact_id=fact)
    assert _counts(p, fact) == (0, 0, 0)


def test_a_showing_not_written_yet_is_not_counted_for_the_text_that_replaced_it(p):
    fact = _call(p, action="add", content=LIVES)["fact_id"]
    other = _call(p, action="add", content="Orin Vale keeps bees")["fact_id"]
    _shown(p)
    _call(p, action="change", fact_id=fact, content="Orin Vale moved to Vela")
    assert _counts(p, fact) == (0, 0, 0) and _counts(p, other) == (1, 0, 0)


def test_showings_of_both_texts_in_one_batch_count_only_the_one_that_stands(p):
    fact = _call(p, action="add", content=LIVES)["fact_id"]
    _shown(p)
    _shown(p)
    _call(p, action="change", fact_id=fact, content="Orin Vale moved to Vela")
    _shown(p)
    assert _counts(p, fact) == (1, 0, 0)


def test_a_date_fix_and_its_undo_keep_the_counts(p):
    fact = _call(p, action="add", content=LIVES)["fact_id"]
    _shown(p)
    _call(p, "fact_feedback", action="helpful", fact_id=fact)
    _call(p, action="correct", fact_id=fact, valid_from="2024-05-01")
    assert _counts(p, fact) == (1, 1, 0)
    _call(p, action="revert", fact_id=fact)
    assert _counts(p, fact) == (1, 1, 0)

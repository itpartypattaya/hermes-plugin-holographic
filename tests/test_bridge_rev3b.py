"""The fixes of the review of F2 / F4 / F5 on Hermes (Fable, 2026-12-10) and revision 3 of docs/bridge.md at
holographic-memory 882ef1a: T-ID-08, T-APR-11, T-APR-12, the guards no test held, and the minor findings.

The requirement, in the owner's words: facts from my PC land only in the store kept for them, never in the store my
agent shares with groups, and nothing can turn my agent's own store into one; a received fact changed "by its number"
never overwrites another fact that shares the number; a fact I never approved never leaves, not even because it ended;
the agent cannot approve a batch in the same breath it showed it to me — it needs my reply; and a "none" I said can be
taken back. Fixture texts are invented markers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_bridge_f1 import OTHER, PAIR, TEXT, _begin, _dump, _no_text, _revision
from test_bridge_f2 import SRC, _add, _agreed, _approved, _entry, _export, _one, _op, _open, _serve, _state
from test_bridge_f4 import SECRET, SHARED, make_received
from test_bridge_f4 import provider as f4_provider
from test_bridge_f4 import turn as f4_turn
from test_bridge_f5 import PREFS, add, call, owner, queued, rows, turn

from hermes_plugin_holographic import bridge, received
from hermes_plugin_holographic.store import MemoryStore

THIRD = "Marker 5d0e: the test printer is on floor 2."


@pytest.fixture
def sending(tmp_path):
    """A sending store of the pair, identified (as test_bridge_f2's `sending`)."""
    s = _open(tmp_path / "source" / "memory_store.db")
    s.bridge_identify(PAIR)
    yield s
    s.close()
    MemoryStore._shared.clear()


@pytest.fixture
def receiving(tmp_path):
    """The pair's receiving store after its first begin_run (as test_bridge_f2's `receiving`)."""
    s = _open(tmp_path / "memory_store.db")
    s.bridge_identify(PAIR, create=True)
    assert _begin(s)["result"] == "epoch"
    yield s
    s.close()
    MemoryStore._shared.clear()


def _apply_request(store: MemoryStore, *ops) -> dict:
    return {"protocol": "bridge/1", "op": "apply", "pair": PAIR, "generation": 1, "epoch": 1, "src_side": "holomem",
            "dst_base": store.bridge_store_id(), "ops": list(ops)}


# -- T-ID-08: an endpoint writes only into a store meant for it ---------------------------------------------------------

def test_id08_apply_with_text_into_a_store_without_the_receiver_role_is_not_a_receiver(tmp_path):
    shared = _open(tmp_path / "memory_store.db")
    mine = shared.add_fact_status(OTHER, source={"via": "tool", "origin": "said"})[0]
    shared.bridge_identify(PAIR)  # a sending of the pair, identified by a run, never a receiver
    assert _begin(shared)["result"] == "epoch"  # what a sending takes: begin_run ...
    before = _dump(shared)
    add = {"op_id": "op1:" + "1" * 64, "kind": "add", "src": f"{SRC}:1@1", "src_fingerprint": "f1:" + "0" * 64,
           "revision": _revision(TEXT)}
    answer, code, said = _serve(shared.db_path, _apply_request(shared, add))
    assert (answer, code, said) == ({"protocol": "bridge/1", "error": {"code": "not_a_receiver"}}, 2, "not_a_receiver")
    assert _dump(shared) == before
    assert [r[0] for r in shared.read("SELECT content FROM facts")] == [OTHER]
    # ... and a forget carried back
    gone = {"op_id": "op1:" + "2" * 64, "kind": "forget", "src": f"{SRC}:1@1", "src_fingerprint": "f1:" + "0" * 64,
            "target": mine, "identity": {"version_id": _state(shared, mine)["version_id"],
                                         "digest": shared.digest(OTHER)}, "expect_group": []}
    answer, code, _ = _serve(shared.db_path, _apply_request(shared, gone))
    assert code == 0 and answer["results"][0]["result"] == "forgotten"
    shared.close()
    MemoryStore._shared.clear()


def test_id08_identify_create_only_where_this_side_keeps_receiving_stores_and_only_while_empty(home):
    p = f4_provider(home)  # the agent's own store, as the provider opens it
    p._store.add_fact(SHARED)
    db = Path(p._store.db_path)
    p.shutdown()
    MemoryStore._shared.clear()
    create = {"protocol": "bridge/1", "op": "identify", "pair": "pc", "create": True}
    before = db.read_bytes()
    assert _serve(db, create, home=home)[:3] == ({"protocol": "bridge/1", "error": {"code": "bad_request"}}, 2,
                                                 "bad_request")
    assert db.read_bytes() == before
    again = f4_provider(home)  # its memory still opens and recalls
    f4_turn(again)
    assert "Unavailable" not in again.system_prompt_block() and "fern" in again.prefetch("Who waters the fern?")
    again.shutdown()
    MemoryStore._shared.clear()
    # the right path, but a store that already holds a fact: not made a receiver either
    kept = Path(home) / received.RECEIVED_DIR / "pc.db"
    filled = _open(kept)
    filled.add_fact(OTHER)
    filled.close()
    MemoryStore._shared.clear()
    assert _serve(kept, create, home=home)[0]["error"]["code"] == "bad_request"
    fresh = Path(home) / received.RECEIVED_DIR / "p2.db"
    answer, code, _ = _serve(fresh, {**create, "pair": "p2"}, home=home)
    assert code == 0 and answer["base_id"]
    assert _serve(fresh, {**create, "pair": "p2"}, home=home)[1] == 0  # a repeat: it has the role
    MemoryStore._shared.clear()


@pytest.fixture
def home(_isolated_hermes_home):
    return _isolated_hermes_home


# -- a write by number without `store` (review of F4, finding 2) --------------------------------------------------------

def test_a_write_by_number_of_a_fact_shown_only_from_the_received_store_is_refused(home):
    rid, = make_received(home, SECRET)
    p = f4_provider(home)
    shared_id = p._store.add_fact(SHARED)
    assert rid == shared_id == 1  # numbers of the two stores overlap
    f4_turn(p)
    assert "received:pc#1" in p.prefetch("Where does Quillon keep the amber ledger?")
    for name, args in (("fact_store", {"action": "change", "fact_id": 1,
                                       "content": "Quillon keeps the amber ledger in the cedar vault upstairs"}),
                       ("fact_feedback", {"action": "helpful", "fact_id": 1})):
        answer = json.loads(p.handle_tool_call(name, args))
        assert 'store: "received:pc"' in answer["error"], answer
    assert [r[0] for r in p._store.read("SELECT content FROM facts")] == [SHARED]
    assert p._store.read("SELECT helpful_count FROM facts")[0][0] == 0
    # the usual store's #1, once shown, is changed as always
    found = json.loads(p.handle_tool_call("fact_store", {"action": "search", "query": "fern"}))
    assert any(r["fact_id"] == 1 and "store" not in r for r in found["results"])
    done = json.loads(p.handle_tool_call("fact_store", {"action": "change", "fact_id": 1,
                                                        "content": "Mirela waters the fern every Monday"}))
    assert done.get("status") == "changed", done
    p.shutdown()


# -- T-APR-12: an end travels without text ----------------------------------------------------------------------------

def test_apr12_an_ended_fact_never_approved_gives_no_text_with_a_core_taken_from_lookup(sending):
    fact_id = sending.add_fact_status("SECRET never approved text", source={"via": "tool", "origin": "said"})[0]
    sending.end_fact(fact_id, valid_to=sending.today())
    base = sending.bridge_store_id()
    looked = bridge.lookup(sending.db_path, {"pair": PAIR, "store": base, "items": [{"target": fact_id}]})
    fp = looked["items"][0]["state"]["fingerprint"]
    first = _export(sending, linked=[{"fact_id": fact_id, "agreed_version": 1, "agreed_fingerprint": fp,
                                     "agreed_core_fingerprint": "c1:" + "0" * 64}])
    core = _entry(first, fact_id)["core_fingerprint"]
    second = _export(sending, linked=[{"fact_id": fact_id, "agreed_version": 1, "agreed_fingerprint": fp,
                                      "agreed_core_fingerprint": core}])
    entry = _entry(second, fact_id)
    assert "revision" not in entry and (entry["valid_to"], entry["valid_to_exact"]) == (sending.today(), True)
    for answer in (looked, first, second):
        _no_text(answer, "SECRET never approved text")


# -- the guards no test held (review, finding 5) ------------------------------------------------------------------------

def test_an_end_after_a_text_changed_without_approval_is_newer_unapproved(sending):
    fact_id = _approved(sending)
    sent = _entry(_export(sending), fact_id)
    sending.change_fact(fact_id, OTHER)  # a new text, never approved
    sending.end_fact(fact_id, valid_to=sending.today())
    entry = _entry(_export(sending, linked=[_agreed(sent)], candidates=False), fact_id)
    assert entry == {"fact_id": fact_id, "status": "newer_unapproved", "version_id": entry["version_id"]}


def test_a_linked_fact_whose_approval_was_withdrawn_gives_hashes_without_text(sending):
    fact_id = _approved(sending)
    sent = _entry(_export(sending), fact_id)
    sending._write("DELETE FROM bridge_approvals WHERE fact_id = ?", (fact_id,))
    answer = _export(sending, linked=[_agreed(sent)], candidates=False)
    entry = _entry(answer, fact_id)
    assert entry["fingerprint"] == sent["fingerprint"] and "revision" not in entry
    _no_text(answer, TEXT)


@pytest.mark.parametrize("kind", ["change", "correct"])
def test_a_change_or_correct_to_a_forgotten_text_is_forgotten_here(receiving, kind):
    target = _add(receiving, 1)
    gone = receiving.add_fact_status(THIRD, source={"via": "tool", "origin": "said"})[0]
    assert receiving.forget_fact(gone)["forgotten"]
    before = _dump(receiving)
    result = _one(receiving, _op(kind, 2, target["fact_id"], _state(receiving, target["fact_id"]), revision=_revision(THIRD)))
    assert result["result"] == "forgotten_here"
    assert [r for r in _dump(receiving) if THIRD in r] == [r for r in before if THIRD in r] == []


def test_a_resume_to_a_forgotten_text_is_forgotten_here(receiving):
    target = _add(receiving, 1)
    receiving.end_fact(target["fact_id"], valid_to=receiving.today())
    gone = receiving.add_fact_status(THIRD, source={"via": "tool", "origin": "said"})[0]
    assert receiving.forget_fact(gone)["forgotten"]
    result = _one(receiving, _op("resume", 2, target["fact_id"], _state(receiving, target["fact_id"]),
                             revision=_revision(THIRD)))
    assert result["result"] == "forgotten_here"


def test_show_drops_a_queued_fact_changed_since_it_was_queued(home):
    p = owner(home)
    first, changed, last = (add(p, t, category="user_pref") for t in PREFS)
    p._store.bridge_identify("pc")
    items = queued(p)["batches"][0]["items"]
    p._store.change_fact(changed, "Mirela takes the morning train to Ostrava")
    shown = p._store.bridge_show("pc", items)
    assert [i["content"] for i in shown["items"]] == [PREFS[0], PREFS[2]] and shown["dropped"] == 1
    p.shutdown()


# -- T-APR-11: show and resolve need two turns --------------------------------------------------------------------------

def test_apr11_resolve_in_the_turn_that_showed_the_batch_is_not_owner(home):
    p = owner(home)
    for t in PREFS:
        add(p, t, category="user_pref")
    shown = call(p, action="show")
    refused = call(p, action="resolve", batch_id=shown["batch_id"], answer="all")
    assert refused["error"].startswith("not_owner:")
    assert rows(p._store.db_path, "SELECT COUNT(*) FROM bridge_approvals") == [(0,)]
    assert rows(p._store.db_path, "SELECT state FROM bridge_batches") == [("open",)]
    turn(p)  # the owner answers
    assert call(p, action="resolve", batch_id=shown["batch_id"], answer="all")["approved"] == [1, 2, 3]
    p.shutdown()


# -- minor findings ----------------------------------------------------------------------------------------------------

def test_undo_lifts_a_none_and_a_never_and_the_facts_wait_again(home):
    p = owner(home)
    for t in PREFS:
        add(p, t, category="user_pref")
    shown = call(p, action="show")
    turn(p)
    assert call(p, action="resolve", batch_id=shown["batch_id"], answer="none")["excluded"] == [1, 2, 3]
    assert queued(p)["pending"] == 0
    stranger = f4_provider(home, chat_id="-100555", chat_type="group", pairs={"pc": {
        "owner_platform": "telegram", "owner_user_id": "111", "send_from": ["profile"]}})
    f4_turn(stranger)
    assert json.loads(stranger.handle_tool_call("fact_bridge", {"action": "undo", "batch_id": shown["batch_id"]})
                      )["error"].startswith("not_owner:")
    stranger.shutdown()
    assert queued(p)["pending"] == 0
    done = call(p, action="undo", batch_id=shown["batch_id"])
    assert (done["excluded_lifted"], done["rules_lifted"]) == (3, 0)
    assert queued(p)["pending"] == 3
    p.shutdown()


def test_a_value_error_that_is_no_refused_date_is_internal_error_not_bad_request(receiving, monkeypatch):
    def broken(*_a, **_k):
        raise ValueError("a fault in a handler")
    monkeypatch.setattr(MemoryStore, "add_fact_status", broken)
    op = {"op_id": "op1:" + "3" * 64, "kind": "add", "src": f"{SRC}:3@3", "src_fingerprint": "f1:" + "0" * 64,
          "revision": _revision(TEXT)}
    answer, code, said = _serve(receiving.db_path, _apply_request(receiving, op))
    assert (answer["error"]["code"], code) == ("internal_error", 3)


def test_a_change_with_the_same_text_and_another_start_moves_the_start(receiving):
    target = _add(receiving, 1, valid_from="2026-11-01")
    result = _one(receiving, _op("change", 2, target["fact_id"], target, revision=_revision(TEXT, valid_from="2026-11-15")))
    assert result["result"] == "changed"
    compare = bridge.lookup(receiving.db_path, {"pair": PAIR, "store": receiving.bridge_store_id(), "items": [
        {"target": target["fact_id"], "compare": _revision(TEXT, valid_from="2026-11-15")}]})["items"][0]
    assert compare["compare"] == "same"
    assert result["target"]["fingerprint"] != target["fingerprint"]


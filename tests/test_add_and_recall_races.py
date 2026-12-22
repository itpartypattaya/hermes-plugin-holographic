"""Review 2026-12-22, findings 29 and 30: another process changes or forgets a fact in the middle of an operation.

Requirements, in the person's words:
- I say a fact again and it is counted as confirmed; if a job rewrote that fact into its own guess at the same moment,
  the guess is not what I confirmed, and the number the agent gets back is not the guess's version (29);
- "forget it" has come back as done: the text is not in the next message's memory block, not even once, and neither is
  the old text of a fact that was just changed (30)."""

from __future__ import annotations

import json
import threading

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.store import MemoryStore

PLUM, PEAR = "Tola Venn prefers plum juice", "Tola Venn prefers pear juice"


def _provider(db, session="s1", **config):
    p = HolographicMemoryProvider(config={"db_path": str(db), "hrr_dim": 64, **config})
    p.initialize(session_id=session)
    return p


def _call(p, **args):
    return json.loads(p.handle_tool_call("fact_store", args))


@pytest.fixture
def db(tmp_path):
    yield tmp_path / "memory_store.db"
    MemoryStore._shared.clear()


@pytest.fixture
def other(db):
    """The store as another process has it: a connection and a lock of its own on the same file."""
    _provider(db).shutdown()  # the file exists and is migrated
    shared, MemoryStore._shared = MemoryStore._shared, {}
    try:
        store = MemoryStore(str(db), hrr_dim=64)
    finally:
        MemoryStore._shared = shared
    yield store
    store._conn.close()


class _Meanwhile:
    """Runs *act* in a thread, as another process would, at the moment it is called for: as far as the database lets it
    while the operation goes on (a writer waits for a lock), to the end once the operation is over."""

    def __init__(self, act):
        self.thread, self.errors, self.act = None, [], act

    def _run(self):
        try:
            self.act()
        except Exception as exc:  # noqa: BLE001 - raised again by finish(), not swallowed
            self.errors.append(exc)

    def now(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run)
            self.thread.start()
            self.thread.join(timeout=1.5)

    def finish(self):
        assert self.thread is not None, "the fixture: the other process never ran"
        self.thread.join(timeout=30)
        assert not self.thread.is_alive() and self.errors == []


# -- 29 ---------------------------------------------------------------------------------------------------------------

def _after(monkeypatch, owner, name, act):
    """*act* once, right after the first call of owner.name has returned."""
    original = getattr(owner, name)

    def wrapped(*args, **kwargs):
        out = original(*args, **kwargs)
        act()
        return out
    monkeypatch.setattr(owner, name, wrapped)


def _guess(store, fact_id):
    return store.change_fact(fact_id, PEAR, source={"via": "tool", "origin": "inferred", "session_id": "job"})


@pytest.mark.parametrize("merged", [False, True], ids=["its own text", "the text of a copy merged into it"])
def test_saying_it_again_does_not_confirm_what_replaced_it_meanwhile(db, other, monkeypatch, merged):
    said_before = _provider(db, "monday")
    fact = _call(said_before, action="add", content=PLUM, origin="inferred")["fact_id"]
    text = PLUM
    if merged:
        text = "Tola Venn likes plum juice best"
        copy = _call(said_before, action="add", content=text, origin="inferred")["fact_id"]
        assert _call(said_before, action="merge", fact_id=fact, **{"from": [copy]})["merged"] == [copy]
    version = said_before._store.head_versions([fact])[fact][0]
    said_before.shutdown()

    p = _provider(db, "friday")
    job = _Meanwhile(lambda: _guess(other, fact))
    # the moment: the text was found in the store, nothing was confirmed yet
    _after(monkeypatch, p._store, "merged_match" if merged else "add_fact_status", job.now)
    answer = _call(p, action="add", content=text, origin="said")
    job.finish()
    monkeypatch.undo()
    assert p._store.read("SELECT content FROM facts WHERE fact_id = ?", (fact,))[0][0] == PEAR
    assert p._store.origins([fact])[fact] == {"origin": "inferred", "confirmations": 0}
    guess = p._store.head_versions([fact])[fact][0]
    assert answer["fact_id"] == fact and answer["status"] == "exists"
    assert answer["version_id"] == version != guess  # expect made from this answer notices the guess
    p.shutdown()


def test_saying_it_again_still_confirms_it(db):
    first = _provider(db, "monday")
    fact = _call(first, action="add", content=PLUM, origin="inferred")["fact_id"]
    first.shutdown()
    p = _provider(db, "friday")
    answer = _call(p, action="add", content=PLUM, origin="said")
    assert (answer["fact_id"], answer["confirmations"], answer["origin"]) == (fact, 1, "confirmed")
    p.shutdown()


# -- 30 ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("act, old", [
    (lambda s, f: s.forget_fact(f), "forgotten"), (lambda s, f: s.change_fact(f, "Tola Venn moved to Vela"), "changed"),
    (lambda s, f: s.end_fact(f), "ended")], ids=["forgotten", "changed", "ended"])
@pytest.mark.parametrize("journal", ["on", "off"])
def test_a_fact_gone_while_recall_was_being_put_together_is_not_in_it(db, other, monkeypatch, act, old, journal):
    p = _provider(db, experience_collection=journal)
    gone = _call(p, action="add", content=PLUM)["fact_id"]
    kept = _call(p, action="add", content="Tola Venn keeps two bees")["fact_id"]
    process = _Meanwhile(lambda: act(other, gone))
    _after(monkeypatch, p, "_off_layout", process.now)  # chosen, not written into the block yet
    block = p.prefetch("What juice does Tola Venn prefer and keep?")
    process.finish()
    monkeypatch.undo()
    assert f"#{kept} " in block, block
    assert "plum" not in block and f"#{gone} " not in block, block
    p._flush_counts()
    if old == "changed":  # the text shown was not this one
        assert p._store.read("SELECT retrieval_count FROM facts WHERE fact_id = ?", (gone,))[0][0] == 0
    p.shutdown()


def test_when_nothing_is_left_there_is_no_block(db, other, monkeypatch):
    p = _provider(db)
    gone = _call(p, action="add", content=PLUM)["fact_id"]
    process = _Meanwhile(lambda: other.forget_fact(gone))
    _after(monkeypatch, p, "_off_layout", process.now)
    assert p.prefetch("What juice does Tola Venn prefer?") == ""
    process.finish()
    p.shutdown()


def test_recall_shows_the_facts_that_did_not_move(db):
    p = _provider(db)
    fact = _call(p, action="add", content=PLUM)["fact_id"]
    assert f"#{fact} [0.5] {PLUM}" in p.prefetch("What juice does Tola Venn prefer?")
    p.shutdown()

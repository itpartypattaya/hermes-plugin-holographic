"""Review 2026-12-22, findings 9, 10, 26 and 28: what the person asked to forget stays forgotten.

Requirements, in the person's words:
- a nightly job does not bring a forgotten text back by undoing a change, a correction or an end, and neither does the
  fact bridge; when I undo it myself in a chat, it works (9);
- a job that was already writing the text while I had it forgotten does not store it a moment later (28);
- "forget it" about a fact that has ended takes the person's name and nickname with it, as it does for a fact that
  still holds; a name another fact gives stays (10);
- a message with "tomorrow" I asked to forget does not come back the next day because the day beside the word is
  another one now; the file keeps no words of it (26)."""

from __future__ import annotations

import json
import sqlite3
from datetime import date

import pytest

pytest.importorskip("numpy")

import hermes_plugin_holographic as holographic
from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.store import MemoryStore

PLUM, PEAR = "Tola Venn prefers plum juice", "Tola Venn prefers pear juice"


def _provider(db, session="s1", **init):
    config = {"db_path": str(db), "hrr_dim": 64, **init.pop("config", {})}
    p = HolographicMemoryProvider(config=config)
    p.initialize(session_id=session, **init)
    return p


def _cron(db, session="cron1"):
    return _provider(db, session, agent_context="cron", platform="cron")


def _call(p, **args):
    return json.loads(p.handle_tool_call("fact_store", args))


def _current(p) -> list[str]:
    return [r["content"] for r in _call(p, action="list")["facts"]]


def _elsewhere(db, act) -> None:
    """*act* on a store of the same file with a connection of its own, as another process has it."""
    shared, MemoryStore._shared = MemoryStore._shared, {}
    try:
        other = MemoryStore(str(db), hrr_dim=64)
        act(other)
        other.close()
    finally:
        MemoryStore._shared = shared


@pytest.fixture
def db(tmp_path):
    yield tmp_path / "memory_store.db"
    MemoryStore._shared.clear()


# -- 9: revert ----------------------------------------------------------------------------------------------------------

def _corrected_away(main) -> int:
    """A fact that said PLUM, corrected to PEAR."""
    fact = _call(main, action="add", content=PLUM)["fact_id"]
    assert _call(main, action="correct", fact_id=fact, content=PEAR)["status"] == "corrected"
    again = _call(main, action="add", content=PLUM)  # a corrected text may be said again, as a fact of its own
    assert again["status"] == "added"
    assert _call(main, action="forget", fact_id=again["fact_id"])["forgotten"] is True
    return fact


def _ended(main) -> int:
    """A fact that said PLUM until it ended; another fact took the text later and was forgotten."""
    fact = _call(main, action="add", content=PLUM)["fact_id"]
    assert _call(main, action="end", fact_id=fact)["status"] == "ended"
    other = _call(main, action="add", content="Tola Venn prefers apple juice")["fact_id"]
    assert _call(main, action="change", fact_id=other, content=PLUM)["status"] == "changed"
    assert _call(main, action="forget", fact_id=other)["forgotten"] is True
    return fact


@pytest.mark.parametrize("made, says", [(_corrected_away, [PEAR]), (_ended, [])], ids=["correction", "end"])
@pytest.mark.parametrize("conditional", [False, True])
def test_a_scheduled_job_does_not_revert_to_a_forgotten_text(db, made, says, conditional):
    main = _provider(db)
    fact = made(main)
    main.shutdown()
    cron = _cron(db)
    before = _call(cron, action="history", fact_id=fact)["versions"]
    more = {"expect": {str(fact): before[-1]["version_id"]}, "resume": True} if conditional else {}
    answer = _call(cron, action="revert", fact_id=fact, **more)
    assert answer.get("status") == "forgotten" and answer.get("stored") is False, answer
    assert answer["fact_id"] == fact and answer["forgotten_fact_id"] != fact
    assert _current(cron) == says
    assert _call(cron, action="history", fact_id=fact)["versions"] == before
    cron.shutdown()


@pytest.mark.parametrize("made", [_corrected_away, _ended], ids=["correction", "end"])
def test_a_person_may_still_revert_to_it(db, made):
    main = _provider(db)
    fact = made(main)
    assert _call(main, action="revert", fact_id=fact)["status"] == "reverted"
    assert _current(main) == [PLUM]
    main.shutdown()


def test_a_scheduled_job_still_reverts_to_any_other_text(db):
    main = _provider(db)
    fact = _call(main, action="add", content=PLUM)["fact_id"]
    _call(main, action="correct", fact_id=fact, content=PEAR)
    main.shutdown()
    cron = _cron(db)
    assert _call(cron, action="revert", fact_id=fact)["status"] == "reverted"
    assert _current(cron) == [PLUM]
    cron.shutdown()


def test_the_bridge_does_not_revert_to_a_forgotten_text(tmp_path):
    from test_bridge_f1 import OTHER, PAIR, TEXT, _begin
    from test_bridge_f2 import _add, _one, _op, _open, _receipt, _revision, _state
    store = _open(tmp_path / "memory_store.db")
    store.bridge_identify(PAIR, create=True)
    assert _begin(store)["result"] == "epoch"
    try:
        kept = _add(store, 1)["fact_id"]
        first = _state(store, kept)
        corrected = _one(store, _op("correct", 2, kept, first, revision=_revision(OTHER)))
        assert corrected["result"] == "corrected"
        store.forget_fact(store.add_fact(TEXT))  # the text, said again here, then forgotten
        now = _state(store, kept)
        answer = _one(store, _op("revert", 3, kept, now, restore_of=first["version_id"]))
        assert answer["result"] == "forgotten_here"
        assert _state(store, kept) == now and [r[0] for r in store.read("SELECT content FROM facts")] == [OTHER]
        assert _receipt(store, 3)["result"] == "forgotten_here"
    finally:
        store.close()
        MemoryStore._shared.clear()


# -- 28: a forget between a job's check and its write ---------------------------------------------------------------------

def _forget_after(monkeypatch, owner, method: str, db, fact_id: int) -> None:
    """Another process forgets *fact_id* right after the first call of *owner*'s *method*, a check made before the
    write."""
    real, done = getattr(owner, method), []

    def read(*args, **kwargs):
        found = real(*args, **kwargs)
        if not done:
            done.append(True)
            _elsewhere(db, lambda other: other.forget_fact(fact_id))
        return found
    monkeypatch.setattr(owner, method, read)


@pytest.mark.parametrize("action", ["add", "add+supersedes", "change", "correct", "update"])
def test_a_forget_while_a_job_writes_the_text_wins(db, monkeypatch, action):
    main = _provider(db)
    gone = _call(main, action="add", content=PLUM)["fact_id"]
    other = _call(main, action="add", content=PEAR)["fact_id"]
    main.shutdown()
    cron = _cron(db)
    _forget_after(monkeypatch, cron, "_cron_forgotten", db, gone)
    more = {"add": {}, "add+supersedes": {"supersedes": other}}.get(action, {"fact_id": other})
    answer = _call(cron, action=action.split("+")[0], content=PLUM, **more)
    assert cron._store.forgotten_match(PLUM) is not None, "the fixture: the forget ran"
    assert answer.get("status") == "forgotten" and answer.get("stored") is False, answer
    assert answer["fact_id"] == (other if more else gone) and "superseded" not in answer
    assert _current(cron) == [PEAR]
    assert cron._store.read("SELECT COUNT(*) FROM fact_versions WHERE content = ?", (PLUM,))[0][0] == 0
    cron.shutdown()


def test_a_forget_while_auto_extract_stores_the_sentence_wins(db, monkeypatch):
    said = "I prefer plum juice in the morning."
    main = _provider(db, config={"auto_extract": True})
    gone = main._store.add_fact(said)
    _forget_after(monkeypatch, main._store, "merged_match", db, gone)
    main.on_session_end([{"role": "user", "content": said}])
    assert main._store.forgotten_match(said) is not None, "the fixture: the forget ran"
    assert _current(main) == []
    main.shutdown()


# -- 10: forget of a fact with no links left ------------------------------------------------------------------------------

NAMED = "Zorvan Quilby moved to Xanthopolis."


def _names(p) -> tuple[list, list]:
    return ([r[0] for r in p._store.read("SELECT name FROM entities ORDER BY name")],
            [r[0] for r in p._store.read("SELECT alias FROM entity_aliases ORDER BY alias")])


def _end(p, fact):
    assert _call(p, action="end", fact_id=fact)["status"] == "ended"


def _change(p, fact):
    assert _call(p, action="change", fact_id=fact, content="The old flat stands empty now")["status"] == "changed"


@pytest.mark.parametrize("leave", [_end, _change])
@pytest.mark.parametrize("content, declared", [(NAMED, ["Zorvan Quilby"]), (NAMED, None),
                                               ("My old teacher moved to the coast", ["Zorvan Quilby"])],
                         ids=["declared", "found in the text", "declared only"])
def test_forgetting_a_past_fact_takes_the_name_and_the_nickname_it_gave(db, leave, content, declared):
    p = _provider(db)
    fact = _call(p, action="add", content=content, **({"entities": declared} if declared else {}))["fact_id"]
    assert "error" not in _call(p, action="alias", entity="Zorvan Quilby", content="ZQ-man")
    leave(p, fact)
    assert "Zorvan Quilby" in _names(p)[0], "the fixture: a name with a nickname someone gave outlives the fact's end"
    assert _call(p, action="forget", fact_id=fact)["forgotten"] is True
    names, aliases = _names(p)
    assert "Zorvan Quilby" not in names and aliases == []
    assert "Quilby" not in json.dumps(_call(p, action="entities"))
    p.shutdown()
    assert b"Quilby" not in db.read_bytes() and b"ZQ-man" not in db.read_bytes()


def test_a_name_another_fact_gives_stays_with_its_nickname(db):
    p = _provider(db)
    fact = _call(p, action="add", content=NAMED, entities=["Zorvan Quilby"])["fact_id"]
    _call(p, action="add", content="Zorvan Quilby collects maps", entities=["Zorvan Quilby"])
    _call(p, action="alias", entity="Zorvan Quilby", content="ZQ-man")
    _call(p, action="alias", entity="Orla Pike", content="Pikey")  # a nickname given before any fact names her
    _end(p, fact)
    assert _call(p, action="forget", fact_id=fact)["forgotten"] is True
    names, aliases = _names(p)
    assert {"Zorvan Quilby", "Orla Pike"} <= set(names) and aliases == ["Pikey", "ZQ-man"]
    p.shutdown()


# -- 26: a day word dated by absolute_dates --------------------------------------------------------------------------------

LEAVES = "Liora leaves for Vela tomorrow."


@pytest.fixture
def day(monkeypatch):
    """The person's day, moved by the test."""
    now = {"day": date(2026, 1, 1)}
    monkeypatch.setattr(holographic, "_person_today", lambda: now["day"])
    return now


def _forgotten_dated(db, day) -> int:
    """LEAVES said on 1 January and forgotten; the next day begins."""
    main = _provider(db)
    added = _call(main, action="add", content=LEAVES)
    assert added["dates_added"] == ["tomorrow → 2026-01-02"]
    assert _call(main, action="forget", fact_id=added["fact_id"])["forgotten"] is True
    main.shutdown()
    day["day"] = date(2026, 1, 2)
    return added["fact_id"]


@pytest.mark.parametrize("action", ["add", "change"])
def test_a_forgotten_tomorrow_does_not_come_back_the_next_day(db, day, action):
    gone = _forgotten_dated(db, day)
    cron = _cron(db)
    more = {}
    if action == "change":
        more = {"fact_id": _call(cron, action="add", content=PEAR)["fact_id"]}
    answer = _call(cron, action=action, content=LEAVES, **more)
    assert answer.get("status") == "forgotten" and answer.get("stored") is False, answer
    assert gone in (answer["fact_id"], answer.get("forgotten_fact_id"))
    assert _current(cron) == ([PEAR] if action == "change" else [])
    cron.shutdown()


def test_a_person_may_say_it_again_and_is_told_it_was_forgotten(db, day):
    gone = _forgotten_dated(db, day)
    main = _provider(db, "s2")
    again = _call(main, action="add", content=LEAVES)
    assert again["status"] == "added" and again["forgotten_before"]["fact_id"] == gone
    main.shutdown()


def test_another_text_with_the_same_day_word_is_stored(db, day):
    _forgotten_dated(db, day)
    cron = _cron(db)
    assert _call(cron, action="add", content="Liora leaves for Orin tomorrow.")["status"] == "added"
    cron.shutdown()


def test_the_tombstone_holds_no_words(db, day):
    _forgotten_dated(db, day)
    conn = sqlite3.connect(db)
    digests = json.loads(conn.execute("SELECT digests FROM forgotten").fetchone()[0])
    conn.close()
    assert len(digests) == 2 and all(len(d) == 64 and set(d) <= set("0123456789abcdef") for d in digests)
    assert b"Liora" not in db.read_bytes() and b"Vela" not in db.read_bytes()

"""A forgotten fact stays forgotten on a store an older writer left behind (hermes-dreaming#54).

Seen on a real store: 99 rows still in `facts` beside their tombstones, written by some forget path of mid-November
that put the tombstone in and left the row. A cron session then wrote a new version to one of them, and erasing the
rows by hand through `_erase` moved every tombstone's forget time to the moment of the repair.

What the user needs:
- a row that sits beside the tombstone of its own text is erased by the next writer, as a forget would have done,
  and nothing can be written to it any more;
- the tombstone keeps the time the user asked to forget, whatever erases the row later;
- a row whose text the tombstone does not know (an id taken again after the file was rebuilt) is somebody else's
  fact and stays.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic.store import MemoryStore

OLD = "2026-11-15 11:03:48"


def _left_beside_tombstone(store: MemoryStore, text: str, *, digests=None) -> int:
    """The defect's shape: a tombstone written for a fact whose row and current version stay."""
    fact_id = store.add_fact(text, category="user_pref")
    known = [store.digest(text)] if digests is None else digests
    store._conn.execute("INSERT INTO forgotten (fact_id, forgotten_at, digests) VALUES (?, ?, ?)",
                        (fact_id, OLD, json.dumps(known)))
    store._conn.commit()
    return fact_id


def _row(store, fact_id):
    return store._conn.execute("SELECT fact_id FROM facts WHERE fact_id = ?", (fact_id,)).fetchone()


def _fts(store, word):
    return {r[0] for r in store._conn.execute("SELECT rowid FROM facts_fts WHERE facts_fts MATCH ?", (word,))}


def _tomb(store, fact_id):
    return store._conn.execute("SELECT forgotten_at, digests FROM forgotten WHERE fact_id = ?", (fact_id,)).fetchone()


def test_a_row_beside_its_own_tombstone_is_erased_and_the_forget_time_stays(tmp_path):
    store = MemoryStore(tmp_path / "m.db")
    gone = _left_beside_tombstone(store, "Anna drinks green tea every morning")
    other = store.add_fact("The office is on the third floor")
    assert store.update_fact(other, trust_delta=0.1)  # any write: the writer reconciles first
    assert _row(store, gone) is None
    assert store._conn.execute("SELECT COUNT(*) FROM fact_versions WHERE fact_id = ?", (gone,)).fetchone()[0] == 0
    assert gone not in {f["fact_id"] for f in store.list_facts(limit=100)}
    assert not _fts(store, "green")
    forgotten_at, digests = _tomb(store, gone)
    assert forgotten_at == OLD  # not the moment of the repair
    assert store.digest("Anna drinks green tea every morning") in json.loads(digests)
    assert _row(store, other) is not None
    store.close()


def test_nothing_is_written_to_a_forgotten_fact_left_in_the_file(tmp_path):
    """The cron write of #54: a new version on a fact the user asked to forget."""
    store = MemoryStore(tmp_path / "m.db")
    gone = _left_beside_tombstone(store, "Anna's passport expires in March")
    assert store.update_fact(gone, content="Anna's passport expires in March 2027") is False
    assert _row(store, gone) is None
    assert store._conn.execute("SELECT COUNT(*) FROM fact_versions WHERE fact_id = ?", (gone,)).fetchone()[0] == 0
    assert _tomb(store, gone)[0] == OLD
    store.close()


def test_forgetting_a_fact_again_keeps_the_first_forget_time(tmp_path):
    store = MemoryStore(tmp_path / "m.db")
    fact_id = store.add_fact("Boris prefers window seats")
    store.forget_fact(fact_id)
    store._conn.execute("UPDATE forgotten SET forgotten_at = ? WHERE fact_id = ?", (OLD, fact_id))
    store._conn.commit()
    store._erase([fact_id])  # what a repair or a cascade does with an id that already has a tombstone
    store._conn.commit()
    assert _tomb(store, fact_id)[0] == OLD
    store.close()


def test_a_row_the_tombstone_does_not_know_is_another_fact_and_stays(tmp_path):
    store = MemoryStore(tmp_path / "m.db")
    kept = _left_beside_tombstone(store, "Carla teaches piano on Tuesdays",
                                  digests=[store.digest("some text that was forgotten long ago")])
    other = store.add_fact("The office is on the third floor")
    assert store.update_fact(other, trust_delta=0.1)
    assert _row(store, kept) is not None
    assert kept in {f["fact_id"] for f in store.list_facts(limit=100)}
    assert kept in _fts(store, "piano")
    assert _tomb(store, kept)[0] == OLD
    store.close()

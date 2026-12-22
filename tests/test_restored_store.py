"""Review 2026-12-22, findings 31 and 32: a store where a forgotten fact lies beside its own tombstone (a backup put
back, or a writer that wrote the tombstone and kept the row: hermes-dreaming#54 found 99 of them).

Requirements, in the person's words:
- the memory map never shows what I asked to forget, whoever opens the file first: not the text, not the name or the
  nickname only it gave, not a copy merged into it. The tombstone is shown, with its number and date (31);
- a number taken again by another fact is another fact: the map shows it;
- the first writer that opens such a file leaves nothing of the fact in it: the nickname its text gave goes too, from
  the tables and from the bytes of the file, and stays when another fact gives it (32)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timezone

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic.memory_map import export_map
from hermes_plugin_holographic.store import MemoryStore

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
AKA = "Liora Fenn aka Velunia prefers saffron tea."


@pytest.fixture(autouse=True)
def _no_shared():
    yield
    MemoryStore._shared.clear()


def _restored(tmp_path, build) -> tuple:
    """A file with the rows of a fact forgotten later: *build*(store) -> the fact; then it is forgotten, and the rows of
    before the forget are put back beside the tombstone the forget wrote. (path, fact_id)"""
    path, saved = tmp_path / "memory_store.db", tmp_path / "saved.db"
    store = MemoryStore(str(path), hrr_dim=64)
    fact = build(store)
    store.close()
    shutil.copy(path, saved)
    store = MemoryStore(str(path), hrr_dim=64)
    store.forget_fact(fact)
    tomb = tuple(store.read("SELECT fact_id, forgotten_at, digests FROM forgotten WHERE fact_id = ?", (fact,))[0])
    store.close()
    conn = sqlite3.connect(saved)
    conn.execute("INSERT INTO forgotten (fact_id, forgotten_at, digests) VALUES (?, ?, ?)", tomb)
    conn.commit()
    conn.close()
    shutil.copy(saved, path)
    return path, fact


def _whole(snap) -> str:
    return json.dumps(snap, ensure_ascii=False)


# -- 31 -----------------------------------------------------------------------------------------------------------------

def test_the_map_does_not_show_a_fact_beside_its_tombstone(tmp_path):
    kept = []

    def build(store):
        gone = store.add_fact(AKA)
        kept.append(store.add_fact("Liora Fenn plays the oboe."))  # the same person, still known
        store.record_confirmation(gone, {"session_id": "s", "user_id": "7"})
        return gone
    path, gone = _restored(tmp_path, build)
    before = path.read_bytes()
    snap = export_map(path, now=NOW)
    assert path.read_bytes() == before, "the export only reads"
    text = _whole(snap)
    assert "saffron" not in text and "Velunia" not in text, text
    assert [f["id"] for f in snap["FACTS"]] == kept
    assert [t["id"] for t in snap["TOMBS"]] == [gone]
    assert snap["SNAP"]["counts"]["current"] == 1 and snap["SNAP"]["counts"]["forgotten"] == 1
    assert not [e for e in snap["FEED"] if e.get("f") == gone]


def test_nor_what_the_fact_said_before_or_what_was_merged_into_it(tmp_path):
    def build(store):
        gone = store.add_fact("Orin Vale drinks saffron tea.")
        copy = store.add_fact("Orin Vale has saffron tea daily.")
        store.merge_facts(gone, [copy], accept_loss=True)
        store.change_fact(gone, "Orin Vale drinks nettle tea.")
        store.add_fact("The boat is blue.")
        return gone
    path, gone = _restored(tmp_path, build)
    text = _whole(export_map(path, now=NOW))
    assert "saffron" not in text and "nettle" not in text and "The boat is blue." in text, text


def test_a_number_taken_again_by_another_fact_is_shown(tmp_path):
    path = tmp_path / "memory_store.db"
    store = MemoryStore(str(path), hrr_dim=64)
    fact = store.add_fact("Carla Moss teaches the oboe on Tuesdays.")
    store._write("INSERT INTO forgotten (fact_id, forgotten_at, digests) VALUES (?, ?, ?)",
                 (fact, "2026-11-15 11:03:48", json.dumps([store.digest("some text forgotten long ago")])))
    store.close()
    snap = export_map(path, now=NOW)
    assert [f["id"] for f in snap["FACTS"]] == [fact] and "oboe" in _whole(snap)


def test_a_fact_forgotten_as_usual_is_a_number_and_a_date(tmp_path):
    path = tmp_path / "memory_store.db"
    store = MemoryStore(str(path), hrr_dim=64)
    gone = store.add_fact(AKA)
    store.forget_fact(gone)
    store.close()
    snap = export_map(path, now=NOW)
    assert snap["FACTS"] == [] and [t["id"] for t in snap["TOMBS"]] == [gone] and "saffron" not in _whole(snap)


# -- 32 -----------------------------------------------------------------------------------------------------------------

def _aliases(store) -> list[str]:
    return [r[0] for r in store.read("SELECT alias FROM entity_aliases")]


def test_the_first_open_leaves_no_nickname_of_the_forgotten_fact(tmp_path):
    path, gone = _restored(tmp_path, lambda store: store.add_fact(AKA))
    store = MemoryStore(str(path), hrr_dim=64)
    try:
        assert store.read("SELECT COUNT(*) FROM facts")[0][0] == 0, "the open erased the row"
        assert store._meta("scrub_pending") is None, "and rewrote the file"
        assert _aliases(store) == [] and store.read("SELECT name, aliases FROM entities") == []
        for name in ("", "-wal"):
            file = path.with_name(path.name + name)
            blob = file.read_bytes() if file.exists() else b""
            for word in (b"Velunia", b"velunia", b"saffron", b"Liora"):
                assert word not in blob, (name, word)
    finally:
        store.close()


@pytest.mark.parametrize("again, left", [("Liora Fenn plays the oboe.", []),
                                         ("Liora Fenn aka Velunia plays the oboe.", ["Velunia"])],
                         ids=["the person has other facts", "another fact gives the nickname too"])
def test_a_nickname_stays_only_when_another_fact_gives_it(tmp_path, again, left):
    def build(store):
        gone = store.add_fact(AKA)
        store.add_fact(again)
        return gone
    path, gone = _restored(tmp_path, build)
    store = MemoryStore(str(path), hrr_dim=64)
    try:
        assert [f["content"] for f in store.list_facts()] == [again]
        assert _aliases(store) == left
        assert [r[0] for r in store.read("SELECT name FROM entities")] == ["Liora Fenn"]
    finally:
        store.close()


def test_a_first_open_that_fails_is_not_taken_for_done(tmp_path, monkeypatch):
    path, gone = _restored(tmp_path, lambda store: store.add_fact(AKA))
    reader = MemoryStore(str(path), hrr_dim=64, migrate=False)  # keeps the shared connection open
    broken = lambda self: (_ for _ in ()).throw(sqlite3.OperationalError("disk I/O error"))  # noqa: E731
    with monkeypatch.context() as m:
        m.setattr(MemoryStore, "_migrate_graph", broken)
        with pytest.raises(sqlite3.OperationalError):
            MemoryStore(str(path), hrr_dim=64)
    assert reader.read("SELECT COUNT(*) FROM facts")[0][0] == 1, "rolled back"
    store = MemoryStore(str(path), hrr_dim=64)
    assert store.read("SELECT COUNT(*) FROM facts")[0][0] == 0 and _aliases(store) == []
    store.close()
    reader.close()

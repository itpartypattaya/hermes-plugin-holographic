"""Issue #274, the second race: two turns at once ask the database at the same moment.

Requirement, in the person's words: my turn gets its facts whatever other turns of the gateway do with the store at that
moment. All stores of one file in a process share one connection, and sqlite3 does not keep two threads apart inside one
statement of it: on Python 3.14 recall failed with InterfaceError (SQLITE_MISUSE), or a read answered with nothing, and
no error said so. What keeps them apart is the store's lock, so nothing may use the connection without it."""

from __future__ import annotations

import collections
import json
import sqlite3
import sys
import threading

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.store import MemoryStore


class _Watched(sqlite3.Connection):
    """The real connection; it notes who used it, or read on from it, while their thread did not hold the store's lock."""
    lock = None
    alone = None

    def note(self):
        if self.lock is not None and not self.lock._is_owned():
            frame, where = sys._getframe(2), []
            while frame is not None and len(where) < 3:
                where.append(frame.f_code.co_name)
                frame = frame.f_back
            self.alone[" < ".join(where)] += 1

    def execute(self, *args):
        self.note()
        return self.cursor(_Rows).execute(*args)

    def executemany(self, *args):
        self.note()
        return self.cursor(_Rows).executemany(*args)


class _Rows(sqlite3.Cursor):
    def fetchone(self):
        self.connection.note()
        return super().fetchone()

    def fetchall(self):
        self.connection.note()
        return super().fetchall()

    def __next__(self):
        self.connection.note()
        return super().__next__()


@pytest.fixture
def provider(tmp_path, monkeypatch):
    connect = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: connect(*a, **{"factory": _Watched, **k}))
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64,
                                          "prefetch_repeat_turns": 0, "experience": True, "graph_expansion": True})
    p.initialize(session_id="s1")
    yield p
    p.shutdown()
    MemoryStore._shared.clear()


def _call(p, **args):
    return json.loads(p.handle_tool_call("fact_store", args))


def _watch(p) -> collections.Counter:
    conn = p._store._conn
    assert isinstance(conn, _Watched), "the fixture: the store has a connection of its own"
    conn.alone = collections.Counter()
    conn.lock = p._store._lock
    return conn.alone


def test_the_watch_sees_a_read_without_the_lock(provider):
    """The two tests below say something only if this one passes."""
    alone = _watch(provider)
    provider._store._conn.execute("SELECT 1").fetchone()
    assert sum(alone.values()) == 2  # the question and the answer


def test_a_turn_uses_the_shared_connection_only_under_the_lock(provider):
    vera = _call(provider, action="add", content="Vera Lind told a story about the lighthouse", entities=["Vera Lind"])
    _call(provider, action="add", content="Vera Lind keeps two bees", entities=["Vera Lind"])
    alone = _watch(provider)
    assert "lighthouse" in provider.prefetch("What story did Vera Lind tell about the lighthouse?")
    _call(provider, action="change", fact_id=vera["fact_id"], content="Vera Lind told a story about the harbour")
    assert "harbour" in provider.prefetch("What story did Vera Lind tell about the harbour?")
    provider.sync_turn("Thanks, Vera's story was good", "Glad to hear it")
    assert alone == {}


def test_a_tool_call_uses_the_shared_connection_only_under_the_lock(provider):
    first = _call(provider, action="add", content="Vera Lind likes plum juice", entities=["Vera Lind"])["fact_id"]
    second = _call(provider, action="add", content="Vera Lind likes plum juice best", entities=["Vera Lind"])["fact_id"]
    alone = _watch(provider)
    asked = [{"action": "add", "content": "Vera Lind lives in Vela", "entities": ["Vera Lind"], "origin": "said"},
             {"action": "merge", "fact_id": first, "from": [second]},
             *({"action": a, "fact_id": f} for a in ("history", "end") for f in (first, second) if a != "end" or f == first),
             {"action": "search", "query": "plum juice"}, {"action": "search", "query": "juice", "as_of": "today"},
             {"action": "probe", "entity": "Vera Lind"}, {"action": "related", "entity": "Vera Lind"},
             {"action": "alias", "entity": "Vera Lind", "aliases": ["Verunya"]},
             *({"action": a} for a in ("list", "stats", "review", "export", "entities", "contradict", "rebuild_entities")),
             {"action": "delete_entity", "entities": ["Verunya"]}, {"action": "forget", "fact_id": first}]
    for args in asked:
        _call(provider, **args)
    assert alone == {}


def test_two_threads_asking_the_same_question_both_get_the_answer(tmp_path):
    """The race itself, with nothing watched. Before the fix it failed on Python 3.14 every time, never on 3.11."""
    store, seen, before = MemoryStore(str(tmp_path / "memory_store.db"), hrr_dim=64), collections.Counter(), sys.getswitchinterval()

    def ask():
        for _ in range(5000):
            try:
                seen[store.history_ready()] += 1
            except sqlite3.Error as exc:
                seen[type(exc).__name__] += 1

    threads = [threading.Thread(target=ask) for _ in range(2)]
    sys.setswitchinterval(1e-6)
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
    finally:
        sys.setswitchinterval(before)
    store.close()
    assert seen == {True: 10000}

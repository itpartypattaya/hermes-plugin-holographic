"""Review 2026-12-22, finding 40: a write looks through every fact for what an older release or another process left
(docs/history.md, Migration). Requirements:
- a conditional write (`expect`) looks once, not three times: the other processes wait for the file as long as it does;
- what somebody else wrote since the last look is still found by the very next write, whoever wrote it and however:
  another process, another writer on this connection, or a look whose repairs were rolled back."""

from __future__ import annotations

import sqlite3

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic.store import MemoryStore


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(str(tmp_path / "memory_store.db"), hrr_dim=64)
    s._hrr_available = False
    yield s
    s.close()
    MemoryStore._shared.clear()


def _steps(store, act) -> int:
    """SQLite instructions *act* takes, in hundreds: the work, whatever the machine is busy with."""
    count = [0]

    def tick():
        count[0] += 1
    store._conn.set_progress_handler(tick, 100)
    try:
        act()
    finally:
        store._conn.set_progress_handler(None, 0)
    return count[0]


def test_a_conditional_write_looks_through_the_facts_once(store):
    facts = []
    with store._tx():
        for n in range(1500):
            facts.append(store.add_fact_status(f"marker {n} of the shelf")[0])
    plain = _steps(store, lambda: store.change_fact(facts[0], "marker moved"))
    seen = {facts[1]: store.head_versions([facts[1]])[facts[1]][0]}

    def conditional():
        with store.expecting(seen):
            store.change_fact(facts[1], "marker moved too")
    assert _steps(store, conditional) < 1.4 * plain


def _elsewhere(store, sql, params=()):
    conn = sqlite3.connect(store.db_path)
    conn.execute(sql, params)
    conn.commit()
    conn.close()


def _here(store, sql, params=()):
    store._conn.execute(sql, params)


@pytest.mark.parametrize("write", [_elsewhere, _here], ids=["another process", "this connection"])
@pytest.mark.parametrize("nested", [False, True], ids=["plain", "conditional"])
def test_what_an_older_release_wrote_since_is_found_by_the_next_write(store, write, nested):
    old, gone, label = (store.add_fact(t) for t in ("the shelf is red", "the lamp is green", "the desk is oak"))
    other = store.add_fact("the door is white")
    store.settle_history()  # looked, and nothing to do
    store.settle_history()
    write(store, "UPDATE facts SET content = 'the shelf is blue' WHERE fact_id = ?", (old,))
    write(store, "DELETE FROM facts WHERE fact_id = ?", (gone,))
    write(store, "UPDATE facts SET tags = 'wood', category = 'project' WHERE fact_id = ?", (label,))
    write(store, "INSERT INTO facts (content) VALUES ('the window is new')")
    seen = {other: store.head_versions([other])[other][0]} if nested else None
    with store.expecting(seen):
        store.change_fact(other, "the door is grey")
    assert [(v["content"], v["status"]) for v in store.history(old)["versions"]] == [
        ("the shelf is red", "changed"), ("the shelf is blue", "current")]
    assert store.history(gone)["forgotten"] is True
    assert tuple(store.read("SELECT tags, category FROM fact_versions WHERE fact_id = ?", (label,))[0]) == ("wood", "project")
    assert store.read("SELECT COUNT(*) FROM facts f JOIN fact_versions v ON v.fact_id = f.fact_id AND v.status = "
                      "'current' AND v.content = f.content")[0][0] == store.count_facts() == 4


def test_repairs_rolled_back_with_a_refused_write_are_made_by_the_next(store):
    old, other = store.add_fact("the shelf is red"), store.add_fact("the door is white")
    store.settle_history()
    _elsewhere(store, "UPDATE facts SET content = 'the shelf is blue' WHERE fact_id = ?", (old,))
    with pytest.raises(ValueError):
        store.change_fact(other, "the door is white")  # already what it says: refused, and rolled back
    assert len(store.history(old)["versions"]) == 1, "the fixture: the repair was rolled back"
    store.change_fact(other, "the door is grey")
    assert [v["content"] for v in store.history(old)["versions"]] == ["the shelf is red", "the shelf is blue"]

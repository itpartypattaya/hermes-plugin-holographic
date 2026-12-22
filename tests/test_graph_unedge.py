"""Review 2026-12-22, finding 19: taking a name off its facts does not hold the store for seconds.

Requirement: a person or a project hundreds of facts name can be deleted, and one of those facts changed, ended or
forgotten, without the other processes on the file (the gateway, a nightly job) running into "database is locked".
The work of a delete may grow with the facts the name has, not with their square for every one of them. A store an
earlier release made gets this too. And the graph stays what the facts say: after any write its edges are the ones
rebuild_graph makes from the links."""

from __future__ import annotations

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic.store import MemoryStore

HUB = "Orla Pike"
# the trigger as 0.27.0-0.55.0 made it: every edge of the name looked at for each link that goes
OLD_TRIGGER = """CREATE TRIGGER trg_fact_entities_unedge
AFTER DELETE ON fact_entities
BEGIN
  DELETE FROM entity_relations
  WHERE (src_entity_id = OLD.entity_id OR dst_entity_id = OLD.entity_id)
    AND NOT EXISTS (
      SELECT 1 FROM fact_entities fe1 JOIN fact_entities fe2 ON fe1.fact_id = fe2.fact_id
      WHERE fe1.entity_id = entity_relations.src_entity_id
        AND fe2.entity_id = entity_relations.dst_entity_id);
END"""


@pytest.fixture(autouse=True)
def _no_shared():
    yield
    MemoryStore._shared.clear()


def _with_hub(path, facts: int) -> MemoryStore:
    """A store where HUB is in every fact, each with a name of its own."""
    store = MemoryStore(str(path), hrr_dim=64)
    store._hrr_available = False  # vectors are not what is measured
    with store._tx():
        hub = store._resolve_entity(HUB)
        for n in range(facts):
            fact = store._write("INSERT INTO facts (content) VALUES (?)", (f"marker {n}",)).lastrowid
            other = store._resolve_entity(f"Quill Tarn{n}")
            for entity in (hub, other):
                store._write("INSERT INTO fact_entities (fact_id, entity_id) VALUES (?, ?)", (fact, entity))
    return store


def _steps(store, act) -> int:
    """How many thousands of SQLite instructions *act* takes: the work, whatever the machine is busy with."""
    count = [0]

    def tick():
        count[0] += 1
    store._conn.set_progress_handler(tick, 1000)
    try:
        act()
    finally:
        store._conn.set_progress_handler(None, 0)
    return count[0]


def _unlink_hub(store):
    store._write("DELETE FROM fact_entities WHERE entity_id = ?", (store.entity_ids(HUB)[0],))


def test_deleting_a_name_of_many_facts_does_not_grow_with_the_cube(tmp_path):
    few, many = _with_hub(tmp_path / "few.db", 60), _with_hub(tmp_path / "many.db", 240)
    small, large = _steps(few, lambda: few.delete_entity(HUB)), _steps(many, lambda: many.delete_entity(HUB))
    assert many.read("SELECT COUNT(*) FROM entity_relations")[0][0] == 0
    # four times the facts: at most the square, 16 times the work, with room for the constant part; the cube is 64
    assert large < 24 * max(small, 1), (small, large)


def test_a_store_of_an_earlier_release_gets_the_new_trigger(tmp_path):
    path = tmp_path / "memory_store.db"
    for db in (path, tmp_path / "old.db"):
        store = _with_hub(db, 150)
        store._write("DROP TRIGGER trg_fact_entities_unedge")
        store._write(OLD_TRIGGER)
        if db == path:
            store.close()
            MemoryStore._shared.clear()
    upgraded, fresh = MemoryStore(str(path), hrr_dim=64), _with_hub(tmp_path / "fresh.db", 150)
    before, after = _steps(store, lambda: _unlink_hub(store)), _steps(upgraded, lambda: _unlink_hub(upgraded))
    assert after < before / 5, (before, after)
    assert upgraded.read("SELECT COUNT(*) FROM entity_relations")[0][0] == 0
    triggers = "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY name"
    assert [tuple(r) for r in upgraded.read(triggers)] == [tuple(r) for r in fresh.read(triggers)]


def _edges(store) -> set:
    return {tuple(r) for r in store.read("SELECT src_entity_id, dst_entity_id, relation FROM entity_relations")}


def _implied(store) -> set:
    """The edges rebuild_graph makes on an empty table."""
    kept = [tuple(r) for r in store.read("SELECT * FROM entity_relations")]
    store._write("DELETE FROM entity_relations")
    store.rebuild_graph()
    out = _edges(store)
    store._write("DELETE FROM entity_relations")
    for row in kept:
        store._write(f"INSERT INTO entity_relations VALUES ({','.join('?' * len(row))})", row)
    return out


ACTS = {
    "forget": lambda s, f: s.forget_fact(f[0]),
    "forget the only link of a pair": lambda s, f: s.forget_fact(f[3]),
    "end": lambda s, f: s.end_fact(f[0]),
    "change": lambda s, f: s.change_fact(f[0], "Orla Pike met Dax Imber at the pier"),
    "correct": lambda s, f: s.correct_fact(f[3], "Orla Pike went alone"),
    "revert": lambda s, f: (s.change_fact(f[0], "Orla Pike met Dax Imber at the pier"), s.revert_fact(f[0])),
    "merge": lambda s, f: s.merge_facts(f[3], [f[1]], accept_loss=True),
    "delete the name of every fact": lambda s, f: s.delete_entity(HUB),
    "delete a leaf": lambda s, f: s.delete_entity("Bram Sole"),
    "two names made one": lambda s, f: s.add_alias("Bram Sole", "Cato Wren"),
}


@pytest.mark.parametrize("act", list(ACTS))
def test_the_edges_are_the_ones_the_links_imply(tmp_path, act):
    store = MemoryStore(str(tmp_path / "memory_store.db"), hrr_dim=64)
    facts = [store.add_fact_status(text, entities=names)[0] for text, names in (
        ("Orla Pike met Bram Sole and Cato Wren", ["Orla Pike", "Bram Sole", "Cato Wren"]),
        ("Orla Pike and Bram Sole share a boat", ["Orla Pike", "Bram Sole"]),
        ("Bram Sole wrote to Cato Wren", ["Bram Sole", "Cato Wren"]),
        ("Orla Pike called Dax Imber and Edda Moor", ["Orla Pike", "Dax Imber", "Edda Moor"]))]
    before = _edges(store)
    assert before == _implied(store) and len(before) == 6
    ACTS[act](store, facts)
    assert _edges(store) == _implied(store)
    assert _edges(store) != before or act in ("revert", "forget", "end"), "the fixture: the write changed the graph"
    store.close()


# -- 37: many names in one fact -------------------------------------------------------------------------------------------
# Requirement: a fact that names many people (a guest list, facts merged into one) is stored without holding the file.
# The pairs are as many as the square of the names; the work may be too, not the cube of them.

# the trigger as 0.27.0-0.55.0 made it: every pair of the fact again for each name linked
OLD_EDGE_TRIGGER = """CREATE TRIGGER trg_fact_entities_edge
AFTER INSERT ON fact_entities
BEGIN
  INSERT OR IGNORE INTO entity_relations (src_entity_id, dst_entity_id, relation, weight)
  SELECT fe1.entity_id, fe2.entity_id, 'co_occurs', 1.0
  FROM fact_entities fe1, fact_entities fe2
  WHERE fe1.fact_id = NEW.fact_id AND fe2.fact_id = NEW.fact_id
    AND fe1.entity_id < fe2.entity_id;
END"""


def _guests(store, names: int) -> tuple[int, list[int]]:
    with store._tx():
        fact = store._write("INSERT INTO facts (content) VALUES ('the guest list')").lastrowid
        return fact, [store._resolve_entity(f"Quill Tarn{n}") for n in range(names)]


def _link(store, fact, ids):
    with store._tx():
        for entity in ids:
            store._write("INSERT INTO fact_entities (fact_id, entity_id) VALUES (?, ?)", (fact, entity))


def test_linking_many_names_does_not_grow_with_the_cube(tmp_path):
    def steps(names):
        store = MemoryStore(str(tmp_path / f"{names}.db"), hrr_dim=64)
        fact, ids = _guests(store, names)
        taken = _steps(store, lambda: _link(store, fact, ids))
        assert store.read("SELECT COUNT(*) FROM entity_relations")[0][0] == names * (names - 1) // 2
        assert _edges(store) == _implied(store)
        store.close()
        return taken
    few, many = steps(40), steps(160)
    assert many < 24 * max(few, 1), (few, many)  # four times the names: the square is 16, the cube 64


def test_a_store_of_an_earlier_release_gets_the_new_edge_trigger(tmp_path):
    path = tmp_path / "memory_store.db"
    store = MemoryStore(str(path), hrr_dim=64)
    store._write("DROP TRIGGER trg_fact_entities_edge")
    store._write(OLD_EDGE_TRIGGER)
    fact, ids = _guests(store, 80)
    before = _steps(store, lambda: _link(store, fact, ids))
    edges = _edges(store)
    store.close()
    MemoryStore._shared.clear()
    upgraded = MemoryStore(str(path), hrr_dim=64)
    upgraded._write("DELETE FROM fact_entities")
    assert _edges(upgraded) == set()
    after = _steps(upgraded, lambda: _link(upgraded, fact, ids[::-1]))  # in any order
    assert after < before / 5, (before, after)
    assert _edges(upgraded) == edges
    fresh = MemoryStore(str(tmp_path / "fresh.db"), hrr_dim=64)
    triggers = "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY name"
    assert [tuple(r) for r in upgraded.read(triggers)] == [tuple(r) for r in fresh.read(triggers)]

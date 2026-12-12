"""Two findings of the review of PR #216 (0.49.0), in the owner's words.

1. A store the bridge identified under 0.48.0 has `bridge_batches` without the `purpose` column of 5.1. Only `identify`
   added it, and the tool ran `identify` only on a store with no identity yet — so after the upgrade, until the PC's next
   sync happened to identify the store again, every `show` and every answer to a batch failed with "the store could not
   be read". The owner could not see or answer what waits for the PC.
2. With `db_path: ~/memory_store.db` (the provider opens it: the store expands `~`), the dream's `candidates` looked
   for a literal `~` folder, found nothing and said "0 waiting" for a store with facts waiting.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from hermes_plugin_holographic import bridge_wire
from test_bridge_f5 import OWNER, PAIR, PREFS, add, call, owner, turn


@pytest.fixture
def home(_isolated_hermes_home):
    return _isolated_hermes_home


def as_048(db: Path) -> None:
    """`bridge_batches` as 0.48.0 made it: the rows kept, the `purpose` column gone."""
    conn = sqlite3.connect(db)
    try:
        conn.execute("ALTER TABLE bridge_batches DROP COLUMN purpose")
        conn.commit()
    finally:
        conn.close()


def test_a_store_identified_by_048_shows_and_answers_without_another_identify(home):
    p = owner(home)
    for t in PREFS:
        add(p, t, category="user_pref")
    shown = call(p, action="show")  # identifies the store, as 0.48.0 had
    assert [f["text"] for f in shown["facts"]] == PREFS
    as_048(p._store.db_path)

    turn(p)  # the owner's answer to the batch shown before the upgrade, in a later message
    done = call(p, action="resolve", batch_id=shown["batch_id"], answer="all")
    assert done.get("approved") == [1, 2, 3], done

    add(p, "Mirela keeps a spare key under the fern pot", category="user_pref")
    again = call(p, action="show")
    assert [f["text"] for f in again.get("facts", [])] == ["Mirela keeps a spare key under the fern pot"], again
    p.shutdown()


def test_candidates_find_a_store_given_with_a_home_directory_path(home, tmp_path, monkeypatch):
    user = tmp_path / "user"
    user.mkdir()
    monkeypatch.setenv("HOME", str(user))
    monkeypatch.setenv("USERPROFILE", str(user))
    p = owner(home, db_path="~/memory_store.db")
    assert Path(p._store.db_path) == user / "memory_store.db"
    for t in PREFS:
        add(p, t, category="user_pref")
    p._store.bridge_identify(PAIR)
    base = p._store.bridge_store_id()
    p.shutdown()
    (home / "config.yaml").write_text(
        "plugins:\n  hermes-memory-store:\n    hrr_dim: 64\n    db_path: ~/memory_store.db\n    bridge_received:\n"
        f"      pc:\n        owner_platform: telegram\n        owner_user_id: '{OWNER}'\n        send_from: [profile]\n",
        encoding="utf-8")
    out, code, err = bridge_wire.candidates(home)
    assert (code, err) == (0, None), out
    (found,) = json.loads(out.decode("utf-8"))["pairs"]
    assert (found["pair"], found["base_id"], found["pending"]) == (PAIR, base, 3), found

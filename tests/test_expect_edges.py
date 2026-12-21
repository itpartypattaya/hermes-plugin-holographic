"""The edges of expect and version_id the review of 0.44.0 found (Fable, 2026-12-09; 0.44.1).

Requirements, in the user's words:
- `remove` is the old name of `forget`: with expect it must not delete a fact that changed after it was read, as
  `forget` does not. A call that names expect and gets it silently ignored is the silent overwrite expect exists to
  stop.
- 0.44.0 promised the version id in the answer of every write, so the next conditional write needs no history call:
  that holds for every answer that names a fact, an unchanged correction and an add that found the fact included.
- A malformed key in expect gets the same plain refusal as any other malformed expect, not a Python message.
- A fact another program (or a release before history) wrote has no version yet; history must still give the agent
  a version id that expect accepts, or the agent has nothing to pass.
- The version id beside a fact's text is that text's (review of #206). Another program that changes the fact between
  the reading of the text and of its version must not lend the old text the new version's id: a write with it would
  overwrite a change the agent never saw."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.history import HistoryMixin
from hermes_plugin_holographic.store import MemoryStore

DIM = 256


@pytest.fixture
def clock(monkeypatch):
    day = {"now": "2026-10-20"}
    monkeypatch.setattr(HistoryMixin, "_now", staticmethod(lambda: f"{day['now']} 12:00:00"))
    monkeypatch.setattr(HistoryMixin, "_today", lambda self: day["now"])
    return day


@pytest.fixture
def provider(tmp_path, clock):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": DIM})
    p.initialize(session_id="s1")
    yield p
    p.shutdown()


def _call(provider, **args):
    return json.loads(provider.handle_tool_call("fact_store", args))


def _head(provider, fact_id: int):
    versions = [v for v in _call(provider, action="history", fact_id=fact_id)["versions"] if v["status"] != "corrected"]
    return max(versions, key=lambda v: v["version"])["version_id"] if versions else None


def _changed(provider) -> tuple[int, int, int]:
    fact_id = _call(provider, action="add", content="Tom likes tea")["fact_id"]
    seen = _head(provider, fact_id)
    assert _call(provider, action="change", fact_id=fact_id, content="Tom likes coffee",
                 valid_from="2026-10-12")["status"] == "changed"
    return fact_id, seen, _head(provider, fact_id)


# --- remove -----------------------------------------------------------------------------------------------------------

def test_a_stale_remove_deletes_nothing(provider):
    fact_id, seen, now = _changed(provider)
    answer = _call(provider, action="remove", fact_id=fact_id, expect={str(fact_id): seen})
    assert answer.get("changed_since") == {str(fact_id): now}, answer
    assert "Not removed" in answer["error"], answer
    assert _head(provider, fact_id) == now  # still there, history and all


def test_a_remove_with_a_current_expect_removes(provider):
    fact_id, _, now = _changed(provider)
    assert _call(provider, action="remove", fact_id=fact_id, expect={str(fact_id): now}) == {"removed": True}
    assert _call(provider, action="history", fact_id=fact_id).get("forgotten") is True


# --- version_id in every answer that names a fact ----------------------------------------------------------------------

def test_an_unchanged_correction_names_the_version(provider):
    fact_id = _call(provider, action="add", content="Ann lives in Rome")["fact_id"]
    answer = _call(provider, action="correct", fact_id=fact_id, content="Ann lives in Rome")
    assert answer["status"] == "unchanged" and answer.get("version_id") == _head(provider, fact_id), answer


def test_an_add_of_a_past_text_names_the_facts_version(provider):
    fact_id, _, now = _changed(provider)
    answer = _call(provider, action="add", content="Tom likes tea")
    assert answer["status"] == "past_version" and answer["fact_id"] == fact_id, answer
    assert answer.get("version_id") == now, answer


def test_an_add_of_a_merged_copys_text_names_the_keeps_version(provider):
    keep = _call(provider, action="add", content="Alice Smith lives in Paris")["fact_id"]
    copy = _call(provider, action="add", content="Alice Smith is living in Paris")["fact_id"]
    merged = _call(provider, action="merge", fact_id=keep, **{"from": [copy]})
    assert "error" not in merged, merged
    answer = _call(provider, action="add", content="Alice Smith is living in Paris")
    assert answer["status"] == "exists" and answer["fact_id"] == keep, answer
    assert answer.get("version_id") == _head(provider, keep), answer


# --- malformed expect ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("key", ["--5", "²", "1.5", "+-1", "٥"])
def test_a_malformed_key_gets_the_plain_refusal(provider, key):
    fact_id = _call(provider, action="add", content="Ann lives in Rome")["fact_id"]
    answer = _call(provider, action="change", fact_id=fact_id, content="Ann lives in Oslo", expect={key: 1})
    assert "'expect' must be an object" in answer.get("error", ""), answer
    assert _call(provider, action="history", fact_id=fact_id)["versions"][-1]["content"] == "Ann lives in Rome"


def test_a_stale_add_with_supersedes_says_not_stored(provider):
    fact_id, seen, _ = _changed(provider)
    answer = _call(provider, action="add", content="Tom likes juice", supersedes=fact_id, expect={str(fact_id): seen})
    assert answer.get("error", "").startswith("Not stored"), answer


# --- a fact written outside this release ---------------------------------------------------------------------------------

def test_a_legacy_fact_has_a_version_expect_accepts(provider):
    """A row another program put in `facts`, with no version: history gives a version id, and it lets the write
    through (before 0.44.1 history showed none, and the write that followed made one the agent never saw)."""
    store = provider._store
    with store._tx():
        store._write("INSERT INTO facts (content, category, tags) VALUES (?, ?, ?)",
                     ("Kim works at Initech", "general", ""))
    fact_id = store.read("SELECT fact_id FROM facts WHERE content = ?", ("Kim works at Initech",))[0][0]
    version = _call(provider, action="history", fact_id=fact_id)["versions"][-1]
    assert isinstance(version.get("version_id"), int), version
    answer = _call(provider, action="change", fact_id=fact_id, content="Kim works at Globex",
                   valid_from="2026-10-12", expect={str(fact_id): version["version_id"]})
    assert answer.get("status") == "changed", answer


# --- the version of the text shown ------------------------------------------------------------------------------------

@pytest.mark.parametrize("read,key", [({"action": "list"}, "facts"),
                                      ({"action": "search", "query": "which floor is the office on"}, "results")])
def test_a_text_never_carries_the_version_of_a_change_it_does_not_show(provider, tmp_path, monkeypatch, read, key):
    fact_id = _call(provider, action="add", content="The office is on floor 3")["fact_id"]
    other = MemoryStore(str(tmp_path / "memory_store.db"), hrr_dim=DIM)  # another window on the same file
    real = provider._store.head_versions

    def after_the_other_window(ids, *args):
        monkeypatch.setattr(provider._store, "head_versions", real)
        other.change_fact(fact_id, "The office is on floor 5")
        return real(ids, *args)

    monkeypatch.setattr(provider._store, "head_versions", after_the_other_window)
    shown = _call(provider, min_trust=0, **read)[key][0]
    other.close()
    assert shown["content"] == "The office is on floor 3"
    assert shown.get("version_id") != _head(provider, fact_id)
    again = _call(provider, min_trust=0, **read)[key][0]  # nobody in between: the text and its own version
    assert again["content"] == "The office is on floor 5" and again["version_id"] == _head(provider, fact_id)

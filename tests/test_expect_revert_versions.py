"""expect on revert, and the version id an agent needs for expect shown where it reads a fact or writes one
(plans/2026-12-09-expect-revert-version-ids.md; 0.44.0).

Requirements, in the user's words:
- An agent that read a fact before someone changed it must not undo the newer text with a revert, as it must not
  with change, correct or end: revert takes expect too.
- An agent that found a fact by search, probe, related, reason or list, or just wrote it, can pass expect at once:
  the version id it needs is in what it already has, without a history call. Write answers say `version`, the n-th
  text of the fact, which is not what expect takes; `version_id` next to it is."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import FACT_STORE_SCHEMA, HolographicMemoryProvider
from hermes_plugin_holographic.history import HistoryMixin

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
    """The version id history shows for the fact as it stands (the newest that is not a correction)."""
    versions = [v for v in _call(provider, action="history", fact_id=fact_id)["versions"] if v["status"] != "corrected"]
    return max(versions, key=lambda v: v["version"])["version_id"] if versions else None


def _versions(provider, fact_id: int) -> list[tuple]:
    return [(v["version_id"], v["status"], v["content"])
            for v in _call(provider, action="history", fact_id=fact_id)["versions"]]


def _changed_twice(provider) -> tuple[int, int, int]:
    """A fact changed once (the agent read it then) and again by another window: (fact_id, seen, now)."""
    fact_id = _call(provider, action="add", content="The release deadline is Friday")["fact_id"]
    assert _call(provider, action="change", fact_id=fact_id, content="The release deadline is Thursday",
                 valid_from="2026-10-12")["status"] == "changed"
    seen = _head(provider, fact_id)
    assert _call(provider, action="change", fact_id=fact_id, content="The release deadline is Monday",
                 valid_from="2026-10-15")["status"] == "changed"
    return fact_id, seen, _head(provider, fact_id)


# --- revert -----------------------------------------------------------------------------------------------------------

def test_a_stale_revert_undoes_nothing_and_names_the_current_version(provider):
    fact_id, seen, now = _changed_twice(provider)
    before = _versions(provider, fact_id)
    answer = _call(provider, action="revert", fact_id=fact_id, expect={str(fact_id): seen})
    assert answer.get("changed_since") == {str(fact_id): now}, answer
    assert "Not reverted" in answer["error"] and "Nothing was changed" in answer["error"], answer
    assert _versions(provider, fact_id) == before


def test_a_revert_with_a_current_expect_reverts(provider):
    fact_id, seen, now = _changed_twice(provider)
    answer = _call(provider, action="revert", fact_id=fact_id, expect={str(fact_id): now})
    assert answer.get("status") == "reverted", answer
    assert _head(provider, fact_id) == seen  # the Thursday version is current again


def test_undoing_an_end_takes_the_ended_version(provider):
    fact_id = _call(provider, action="add", content="Mark owns the release checklist")["fact_id"]
    assert _call(provider, action="end", fact_id=fact_id, valid_to="2026-10-13")["status"] == "ended"
    ended = _head(provider, fact_id)
    answer = _call(provider, action="revert", fact_id=fact_id, expect={str(fact_id): ended}, resume=True)
    assert answer.get("status") == "reverted", answer  # resume: it read the fact as ended (0.45.0)


@pytest.mark.parametrize("expect", [["1"], {"one": 1}, {"1": "x"}])
def test_revert_takes_only_fact_ids_to_version_ids(provider, expect):
    fact_id, _, _ = _changed_twice(provider)
    before = _versions(provider, fact_id)
    answer = _call(provider, action="revert", fact_id=fact_id, expect=expect)
    assert "expect" in answer.get("error", ""), answer
    assert _versions(provider, fact_id) == before


def test_the_schema_offers_expect_on_revert():
    said = FACT_STORE_SCHEMA["parameters"]["properties"]["expect"]["description"]
    assert "'revert'" in said, said


# --- version ids where the agent reads ------------------------------------------------------------------------------

def test_search_probe_related_reason_and_list_show_the_version_expect_takes(provider):
    fact_id, _, now = _changed_twice(provider)
    other = _call(provider, action="add", content="Mark reviews the release deadline", entities=["Mark"])["fact_id"]
    found = {
        "search": _call(provider, action="search", query="release deadline")["results"],
        "probe": _call(provider, action="probe", entity="Mark")["results"],
        "related": _call(provider, action="related", entity="Mark")["results"],
        "reason": _call(provider, action="reason", entities=["Mark"])["results"],
        "list": _call(provider, action="list")["facts"],
    }
    heads = {fact_id: now, other: _head(provider, other)}
    for action, items in found.items():
        shown = {i["fact_id"]: i.get("version_id") for i in items if i["fact_id"] in heads}
        assert shown, (action, items)
        assert all(shown[f] == heads[f] for f in shown), (action, shown, heads)


def test_a_version_from_search_is_enough_for_expect(provider):
    """The round trip the agent makes: search, then a conditional write with what search showed."""
    fact_id, _, _ = _changed_twice(provider)
    hit = next(r for r in _call(provider, action="search", query="release deadline")["results"]
               if r["fact_id"] == fact_id)
    answer = _call(provider, action="correct", fact_id=fact_id, content="The release deadline is Tuesday",
                   expect={str(fact_id): hit["version_id"]})
    assert answer.get("status") == "corrected", answer


# --- version ids where the agent writes -----------------------------------------------------------------------------

def test_each_write_answers_with_the_version_expect_takes_next(provider):
    added = _call(provider, action="add", content="The release deadline is Friday")
    fact_id = added["fact_id"]
    assert added.get("version_id") == _head(provider, fact_id), added
    steps = [
        ("change", {"content": "The release deadline is Thursday", "valid_from": "2026-10-12"}),
        ("correct", {"content": "The release deadline is Wednesday"}),
        ("update", {"content": "The release deadline is Tuesday"}),
        ("update", {"keywords": ["ship date"]}),
        ("revert", {}),
        ("end", {"valid_to": "2026-10-19"}),
        ("revert", {"resume": True}),  # undoing an end it saw itself (0.45.0)
    ]
    version = added["version_id"]
    for action, extra in steps:  # each write passes what the last answer gave: none is refused
        answer = _call(provider, action=action, fact_id=fact_id, expect={str(fact_id): version}, **extra)
        assert "error" not in answer, (action, answer)
        assert answer.get("version_id") == _head(provider, fact_id), (action, answer)
        version = answer["version_id"]


def test_a_change_into_another_facts_text_names_that_facts_version(provider):
    """change answers `exists` with the other fact's id when the new text is already a fact: its version id is that
    fact's, so a write that follows on the id it was given is not refused."""
    kept = _call(provider, action="add", content="The release deadline is Monday")["fact_id"]
    moved = _call(provider, action="add", content="The release deadline is Friday")["fact_id"]
    answer = _call(provider, action="change", fact_id=moved, content="The release deadline is Monday",
                   valid_from="2026-10-13")
    assert answer.get("status") == "exists" and answer["fact_id"] == kept, answer
    assert answer.get("version_id") == _head(provider, kept), answer

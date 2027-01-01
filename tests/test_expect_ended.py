"""expect and an end another window wrote (review of 0.44.0, Fable 2026-12-09; the maintainer's choice 2026-12-10: option 1).

`end` closes the current version in place: the fact's head keeps its version id. So an agent that read a fact while
it held and passed that id to `change` or `revert` after another window ended it brought the ended fact back without
a word (`resumed` / `reverted`), and expect promises that a write applies only to the fact as it was read.

Requirements, in the user's words:
- with expect, a `change` or `revert` of a fact that has ended brings it back only when the agent says so with
  `resume: true` (it read the fact as ended, and the person said it holds again); otherwise nothing is written and
  the answer says the fact has ended and how to bring it back;
- the agent that read the fact as ended and means to resume it passes `resume: true` with the same expect, and the
  write goes as before;
- without expect nothing changes: a `change` of an ended fact resumes it, as since 0.8.0;
- the check is made in the same transaction as the write.
"""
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


def _statuses(provider, fact_id: int) -> list[tuple]:
    return [(v["version_id"], v["status"], v["content"])
            for v in _call(provider, action="history", fact_id=fact_id)["versions"]]


def _read_then_ended(provider) -> tuple[int, int]:
    """A fact window A read while it held (fact_id, the version id A saw); window B then ended it."""
    added = _call(provider, action="add", content="Mark owns the release checklist")
    assert _call(provider, action="end", fact_id=added["fact_id"], valid_to="2026-10-13")["status"] == "ended"
    return added["fact_id"], added["version_id"]


def test_a_change_from_a_window_that_read_it_holding_does_not_bring_it_back(provider):
    fact_id, seen = _read_then_ended(provider)
    before = _statuses(provider, fact_id)
    answer = _call(provider, action="change", fact_id=fact_id, content="Lena owns the release checklist",
                   valid_from="2026-10-14", expect={str(fact_id): seen})
    assert "error" in answer and "ended" in answer["error"] and "resume" in answer["error"], answer
    assert answer["error"].startswith("Not changed"), answer
    assert _statuses(provider, fact_id) == before
    assert not _call(provider, action="list")["facts"]  # still out of the present


def test_a_revert_from_a_window_that_read_it_holding_does_not_undo_the_end(provider):
    added = _call(provider, action="add", content="The deadline is Friday")
    fact_id = added["fact_id"]
    changed = _call(provider, action="change", fact_id=fact_id, content="The deadline is Monday",
                    valid_from="2026-10-12")
    assert _call(provider, action="end", fact_id=fact_id, valid_to="2026-10-15")["status"] == "ended"
    before = _statuses(provider, fact_id)
    answer = _call(provider, action="revert", fact_id=fact_id, expect={str(fact_id): changed["version_id"]})
    assert answer.get("error", "").startswith("Not reverted") and "resume" in answer["error"], answer
    assert _statuses(provider, fact_id) == before


def test_resume_says_the_agent_read_it_ended_and_brings_it_back(provider):
    fact_id, seen = _read_then_ended(provider)
    answer = _call(provider, action="change", fact_id=fact_id, content="Lena owns the release checklist",
                   valid_from="2026-10-14", expect={str(fact_id): seen}, resume=True)
    assert answer.get("status") == "resumed", answer


def test_resume_undoes_an_end_with_revert(provider):
    fact_id, seen = _read_then_ended(provider)
    answer = _call(provider, action="revert", fact_id=fact_id, expect={str(fact_id): seen}, resume=True)
    assert answer.get("status") == "reverted", answer
    assert [f["fact_id"] for f in _call(provider, action="list")["facts"]] == [fact_id]


def test_resume_does_not_pass_a_stale_version(provider):
    """resume answers "it ended"; the version check stays: a fact changed after it was read is still refused."""
    fact_id, seen = _read_then_ended(provider)
    assert _call(provider, action="change", fact_id=fact_id, content="Lena owns the release checklist",
                 valid_from="2026-10-14", expect={str(fact_id): seen}, resume=True)["status"] == "resumed"
    answer = _call(provider, action="change", fact_id=fact_id, content="Olga owns the release checklist",
                   valid_from="2026-10-16", expect={str(fact_id): seen}, resume=True)
    assert "changed_since" in answer, answer


def test_without_expect_a_change_resumes_an_ended_fact_as_before(provider):
    fact_id, _ = _read_then_ended(provider)
    answer = _call(provider, action="change", fact_id=fact_id, content="Lena owns the release checklist",
                   valid_from="2026-10-14")
    assert answer.get("status") == "resumed", answer


def test_a_change_of_a_fact_that_holds_needs_no_resume(provider):
    added = _call(provider, action="add", content="Mark owns the release checklist")
    answer = _call(provider, action="change", fact_id=added["fact_id"], content="Lena owns the release checklist",
                   valid_from="2026-10-14", expect={str(added["fact_id"]): added["version_id"]})
    assert answer.get("status") == "changed", answer


def test_the_schema_offers_resume():
    props = FACT_STORE_SCHEMA["parameters"]["properties"]
    assert props["resume"]["type"] == "boolean"
    assert "'change'" in props["resume"]["description"] and "'revert'" in props["resume"]["description"]

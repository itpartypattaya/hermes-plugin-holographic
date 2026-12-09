"""expect on change / correct / end (plans/2026-12-09-expect-change-correct.md; as merge has had it since 0.19.0),
then on forget, update and fact_feedback (as holographic-memory has had it on every write since issue #2).

Requirement, in the user's words: an agent (or another window) that read a fact before someone corrected it must not
silently write over the correction. It passes expect {"<fact_id>": <version_id>} — the version ids `history` showed
it — and the write applies only while each named fact is still at that version. Otherwise nothing is written and the
answer names each fact's current version (changed_since), so the agent reads again and decides anew. With a current
expect, or none, the write goes as before."""
from __future__ import annotations

import json
import sqlite3

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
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


def _add(provider, text: str) -> int:
    return _call(provider, action="add", content=text)["fact_id"]


def _head(provider, fact_id: int):
    """The version id `history` shows the agent for the fact as it stands: the newest version that is not a
    correction (the current one, or the ended one of a fact that left the present); None for a forgotten fact."""
    versions = [v for v in _call(provider, action="history", fact_id=fact_id)["versions"] if v["status"] != "corrected"]
    return max(versions, key=lambda v: v["version"])["version_id"] if versions else None


def _versions(provider, fact_id: int) -> list[tuple]:
    return [(v["version_id"], v["status"], v["content"])
            for v in _call(provider, action="history", fact_id=fact_id)["versions"]]


def _row(provider, fact_id: int):
    rows = provider._store.read("SELECT content, category, tags, trust_score FROM facts WHERE fact_id = ?", (fact_id,))
    return tuple(rows[0]) if rows else None


def _moved_on(provider, text: str) -> tuple[int, int, int]:
    """A fact the agent read at one version, which another session then changed: (fact_id, seen, now)."""
    fact_id = _add(provider, text)
    seen = _head(provider, fact_id)
    changed = _call(provider, action="change", fact_id=fact_id, content=text.replace("Friday", "Thursday"),
                    valid_from="2026-10-12")
    assert changed.get("status") == "changed", changed
    now = _head(provider, fact_id)
    assert now != seen
    return fact_id, seen, now


WRITES = {
    "change": {"content": "The release deadline is Monday", "valid_from": "2026-10-13"},
    "correct": {"content": "The release deadline is Wednesday"},
    "end": {"valid_to": "2026-10-13"},
    "forget": {},
    "update": {"content": "The release deadline is Wednesday", "keywords": ["ship date", "launch"]},
}
VERB = {"change": "changed", "correct": "corrected", "end": "ended", "forget": "forgotten", "update": "updated"}


@pytest.mark.parametrize("action", list(WRITES))
def test_a_stale_expect_writes_nothing_and_names_the_current_version(provider, action):
    fact_id, seen, now = _moved_on(provider, "The release deadline is Friday")
    before = (_versions(provider, fact_id), _row(provider, fact_id))
    answer = _call(provider, action=action, fact_id=fact_id, expect={str(fact_id): seen}, **WRITES[action])
    assert "error" in answer, answer
    assert answer["changed_since"] == {str(fact_id): now}, answer
    assert f"Not {VERB[action]}" in answer["error"] and "Nothing was changed" in answer["error"], answer
    assert (_versions(provider, fact_id), _row(provider, fact_id)) == before  # no version written or closed


@pytest.mark.parametrize("action", ["change", "correct", "end"])
def test_a_current_expect_writes_as_before(provider, action):
    fact_id, _, now = _moved_on(provider, "The release deadline is Friday")
    before = _versions(provider, fact_id)
    answer = _call(provider, action=action, fact_id=fact_id, expect={str(fact_id): now}, **WRITES[action])
    assert "error" not in answer, answer
    assert answer["status"] == VERB[action], answer
    assert _versions(provider, fact_id) != before


def test_another_named_fact_that_moved_on_stops_the_write_too(provider):
    """expect may name more than the fact written: the decision was taken on both texts together."""
    owner = _add(provider, "Mark owns the release checklist")
    deadline, seen, now = _moved_on(provider, "The release deadline is Friday")
    answer = _call(provider, action="end", fact_id=owner, valid_to="2026-10-13",
                   expect={str(owner): _head(provider, owner), str(deadline): seen})
    assert answer.get("changed_since") == {str(deadline): now}, answer
    assert _versions(provider, owner)[-1][1] == "current"


def test_a_forgotten_fact_has_no_version(provider):
    gone = _add(provider, "The release deadline is Friday")
    seen = _head(provider, gone)
    other = _add(provider, "Mark owns the release checklist")
    assert _call(provider, action="forget", fact_id=gone).get("forgotten") is True
    answer = _call(provider, action="correct", fact_id=other, content="Lena owns the release checklist",
                   expect={str(gone): seen})
    assert answer.get("changed_since") == {str(gone): None}, answer
    assert _row(provider, other)[0] == "Mark owns the release checklist"


def test_an_ended_fact_resumes_only_from_the_version_seen(provider):
    """change of an ended fact makes it hold again: the version the agent saw is the ended one. With expect it says
    it read the fact as ended (resume: true, 0.45.0: without it, another window's end was undone silently)."""
    fact_id = _add(provider, "The release deadline is Friday")
    assert _call(provider, action="end", fact_id=fact_id, valid_to="2026-10-12")["status"] == "ended"
    ended = _head(provider, fact_id)
    stale = _call(provider, action="change", fact_id=fact_id, content="The release deadline is Monday",
                  valid_from="2026-10-13", expect={str(fact_id): ended - 1})
    assert stale.get("changed_since") == {str(fact_id): ended}, stale
    unsaid = _call(provider, action="change", fact_id=fact_id, content="The release deadline is Monday",
                   valid_from="2026-10-13", expect={str(fact_id): ended})
    assert "resume" in unsaid.get("error", ""), unsaid
    resumed = _call(provider, action="change", fact_id=fact_id, content="The release deadline is Monday",
                    valid_from="2026-10-13", expect={str(fact_id): ended}, resume=True)
    assert resumed.get("status") == "resumed", resumed


@pytest.mark.parametrize("expect", [[1, 2], {"one": 3}, {"1": "3"}, {"1": True}, "1:3"])
@pytest.mark.parametrize("action", list(WRITES))
def test_expect_must_be_fact_ids_to_version_ids(provider, action, expect):
    fact_id = _add(provider, "The release deadline is Friday")
    before = _versions(provider, fact_id)
    answer = _call(provider, action=action, fact_id=fact_id, expect=expect, **WRITES[action])
    assert "expect" in answer.get("error", ""), answer
    assert _versions(provider, fact_id) == before


@pytest.mark.parametrize("action", [*WRITES, "merge"])
def test_the_same_fact_named_twice_is_refused(provider, action):
    """"1" and "01" are one fact: keeping only one of the two versions would drop a condition the caller set."""
    fact_id, seen, now = _moved_on(provider, "The release deadline is Friday")
    other = _add(provider, "Release deadline: Thursday")
    args = {"from": [other]} if action == "merge" else WRITES[action]
    for expect in ({str(fact_id): now, "0" + str(fact_id): seen}, {str(fact_id): seen, f" {fact_id} ": now}):
        before = _versions(provider, fact_id)
        answer = _call(provider, action=action, fact_id=fact_id, expect=expect, **args)
        assert "expect" in answer.get("error", ""), answer
        assert _versions(provider, fact_id) == before


def test_a_text_an_older_release_changed_in_place_is_a_version_the_agent_did_not_see(provider, tmp_path):
    """An older release (or another program) changed the text in place, without a version: history shows the old text
    under the version the agent saw. The correction must not land on the new text as if it were that one, and the
    version the refusal names must exist afterwards."""
    fact_id = _add(provider, "The release deadline is Friday")
    seen = _head(provider, fact_id)
    conn = sqlite3.connect(tmp_path / "memory_store.db")
    with conn:
        conn.execute("UPDATE facts SET content = 'The release deadline is Tuesday' WHERE fact_id = ?", (fact_id,))
    conn.close()
    answer = _call(provider, action="correct", fact_id=fact_id, content="The release deadline is Wednesday",
                   expect={str(fact_id): seen})
    assert "error" in answer, answer
    now = _head(provider, fact_id)
    assert now != seen and answer["changed_since"] == {str(fact_id): now}, answer
    assert _row(provider, fact_id)[0] == "The release deadline is Tuesday"


def test_without_expect_a_write_is_as_before(provider):
    fact_id, _, _ = _moved_on(provider, "The release deadline is Friday")
    assert _call(provider, action="correct", fact_id=fact_id, content="The release deadline is Wednesday")["status"] \
        == "corrected"


def _meta(provider, key: str):
    rows = provider._store.read("SELECT value FROM meta WHERE key = ?", (key,))
    return rows[0][0] if rows else None


def test_forget_with_a_current_expect_forgets_and_rewrites_the_file(provider):
    """Forget means gone: with a current expect the fact goes as without one, and the file rewrite that takes the
    text out of free pages runs too. It cannot run inside the transaction expect holds (scrub() skips while one is
    open), so the answer must not stay "pending" with nothing else in the way."""
    fact_id, _, now = _moved_on(provider, "The release deadline is Friday")
    answer = _call(provider, action="forget", fact_id=fact_id, expect={str(fact_id): now})
    assert answer.get("forgotten") is True, answer
    assert _row(provider, fact_id) is None
    assert answer["scrub"] == "done", answer
    assert _meta(provider, "scrub_pending") is None


def test_a_stale_forget_leaves_no_tombstone(provider):
    fact_id, seen, _ = _moved_on(provider, "The release deadline is Friday")
    _call(provider, action="forget", fact_id=fact_id, expect={str(fact_id): seen})
    assert not provider._store.read("SELECT 1 FROM forgotten WHERE fact_id = ?", (fact_id,))
    assert _meta(provider, "scrub_pending") is None


def test_update_with_a_current_expect_updates(provider):
    fact_id, _, now = _moved_on(provider, "The release deadline is Friday")
    answer = _call(provider, action="update", fact_id=fact_id, expect={str(fact_id): now},
                   **WRITES["update"])
    assert answer.get("updated") is True, answer
    content, _, tags, _ = _row(provider, fact_id)
    assert content == "The release deadline is Wednesday" and "launch" in tags


def test_a_stale_update_of_keywords_alone_writes_nothing(provider):
    """Keywords change the current version in place, without a new version: still a write on what was seen."""
    fact_id, seen, now = _moved_on(provider, "The release deadline is Friday")
    before = (_versions(provider, fact_id), _row(provider, fact_id))
    answer = _call(provider, action="update", fact_id=fact_id, keywords=["ship date"], expect={str(fact_id): seen})
    assert answer.get("changed_since") == {str(fact_id): now}, answer
    assert (_versions(provider, fact_id), _row(provider, fact_id)) == before


def _rate(provider, **args):
    return json.loads(provider.handle_tool_call("fact_feedback", args))


def _marks(provider, fact_id: int):
    """What a rating writes: trust, the helpful / unhelpful counts and the confirmations."""
    row = provider._store.read("SELECT trust_score, helpful_count, unhelpful_count FROM facts WHERE fact_id = ?",
                               (fact_id,))[0]
    confirmations = provider._store.read("SELECT COUNT(*) FROM fact_confirmations WHERE fact_id = ?", (fact_id,))[0][0]
    return (*tuple(row), confirmations)


RATE_VERB = {"helpful": "rated", "unhelpful": "rated", "confirmed": "confirmed"}


@pytest.mark.parametrize("rating", list(RATE_VERB))
def test_a_stale_rating_writes_nothing_and_names_the_current_version(provider, rating):
    """A vote or a confirmation is about the text the agent read: after someone changed it, it would land on a text
    nobody rated."""
    fact_id, seen, now = _moved_on(provider, "The release deadline is Friday")
    before = _marks(provider, fact_id)
    answer = _rate(provider, action=rating, fact_id=fact_id, expect={str(fact_id): seen})
    assert "error" in answer, answer
    assert answer["changed_since"] == {str(fact_id): now}, answer
    assert f"Not {RATE_VERB[rating]}" in answer["error"] and "Nothing was changed" in answer["error"], answer
    assert _marks(provider, fact_id) == before


@pytest.mark.parametrize("rating", list(RATE_VERB))
def test_a_rating_with_a_current_expect_counts(provider, rating):
    fact_id, _, now = _moved_on(provider, "The release deadline is Friday")
    before = _marks(provider, fact_id)
    answer = _rate(provider, action=rating, fact_id=fact_id, expect={str(fact_id): now})
    assert "error" not in answer, answer
    assert _marks(provider, fact_id) != before


@pytest.mark.parametrize("expect", [[1, 2], {"one": 3}, {"1": "3"}, {"1": True}, "1:3"])
@pytest.mark.parametrize("rating", list(RATE_VERB))
def test_a_rating_takes_only_fact_ids_to_version_ids(provider, rating, expect):
    fact_id = _add(provider, "The release deadline is Friday")
    before = _marks(provider, fact_id)
    answer = _rate(provider, action=rating, fact_id=fact_id, expect=expect)
    assert "expect" in answer.get("error", ""), answer
    assert _marks(provider, fact_id) == before


def test_a_rating_naming_the_same_fact_twice_is_refused(provider):
    fact_id, seen, now = _moved_on(provider, "The release deadline is Friday")
    before = _marks(provider, fact_id)
    answer = _rate(provider, action="helpful", fact_id=fact_id, expect={str(fact_id): now, "0" + str(fact_id): seen})
    assert "expect" in answer.get("error", ""), answer
    assert _marks(provider, fact_id) == before


def test_the_schemas_offer_expect_on_these_writes():
    from hermes_plugin_holographic import FACT_FEEDBACK_SCHEMA, FACT_STORE_SCHEMA
    said = FACT_STORE_SCHEMA["parameters"]["properties"]["expect"]["description"]
    assert all(f"'{action}'" in said for action in ("merge", "change", "correct", "end", "forget", "update")), said
    assert "expect" in FACT_FEEDBACK_SCHEMA["parameters"]["properties"]

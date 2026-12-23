"""What the reading actions say about a fact: what the agent uses, not the search's own bookkeeping.

Every row enters the context of the conversation, so it holds only what the agent acts on (2026-12-23):
- the id, the text, the category, the trust, the origin and the version id ('expect' of a later write takes it); "match"
  when it was found by meaning, "confirmations" when the person confirmed it, "why" when asked;
- the keywords, when the fact has any: update replaces them and change drops them, so the agent must see the old ones to
  give them again;
- the day it was last written, in the store's timezone (a fact written at 03:00 at UTC+7 is not from yesterday);
- the search's score and, for a fact found by meaning, its similarity: README names them, and a person tuning the
  recall reads them; not the counters, the rank of the words' index or the times of day; no empty field.
as_of keeps what the question is about: the version, its dates and its status. review and contradict name their reasons
and are not cut; stats, export and the memory map read the store itself, and so does hermes-dreaming.
"""
from __future__ import annotations

import datetime
import json

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider

ROW = {"score", "fact_id", "content", "category", "trust_score", "origin", "updated_at", "version_id"}


@pytest.fixture
def provider(tmp_path):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 64})
    p.initialize(session_id="s")
    p._store.tz = datetime.timezone(datetime.timedelta(hours=7))
    yield p
    p.shutdown()


def ask(p, action, **args):
    answer = json.loads(p.handle_tool_call("fact_store", {"action": action, **args}))
    assert "error" not in answer, answer
    return answer


def two_facts(p) -> tuple[int, int]:
    ids = (ask(p, "add", content="Mark rides a blue Vespa scooter", entities=["Mark"], origin="said",
               keywords=["motorbike", "commute"])["fact_id"],
           ask(p, "add", content="Mark keeps the Vespa keys in the hall", entities=["Mark"], origin="inferred")["fact_id"])
    # written at 20:30 UTC, which is the next morning at UTC+7
    p._store._write("UPDATE facts SET created_at = '2026-10-30 20:30:00', updated_at = '2026-10-31 20:30:00'")
    return ids


READS = [("search", {"query": "Mark Vespa"}, set()), ("probe", {"entity": "Mark"}, set()),
         ("related", {"entity": "Mark"}, set()), ("reason", {"entities": ["Mark"]}, set()), ("list", {}, {"source"})]  # list names the whole source, its origin inside


@pytest.mark.parametrize("action, args, more", READS)
def test_a_row_holds_what_the_agent_uses_and_no_more(provider, action, args, more):
    with_keywords, without = two_facts(provider)
    answer = ask(provider, action, **args)
    rows = {r["fact_id"]: r for r in answer.get("results") or answer["facts"]}
    wanted = (ROW - {"origin", "score"} if "source" in more else ROW) | more
    assert set(rows[without]) == wanted
    assert set(rows[with_keywords]) == wanted | {"tags"}
    row = rows[with_keywords]
    assert row["content"] == "Mark rides a blue Vespa scooter" and (row.get("source") or row)["origin"] == "said"
    assert "motorbike" in row["tags"] and "commute" in row["tags"]
    assert row["updated_at"] == "2026-11-01" and isinstance(row["trust_score"], float)


@pytest.mark.parametrize("action", ["search", "list"])
def test_as_of_a_day_keeps_the_version_and_its_dates(provider, action):
    fact, _ = two_facts(provider)
    ask(provider, "change", fact_id=fact, content="Mark rides a red Vespa scooter")
    found = ask(provider, action, query="Mark Vespa scooter", as_of=provider._store.today())
    row = next(r for r in found.get("results") or found["facts"] if r["fact_id"] == fact)
    assert row["content"] == "Mark rides a red Vespa scooter" and row["version"] == 2 and row["status"] == "current"
    assert "valid_from" in row and "valid_to" in row and not {"created_at", "retrieval_count"} & set(row)


def test_a_confirmed_fact_says_so(provider):
    fact, _ = two_facts(provider)
    provider.handle_tool_call("fact_feedback", {"fact_id": fact, "action": "confirmed"})
    row = next(r for r in ask(provider, "search", query="scooter")["results"] if r["fact_id"] == fact)
    assert row["confirmations"] == 1


def test_the_keywords_a_row_shows_are_enough_to_keep_them_in_an_update(provider):
    fact, _ = two_facts(provider)
    row = next(r for r in ask(provider, "search", query="scooter")["results"] if r["fact_id"] == fact)
    shown = row["tags"].removeprefix("keywords: ").split(", ")
    ask(provider, "update", fact_id=fact, keywords=shown + ["moped"])
    for word in ("motorbike", "commute", "moped"):
        assert fact in [r["fact_id"] for r in ask(provider, "search", query=word)["results"]], word


def test_what_was_found_is_still_counted_and_ranked(provider):
    """Leaving the counters out of the answer leaves them in the store."""
    fact, _ = two_facts(provider)
    assert ask(provider, "search", query="blue scooter")["results"][0]["fact_id"] == fact
    provider._flush_counts()
    assert provider._store.read("SELECT retrieval_count FROM facts WHERE fact_id = ?", (fact,))[0][0] == 1

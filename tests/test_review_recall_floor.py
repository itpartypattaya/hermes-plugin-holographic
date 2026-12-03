"""Facts that recall no longer returns are found again, and a vote that takes a fact out of recall says so (#159).

Requirements, in the user's words:
- `fact_store review` lists the facts recall skips because of their trust: below the min_trust_threshold the person
  configured, not below a fixed 0.3. With the threshold at 0.45, a fact at 0.4 is not recalled, so review lists it;
  a fact exactly at the threshold is still recalled, so review leaves it alone. A `min_trust` given with the call
  is the floor for that call, as it is for search.
- The reason does not claim a vote nobody recorded: a fact can be stored low, so it reads "below the recall floor".
- `fact_feedback unhelpful` says it when this vote is the one that takes the fact below the recall floor, and what
  brings it back (an evicted fact is never shown again, so a helpful vote is no way back). Votes that leave the fact
  above the floor, or find it already below, answer as before."""

from __future__ import annotations

import json

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider

GRAFANA = "The Grafana dashboard lives at grafana.internal on port 3000"


def _provider(tmp_path, **config):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 64, "default_trust": 0.5,
                                          **config})
    p.initialize(session_id="s1")
    return p


def _call(p, tool="fact_store", **args):
    return json.loads(p.handle_tool_call(tool, args))


def _add(p, content):
    fact_id = _call(p, action="add", content=content, category="tool")["fact_id"]
    trust = p._store.read("SELECT trust_score FROM facts WHERE fact_id = ?", (fact_id,))[0][0]
    assert trust == pytest.approx(0.5), "the votes below are counted from the default trust"
    return fact_id


def _found(p, query):
    return [f["fact_id"] for f in _call(p, action="search", query=query)["results"]]


def _review(p, **args):
    return {c["fact_id"]: c["reason"] for c in _call(p, action="review", **args)["candidates"]}


def test_review_lists_a_fact_the_configured_floor_keeps_out_of_recall(tmp_path):
    p = _provider(tmp_path, min_trust_threshold=0.45)
    try:
        fact = _add(p, GRAFANA)
        _call(p, "fact_feedback", action="unhelpful", fact_id=fact)  # 0.5 -> 0.4
        assert fact not in _found(p, "grafana dashboard port"), "the fixture: recall skips it under 0.45"
        reasons = _review(p)
        assert fact in reasons, "review does not list a fact that recall no longer returns"
        assert reasons[fact].startswith("low trust (below the recall floor"), reasons[fact]
        assert "rated unhelpful" not in reasons[fact]
    finally:
        p.shutdown()


def test_a_fact_at_the_floor_is_still_recalled_and_stays_out_of_review(tmp_path):
    p = _provider(tmp_path)  # the default floor, 0.3
    try:
        fact = _add(p, GRAFANA)
        for _ in range(2):  # 0.5 -> 0.4 -> 0.3 (0.30000000000000004 in floats)
            _call(p, "fact_feedback", action="unhelpful", fact_id=fact)
        assert fact in _found(p, "grafana dashboard port")
        assert fact not in _review(p)
        assert fact in _review(p, min_trust=0.35), "the call's min_trust is the floor for that call"
        exact = _add(p, "The staging database is backed up every night at 02:00")
        _call(p, action="update", fact_id=exact, trust_delta=-0.2)  # 0.5 - 0.2 == 0.3 exactly
        assert p._store.read("SELECT trust_score FROM facts WHERE fact_id = ?", (exact,))[0][0] == 0.3
        assert exact in _found(p, "staging database backed up")
        assert exact not in _review(p), "a fact exactly at the floor is still recalled"
    finally:
        p.shutdown()


def test_the_vote_that_takes_a_fact_out_of_recall_says_so(tmp_path):
    p = _provider(tmp_path)
    try:
        fact = _add(p, GRAFANA)
        first, second, third, fourth = (_call(p, "fact_feedback", action="unhelpful", fact_id=fact) for _ in range(4))
        assert "hint" not in first and "hint" not in second, (first, second)  # 0.4, 0.3: still recalled
        assert third["new_trust"] < 0.3 <= third["old_trust"]
        hint = third.get("hint", "")
        assert "recall floor" in hint and "0.3" in hint, third
        assert "trust_delta" in hint and "review" in hint, "the answer must say what brings the fact back"
        assert "hint" not in fourth, "a fact already below the floor was not taken out by this vote"
        assert fact not in _found(p, "grafana dashboard port")
        _call(p, action="update", fact_id=fact, trust_delta=0.3)  # the way back the hint names
        assert fact in _found(p, "grafana dashboard port")
    finally:
        p.shutdown()


def test_a_helpful_vote_answers_as_before(tmp_path):
    p = _provider(tmp_path)
    try:
        fact = _add(p, GRAFANA)
        answer = _call(p, "fact_feedback", action="helpful", fact_id=fact)
        # no hint; both vote counts since 0.37.0 (#159, point 1)
        assert set(answer) == {"fact_id", "old_trust", "new_trust", "helpful_count", "unhelpful_count"}, answer
    finally:
        p.shutdown()


@pytest.mark.parametrize("floor", [0.45, 0.4500004])
def test_the_hint_names_the_configured_floor_exactly(tmp_path, floor):
    # The agent raises the fact to the floor the hint names, so a rounded floor (0.4500004 shown as 0.45) would
    # leave it below the real cutoff.
    p = _provider(tmp_path, min_trust_threshold=floor)
    try:
        fact = _add(p, GRAFANA)
        answer = _call(p, "fact_feedback", action="unhelpful", fact_id=fact)  # 0.5 -> 0.4, below the floor
        assert f"min_trust_threshold {floor})" in answer.get("hint", ""), answer
    finally:
        p.shutdown()

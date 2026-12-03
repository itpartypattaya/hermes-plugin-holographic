"""An unhelpful vote leaves a count, as a helpful one does (#159, point 1; plans/2026-12-04-unhelpful-count.md).

Requirements, in the user's words:
- Every `fact_feedback unhelpful` adds one to the fact's unhelpful count; a helpful vote does not touch it, and an
  unhelpful one does not touch the helpful count. The answer to either vote carries both counts.
- `fact_store review` names the votes of a fact below the recall floor ("3 unhelpful votes"); a fact stored low
  without votes keeps the plain reason and is not said to have been voted down.
- A merge adds the copies' votes to the fact it keeps, and says how many it added.
- A new text is a new claim: changing or correcting a fact to another text, or reverting it to an earlier text,
  starts the count over — votes against the old wording are not the new one's. Moving trust alone keeps the count.
- A store written by an earlier release gets the count when a writer opens it; its facts start at 0 (votes before
  that were never recorded), and a second open changes nothing. A reader that opens such a file without migrating it
  (a subagent, the memory map) works as before and mentions no votes."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.memory_map import export_map
from hermes_plugin_holographic.retrieval import FactRetriever
from hermes_plugin_holographic.store import MemoryStore

REPO = Path(__file__).resolve().parent.parent
GRAFANA = "The Grafana dashboard lives at grafana.internal on port 3000"
BACKUP = "The staging database is backed up every night at 02:00"
ANSWER_KEYS = {"fact_id", "old_trust", "new_trust", "helpful_count", "unhelpful_count"}


def _provider(tmp_path, **config):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 64, "default_trust": 0.5,
                                          **config})
    p.initialize(session_id="s1")
    return p


def _call(p, tool="fact_store", **args):
    return json.loads(p.handle_tool_call(tool, args))


def _vote(p, fact, action="unhelpful"):
    return _call(p, "fact_feedback", action=action, fact_id=fact)


def _count(p, fact):
    return p._store.read("SELECT unhelpful_count FROM facts WHERE fact_id = ?", (fact,))[0][0]


def _review(p, **args):
    return {c["fact_id"]: c["reason"] for c in _call(p, action="review", **args)["candidates"]}


@pytest.fixture
def p(tmp_path):
    provider = _provider(tmp_path)
    yield provider
    provider.shutdown()


def test_each_unhelpful_vote_is_counted_and_both_answers_carry_both_counts(p):
    fact = _call(p, action="add", content=GRAFANA)["fact_id"]
    first, second = _vote(p, fact), _vote(p, fact)
    assert set(first) == ANSWER_KEYS, first  # 0.4: no hint, the fact is still recalled
    assert (first["unhelpful_count"], second["unhelpful_count"]) == (1, 2)
    helpful = _vote(p, fact, "helpful")
    assert set(helpful) == ANSWER_KEYS, helpful
    assert (helpful["helpful_count"], helpful["unhelpful_count"]) == (1, 2), "a helpful vote leaves the other count"
    third = _vote(p, fact)
    assert (third["helpful_count"], third["unhelpful_count"]) == (1, 3), "an unhelpful vote leaves the helpful count"
    assert _count(p, fact) == 3


def test_review_names_the_votes_and_only_where_there_were_votes(p):
    voted = _call(p, action="add", content=GRAFANA)["fact_id"]
    for _ in range(3):  # 0.5 -> 0.2
        _vote(p, voted)
    stored_low = _call(p, action="add", content=BACKUP)["fact_id"]
    _call(p, action="update", fact_id=stored_low, trust_delta=-0.3)  # below 0.3 without a single vote
    reasons = _review(p)
    assert reasons[voted] == "low trust (below the recall floor; 3 unhelpful votes)"
    assert reasons[stored_low] == "low trust (below the recall floor)"


def test_one_vote_under_a_raised_floor_reads_as_one(tmp_path):
    p = _provider(tmp_path, min_trust_threshold=0.45)
    try:
        fact = _call(p, action="add", content=GRAFANA)["fact_id"]
        _vote(p, fact)  # 0.4: below 0.45
        assert _review(p)[fact] == "low trust (below the recall floor; 1 unhelpful vote)"
    finally:
        p.shutdown()


def test_a_merge_adds_the_copies_votes_once(p):
    keep = _call(p, action="add", content="Alice Smith lives in Paris near the Louvre", origin="said")["fact_id"]
    copy = _call(p, action="add", content="Alice Smith is living in Paris by the Louvre zorblat",
                 origin="said")["fact_id"]
    _vote(p, keep)
    for _ in range(2):
        _vote(p, copy)
    result = _call(p, action="merge", fact_id=keep, **{"from": [copy]})
    assert result["counts_added"]["unhelpful"] == 2, result
    assert _count(p, keep) == 3
    again = _call(p, action="merge", fact_id=keep, **{"from": [copy]})
    assert again["counts_added"]["unhelpful"] == 0 and _count(p, keep) == 3


@pytest.mark.parametrize("action", ["change", "correct", "update"])
def test_a_new_text_starts_the_count_over(p, action):
    fact = _call(p, action="add", content="Bob Jones runs the observatory night shift", origin="said")["fact_id"]
    for _ in range(2):
        _vote(p, fact)
    args = {"origin": "said"} if action != "update" else {}
    answer = _call(p, action=action, fact_id=fact, content="Bob Jones runs the observatory day shift", **args)
    assert "error" not in answer, answer
    assert _count(p, fact) == 0, f"{action}: the votes were against the old wording"


def test_moving_trust_alone_keeps_the_count(p):
    fact = _call(p, action="add", content=GRAFANA)["fact_id"]
    for _ in range(2):
        _vote(p, fact)
    _call(p, action="update", fact_id=fact, trust_delta=0.3)
    trust = p._store.read("SELECT trust_score FROM facts WHERE fact_id = ?", (fact,))[0][0]
    assert trust == pytest.approx(0.6), "the fixture: the update moved trust (0.3 after two votes, + 0.3)"
    assert _count(p, fact) == 2


def test_a_revert_to_an_earlier_text_starts_the_count_over(p):
    fact = _call(p, action="add", content="Bob Jones runs the observatory night shift", origin="said")["fact_id"]
    _call(p, action="change", fact_id=fact, content="Bob Jones runs the observatory day shift", origin="said")
    for _ in range(2):  # votes against the day shift
        _vote(p, fact)
    answer = _call(p, action="revert", fact_id=fact)
    assert answer.get("status") == "reverted", answer
    assert _count(p, fact) == 0, "the votes were against the text the revert took away"


# --- a store an earlier release wrote ------------------------------------------------------------------------------


def _unavailable(reason):  # release CI must run these tests, not skip them
    (pytest.fail if os.environ.get("CI") else pytest.skip)(reason)


@pytest.fixture(scope="module")
def released(tmp_path_factory):
    """0.36.1, the last release without the count, as a package with a store registry of its own (another process)."""
    tag, name = "v0.36.1", "holo_v0361_unhelpful"
    if name in sys.modules:
        return sys.modules[name]
    if shutil.which("git") is None:
        _unavailable("git not available")
    shown = subprocess.run(["git", "-C", str(REPO), "archive", "--format=tar", tag], capture_output=True)
    if shown.returncode != 0:
        _unavailable(f"tag {tag} not available (fetch tags to run this test)")
    pkg = tmp_path_factory.mktemp(name) / name
    pkg.mkdir()
    with tarfile.open(fileobj=io.BytesIO(shown.stdout)) as tar:
        tar.extractall(pkg, filter="data")
    spec = importlib.util.spec_from_file_location(name, pkg / "__init__.py", submodule_search_locations=[str(pkg)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _voted_down_by_the_release(released, db) -> int:
    old = importlib.import_module(f"{released.__name__}.store").MemoryStore(str(db), hrr_dim=64)
    try:
        fact = old.add_fact(GRAFANA, category="tool")
        for _ in range(3):  # 0.5 -> 0.2, and 0.36.1 records no vote
            old.record_feedback(fact, helpful=False)
        return fact
    finally:
        old.close()


def test_a_reader_of_an_older_store_reviews_it_as_before(released, tmp_path):
    db = tmp_path / "m.db"
    fact = _voted_down_by_the_release(released, db)
    reader = MemoryStore(str(db), hrr_dim=64, migrate=False)
    try:
        reasons = {c["fact_id"]: c["reason"] for c in FactRetriever(reader).review()}
        assert reasons[fact] == "low trust (below the recall floor)"
        columns = {r[1] for r in reader.read("PRAGMA table_info(facts)")}
        assert "unhelpful_count" not in columns, "a reader adds no column"
    finally:
        reader.close()
    facts = {f["id"]: f for f in export_map(db)["FACTS"]}  # the memory map opens the file read-only
    assert facts[fact]["weak"][:1] == ["low_trust"]


def test_a_writer_adds_the_count_to_an_older_store_from_zero(released, tmp_path):
    db = tmp_path / "m.db"
    fact = _voted_down_by_the_release(released, db)
    p = HolographicMemoryProvider(config={"db_path": str(db), "hrr_dim": 64, "default_trust": 0.5})
    p.initialize(session_id="s1")
    try:
        assert _count(p, fact) == 0, "votes before the upgrade were never recorded"
        assert _review(p)[fact] == "low trust (below the recall floor)"
        assert _vote(p, fact)["unhelpful_count"] == 1
    finally:
        p.shutdown()
    again = MemoryStore(str(db), hrr_dim=64)  # a second writer's open: nothing to add, nothing reset
    try:
        assert again.read("SELECT unhelpful_count FROM facts WHERE fact_id = ?", (fact,))[0][0] == 1
    finally:
        again.close()

"""prefetch_line_chars: how much of a fact the block before a turn shows (issue #251). Two rules that differ by one word
came to the model with the asked one cut before its answer and the shorter sibling whole, so the sibling answered."""
from __future__ import annotations

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider
from test_duplicate_count import _run

_BODY = ("push or open pull requests. This applies to every repository of the team, to scheduled jobs and to interactive "
         "sessions alike, whoever asks for it, until the owner says in writing that the freeze is over and the usual review "
         "rules apply again to all branches.")
_SHORTER = f"Do not edit, commit, {_BODY} Marker: ALPHA7."
_LONGER = f"Do not edit, stage, commit, {_BODY} Marker: BRAVO9."
_ASK = "Which marker goes with the rule: do not edit, stage, commit, push or open pull requests?"


@pytest.fixture
def recall(tmp_path):
    opened = []

    def run(facts, query, **config):
        p = HolographicMemoryProvider(config={"db_path": str(tmp_path / f"{len(opened)}.db"), "hrr_dim": 64, **config})
        opened.append(p)
        p.initialize(session_id="s1")
        for fact in facts:
            p._store.add_fact(fact)
        return p, [line for line in p.prefetch(query, session_id="s1").splitlines() if line.startswith("- #")]
    yield run
    for p in opened:
        p.shutdown()


def test_the_asked_rule_reaches_the_model_with_its_answer(recall):
    assert len(_SHORTER) <= 300 < len(_LONGER)  # the pair of the report: only the sibling fitted the old cap
    _, lines = recall([_SHORTER, _LONGER], _ASK)
    assert lines[0].endswith(_LONGER) and lines[1].endswith(_SHORTER)


@pytest.mark.parametrize("cap, shown", [(300, 300), ("450", 450), (0, 1015)])
def test_the_cap_is_the_owners(recall, cap, shown):
    fact = "The garden pump " + "x" * 999
    _, (line,) = recall([fact], "How is the garden pump?", prefetch_line_chars=cap)
    text = line.split("] ", 1)[1]
    assert len(text) == shown and text.endswith("…") is (cap != 0)
    assert text.rstrip("…") == fact[:shown - (cap != 0)]


@pytest.mark.parametrize("value", [-1, 0.5, True, "many"])
def test_a_value_that_is_no_length_is_named(tmp_path, value):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "f.db"), "prefetch_line_chars": value})
    assert any("prefetch_line_chars" in problem for problem in p._config_problems)


def test_a_fact_past_the_budget_is_left_out_whole_not_cut(recall):
    p, lines = recall([_SHORTER, _LONGER], _ASK, prefetch_max_tokens=60)
    assert lines == [] and p._budget_last["dropped"] == 2


@pytest.mark.parametrize("cap", [300, 600, 450])
def test_duplicate_count_never_merges_two_revisions_cut_alike(tmp_path, recall, cap):
    stem = "The nightly backup of the family photo archive runs from the attic server " * 10
    rows = []
    for n, ending in enumerate(("to the blue disk", "to the cloud bucket"), 1):
        _, (line,) = recall([stem + ending], "Where does the nightly backup of the photo archive go?", prefetch_line_chars=cap)
        assert line.endswith("…")
        rows.append((n, "s", 1, f"<memory-context>\n{line}\n</memory-context>"))
    assert _run(tmp_path, rows, *(() if cap != 450 else ("--line-chars", "450")))[0] == 0

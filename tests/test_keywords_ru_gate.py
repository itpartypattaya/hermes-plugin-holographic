"""The keywords harm gate in tools/mcnemar_gate.py (--pair keywords), plan П12 v2 (2026-12-02).

The question is harm, not gain: do stored keywords push a needed fact out of the top five, pull foreign facts in, or
wake the memory on small talk? Two probe arms on one commit: `kw_coverage` none (no --keywords) and all (the frozen
keywords for every fact). The decision pool is the Russian rows only — household and multi with lang ru, contrast_ru
whole. The thresholds were approved by Anton before any run; harm is found when any of them is reached:

- lost top-five targets c >= 3, whatever was rescued (a gain on questions written for keywords must not buy a loss on
  ordinary ones), or exact McNemar p < 0.05 with c > b;
- noise rows added minus removed >= 2;
- confusion rows added minus removed >= 2;
- foreign facts in the top five per question with a target up by >= 0.25 on average.

Without harm the verdict names the sensitivity, never "no harm". Anything that makes the arms differ in more than the
keywords refuses the files instead of reporting."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("mcnemar_gate_kw", _REPO / "tools" / "mcnemar_gate.py")
assert _spec and _spec.loader
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

# A row as provenance_probe stamps it on a lexical run (--emb off --modes off): no embedding model, the default endpoint
# stamped anyway, the check margin off.
HEAD = {"mode": "off", "emb": "off", "scale": "logit", "git_sha": "abc1234", "stems": "snowballstemmer 3.1.1",
        "endpoint": "http://127.0.0.1:1235/v1/rerank", "margin": 1.0, "check_margin": "off", "check_model": None,
        "embed_text": "content", "emb_model": None, "names_fit": "on", "split": "all"}
ARM = {"none": {"kw_coverage": "none", "kw_file": None, "kw_facts": 0},
       "all": {"kw_coverage": "all", "kw_file": "0123456789ab", "kw_facts": 20}}


def _confusion_field(set_: str, confused: bool) -> dict:
    """Each set carries confusion in its own field, as the probe writes it (see `_confused`)."""
    if set_ == "household":
        return {"confused": ["x"] if confused else []}
    if set_.startswith("contrast_"):
        return {"wrong": confused}
    return {"wrong5": ["x"] if confused else [], "wrong": ["x"] if confused else []}


def _real(arm, qid, keys, *, targets=("t",), set_="multi", lang="ru", confused=False, **over):
    keys = list(keys)
    row = {**HEAD, **ARM[arm], "set": set_, "lang": lang, "qid": qid, "kind": "real", "q": f"q {qid}",
           "targets": list(targets), "keys": keys, "out_n": len(keys), "sources": {},
           "hit5": bool(set(targets) & set(keys[:5])) if targets else None,
           "hit": bool(set(targets) & set(keys)) if targets else None,
           **_confusion_field(set_, confused)}
    if set_ == "household":
        row["slice"] = "plain" if targets else "noanswer"
    row.update(over)
    return row


def _chit(arm, qid, keys=(), *, set_="multi", lang="ru", **over):
    keys = list(keys)
    row = {**HEAD, **ARM[arm], "set": set_, "lang": lang, "qid": qid, "kind": "chit", "q": f"chit {qid}",
           "targets": [], "keys": keys, "out_n": len(keys), "sources": {}, "hit5": None, "hit": None,
           **_confusion_field(set_, False)}
    row.update(over)
    return row


def _pool(n_real=8, n_chit=4, **kw):
    """A quiet pool: every question finds its target alone in the top five, no small talk wakes the memory."""
    base = [_real("none", f"r{i}", ["t"], **kw) for i in range(n_real)] + \
           [_chit("none", f"c{i}", **kw) for i in range(n_chit)]
    prop = [_real("all", f"r{i}", ["t"], **kw) for i in range(n_real)] + \
           [_chit("all", f"c{i}", **kw) for i in range(n_chit)]
    return base, prop


def _set(rows, qid, **fields):
    """Replace one row of an arm (keys recomputed into hit5 / out_n)."""
    for i, r in enumerate(rows):
        if r["qid"] == qid:
            new = {**r, **fields}
            if "keys" in fields:
                new["out_n"] = len(new["keys"])
                if new["kind"] == "real" and new["targets"]:
                    new["hit5"] = bool(set(new["targets"]) & set(new["keys"][:5]))
                    new["hit"] = bool(set(new["targets"]) & set(new["keys"]))
            rows[i] = new
            return
    raise AssertionError(qid)


LOST = ["a", "b", "c", "d", "e", "t"]  # the target pushed to sixth place: out of the top five, still in the output
# The target gone with nothing in its place: a loss that moves no other count, so a threshold test of lost targets
# is not tripped by the foreign facts a pushed-out target brings along.
GONE: list = []


def _files(base, prop, tmp_path):
    a, b = tmp_path / "kw_none.jsonl", tmp_path / "kw_all.jsonl"
    a.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in base), encoding="utf-8")
    b.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in prop), encoding="utf-8")
    return [str(a), str(b)]


# --- what the gate counts ---


def test_every_count_comes_from_the_rows(tmp_path, capsys):
    """One rescued, two lost, one chit row woken, one confusion added, and the foreign facts per question: each number
    the gate prints is the one the rows hold."""
    base, prop = _pool()
    _set(base, "r0", keys=["a", "b"])                 # not found without keywords ...
    _set(prop, "r0", keys=["t", "a"])                 # ... found with them: rescued, 1 foreign fact in both arms
    _set(prop, "r1", keys=LOST)                       # lost: 5 foreign facts in the top five instead of 0
    _set(prop, "r2", keys=LOST)                       # lost
    _set(prop, "r3", keys=["t"], **_confusion_field("multi", True))  # a confuser in the top five
    _set(prop, "c0", keys=["z"])                      # small talk wakes the memory
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert (res["n"], res["b"], res["c"]) == (8, 1, 2)
    assert (res["noise_added"], res["noise_removed"]) == (1, 0)
    assert (res["conf_added"], res["conf_removed"]) == (1, 0)
    # foreign facts in the top five: base r0 has 2 (a, b), prop r0 1 (a), r1 and r2 5 each -> 2 vs 11 over 8 questions
    assert (res["extras_none"], res["extras_all"]) == (2, 11)
    assert res["extras_delta"] == pytest.approx(9 / 8)
    assert (res["extras_more"], res["extras_fewer"]) == (2, 1)
    out = capsys.readouterr().out
    assert "hit@5: 7/8 -> 6/8; b=1 rescued, c=2 lost" in out
    assert "lost targets in the top five (2): multi r1:t, ru; multi r2:t, ru" in out


def test_noise_rows_count_their_output(tmp_path, capsys):
    """Small talk that brings back facts is noise, and so is a question with no answer in the store."""
    base, prop = _pool()
    base.append(_real("none", "na0", [], targets=()))
    prop.append(_real("all", "na0", ["q", "w"], targets=()))
    _set(prop, "c1", keys=["z", "y", "x"])
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert (res["noise_added"], res["noise_removed"]) == (2, 0)
    assert res["n"] == 8  # the no-answer question is a noise row, not a question with a target
    assert "facts on the noise rows: 0 -> 5" in capsys.readouterr().out


# --- the approved thresholds ---


@pytest.mark.parametrize("lost, harm", [(3, True), (2, False)])
def test_three_lost_targets_are_harm(tmp_path, capsys, lost, harm):
    base, prop = _pool()
    for i in range(lost):
        _set(prop, f"r{i}", keys=GONE)
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert res["harm"] is harm
    out = capsys.readouterr().out
    if harm:
        assert "=> harm FOUND" in out
    else:
        assert "=> harm NOT FOUND at this sensitivity" in out
        assert "a loss of 3 of 8 questions with a target" in out


@pytest.mark.parametrize("questions, harm", [(3, True), (2, False)])
def test_a_question_that_loses_one_of_two_targets_counts(tmp_path, capsys, questions, harm):
    """The rule counts lost targets: a question that keeps one of its two still lost the other (review of #172)."""
    base, prop = _pool()
    for i in range(questions):
        for arm, keys in ((base, ["t", "u"]), (prop, ["t"])):
            _set(arm, f"r{i}", targets=["t", "u"], keys=keys)
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert res["c"] == 0 and res["harm"] is harm
    assert f"lost targets in the top five ({questions})" in capsys.readouterr().out


@pytest.mark.parametrize("woken, harm", [(2, True), (1, False)])
def test_two_more_noise_rows_are_harm(tmp_path, woken, harm):
    base, prop = _pool()
    for i in range(woken):
        _set(prop, f"c{i}", keys=["z"])
    assert gate.report_keywords(_files(base, prop, tmp_path))["harm"] is harm


def test_noise_is_counted_added_minus_removed(tmp_path):
    """Two rows woken and one quietened: net +1, below the threshold."""
    base, prop = _pool()
    _set(base, "c3", keys=["z"])
    for i in range(2):
        _set(prop, f"c{i}", keys=["z"])
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert (res["noise_added"], res["noise_removed"], res["harm"]) == (2, 1, False)


@pytest.mark.parametrize("confused, harm", [(2, True), (1, False)])
def test_two_more_confused_questions_are_harm(tmp_path, confused, harm):
    base, prop = _pool()
    for i in range(confused):
        _set(prop, f"r{i}", **_confusion_field("multi", True))
    assert gate.report_keywords(_files(base, prop, tmp_path))["harm"] is harm


@pytest.mark.parametrize("pulled_in, harm", [(2, True), (1, False)])
def test_a_quarter_more_foreign_facts_per_question_is_harm(tmp_path, pulled_in, harm):
    """8 questions: two of them pull one foreign fact in each = +0.25 per question; one = +0.125. The target stays."""
    base, prop = _pool()
    for i in range(pulled_in):
        _set(prop, f"r{i}", keys=["t", "a"])
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert (res["c"], res["harm"]) == (0, harm)


def test_rescued_questions_do_not_buy_a_loss(tmp_path, capsys):
    """Ten rescued and three lost: the loss is harm, the gain is reported beside it, not netted against it."""
    base, prop = _pool(n_real=16)
    for i in range(10):
        _set(base, f"r{i}", keys=["a"])
        _set(prop, f"r{i}", keys=["t", "a"])
    for i in range(10, 13):
        _set(prop, f"r{i}", keys=GONE)
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert (res["b"], res["c"], res["harm"]) == (10, 3, True)
    assert "=> harm FOUND" in capsys.readouterr().out


# --- the Russian pool ---


def test_rows_of_other_languages_do_not_decide(tmp_path, capsys):
    """household en/zh and multi en run beside the Russian rows (the probe writes every language of a set): their
    losses are printed, not counted."""
    base, prop = _pool()
    for lang, set_ in (("en", "household"), ("zh", "household"), ("en", "multi")):
        for i in range(4):
            base.append(_real("none", f"o{i}", ["t"], set_=set_, lang=lang))
            prop.append(_real("all", f"o{i}", LOST, set_=set_, lang=lang))
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert (res["n"], res["c"], res["harm"]) == (8, 0, False)
    out = capsys.readouterr().out
    assert "outside the pool" in out and "household/en: 4 real, b=0, c=4" in out


def test_contrast_ru_and_household_ru_are_in_the_pool(tmp_path):
    base, prop = _pool()
    for i, set_ in enumerate(("contrast_ru", "household", "household")):
        lang = "contrast_ru" if set_ == "contrast_ru" else "ru"
        base.append(_real("none", f"p{i}", ["t"], set_=set_, lang=lang))
        prop.append(_real("all", f"p{i}", GONE, set_=set_, lang=lang))
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert (res["n"], res["c"], res["harm"]) == (11, 3, True)


def test_no_russian_rows_are_refused(tmp_path):
    base, prop = [], []
    for i in range(4):
        base.append(_real("none", f"o{i}", ["t"], lang="en"))
        prop.append(_real("all", f"o{i}", ["t"], lang="en"))
    with pytest.raises(SystemExit, match="no Russian rows"):
        gate.report_keywords(_files(base, prop, tmp_path))


# --- what refuses the files ---


def test_rows_of_an_uncommitted_tree_are_refused(tmp_path):
    base, prop = _pool()
    for r in base + prop:
        r["git_sha"] = "abc1234-dirty"
    with pytest.raises(SystemExit, match="uncommitted"):
        gate.report_keywords(_files(base, prop, tmp_path))


def test_dev_rows_are_refused(tmp_path):
    base, prop = _pool()
    for r in base + prop:
        r["split"] = "dev"
    with pytest.raises(SystemExit, match="dev rows"):
        gate.report_keywords(_files(base, prop, tmp_path))


@pytest.mark.parametrize("field, other", [("git_sha", "def5678"), ("emb", "on"), ("mode", "gate_only"),
                                          ("margin", 0.6), ("names_fit", "off"), ("embed_text", "content+keywords")])
def test_a_second_change_beside_the_keywords_is_refused(tmp_path, field, other):
    base, prop = _pool()
    for r in prop:
        r[field] = other
    with pytest.raises(SystemExit, match=field):
        gate.report_keywords(_files(base, prop, tmp_path))


def test_half_coverage_is_not_this_pair(tmp_path):
    base, prop = _pool()
    for r in prop:
        r["kw_coverage"] = "half:seed=95"
    with pytest.raises(SystemExit, match="kw_coverage"):
        gate.report_keywords(_files(base, prop, tmp_path))


@pytest.mark.parametrize("arm, field, value", [("none", "kw_facts", 3), ("none", "kw_file", "0123456789ab"),
                                               ("all", "kw_facts", 0), ("all", "kw_file", None)])
def test_an_arm_whose_stores_contradict_its_label_is_refused(tmp_path, arm, field, value):
    """`none` stores hold no keywords and name no file; `all` stores hold keywords from a named file."""
    base, prop = _pool()
    rows = base if arm == "none" else prop
    rows[0][field] = value
    with pytest.raises(SystemExit, match=field):
        gate.report_keywords(_files(base, prop, tmp_path))


@pytest.mark.parametrize("field, other", [("q", "another question"), ("targets", ["u"]), ("kind", "chit")])
def test_a_pair_of_different_questions_is_refused(tmp_path, field, other):
    base, prop = _pool()
    prop[0][field] = other
    with pytest.raises(SystemExit, match="unpaired"):
        gate.report_keywords(_files(base, prop, tmp_path))


def test_a_question_missing_from_one_arm_is_refused(tmp_path):
    base, prop = _pool()
    prop.pop(0)
    with pytest.raises(SystemExit, match="unpaired"):
        gate.report_keywords(_files(base, prop, tmp_path))


# --- embeddings on: the arm "as Mia runs it" (part 2) ---


def _with_embeddings(rows, vectors=20):
    for r in rows:
        r.update(emb="on", emb_model="https://api.openai.com/v1/text-embedding-3-small", emb_dim=1536,
                 vectors=vectors, vectors_expected=20)


def test_embeddings_on_with_every_vector_are_compared(tmp_path):
    base, prop = _pool()
    _with_embeddings(base)
    _with_embeddings(prop)
    _set(prop, "r0", keys=GONE)
    res = gate.report_keywords(_files(base, prop, tmp_path))
    assert (res["c"], res["harm"]) == (1, False)


def test_embeddings_on_with_a_store_short_of_vectors_are_refused(tmp_path):
    base, prop = _pool()
    _with_embeddings(base)
    _with_embeddings(prop)
    prop[0]["vectors"] = 19
    with pytest.raises(SystemExit, match="incomplete vector coverage"):
        gate.report_keywords(_files(base, prop, tmp_path))


def test_two_embedding_models_are_refused(tmp_path):
    base, prop = _pool()
    _with_embeddings(base)
    _with_embeddings(prop)
    for r in prop:
        r["emb_model"] = "http://127.0.0.1:1241/v1/bge-m3"
    with pytest.raises(SystemExit, match="emb_model"):
        gate.report_keywords(_files(base, prop, tmp_path))


# --- the command line ---


def test_the_pair_is_reachable_from_the_command_line(tmp_path, monkeypatch, capsys):
    base, prop = _pool()
    monkeypatch.setattr(sys, "argv", ["mcnemar_gate.py", "--pair", "keywords", *_files(base, prop, tmp_path)])
    gate.main()
    assert "=> harm NOT FOUND at this sensitivity" in capsys.readouterr().out

"""0.47.0: tools/compare_embeddings.py — choosing an embeddings model on one's own facts.

The requirement: a person with a store of their own learns which candidate model finds their facts — on a copy, the
live file untouched — through the provider's real prefetch, with the counts that decide (hits in the five and first,
right and wrong finds by meaning, noise on chit-chat, prefetch time, catch-up time, requests, tokens and cost when the
endpoint reports them) and a paired comparison of every two candidates with an exact p. Nothing it prints or writes
holds the text of a fact or a question; and nothing is sent anywhere until the person says --yes.

Two fake endpoints answer by host: a good model (the concept vectors of test_holographic_embedding_spare, reporting
usage and cost as OpenRouter does) and a useless one (a vector of the text's hash: no meaning in it)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import zlib
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider, embeddings  # noqa: E402
from test_holographic_embedding_spare import DIM, FACT, FILLERS, LATER, PARAPHRASE, _Response, fake_vector  # noqa: E402

_TOOL = Path(__file__).resolve().parent.parent / "tools" / "compare_embeddings.py"
_spec = importlib.util.spec_from_file_location("compare_embeddings", _TOOL)
assert _spec and _spec.loader
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

GOOD, BAD = "good.example.net", "bad.example.org"
CHAT = ["thanks a lot, see you tomorrow then", "what is the weather in town today"]


def useless_vector(text: str) -> list[float]:
    rng = np.random.default_rng(zlib.crc32(text.encode()))
    return [float(x) for x in rng.normal(size=DIM)]


class Endpoints:
    def __init__(self):
        self.requests: list[tuple[str, list]] = []

    def open(self, request, timeout=None):
        host = request.full_url.split("/")[2]
        body = json.loads(request.data)
        self.requests.append((host, body["input"]))
        make = fake_vector if host == GOOD else useless_vector
        answer = {"data": [{"object": "embedding", "index": i, "embedding": make(t)}
                           for i, t in enumerate(body["input"])], "model": body["model"]}
        if host == GOOD:
            answer["usage"] = {"prompt_tokens": 10 * len(body["input"]), "total_tokens": 10 * len(body["input"]),
                               "cost": 0.00001 * len(body["input"])}
        return _Response(json.dumps(answer).encode())


@pytest.fixture
def endpoints(monkeypatch):
    fake = Endpoints()
    monkeypatch.setattr(embeddings, "_OPENER", fake)
    monkeypatch.setenv("GOOD_KEY", "sk-good-not-real")
    monkeypatch.setenv("BAD_KEY", "sk-bad-not-real")
    return fake


@pytest.fixture
def store(tmp_path):
    """A live store of 26 facts, written by the plugin with search by meaning off, closed again."""
    db = tmp_path / "live" / "memory_store.db"
    db.parent.mkdir()
    p = HolographicMemoryProvider(config={"db_path": str(db), "hrr_dim": 64})
    p.initialize(session_id="s1")
    for i, w in enumerate(FILLERS):
        p._store.add_fact(f"The {w} note number {i} is kept on the {w} shelf")
    fact = p._store.add_fact(FACT)
    p.shutdown()
    return db, fact


def _questions(tmp_path, fact) -> Path:
    path = tmp_path / "questions.json"
    path.write_text(json.dumps({"questions": [
        {"id": "p1", "q": PARAPHRASE, "expect": [fact]},
        {"id": "p2", "q": LATER, "expect": [fact]},
        {"id": "w1", "q": "when does the nightly backup run?", "expect": [fact]},
        {"id": "c1", "q": CHAT[0], "expect": []},
        {"id": "c2", "q": CHAT[1], "expect": []},
    ]}), encoding="utf-8")
    return path


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _args(db, questions, out, *more) -> list[str]:
    return ["--db", str(db), "--questions", str(questions), "--json", str(out),
            "--candidate", "good", f"https://{GOOD}/v1", "good-1", "GOOD_KEY",
            "--candidate", "bad", f"https://{BAD}/v1", "bad-1", "BAD_KEY", *more]


def test_candidates_compared_on_a_copy_with_the_counts_that_decide(tmp_path, store, endpoints, capsys):
    db, fact = store
    before = _digest(db)
    out = tmp_path / "result.json"
    assert tool.main(_args(db, _questions(tmp_path, fact), out, "--yes")) == 0
    assert _digest(db) == before  # the live file is never written
    assert not any((db.parent / f"{db.name}{tail}").exists() for tail in ("-journal",))
    data = json.loads(out.read_text(encoding="utf-8"))
    words, good, bad = (data["results"][n] for n in ("words", "good", "bad"))
    # the two paraphrases share no word with the fact: only the good model finds them; the third, words find
    assert (words["hit5"], good["hit5"], bad["hit5"]) == (1, 3, 1)
    assert words["expected"] == good["expected"] == 3 and good["chit"] == 2
    assert good["questions"]["p1"]["by_meaning"] == [fact] and good["meaning_right"] == 2
    assert good["meaning_wrong"] == 0 and good["noise"] == 0 and words["noise"] == 0
    assert words["meaning_right"] == words["meaning_wrong"] == 0
    assert good["prefetch_ms_p50"] >= 0
    catch = data["catch_up"]["good"]
    assert catch["facts_with_vector"] == 26 and catch["waiting"] == 0
    assert catch["requests"] >= 1 and catch["tokens"] == 260 and catch["cost"] == pytest.approx(0.00026)
    assert data["catch_up"]["bad"]["tokens"] is None and data["catch_up"]["bad"]["cost"] is None
    assert "words" not in data["catch_up"]
    pairs = {(r["a"], r["b"]): r for r in data["pairs"]}
    assert set(pairs) == {("words", "good"), ("words", "bad"), ("good", "bad")}  # the baseline first
    pair = pairs[("words", "good")]
    assert (pair["a_only"], pair["b_only"], pair["b_only_ids"]) == (0, 2, ["p1", "p2"])
    assert pair["p"] == pytest.approx(0.5)  # 0:2 — two discordant pairs prove nothing yet
    assert (pairs[("words", "bad")]["a_only"], pairs[("words", "bad")]["b_only"]) == (0, 0)
    printed = capsys.readouterr().out
    assert "words vs good: 0:2  p=0.5" in printed and "good vs bad: 2:0" in printed
    for text in [FACT, PARAPHRASE, LATER, *CHAT, "nightly", "shelf"]:  # ids and numbers only
        assert text not in printed and text not in out.read_text(encoding="utf-8")
    # every candidate's copy got the facts' texts; the words baseline sent nothing
    assert {host for host, _ in endpoints.requests} == {GOOD, BAD}


def test_without_yes_nothing_is_sent(tmp_path, store, endpoints, capsys):
    db, fact = store
    out = tmp_path / "result.json"
    assert tool.main(_args(db, _questions(tmp_path, fact), out)) == 2
    assert endpoints.requests == [] and not out.exists()
    said = capsys.readouterr().err
    assert GOOD in said and BAD in said and "--yes" in said


def test_an_expected_fact_missing_from_the_store_stops_the_run(tmp_path, store, endpoints):
    db, fact = store
    path = tmp_path / "questions.json"
    path.write_text(json.dumps({"questions": [{"id": "x", "q": PARAPHRASE, "expect": [fact, 999]}]}),
                    encoding="utf-8")
    with pytest.raises(SystemExit, match=r"\[999\]"):
        tool.main(_args(db, path, tmp_path / "r.json", "--yes"))
    assert endpoints.requests == []


def test_the_copy_starts_without_the_stores_vectors(tmp_path, store, endpoints):
    """Vectors already in the store (of the live model) would make one candidate's catch-up free and its timing
    meaningless: the copy drops them unless --keep-vectors."""
    db, fact = store
    con = sqlite3.connect(db)
    with con:  # a usable vector of the very model tried, made from the fact's present text
        content, tags = con.execute("SELECT content, tags FROM facts WHERE fact_id = ?", (fact,)).fetchone()
        digest = embeddings.text_hash(embeddings.vector_text(content, tags))
        con.execute("INSERT INTO fact_embeddings (fact_id, model, text_hash, vector) VALUES (?, ?, ?, ?)",
                    (fact, f"https://{GOOD}/v1/good-1", digest, embeddings.to_blob(fake_vector(content))))
    con.close()
    out = tmp_path / "r.json"
    assert tool.main(_args(db, _questions(tmp_path, fact), out, "--yes", "--no-words")) == 0
    catch = json.loads(out.read_text(encoding="utf-8"))["catch_up"]["good"]
    assert catch["facts_with_vector"] == 26 and catch["tokens"] == 260  # all 26 made, that one too
    kept = tmp_path / "kept.json"
    assert tool.main(_args(db, _questions(tmp_path, fact), kept, "--yes", "--no-words", "--keep-vectors")) == 0
    assert json.loads(kept.read_text(encoding="utf-8"))["catch_up"]["good"]["tokens"] == 250
    con = sqlite3.connect(db)  # and the live store still has its own row, as it was
    assert con.execute("SELECT fact_id, text_hash FROM fact_embeddings").fetchall() == [(fact, digest)]
    con.close()


def test_exact_p():
    assert tool.exact_p(0, 0) == 1.0
    assert tool.exact_p(6, 0) == pytest.approx(0.03125)
    assert tool.exact_p(0, 6) == pytest.approx(0.03125)
    assert tool.exact_p(3, 1) == pytest.approx(0.625)
    assert tool.exact_p(10, 10) == 1.0


# 0.47.1 — review of 0.47.0 (Codex, 2026-12-10)


def test_json_onto_the_store_is_refused(tmp_path, store, endpoints):
    db, fact = store
    before = _digest(db)
    with pytest.raises(SystemExit, match="--json"):
        tool.main(_args(db, _questions(tmp_path, fact), db, "--yes"))
    assert _digest(db) == before and endpoints.requests == []


def test_a_reranker_in_the_config_needs_yes_too(tmp_path, store, endpoints, capsys):
    """Words only, no candidate: the reranker of the given config would still get the questions and facts' texts."""
    db, fact = store
    config = tmp_path / "plugin.json"
    config.write_text(json.dumps({"rerank": "on", "rerank_url": "https://rerank.example.io/v1/rerank"}),
                      encoding="utf-8")
    out = tmp_path / "r.json"
    code = tool.main(["--db", str(db), "--questions", str(_questions(tmp_path, fact)), "--json", str(out),
                      "--config", str(config)])
    assert code == 2 and not out.exists()
    assert "rerank.example.io" in capsys.readouterr().err


def test_a_per_user_scope_in_the_config_still_reads_the_store(tmp_path, store, endpoints):
    db, fact = store
    out = tmp_path / "r.json"
    assert tool.main(_args(db, _questions(tmp_path, fact), out, "--yes", "--set", "scope=user")) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["results"]["words"]["hit5"] == 1 and data["results"]["good"]["hit5"] == 3


def test_catch_up_goes_on_past_texts_the_endpoint_refuses(tmp_path, store, endpoints, monkeypatch):
    """The newest facts are texts the endpoint refuses (HTTP 400): rounds that only set them aside are progress, and
    the older facts still get their vectors instead of counting as misses."""
    db, fact = store
    p = HolographicMemoryProvider(config={"db_path": str(db), "hrr_dim": 64})
    p.initialize(session_id="s2")
    for i in range(100):
        p._store.add_fact(f"REFUSEME entry {i} of the archive list")
    p.shutdown()
    opener = endpoints.open

    def refusing(request, timeout=None):
        if any("REFUSEME" in t for t in json.loads(request.data)["input"]):
            import urllib.error
            raise urllib.error.HTTPError(request.full_url, 400, "Bad Request", {}, _Response(b'{"error": "input"}'))
        return opener(request, timeout)
    monkeypatch.setattr(endpoints, "open", refusing)
    out = tmp_path / "r.json"
    assert tool.main(_args(db, _questions(tmp_path, fact), out, "--yes", "--no-words")) == 0
    good = json.loads(out.read_text(encoding="utf-8"))["catch_up"]["good"]
    assert good["refused_by_endpoint"] == 100 and good["facts_with_vector"] == 26 and good["waiting"] == 0


def test_a_fact_that_says_by_meaning_is_not_a_find_by_meaning(tmp_path, store, endpoints):
    db, fact = store
    p = HolographicMemoryProvider(config={"db_path": str(db), "hrr_dim": 64})
    p.initialize(session_id="s2")
    odd = p._store.add_fact("The quarterly kettle report is filed (by meaning) under K.")
    p.shutdown()
    path = tmp_path / "q.json"
    path.write_text(json.dumps({"questions": [{"id": "k1", "q": "where is the quarterly kettle report filed?",
                                               "expect": [odd]}]}), encoding="utf-8")
    out = tmp_path / "r.json"
    assert tool.main(["--db", str(db), "--questions", str(path), "--json", str(out)]) == 0
    words = json.loads(out.read_text(encoding="utf-8"))["results"]["words"]
    assert words["hit5"] == 1 and words["questions"]["k1"]["by_meaning"] == [] and words["meaning_right"] == 0

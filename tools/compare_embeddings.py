r"""Which embeddings model finds YOUR facts? Compare candidates on a copy of your own store.

    python tools/compare_embeddings.py --db ~/.hermes/memory_store.db --questions my_questions.json \
        --candidate openai https://api.openai.com/v1 text-embedding-3-small OPENAI_API_KEY \
        --candidate gemini2 https://generativelanguage.googleapis.com/v1beta/openai gemini-embedding-2 GEMINI_API_KEY \
        --yes

The live database is never opened for writing: it is copied with SQLite's backup API (read-only source) into a
temporary folder, and every candidate gets its own copy of that one snapshot, with no stored vectors (--keep-vectors
keeps them). For each candidate the plugin's own after-turn catch-up makes the fact vectors, then every question goes
through the provider's real ``prefetch``, as before a turn. Words only (search by meaning off) is the baseline, always
run unless --no-words.

Questions: a JSON file ``{"questions": [{"id": "q01", "q": "...", "expect": [12]}, ...]}``. A question with expected
fact ids counts a hit when one of them is among the first five facts offered; one with ``"expect": []`` is noise —
chit-chat or another subject, where any fact offered is one too many. README, "Choosing a model on your own facts",
says how to write them.

Printed, per candidate: hits in the five, hits in first place, facts found by meaning that were expected and that were
not, noise, the median time of prefetch, the time, requests, tokens and cost of the catch-up when the endpoint reports
them (OpenRouter reports cost, OpenAI tokens). Then every pair: on how many questions one finds an expected fact and
the other does not (the discordant pairs), and the exact two-sided binomial p of that split. Only ids and numbers are
printed, never the text of a fact or a question; --json writes the same, per question.

The texts of your facts (those the plugin would send at all) and of your questions go to EVERY candidate's provider:
without --yes the tool says where and stops.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import itertools
import json
import logging
import math
import os
import sqlite3
import statistics
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_AGENT = Path(os.environ.get("HERMES_AGENT_REPO") or Path.home() / ".hermes" / "hermes-agent").expanduser()
for _p in (str(_AGENT), str(_REPO.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if "hermes_plugin_holographic" not in sys.modules:  # in tests the package is already loaded by conftest
    import importlib.util

    _spec = importlib.util.spec_from_file_location(
        "hermes_plugin_holographic", _REPO / "__init__.py", submodule_search_locations=[str(_REPO)])
    assert _spec and _spec.loader
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules["hermes_plugin_holographic"] = _mod
    _spec.loader.exec_module(_mod)

from hermes_plugin_holographic import HolographicMemoryProvider, _one_line  # noqa: E402
from hermes_plugin_holographic import embeddings, rerank  # noqa: E402

WORDS = "words"
TOP = 5
_MAX_TURNS = 400  # catch-up rounds per candidate; a round sends up to the plugin's per-turn cap
_STALL = 3  # rounds in a row that made no vector: the endpoint is down or refuses, the rest is reported as waiting


def exact_p(b: int, c: int) -> float:
    """Two-sided exact binomial p of a b:c split of the discordant pairs (McNemar's exact test)."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


class _Recorder:
    """The plugin's HTTP opener, passed through, counting per host the requests and what the answers report in
    ``usage`` (tokens; cost, which OpenRouter adds). Reads the body whole and hands the plugin a copy."""

    def __init__(self, inner):
        self.inner = inner
        self.usage: dict[str, dict] = {}

    def open(self, request, timeout=None):
        host = urllib.parse.urlsplit(request.full_url).hostname or "?"
        seen = self.usage.setdefault(host, {"requests": 0, "tokens": None, "cost": None})
        seen["requests"] += 1
        with self.inner.open(request, timeout=timeout) as response:
            body = response.read()
        try:
            usage = json.loads(body).get("usage") or {}
        except (ValueError, AttributeError):
            usage = {}
        tokens = usage.get("total_tokens", usage.get("prompt_tokens")) if isinstance(usage, dict) else None
        cost = usage.get("cost") if isinstance(usage, dict) else None
        if isinstance(tokens, (int, float)) and not isinstance(tokens, bool):
            seen["tokens"] = (seen["tokens"] or 0) + tokens
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            seen["cost"] = (seen["cost"] or 0.0) + float(cost)
        return _Body(body)


class _Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def load_questions(path: Path) -> list[dict]:
    """The question set, checked: ids unique, a text, expect a list of fact ids."""
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = data.get("questions") if isinstance(data, dict) else None
    if not isinstance(questions, list) or not questions:
        raise SystemExit(f"{path}: expected {{\"questions\": [{{\"id\", \"q\", \"expect\"}}, ...]}}")
    seen = set()
    for i, q in enumerate(questions):
        qid = q.get("id") if isinstance(q, dict) else None
        if not isinstance(qid, (str, int)) or str(qid) in seen:
            raise SystemExit(f"{path}: question {i + 1} has no id, or one used twice")
        seen.add(str(qid))
        expect = q.get("expect", [])
        if not isinstance(q.get("q"), str) or not q["q"].strip() or not isinstance(expect, list) or not all(
                isinstance(f, int) and not isinstance(f, bool) for f in expect):
            raise SystemExit(f"{path}: question {qid}: needs a text in q and a list of fact ids in expect")
    return questions


def copy_store(src: Path, dst: Path) -> None:
    """A consistent copy of *src* through SQLite's backup API; *src* is opened read-only."""
    source = sqlite3.connect(f"{src.resolve().as_uri()}?mode=ro", uri=True)
    try:
        target = sqlite3.connect(dst)
        try:
            with target:
                source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


def _blocks(block: str | None, contents: dict[int, str], line_chars: int) -> tuple[list[int], list[int]]:
    """(fact ids offered, in order; those offered by meaning) of a prefetch block ("- #<id> [trust] text (by meaning)
    ..."). The mark is looked for after the fact's own text (*contents*: the copy's), which may say "(by meaning)"."""
    ids, meaning = [], []
    for line in (block or "").splitlines()[1:]:
        if not line.startswith("- #"):
            continue
        try:
            fact_id = int(line[3:].split(" ", 1)[0])
        except ValueError:
            continue
        ids.append(fact_id)
        _, _, rest = line.partition("] ")
        text = _one_line(contents.get(fact_id, ""), line_chars)
        if " (by meaning)" in (rest[len(text):] if text and rest.startswith(text) else rest):
            meaning.append(fact_id)
    return ids, meaning


def _provider(config: dict, session: str) -> HolographicMemoryProvider:
    with contextlib.redirect_stdout(io.StringIO()):
        p = HolographicMemoryProvider(config=config)
        p.initialize(session_id=session)
    return p


def _meaning_stats(p: HolographicMemoryProvider):
    return json.loads(p.handle_tool_call("fact_store", {"action": "stats"})).get("search_by_meaning")


def catch_up(config: dict, recorder: _Recorder, host: str) -> dict:
    """Fact vectors for the whole copy through the plugin's own after-turn catch-up: rounds until none waits, the
    endpoint stalls, or _MAX_TURNS."""
    recorder.usage.clear()  # this candidate's catch-up only (two candidates may share a host)
    p = _provider(config, "compare-catch-up")
    started, stalled, made = time.perf_counter(), 0, -1
    try:
        for _ in range(_MAX_TURNS):
            stats = _meaning_stats(p)
            if not isinstance(stats, dict) or stats.get("waiting", 0) == 0:
                break
            # progress: a vector made, or a text the endpoint refused set aside (the next round sends the older facts)
            done = (stats.get("facts_with_vector") or 0) + (stats.get("refused_by_endpoint") or 0)
            stalled = stalled + 1 if done == made else 0
            if stalled >= _STALL:
                break
            made = done
            p._catch_up_vectors()  # what the core runs after every turn, without the turn's extraction
        stats = _meaning_stats(p)
    finally:
        p.shutdown()
    used = recorder.usage.get(host, {})
    return {"seconds": round(time.perf_counter() - started, 1), "requests": used.get("requests", 0),
            "tokens": used.get("tokens"), "cost": used.get("cost"),
            **{k: stats.get(k) for k in ("facts_with_vector", "waiting", "never_sent", "refused_by_endpoint")},
            "status": stats.get("status")}


def ask(config: dict, questions: list[dict], name: str, contents: dict[int, str]) -> dict:
    """Every question through prefetch, each as the first turn of a session of its own."""
    p = _provider(config, f"compare-{name}")
    out = {"hit5": 0, "hit1": 0, "expected": 0, "meaning_right": 0, "meaning_wrong": 0, "noise": 0, "chit": 0,
           "extra": 0, "ms": [], "questions": {}}
    try:
        for q in questions:
            p.on_session_switch(f"compare-{name}-{q['id']}", reset=True)
            started = time.perf_counter()
            block = p.prefetch(q["q"])
            out["ms"].append((time.perf_counter() - started) * 1000)
            offered, meaning = _blocks(block, contents, p._line_chars)
            top, expect = offered[:TOP], set(q.get("expect") or [])
            if expect:
                out["expected"] += 1
                hit = bool(expect & set(top))
                out["hit5"] += hit
                out["hit1"] += bool(top) and top[0] in expect
                out["extra"] += sum(1 for f in top if f not in expect)
            else:
                hit = None
                out["chit"] += 1
                out["noise"] += bool(offered)
            out["meaning_right"] += sum(1 for f in meaning if f in expect)
            out["meaning_wrong"] += sum(1 for f in meaning if f not in expect)
            out["questions"][str(q["id"])] = {"offered": offered, "by_meaning": meaning, "hit": hit}
    finally:
        p.shutdown()
    out["prefetch_ms_p50"] = round(statistics.median(out.pop("ms")), 1) if questions else None
    return out


def pairs(results: dict) -> list[dict]:
    """For every two candidates, over the questions with expected facts: b = the first finds and the second does not,
    c = the reverse; p of that split."""
    rows = []
    for a, b in itertools.combinations(results, 2):
        qa, qb = results[a]["questions"], results[b]["questions"]
        only_a = sorted(q for q, r in qa.items() if r["hit"] and not qb[q]["hit"])
        only_b = sorted(q for q, r in qb.items() if r["hit"] and not qa[q]["hit"])
        rows.append({"a": a, "b": b, "a_only": len(only_a), "b_only": len(only_b),
                     "p": exact_p(len(only_a), len(only_b)), "a_only_ids": only_a, "b_only_ids": only_b})
    return rows


def _env_file(path: Path, names: set[str]) -> None:
    """Only the named variables, from a KEY=value file, and only those not already set."""
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        if sep and key in names and not os.environ.get(key):
            os.environ[key] = value.strip().strip('"').strip("'")


def _base_config(path: Path | None, sets: list[str]) -> dict:
    config: dict = {}
    if path is not None:
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() in (".yaml", ".yml"):
            import yaml  # PyYAML: only for a YAML file
            config = yaml.safe_load(text) or {}
        else:
            config = json.loads(text)
        if not isinstance(config, dict):
            raise SystemExit(f"{path}: expected a mapping of the plugin's settings")
    for item in sets:
        key, sep, value = item.partition("=")
        if not sep:
            raise SystemExit(f"--set {item}: expected key=value")
        config[key.strip()] = value.strip()
    # the candidates decide everything about search by meaning; the database is the copy, read as one store (a scope
    # per user, chat or thread would open none here: no one is talking)
    return {k: v for k, v in config.items()
            if k not in ("db_path", "embeddings", "scope") and not k.startswith("embedding_")}


def _table(results: dict, catch: dict) -> list[str]:
    head = (f"{'candidate':<16}{'hit@5':>8}{'first':>8}{'mean+':>7}{'mean-':>7}{'noise':>8}{'p50 ms':>8}"
            f"{'catch-up s':>11}{'req':>6}{'tokens':>9}{'cost':>9}{'vectors':>9}")
    lines = [head]
    for name, r in results.items():
        c = catch.get(name) or {}
        vectors = "-" if not c else f"{c.get('facts_with_vector')}/{(c.get('facts_with_vector') or 0) + (c.get('waiting') or 0)}"
        lines.append(f"{name:<16}{r['hit5']:>5}/{r['expected']:<2}{r['hit1']:>5}/{r['expected']:<2}"
                     f"{r['meaning_right']:>7}{r['meaning_wrong']:>7}{r['noise']:>5}/{r['chit']:<2}"
                     f"{r['prefetch_ms_p50'] if r['prefetch_ms_p50'] is not None else '-':>8}"
                     f"{c.get('seconds', '-'):>11}{c.get('requests', '-'):>6}"
                     f"{'-' if c.get('tokens') is None else c['tokens']:>9}"
                     f"{'-' if c.get('cost') is None else round(c['cost'], 6):>9}{vectors:>9}")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", type=Path, required=True, help="your store (read-only: it is copied)")
    ap.add_argument("--questions", type=Path, required=True)
    ap.add_argument("--candidate", nargs=4, action="append", default=[],
                    metavar=("NAME", "URL", "MODEL", "KEY_ENV"), help="an embeddings endpoint to try (repeat)")
    ap.add_argument("--no-words", action="store_true", help="leave out the words-only baseline")
    ap.add_argument("--config", type=Path, help="the plugin's other settings (JSON or YAML mapping): rerank and so on")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="one more setting (repeat)")
    ap.add_argument("--env-file", type=Path, help="read the candidates' key variables (only those) from this file")
    ap.add_argument("--keep-vectors", action="store_true",
                    help="keep the vectors the copy already has (catch-up of that model then costs nothing)")
    ap.add_argument("--json", type=Path, help="write the results, per question (ids and numbers only), here")
    ap.add_argument("--yes", action="store_true", help="send the facts' texts to the candidates' providers")
    ap.add_argument("--verbose", action="store_true", help="the plugin's log on stderr")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.CRITICAL, stream=sys.stderr)
    names = [c[0] for c in args.candidate] + ([] if args.no_words else [WORDS])
    if len(set(names)) != len(names) or not names:
        raise SystemExit("every candidate needs a name of its own (and 'words' is the baseline's)")
    if not args.db.is_file():
        raise SystemExit(f"{args.db}: no such file")
    questions = load_questions(args.questions)
    if args.env_file:
        _env_file(args.env_file, {c[3] for c in args.candidate})
    if args.json and (args.json.resolve() == args.db.resolve()
                      or (args.json.exists() and os.path.samefile(args.json, args.db))):
        raise SystemExit("--json names the store itself: it would be overwritten")
    base = _base_config(args.config, args.set)
    hosts = {urllib.parse.urlsplit(c[1]).hostname or c[1] for c in args.candidate}
    reranker = rerank.settings_from(base)  # a reranker gets each question and the facts it reorders
    if reranker is not None:
        hosts.add(urllib.parse.urlsplit(reranker.url).hostname or reranker.url)
    hosts = sorted(hosts)
    if hosts and not args.yes:
        print(f"The texts of the facts in {args.db} and of {len(questions)} questions would go to: {', '.join(hosts)}."
              " Run again with --yes to send them.", file=sys.stderr)
        return 2

    recorder = _Recorder(embeddings._OPENER)
    embeddings._OPENER = recorder
    home = os.environ.get("HERMES_HOME")
    results: dict = {}
    catch: dict = {}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["HERMES_HOME"] = str(Path(tmp) / "home")  # the plugin reads no live profile
            (Path(tmp) / "home").mkdir()
            snapshot = Path(tmp) / "snapshot.db"
            copy_store(args.db, snapshot)
            with contextlib.closing(sqlite3.connect(snapshot)) as con:
                # the texts stay in memory, to tell the "(by meaning)" mark from a fact that says it; never printed
                contents = dict(con.execute("SELECT fact_id, content FROM facts"))
                facts = set(contents)
                with contextlib.suppress(sqlite3.OperationalError):  # the size the store's HRR vectors were made at:
                    # another one would re-encode them all in each copy, and recall would not be the store's own
                    stored_dim = con.execute("SELECT value FROM meta WHERE key = 'hrr_dim'").fetchone()
                    if stored_dim and "hrr_dim" not in base:
                        base["hrr_dim"] = int(stored_dim[0])
            missing = sorted({f for q in questions for f in q.get("expect") or []} - facts)
            if missing:
                raise SystemExit(f"expected facts not in the store: {missing}")
            plan = ([] if args.no_words else [(WORDS, None)]) + [(c[0], c[1:]) for c in args.candidate]
            for name, endpoint in plan:
                db = Path(tmp) / f"{len(results)}.db"
                copy_store(snapshot, db)
                if not args.keep_vectors:
                    with contextlib.closing(sqlite3.connect(db)) as con, con:
                        for table in (embeddings.VECTORS, embeddings.RESERVE_VECTORS):
                            with contextlib.suppress(sqlite3.OperationalError):  # a store older than its table
                                con.execute(f"DELETE FROM {table}")
                config = {**base, "db_path": str(db), "embeddings": "off"}
                if endpoint is not None:
                    url, model, key_env = endpoint
                    config.update({"embeddings": "on", "embedding_url": url, "embedding_model": model,
                                   "embedding_key_env": key_env, "embedding_catch_up_seconds": 60})
                    catch[name] = catch_up(config, recorder, urllib.parse.urlsplit(url).hostname or "?")
                results[name] = ask(config, questions, name, contents)
                print(f"{name}: done", file=sys.stderr, flush=True)
    finally:
        embeddings._OPENER = recorder.inner
        if home is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = home

    print(f"store: {len(facts)} facts; questions: {sum(1 for q in questions if q.get('expect'))} with expected facts, "
          f"{sum(1 for q in questions if not q.get('expect'))} without (noise)")
    print("\n".join(_table(results, catch)))
    print("hit@5, first: questions whose expected fact is in the five / first; mean+/mean-: facts offered by meaning "
          "that were / were not expected; noise: questions without expected facts that got any fact")
    rows = pairs(results)
    if rows:
        print("\npairs over the questions with expected facts (A finds, B does not : the reverse; exact two-sided p):")
        for r in rows:
            print(f"  {r['a']} vs {r['b']}: {r['a_only']}:{r['b_only']}  p={r['p']:.4g}"
                  + (f"  ({' '.join(r['a_only_ids'])} : {' '.join(r['b_only_ids'])})"
                     if r['a_only_ids'] or r['b_only_ids'] else ""))
    if args.json:
        args.json.write_text(json.dumps({"facts": len(facts), "catch_up": catch, "results": results, "pairs": rows},
                                        indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

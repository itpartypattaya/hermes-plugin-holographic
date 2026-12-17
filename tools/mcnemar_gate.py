"""Exact McNemar preview of the PR gate on a probe run (dev or test).

The gate agreed in PR #10 (maintainer, 2026-10-22), to be applied to the test split:
either a real paired gain in hit@5 (>= +5 points and exact McNemar p < 0.05) or fewer
irrelevant facts without losing the right ones — and on BOTH branches wrong-entity
(`confused`) and noise (`neg`) no higher than `off`, with the rows paired. This tool
computes both branches for every mode against `off` on whatever provenance_probe output
files you point it at:

    python tools/mcnemar_gate.py                      # all dev files
    python tools/mcnemar_gate.py results/provenance_household_dev_on.jsonl
    python tools/mcnemar_gate.py --pair margin <two files>       # PR #17 (--margin-pair is the same)
    python tools/mcnemar_gate.py --pair embed_text <two files>   # issue #95, gate G1
    python tools/mcnemar_gate.py --pair check_margin <files>     # issue #121: the off arm against the checked one
    python tools/mcnemar_gate.py --pair keywords <files>         # plan П12: harm of keywords, Russian pool

A file that cannot be compared honestly aborts instead of printing a pass: duplicated
rows, mixed runs (several git_sha/scale/endpoint/emb/split values) and targets that
disagree with `off` all raise; unpaired real AND chit rows are counted, printed and
block both branches (fix-list 19:07).

Raw rows are paired per (lang, qid); p is the two-sided exact binomial on the
discordant pair counts (b = rescued, c = lost).
"""
from __future__ import annotations

import collections
import glob
import json
import math
import os
import sys


def mcnemar(b: int, c: int) -> float:
    """Two-sided exact binomial p-value on the discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def _validate(rows: list[dict], path: str) -> None:
    """The report is impossible — we fail instead of staying silent (fix-list 19:07, items 2-3)."""
    seen = collections.Counter((r.get("mode"), r.get("kind"), r.get("lang"), r.get("qid"))
                               for r in rows)
    dup = sorted(k for k, v in seen.items() if v > 1)
    if dup:
        raise SystemExit(f"{path}: duplicate rows {dup[:5]} — the report is impossible")
    for field in ("git_sha", "scale", "endpoint", "emb", "split"):
        vals = sorted({str(r[field]) for r in rows if r.get(field) not in (None, "")})
        if len(vals) > 1:
            raise SystemExit(f"{path}: mixed runs — {field}={vals}")
    off_targets = {(r.get("lang"), r.get("qid")): (r.get("targets") or [])
                   for r in rows
                   if r.get("mode") == "off" and r.get("kind") == "real"}
    for r in rows:
        if r.get("mode") == "off" or r.get("kind") != "real":
            continue
        key = (r.get("lang"), r.get("qid"))
        if key in off_targets and (r.get("targets") or []) != off_targets[key]:
            raise SystemExit(f"{path}: targets disagree with off for {r.get('mode')} {key}: "
                             f"{r.get('targets')} != {off_targets[key]}")


def report(path: str) -> None:
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    _validate(rows, path)
    real = [r for r in rows if r["kind"] == "real"]
    chit = [r for r in rows if r["kind"] == "chit"]
    modes = sorted({r["mode"] for r in rows})
    if "off" not in modes:
        print(f"{path}: no off mode, skipped")
        return
    hits: dict[str, dict[tuple, bool]] = collections.defaultdict(dict)
    top5: dict[str, dict[tuple, set]] = collections.defaultdict(dict)
    confused = collections.Counter()
    lost = collections.Counter()
    neg = collections.Counter()
    # targets come from off only: a mismatch in another mode is a validation error,
    # not "whichever row was read last" (fix-list 19:07, item 3).
    off_targets = {(r["lang"], r["qid"]): set(r.get("targets") or [])
                   for r in real if r["mode"] == "off"}
    for r in real:
        key = (r["lang"], r["qid"])
        hits[r["mode"]][key] = bool(r["hit5"])
        top5[r["mode"]][key] = set((r.get("keys") or [])[:5])  # matched top-5 (item 8)
        if r.get("confused"):
            confused[r["mode"]] += 1
        if key in off_targets:
            lost[r["mode"]] += len(off_targets[key] - set(r.get("keys") or []))
    for r in chit:
        if (r.get("out_n") or 0) > 0:
            neg[r["mode"]] += 1

    base = hits["off"]
    n = len(base)
    base_hits = sum(base.values())
    # Branch B: per-target losses against off IN THE TOP FIVE — a multi-target question that keeps one
    # target and drops the other is a loss. Pairing covers real AND chit rows; unpaired blocks both
    # branches (a mode missing its chit block would otherwise lower `neg` and buy a pass).
    lost5: collections.Counter = collections.Counter()
    unpaired: dict[str, int] = {}
    chit_keys = {(r["lang"], r["qid"]) for r in chit if r["mode"] == "off"}
    for m in modes:
        if m == "off":
            continue
        keys_m, keys_o = set(hits[m]), set(base)
        chit_m = {(r["lang"], r["qid"]) for r in chit if r["mode"] == m}
        unpaired[m] = len(keys_m ^ keys_o) + len(chit_m ^ chit_keys)
        for k in keys_m & keys_o:
            off_targets_in_top5 = off_targets[k] & top5["off"][k]
            lost5[m] += len(off_targets_in_top5 - top5[m][k])
    print(f"\n== {os.path.basename(path)} | real={n} negatives={len(chit)} "
          f"| off hit5 {base_hits}/{n} confused={confused['off']} lost={lost['off']}")
    print(f"{'mode':15s} {'hit5':>8} {'pts':>6} {'b':>3} {'c':>3} {'p':>6} "
          f"{'conf':>5} {'lost':>5} {'l5':>3} {'unp':>4} {'neg':>4}  gate branches")
    for m in modes:
        cur = hits[m]
        b = sum(1 for k in base if not base[k] and cur.get(k))
        c = sum(1 for k in base if base[k] and not cur.get(k))
        h = sum(cur.values())
        pts = 100.0 * (h - base_hits) / n
        p = mcnemar(b, c)
        branches = ""
        if m != "off":
            # Shared guard for BOTH branches (agreed gate, 2026-10-22): pairing (real AND chit),
            # confused and noise no higher than off. A adds +5 points at p<0.05, B — l5==0 and
            # strictly less confusion (fix-list 19:07, item 4).
            guard = (unpaired.get(m, 0) == 0
                     and confused[m] <= confused["off"] and neg[m] <= neg["off"])
            if guard and pts >= 5.0 and p < 0.05:
                branches += "A"
            if guard and lost5[m] == 0 and confused[m] < confused["off"]:
                branches += "B"
            branches = branches or "-"
        print(f"{m:15s} {h:4d}/{n} {pts:+5.1f} {b:3d} {c:3d} {p:6.3f} "
              f"{confused[m]:5d} {lost[m]:5d} {lost5[m]:3d} {unpaired.get(m, 0):4d} {neg[m]:4d}  {branches}")
    bad = {m: v for m, v in unpaired.items() if v}
    if bad:
        print(f"  UNPAIRED rows vs off (both branches refuse to pass): {bad}")


def _confused(r: dict) -> bool:
    """A confuser in the top five, read from the row's OWN field: household stamps `confused`, multi and
    synthetic_zh a `wrong5` list, contrast a boolean `wrong` already computed against the top five.

    No fallback between the fields: multi's `wrong` covers the whole output, so an empty `wrong5` with a
    foreign key below the fifth position is not confusion — counting it anyway inflates the default side
    and hides a rise (the reviewer's reproduction of PR #31: top-five confusion 0 -> 1, reported 1 -> 1,
    gate passes)."""
    row_set = r.get("set")
    if row_set == "household":
        field = "confused"
    elif row_set in ("multi", "synthetic_zh"):
        field = "wrong5"
    elif row_set in ("contrast_ru", "contrast_en", "contrast_zh"):
        field = "wrong"
    else:
        raise SystemExit(f"unknown row shape — unsupported set {row_set!r}")
    if field not in r:
        raise SystemExit(f"unknown row shape — {row_set} requires {field}")
    return bool(r[field])


def _noise(r: dict) -> bool:
    """A row that showed anything it should not: chit with output, or a no-answer real row (a real row
    without targets — the maintainer's PR #17 recipe counts them as noise, unlike the mode report above)."""
    if (r.get("out_n") or 0) <= 0:
        return False
    if r.get("kind") == "chit":
        return True
    return r.get("kind") == "real" and not (r.get("targets") or [])


# One clean head for a whole paired comparison: a field that differs between the two runs is a second change. The
# check margin of issue #121 too: two runs of which one asked the check are not one change of margin or vector text.
# `stems` (plan П12б): the word stemming the probe's plugin had — "snowballstemmer <version>"; a run without it ("off")
# measures exact word matching, not the plugin users run. check_margin stays last: _CHECK_HEAD replaces it.
_HEAD = ("git_sha", "emb", "mode", "scale", "endpoint", "stems", "check_margin")
# --pair check_margin: the check margin is the change, and the ordinary margin must be the same in both arms
_CHECK_HEAD = _HEAD[:-1] + ("margin",)
# Issue #95 adds the embedding model and its vector size (two models are not one change of vector text), the margin,
# the keyword coverage and names_fit. The keywords file is one per set, so it is compared inside each pair, with the
# store's count of facts with keywords: only the vector text may differ.
_EMBED_TEXT_HEAD = _HEAD + ("emb_model", "emb_dim", "margin", "kw_coverage", "names_fit")


def _paired(paths: list[str], field: str, head: tuple, value=lambda v: v,
            same: tuple = ("q", "kind", "split"), unstamped_stems: bool = False) -> tuple[list[dict], list, dict, list]:
    """Rows of two runs that differ only in *field*, paired per (set, lang, qid): (rows, the two values sorted, value ->
    key -> row, the keys of real rows). Refuses — never reports — when the field has not exactly two values, a row
    does not carry it, the *head* differs or is missing, a key repeats or has no partner, or a pair differs in its
    query, kind, split or targets."""
    rows = []
    for path in paths:
        rows.extend(json.loads(line) for line in open(path, encoding="utf-8") if line.strip())
    for r in rows:  # a row written before the check margin was stamped ran without the check
        r.setdefault("check_margin", "off")
    # Word stems (plan П12б). A row written before the probe stamped them cannot say whether its run had them — the
    # first П12 runs did not, and only the journal caught it — so such rows are compared only on request
    # (--unstamped-stems), and the report says so; mixed with stamped rows they differ in the head and are refused.
    if unstamped_stems:
        for r in rows:
            r.setdefault("stems", "not recorded")
    unstamped = [i for i, r in enumerate(rows) if "stems" not in r]
    if unstamped:
        raise SystemExit(f"stems not recorded in {len(unstamped)} rows (row {unstamped[0]}): written before the probe "
                         f"stamped its word stemming — if that run had snowballstemmer (its journal says), compare "
                         f"them with --unstamped-stems")
    off = [i for i, r in enumerate(rows) if r["stems"] == "off"]
    if off:
        raise SystemExit(f"{len(off)} rows ran without word stems (row {off[0]}: stems off, no snowballstemmer where "
                         f"the probe ran): they measure exact word matching, not the plugin users run")
    unstamped = [i for i, r in enumerate(rows) if r.get(field) in (None, "")]
    if unstamped:
        raise SystemExit(f"{len(unstamped)} rows carry no {field} (row {unstamped[0]}) — a row that does "
                         f"not say which run it came from cannot be paired")
    values = sorted({value(r[field]) for r in rows})
    if len(values) != 2:
        raise SystemExit(f"expected rows stamped with exactly two values of {field}, got {values} — "
                         f"run provenance_probe twice and pass both files")
    # One clean head for the WHOLE comparison — the endpoint too: two rerank/embedding servers are not one
    # change. A field no row carries refuses the run instead of passing it (PR #31, item 2: the old
    # filter dropped empty values, so a run stamped with no endpoint at all was a run nobody checked).
    for name in head:
        missing = [i for i, r in enumerate(rows) if r.get(name) in (None, "")]
        if missing:
            raise SystemExit(f"{name} missing from {len(missing)} rows (row {missing[0]}) — the pairing "
                             f"needs one clean head")
        vals = sorted({str(r[name]) for r in rows})
        if len(vals) > 1:
            raise SystemExit(f"mixed runs — {name}={vals}: the pairing needs one clean head")
    seen = {m: set() for m in values}
    for r in rows:
        key = (r.get("set"), r.get("lang"), r.get("qid"))
        if key in seen[value(r[field])]:
            raise SystemExit(f"duplicate rows for {field} {r[field]} {key} — the report is impossible")
        seen[value(r[field])].add(key)
    # pairing is per (set, lang, qid): the field is what differs, not part of the pair key
    both = seen[values[0]] & seen[values[1]]
    only = {m: sorted(seen[m] - both, key=str) for m in values}
    if only[values[0]] or only[values[1]]:
        raise SystemExit(f"unpaired rows: {only[values[0]][:3]} vs {only[values[1]][:3]}")
    by = {m: {(r.get("set"), r.get("lang"), r.get("qid")): r for r in rows if value(r[field]) == m} for m in values}
    # Inside a pair only the field may differ: the query, the row kind, the split and the target set are
    # compared field by field, and a field one side does not carry refuses the pair (PR #31, item 2 —
    # real keys used to come from the proposal alone and the targets from the default with a fallback,
    # so a pair of different questions or different targets was reported as if it were one question).
    for key in sorted(both, key=str):
        a, b = by[values[0]][key], by[values[1]][key]
        for name in same:
            if name not in a or name not in b:
                raise SystemExit(f"unpaired {key}: {name} missing — a pair may differ only in {field}")
            if a[name] != b[name]:
                raise SystemExit(f"unpaired {key}: {name} {a[name]!r} != {b[name]!r}")
        if "targets" not in a or "targets" not in b:
            raise SystemExit(f"unpaired {key}: targets missing — a pair may differ only in {field}")
        if set(a["targets"]) != set(b["targets"]):
            raise SystemExit(f"unpaired {key}: targets {a['targets']} != {b['targets']}")
    # both sides carry the same kind (checked above): neither side alone decides what is real
    real_keys = [k for k, r in by[values[0]].items() if r.get("kind") == "real"]
    return rows, values, by, real_keys


def _check_value(value) -> float:
    """A check_margin to sort by: off, the default arm, above every margin."""
    return math.inf if value == "off" else float(value)


def _checker(rows: list[dict], checked: dict) -> str:
    """--pair check_margin: rows from one clean commit, and a checked arm that names one checker and one sha256 of its
    instruction (the wording changes the verdicts, #121) — refused otherwise; returned for the report's head."""
    if any(str(r["git_sha"]).endswith("-dirty") for r in rows):
        raise SystemExit("rows captured on a tree with uncommitted changes (git_sha ...-dirty): measure at a commit")
    stamps = {(r.get("check_model"), r.get("check_instruction_sha256")) for r in checked.values()}
    if len(stamps) != 1 or None in next(iter(stamps)):
        raise SystemExit(f"the checked arm must name one checker and one instruction sha256, got {sorted(stamps, key=str)}")
    model, sha = next(iter(stamps))
    return f" | margin {rows[0]['margin']} | checker {model}, instruction sha256 {sha}"


def report_margins(paths: list[str], field: str = "margin", unstamped_stems: bool = False) -> None:
    """Two-margin pairing for the PR #17 gate: rows stamped with `margin` (provenance_probe
    --recall-margin) are paired per (set, lang, qid) and compared 0.6 against 1.0 on one head.
    *field* "check_margin" (issue #121, provenance_probe --recall-check-margin) pairs the explicit off arm with the
    checked one instead, at one ordinary margin (_CHECK_HEAD), and adds what the check did on every turn.

    Reports hit@5 with exact McNemar on the pooled rows, the gained and lost top-five targets as
    `set/lang qid -> target`, noise (chit AND no-answer rows with output) and confusion — the four
    guards of the recipe: no target lost anywhere, noise not higher, confusion not higher, and the
    rescue passing p < 0.05 pooled (2026-10-24)."""
    checked = field == "check_margin"
    rows, margins, by, real_keys = _paired(paths, field, _CHECK_HEAD if checked else _HEAD,
                                           value=_check_value if checked else float, unstamped_stems=unstamped_stems)
    lo, hi = margins  # sorted ascending: lo is the proposal (0.6), hi the current default (1.0, or the check off)
    label = {lo: lo, hi: "off" if hi == math.inf else hi}
    checker = _checker(rows, by[lo]) if checked else ""

    hit = {m: {k: bool(by[m][k].get("hit5")) for k in real_keys} for m in margins}
    # b/c of McNemar: b = rescued BY the proposal (miss at the default, hit at the proposal), c = lost
    b = sum(1 for k in real_keys if not hit[hi][k] and hit[lo][k])
    c = sum(1 for k in real_keys if hit[hi][k] and not hit[lo][k])
    p = mcnemar(b, c)
    n = len(real_keys)

    def top5(m, k):
        return set((by[m][k].get("keys") or [])[:5])

    gained, lost = [], []
    for k in real_keys:
        targets = set(by[hi][k]["targets"])  # equal on both sides: checked per pair above
        for t in sorted(targets & (top5(lo, k) - top5(hi, k))):
            gained.append(f"{k[0]}/{k[1]} {k[2]} -> {t}")
        for t in sorted(targets & (top5(hi, k) - top5(lo, k))):
            lost.append(f"{k[0]}/{k[1]} {k[2]} -> {t}")
    noise = {m: sum(1 for r in by[m].values() if _noise(r)) for m in margins}
    conf = {m: sum(1 for k in real_keys if _confused(by[m][k])) for m in margins}
    hits = {m: sum(hit[m].values()) for m in margins}

    print(f"\n== {field if checked else 'margins'} {label[hi]} (default) vs {lo} (proposal){checker} | rows {n} real | "
          f"git_sha {rows[0].get('git_sha')} | stems: {rows[0]['stems']}")
    print(f"{'check' if checked else 'margin':>8} {'hit5':>9} {'noise':>6} {'confused':>9}")
    for m in (lo, hi):
        print(f"{label[m]:>8} {hits[m]:4d}/{n} {noise[m]:6d} {conf[m]:9d}")
    print(f"paired misses: b={b} (rescued at {lo}), c={c} (lost at {lo}), exact McNemar p={p:.4f}")
    print(f"gained targets in the top five ({len(gained)}): " + ("; ".join(gained) or "-"))
    print(f"lost targets in the top five ({len(lost)}): " + ("; ".join(lost) or "-"))
    if checked:  # every turn of the checked arm, also those that showed nothing: the journal does not see them
        turns = list(by[lo].values())
        outcomes = collections.Counter(r.get("check_outcome") for r in turns if r.get("check_outcome"))
        print(f"check: {sum(r.get('check_calls') or 0 for r in turns)} calls in {len(turns)} turns, "
              f"{dict(sorted(outcomes.items()))}, slowest {max((r.get('check_ms') or 0 for r in turns), default=0)} ms")
        if any(r.get("split") == "dev" for r in rows):
            print("  dev rows included: report them beside the test pool; they do not decide")
    # the gate judges THE PROPOSAL (lo) against the current default (hi)
    guards = {
        "no target lost": not lost,
        f"noise not higher ({noise[lo]} <= {noise[hi]})": noise[lo] <= noise[hi],
        f"confusion not higher ({conf[lo]} <= {conf[hi]})": conf[lo] <= conf[hi],
        f"pooled McNemar p < 0.05 ({p:.3f})": p < 0.05,
    }
    for name, ok in guards.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    verdict = all(guards.values())
    print(f"  => gate {'PASSES' if verdict else 'DOES NOT PASS'} on these files")


def _covered(r: dict) -> bool:
    """Did this row's store have every vector it should (provenance_probe stamps the counts per store)?"""
    return isinstance(r.get("vectors"), int) and r.get("vectors") == r.get("vectors_expected")


def report_embed_text(paths: list[str], unstamped_stems: bool = False) -> bool:
    """Gate G1 of issue #95 (decided 2026-11-16, before any run): two arms that differ only in what fact vectors are
    made from — `embed_text` content against content+keywords — on one head, one embedding model and one keywords
    file and coverage, every store fully covered. A new vector text moves every similarity, so targets and noise rows
    can both come and go; the gate counts both directions:

    - the gain: exact McNemar on top-five hits, b = rescued against c = lost, p < 0.05 with b > c;
    - every lost top-five target is listed as `set qid:target, lang` (listed, not a veto);
    - noise (chit and no-answer rows with output) and confusion as rows added minus rows removed, each <= 0.

    Reported beside the gate: the target anywhere in the output (a fact by meaning comes after up to five word matches),
    facts that came in by meaning, and the top-five count per set and language. Returns whether the gate passes."""
    # each store's keyword count too: a pair whose stores hold different keywords is not one question
    rows, values, by, real_keys = _paired(paths, "embed_text", _EMBED_TEXT_HEAD,
                                          same=("q", "kind", "split", "kw_file", "kw_facts"),
                                          unstamped_stems=unstamped_stems)
    if any(str(r["git_sha"]).endswith("-dirty") for r in rows):
        raise SystemExit("rows captured on a tree with uncommitted changes (git_sha ...-dirty): measure at a commit")
    if any(r.get("split") == "dev" for r in rows):
        raise SystemExit("dev rows: the decisive pool is the test split and the sets without a split")
    if values != ["content", "content+keywords"]:
        raise SystemExit(f"expected embed_text content and content+keywords, got {values}")
    if any(str(r["emb"]) != "on" for r in rows):
        raise SystemExit("embed_text pairs need embeddings on: off, both arms are the same run")
    short = [i for i, r in enumerate(rows) if not _covered(r)]
    if short:
        r = rows[short[0]]
        raise SystemExit(f"{len(short)} rows from stores with incomplete vector coverage (row {short[0]}: "
                         f"{r.get('vectors')} of {r.get('vectors_expected')}) — the run is discarded")
    base, prop = "content", "content+keywords"
    n = len(real_keys)

    def mcnemar_of(field):
        hit = {m: {k: bool(by[m][k].get(field)) for k in real_keys} for m in (base, prop)}
        b = sum(1 for k in real_keys if not hit[base][k] and hit[prop][k])
        c = sum(1 for k in real_keys if hit[base][k] and not hit[prop][k])
        return {m: sum(hit[m].values()) for m in (base, prop)}, b, c, mcnemar(b, c)

    def moved(flag) -> tuple[int, int]:
        """(rows the proposal added, rows it removed) of a per-row flag."""
        keys = list(by[base])
        added = sum(1 for k in keys if flag(by[prop][k]) and not flag(by[base][k]))
        removed = sum(1 for k in keys if flag(by[base][k]) and not flag(by[prop][k]))
        return added, removed

    hits5, b, c, p = mcnemar_of("hit5")
    hits_all, b_all, c_all, p_all = mcnemar_of("hit")
    lost, gained = [], []
    for k in real_keys:
        targets = set(by[base][k]["targets"])
        top = {m: set((by[m][k].get("keys") or [])[:5]) for m in (base, prop)}
        lost += [f"{k[0]} {k[2]}:{t}, {k[1]}" for t in sorted(targets & (top[base] - top[prop]))]
        gained += [f"{k[0]} {k[2]}:{t}, {k[1]}" for t in sorted(targets & (top[prop] - top[base]))]
    noise_add, noise_rm = moved(_noise)
    conf_add, conf_rm = moved(lambda r: r.get("kind") == "real" and _confused(r))
    by_meaning = {m: sum(1 for r in by[m].values() for tags in (r.get("sources") or {}).values() if "meaning" in tags)
                  for m in (base, prop)}

    head = rows[0]
    print(f"\n== embed_text content vs content+keywords | {n} real, {len(by[base]) - n} other rows | "
          f"git_sha {head['git_sha']} | {head['emb_model']} ({head['emb_dim']} dims) | keywords "
          f"{sorted({str(r['kw_file']) for r in rows})} {head['kw_coverage']} | splits {sorted({str(r.get('split')) for r in rows})} | stems: {head['stems']}")
    print(f"hit@5: {hits5[base]}/{n} -> {hits5[prop]}/{n}; b={b} rescued, c={c} lost, exact McNemar p={p:.4f}")
    print(f"target anywhere in the output: {hits_all[base]}/{n} -> {hits_all[prop]}/{n}; b={b_all}, c={c_all}, "
          f"p={p_all:.4f}")
    print(f"facts by meaning in the output: {by_meaning[base]} -> {by_meaning[prop]}")
    print(f"lost targets in the top five ({len(lost)}): " + ("; ".join(lost) or "-"))
    print(f"gained targets in the top five ({len(gained)}): " + ("; ".join(gained) or "-"))
    slices = sorted({(k[0], k[1]) for k in real_keys}, key=str)
    for s in slices:
        keys = [k for k in real_keys if (k[0], k[1]) == s]
        sb = sum(1 for k in keys if not by[base][k].get("hit5") and by[prop][k].get("hit5"))
        sc = sum(1 for k in keys if by[base][k].get("hit5") and not by[prop][k].get("hit5"))
        print(f"  {s[0]}/{s[1]}: {len(keys)} real, b={sb}, c={sc}")
    guards = {
        f"gain: McNemar p < 0.05 with b > c (b={b}, c={c}, p={p:.3f})": p < 0.05 and b > c,
        f"noise: added {noise_add} - removed {noise_rm} <= 0": noise_add - noise_rm <= 0,
        f"confusion: added {conf_add} - removed {conf_rm} <= 0": conf_add - conf_rm <= 0,
    }
    for name, ok in guards.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    verdict = all(guards.values())
    print(f"  => gate G1 {'PASSES' if verdict else 'DOES NOT PASS'} on these files")
    return verdict


# --pair keywords (plan П12 v2, thresholds approved by Anton 2026-12-02, before any run): the question is harm, so a
# threshold reached means harm. Counts, not significance: on ~75 questions McNemar needs six losses against none.
KW_HARM_LOST = 3          # lost top-five targets, whatever was rescued
KW_HARM_NOISE = 2         # noise rows added minus removed
KW_HARM_CONFUSION = 2     # confused questions added minus removed
KW_HARM_EXTRAS = 0.25     # foreign facts in the top five per question with a target, average rise
# The arms differ in the keywords only: one commit, one search setup (embeddings, rerank mode, margin, vector text).
_KEYWORDS_HEAD = _HEAD + ("margin", "names_fit", "embed_text")


def _russian(key: tuple) -> bool:
    """The decision pool: household and multi rows in Russian, contrast_ru whole (its rows carry the set as lang)."""
    return key[1] == "ru" or key[0] == "contrast_ru"


def _foreign5(r: dict) -> int:
    """Facts in the top five that are not this question's targets."""
    targets = set(r["targets"])
    return sum(1 for k in (r.get("keys") or [])[:5] if k not in targets)


def report_keywords(paths: list[str], unstamped_stems: bool = False) -> dict:
    """Plan П12 v2: do stored keywords harm recall in Russian? Two probe arms that differ only in `kw_coverage` — none
    (no --keywords) and all (the frozen keywords for every fact) — on one clean commit. Counted on the Russian rows:

    - lost (c) and rescued (b) top-five targets with exact McNemar, per set and slice;
    - noise (chit and no-answer rows with output) and confusion as rows added minus rows removed;
    - foreign facts in the top five per question with a target, and the facts shown on the noise rows.

    Harm is found when any approved threshold is reached (KW_HARM_*); lost targets are not netted against rescued ones.
    Otherwise the verdict states the sensitivity — the measurement does not see smaller harm. Rows of other languages
    are printed beside the pool and do not decide. Returns the counts and `harm`."""
    rows, values, by, real_keys = _paired(paths, "kw_coverage", _KEYWORDS_HEAD, unstamped_stems=unstamped_stems)
    if any(str(r["git_sha"]).endswith("-dirty") for r in rows):
        raise SystemExit("rows captured on a tree with uncommitted changes (git_sha ...-dirty): measure at a commit")
    if any(r.get("split") == "dev" for r in rows):
        raise SystemExit("dev rows: the decisive pool is the test split and the sets without a split")
    if values != ["all", "none"]:
        raise SystemExit(f"expected kw_coverage none and all, got {values} — run the probe without --keywords and "
                         f"with --keywords <file> --kw-coverage all")
    base, prop = "none", "all"
    for r in by[base].values():
        if r.get("kw_file") is not None or r.get("kw_facts") != 0:
            raise SystemExit(f"the none arm names kw_file {r.get('kw_file')!r} with kw_facts {r.get('kw_facts')!r}: "
                             f"its stores must hold no keywords")
    for r in by[prop].values():
        if not r.get("kw_file") or not isinstance(r.get("kw_facts"), int) or r["kw_facts"] <= 0:
            raise SystemExit(f"the all arm names kw_file {r.get('kw_file')!r} with kw_facts {r.get('kw_facts')!r}: "
                             f"its stores must hold the keywords of a named file")
    if any(str(r["emb"]) == "on" for r in rows):  # the arm as Mia runs it: one model, every store fully covered
        for name in ("emb_model", "emb_dim"):
            vals = sorted({str(r.get(name)) for r in rows})
            if len(vals) > 1 or any(r.get(name) is None for r in rows):
                raise SystemExit(f"{name} {vals}: embeddings on need one model in both arms")
        short = [i for i, r in enumerate(rows) if not _covered(r)]
        if short:
            r = rows[short[0]]
            raise SystemExit(f"{len(short)} rows from stores with incomplete vector coverage (row {short[0]}: "
                             f"{r.get('vectors')} of {r.get('vectors_expected')}) — the run is discarded")

    pool = [k for k in by[base] if _russian(k)]
    if not pool:
        raise SystemExit("no Russian rows: the pool is household and multi with lang ru and contrast_ru")
    targeted = [k for k in real_keys if _russian(k) and by[base][k]["targets"]]
    n, n_noise = len(targeted), sum(1 for k in pool if k not in targeted)

    hit = {m: {k: bool(by[m][k].get("hit5")) for k in targeted} for m in (base, prop)}
    b = sum(1 for k in targeted if not hit[base][k] and hit[prop][k])
    c = sum(1 for k in targeted if hit[base][k] and not hit[prop][k])
    p = mcnemar(b, c)
    lost, gained = [], []
    for k in targeted:
        top = {m: set((by[m][k].get("keys") or [])[:5]) for m in (base, prop)}
        targets = set(by[base][k]["targets"])
        lost += [f"{k[0]} {k[2]}:{t}, {k[1]}" for t in sorted(targets & (top[base] - top[prop]))]
        gained += [f"{k[0]} {k[2]}:{t}, {k[1]}" for t in sorted(targets & (top[prop] - top[base]))]

    def moved(keys, flag) -> tuple[int, int]:
        added = sum(1 for k in keys if flag(by[prop][k]) and not flag(by[base][k]))
        removed = sum(1 for k in keys if flag(by[base][k]) and not flag(by[prop][k]))
        return added, removed

    noise_add, noise_rm = moved(pool, _noise)
    conf_add, conf_rm = moved(targeted, _confused)
    foreign = {m: {k: _foreign5(by[m][k]) for k in targeted} for m in (base, prop)}
    extras = {m: sum(foreign[m].values()) for m in (base, prop)}
    delta = (extras[prop] - extras[base]) / n if n else 0.0
    more = sum(1 for k in targeted if foreign[prop][k] > foreign[base][k])
    fewer = sum(1 for k in targeted if foreign[prop][k] < foreign[base][k])
    noise_facts = {m: sum(by[m][k].get("out_n") or 0 for k in pool if k not in targeted) for m in (base, prop)}

    head = rows[0]
    print(f"\n== keywords none vs all (Russian pool) | {n} questions with a target, {n_noise} noise rows | git_sha "
          f"{head['git_sha']} | emb {head['emb']}{'' if head['emb'] != 'on' else ' ' + str(head['emb_model'])} | "
          f"mode {head['mode']} | keyword files {sorted({str(by[prop][k]['kw_file']) for k in pool})} | stems: "
          f"{head['stems']}")
    print(f"hit@5: {sum(hit[base].values())}/{n} -> {sum(hit[prop].values())}/{n}; b={b} rescued, c={c} lost, "
          f"exact McNemar p={p:.4f}")
    print(f"lost targets in the top five ({len(lost)}): " + ("; ".join(lost) or "-"))
    print(f"gained targets in the top five ({len(gained)}): " + ("; ".join(gained) or "-"))
    print(f"noise rows: added {noise_add} - removed {noise_rm}; facts on the noise rows: "
          f"{noise_facts[base]} -> {noise_facts[prop]}")
    print(f"confusion rows: added {conf_add} - removed {conf_rm}")
    print(f"foreign facts in the top five: {extras[base]} -> {extras[prop]} over {n} questions "
          f"({delta:+.3f} per question); more on {more}, fewer on {fewer}")
    for s in sorted({(k[0], k[1], by[base][k].get("slice")) for k in targeted}, key=str):
        keys = [k for k in targeted if (k[0], k[1], by[base][k].get("slice")) == s]
        sb = sum(1 for k in keys if not hit[base][k] and hit[prop][k])
        sc = sum(1 for k in keys if hit[base][k] and not hit[prop][k])
        print(f"  {s[0]}/{s[1]}{'' if s[2] is None else '/' + s[2]}: {len(keys)} real, b={sb}, c={sc}")
    outside = [k for k in real_keys if not _russian(k) and by[base][k]["targets"]]
    if outside:
        print("outside the pool (printed, not counted):")
        for s in sorted({(k[0], k[1]) for k in outside}, key=str):
            keys = [k for k in outside if (k[0], k[1]) == s]
            sb = sum(1 for k in keys if not by[base][k].get("hit5") and by[prop][k].get("hit5"))
            sc = sum(1 for k in keys if by[base][k].get("hit5") and not by[prop][k].get("hit5"))
            print(f"  {s[0]}/{s[1]}: {len(keys)} real, b={sb}, c={sc}")

    guards = {
        f"lost targets {max(len(lost), c)} >= {KW_HARM_LOST}, or McNemar p < 0.05 with c={c} > b={b} (p={p:.3f})":
            max(len(lost), c) >= KW_HARM_LOST or (p < 0.05 and c > b),  # targets, not questions: one can lose one of two (#172)
        f"noise: added {noise_add} - removed {noise_rm} >= {KW_HARM_NOISE}": noise_add - noise_rm >= KW_HARM_NOISE,
        f"confusion: added {conf_add} - removed {conf_rm} >= {KW_HARM_CONFUSION}":
            conf_add - conf_rm >= KW_HARM_CONFUSION,
        f"foreign facts per question {delta:+.3f} >= +{KW_HARM_EXTRAS}": n > 0 and delta >= KW_HARM_EXTRAS,
    }
    for name, reached in guards.items():
        print(f"  {'HARM' if reached else 'ok  '}  {name}")
    harm = any(guards.values())
    if harm:
        print("  => harm FOUND on these files")
    else:
        def pct(k: int, of: int) -> str:
            return f"{100 * k / of:.1f} pp" if of else "-"
        print(f"  => harm NOT FOUND at this sensitivity: a loss of {KW_HARM_LOST} of {n} questions with a target "
              f"({pct(KW_HARM_LOST, n)}), noise of {KW_HARM_NOISE} of {n_noise} rows ({pct(KW_HARM_NOISE, n_noise)}), "
              f"confusion of {KW_HARM_CONFUSION}, foreign facts +{KW_HARM_EXTRAS} per question; smaller harm is not "
              f"seen")
    return {"n": n, "n_noise": n_noise, "b": b, "c": c, "p": p, "noise_added": noise_add, "noise_removed": noise_rm,
            "conf_added": conf_add, "conf_removed": conf_rm, "extras_none": extras[base], "extras_all": extras[prop],
            "extras_delta": delta, "extras_more": more, "extras_fewer": fewer, "harm": harm}


def main() -> None:
    # --unstamped-stems: compare rows written before the stems stamp (plan П12б), on every pair entry point
    args = [a for a in sys.argv[1:] if a != "--unstamped-stems"]
    legacy = len(args) < len(sys.argv) - 1
    if args[:1] == ["--margin-pair"]:
        report_margins(args[1:], unstamped_stems=legacy)
        return
    if args[:1] == ["--pair"]:
        field = args[1] if len(args) > 1 else ""
        paths = args[2:]
        if field in ("margin", "check_margin"):
            report_margins(paths, field, unstamped_stems=legacy)
        elif field == "embed_text":
            report_embed_text(paths, unstamped_stems=legacy)
        elif field == "keywords":
            report_keywords(paths, unstamped_stems=legacy)
        else:
            raise SystemExit("--pair margin|check_margin|embed_text|keywords <files>")
        return
    paths = sys.argv[1:] or sorted(
        glob.glob(os.path.join(os.path.dirname(__file__), "..",
                               "results", "provenance_household_dev*.jsonl")))
    for path in paths:
        report(path)


if __name__ == "__main__":
    main()
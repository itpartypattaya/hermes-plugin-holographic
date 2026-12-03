"""Estonian limits probe (after 0.36.0, issue #170; not shipped, data not in the repo): what the first forms of
text._et_first reach, and what a compound rule would. Numbers: results/2026-12-et-fi/estonian-limits.md. The search
measures (M1 - M3) are tools/et_fi_probe.py and tools/african_probe.py.

Data: Universal Dependencies, UD_Estonian-EWT (CC BY-SA 4.0; UD_Estonian-EDT is CC BY-NC-SA: a cross-check only), as
tools/et_fi_probe.py reads it: <ud>/UD_Estonian-EWT__et_ewt-ud-{train,dev,test}.conllu.

Run (the venv has snowballstemmer 3.x; without it the stems are the words and the numbers are wrong):
    python -I -X utf8 tools/et_limits_probe.py nouns --root <tree> --ud <dir> [--repo UD_Estonian-EDT]
    python -I -X utf8 tools/et_limits_probe.py compounds --ud <dir>

nouns:     every noun token that is not in its first form (the lemma): does Snowball's stem join it with the first
           form, and is the first form among the guesses of text._et_first_forms?
compounds: UD marks the parts of a compound in the lemma (kodu_töö). How many noun tokens are compounds, and when a
           simple noun of four letters or more ends a longer noun (the test German compounds get), is it at the seam?
"""
from __future__ import annotations

import argparse
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import african_probe as ap


def nouns_of(ud: Path, repo: str) -> collections.Counter:
    """(form, lemma with its seams) -> tokens, lower-cased."""
    rows: collections.Counter = collections.Counter()
    for f in sorted(ud.glob(repo + "__*.conllu")):
        for line in f.read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if len(p) >= 6 and p[0].isdigit() and p[3] == "NOUN" and p[1].isalpha() and "Case=" in p[5]:
                rows[(p[1].lower(), p[2].lower().replace("=", ""))] += 1
    return rows


def nouns(args) -> None:
    ap.ROOT = args.root
    t, _, _ = ap.load_plugin()
    assert "et" in t._STEMMERS, "snowballstemmer 3.x is missing: the numbers would be wrong"
    total = stemmed = guessed = cased = guesses = 0
    missed: collections.Counter = collections.Counter()
    for (form, lemma), n in nouns_of(args.ud, args.repo).items():
        lemma = lemma.replace("_", "")
        if form == lemma:
            continue
        total += n
        stem, lemma_stem = t.stem(t.fold(form), "et"), t.stem(t.fold(lemma), "et")
        if len(stem) >= t._ET_MIN_STEM and stem in (lemma_stem, t.fold(lemma)):
            stemmed += n
            continue
        found = t._et_first_forms(form)
        guesses += n * len(found)
        if lemma in found:
            guessed += n
            cased += n * found[lemma]
        else:
            missed[(form, lemma)] += n
    print(f"{args.repo}: noun tokens not in the first form {total}")
    print(f"  Snowball's stem is the first form's: {stemmed / total:.1%}")
    print(f"  the first form is among the guesses: {guessed / total:.1%} (a case ending taken off: {cased / total:.1%})")
    print(f"  neither: {(total - stemmed - guessed) / total:.1%}; guesses per form {guesses / max(total - stemmed, 1):.1f}")
    print("  missed most:", ", ".join(f"{f} / {lm} {n}" for (f, lm), n in missed.most_common(25)))


def compounds(args) -> None:
    rows: collections.Counter = collections.Counter()
    for (_, lemma), n in nouns_of(args.ud, args.repo).items():
        rows[lemma] += n
    total = sum(rows.values())
    compound = sum(n for lemma, n in rows.items() if "_" in lemma)
    simple = [lemma for lemma in rows if "_" not in lemma and len(lemma) >= 4]
    seam = elsewhere = 0
    ends: collections.Counter = collections.Counter()
    wrong: collections.Counter = collections.Counter()
    for lemma, n in rows.items():
        word, parts = lemma.replace("_", ""), lemma.split("_")
        tails = {"".join(parts[i:]) for i in range(1, len(parts))}
        for head in simple:
            if len(word) >= len(head) + 3 and word.endswith(head):
                if head in tails:
                    seam += n
                    ends[head] += n
                else:
                    elsewhere += n
                    wrong[f"{word} / {head}"] += n
    print(f"{args.repo}: noun tokens {total}, compounds {compound} ({compound / total:.1%})")
    print(f"  a simple noun of four letters or more ends a longer noun: at a seam {seam}, elsewhere {elsewhere} "
          f"({seam / max(seam + elsewhere, 1):.1%} at a seam)")
    print("  commonest ends:", ", ".join(f"{h} {n}" for h, n in ends.most_common(15)))
    print("  not at a seam:", ", ".join(f"{w} {n}" for w, n in wrong.most_common(10)))


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("nouns", "compounds"):
        s = sub.add_parser(name)
        s.add_argument("--ud", type=Path, required=True)
        s.add_argument("--repo", default="UD_Estonian-EWT")
        if name == "nouns":
            s.add_argument("--root", type=Path, required=True)
    args = p.parse_args()
    nouns(args) if args.cmd == "nouns" else compounds(args)


if __name__ == "__main__":
    main()

"""Estonian and Finnish probe (0.36.0, issue #170; not shipped, data not in the repo). Thresholds and the meaning of
each measure: results/2026-12-et-fi/README.md. Retrieval on FLORES (span, noisy, gate) is tools/african_probe.py.

Data (CC BY-SA 4.0, downloaded by hand, read only):
    FLORES-200: <flores>/{dev,devtest}/<code>.<split>   (see tools/african_probe.py)
    UD: UD_Estonian-EWT et_ewt-ud-*.conllu, UD_Finnish-TDT fi_tdt-ud-*.conllu (UD_Estonian-EDT is CC BY-NC-SA: a
        cross-check only)

Run (the venv has snowballstemmer and numpy), once on the baseline tree and once on the branch:
    python -I -X utf8 tools/et_fi_probe.py dump --root <tree> --flores <dir> --out base.json
    python -I -X utf8 tools/et_fi_probe.py forms --root <tree> --ud <dir> --out forms_base.json
    python -I -X utf8 tools/et_fi_probe.py compare base.json branch.json

dump:    Analysis.langs (Latin) or Analysis.cyrillic of every FLORES sentence and four-word span of every language,
         of every short phrase (tools/et_fi_short.tsv); the share of et / fi tokens whose stem is shorter than four
         letters; capitalised tokens not at a sentence start (nor after . ! ? :) dropped as function words (M1,
         M1-short, M4).
compare: per language, sentences and spans whose languages changed; short phrases of the old languages that gained
         et or fi; fi read as et and et as fi.
forms:   M2. A store of UD test sentences; a query is four words of a stored sentence with one noun replaced by
         another case form of its lemma seen in the corpus. recall@1/@5 by direction (oblique form in the question,
         nominative singular in the fact: the case of issue #170), and the false recall of the same kind of query for
         sentences the store does not hold.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import african_probe as ap

SHORT = Path(__file__).with_name("et_fi_short.tsv")
NEW = ("et", "fi")
UD = {"et": "UD_Estonian-EWT", "fi": "UD_Finnish-TDT"}


def langs_of(t, text: str, cyrillic: bool) -> list[str]:
    a = t.analyze(text)
    if cyrillic:
        return list(getattr(a, "cyrillic", ("ru",)))
    return list(a.langs) + (["?"] if not a.determined else [])  # "?": undetermined (all of LATIN)


def spans(sents: list[str]) -> list[str]:
    return [q for _, q in ap.span_queries(sents)]


def stems_and_names(t, sents: list[str]) -> dict:
    short = words = names = names_dropped = 0
    for s in sents:
        a = t.analyze(s)
        for w in a.words:
            if not w.stop and not w.identifier and w.text.isalpha():
                words += 1
                short += len(w.stem) < 4
        tokens = s.split()
        dropped = {w.text for w in a.words if w.stop}
        for before, tok in zip(tokens, tokens[1:]):
            if before.rstrip("\"'»”)]").endswith((".", "!", "?", ":")):
                continue  # a second sentence of the line starts here: "See", "Kui" are no names
            tok = tok.strip(ap_punct())
            if tok[:1].isupper() and tok.isalpha():
                names += 1
                names_dropped += t.fold(tok.lower()) in dropped
    return {"short_stems": round(short / max(words, 1), 4),
            "names_dropped": round(names_dropped / max(names, 1), 4), "names": names}


def ap_punct() -> str:
    return ".,;:!?\"'()[]«»“”„…"


def dump(args) -> dict:
    ap.ROOT = args.root
    t, _, _ = ap.load_plugin()
    out: dict = {"root": str(args.root), "flores": {}, "spans": {}, "short": [], "m4": {}}
    for lang, code in ap.FLORES.items():
        if not code.endswith(("_Latn", "_Cyrl")):
            continue
        sents = ap.sentences(args.flores, lang, args.split)
        cyr = code.endswith("_Cyrl")
        out["flores"][lang] = [langs_of(t, s, cyr) for s in sents]
        out["spans"][lang] = [langs_of(t, q, cyr) for q in spans(sents)]
    for lang in ("en", *NEW):
        out["m4"][lang] = stems_and_names(t, ap.sentences(args.flores, lang, args.split))
    for line in SHORT.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            lang, phrase = line.split("\t", 1)
            out["short"].append([lang, phrase, langs_of(t, phrase, False)])
    return out


def compare(base: dict, new: dict) -> dict:
    rep: dict = {"flores": {}, "spans": {}, "short_old_gained": [], "short_new": [], "m4": {"base": base["m4"],
                                                                                            "branch": new["m4"]}}
    for part in ("flores", "spans"):
        for lang, rows in base[part].items():
            other = new[part][lang]
            changed = sum(a != b for a, b in zip(rows, other))
            told = sum(r == [lang] for r in other)
            among = sum(lang in r for r in other)
            entry = {"n": len(rows), "changed": changed, "changed_share": round(changed / max(len(rows), 1), 4),
                     "exact": round(told / max(len(rows), 1), 4), "among": round(among / max(len(rows), 1), 4)}
            for x in NEW:
                if x != lang:
                    entry[f"read_as_{x}"] = sum(x in r for r in other)
            rep[part][lang] = entry
    for (lang, phrase, b), (_, _, n) in zip(base["short"], new["short"]):
        if lang in NEW:
            rep["short_new"].append([lang, phrase, b, n])
        elif any(x in n and x not in b for x in NEW):
            rep["short_old_gained"].append([lang, phrase, b, n])
    old = [row for row in base["short"] if row[0] not in NEW]
    rep["short_old_share"] = round(len(rep["short_old_gained"]) / max(len(old), 1), 4)
    return rep


def conllu(path: Path) -> list[list[tuple[str, str, str, str]]]:
    """Sentences as (form, lemma, upos, feats)."""
    out, cur = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            if cur:
                out.append(cur)
            cur = []
            continue
        p = line.split("\t")
        if len(p) >= 6 and p[0].isdigit():
            cur.append((p[1], p[2], p[3], p[5]))
    if cur:
        out.append(cur)
    return out


def forms(args) -> dict:
    ap.ROOT = args.root
    t, store_mod, retr_mod = ap.load_plugin()
    for item in args.set:  # a switch of text.py, e.g. _ET_MIN_STEM=3, to measure one change at a time
        name, value = item.split("=", 1)
        setattr(t, name, int(value))
    n = args.window
    rep = {}
    for lang, repo in UD.items():
        files = sorted(args.ud.glob(f"{repo}__*.conllu"))
        test = [f for f in files if f.name.endswith("-test.conllu")][0]
        corpus = [s for f in files for s in conllu(f)]
        lemma_forms: dict[str, dict[str, str]] = {}  # lemma -> form (lower) -> feats
        for s in corpus:
            for form, lemma, upos, feats in s:
                if upos == "NOUN" and form.isalpha() and "Case=" in feats:
                    lemma_forms.setdefault(lemma.lower(), {}).setdefault(form.lower(), feats)
        sents = conllu(test)
        texts = [" ".join(tok[0] for tok in s) for s in sents]
        queries = []  # (sentence index, query, direction)
        for i, s in enumerate(sents):
            words = [tok[0] for tok in s]
            for j, (form, lemma, upos, feats) in enumerate(s):
                if upos != "NOUN" or not form.isalpha() or "Case=" not in feats:
                    continue
                others = [f for f, fe in lemma_forms.get(lemma.lower(), {}).items() if f != form.lower()]
                if not others:
                    continue
                nominative = "Case=Nom" in feats and "Number=Sing" in feats
                pick = sorted(others)[i % len(others)]
                oblique = "Case=Nom" not in lemma_forms[lemma.lower()][pick]
                lo = max(0, min(j - 1, len(words) - n))
                window = words[lo:lo + n]
                window[j - lo] = pick
                queries.append((i, " ".join(window), "obl->nom" if nominative and oblique else "other"))
                break  # one query per sentence: the first noun with another form
        half = len(texts) // 2
        held_q = [q for q in queries if q[0] < half]
        absent_q = [q for q in queries if q[0] >= half]
        with tempfile.TemporaryDirectory() as d:
            store = store_mod.MemoryStore(db_path=str(Path(d) / "m.db"))
            ids = []
            for f in texts[:half]:
                try:
                    ids.append(store.add_fact(f))
                except store_mod.DuplicateContentError as e:
                    ids.append(e.fact_id)
            r = retr_mod.FactRetriever(store)
            res: dict = {}
            for i, q, direction in held_q:
                got = [x["fact_id"] for x in r.search(q, limit=5, min_trust=0.0)]
                for key in (direction, "all"):
                    e = res.setdefault(key, {"n": 0, "r@1": 0, "r@5": 0})
                    e["n"] += 1
                    e["r@1"] += bool(got) and got[0] == ids[i]
                    e["r@5"] += ids[i] in got
                if args.detail:
                    res.setdefault("queries", []).append([q, direction, got.index(ids[i]) + 1 if ids[i] in got else 0])
            false = sum(bool(r.relevant(q, r.search(q, limit=10, min_trust=0.0))) for _, q, _ in absent_q)
            store.close() if hasattr(store, "close") else None
        for key, e in res.items():
            if key == "queries":
                continue
            e["r@1"], e["r@5"] = round(e["r@1"] / max(e["n"], 1), 4), round(e["r@5"] / max(e["n"], 1), 4)
        res["false"] = {"n": len(absent_q), "share": round(false / max(len(absent_q), 1), 4)}
        rep[lang] = res
    return rep


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump")
    d.add_argument("--root", type=Path, required=True)
    d.add_argument("--flores", type=Path, required=True)
    d.add_argument("--split", default="devtest")
    d.add_argument("--out", type=Path, required=True)
    f = sub.add_parser("forms")
    f.add_argument("--root", type=Path, required=True)
    f.add_argument("--ud", type=Path, required=True)
    f.add_argument("--out", type=Path, required=True)
    f.add_argument("--set", action="append", default=[], metavar="NAME=INT")
    f.add_argument("--window", type=int, default=4, help="words in a query (4: the measure of the thresholds)")
    f.add_argument("--detail", action="store_true", help="also every query with the rank of its sentence (0: missed)")
    c = sub.add_parser("compare")
    c.add_argument("base", type=Path)
    c.add_argument("branch", type=Path)
    c.add_argument("--out", type=Path)
    args = p.parse_args()
    if args.cmd == "compare":
        rep = compare(json.loads(args.base.read_text(encoding="utf-8")), json.loads(args.branch.read_text(encoding="utf-8")))
        text = json.dumps(rep, ensure_ascii=False, indent=1)
        if args.out:
            args.out.write_text(text, encoding="utf-8", newline="\n")
        print(text)
        return
    rep = dump(args) if args.cmd == "dump" else forms(args)
    args.out.write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8", newline="\n")
    print(f"{args.cmd}: written {args.out}")


if __name__ == "__main__":
    main()

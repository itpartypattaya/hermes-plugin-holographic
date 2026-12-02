# Estonian and Finnish: harm thresholds and measurements (issue #170, 2026-12-02)

Written and committed **before any run on the branch**. The thresholds were approved by the maintainer on
2026-12-02 (plan `plans/2026-12-02-estonian-170.md`, decision Р4). Baseline and branch results go into separate,
later commits; `git log` shows the order.

## The question

Estonian (`et`) and Finnish (`fi`) get Snowball stemmers, function words and language detection in one release. Two
things are measured: the harm to the languages the plugin already reads (a text that changes language loses its
stemmer, a function word of a new language drops a word of an old one), and the gain for the new ones (case forms of
one word meet).

## Data (not in the repository; read only)

- FLORES-200 devtest and dev (`flores200_dataset.tar.gz`, CC BY-SA 4.0): every language `tools/african_probe.py`
  covers, plus `est_Latn` and `fin_Latn`.
- Universal Dependencies (forms with lemmas and case): UD_Estonian-EWT (CC BY-SA 4.0) and UD_Finnish-TDT (CC BY-SA
  4.0) are the measured sets. UD_Estonian-EDT is CC BY-NC-SA 3.0: a cross-check only, never the deciding number.
- A short-phrase set written by hand for this measurement (committed with the harness): 60–100 short messages in
  the Latin languages the plugin already reads, built around the words Estonian and Finnish share with them (`on`,
  `et`, `ja`, `me`, `te`, `mis`, `see`, `nad`, `veel`, `se`, `he`, `ne`, `en` …), plus Estonian and Finnish ones.

## Measurements

- **M1, detection.** Per language: sentences whose `Analysis.langs` changed between baseline and branch, on FLORES
  devtest (1012 sentences) and on four-word spans of the same sentences (`span_queries`); `fi` read as `et` and the
  other way round; the new languages' share told right.
- **M1-short.** The short-phrase set: phrases of the old languages whose `langs` gained `et` or `fi` (a tie or a
  change).
- **M2, case forms.** UD nouns: a question that names the noun in another case than the fact does. Store: UD test
  sentences; query: four words of a stored sentence with the noun replaced by another form of its lemma from the
  corpus; recall@1/@5 (`FactRetriever.search`), and false recall of the same kind of query for sentences the store
  does not hold (`relevant`). Split: oblique form in the question, nominative in the fact — the case of the issue.
- **M3, retrieval.** `span`, `noisy`, `gate` of `tools/african_probe.py` for et, fi, en and every old Latin language.
- **M4, short stems and names.** Share of Estonian and Finnish tokens whose stem is shorter than four letters;
  capitalised tokens not at a sentence start dropped as function words (et, fi, en).

## Thresholds

| measure | threshold |
|---|---|
| M1, full FLORES sentences, every old language | `langs` changed in ≤ 3 of 1012 |
| M1, four-word spans, every old language | `langs` changed in ≤ 1 % |
| M1-short, old-language phrases | `et` or `fi` added to `langs` in ≤ 2 % |
| M3, en and every old Latin language | span r@5 and gate hit not lower than −0.5 pp; gate false not higher than +0.5 pp |
| M4, names dropped as function words | not higher than +0.5 pp (et, fi, en) |
| M2, Estonian key without the final stem vowel (option В2-б) | kept only if oblique→nominative r@5 gains ≥ 5 pp over Snowball alone and M2 false recall rises ≤ 1 pp |

### Addendum (2026-12-02, after the first baseline dump, before any branch number was read)

- **Negation pairs.** At least ten statement / negation pairs in Estonian and in Finnish, first person and consonant
  gradation among them ("Mari sööb liha" / "Mari ei söö liha", "Juon kahvia" / "En juo kahvia", "Pidän kahvista" /
  "En pidä kahvista"): **0 pairs** that `merge_loss` lets merge without a negation loss. Finnish "Ne asuvat Oulussa"
  (ne, they) is no negation; French text with "ne … pas" keeps its polarity as on the baseline (0 changes).
- **M2 for Finnish** (a strong-grade key, the Finnish counterpart of В2-б): the same rule as В2-б.
- **M1-short** gained the words folding makes homographs of other languages (`nama`, `mille`, `taksi`, `Mina`,
  `Sina`, `Tama`, `Han`, `tata`, `silla`, `viela`); the baseline dump is run again with them.

A threshold missed means the change that missed it is reworked or dropped, not the threshold. The gain for Estonian
and Finnish (M1 told right, M2, M3) is reported as numbers; it has no pass mark except the one for В2-б.

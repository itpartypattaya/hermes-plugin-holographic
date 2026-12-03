# Estonian limits (0.36.1): measured results (2026-12-03)

Baselines: `088cabe` (0.35.0, the thresholds' baseline) and `8abf139` (0.36.0: Estonian and Finnish). Branch: the
commit that adds this file, with the Finnish changes of 0.36.1 (`finnish.md`). Thresholds: `README.md` here, the same
as for 0.36.0. Tools: `tools/et_fi_probe.py` (M1, M4, M2), `tools/african_probe.py` (M3, FLORES limited to the Latin
languages), `tools/et_limits_probe.py` (what the first forms reach on UD), all run through `uv run --with
snowballstemmer==3.1.1`.

What changed for Estonian (see `text.py`, "Estonian: the first form of a case form"):
- a word of Estonian text carries the first forms it may be a case form of: guessed by rule (the stem vowel and a case
  ending taken off, the weak grade made strong) and from a hand-written table of the commonest nouns whose stems no
  rule joins (`vesi: vee vett vette vete`, `laps: lapse last laste lapsi`, also at the end of a compound);
- a guess meets a fact as a whole word: in Estonian facts both ways; in a fact of another language as the word itself
  when a case ending was taken off for it, as a same-root word (`_DERIV_WEIGHT`, never recalls alone) when it is the
  bare word;
- Estonian questions scan the store (`_SCAN_LANGUAGES`), and facts brought in by a first form are ranked by coverage;
- the language: `kas` counts as a shared word; beside a function word, `õ` (not before `e`), `üü` and the endings
  `-nud`, `-vad`, `-sid`, `-takse`, `-jad` (words of six letters or more) count as Estonian's own (FLORES-200, words
  of five letters or more: 1.6 / 2.4 / 1.7 / 0.7 / 0.3 % of the Estonian ones, at most 0.04 % of another language's).

## M1, telling the language (FLORES-200 devtest)

| | threshold | against 088cabe | against 0.36.0 |
|---|---|---|---|
| full sentences, every old language | ≤ 3 of 1012 changed | max 1 (Yoruba, as in 0.36.0) | 0 |
| four-word spans, every old language | ≤ 1 % | max 0.3 % (Turkish, as in 0.36.0) | 0 |
| short phrases of the old languages gaining `et` or `fi` | ≤ 2 % | 0 of 96 | 0 |

| Estonian | 0.36.0 | branch |
|---|---|---|
| sentences told Estonian alone | 68.2 % | 88.2 % |
| among tied languages | 80.3 % | 93.0 % |
| four-word spans alone / among | 25.7 % / 42.5 % | 44.7 % / 54.1 % |
| Estonian sentences that get Finnish | 34 | 16 |
| short Estonian phrases told Estonian | 8 of 10 | 9 of 10 (`kas sa tuled homme`; not `me läheme koju`: Finnish) |

## M4, names dropped as function words

Estonian 0.52 % (0.36.0: 0.62 %), Finnish 0.00 %, English 1.37 %, both as in 0.36.0.

## M2, case forms (UD Estonian-EWT, four-word queries)

| | 0.35.0 | 0.36.0 | branch |
|---|---|---|---|
| oblique → nominative r@1 (n=103) | 86.4 % | 83.5 % | 85.4 % |
| oblique → nominative r@5 | 96.1 % | 95.1 % | 97.1 % |
| all queries r@1 (n=388) | 89.4 % | 89.4 % | 90.7 % |
| false recall (n=319) | 43.0 % | 35.7 % | 36.7 % |

The only M2 pass mark in `README.md` is the one for option В2-б (a key without the stem vowel: r@5 +5 pp over
Snowball alone, false recall ≤ +1 pp). The first forms are another mechanism (whole words, not a prefix key); held to
the same rule against 0.36.0 they gain 2.0 pp among five, not 5, and false recall rises 1.0 pp, at its limit. They
are kept because they fix the cases the issue names (`hambaarstiga` / `hambaarst` with English facts and Estonian
keywords, `koolis` / `kool`) and every old language is unchanged.

## M3, search

`tools/african_probe.py` span, noisy and gate on FLORES devtest, the Latin languages:

| | threshold | result |
|---|---|---|
| span r@5, en and every old Latin language | not lower than −0.5 pp | 0.0 pp, every language |
| gate hit | not lower than −0.5 pp | 0.0 pp, every language |
| gate false recall | not higher than +0.5 pp | 0.0 pp, every language |

| Estonian | 0.36.0 | branch |
|---|---|---|
| span r@1 / r@5 | 97.4 % / 99.3 % | 98.3 % / 99.2 % |
| noisy r@1 / r@5 | 97.7 % / 99.4 % | 98.4 % / 99.2 % |
| gate hit | 99.0 % | 99.0 % |
| gate false recall | 35.3 % | **39.3 %** |

The cost: a question about a fact the store does not hold recalls one in 12 more of 300 Estonian questions, by a first
form the question and an unrelated fact share. There is no threshold for Estonian's own numbers; it is reported, and
`_ET_FIRST = 0` in `text.py` turns the first forms off. Finnish: gate false recall 39.7 % (41.7 %), the rest as in
`finnish.md`.

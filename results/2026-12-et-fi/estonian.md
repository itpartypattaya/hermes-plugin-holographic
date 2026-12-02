# Estonian: measured results (2026-12-03)

Baseline: `088cabe` (0.35.0). Branch: the commit that adds this file. Thresholds: `README.md` here, committed before any
run. Data and tools as described there (`tools/et_fi_probe.py`, `tools/african_probe.py`); Finnish is not in this
commit, so `fin_Latn` is still read as Estonian in part (255 of 1012 sentences) until the Finnish part lands.

Every run here has snowballstemmer 3.1.1 (`uv run --with snowballstemmer==3.1.1` over Hermes' venv, which has none).
The first version of this file had M2 and the search from runs without it; M1, M4 and negation came out the same with
stems, M2 did not (corrected below). `tools/african_probe.py` now stops when the package is missing.

## M1, telling the language (FLORES-200 devtest)

| | threshold | result |
|---|---|---|
| full sentences, every old language | ≤ 3 of 1012 changed | max 1 (Yoruba); all others 0 |
| four-word spans, every old language | ≤ 1 % | max 0.2 % |
| short phrases of the old languages gaining `et` | ≤ 2 % | 0 of 96 |

Estonian: told alone in 68.5 % of sentences, among tied languages in 80.6 % (baseline 0); four-word spans 25.8 % /
42.7 %.

Iterations (each re-measured): `ka` voted Estonian in Somali and Hausa (Somali 23 of 1012, then 11) and does not
vote now; `ise` (Yoruba) and `ole` (Finnish `ei ole`) count only as shared words; shared words need two different
ones; `oli` (an English name, Finnish "was") neither votes nor is a language-blind function word.

## M4, names dropped as function words

| | baseline | branch |
|---|---|---|
| et | 1.25 % | 0.62 % |
| en | 1.37 % | 1.37 % |

The first run read +1.6 pp for Estonian: the measure counted a capitalised word after `.` inside a FLORES line
(`See`, `Kui`) as a name. Fixed in the tool (a word after `. ! ? :` is no name), not in the plugin.

## M2, case forms (UD Estonian-EWT, four-word queries)

| | baseline | branch | branch without Estonian function words |
|---|---|---|---|
| oblique → nominative r@1 (n=103) | 86.4 % | 78.6 % | 83.5 % |
| oblique → nominative r@5 | 96.1 % | 94.2 % | 97.1 % |
| false recall (n=319) | 43.0 % | 36.1 % | 44.5 % |

The key without the stem's last vowel (option В2-б) missed its threshold (+1.0 pp r@5 where 5 were asked, +2.2 pp
false where 1 was allowed) and was dropped (those runs had stems). A stem of at least three letters instead of four
changes nothing that counts (r@1 79.6 %, r@5 94.2 %, false 36.4 %).

r@1, query by query: 9 of 103 lost first place, 1 gained it. Five are queries of three function words copied from
the fact and one noun (`ka vastase vaid ühe`): with the Estonian function words left out they keep first place. Four
lose it with the function words left out too (`teaduses on dogma ,`, `siis asjadest käib ?`, `ikka ajaloos vist ja`,
`et trahvi ei ole`: second place there, on the branch second, third and out of the five), most likely the stems: 0.35.0 stemmed Estonian, text of no language,
in six languages, and the branch in Estonian only.

## Negation (addendum)

- 13 Estonian statement / negation pairs: 0 merge without a negation loss (2 did before the two texts of a merge were
  told together: `Auto pole garaažis` alone is too short to be told Estonian).
- French: 0 sentences of 1012 change polarity.
- Sentences no longer read as negated (French `ne` now counts in French text only): Italian 8, Turkish 8, Hausa 177
  of 1012 — Italian "of it", Turkish "what" (`ne kadar`), Hausa copula. Hausa `ba … ba` was never a negation here and
  still is not.

## M3, search

Running at the time of this commit; added in a later commit.

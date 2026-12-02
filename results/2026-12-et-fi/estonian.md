# Estonian: measured results (2026-12-03)

Baseline: `088cabe` (0.35.0). Branch: the commit that adds this file. Thresholds: `README.md` here, committed before any
run. Data and tools as described there (`tools/et_fi_probe.py`, `tools/african_probe.py`). The sections below were
measured before Finnish; "With Finnish" at the end has Estonian's numbers on the release commit (`4a20de4`), where
`fin_Latn` is no longer read as Estonian (14 of 1012 sentences, was 255).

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

| | baseline | branch before the fix | branch | branch, query words reversed |
|---|---|---|---|---|
| oblique → nominative r@1 (n=103) | 86.4 % | 78.6 % | 83.5 % | 83.5 % |
| oblique → nominative r@5 | 96.1 % | 94.2 % | 95.1 % | 95.1 % |
| other forms r@1 (n=285) | 90.5 % | 90.5 % | 91.6 % | |
| false recall (n=319) | 43.0 % | 36.1 % | 36.4 % | 37.9 % (36.1 → 37.9 before the fix too) |

"Before the fix" is `59b7b88`. With the Estonian function words left out it read 83.5 % / 97.1 % / 44.5 %: five of
its nine lost first places were queries of three function words copied from the fact and one noun (`ka vastase vaid
ühe`). A stem of at least three letters instead of four changes nothing that counts (79.6 % / 94.2 % / 36.4 %).

The fix (`text.py`, `_ET_NE` and `_ET_ROOTS`, found by a Fable 5.2 agent asked for one):
- A. Snowball writes `-ne` as `-se` (`ristimine`, `ristimisega`: `ristimise`), so no beginning of the stem found the
  first form in the index. A stem in `-se` also searches for the form in `-ne` as a word. +4 queries, and the whole
  +0.3 pp of false recall (1 of 319: `Erilisi teadmistes vaja ei` finds a fact with `eriline`, the same word).
- B. The stem without its last vowel (`trahvi` / `trahv`, `teaduse` / `teadus`) is a same-root key in text told
  Estonian: it counts at 0.6 and never recalls a fact alone. +1 oblique query, +3 other.

B is the idea of option В2-б (the key without the stem vowel), which missed its threshold as a full key (+1.0 pp r@5
where 5 were asked, +2.2 pp false where 1 was allowed; those runs had stems) and was dropped. As a same-root key it
cannot recall a fact by itself, which is what the false-recall limit guarded: false recall did not move with B. Its
gain is small and was not asked for by a threshold before the run; the maintainer chose to keep it (2026-12-03).

The query words reversed (`tools/et_fi_probe.py` with the window reversed after the noun is replaced) check that the
gain is no artefact of a query copied in order from the fact: the same 83.5 % / 95.1 %. A rival fix, a boost for a
fact holding the query's words in order, read 86.4 % in order and 78.6 % reversed, and was not taken.

r@1 against the baseline, query by query: 7 lost first place, 4 gained it (`ju ristimise oma sõnumis`, `Kui ristimise
on ühekordne`, `Kiire guugeldamisega ei andnud`, `kivistunud maailmavaadet " .`). Lost: stems that change inside
(`see eluvee meil usus`: `vesi` / `vee`; `siis asjadest käib ?`; `ikka ajaloos vist ja`), a noun alone among function
words (`tema tööle kõik ära`, `et trahvi ei ole`), and queries not told Estonian (`teaduses on dogma ,` reads as
en/fr/pl, `See bashoks oli lihtsalt` as no language). Finnish, still read as Estonian in part: 2 of 621 queries move.

Tests: 7 new cases in `tests/test_estonian.py`, written on sentences of their own, not the probe's; all 7 fail with
`_ET_NE = 0` and `_ET_ROOTS = 0`. M1 with the fix: 0 sentences and 0 spans changed in every language, M4 unchanged.

## Negation (addendum)

- 13 Estonian statement / negation pairs: 0 merge without a negation loss (2 did before the two texts of a merge were
  told together: `Auto pole garaažis` alone is too short to be told Estonian).
- French: 0 sentences of 1012 change polarity.
- Sentences no longer read as negated (French `ne` now counts in French text only): Italian 8, Turkish 8, Hausa 177
  of 1012 — Italian "of it", Turkish "what" (`ne kadar`), Hausa copula. Hausa `ba … ba` was never a negation here and
  still is not.

## M3, search (FLORES-200 devtest, `tools/african_probe.py`)

Measured with stems by the Finnish session on `088cabe`, `2c6391d` (this branch before the M2 fix) and its own
branch. Every old Latin language (en es fr pt id de it tr pl nl sw ha yo so zu af): span r@5, noisy r@5, gate hit and
gate false the same on all three to 0.0 pp (threshold: −0.5 / +0.5). The M2 fix changes Estonian keys only (M1: 0
changes), so the old languages' numbers stand. Estonian (no baseline: 0.35.0 had no Estonian):

| | `2c6391d` | `bc48a86` (with the M2 fix, merged with 0.35.3) |
|---|---|---|
| span r@1 / r@5 | 97.4 % / 99.3 % | 97.4 % / 99.3 % |
| noisy r@1 / r@5 | 97.6 % / 99.4 % | 97.7 % / 99.4 % |
| gate hit / false | 99.0 % / 33.3 % | 99.0 % / 35.3 % |

Between the two came the M2 fix and main's 0.35.2–0.35.3 (Russian stems, names); the +2.0 pp gate false recall (6
of 300) is most likely the fix, the only change to Estonian keys (not measured apart). No threshold covered
Estonian's own gate, which had no baseline.

## With Finnish (release commit `4a20de4`)

Finnish shares some words with Estonian, so Estonian was measured again on the commit that has both. M1 against
`088cabe`, M2 and M3 as above.

| | before Finnish | with Finnish |
|---|---|---|
| Estonian told alone / among tied languages (sentences) | 68.5 % / 80.6 % | 68.2 % / 80.3 % |
| Estonian, four-word spans | 25.8 % / 42.7 % | 25.7 % / 42.5 % |
| old languages, max sentences changed (threshold ≤ 3) | 1 (Yoruba) | 1 (Yoruba) |
| old languages, max spans changed (threshold ≤ 1 %) | 0.2 % | 0.3 % (Turkish) |
| short phrases of the old languages gaining `et` | 0 of 96 | 0 of 96 |
| M4, Estonian names dropped | 0.62 % | 0.62 % |
| M2 oblique → nominative r@1 / r@5 | 83.5 % / 95.1 % | 83.5 % / 95.1 % |
| M2 false recall | 36.4 % | 35.7 % |
| M3 span r@1 / r@5, noisy r@1 / r@5 | 97.4 / 99.3, 97.7 / 99.4 | the same |
| M3 gate hit / false | 99.0 % / 35.3 % | the same |

M3 with Finnish is the Finnish session's run (`et fi`, the same `text.py` byte for byte as `4a20de4`).

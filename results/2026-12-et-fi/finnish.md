# Finnish: measured results (2026-12-03)

Baselines: `088cabe` (0.35.0, the thresholds' baseline) and `bc48a86` (Estonian and negation by language, merged
with 0.35.3, without Finnish). Finnish was first measured on `2c6391d` (the Estonian part before its `-ne` key and
stem-without-vowel roots) and re-measured on `bc48a86`: M1, M4 and Finnish M3 gave the same numbers, M2 is
`bc48a86`'s. Branch: the commit that adds this file. Thresholds: `README.md` here, committed before any run; Finnish has
the same as Estonian. Tools: `tools/et_fi_probe.py` (M1, M4, M2) and `tools/african_probe.py` (M3), run through `uv run
--with snowballstemmer==3.1.1` (the stemmer checked to load). M3 was run for the Latin languages only (FLORES limited
to `*_Latn`), the ones its threshold names.

## M1, telling the language (FLORES-200 devtest), against 088cabe

| | threshold | result |
|---|---|---|
| full sentences, every old language | ≤ 3 of 1012 changed | max 1 (Yoruba, by Estonian); none by Finnish |
| four-word spans, every old language | ≤ 1 % | max 0.3 % (Turkish) |
| short phrases of the old languages gaining `et` or `fi` | ≤ 2 % | 0 of 96 |

Finnish: told alone in 94.4 % of sentences, among tied languages in 94.9 % (baseline 0; 255 read as Estonian on
`bc48a86`, 14 now); four-word spans 68.1 % / 68.8 %; short Finnish phrases 15 of 22 (not: `tuletko huomenna`, `me
menemme kotiin`, `asun Tampereella`, `pidän kahvista`, `en juo kahvia`, `koiran nimi on Musti`, `kiitos paljon`; those
with no function word stay undetermined and get Finnish stems among the others). Estonian: alone 68.2 %, among tied
80.3 % (68.5 % / 80.6 % on `bc48a86`); 34 Estonian sentences get Finnish among their languages; of the ones told Estonian alone on `bc48a86`, 1 is Finnish
alone now and 2 tie Estonian with Finnish.

Iterations (each re-measured on FLORES; the sentences that failed are tests now):
- `y` beside `ö` as Finnish's own evidence read 25 Turkish sentences as Finnish (`söyledi`, `yönlendirdi`): Turkish
  has `y` and `ö` but no `ä`, so only `y` with `ä` counts.
- Two different shared words "where English has fewer" (Estonian's rule) put Finnish into ties of Afrikaans and
  French spans (`se westelike en noordelike`, `en Afrique et`; Afrikaans 0.99 %): Finnish needs more shared words
  than any other language has votes.
- Estonian text: `ei ole`, `ja`, `on` and words with `ä` (`päev`, `näitab`) voted Finnish over Estonian (68 Estonian
  sentences): with `õ` or `ü` the shared words do not count for Finnish, a word with `ä` counts only where Estonian
  has no vote, and Estonian took `ole` among its shared words.

## M4, names dropped as function words

| | 088cabe | bc48a86 | branch |
|---|---|---|---|
| fi | 1.19 % | 1.07 % | 0.00 % |
| en | 1.37 % | 1.37 % | 1.37 % |
| et | 1.25 % | 0.62 % | 0.62 % |

Finnish stems shorter than four letters: 9.1 % of tokens (8.9 % on `088cabe`, read in other languages).

## M2, case forms (UD Finnish-TDT, four-word queries)

| | 088cabe | bc48a86 | branch | branch on 2c6391d, function words kept | the same, stems ≥ 4 letters |
|---|---|---|---|---|---|
| oblique → nominative r@1 (n=168) | 91.7 % | 91.7 % | 88.7 % | 92.3 % | 86.3 % |
| oblique → nominative r@5 | 96.4 % | 97.0 % | 95.2 % | 97.0 % | 94.6 % |
| false recall (n=741) | 23.2 % | 21.5 % | 24.0 % | 29.1 % | 23.9 % |

As for Estonian, the r@1 loss is the function words copied from the fact into the query: kept, they give first place
back with 5 pp more false recall. A stem of at least four letters (Estonian's `_ET_MIN_STEM`) lost 2.4 pp first place
and gained nothing: Finnish keeps Snowball's stems. The strong-grade key (the Finnish counterpart of В2-б, consonant
gradation) was not tried.

## Negation (addendum)

- 10 Finnish statement / negation pairs: 9 keep the negation; `Juon kahvia` / `En juo kahvia` merges without one (no
  `ä` or `ö`, no function word of Finnish's own, none of the endings `-ssa`, `-sta`, `-vat`: the two texts are told
  Spanish, French, Turkish, Dutch by `en`). The threshold says 0; this one pair is left to the maintainer.
- `Ne asuvat Oulussa` / `Lapset asuvat Oulussa`: no negation (it was one while French `ne` counted everywhere).
- French `ne … pas`: as on `bc48a86`.

## M3, search

`tools/african_probe.py` span, noisy (r@5) and gate on FLORES devtest, the Latin languages, on all three trees:

| | threshold | result |
|---|---|---|
| span r@5, en and every old Latin language | not lower than −0.5 pp | 0.0 pp, every language |
| gate hit | not lower than −0.5 pp | 0.0 pp, every language |
| gate false recall | not higher than +0.5 pp | 0.0 pp, every language |

The old Latin languages give the same numbers on `088cabe`, `2c6391d` and the Finnish part on it. Finnish (`bc48a86` →
branch, the same as on `2c6391d`;
`088cabe`'s probe has no Finnish): span r@1 99.4 % → 98.9 %, r@5 100 % → 99.9 %; noisy r@1 99.5 % → 98.9 %, r@5 100 %
→ 99.9 %; gate hit 100 % → 99.7 %, **gate false recall 88.0 % → 41.7 %**: a question about a fact the store does not
hold no longer recalls one by the Finnish function words it shares with it. Estonian is unchanged by Finnish (span r@5
99.3 %, gate hit 99.0 %, false 35.3 % on `bc48a86` and the branch).

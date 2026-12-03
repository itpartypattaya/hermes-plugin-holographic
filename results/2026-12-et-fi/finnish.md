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

## The limits of 0.36.0, worked on (2026-12-03, after the release commit)

Base: `12ff597` (the same `text.py` as `4a20de4`). Tree: the working tree of branch `fix/fi-limits`. The same tools,
data and thresholds; every run went through `uv run --with snowballstemmer==3.1.1`. Baseline dumps: M1 of `088cabe`
and of `4a20de4`, M2 and M3 of `4a20de4`.

### What changed

1. **The negation pair.** In a merge, `en` / `et` is a negation where the other text has the verb after it with the
   ending of that person (`juo` / `juon`, `juo` / `juot`) and the pair without the word is told no language.
2. **Telling the language.** (a) 236 words that tell Finnish and stay words (`huomenna`, `paljon`, `sitten`): UD
   Finnish-TDT train and dev, seen ten times or more, mostly ADV / ADP / CCONJ / SCONJ / PRON / DET / AUX / NUM / INTJ,
   five letters or more, no ä or ö, no function word of any language, no word (folded) of FLORES-200 dev or devtest in
   the seventeen other Latin languages nor of UD Estonian-EWT; 22 names and nouns taken out by hand. (b) "Two
   different shared words where no other language has as many" compared the count with Finnish's own count of the same
   words, so it never fired; it now compares with the other languages, their words that do not vote included (`sen`
   is Turkish). (c) Beside a Turkish vote a word with ö and no ä counts only in a shape Turkish does not write (a
   consonant and `yö`, a final `ö`, `öö`). (d) A word with ä or ö and one of `b c f q w x z` is no weak evidence.
3. **Stems.** `-psi` / `-tsi` are not the suffix `-si`; `-sten` also gives the stem without `t`; a word Snowball takes
   a clitic `-kin`, `-kaan`, `-han` off also has the stem of its reading as a case form.

### M1, telling the language (against `088cabe` for the thresholds, against `4a20de4` for what moved)

| | threshold | `4a20de4` | tree |
|---|---|---|---|
| full sentences, every old language (against `088cabe`) | ≤ 3 of 1012 | max 1 (Yoruba) | max 1 (Yoruba); 0 moved since `4a20de4` |
| four-word spans, every old language | ≤ 1 % | max 0.3 % (Turkish) | max 0.3 % (Turkish); 0 moved since `4a20de4` |
| short phrases of the old languages gaining `et` or `fi` | ≤ 2 % | 0 of 96 | 0 of 96 |
| Finnish told alone / among tied languages, sentences | | 94.4 % / 94.9 % | 97.2 % / 97.6 % |
| Finnish, four-word spans | | 68.1 % / 68.8 % | 76.0 % / 76.6 % |
| Finnish sentences read as Estonian | | 14 | 5 |
| short Finnish phrases | | 15 of 22 | 17 of 22 |
| Estonian told alone / among tied languages | | 68.2 % / 80.3 % | 68.2 % / 80.3 % |
| Estonian sentences with Finnish among their languages | | 34 | 32 |
| M4, names dropped as function words: fi / en / et | not higher than +0.5 pp | 0.00 / 1.37 / 0.62 % | the same |

Every FLORES devtest sentence and four-word span of the nineteen other Latin and Cyrillic languages is analysed the
same on both trees (languages, function words, keys, roots and stem of every word compared: 0 of about 2,020 texts
differ in each language; Estonian 2 of 1,995, the two sentences no longer read as Finnish). Their M3 therefore stands
as measured on `4a20de4` and was not run again.

The word list cannot show harm on the data it was filtered with, so it was also built from FLORES dev alone (without
devtest and without UD Estonian: 263 words, `kaksi`, `kuusi`, `voida` among them) and measured on devtest: 0 sentences
and 0 spans of an old language or of Estonian moved.

Still not told Finnish (5 of 22): `me menemme kotiin`, `en juo kahvia`, `koiran nimi on Musti` (each has one word
Finnish shares with other languages and nothing else: they are told those languages and get no Finnish stems), `asun
Tampereella`, `pidän kahvista` (no language told: Finnish stems among the others'). Nothing in them tells Finnish
short of a dictionary of its words: the endings that would (`-lla`, `-mme`, `-iin`) are as common elsewhere (FLORES,
words of five letters or more: `-lla` 3.5 % of Finnish and 2.7 % of Italian words, `-mme` 0.3 % and 0.7 % of French
ones, `-iin` 1.9 % and 0.8 % of Somali ones).

Tried and dropped: a word with ä or ö and a word in `-ssa`, `-sta`, `-vat` telling Finnish with no shared word and no
vote of another language (`Pidän kahvista`): +0.2 pp of sentences, +1.4 pp of spans, and an Estonian sentence and span
read as Finnish (`tööks 2017. aasta septembril`: `aasta`, year).

Turkish (in no threshold set; six questions are tests now): `Ne söyledi?`, `Sen ne söyledin?`, `Ne önerirsin?`, `En
önemli konu ne?`, `Ne göndereyim?`, `Köpek ne yedi?` were read as Finnish on `4a20de4` and are Turkish among the
languages of `ne` again. German `Ja, schöne Mädchen` the same. Still read as Finnish: `Malmö en Göteborg` (a final
`ö`), German `ja` beside a word with ä or ö that has none of `b c f q w x z` (`Ja, später`).

### Negation

- The ten pairs of the addendum: 0 merge without a negation loss (1 on `4a20de4`). Also `Juot kahvia` / `Et juo
  kahvia`, `Asun Tampereella` / `En asu Tampereella`, `Luen kirjaa` / `En koskaan lue kirjaa`.
- `Ne asuvat Oulussa` / `Lapset asuvat Oulussa`: no negation. French `ne … pas`: every French sentence is analysed as
  on `4a20de4` (above), so no polarity changes.
- The rule in the old languages: every FLORES devtest sentence and span with the word `en` or `et`, merged with
  itself without that word, both ways (Spanish 654 texts, French 819, Dutch 650, Afrikaans 671, Turkish 92), and each
  sentence merged with the next one of its language (1,011 pairs in each of sixteen languages): 0 answers changed.
- Not covered: one text read alone (`FactRetriever._claim` reads `En juo kahvia` by itself: not told Finnish, so no
  negation there); the past tense (`Join kahvia` / `En juonut kahvia`). Where nothing else tells the language, a
  pair of another one is taken for a negation (Dutch `Fruit en groente kopen` / `Groenten kopen`, Spanish `En casa
  come pizza` / `Comen pizza`): a refusal to merge.

### M2, case forms (UD Finnish-TDT, four-word queries)

| | `4a20de4` | tree | with a same-root key: the stem without its last vowel | ... and its other grade (`t`/`d`, `p`/`v`, `nk`/`ng`) |
|---|---|---|---|---|
| oblique → nominative r@1 (n=168) | 88.7 % | 88.7 % | 90.5 % | 90.5 % |
| oblique → nominative r@5 | 95.2 % | 95.2 % | 95.2 % | 95.2 % |
| all forms r@1 / r@5 (n=621) | 91.8 % / 96.5 % | 91.6 % / 96.5 % | 92.4 % / 96.6 % | 92.6 % / 96.8 % |
| false recall (n=741) | 24.0 % | 25.0 % | 25.9 % | 26.2 % |

(The two key columns were measured before the stem corrections, on a tree whose false recall was 24.7 %.)

- **Consonant gradation, the strong-grade key.** The committed rule (addendum, the same as В2-б): kept only if
  oblique → nominative r@5 gains ≥ 5 pp and false recall rises ≤ 1 pp. Built as the softer variant Estonian has, a
  same-root key at 0.6 that never recalls a fact alone, in text told Finnish: the stem without its last vowel, and
  that with its last consonant in the other grade (`katu` / `kadu`: `kat`, `kad`; `kaupunk` / `kaupung`). r@5: +0.0
  pp. False recall: +1.2 pp for the vowel alone, +1.5 pp with the grades. It misses both halves of the rule, and,
  unlike Estonian's key, it moves false recall, so that precedent does not cover it either: **dropped**, no code
  left. The rule could not be met on this measure at all: r@5 stands at 95.2 %, and of the 8 questions that miss one
  is a grade (`kodissani` / `koti`); the others are stems that change otherwise (`asia` / `asioista`, `kuva` /
  `kuviin`, `kasvi` / `kasveja`, `syy` / `syistä`, `syyksi`, `kysymys` / `kysymyksistä`, `kärry` / `kärryjen`). r@1
  gained 1.8 pp (3 questions of 168). Gradation stays not covered: a question that names only the noun in another
  grade (`Missä äidin koti on?` of `Äiti asuu Turussa`) does not find the fact.
- **The tree against `4a20de4`**: the same first places but one (`mitä materiaaleista se oli`, 1 → 2), and 7 more of
  741 questions about a sentence the store does not hold recall one (10 new, 3 gone). At least 9 of the 10 share a
  word with the fact they recall, in a form the base did not join: `miestenkin` / `miesten`, `lähtö` / `lähtösi`,
  `opiskelunsa` / `opiskelujen`, `opiskelijoilla` / `opiskelijoissa`, `lapsistani` / `Lapsi`, `lukuunsa` / `lukuun`,
  `musiikin` / `musiikki`, `kirjassaan` / `kirjat`, `eilen`. Text now told Finnish gets Finnish stems, and the
  corrected stems meet; the measure counts it false because the sentence asked about is another one.
- A stem of at least three letters for Finnish (`ennen` is `en` for Snowball) changed no rank and added one false
  recall: not taken.

### Snowball's stems (UD Finnish-TDT, word types that have another form of their lemma in the corpus)

| reading | types (tokens of 123,441) | share a stem with another form: before → after |
|---|---|---|
| `-sten` | 297 (819) | 11 → 246 |
| a clitic `-kin` / `-kaan` / `-kään` / `-han` / `-hän` taken off | 537 (872) | 475 → 511 |
| consonant + `-si`, every such word restemmed | 76 (241) | 34 → 49, 8 verbs lost (`käänsi`, `myönsi`): hence only `-psi` and `-tsi` |

Of the tokens Snowball takes such a clitic off (function words apart) UD marks a clitic in 790 of 1,782: 25 % where
three letters are left (`pankin`, `vanhan`, `matkaan`), 49 % with four, 37 % with five, 73 % with six or more.
Dropping Snowball's stem where three letters are left would part `Matti` from `matkaan` (`mat`) and lose as many true
clitics (`hintakaan`, `yksikin`): both stems are kept, so `Matti` still meets `matkaan`. `-sten` only for a stem of
five letters or more: `lasten` without its `t` is `las`, the stem of `lasi` (glass). Not covered: `lasten` and `lasta`
(`last`, `las`) against `lapsi`, `lapsen` (`laps`), and every other stem that changes inside (`vesi` / `veden`,
`käsi` / `käden`, `mies` / `miehen`): a table of forms, as German and Spanish have, would be the fix.

### M3, search (FLORES-200 devtest, Estonian and Finnish; the old languages: see M1)

| | `4a20de4` | tree |
|---|---|---|
| Finnish span r@1 / r@5 | 98.9 % / 99.9 % | 98.9 % / 99.9 % |
| Finnish noisy r@1 / r@5 | 98.9 % / 99.9 % | 98.9 % / 99.9 % |
| Finnish gate hit / false | 99.7 % / 41.7 % | 99.7 % / 39.7 % |
| Estonian span r@1 / r@5 | 97.4 % / 99.3 % | the same |
| Estonian noisy r@1 / r@5 | 97.7 % / 99.4 % | the same |
| Estonian gate hit / false | 99.0 % / 35.3 % | the same |

### Names

A Latin-script name is matched as written (`text.name_keys`, `name_forms`, `name_lemmas`: `Jean` is not `jeans`), so
`Matin`, `Matilla` do not mention the entity `Matti`, nor `Helsingissä` `Helsinki`. Russian, Ukrainian and Belarusian
names are read back to their first form by their case ending (`name_lemmas`), Turkish ones stand before an apostrophe
(`Ayşe'nin`); Polish and Estonian names have the same gap as Finnish. A Finnish rule would read a capitalised word of
text told Finnish back through its case ending (`-n`, `-a`/`-ä`, `-lla`, `-lle`, `-lta`, `-ssa`, `-sta`, `-an` …,
`-ksi`, `-na`) and its grade (`Matin`: `Mati`, `Matti`; `Helsingissä`: `Helsingi`, `Helsinki`), and it would have to
reach the four places that decide by script alone today (`name_keys` with `memory_map._name_spans`,
`MemoryStore.mentioned_entity_ids`, `FactRetriever.names_fit` and `by_name`), each of which would need the language
of the text. Not built: a feature of its own, with the risk 0.35.3 has just fixed for Russian (a word that is no form
of a name linked to the person).

### Estonian roots in a tie of Finnish and Estonian

`root_lang` is `et` whenever Estonian is among the languages, in a tie with Finnish too. Finnish is tied with any
language in 4 of 1,012 FLORES sentences and 6 of 970 spans, with Estonian in 1 of 741 UD questions (`Viimeaikaisten
kokemusta perusteella olen`, which recalls by the Finnish word itself). No harm measured; not changed.

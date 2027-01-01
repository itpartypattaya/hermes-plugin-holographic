# Keywords in Russian: is there harm? (plan П12 v2, 2026-12-02)

Written and committed **before any run**, together with the gate that applies it (`tools/mcnemar_gate.py --pair
keywords`, thresholds `KW_HARM_*`). The thresholds were approved by the maintainer on 2026-12-02. Results go into a
separate, later commit; `git log` shows the order.

## The question

The target effect of keywords is measured (README, "Synonyms and other roots"). The side effect in Russian is not: do
keywords push a needed fact out of the top five, pull foreign facts in, or wake the memory on small talk? Mercurius
(a PHP port of this plugin's ideas) measured −0.7 pp recall@5 and +0.02 foreign facts per question on its own
synthetic Russian sets. Issue #95 measured something else: keywords in a fact's vector, not in word search.

## Pool and arms

- Pool — the Russian rows only: household `--split test` lang ru (25 questions with a target, 5 without an answer,
  15 small talk), contrast_ru (30 / 45 small talk), multi lang ru (20 / 5 small talk). 75 questions with a target,
  70 noise rows. Rows of other languages run beside (the probe writes every language of a set) and are printed, not
  counted. The household dev split is out: search was tuned on it.
- Arm `none`: no `--keywords`. Arm `all`: `--keywords tools/issue95_keywords/<set>.json --kw-coverage all` — the
  keywords frozen on 2026-11-16, written blind by Claude Sonnet from the field's schema description (see
  `tools/issue95_keywords/README.md`). Both arms on one commit, clean tree.
- Part 1, the decision: word search only, `--emb off --modes off` — the plugin's default for users without
  embeddings and the keywords' own contribution. Deterministic: one run per arm.
- Part 2, only if part 1 finds harm: the same pool and pair with the pilot's settings (its embedding model with a shared
  `--emb-cache`, its rerank mode if its endpoint is reachable from the run). A word-only run overstates harm for the pilot:
  her reranker sees the fact text only, and search by meaning already covers paraphrases.
- Part 3, the pilot's real memory (25 control questions, a copy of its store on the server with and without keywords):
  reported beside, not part of the decision. It shows how many of her 20 questions with an expected fact hold on
  keywords, silence on the 5 others, and the average `extras` (any fact not in `expect` — not labelled as wrong).
  Numbers and question ids only.

## Rule

Harm is **found** when any of these is reached on the pool:

| Measure | Threshold |
|---|---|
| lost top-five targets (c), whatever was rescued; or exact McNemar p < 0.05 with c > b | c ≥ 3 |
| noise rows (small talk or a no-answer question with output), added − removed | ≥ 2 |
| confused questions (a curated confuser or partner in the top five), added − removed | ≥ 2 |
| foreign facts in the top five per question with a target, average rise | ≥ +0.25 |

Lost targets are not netted against rescued ones: the household nooverlap slice was written for keywords and would
otherwise buy losses on ordinary questions.

**Sensitivity**, stated in the result verbatim: the measurement sees a loss from 3 of 75 questions (≈ 4 pp), noise
from 2 of 70 rows (≈ 3 pp), foreign facts from +0.25 per question. An effect the size of Mercurius' (−0.7 pp, +0.02)
is below it: this measurement neither confirms nor refutes it. Without harm the result reads "harm not found at this
sensitivity", never "keywords do no harm".

## What follows

- No harm in part 1 → keywords stay as they are; part 2 is not run; part 3 is a note on their use.
- Harm in part 1 → part 2. Harm there too → options for the maintainer: (a) a match on a keyword alone weighs less and
  does not recall a fact by itself; (b) keywords with translations only, no synonyms; (c) `keywords.enabled: false`
  for the pilot. Harm in word search only → (a) as a plugin change for users without embeddings; the pilot unchanged.

## Limits

- The synthetic sets are the ones search was tuned on.
- The frozen keywords follow the schema's description; the pilot's are written by the nightly dreaming job with its own
  prompt. The result is about "keywords as the schema asks for them", not exactly about the pilot's.
- 75 questions: harm below the thresholds is not seen.

## Result (2026-12-02)

All twelve runs at `3a7cdfc` (the gate commit), clean tree. Part 1 on a PC with the local Hermes core v0.22.5; part 2
on the pilot's server, Hermes v0.23.4, the branch cloned from a `git bundle`.

| Part | Targets in the top five, none → all | b / c, p | Noise rows, added − removed | Confused | Foreign facts per question | Verdict |
|---|---|---|---|---|---|---|
| 1, words only (`gate_keywords_lexical.txt`) | 60/75 → 62/75 | 3 / 1, 0.625 | 5 − 3 = **+2** | +1 | +0.133 | **harm found** (noise) |
| 2, the pilot's settings (`gate_keywords_pilot.txt`) | 62/75 → 65/75 | 3 / 0, 0.250 | 4 − 2 = **+2** | 0 | 0.000 | **harm found** (noise) |
| 3, the pilot's memory, beside (`part3_pilot_memory.txt`) | 19/20 → 20/20 | lost without: q13 | silence 5/5 in both | — | 0.45 → 0.45 | not part of the rule |

Part 2 settings: embeddings text-embedding-3-small with one shared `--emb-cache` for both arms; rerank jina at
`127.0.0.1:8095`, mode `gate_only` (weight 0, window 0.05, logit) — the pilot's. Every rerank call was answered, skipped as a
single candidate or not needed; none failed.

**Harm found at this sensitivity, on noise only, exactly at the threshold, in both parts.** The same four small-talk
lines wake a fact through a keyword in both parts: "it rains in May" → a vacation fact, "I get to the pool less in
winter" → a flexible-hours fact, "translate a phrase into English" → an IELTS fact, "find music for my mood" → a guitar
fact. Two to three other small-talk lines go quiet with keywords. Part 1 also adds one no-answer household question
("mortgage" → a delivery fact). Nothing else reaches a threshold: no target is lost in part 2, one in part 1
(contrast_ru p12q1), and foreign facts in the top five do not grow under the pilot's settings. One line of noise the other
way would turn the verdict; the rule was fixed before the runs and is applied as written.

Part 3, beside: on the pilot's real memory (40 facts, all with keywords) keywords hold one question of 20 (q13) and change
neither silence on the 5 others nor the foreign facts.

What follows, per the rule above: harm in part 1 and in part 2 → options for the maintainer: (a) a match on a keyword
alone weighs less and does not recall a fact by itself; (b) keywords with translations only, no synonyms; (c)
`keywords.enabled: false` for the pilot. The noise lines above are matches on a single keyword (a topic word such as
"music", "English", "May"), which is what (a) addresses.

Environment pitfall: the local Hermes core's venv has no `snowballstemmer` (the plugin's dependency for word forms);
without it search compares words exactly. Part 1 was first run that way and discarded; the runs above have
`--with snowballstemmer==3.1.1`. The probe's rows do not record whether stems were on, so the gate cannot refuse such a
run.

## After option (a) (2026-12-02)

The maintainer chose option (a). The rule (commit 6639a0a, `retrieval.relevant`): a fact the message meets only in its
keywords needs two words of the message, or the whole of a one-word message, and takes only the places the facts
found through their own text leave free. The same pool, arms and gate, all runs at 81d77f7 (6639a0a plus a fix of the
probe's gate wrapper, which dropped the gate's new argument and emptied every rerank-on run). Files: `after-a/`.

| Part | Targets in the top five, none → all | b / c, p | Noise rows, added − removed | Confused | Foreign facts per question | Verdict |
|---|---|---|---|---|---|---|
| 1, words only | 60/75 → 62/75 | 3 / 1, 0.625 | 0 − 3 = −3 | **+2** | +0.107 | **harm found** (confusion) |
| 2, the pilot's settings | 62/75 → 65/75 | 3 / 0, 0.250 | 0 − 2 = −2 | +1 | −0.013 | harm not found |
| 3, the pilot's memory, beside | 19/20 → 20/20 | lost without: q13 | silence 5/5 in both | — | 0.45 → 0.40 | not part of the rule |

The noise is gone in both parts; the three rescued questions stay. Part 1 now reaches the confusion threshold exactly:
contrast_ru p12q1 (confused before the rule too) and p10q0, "Что Андрей делает по выходным?", whose partner fact (the
Friday meeting) comes by the name Андрей through the entity stream, not through keywords. Before the rule the fifth
place held the vacation fact, recalled through one keyword word; the rule removed it and the partner took the place.
The rule was fixed before the runs and is applied as written: in word search alone harm is found, on confusion, at
the threshold; with the pilot's settings it is not found at this sensitivity.

## Confusion p10q0: why (2026-12-02, plan П12б)

Reproduced at 088cabe (0.35.0) and 3a7cdfc (before the rule), with snowballstemmer 3.1.1, broken into the pieces of the
rerank-off block (`_off_layout`: up to five facts by words, then up to two facts of the entities the message names).

- The entity stream takes the named person's facts by `trust DESC, updated_at DESC, fact_id DESC`, whatever the
  question. In this set every fact has trust 0.5 and `updated_at` grows with the id, so the order is the reverse of the
  insertion order: cat, dentist, dacha, meet, flex, vacation.
- none: words admit only dacha; the two entity places go to cat and dentist. The block holds three facts, no meeting.
- all, before the rule: words admit dacha, flex, cat, vacation, dentist; the entity stream adds the meeting — sixth.
- all, after the rule: the vacation fact meets the question in one keyword only and is no longer admitted by words; the
  entity stream adds the meeting and then the vacation — the meeting is fifth.
- **The block is the same six facts before and after the rule**; the last two swapped places. The rule removed no fact
  from what the model reads; it moved the meeting across the top-five line the gate counts. Stored first (oldest), the
  meeting comes after the vacation and nothing is confused — an illustration of the ordering, not a proof of no harm.

Over contrast_ru, the partner anywhere in the block, none → all: 8 → 11 before the rule and 8 → 11 after (p9q1, p10q0,
p14q0 both times). In the top five: +1 before (p12q1), +2 after (p12q1, p10q0). So the rule added no confusion to the
block; the keywords themselves bring a partner into the block on three questions, and the top-five count saw one of
them before the rule and two after. p12q1 is a different case: with keywords its target (Sergey's dog) drops from
third to sixth among the facts admitted by words and comes back only through the entity stream — the same before and
after the rule.

Not a plugin defect, and nothing was changed: ordering the entity stream by the question's words would give a single
keyword its weight back through another door, and cutting the block to five would change recall for everyone to suit
the measure. The verdict stands as the fixed rule gives it: part 1 harm found (confusion +2), part 2 not found.

Seen on the way: the Russian stemmer cut «Андрей» to `андр` and «Андрея» to `андре` (likewise Сергей, Алексей,
Николай), so «Отпуск Андрея» was not found by the word «Андрей» at all — only the entity stream (two places) brought
it. Not the rule (the none arm was the same). Fixed in 0.35.1 (`tests/test_ru_j_nouns.py`): the vacation fact is back
in the five by its own word, and p10q0 is no longer confused (see CHANGELOG 0.35.1).

## Rows and word stems (plan П12б)

Without snowballstemmer the plugin compares words exactly, and nothing in the rows said so — the first four П12 runs
went that way and were dropped only because the journal noticed. From this change every probe row carries `stems`:
`"snowballstemmer <version>"`, or `"off"` when the plugin loaded no stemmer (the probe also warns). `tools/mcnemar_gate.py`
(every `--pair`) refuses rows with `stems: off` and pairs whose arms differ in it. Rows written before the stamp —
every committed file here, in `results/issue95` and `results/issue121` — are refused by default; `--unstamped-stems`
compares them and the report's head says `stems: not recorded`. The files of this folder were captured with
snowballstemmer 3.1.1 (the П12 journal), so their verdicts are reproduced with the flag; for older folders the journal
of their run decides. A mix of stamped and unstamped rows is refused.

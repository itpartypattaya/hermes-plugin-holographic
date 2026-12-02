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
- Part 2, only if part 1 finds harm: the same pool and pair with Mia's settings (her embedding model with a shared
  `--emb-cache`, her rerank mode if its endpoint is reachable from the run). A word-only run overstates harm for Mia:
  her reranker sees the fact text only, and search by meaning already covers paraphrases.
- Part 3, Mia's real memory (25 control questions, a copy of her store on the server with and without keywords):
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
  for Mia. Harm in word search only → (a) as a plugin change for users without embeddings; Mia unchanged.

## Limits

- The synthetic sets are the ones search was tuned on.
- The frozen keywords follow the schema's description; Mia's are written by the nightly dreaming job with its own
  prompt. The result is about "keywords as the schema asks for them", not exactly about Mia's.
- 75 questions: harm below the thresholds is not seen.

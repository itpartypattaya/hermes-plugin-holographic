# Korean verb forms: a blind set (December 2026)

`set.json`: 40 invented facts and 109 messages. *form*: a question that shares with its fact only a verb or an adjective, in
another form (마시는 / 마셔요); *traps*: a word that looks like a verb of some fact and is another one (사진, 보고서, 타다 "burn" /
"ride"); *chat*: small talk. Written by an agent (Claude Fable) that saw neither the code nor the rules, split by it into
dev and test with no verb in both. The rules were chosen on dev. test was run three times: once when they were
done (19 / 21 / 6 of 30, small talk 4 of 20), and after the review had nouns read as nouns («날씨예요», «서울»), which was
found by other words and not by this set; the table is the last run. The author of the set is a model, not a native speaker's corpus: read the numbers as a comparison, not as a rate in use.

`HERMES_AGENT_REPO=<hermes-agent> python -X utf8 tools/ko_verbs_probe.py results/2026-12-ko-verbs/set.json test`

| | dev without | dev with | test without | test with |
|---|---|---|---|---|
| the fact first | 0 / 20 | 7 / 20 | 3 / 30 | 18 / 30 |
| in the first five | 1 / 20 | 15 / 20 | 5 / 30 | 23 / 30 |
| recalled on its own | 0 / 20 | 2 / 20 | 0 / 30 | 6 / 30 |
| other facts recalled with it | 0 | 3 | 0 | 2 |
| traps that recalled the wrong fact | 0 / 12 | 1 / 12 | 0 / 15 | 0 / 15 |
| small talk that recalled anything | 0 / 12 | 1 / 12 | 2 / 20 | 3 / 20 |

The dev trap is 물었어 ("bit", of a mosquito) against 묻다 ("to ask"): one spelling, two verbs. The small talk is 먹다 ("밥은
먹었어?") and words the facts hold too (시간, 마음, 같이).

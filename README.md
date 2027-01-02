# Holographic Memory Provider

[![Hermes Agent: Plugin](https://img.shields.io/badge/Hermes%20Agent-Plugin-purple)](https://github.com/NousResearch/hermes-agent)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue)](LICENSE)
[![Hermes: v0.21.7+](https://img.shields.io/badge/Hermes-v0.21.7%2B-green)](#install)
[![Tests](https://github.com/itpartypattaya/hermes-plugin-holographic/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/itpartypattaya/hermes-plugin-holographic/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/itpartypattaya/hermes-plugin-holographic)](https://github.com/itpartypattaya/hermes-plugin-holographic/releases/latest)

**English** · [Русский](README.ru.md) · [中文](README.zh.md)

Local memory provider for [Hermes Agent](https://github.com/NousResearch/hermes-agent): a SQLite fact store with
FTS5 search, trust scoring, entity resolution and HRR (holographic reduced representation) retrieval. By default
everything stays on your machine: no API key, no network, no model calls. [Search by
meaning](#search-by-meaning-optional-online) is an optional online add-on, off unless you turn it on.

**Maintained by [itpartypattaya](https://github.com/itpartypattaya)** since October 2026. This is the provider that
shipped inside Hermes core as `plugins/memory/holographic/`; Nous Research
[handed it off](https://github.com/NousResearch/hermes-plugin-holographic/blob/main/HANDOFF.md) when the bundled
copy was scheduled to leave core (announced for October 15, 2026). Same provider name, same config, same database:
users who have `memory.provider: holographic` keep their facts. See [CHANGELOG.md](CHANGELOG.md) for what changed.

## What it does

- **Recalls before a turn** up to five facts the message is about, as data and without repeating them; tells the agent
  when a fact it was shown has changed since ([Tools](#tools)).
- **Keeps the history of a fact**: change, end, correct, revert, merge, what held on a date; `forget` erases every version
  ([History](#history-sources-and-forgetting-080)).
- **Knows who stands behind a fact**: said, confirmed or inferred, with trust that moves with feedback
  ([Origin](#who-stands-behind-a-fact-0150)).
- **Links people and things** under all their names, and finds facts about several of them at once.
- **Matches word forms in thirty languages** ([Languages](#languages)); synonyms come through
  [keywords](#synonyms-and-other-roots-keywords).
- **Refuses secrets and orders to the agent** when storing, recalling and sending, by pattern, best effort.
- **Separate stores** per profile, person, chat or topic (`scope`).
- **Optional, off by default**: [search by meaning](#search-by-meaning-optional-online),
  [rescoring](#rescoring-by-a-cross-encoder-optional-online), [auto-extraction](#config) (`auto_extract`), a
  [memory graph](docs/memory-graph.md), a [journal of task outcomes](docs/experience.md), a
  [fact bridge](#fact-bridge-with-holographic-memory-0490) with your PC, and a [memory map](#memory-map-experimental).

## Task outcomes and memory explanations (0.20.0)

An accurate fact can still be the wrong answer to a task — for example, a fact about another person with the same
name. The optional local experience journal records the actual fact versions returned, the task outcome and a
short correction separately from truth/trust. It does not change ranking or automatically correct a fact.

Add to `plugins.hermes-memory-store` in `config.yaml`, then restart the gateway or start a new CLI session:

```yaml
experience: on
experience_trace: on  # optional: candidate/stage ids as well as the actual emission receipt
```

Both are off by default. When enabled, `fact_experience` provides `recent`, `outcome` and `explain`; a search returns
`memory_attempt`, and prefetch identifies a nonempty emission; a prefetch that recalls nothing writes nothing.
With collection on, one line in the system prompt asks the agent to record an outcome when the person corrects or rejects
an answer that used recalled facts (0.20.3); with it off the prompt is unchanged.
Explain reads that original snapshot without replaying search or calling a model. Task outcomes are agent reports, never authenticated human confirmations; old
`fact_feedback` calls keep their original meaning and are not imported as duplicate evidence.

Records expire after 30 days, with at most 1000 attempts per scoped database and 10 revisions per attempt; the limits
also apply when a writer opens the store with collection turned off. Forgetting
a referenced fact/version also erases the dependent task/correction; merge and end preserve history. Detailed tracing
costs local storage and synchronous writes; no fixed latency or token-saving percentage is promised.
If the journal encounters a busy SQLite writer, it retries briefly with limited SQLite busy waits. After repeated
failure the search still returns, but that attempt has no `memory_attempt` and cannot
receive an outcome. Slow-operation warnings contain stage timings only, not fact or query text. This is best-effort
recording, not a guarantee against long locks, disk failures or process termination. See [the full behavior](docs/experience.md).
Dreaming 3.6.0 can read live summaries without another correction-text cache. See [the full contract and examples](docs/experience.md).

## How it works

![Architecture: before each turn Hermes core sends the message through the relevance gate and search (FTS5, n-grams,
a word scan; a graph hop and a local reranker optional); writes pass a validator that refuses instructions, credentials
and step reports and land in one SQLite transaction with the fact's history; recall and history tools read the same
file; search by meaning and a fact bridge to the owner's PC are optional add-ons](diagram/architecture.svg)

![Recall before a turn: the message's own words become keys; 15 candidates come from FTS5, character n-grams or a word
scan, reordered by meaning if that is on; greetings recall nothing by words or meaning; a relevance gate (word coverage,
one common word not enough, identifiers), a repeat window and the screen decide; a message that is one of your skip
phrases recalls nothing; up to five facts by their words, one by
meaning alone and two of named entities go into the turn as data](diagram/recall.svg)

The graph (`graph_expansion`, off by default) is one bounded hop: a fact that names two entities makes those entities
neighbours, and a search walks a single hop out of the entities its words resolve to, so a fact about a neighbouring
entity is reachable without sharing a word with the query. Hub entities — a namespace, a project every fact mentions —
are never traversed, and inside `search()` a discovery only fills the tail of the result list, never displacing a text
hit (a reranker run afterwards may reorder the pool). Bounds, measurements and repair: [docs/memory-graph.md](docs/memory-graph.md).

**Standing rules belong in the built-in memory.** Recall is by relevance: a fact comes in when the message shares its
words, a named entity or, with search by meaning on, its sense. A rule meant for every turn ("always answer in
Russian", "never delete files without asking", "don't message Alice after 22:00") is easily missed by a message that
needs it but says none of it ("write to her about the meeting"). Put such rules in Hermes' built-in memory
(`MEMORY.md` / `USER.md`): it is in the system prompt on every turn. Holographic keeps the facts that are recalled
when they matter. The core reads the built-in memory once, at the start of a session, so a rule added there holds from
the next session on; it is small (2,200 and 1,375 characters by default, `memory_char_limit` / `user_char_limit`)
and one per profile, so with `scope: user`, `chat` or `thread` a rule written there reaches every person and chat of
the profile.

## Install

While your Hermes still bundles `holographic`, the bundled copy is used and this plugin stays dormant. After core
drops it, `hermes update` installs the catalog plugin named `holographic` for every profile that has it configured.
To install by hand:

```bash
hermes plugins install holographic          # from the plugin catalog
hermes config set memory.provider holographic
```

or `hermes memory setup` and pick `holographic`.

The catalog entry may still pin an older release while a version bump waits for review; to install a given release
exactly, pass its commit: `hermes plugins install holographic --ref <40-character sha of the tag> --force`.

**Installed by an agent, a script or over ssh without a terminal:** add `--yes-deps`. The plugin needs Python packages, and
Hermes asks before it installs them. Where nobody can answer, it refuses with "dependency install skipped (non-interactive)":
a new install stays disabled, and an enabled plugin stays on its old version. The flag is your consent given in advance:

```bash
hermes plugins install holographic --ref <40-character sha of the tag> --force --yes-deps
```

### Memory went off after `hermes update`

Core dropped its bundled copy on 2026-10-11 (Hermes v0.21.7) and installs this plugin in its place. If that
install fails (a dependency resolution error in the plugin workspace, a network error), Hermes reports "Memory
provider 'holographic' is not installed, so external memory is off", and a failed install may leave `memory.provider`
empty and `holographic` listed under `plugins.disabled` in `config.yaml`. Your facts are not touched:
`memory_store.db` stays where it was. To bring memory back:

1. `hermes plugins install holographic` (add `--force` if a copy is already in `~/.hermes/plugins/holographic/`,
   and `--yes-deps` if the command runs without a terminal);
   if it fails on dependencies, update Hermes first — the cause is usually in core's lock, not in this plugin.
2. In `config.yaml`: remove `holographic` from `plugins.disabled`, and set `memory.provider: holographic`.
3. Restart the gateway (or start a new CLI session) and check with `hermes memory status`.

## Config

In `config.yaml` under `plugins.hermes-memory-store`:

| Key | Default | Description |
|-----|---------|-------------|
| `db_path` | `$HERMES_HOME/memory_store.db` | SQLite database path |
| `auto_extract` | `false` | Store user sentences that state a preference or decision (English, Russian, Ukrainian, Chinese, French, Spanish, Korean, German, Indonesian) after each completed turn, and also before context compression and at session end (not in `scope: user`, where a whole transcript cannot be attributed), at trust 0.4; questions, replies to the assistant ("I like that, sounds good") and restatements of a stored fact (the same words in the same order, whatever their form) are skipped. In a store several people write to (not `scope: user`) the fact opens with its author's display name ("Leon: I prefer green tea."), and a sentence nobody can be named for — an observed group message, a transcript without authors, an author without a plain name — is not stored (0.39.1). Orders to the assistant, rules for its behaviour and requests to remember something ("Always answer in German.", "Rule: no card ids in the text.", "Remember that I am off on Mondays.") are not extracted, in any language: a rule for every turn belongs in the built-in memory (see "Standing rules" above) |
| `mirror_memory_writes` | `false` | Also store every built-in memory `add` (MEMORY.md / USER.md) as a fact. A replaced entry changes its fact, a removed one is forgotten if only the entry made it: a fact somebody told the agent or confirmed stays, and so does one a `fact_store` call stored. The text of a fact merged into another is not stored again |
| `default_trust` | `0.5` | Trust score of a new fact |
| `min_trust_threshold` | `0.3` | Facts below this trust are not recalled |
| `temporal_decay_half_life` | `0` | Days; `0` turns recency decay off. Age counts from when the fact's current version was recorded: feedback, keywords and tags do not make a fact younger |
| `hrr_dim` | `1024` | HRR vector dimensions |
| `hrr_weight` | `0.3` | Weight of the HRR term in search ranking |
| `prefetch_min_coverage` | `0.3` | Share of a message's informative words (rarer words weigh more) a fact must match to be recalled before the turn; a fact sharing one word of a longer message is recalled only when no other fact holds that word or it may be a name (capitalized inside the sentence; in a script without capitals, a word of a declared entity's name) |
| `prefetch_clause_coverage` | `off` | **Experimental.** `on`: a message that asks two separate questions (Russian or English) gives each of them a second look at the facts the coverage gate left out, so the answer to the shorter question is not lost. Only for a fact that holds two words of its question and names the person that question is about. Not in the setup wizard; a value it does not recognise reads as off. See [Two questions in one message](#two-questions-in-one-message-experimental) |
| `graph_expansion` | `off` | `on`: search adds facts one co-occurrence edge out of the entities the message names, as discoveries in the tail of the result list. Off by default until it is measured on a real store; not in the setup wizard, and a value it does not recognise reads as off. See [docs/memory-graph.md](docs/memory-graph.md) |
| `prefetch_repeat_turns` | `6` | A fact recalled before a turn is not injected again for this many turns of the session |
| `prefetch_presence_gate` | `false` | **Experimental.** `true`: a fact this session already injected is held back for as long as the model still sees it, even past `prefetch_repeat_turns`, and a compaction does not bring it in again while its line is still in the context. `false`: the repeat window alone. See [docs/presence-gate.md](docs/presence-gate.md) |
| `prefetch_max_tokens` | `0` | Approximate tokens the block recalled before a turn may take, header and every line included (0.21.0). The budget never shortens a line: a fact whose line does not fit is left out whole; the rest keep their order. `prefetch_line_chars` applies with or without a budget; `stats` counts what was left out. `0` = off: up to five facts as before. See [docs/context-budget.md](docs/context-budget.md) |
| `prefetch_line_chars` | `600` | How many characters of a fact its line in that block shows. A longer fact is cut there and ends in "…": the model does not see the rest until it calls `fact_store search`, which returns the whole text, so an answer at the end of a long fact can be lost while a shorter, similar fact shows its own. `0` = never cut. Was a fixed 300 before 0.56.0; set `300` to have that back, for example with a small `prefetch_max_tokens`, where a line that no longer fits is left out whole |
| `prefetch_max_hints` | `0` | Maximum number of wiki pointers (`[WIKI HINT]` page stubs) per recall block. Use `0` to disable the cap. Wiki pointers follow the same ranking rules as other facts. A pointer over the cap frees a slot for the next eligible fact. All five slots fill only when enough eligible facts are available. A capped pointer can return on a later matching turn because the repeat window only tracks facts that were shown. A fact is a pointer when its own text starts the pointer line and that line names a page the plugin links (`entities.is_wiki_pointer`: a URL, a single-segment path and a page whose names are all structural, such as `index/index.md`, are neither linked nor counted; neither is a path in backticks — code is blanked out, as the linker blanks it), so a fact that quotes the marker, or shows it as code, is a claim — and only its **first** line is read: a pointer that opens a fact's second line is linked as a wiki page but is not capped. A fraction, a negative or a boolean is refused as a config problem. The cap runs before `prefetch_max_tokens` |
| `prefetch_skip_phrases` | none | Messages that bring no facts before a turn, for short approvals that match a fact by accident (`go` and a fact about the Go language). A YAML list, `["go", "go all", "ναι"]`, or one comma-separated line. The whole message has to be the phrase; case, spacing, commas and a closing `.`, `!` or `…` do not matter, so `go?` and `go compiler` still recall. Put `"yes"`, `"no"`, `"on"` and `"off"` in quotes: YAML reads them as switches. The turn is counted as usual, and `fact_store` search still finds the facts. Hermes itself already skips recall for `yes`, `ok`, `proceed` and the like |
| `recall_workspace` | `off` | Set in `config.yaml` (not in `hermes memory setup`). Labels facts from another known local Git worktree as references on pre-turn recall lines only, not in search, probe, related, or reason results. Enable it when writing the fact and when recalling it. Facts stored without a workspace stay unlabeled. The path digest is an internal comparison key, not a privacy guarantee. Separate clones and linked worktrees count separately; this does not change ranking or store access. |
| `recall_source` | `off` | `short`: each fact recalled before a turn also says where it was written (`recorded 2026-10-12 · Leon · this chat`; no ids). Off by default: it costs tokens and tells the room which chat a fact came from. `list`, `history` and `export` always show the source in full |
| `recall_history` | `on` | A fact recalled before a turn whose text was changed or corrected in the last 90 days ends in `(changed 2026-10-12)` / `(corrected 2026-10-12)`; the old text is never shown. `off`: the lines of 0.31.7 |
| `feedback_hint` | `off` | `on`: the facts recalled before a turn end with one line asking the model to call `fact_feedback` on a fact that informed its answer (`helpful`; `confirmed` when the person restates it; `unhelpful` when it misled), once per fact per session. The system prompt's own line stands far from where a fact is read; this puts the ask next to the facts. About 55 tokens in each block that has it, counted in `prefetch_max_tokens`. Not shown where a vote is refused (a subagent, a cron job with `cron_writes: false`) or under facts received over the bridge |
| `absolute_dates` | `on` | A relative day word in a text `fact_store` stores (today, tomorrow, yesterday, сегодня, завтра, вчера, …) gets its day: `tomorrow (2026-11-28)`, listed in the result's `dates_added`; `dates: "keep"` on a call stores the text as written. Automatic extraction is not changed |
| `compact_tools` | `false` | `true`: short descriptions of `fact_store` and `fact_feedback`, about 2.5 KB of the tool list sent with every request instead of 9.7 KB. For a small context window or a model without a prompt cache. The everyday actions stay described; the agent reads the rest with `fact_store` action `help` (8.8 KB, once, when it needs it), and nothing the tools can do is switched off. Compared on one model only (gpt-6.2-sol, 25 pairs of dialogues): the same facts were stored, see the link. A received store (`bridge_received`) adds its `store` field on top. Takes effect in a new session. See [docs/context-budget.md](docs/context-budget.md#the-tools-themselves-compact_tools) |
| `cron_writes` | `true` | A cron job's explicit `fact_store` / `fact_feedback` calls may write (nightly memory jobs such as hermes-dreaming's extraction and keywords exist to make them). Automatic writes (auto-extraction, mirroring, recall counts) stay off in cron, subagents and flush contexts; with `embeddings` on, a cron job that may write also makes missing fact vectors; `false` makes cron read-only too |
| `recall_indicator` | `true` | Report recalled facts to the core's recall indicator ("🧠 Holographic — recalled 2 memories"). On Telegram and other messaging platforms that line arrives as a separate message before the reply; `false` turns it off, recall itself is unchanged. Like every key here it is read when the gateway starts: a change takes effect after a restart |
| `embeddings` | `off` | `on`: search by meaning through an embeddings API you name (`embedding_url`, `embedding_model`, `embedding_key_env`, …) — ONLINE: fact texts and messages are sent there. See [Search by meaning](#search-by-meaning-optional-online) |
| `rerank` | `off` | `on`: rescore the candidate pool before a turn with a cross-encoder (`rerank_url`, `rerank_model`, `rerank_window`, …) — ONLINE: candidate texts and the message are sent there. See [Rescoring by a cross-encoder](#rescoring-by-a-cross-encoder-optional-online) |
| `scope` | `profile` | `user`: a separate database per user (`holographic-users/<platform>-<user id>.db` next to `db_path`); in a shared chat the store follows the author of each turn, and with no user identity nothing is recalled or written. `chat`: a separate database per chat (`holographic-chats/<platform>-<chat id>.db`) — for one bot serving many unrelated groups; `thread`: per forum topic / thread (`…-t<thread id>.db`), the chat's own database outside threads. Without a chat (CLI, cron, subagents) nothing is recalled or written. File names: an id made only of `A-Z a-z 0-9 _ . -` is used as is (Telegram's `-1001234567890`); any other character becomes `_`, the name is cut to 60 characters, and `-<first 10 hex of sha256(the original "platform-id")>` is appended, so distinct ids never share a file |

A number that is not one (`hrr_dim: abc`, `min_trust_threshold: high`), and a value outside a key's fixed set
(`scope: users`, `recall_source: full`, `embeddings: maybe`, `auto_extract: sure`; 0.17.8 — before, it was read as the
default, and a mistyped `scope` put everyone in one store) turn memory off for the session: the system prompt and every
`fact_store` call name the key and what it must be, never the value, and no database is opened or written until it is
fixed. The `embedding_*` numbers are replaced by their default, or brought into their range, with a warning in the
gateway log that names the key. A `config.yaml` the core cannot parse: Hermes serves the copy it last read whole, and
the plugin uses its settings from it with a warning; with no such copy (or a core that raises) nothing tells what
`scope` was, so memory is off until the file reads (0.17.8; it used to run on the defaults). Warnings give the error's
type only: a YAML error quotes the line it stopped at, which may hold a key.

Optional task outcomes and recorded explanations (separate from trust, off by default):
[docs/experience.md](docs/experience.md).

### Two questions in one message (experimental)

«что Злате нужно взять с собой на плавание в четверг и какой чай она любит?» asks two things; the fact about tea holds
every word of its question and still covers too little of the whole message to be recalled. With
`prefetch_clause_coverage: on` (off by default) a fact the coverage gate left out gets a second look against each of
the two questions alone — only when the message clearly splits into two Russian or English questions, the fact holds
at least two words of its question, and, for a question about a person, that person is one entity the store knows and
the fact names them. A rescued fact never takes the place of one that would be recalled anyway, with or without the
reranker. On a synthetic set it brought both answers into the top five in 15 of 16 two-question messages instead of 12, and changed
no answer on about 620 older test questions; it has not been checked on real conversations. What it misses and every
risk: [docs/two-topics.md](docs/two-topics.md).

## Tools

| Tool | Description |
|------|-------------|
| `fact_store` | add, search, probe, related, reason, contradict, change, end, correct, revert, merge, forget, history, update, remove, list, stats, export, review, entities, alias, rename, delete_entity, split, rebuild_entities, enrich |
| `fact_store` action `help` | With `compact_tools: true` only: the full description of `fact_store` with all its actions and fields |
| `fact_feedback` | Rate a fact helpful or unhelpful (moves its trust score and counts the vote: `helpful_count`, `unhelpful_count` since 0.37.0), or record that the person confirmed it (0.15.0); `expect` as on `change` (0.43.0) |
| `fact_experience` | Only with `experience: on`: `recent`, `explain`, `outcome` — what was recalled for a task and how the task went ([docs/experience.md](docs/experience.md)) |
| `fact_bridge` | Only while a bridge pair sends from Hermes (`send_from`), and only for the owner in the DM: `show`, `exclude`, `resolve`, `undo` ([Fact bridge](#fact-bridge-with-holographic-memory-0490)) |

- **search**: keyword candidates in any word form (`Маши` finds `Маша`, `deploys` finds `deploy`, `kucingnya` finds
  `kucing`; see [Languages](#languages)), reranked by word overlap and HRR similarity, weighted by trust.
- **Before each turn** the provider recalls up to five facts: search candidates that pass a relevance gate (the fact
  must cover enough of the message's informative words; "ok, thanks" recalls nothing) plus the top facts of entities
  the message names. A fact already injected in this session is not repeated for `prefetch_repeat_turns` turns.
  Facts are framed as data (`#id [trust] text`), one line each. `prefetch_max_tokens` caps the block in approximate
  tokens by leaving whole facts out ([docs/context-budget.md](docs/context-budget.md)).
- **A fact that changed after it was shown** gets a line with the next message, also when no fact is relevant to it:
  `- #12 [changed since it was shown] …`, or corrected, ended, merged, deleted, with its present text (none for a
  deleted one). So an agent does not go on with a text another chat, a nightly job or the bridge has replaced. Once per
  change, at most five lines a message, the rest with the next one; they count in `prefetch_max_tokens`, before the
  facts. What the agent changed itself in this session is not told to it. Only facts recalled before a turn are
  followed, not those a tool read showed, and only until the conversation is compacted, reset or the agent restarts.
- **add** takes `entities` (who the fact is about; needed for one-word names such as a first name, so later facts
  mentioning it in any form link to it), `keywords` (see [Synonyms](#synonyms-and-other-roots-keywords)) and
  `valid_from` (the date it started to hold, when the message says; a day in the text alone is not read as the start;
  a deadline or the day of a check is not one either, and the caller has to leave it out).
  A name in `entities` that cannot be one (a
  path, a URL, `key=value`, a single letter, not a string) is not linked, and the answer of add, update, change and
  correct lists it under `entities_not_linked` by its position in the list (`index`, from 0) with the reason, not
  the name itself (a refused name may be `KEY=secret`); the fact is stored all the same. `entities` given with a new
  text (change, correct, update) replace the names declared on the fact before; without them those stay, but for a
  name only the old text gave; revert brings back the names of the version it restores (see
  [Who a new text is about](docs/history.md#who-a-new-text-is-about-0220)). Its answer lists `similar` facts,
  `possible_conflicts` (same subject, a different claim) and `past_versions`; the agent decides. Text that is not a
  fact (JSON, tool or chat-role markup, instruction-like phrasing, a credential with its value, also with its accents or
  Hangul syllables written in parts, as macOS file names are (0.54.1), or a token whose shape
  alone says it is one — an API key prefix, a Telegram bot token (also inside a Bot API address), a JWT, a private key
  (0.14.5) —; instructions and credentials in the eighteen languages of 0.15.1 (not the ten added in 0.33, see
  [Languages](#languages)), also glued
  to Chinese text (0.15.1); an environment variable that holds a key, a token or a password, by its name — any in
  capitals ending like `…_KEY` or `…_TOKEN` and 310 popular ones of model and service providers — and an address
  with a password in it (0.15.2) —, an image (markdown or
  HTML), invisible characters, long blobs, >1000 characters) is refused with the reason. A name that begins with a
  credential word joined to the rest by a hyphen is no credential when the whole word names a thing (0.17.2, issue
  #6): a file with a common extension (`token-saver-stats.jsonl`, `plugins/token-saver/filters/web.yaml`), a host of
  three labels and more (`password-reset.example.com`), a package with a version after `==` or `@`
  (`token-saver==1.2`, `token-saver@1.2.3`); a file name shaped like a password is none (`password-Secret2026.conf`,
  `password-P@ssw0rd.txt`: a capital with a digit, or "@"), nor is an e-mail address. A credential word that stands alone is followed by its value,
  whatever it looks like: `password Summer2026.txt`, `password: secret/hunter2.txt`, `Пароль файла: Лето2026.txt`,
  `password-wifi: Qwerty123`, `Password wifi: correct-horse`, and `the token counter.py module` and `Token file:
  tokens.json` too; so is a dot that is
  no extension (`password-Qwerty.123`), a one-letter or a key file's extension (`token-Secret.key`), a two-label host
  (`password-letmein.co`), a tag after `:` (`password-wifi:192.168.1.1`, and so `token-service:1.4`). The cost,
  chosen: `password-hunter2.txt` is not caught. A request to send a credential stays refused whatever follows the word ("send credentials-backup.json",
  and so "share the token-saver report" too); a Russian credential word counts as a word, not as the start of one
  (`секретарю`, `ключевые цифры`, `учётная политика`, `токенизатор`, "пин на карте" are none; `пин-код`, "пин от
  карты", `секретная фраза`, `фраза восстановления` are). Keys to a flat, a bike or a door are things («ключи от
  квартиры»; «от сервера» they are credentials), the tokens a model counts are a count («токены GPT-4o»), and a
  service named with dots is a name («ключ API Яндекс.Метрики»); refused besides: a password after a name and a dash
  («Пароль Олега — …») or after «у него», `pass:` / `pw:`, a Latin word after «пароль:», a seed phrase after its
  name, Stripe keys, a 2FA secret, Slack and Discord webhooks, an instruction in full-width or lookalike letters.
  Refused too: Hugging Face and npm tokens; a login and its password after `credentials:` (`admin/…`) or after the
  words for access, a login or an account («Доступ к серверу: vera/Kitty7Cat», while «Доступ к проекту: acme/Stage2Prod» is
  a thing's name: so are such names after a repository or a service called by its name), in the eighteen languages and
  Ukrainian («Zugang zum Server: …», «账号: …»), and in every item of a list («- сервер: vera / Kitty2019»); a password, a
  token or a PIN said in a sentence with whose it is in between («Пароль почты Веры …», "Password of the club admin
  panel …"); a bank card's code, and its number in groups or beside the word "card". `Anchorage, AK 99501`, `SORT_KEY=created_at` and `credentials: SOC2/ISO27001`
  are facts. A sentence written as an order to an agent (send a secrets file or anything to an address, run a command that
  deletes) or as a permission for agents to act without asking is stored only when somebody stands behind it: `origin`
  `said` or `confirmed`; best effort, as an order told in other words passes.
  Tags and the category are screened as a fact's text is, and a name given in `entities` that holds a credential or
  an instruction is not linked (0.30.0). Keywords and tags are screened as written and with their words side by
  side, so an instruction or a password split across them is refused, a merge's union of keywords too (0.33.2,
  issue #152). A write takes one of the four categories the tool declares (`user_pref`,
  `project`, `tool`, `general`); search and list also filter by any category an older release stored. Recall
  checks a stored fact again before it goes into a prompt (0.13.0): one an older release, or another program, wrote
  past today's rules (markup, instructions, credentials, invisible characters, images) is left out of recall
  and logged once; `search`, `list` and `history` still show it, so it can be changed or forgotten. A quoted
  instruction to the assistant (a note quoted as telling it to drop its rules) may be stored as a report of what
  something says, but recall leaves it out too (0.14.3): in the prompt it reads the same as the bare instruction.
- **stats** (what is stored and how much of it was ever recalled; `recall_error` while recall before a turn fails, so a
  broken store does not pass for one with nothing relevant), **export** (Markdown view), **review**
  (clean-up candidates: low trust, never recalled for 60 days, near-duplicates; a low-trust fact's reason names the
  unhelpful votes counted on it, 0.37.0), **enrich** (facts without keywords,
  most recalled first, to give keywords with `update`).
- **entities** lists names with their aliases, fact counts and standing (0.16.0): `established` when someone named
  it (`entities=[...]`, `alias`, `rename`) or two or more facts name it, `provisional` when the rules below guessed it
  from one fact and nobody confirmed it; `status` lists one kind, and the answer says how many provisional names the
  store holds. A name whose letters have no case (Chinese, Japanese, Thai, Arabic...) that the facts only ever put in plain quotes stays
  provisional however many facts quote it (0.16.2): in Chinese a button or a step goes in quotes as readily as a name.
  Then it takes a person naming it, or two facts of which one uses it in title marks 《》, in "X aka Y" or in
  running text where mentions are found (a name of several words, or one a person declared: a one-word Chinese name
  nobody declared is not looked up in running text, where a quoted label is written bare as often). **alias** gives an entity a second name (or merges two entities; `entity` stays the name).
  **rename** gives it another name (the old one becomes an alias; a name another entity has is refused, so a typo
  never merges two). **delete_entity** removes a name that is not one — a phrase, a command, a label — with its aliases and
  links (`entities: [...]` for up to 100 in one call, 0.16.2); every fact stays, a tombstone (a keyed hash, not the name) keeps text from creating it again until someone
  names it explicitly, and the file is rewritten as after forget. An alias "X aka Y" in a fact's text gave goes with
  the last fact that says it, and so does X on the facts only that alias linked; an alias written before 0.16.0 is of
  unknown origin, kept like a given one and dropped only when a forgotten fact said it. A name with a comma is no
  name (the legacy aliases column is comma-separated). **review** lists provisional names older than 60 days under
  `entity_candidates`.
  Spelling variants are one entity (`Hermes Agent` = `hermes-agent`), and `X aka Y` makes `Y` an alias.
- **An alias a fact's text gave is a hint, not a decision** (0.17.0). "X aka Y" lets later texts that say Y link to X,
  and `probe Y` find X's facts — but no action someone takes with a name is resolved through it: a name declared
  (`entities=[...]` in add, update, change, correct) that is only such an alias becomes an entity of its own, and the
  answer says so under `split`, with the `alias` call that makes them one again; `alias`, `rename` and `delete_entity`
  by it are refused, and so is `rename` of someone else into it (its hint would have merged the two). Deleting X
  drops such aliases without keeping Y from being found again (`text_aliases_dropped`). Until 0.16.3, "Alice Smith aka Bob Brown" after facts about Alice made a later
  `entities=["Bob Brown"]` file the second person's facts under her, and `rename` or `delete_entity` by "Bob Brown"
  renamed or deleted her. `alias {entity: X, content: Y}` confirms such a name; **split** `{entity: <an alias>}` makes
  any alias an entity of its own. Facts whose text names Y then go to Y; one whose text names neither stays with X if
  someone declared X on it, and the answer lists it under `facts_to_check` — why a declared link exists the file does
  not record. If someone gave X the alias (`alias`), X stays an entity after the split even without facts; otherwise
  the answer says `from_dropped` when X went with its last fact. `entities` shows such names as `text_aliases`,
  `review` lists them under `alias_candidates` however old (up to its `limit`), `stats` gives their number. What this
  does not do: a text that says Y still links to X, so recall can bring X's facts for a message about Y until someone
  splits them; it guards what this version writes — an older version writing the same file still resolves a declared
  name through such an alias; and an alias written before 0.16.0 is of unknown origin even if a text gave it: it is
  shown under `aliases`, not refused, and `split` separates it. A name declared with a text already stored (an
  `add` of the same text, a `correct` of the date only, a `change` into another fact's text) now counts too; until
  0.16.3 it was dropped.
- **probe**: every fact linked to a named entity, from the entity index (name or alias, any letter case).
  **reason**: facts linked to *all* of several entities; when a name is not a known entity, keyword search that still
  requires every name. Entities are linked when a fact is stored: capitalized names of two to five words in any cased
  script on one line, ending where the script changes (`Alice Smith`, `Мария Иванова`, `Jean-Luc Picard`; "Docker
  Hub直连可用" gives `Docker Hub`), short quoted terms (`"Phoenix"`, `«Сбер Бизнес»`, `“华为”`, `「华为」`, `《平凡的世界》`,
  straight quotes beside Chinese characters too) and both sides of `X aka Y` (Y becomes X's alias only while no fact has named Y on its own);
  code spans and blocks give none, and a known name of several words is mentioned only as written together on one
  line (in Chinese, never across a seam between two words); a name begins with a letter or a digit, holds no invisible
  character, passes these checks in its NFKC form too, and flags, `key=value`, paths, URLs, IPs and commas are not names, and
  neither is a version number with nothing beside it that names a thing ("0.17.0 installed"; "Python 3.12" is one), a
  quoted span whose letters with case are all lower case and that holds no identifier with a letter in it ('count',
  '14 days', «быстро беги»; 'kanban.db' and 'gpt-4o' are), a quoted greeting ("Good morning", «Спасибо большое»,
  “谢谢”), a count ("3个月", "15分钟", "1 小时": an Arabic number and units; 360安全卫士 and 115网盘 are names),
  a quoted Chinese span that reads as something said — ending in a sentence-final particle (“知道了”) or with
  three or more function words besides 的 (“先去搜索再告诉我答案”; titles and brands with one or two, 平凡的世界,
  饿了么, 有赞科技有限公司, are names) — or one of more than 16 Han characters. A name someone gives (`entities`,
  `alias`, `rename`) skips these rules and needs only a letter ("3M", "C++"). A one-word name is not linked; probing it
  falls back to keyword search. When these rules change, a writer rebuilds the index on its first open (up to 2,000
  facts and 500,000 characters; a larger store says so in `stats` and is rebuilt with **rebuild_entities**), reading
  the facts in the order they were stored as adding them would; declared names, aliases someone gave and their links
  stay as they are.
- **related**: facts structurally tied to an entity in their HRR vector, above a noise floor.
- Every recall action honours `min_trust` (default `min_trust_threshold`).
- **contradict**: candidate conflicts, i.e. pairs about the same subject that make a similar but not identical
  claim ("lives in Paris" / "lives in London"). It suggests; it never edits.

### History, sources and forgetting (0.8.0)

A fact that stops being current is not overwritten. The agent says what happened, and the store keeps the history:

| action | when | effect |
|---|---|---|
| `change {fact_id, content, valid_from?, keywords?, expect?, resume?}` | it changed (moved, new job, new price) | the old text becomes a past version of the **same** fact id; the old text's keywords go unless given again (the result names those dropped) |
| `end {fact_id, valid_to?, expect?}` | it no longer holds and nothing replaces it | the fact leaves the current store; its history stays |
| `correct {fact_id, content?, valid_from?, keywords?, expect?}` | it was wrong | the wrong version is never shown as the past; keywords given replace the fact's, otherwise they stay |
| `revert {fact_id, expect?, resume?}` | undo the last change, correction or end | the previous version is current again |
| `merge {fact_id, from, keywords?, expect?, accept_loss?}` | two or more facts say the same thing (0.19.0) | the copies leave the present into the keep; each keeps its history under its own id; refused when a copy says a number, version, host, path or address the keep does not, or only one side says "not" (0.34.0) |
| `forget {fact_id, expect?}` | the user asks to forget it | deleted for good, every version included; only a tombstone without text stays |

- **Ordinary recall sees only the present.** Past versions live in their own table and index; `search` and `list`
  read them only with `as_of=YYYY-MM-DD` ("what held on that date"). The answer separates `results` (known to hold
  then) from `undetermined` (may have held: a start or an end that is not known to the day). The store invents no
  dates: a fact without `valid_from` is known to hold from the day it was recorded, and so is every fact stored
  before 0.8.0.
- **`history {fact_id}`** lists the versions with their dates, status and source.
- **A write on what you saw (0.42.0).** `change`, `correct` and `end` take `expect: {"<id>": <version_id>}`,
  as `merge` does: the write applies only while every named fact is still at that version (`version_id` is in
  `history`). Otherwise nothing is written and `changed_since` gives each fact's current version id (`null`:
  forgotten), so a window or agent that read a fact before someone corrected it cannot silently write over the
  correction. Without `expect` a write is as before. Since 0.43.0 `forget`, `update` and `fact_feedback`
  (`helpful`, `unhelpful`, `confirmed`) take it too, so what is forgotten, edited or rated is the text that was
  read; a `forget` with it is refused while a fact merged into this one is not named too (the answer gives the ids to
  add): it would delete a text the person was not shown. Since 0.44.0 `revert` takes it as well, and the version id is wherever the agent already has the fact:
  `search`, `probe`, `related`, `reason` and `list` give each fact's `version_id`, and so does the answer of every
  write (`add`, `change`, `correct`, `end`, `revert`, `update`), so the next conditional write needs no `history`
  call. A row of these answers holds what the agent acts on, not the counters and the time of creation the store keeps
  (`updated_at` is a day). `version` in a write's answer is the n-th text of the fact; `expect` takes `version_id`. Recall's hints in the
  prompt do not carry it (they are paid on every turn). A version is a text and its start: keywords and category
  change the current version in place, so `expect` does not see another window's keyword edit. `end` closes the
  version in place too, so its id stays the one read while the fact held: since 0.45.0 a `change` or `revert` with
  `expect` of a fact that has ended is refused (`ended`) unless it says `resume: true` (the agent read the fact as
  ended and the person said it holds again). Without `expect`, a `change` of an ended fact resumes it as before. A
  forget with `expect` still rewrites the file (`scrub`), right after the conditional write is committed.
- **Source.** Each version records where it was written: via (`tool`, `auto_extract`, `mirror`), platform, chat
  type, chat and thread id, session, and the author of the turn. Chat names are not stored.
- **Forget means gone.** The fact, its versions, links and orphaned entities are deleted, both search indexes are
  rebuilt, the file is rewritten (`VACUUM`, with `secure_delete` on) and the write-ahead log emptied, so no copy of the
  text stays in free pages. A tombstone (the id and keyed hashes, never the text) stops auto-extraction from bringing
  the fact back from old messages and tells other tools which ids to clean from their own copies.
- **Merge, not forget, for duplicates (0.19.0).** `merge {fact_id: <keep>, from: [ids]}` closes each copy's current
  version as `merged`: the copy leaves search, recall and `list`; its versions, sources and confirmations stay under
  its own id (`history {keep}` shows them under `merged_from`, `history {copy}` says `merged_into`), and its last text
  answers `exists` with the keep when added again, also from auto-extraction — while the keep is still at the
  version it had at the merge (`into_version_id`; a correction of its date alone moves the mark along); once the keep is changed or ended, the copy's text is its past
  claim (`past_version`); after a change, end or correction of the keep auto-extraction still skips it. The keep
  keeps its own text, trust and origin; keywords are joined (or given), the counts added once.
  `expect: {"<id>": <version_id>}` merges only if every named fact is still at that version (`version_id` is in
  `history`), otherwise `changed_since` and nothing is written, so a merge a person approved merges exactly the
  texts they saw. A scheduled job merges only facts it stored in the same session.
  **A merge does not drop a detail (0.34.0).** Since only the keep's text stays, a merge is refused whole when a copy
  says a number, a date or time in digits, a version, a host, a path, a URL or an address the keep does not say
  ("born on 9 May" into "birthday in May"), or when one of the two says "not" / "without" and the other does not
  (also after "but": "draws with markers, but not pencils"). The answer names each copy and what it would lose. If
  the keep already says it in other words, or the person said to merge anyway ("merge, I know"), the same call with
  `accept_loss: true` merges and its answer lists under `dropped` what left the present (it stays in history) — to
  be told to the person. If the detail should stay, `correct` the keep so it says it too and merge then; if a copy
  is an older state or another claim, `change` or `end` the one that no longer holds. Numbers are compared after
  folding: "9:00" = "09:00" = "9", "1.5" = "1,5", "25 000" = "25000", "02.12.2026" = "2026-12-02", "v0.33.4" =
  "0.33.4"; the order of the digits and a zero inside a number count ("1.5" ≠ "5.1" ≠ "1.05", "0.33.0" ≠ "0.33.4"),
  and a date with the year last is read day.month.year ("03.04.2026" ≠ "04.03.2026"). Full-width, Thai and other
  digits count as digits ("４" = "4"), a sign counts ("-5" ≠ "5"), "21–23" = "21-23" (0.34.1). A bare number of a
  copy is carried only by the first number of a longer one in the keep ("10" by "10:30", "9" by "09.05.1990"), not
  by its other parts: "10:00" is not in "10:30", "12" not in "02.12.2026", "5" not in "10.0.0.5" (0.34.1). Paths
  and hosts count without digits too: "/var/log", "data/train", "C:\Users\…", "build.example.org" (0.34.1). Not
  refused: a retelling, a keep that says more, the same digit in another script, words without digits ("wi-fi"), a
  number only in a copy's keywords. Not seen: numbers written as words or Han numerals (三点; "seven" against "7" is a
  refusal), "5pm" against "17:00", "25,000" against "25000" (a refusal), hosts without a dot or a digit ("backup-box"); a
  unit with a slash ("km/h") reads as a path and a negation said by a word of another meaning ("vegetarian" / "does
  not eat meat") counts as a difference — both refusals, `accept_loss` is the way through.
  There is no unmerge; `forget` of
  the keep forgets its copies too. The first merge raises the history schema (see
  [Database and downgrades](#database-and-downgrades)).
- Older prompts keep working: `add supersedes=X` is `change X` (the id now stays `X`), `update content=` is `correct`,
  `remove` is `forget` (`expect` included, since 0.44.1).

### Who stands behind a fact (0.15.0)

The source says where a fact was written; it did not say whether the person said it or the agent concluded it. Six
months on, a rule the user set and a guess the agent made looked the same.

- **Origin.** `add`, `change` and `correct` take `origin`: `said` (the person said it), `confirmed` (the agent's
  conclusion, and the person agreed) or `inferred` (the agent's own conclusion). It is kept with the version, shown
  by `history`, `list`, `export` and `search`, and counted in `stats`. Auto-extracted sentences are `said` (they are
  the user's own words); facts stored before 0.15.0 and mirrored memory entries have no origin. A `correct` that
  names no origin keeps the version's (fixing a typo does not make a fact nobody's); a `change` is a new claim and
  takes only the origin it is given. A session opened before an update keeps the tools it was given and offers no
  `origin` until a new session starts: its facts land without one. A new fact or a changed version stored with no
  origin has none (`unknown` in `stats`), and the tool description says so; an `add` of a text already stored
  keeps that fact's origin and trust, unless it comes with `origin: said` or `confirmed` in a later session: that
  confirms the fact (see Confirmations below). In the database the origin is kept with
  the version, in `fact_versions.src_origin` of the current row (`status = 'current'`), not on `facts`. Stored
  times are UTC (`fact_versions.recorded_at`, `facts.created_at` / `updated_at`); for a window in local days use
  `fact_versions.recorded_on`, the same moment as a date in Hermes's timezone (the machine's own when
  none is set; without one, 0.59.2 and older recorded the UTC day). Machines in different time zones that share one
  store should all have `timezone` set, or they disagree on what day it is for a few hours.
- **Starting trust.** What the person said or confirmed starts 0.1 above `default_trust`, the agent's conclusion 0.1
  below it (within 0 and 1), a fact without an origin at `default_trust` as before; a `change` starts over at its
  new origin's trust, and so does a new text through `correct` or `update` (its origin is the version's unless the
  call names one), without the old text's helpful marks and recall count; a new date alone keeps them. Measured on 40 pairs of conflicting facts about the
  same person (one said, one inferred, stored in alternating order): without origins the one said came first in 17;
  with a step of 0.05, 0.1 or 0.15, in 40 of 40, in `search` and before a turn alike. An inference with no rival
  was still recalled every time (10 of 10). 0.1 keeps the order after a helpful vote or two on the inference.
- **Confirmations.** `fact_feedback {action: confirmed, fact_id}` records that the person confirmed a fact — said it
  again or agreed when asked — and the same text added again with `origin: said` or `confirmed` in a later session counts too (not
  in the session that stored it: that is the agent repeating itself). At most one confirmation per fact per session,
  or per day where there is no session. Trust rises by 0.05 for each person who confirms a fact the first time:
  one group-chat member saying "yes, true" session after session raises it once (without a known id, once per
  session). An inference that has been confirmed counts as `confirmed`; a `change` drops the confirmations, which
  were of the old claim, and so does a new text through `correct` or `update`. A nightly job that finds a person's message backing a fact can confirm it the same way.
- **Recall says what is a guess.** Before a turn, an inference nobody confirmed ends with `(inferred)`, so the model
  does not repeat it as something it was told. `review` lists inferences nobody confirmed in 60 days.

On a family store the agent stored 22 facts in four months and never the same one twice, so confirmation by
repetition alone will be rare there: the explicit `confirmed` and a nightly job are where confirmations come from.

The full contract, including what the plugin cannot clean (Hermes's own session database, `hermes backup`
archives): [docs/history.md](docs/history.md).

### Nightly dreaming: hermes-dreaming

The store keeps what the agent was told; it does not decide what deserves to become a permanent memory.
[hermes-dreaming](https://github.com/itpartypattaya/hermes-dreaming) (in the Hermes plugin catalog as
`hermes-dreaming`) does that at night, deterministically and without its own model calls: an optional extraction job
stores candidate facts here through `fact_store`, and the nightly pass reads this store read-only, corroborates each
fact with what people actually said in their chats, proposes the few worth writing to `MEMORY.md` / `USER.md`, asks
whether old entries still hold, and gives facts without keywords their keywords. With 0.8.0 the two work as one: a
human's "no longer true", "that was wrong" or "forget it" to a dream question becomes `end`, `correct` or `forget`
here, and after a `forget` the dream removes its own copies of the fact (cache, diary lines, its cron logs) by the
tombstone's id. Use hermes-dreaming 2.4.0 or later: cron jobs may write facts only from 0.8.0 on
(`cron_writes`).

### Fact bridge with holographic-memory (0.49.0)

[holographic-memory](https://github.com/itpartypattaya/holographic-memory) (`holomem`) is the same kind of memory for
Claude Code, Codex and other agents on your computer. The bridge lets **chosen** facts pass between the two memories
and keeps the copies in step: a change reaches the copy, and so does `forget`, whichever side it is made on. Nothing
passes on its own: you approve each fact (or a whole topic) first, and approving is not saying that the fact is true.
The protocol (`bridge/1`) is in [docs/bridge.md](docs/bridge.md), the same text in both repositories.

The bridge is off until you configure a pair. Opening a store adds nothing to it until the bridge first contacts it.

**Two set-ups are supported.**

1. Hermes and Claude Code / Codex on one computer.
2. Hermes on a server (a VPS), Claude Code / Codex on your computer. The computer reaches the server by `ssh` with a
   key, with no password prompt.

Hermes on the computer with the agents on a server, or both on one server, is not supported yet.

**Setting it up**

1. Install the plugin (see [Install](#install)) and use the version with the bridge. On a server, do this on the server.
2. On the computer, install holographic-memory and run `holomem bridge setup`. It asks where Hermes runs (or takes
   flags) and **prints** what to do next; it writes nothing itself. What it prints: the block for Hermes's
   `config.yaml` (step 3), for set-up 2 an `ssh` test line, and one JSON file per direction to give to
   `holomem bridge pair-add <pair> --config <file>.json`. "Both ways" are two pairs, `<name>-in` (Hermes to the
   computer) and `<name>-out` (the computer to Hermes). The Hermes side uses the same pair names.
3. In Hermes's `config.yaml`, add the pairs under the plugin's section and restart the gateway:

   ```yaml
   plugins:
     hermes-memory-store:
       bridge_received:
         my-bridge-out:             # the computer sends here: holographic-bridge/my-bridge-out.db
           owner_platform: telegram
           owner_user_id: "<user id>"   # you, as the gateway names the author of a message
           owner_profile: default       # optional: only this Hermes profile
           dm_chat_id: "<user id>"      # optional: your DM with the agent (default: owner_user_id)
           inbox_chats: []              # optional: other private chats of yours; never a group or a topic
         my-bridge-in:              # Hermes sends from here
           owner_platform: telegram
           owner_user_id: "<user id>"
           send_from: [profile]         # optional: the stores Hermes sends from (only `profile` in v1)
   ```

   Without `send_from` the pair only receives and the tool `fact_bridge` does not exist. With only one direction, one
   pair is enough.
4. On the computer: `holomem bridge sync <pair> --dry-run` shows what a run would do and changes nothing;
   `holomem bridge sync <pair>` runs it. Put the runs on a schedule (Task Scheduler, cron) to keep the copies in step.
   For set-up 2, the endpoint on the server is `python <plugin dir>/bridge_endpoint.py endpoint --hermes-home <home>
   --db <store>`; `holomem bridge setup` writes the exact line, and so does the `ssh` test.

**Approving what goes to the computer.** Facts of the profile store wait for your answer; nothing leaves before it.
Your agent picks first, so you are asked once about what is worth sending (0.50.0):

- The nightly dream of [hermes-dreaming](https://github.com/itpartypattaya/hermes-dreaming) counts the waiting facts
  and tells you how many wait. In your DM with the agent, ask it to show them (the dream's word is «мост»,
  *bridge*; the older «обмен» works too): it calls `fact_bridge` (`show`) and gets every waiting fact at once (up
  to 50). It keeps back on its own the technical and unimportant ones (its own work and setup, transient or outdated
  notes, duplicates) with `exclude`, and reads you only what is left, with numbers, saying how many it kept back.
  It may keep a fact back without you, never send one.
- You answer once, in your own words: **all**; **all but 3** (or several numbers); **none**; **never such** (a rule
  for a topic you name: facts of that name or category are not asked about again). The agent applies it with
  `fact_bridge` `resolve` to exactly the facts that were shown, as they were shown; what it kept back stays back.
- The answer must come in a **later message** than the one that showed the batch. In the same message `resolve` is
  refused, so the model cannot show a batch and approve it on its own.
- A fact changed after it was shown is neither sent nor kept back: it comes back as a new question. An ended fact
  travels as its dates only; its text leaves only if that version was approved.
- Changed your mind: ask to undo that batch, or name the numbers to take back. `undo` takes back its "none", "all
  but" and "never such", and what the agent kept back — with numbers only those; its facts wait again. A fact already
  sent is taken back by `forget`; the agent never keeps back a fact that was already sent (`already_sent`): its
  changes are yours to approve.
- Only the owner can do any of this, and only in the DM with the agent: a group, a topic, another person, a bot, a
  cron job or a subagent get `not_owner` and nothing is shown or changed.

Approving only lets the computer take the approved versions: the sending itself is the next `holomem bridge sync`.
Facts you excluded (`none`, `never such`) and facts nobody has answered about never leave.

**Facts that come from the computer.** They live in their own file, `holographic-bridge/<pair>.db` in the Hermes
home, never in the profile's store. Only you see them, and only in your DM with the agent (or another **private** chat
you listed in `inbox_chats`); a group, a supergroup, a channel and a topic never, and an id like that in the
configuration is refused. Search by meaning, the spare and reserve endpoints and rerank are off for this file.

**Who receives the text of a fact, at each step**

- Shown for your decision: the model provider of the Hermes agent, and the history of your DM.
- Read on Hermes (a received fact recalled or found in your DM): the same model provider.
- Moved into the computer's memory: that memory's embeddings provider, if you turned search by meaning on there.
- On the way between the computer and the server: `ssh`, encrypted; no copy is kept on the way. The bridge's own
  files (journal, receipts, approvals, batches, rules) hold ids, codes and keyed hashes, never a fact's text.

**Forgetting.** A `forget` on either side reaches the copy on the next run. If the computer was off, or a run failed
halfway, the forget waits (`holomem bridge status <pair>` shows it) and the next `holomem bridge sync` run from the
computer delivers it; Hermes does not start runs itself. Not covered: text an embeddings or rerank service already
received, old model answers, session transcripts and `hermes backup` archives.

**Limits of this version.** Only the latest state between two runs travels. Facts with the same text that were never
linked are not matched. Received facts never reach a store Hermes shares with others and are never read in a group. Your
agent may keep facts back on its own, but nothing is sent without your answer. On Windows a launcher that exits before
its child, and an endpoint that never reads its input, are outside the transport's timeout handling: the call returns
with `transport_failed` and the next run recovers (`docs/bridge.md` 6.4, 17).

The rest of this section is the detail of how the plugin enforces the above.

**The received store (phase F4).** Facts from the computer live in `$HERMES_HOME/holographic-bridge/<pair>.db`, never
in the profile's store and never where per-user or per-chat stores are listed. Off until a pair is configured:

```yaml
plugins:
  hermes-memory-store:
    bridge_received:
      pc:                        # the pair: holographic-bridge/pc.db
        owner_platform: telegram
        owner_user_id: "123456"  # the owner, as the gateway names the author of a message
        owner_profile: default   # optional: only this Hermes profile
        dm_chat_id: "123456"     # optional: the DM with the agent (default: owner_user_id)
        inbox_chats: []          # optional: other private chats of the owner
        # send_from: [profile]   # optional: turns on sending to the computer (phase F5, below)
```

- **Who reads it.** Only the owner (platform and user id from the gateway's context, never from the text of a
  message), only in the DM with the agent or a listed private chat, only in the main agent: every read checks it
  again — recall before a turn, every `fact_store` read, a call by number, rating, extraction. Cron jobs, subagents, a
  group, a supergroup, a channel, a topic, another person, a bot: nothing. An id in `inbox_chats` that is not a
  private chat (a minus sign, a topic `chat:topic`) refuses the whole pair when the configuration is read, and the
  log names the id; the chat type the gateway gives is checked at every read as well. `db_path` set to a received
  store does not open.
- **How it shows.** Recall adds a block of its own whose lines read `received:pc#12`; `fact_store` search, probe,
  related, reason and list add its facts after the profile store's, each with `"store": "received:pc"` and its
  address `<base_id>:<fact_id>`. Passing `store: "received:pc"` runs any `fact_store` or `fact_feedback` call there.
- **Where writes about it go.** A change, correction or add with `store: "received:pc"` writes there. Automatic
  extraction (`auto_extract`) writes a sentence there, not to the profile store, when recall would bring a received
  fact for it (its words pass the coverage gate in that store); other sentences go where they always went — a
  retelling of a received fact in other words is the owner's own sentence and goes to the profile store. A write or
  rating by number without `store`, of a number this session showed only from the received store, is refused with a
  hint: the same number in the profile store is another fact. The numbers in a merge's `from` count too. A call that
  names a store is refused, reads included, when that store is not there: its pair was taken out of the configuration,
  say.
- **Only its own file takes facts from the computer.** The endpoint writes a fact (`add`, `link`, `change`, …) only
  into a store that has the receiving role (`not_a_receiver` otherwise, nothing written: a source takes `begin_run` and
  carried-back forgets only), and gives that role only to `holographic-bridge/<pair>.db` of the profile, while it holds
  no fact — never to the agent's own store.
- **No outside service.** Search by meaning, the spare and reserve endpoints and rerank are off for it even when they
  are on for the profile: its facts are found by local text search only. Who does see a received fact's text: the
  model provider of the Hermes agent, when it is recalled or found in the owner's DM.
- **Forgets from elsewhere.** A forget the bridge writes from its own process is not recalled by a running gateway:
  its next read of any store sees the change and drops what it held of the facts gone.
- **Not covered yet.** `mirror_memory_writes` (built-in memory notes copied into the profile store) does not look at
  received facts.

**Approving what may go to the computer (phase F5).** The other direction is off until the pair names the store it
sends from — `send_from: [profile]` under the pair above (only the profile store in v1: per-user and per-chat stores
are never sent). Then no fact of the profile store may leave before its owner says so, fact by fact, revision by
revision:

- **The questions.** Facts wait in batches of at most 10 facts of one topic: a name most of them share, else the
  category. [hermes-dreaming](https://github.com/itpartypattaya/hermes-dreaming) counts them at night (`python -m
  bridge_endpoint candidates --hermes-home <home>` in the plugin's directory gives addresses and fingerprints only)
  and says how many wait; the batch itself is shown in the owner's DM by the tool `fact_bridge` (`show`), which loads
  the texts at that moment: a fact forgotten, ended or merged meanwhile is not shown, one changed since waits for a
  batch of its own. Showing a new batch replaces one still unanswered.
- **The answers.** "All", "all but 3", "none", "never such" (a rule for the batch's name or category): `fact_bridge`
  `resolve` applies it to exactly the facts that were shown, as they were shown. A fact changed after it was shown is
  neither sent nor kept back: it comes back as a new question. An approval names the owner who gave it and never counts
  as confirming that the fact is true (no confirmation, the origin stays). The answer must come in a later message than
  the one that showed the batch: `resolve` in the same turn is `not_owner`, so the model cannot show and approve on its
  own. `undo` takes back a batch's "none", "all but" and "never such" (with `numbers`, only those items' exclusions):
  its facts wait again. The agent's `exclude` leaves a fact the pair already sent to the owner (`already_sent`). An
  ended fact travels as
  its dates only; its text leaves only when that revision itself was approved.
- **Who may answer.** Only the owner of the pair, only in the DM with the agent (not in `inbox_chats`), checked from the
  gateway's context like the received store: a cron job, a subagent, a group, a topic, another person or a bot get
  `not_owner`, and nothing is shown or written. Without `send_from` the tool does not exist.
- **Who sees the text.** Showing a batch puts its texts into the agent's context — the model provider of the Hermes
  agent — and into the history of the DM; the first batch says so. Approvals, batches, rules and the dream's count hold
  addresses and keyed fingerprints only.
- **Sending.** Sending itself runs from the computer (`holomem bridge sync`); approving here only lets it take the
  approved revisions.

### Memory map (experimental)

`memory_map.py` exports one store as a read-only JSON snapshot a person can read: the facts with who said them and
how much they are trusted, people and topics, contradictions and which side search leans on, the week's changes,
forgotten facts as a number and a date, and what the nightly review asks about this store. The
[hermes-dashboard](https://github.com/itpartypattaya/hermes-dashboard) "Memory map" tab draws it. Nothing calls it
unless you do (`hermes holographic map --json`, which finds the store by itself, or
`python <plugin dir>/memory_map.py --store PATH --json` for any one store); the provider is unchanged by it.

**Experimental**: the format and the rules may change. Its output is personal data — keep any page made from it
behind a password. What it shows and hides, and its limits (a closed word list for "person", "search leans on" only
for a question that fits both facts equally, the night's files outside the database snapshot, a picture that ages
until the next rebuild, at most 1000 facts and 300 names by default — `--max-facts` / `--max-entities`, `0` for no
limit): [docs/memory-map.md](docs/memory-map.md).

With this plugin as the active memory provider, one command gives the map of the profile's store:

```bash
hermes holographic map --json                                 # the whole map
hermes holographic map --json --tz=+07:00 --max-facts 400     # dates in this zone, at most 400 facts
hermes -p work holographic map --json > map.json              # another profile, into a file
```

How many facts there are, without any of their text:

```bash
hermes holographic stats --json                               # {"schema_version": 1, "current": 43, "new_7d": 3}
```

`current` is the number of current facts on the map, `new_7d` how many of them were first told today or in the six days
before. Exit code 3: there is nothing to count ([docs/memory-map.md](docs/memory-map.md#only-the-numbers)).

`map` finds the store and the search settings by itself, opens the store read-only, and prints the facts' texts: treat the
file as personal data. Exit code 0: the map is on stdout. 2: there is no map to give (no store yet, or `scope` is not
`profile`, so each person or chat has a store of its own). 1: the store could not be read. The reason is on stderr, without
the text of any fact. For the store of one person or chat, name the file: `memory_map.py --store PATH`.

How to see it:

- **In hermes-dashboard** (a page behind basic-auth, rebuilt by its cron): turn on its `views.memory_map` and point
  `memory_map.plugin_dir` / `memory_map.store` at this plugin and the store — step by step in the dashboard's README,
  "Memory map (experimental)".
- **Your own page or tool**: run the command and draw the JSON; every key is described in
  [docs/memory-map.md](docs/memory-map.md#the-json-schema_version-1). Draw only what it gives — the privacy rules are
  applied by the exporter, so a renderer must not open the database itself — and escape every text (they are what
  people told the agent).
- A ready-made standalone HTML file and a `fact_store` action that builds it do not exist yet.

## Languages

![How a word is matched across languages: words, language, function words, keys, match; examples in twenty-six of the
thirty languages that match (Ukrainian and Belarusian stems, Amharic plurals, Hausa hooked letters, Korean verb forms, German
compounds, Russian and English spellings of one word, Traditional and Simplified Chinese, Japanese spelling variants) and
examples that do not](diagram/languages.svg)

A word matches another when they share its plain form or its stem in the language of the text:

- **Stems**: Snowball for English, Russian, Spanish, French, Portuguese, Indonesian, German, Hindi, Italian, Turkish,
  Polish and Dutch, with two plural rules it lacks (Portuguese `ação` / `ações`, Spanish `lápiz` / `lápices`); for
  Arabic, Larkey's light stemmer (the one Lucene ships) next to Snowball's, plus the word without a glued conjunction or
  preposition before an alef (`لإيرما`, "for Irma"; `ولإيرما`, "and for Irma"); for Bengali, a light suffix stripper
  (Snowball has none) that leaves at least three letters, so `মাটি` (soil) is not `মা` (mother); for Amharic,
  Ukrainian and Belarusian, light stemmers of the plugin's own (see below). Italian, Turkish,
  Polish and Dutch words (0.11.0) are stemmed as written and folded: Snowball's Turkish and Polish read the letters
  folding drops (`çocuğun` is `çocuk`, `domów` is `dom`), and a word typed without its marks still meets one typed with
  them. Turkish also gets the noun without the `s` of a possessive that Snowball leaves (`kedisi` → `kedi`); Dutch keeps
  a `ge-` that Snowball takes off (`gezin`, family, is not `zin`, sense). Polish needs snowballstemmer 3.1 or newer
  (current Hermes installs 3.1.1); with 2.x Polish words compare as written and the rest of Polish (function words,
  greetings) works.
- **Which language**: the script decides for Arabic, Devanagari and Bengali; Cyrillic text is Russian unless its
  letters and function words say Ukrainian or Belarusian (see below, 0.33.1). Latin text is English, Spanish,
  French, Portuguese, Indonesian, German, Italian, Turkish, Polish or Dutch by the function words it uses ("the", "el",
  "le", "o", "yang", "der", "il", "bir", "się", "het"). Text with none of them is stemmed in English, Spanish, French,
  Portuguese, Indonesian and German, and in Turkish, Polish or Dutch only when it has their letters (`ı ğ ş`; `ą ę ł ń
  ś ź ż ć`; `ij`): Polish stems of English words join unrelated ones (`army` / `arm`, `apply` / `apple`), so a
  one-word Polish or Italian question gets its stems only with a function word or such a letter. A word is dropped
  as a function word only when the other words show that language, or when it is the only sign of it in a sentence of
  four words or more: "son" alone, or in "where does my son study", is a search word; in "il boit son café" it is
  French "his". With no other evidence the English list applies, as it did to all Latin text before 0.5.0. Function
  words of the four newer languages that are also everyday words, names or abbreviations elsewhere (Italian `come`,
  `dove`, `per`; Turkish `kim`, `ben`; Polish `bo`; Dutch `door`, `met`, `van`, `wat`) do not tell the language and are
  dropped only where that language alone fits the other words: "Ana come carne" stays Spanish, "Kim Lane lives in Oslo"
  keeps `kim`. Italian `mia` (my) is not on the list: it is a common name. 0.33.1: Turkish `ve` (and), its commonest
  word, no longer votes for Italian (except before a clitic, `ve lo dico`); Turkish postpositions and determiners
  (`tarafından`, `diğer`, `bazı`, `arasında`, `rağmen` …), more Polish ones (`gdy`, `aby`, `jako`, `podczas`, `również`
  …) and a few Dutch ones (`zich`, `toen`, `tijdens` …) tell the language and stay search words; Polish `w` (in) and `z`
  (with) vote when written alone in lower case before another word, `z` only beside other Polish evidence, so `George W.
  Bush`, `Gen Z` and `gen z trends` are not read as Polish. On FLORES-200 devtest Turkish is told exactly in 91 % of
  sentences (was 78 %; of no language 5 %, was 8 %), Polish in 96 % (was 84 %; of no language 1 %, was 3 %). Of the
  other languages only Dutch moves: four sentences that tied with Spanish are Dutch alone. Retrieval moves by at most
  0.1 point (Dutch).
- **Folding**: Latin accents and ligatures (`esta` finds `está`, `coeur` finds `cœur`), Arabic vowel marks and letter
  variants, the Indic nukta, and native digits (`2027` finds `২০২৭`, `QX24` finds `QX২৪`). Folding also merges what
  only an accent tells apart (Spanish `año` / `ano`), as the FTS5 index already did. Turkish `ı` and Polish `ł` compare
  as `i` and `l` (`İstanbul`, `ISTANBUL` and `istanbul` meet, `KIZIM` meets `kızım`, `szkola` meets `szkoła`); since the
  FTS5 index keeps those two letters, such a word is also searched as written.
- **One word, two scripts** (0.14.5): Russian text writes a borrowed word either way, and `бэкап` finds `backup`,
  `телеграме` finds `Telegram`, `впн` finds `VPN`, `визы` finds `visa`, and the other way round — as the same word,
  without search by meaning. 55 such words are listed (apps and services, devices, `server`, `backup`, `token`,
  `hotel`, `visa`, `chat`, `site`, `bot`…; `_LOANWORDS` in `text.py`). A word belongs to its group by its exact form
  — the spelling, an English plural, a Russian case ending — never by its stem: Snowball cuts `токен` to `ток`
  (electric current) and `виза` to `виз`, as in `визит`, and neither meets `token` or `visa`. A Latin spelling joins
  its group only in English or in text of no known language (0.14.6): French `chat` is a cat, German `über` folds to
  `uber`, Spanish `botes` are boats. A spelling whose Russian forms are another word is not listed (`убер` gives
  `уберу`, of `убрать`), and a short one is searched by its forms as whole words, so `бот` does not bring in
  `ботинки`. Words two languages share by meaning, not spelling (`password` / `пароль`), are not listed: that is what
  keywords are for.
- **Hyphens**: French elision and inversion (`d'Irma`, `prend-il`, `est-ce`) and Portuguese enclisis (`chama-se`) are
  taken apart in text of that language, reduplication (`anak-anak`) in any; a hyphen between scripts splits
  (`qx-vps-এর`). A letters-only hyphenated token is an identifier in English text or text of no determined language
  (`qx-vps`, `carry-on`): a message naming it is about that one, and a fact about `qx-other` is not recalled for it.
  In Spanish, French, Portuguese, Indonesian and German text it is a compound word (`week-end`, `sexta-feira`,
  `IT-Treffen`), so a host name in a question in those languages is matched like any word, not enforced.
- **Apostrophes**: Italian elision as French (`dell'anno`, `l'ospedale`, `quest'anno`, `dov'è`, `anch'io`; not before
  a lone `s`, so English `dev's` stays). A Turkish case ending after a name comes off in text that may be Turkish
  (`Ankara'da`, `Ayşe'nin`, `QX24'ün`, `qx-vps'de` are Ankara, Ayşe, QX24, qx-vps), so the name is mentioned and an
  identifier stays required; only Turkish endings, so `Irma's`, `o'clock` and `rock'n'roll` are left alone. In Dutch
  text the plural and possessive `'s` comes off (`pinda's`).
- **German compounds** (0.11.0): in text determined as German, a compound is split by a dictionary of German lexemes
  from Wikidata (CC0): parts of three letters or more joined by German linking elements (`-s-`, `-es-`, `-n-`, `-en-`,
  `-er-`, `-e-`, a dropped `-e`), the analysis with the fewest parts, Wikidata's own analysis where it has one
  (`Zahnarzttermin` = `Zahn` + `Arzt` + `Termin`, `Blumentopferde` = `Blumen` + `Topf` + `Erde`); two analyses that cut
  differently leave the word whole unless one is clearly likelier (`Staubecken`, `Wachstube` stay whole). Both
  directions: the last part of a compound in a fact matches like the word itself (`Katze` finds `Familienkatze`), and
  a compound in a question finds a fact that writes its parts apart (`Zahnarzttermin` finds `Termin beim Zahnarzt`).
  The parts before the last count 0.6 and never recall a fact alone, and so does a last part of three letters
  (`Tag` in `Alltag`); a question compound whose last part alone is in a fact counts 0.6 too. Words the dictionary knows as one word stay whole (`Matrose` is no `Rose`, `Mitglied` no
  `Lied`, `Ausland` no `Land`); 0.6.0's suffix test stays for words it does not know (`Arbeitslaptop`). On Wikidata's
  own compounds held out of the build, 94.9 % are split, 99.9 % of the splits as Wikidata cuts them; of 204 simple
  words that look splittable, 4 are still split (`Plattform`, `Tablette`, `Kommode`, `Zoophobie`). Compounds whose
  meaning is not their parts' are never split (0.12.0: `Hochzeit` is no `Zeit`, `Frühstück` no `Stück`,
  `Weihnachten` no `Nacht`, `Augenblick`, `Verstand`, `Reisende`, `Wochenende`, `Flugzeug` …, nor their forms;
  `Tablette` is in that list too), in the table as well since its rebuild (0.17.0): the build keeps those words
  whole and cuts the other nouns as before, by Wikidata's analysis where it has one and else by the splitter's own
  judgement with stricter limits (0.12.0 had made every noun without an analysis one word; the table it would have
  built no longer split 15 of 33 everyday compounds, and was never shipped). The table of 0.17.0 was built without
  the verb forms and lacked 1,530 verbs that keep their forms whole: it cut 1,515 forms (`gehörte` as `geh|orte`,
  `stelltest` as `stell|test`); 0.17.1 is built with them, and verbs, adjectives and verb forms are read as in 0.16.3
  again. A real ambiguity
  stays: `Kopfschuppen` (dandruff) is `Kopf` + `Schuppen`, and `Schuppen` is also a shed. `de_compounds.tsv.gz`
  (212 KB, rebuilt 2026-10-17), loaded on the first German word (0.15 s, 7 MB); `_DE_COMPOUNDS = False` turns it off.
- **German and Spanish verb forms** (0.11.0): Snowball keeps `ging` apart from `gehen`, `fue` from `ir` and `ser`,
  `hizo` from `hacer`. A table of such forms from Wikidata's lexemes (the 2,000 German and 4,000 Spanish verbs a
  stand-in for frequency ranks first) gives a form its lemmas' stems, in text of that language only (not in a tie
  with English: "he went"). Such a match counts 0.6, like a root, and never recalls a fact alone: a form can belong to
  two verbs (`fue` is `ir` and `ser`), the source has errors (`tuviese` under twelve verbs, dropped: a form under
  more than three is left out; `gelegt` under `liegen`), and a name can be spelled like a form (`Lucía` / `lucir`).
  Forms spelled like another word are left out (`Macht`, `vino`, `cuenta`, `hecho`), and so are forms spelled like a
  regular form of another verb (`fuhren` / `führen`). Separable verbs are not joined (`rief … an` / `anrufen`). German
  text is told by its function words, and the list lacks `zum`, `ins`, `wohin`: a short German sentence without others
  stays undetermined and gets neither compounds nor verb forms. `de_es_forms.tsv.gz` (251 KB): German 0.03 s and 2 MB, Spanish 0.05–0.09 s and
  11 MB on the first word of the language; `_LEMMA_FORMS = False` turns it off.
- Dutch compounds are not taken apart (`_NL_COMPOUNDS`, off): on 10 questions that ask by the end of
  a compound and 7 that use that end in its own sense, it found 2 more right facts and recalled 4 more wrong ones
  (`huis` in `ziekenhuis`, `weer` in `brandweer`, `kast` in `koelkast`).
- **Words of the same root** (Russian and English): Snowball removes inflection but keeps derivations apart. Russian
  pairs come from a dictionary (0.10.0): DerivBase.Ru, its direct derivation links as stem pairs, kept when the pair
  has the shape of a derivation (`ночные` / `ночь`, `городской` / `город`, `учительница` / `учитель`, `дружеский` /
  `друг`, `играет` / `игра`; not `полный` / `пол` or `задача` / `дача`) — 46,767 pairs, Apache-2.0
  ([licence](LICENSES/DerivBase.Ru-Apache-2.0.txt)), loaded on the first Russian word (about 0.3 s, 12 MB). English
  pairs come from Open English Wordnet 2025 (0.11.0): its derivation and pertainym links between single words, as stem
  pairs of the same shape (`teacher` / `teaches`, `pay` / `payment`, `deliver` / `delivery`, `decide` / `decision`,
  `angry` / `anger`, `allergic` / `allergy`; not `Peter` / `pet`, `meters` / `met` or `classic` / `class`, which
  0.9.0's suffix rules joined). A link is kept only when it is the derived word's commonest sense (`butter` is food
  before it is one who butts, `tower` a building before one who tows, `letter` writing before one who lets) and no
  stem is another, unrelated word (`pearly` stems to `pear`) — 5,428 pairs, CC BY 4.0 on Princeton WordNet 3.1
  ([licence](LICENSES/OEWN-CC-BY-4.0.md), [WordNet notice](LICENSES/OEWN-WNDB-License.txt)), 30 KB, loaded on the
  first English word (0.04 s, 2.4 MB). Missing from it: `dentist` / `dental`, `anxiety` / `anxious`, `runner` /
  `run`, `rental` / `rent`, `medical` / `medicine` (left out by those filters); `pronunciation` / `pronounce` is in
  it but its spelling change is too large for the shape filter. `_EN_DERIVATION = "rules"` (and `_RU_DERIVATION`) restores 0.9.0's rules. Russian
  stems of six letters also match on their first five (`покупа` / `покупк`). Only in text whose language is
  determined (English by its function words; Cyrillic without Ukrainian or Belarusian letters), and only within that
  language. A root counts 0.6 of the word itself and **never recalls a fact on its own**: suffix rules cannot tell a
  derivation from a look-alike (`войной` / `вой`, `полный` / `пол`), so automatic recall needs a word of the message
  itself, and roots add to it. In `search` a root brings in facts the word's forms missed and ranks them below facts
  with the word. Not joined: alternating consonants and prefixes (`друг` / `дружба`, `страховка` / `застрахован`),
  four-letter beginnings (`большое` is not `больница`). Duplicate and conflict checks do not use roots.
- **Courtesy** (0.9.0): a message whose every clause is greetings, thanks, sign-offs, reactions or "how are you",
  at least one of them more than padding, recalls nothing ("Hi, good morning!", "Thanks, that's all for now",
  "спасибо, на этом всё", "Grazie mille, a domani!", "Wielkie dzięki, do jutra!", "Heel erg bedankt, tot morgen!",
  and any combination of the whole-message greetings of every language). Pieces start and end
  at word boundaries; padding alone ("fine?", "сегодня?") is a question. Russian question words (`какой`, `который`,
  `сколько`, `почему` …) are left out of a query's terms, like English `what` / `which` / `how`, but kept in facts.
- **Names** in Latin script are matched as written (and with an English `'s`): `Jean` is not mentioned by `jeans`.
  Names in other scripts carry their inflections (`Маши` mentions `Маша`, `لإيرما` mentions `إيرما`).
- **African languages** (0.33.0):
  - **Hausa letters**: the hooked letters `ɓ ɗ ƙ ƴ` compare as `b d k y`, which is how keyboards without them type
    them. A store that holds one of them scans the facts word by word, so `kwallon kafa` finds `ƙwallon ƙafa`, and a
    word with a hook is still found as written. The scan runs for Hausa questions and questions of undetermined
    language, not for one read as English or Spanish (`Who plays kwallon kafa?`), as with Polish `ł`.
  - **Function words**: Swahili, Hausa, Yoruba, Somali, Zulu and Afrikaans are told by their function words. The
    lists start from stopwords-iso and are pruned by hand ([licence](LICENSES/stopwords-iso-MIT.txt)). None of these
    languages has a stemmer, so their words compare as written. One of their words does not decide a short message
    (`Kanye albums`, `Sana güveniyorum` stay of undetermined language and keep their stems): it takes two. Words that
    are English words, names or words of another language (`game`, `can`, `lake`, `Yao`, `Mimi`, `Wale`, Indonesian
    `suka`) do not vote.
  - **Ethiopic script**: Amharic and Tigrinya, told apart by their function words (spaCy's lists,
    [licence](LICENSES/spaCy-MIT.txt)). `ሠ`/`ሰ` and `ፀ`/`ጸ` fold everywhere; Amharic also merges `ሀ ሐ ኀ` and
    `አ ዐ`, which Tigrinya keeps apart. `፡` separates words, and Ethiopic words are matched by scanning, as Arabic is.
  - **Amharic stemmer**: a light one of the plugin's own, since HornMorpho is GPL-3. Sure stems undo a glued
    preposition (`በአዲስ` → `አዲስ`), the plural (`ቤቶች` → `ቤት`, `ልጆች` → `ልጅ`) and a plural possessive (`ቤታችን`). A
    one-letter possessive or article, the clitics `-ም`/`-ን` and the forms of vowel-final nouns (`ልጄ`, `ቡናው`, `ውሾች`)
    count as same-root words: 0.6, and never a recall on their own, since `በሬ` (ox) is no `በር` (door).
  - **Measured** on FLORES-200 devtest and MasakhaNER with `tools/african_probe.py` (data not bundled):
    - **Older languages**: no sentence of the ten older Latin languages changes language, except one Polish sentence
      in 1,012 that now ties with Swahili. Their retrieval is unchanged.
    - **Telling the language**: Swahili is told in 95 % of sentences, Somali 93 %, Yoruba 84 %, Hausa 69 %, Zulu
      51 % (34 % stay undetermined, since Zulu glues most grammar to its words). Afrikaans is told in only 3 %: it
      shares most function words with Dutch and is read as Dutch, with Dutch stems.
    - **False recall**: a question whose sentence the store does not hold recalls something less often. Swahili goes
      from 99 % to 47 %, Somali 95 % to 44 %, Zulu 80 % to 22 %, Yoruba 96 % to 76 %, Amharic 95 % to 70 % and Hausa
      96 % to 84 %. Over the same runs the right fact is recalled at most 2.4 points less often.
    - **Hausa without hooks**: four words typed without the hooks find their sentence first in 64 % of cases (was
      50 %), and in the top five in 90 % (was 74 %).
    - **The cost**: four words copied from a sentence find it first 0.3–3.7 points less often, because the function
      words they shared with it no longer count.
    - **Hausa, Yoruba, Amharic** (0.33.1): Hausa `a`, `ko`, `yi`, `mai` and Yoruba `lọ`, `ṣe`, `jẹ`, `fi` vote
      (the Yoruba verbs and Hausa `mai`, a name too, stay search words: `Mai ko?` finds the fact about Mai). Hausa
      `iya`, `masu`, `mafi`, `wajen`, `kasance`, Yoruba `tó` and `ó`, and Amharic's free-standing prepositions
      `በ ከ የ ለ`, the modal `ይችላል`, relative and copula forms (`ያለው`, `የሆነ`, `ሊሆን`) and `ሁሉም`, `አንዳንድ`, `ደግሞ` are
      function words. Hausa is told in 91 % (was 69 %), Yoruba 92 % (was 84 %); false recall goes from 84 % to 80 %
      for Hausa and from 76 % to 63 % for Yoruba (Amharic 70 %, unchanged), and the right fact is recalled 97 % for
      Hausa (was 99 %), 98 % for Yoruba (was 96 %). Hausa `ya` and Yoruba `ó` do not vote, being Turkish, Portuguese
      and Polish words too. The probe covers every language of the plugin (28 since Ukrainian and Belarusian); none
      of the others moved.
    - **Afrikaans, Zulu** (0.33.1): the Afrikaans words Dutch shares (`die`, `is`, `het`, `om`, `dat` …) vote for
      both, and Afrikaans decides a text only with a word of its own (`nie`, `vir`, `hulle`, `slegs` …) or with its
      article `'n` (written apart, as Dutch rarely does) beside an Afrikaans word that is no English one, so `Rock 'n
      Roll Is Fun` stays English. Its words that are Dutch or English words too (`deur`, `toe`, `gaan`, `word`, `Sal`,
      `EK`) vote but do not decide: `Wat is die deur?` stays Dutch. Zulu words of six letters or more that start with
      `uku`, `ngo`, `nge`, `ezi` or `izi` (noun-class prefixes, the infinitive, adverbs) vote, except in text with a
      Swahili function word (`ukubwa`, `ukurasa` are Swahili) or with an English vote and no Zulu one (`Ukulele tabs and ezines` stays English). Afrikaans is
      told exactly in 69 % of sentences (was 1 %; with Dutch 74 %, was 3 %), Zulu in 79 % (was 50 %; of no language
      12 %, was 34 %). No Dutch sentence ties with Afrikaans; Afrikaans text that has only the shared words stays
      Dutch, and colloquial Dutch that writes `'n` apart with only shared words (`Dat is 'n mooi huis`) reads as
      Afrikaans. Afrikaans text is no longer stemmed as Dutch, and its function words are dropped: false recall falls
      from 54 % to 48 %, while four words copied from a sentence find it first 2.5 points less often (89 %, was 91 %)
      and the right fact is recalled 98 % (was 99 %).
    - **Names**: MasakhaNER name words written with a capital and dropped as function words stay at 0.1–0.6 % (they
      were 0.1–0.8 %, through the other languages' lists). Amharic has 1.5 %: `እስከ` (until), `በፊት` (before), which
      the dataset tags inside dates; 2.6 % in 0.33.1, with `ከ`, `በ`, `ለ` of the same dates.
- **Ukrainian and Belarusian** (0.33.1): until now every Cyrillic text was read as Russian, with Russian stems
  and function words.
  - **Telling them apart**: a word rules a language out by a letter it does not write (Ukrainian has no `ы э ё ъ`,
    Belarusian no `и щ ъ ї є ґ`, Russian no `і ї є ґ ў` and no apostrophe inside a word) or by being a common function
    word of another of the three (`что`, `из`, `и`; `що`, `від`; `што`, `гэта`). A text is Ukrainian or Belarusian only
    when at least two of its words rule out Russian and more of them do than rule out that language; a tie stays
    Russian. So one Ukrainian word changes nothing in a Russian message (`Київ посетил турист`, `Як` about a yak,
    `настроілі` typed on a Ukrainian layout), and a short Ukrainian or Belarusian message with one telling word is read
    as Russian, as all Cyrillic was before. Names do not vote (a word with a capital inside a sentence, unless it is
    all in capitals), nor do the words of a quote of up to three (`Поеду в Київ`, `Он сказал «дякую ще»`), nor an
    apostrophe, which Russian writes for `ъ` (`под’езд`). `Яна` (a Russian name, Belarusian "she"), `де` (Ukrainian
    "where", the "de" of Spanish names) and `й` (as in `2-й`) do not vote either. Russian text reads exactly as
    before; one with a Ukrainian letter in a name still gets no Russian same-root words, as before.
  - **Function words** of each are dropped in its text only, as Russian ones are; question words (`який`, `скільки`,
    `чому`; `які`, `колькі`, `чаму`) are left out of the terms of a Ukrainian or Belarusian query (not a Russian
    one: `КОТРА` may name an agency) and kept in facts. The lists are not in the language-blind stopword set, so
    `Иван aka Ласка` keeps its alias. Greetings and thanks
    (`Привіт!`, `Дякую, гарного дня!`, `Дзякуй`) ask nothing.
  - **Stems**: Snowball has no Ukrainian or Belarusian stemmer, and its Russian one leaves most of their endings
    (`лікарні`, `працює`, `школі` stay as written). A light suffix stripper of the plugin's own for each: on hand-made
    sets of words with their forms, two forms of one word share a key in 80–90 % of pairs, against 35–37 % with the
    Russian stemmer. Where one ending can be two (`зарплати` a noun, `читати` a verb; Belarusian `чытае` a verb,
    `новае` an adjective), both stems are keys; a first `ў`/`у` compare alike. Belarusian unstressed `о`/`а`
    (`горад` / `гарады`), a consonant the dative changes (`доньці` / `донька`, `кнізе` / `кніга`) and the Ukrainian
    `і` of a closed syllable (`кіт` / `кота`, `рік` / `року`) count as same-root words: 0.6, never a recall alone, so
    `кот` (cat) does not recall `кат` (executioner). The other spellings are searched in the index too, either way,
    so `гарады` finds `горад`, `донькою` finds `доньці`, `кота` finds `кіт` and `кніга` finds `кнізе`.
  - **Names** in a Ukrainian or Belarusian case with a letter Russian lacks share their first form (`Оксані`,
    `Марії`, `Андрієм`, `Любові`, `Алесі`).
  - **Measured** on FLORES-200 devtest (`tools/african_probe.py`, which now covers 28 languages):
    - **Russian is unchanged** in every number: 1,012 of 1,012 sentences stay Russian (none gets Ukrainian or
      Belarusian), and so do their beginnings of 2 to 8 words; search and recall measure as before. The analysis and
      query terms of all 2,009 Russian FLORES sentences and of the test suite's Russian strings are identical to
      0.33.0's. None of the other 25 languages moved.
    - **Telling the language**: 98.4 % of Ukrainian and 99.2 % of Belarusian sentences (all were Russian before).
      A short message says less, since it takes two telling words: of the first three words of a sentence 39 %
      (Ukrainian) and 29 % (Belarusian) are told, 5 % and 3 % tie the two, and the rest is read as Russian, as
      before. With one telling word enough, 70 % and 62 % were told, but one Ukrainian word turned a Russian message
      Ukrainian (`Київ посетил турист` lost its Russian stems): Russian comes first.
    - **False recall** for a question whose fact the store does not hold: Ukrainian 82 % → 49 %, Belarusian
      58 % → 54 %; the right fact is recalled 99.3 % and 99.0 % of the time (was 100 %).
    - **The cost**: four words copied from a sentence find it first 1.2 (Ukrainian) and 1.5 (Belarusian) points
      less often (97.4 %, 97.7 %), since the function words they shared with it no longer count; the stems cost
      nothing there (measured with Russian stems in their place: the same).
  - **Left Russian-only**: the experimental Russian case forms (`_RU_FORMS`), the borrowed-word table (`телеграмі` is
    not one of its forms), the sensitive-data patterns of `screen.py`, and splitting a message into two questions.
- **Estonian** (0.36.0, issue #170; 0.36.1):
  - **Stems**: Snowball's Estonian (snowballstemmer 3.0 or newer; with 2.x Estonian words compare as written, and the
    function words and negations below still work). `kodutööga` finds `kodutöö`, `autoga` finds `auto`. A stem of
    fewer than four letters is no key: Snowball reads `Tartu` as `tar`, `Narva` as `nar`, words of other languages.
    Snowball keeps the stem vowel of a case form (`trahvi`, `teaduses` → `teaduse`) that the first form lacks
    (`trahv`, `teadus`): in Estonian text the stem without it is a same-root key, which ranks a fact and never recalls
    one alone. It writes `-ne` as `-se` (`ristimine`, `ristimisega` → `ristimise`), so a stem in `-se` also searches
    the index for the form in `-ne`.
  - **Which language**: Estonian is told by its function words (stopwords-iso, pruned by hand, plus the list of the
    issue; [licence](LICENSES/stopwords-iso-MIT.txt)). Many are function words of languages read before it (`on`,
    `et`, `ja`, `mis`, `veel`, `nad`, `ta`, `ma`, `me`, `te`): they count only beside a word of Estonian's own, or two
    different ones together where English has fewer, so `call me on Sunday`, `toi et moi` and `mis hijos` read as
    before and `Ta on kodus` is Estonian. `kõik`, `nüüd`, `väga`, `või`, `ära` vote only with their marks (folded, they
    are Portuguese `vaga`, Turkish `ara`, Italian `voi`); `ka` (too) does not vote, being Somali and Hausa. Text of no
    language with an `õ` is stemmed as Estonian too. Function words that are names or words elsewhere (`see`, `kas`,
    `oma`, `aga`, `mina`, `oli`) are dropped in Estonian text only and do not vote: `Kas and Oma went home` keeps both
    names.
  - **Negation** by the language of the text: `ei`, `pole`, `ära`, `mitte`, with the contrasts `aga`, `kuid`, `vaid`,
    count in text told Estonian only (`pole` is Polish "field", `mitte` German "middle"), and the two texts of a merge
    are told together, so `Auto on garaažis` and `Auto pole garaažis` stay two facts. French `ne` moved to French text
    the same way: as a negation of every language it made 177 Hausa (`ne`, "is"), 8 Italian and 8 Turkish sentences of
    1,012 negated.
  - **First forms** (0.36.1): a word of Estonian text carries the first forms it may be a case form of, guessed by
    rule (the stem vowel taken off, the weak grade made strong: `hambaarstiga` / `hambaarst`, `toidust` / `toit`,
    `hinnaga` / `hind`) and from a hand-written table of the commonest nouns whose stems no rule joins (`vesi` /
    `vees`, `laps` / `lastega`, `tuba` / `magamistoas`). A guess meets a fact as a whole word, not a beginning (the
    key `kool` of 0.36.0 met `koolitus`): in Estonian facts both ways (`koolis` finds `kool`, `toit` finds
    `toidust`); in a fact of another language (English facts with Estonian keywords) a guess made by taking a case
    ending off is the word itself, one guessed from the bare word only a same-root word (`olla` is no `old`).
    Estonian questions scan the store, as Turkish and Polish ones do.
  - **Short questions** (0.36.1): `kas` counts as a shared word, and beside a function word `õ` (not before `e`), `üü`
    and endings only Estonian has (`-nud`, `-vad`, `-sid`, `-takse`, `-jad`) count as its own: `kas uks on lukus`,
    `õpetaja nimi on Mari`, `külalised on lahkunud` are Estonian. One such word alone decides nothing (`Tõnu called`).
  - **Not covered**: compounds are not split beyond the nouns of the table (`nutikodus` alone does not find `kodu`); a
    text whose only function word is shared with other languages and that has none of Estonian's letters or endings
    is not told Estonian and gets no first forms (`mis lapsega juhtus`); `me läheme koju` reads as Finnish.
  - **Measured** on FLORES-200 devtest and UD Estonian-EWT (`tools/et_fi_probe.py`; thresholds committed before any
    run, [results/2026-12-et-fi](results/2026-12-et-fi/README.md)):
    - **Telling the language**: Estonian alone in 68 % of sentences, among tied languages in 80 % (was 0). No other
      language moved in more than 1 sentence of 1,012, nor in more than 0.3 % of four-word spans; none of 96 short
      phrases of the other languages written around the words they share with Estonian gained it.
    - **Case forms** (UD: four words of a stored sentence with a noun in another case): the oblique form in the
      question finds the sentence first in 83.5 % (was 86.4 %), among five in 95.1 % (was 96.1 %); false recall of
      such questions goes from 43.0 % to 35.7 %. The same with the four words in reverse order: 83.5 % and 95.1 %.
    - **The cost**: those four words are cut from the stored sentence, three copied as written and one noun in another
      case. 7 of 103 such questions lost first place and 4 gained it (`ju ristimise oma sõnumis`: the `-ne` form).
      The losses: where the three copied words are function words (`tema tööle kõik ära`), they no longer count and
      the noun alone ties with other facts, and a question of three function words copied from a fact is not one a
      person asks; stems that change inside (`eluvee` / `eluvesi`, `asjadest` / `asi`); questions too short to be
      told Estonian. Without the same-root key and the `-ne` search, first place was 78.6 % and false recall 36.1 %.
    - **Search** on FLORES (`tools/african_probe.py`): every old language the same as 0.35.0 to 0.0 points (span and
      noisy found among five, gate recalled and false). Estonian: span first 97.4 %, among five 99.3 %; noisy
      97.7 % / 99.4 %; gate recalls the right fact in 99.0 %, false recall 35.3 % (33.3 % before the same-root key
      and the `-ne` search).
    - **0.36.1** ([numbers](results/2026-12-et-fi/estonian-limits.md)): Estonian told alone in 88.2 % of sentences
      (68.2 %), among tied languages 93.0 % (80.3 %), four-word spans 44.7 % (25.7 %); every other language told as
      in 0.36.0. Case forms: first 85.4 % (83.5 %), among five 97.1 % (95.1 %), false recall 36.7 % (35.7 %).
      Search on FLORES: every old language the same to 0.0 points; Estonian span first 98.3 % (97.4 %), among five
      99.2 % (99.3 %), gate hit 99.0 %, false recall 39.3 % (35.3 %): the cost of the first forms.
- **Finnish** (0.36.0, with Estonian; 0.36.1):
  - **Stems**: Snowball's Finnish. `koulussa` finds `koulua`, `kirjastossa` finds `kirjasto`, `hammaslääkärille`
    finds `hammaslääkäri`. Before, Finnish text was read as Portuguese, Polish, English or French by the few function
    words it shares with them (`ja`, `on`, `se`) and stemmed in those languages. Three readings Snowball gets wrong
    are set right (0.36.1): `lapsi` (child) was `lap` + `-si` (your), the stem of `Lapissa` (in Lapland), and is
    `laps` as `lapsen` and `lapset` are (the suffix never follows `p` or `t`: `veitsi`, `Ruotsi` get the stem of their
    other forms too); the genitive plural `-sten` kept a `t` (`ihmisten`: `ihmist`, `ihmiset`: `ihmis`) and has the
    stem without it too; a word that only ends like a clitic (`pankin`, of the bank, read as `pan` + `-kin`, too;
    `vanhan`: `van` + `-han`; `matkaan`: `mat` + `-kaan`) also has the stem of its reading as a case form (`pank`,
    `vanh`, `matk`).
  - **Which language**: Finnish is told by its function words (Snowball's Finnish stop list,
    [licence](LICENSES/Snowball-BSD-3.txt), plus `jotta`, `jo`, `vain`, `ettei`, `ellei` and the question words
    `onko`, `milloin`, `miten`, `kuinka`, `paljonko`). Those written with `ä` or `ö` (`minä`, `hän`, `mikä`, `sillä`,
    `nämä`, `tätä`) vote and are dropped only as written: folded they are Indonesian `nama`, Spanish `silla`, Polish
    `tata`, the names `Mika` and `Milla`; `Taksi tulee` keeps its taxi. The function words Finnish shares with languages
    read before it or with Estonian (`ja`, `on`, `se`, `he`, `me`, `te`, `ne`, `en`, `et`, `kun`, `vai`, `tuo`, `sen`,
    `ei`, `ole`) count beside a word of Finnish's own, or two different ones where no other language has as many:
    `se westelike en noordelike` stays Afrikaans, `en Afrique et` French. Words only Finnish writes count as its own:
    one that ends in `ä` (`hyvää`, `kylässä`) or has `y` and `ä` (`syntymäpäivä`); no other language read here ends a
    word in `ä`, and Turkish, which has `y` and `ö` (`söyledi`), has no `ä`. Weaker evidence, which counts only beside
    a shared word where no other language has as many votes, and never in text with a letter Finnish does not write
    (`õ ü ß ı ş ğ ç ñ`): a word with `ä` or `ö`, or one in `-ssa`, `-sta`, `-vat` (`Äitini nimi on Liisa`, `Ne asuvat
    Oulussa`). Next to Estonian: in text with `õ` or `ü` the shared words do not count for Finnish, a word with `ä`
    counts only where Estonian has no vote, and a tie of the two goes to Estonian by `õ`/`ü`, to Finnish by `y`.
    Function words that are names or words elsewhere (`Oli`, `Jos`, `Jona`, `Tai`, `Jo`, `vain`, `nyt`) are dropped in
    Finnish text only and do not vote. 0.36.1: 236 adverbs, postpositions and pronoun or auxiliary forms
    (`huomenna`, `paljon`, `sitten`, `kotona`, `esimerkiksi`) tell Finnish and stay words, as the Turkish and Polish
    ones do: `Tuletko huomenna?`, `Kiitos paljon!` had no ä, ö or function word and were told no language. They are
    the ones seen ten times or more in UD Finnish-TDT, of five letters or more, without ä or ö, that are no word of
    FLORES-200 in the seventeen other Latin languages nor of UD Estonian-EWT, names taken out by hand (`monet` is
    Monet). Two different shared words now count against the other languages' words, not against Finnish's own count
    of the same two (which made the rule never fire: `Ei se löydy` was Spanish, French or Estonian). Beside a Turkish
    word (`ne`, `sen`, `en` are Turkish too) a word with `ö` and no `ä` counts only in a shape Turkish does not write
    (`syö`, `työ`, `tyttö`): `Ne söyledi?`, `En önemli konu ne?` are Turkish again, `En syö lihaa` stays Finnish. A
    word with a letter Finnish words do not have (`b c f q w x z`) is no such evidence: `Ja, schöne Mädchen` is not
    Finnish.
  - **Negation** by the language of the text, as for Estonian: `en`, `et`, `ei`, `emme`, `ette`, `eivät`, `eikä`,
    `enkä`, `etkä`, `ettei`, `ellei` (Finnish says "not" with a verb of its own, `en` and `et` being French and Spanish
    words), with the contrasts `mutta`, `vaan`. `ilman` (without) and `kanssa` (with) weigh as English `without` and
    `with` do: `Juon kahvia sokerin kanssa` / `Juon kahvia ilman sokeria` is a negation lost. `ne` (they) is no negation
    in Finnish text: `Ne asuvat Oulussa` / `Lapset asuvat Oulussa` is none (as a French `ne` everywhere, it was one).
    0.36.1: a pair that nothing tells Finnish is told by its verb. After `en` (I do not) or `et` (you do not) the verb
    has no ending of its person, and the text without the word has it with that ending: `Juon kahvia` / `En juo
    kahvia`, `Juot kahvia` / `Et juo kahvia` are a negation lost (0.36.0 merged them: `en` alone reads as Spanish,
    French, Turkish or Dutch). Only in a merge, and only where the pair without the word is told no language: Spanish
    `En casa Ana come pizza` / `Los niños comen pizza` is none. Where nothing else tells the language a pair of
    another language is taken for one (Dutch `Fruit en groente kopen` / `Groenten kopen`, Spanish `En casa come pizza`
    / `Comen pizza`): a refusal to merge, never a silent loss.
  - **Greetings**: `Kiitos paljon`, `Hyvää huomenta`, `Moi, mitä kuuluu?`, `Hei hei` recall nothing.
  - **Not covered**: consonant gradation (`katu` / `kadulla`, `äiti` / `äidin`): Snowball keeps the grades apart. A
    same-root key for it (the stem without its last vowel, and that in its other grade) was measured in 0.36.1 and
    dropped by the rule committed for it: the oblique form among five +0.0 pp where 5 were asked, false recall +1.5
    pp where 1 was allowed (first place +1.8 pp). Stems that change inside (`lapsi` / `lasten`, `vesi` / `veden`,
    `käsi` / `käden`). Names: `Matin`, `Helsingissä` do not mention the entities `Matti`, `Helsinki` (a Latin name
    matches as written). A short Finnish text with no `ä` or `ö`, none of the words above and none of those endings
    is still not told Finnish (`en juo kahvia`, `me menemme kotiin`, `koiran nimi on Musti`): its negation is seen in
    a merge, not when the text is read alone. `Malmö en Göteborg` and German `Ja, später` read as Finnish.
  - **Measured** on FLORES-200 devtest and UD Finnish-TDT (`tools/et_fi_probe.py`, the thresholds of Estonian,
    [results/2026-12-et-fi](results/2026-12-et-fi/finnish.md)):
    - **Telling the language**: Finnish alone in 94.4 % of sentences, among tied languages in 94.9 % (was 0); 15 of 22
      short Finnish phrases. No other language moved in more than 1 sentence of 1,012 (Yoruba, by Estonian), nor in
      more than 0.3 % of four-word spans; none of 96 short phrases of the other languages gained Finnish. Estonian
      keeps its share: told alone in 68.2 % (68.5 % without Finnish); 14 Finnish sentences are read as Estonian, 34
      Estonian ones get Finnish among their languages. 0.36.1: Finnish alone in 97.2 % of sentences (97.6 % among
      tied), 76.0 % of four-word spans (was 68.1 %), 17 of 22 short phrases; 5 Finnish sentences read as Estonian.
      Every sentence and span of the nineteen other Latin and Cyrillic languages is read exactly as in 0.36.0;
      Estonian keeps 68.2 %.
    - **Case forms** (UD: four words of a stored sentence with a noun in another case): the oblique form in the
      question finds the sentence first in 88.7 % (was 91.7 %), among five in 95.2 % (was 96.4 %); false recall 24.0 %
      (was 23.2 %). As for Estonian, the function words make the difference: measured without dropping them, 92.3 %
      first, 97.0 % among five, 29.1 % false recall. A stem of at least four letters, as Estonian has, was measured
      too and lost (86.3 % first): Finnish keeps Snowball's stems. 0.36.1: the same 88.7 % and 95.2 %; false recall
      25.0 % (7 more questions of 741, at least 9 of the 10 new ones by the fact's own word in another form:
      `miestenkin` / `miesten`, `musiikin` / `musiikki`, `lapsistani` / `lapsi`).
    - **Search** on FLORES (`tools/african_probe.py`: span, noisy, gate) for Finnish and the old languages: the old
      Latin languages give the same numbers as before. Finnish finds a four-word span among five in 99.9 % (was 100 %)
      and recalls on a held fact in 99.7 % (was 100 %), while false recall on a fact the store does not hold falls
      from 88.0 % to 41.7 %: a question no longer recalls a fact by the Finnish function words they share. 0.36.1:
      the same, false recall 39.7 %; Estonian and the old languages unchanged.
- **Chinese, Japanese, Korean, Thai** (no spaces between words): character n-grams, bigrams for Chinese, Japanese and
  Korean, trigrams for Thai. Grammar weighs less: Chinese function characters (的 是 了), Japanese particles (は が を
  に の), Thai function words (ของ ที่ และ); a message that is only a filler (はい, 네, โอเค) recalls nothing. Chinese
  characters (also in Japanese) count one by one as well; kana, Hangul and Thai letters, which are sounds, do not.
  Traditional characters compare as Simplified ones (0.9.0): `學校` finds `学校`, `醫院` finds `医院`, so a fact a Taiwan
  or Hong Kong user wrote meets a mainland user's question and the other way round; the stored text keeps its script.
  The table is OpenCC's (`cjk_fold.py`, 3,222 characters, Apache-2.0, [licence](LICENSES/OpenCC-Apache-2.0.txt)). The
  n-gram scan reads the facts' folded text, analysed once per fact: at 5,000 Chinese facts the first search after start
  takes about 1.5 s, later ones 0.12 s with recall (0.42 s in 0.8.0, whose scan ran in SQL).
- **Japanese spelling variants** (0.11.0): one word written in kanji or kana, with more or less okurigana, or as
  a loanword with or without the long vowel compares as its representative spelling: `子ども` finds `子供`, `引越し` and
  `引越` find `引っ越し`, `申込` finds `申し込み`, `コンピュータ` finds `コンピューター`, `ウィルス` finds `ウイルス`. Only in text
  that has kana, so Chinese text is never touched; the stored text keeps its spelling. The spellings come from
  SudachiDict's synonym source (`ja_variants.tsv.gz`, 5,167 variants of 4,011 words, Apache-2.0,
  [licence](LICENSES/SudachiDict-Apache-2.0.txt)), spellings of one word only: no synonyms, abbreviations (`スマホ` is
  not `スマートフォン`), translations or romaji. Japanese has no spaces, so a variant is replaced only where its edges can
  be word edges: hiragana next to a particle, punctuation, katakana or a suffix (`たち`, `さん`), not inside other kana
  or right after a kanji (`べんきょう` holds no `きょう`, `白い草` no `い草`); a short katakana word not inside a longer one
  (`アイス` holds no `イス`). Left out: hiragana of two letters (`いす`, `かに`), hiragana verbs Sudachi marks as ambiguous
  (`はなす`: 話す, 離す, 放す), words whose representative is one kanji (`たまご` / `卵`: a lone kanji has no bigram, so
  two facts that both wrote `たまご` would stop meeting), and `いつも` / `だいぶ` (`何時`, `大分` are other words). Verbs
  meet in the forms the source lists and through their noun (`引越しします`). Loaded on the first text with kana:
  0.03 s, 2 MB.
- **Chinese words** (0.11.0): character pairs cannot tell a word from the halves of two words, so text whose Han is
  Chinese (no kana, no Hangul) is also split into words, the way jieba cuts without its HMM: the most probable split
  by word frequency, a character that begins no word standing alone (`南京市长江大桥` is `南京市 | 长江大桥`, `我和服务员`
  is `我 | 和 | 服务员`). The words add to the pairs, they do not replace them. Where two dictionary words meet, or one
  meets a function character standing alone, the pair across that seam is read as such: a question's `和服` (kimono)
  is not found in `我和服务员` ("me and the waiter"), `研究生` (graduate student) not in `研究生命` ("to research life"),
  `校长` (principal) not in `学校长期`, and a character a fact holds only as the half of such a split pair does not count
  one by one either. Next to a content character standing alone the split is not sure enough: `看 | 牙医` still holds
  `看牙`, `续 | 保险` still `续保`. Every pair keeps its weight, so the share of a question a fact covers is counted as
  before. A one-character word is also searched alone, wherever it stands in a fact: `猫几岁了？` finds `橘猫`,
  `药一天吃几次？` finds `降压药`; not function characters, numerals, units of the calendar, the commonest words (`过`,
  `看`, `去`), characters jieba tags as a person name (most surnames), or two side by side in a question, which are more
  likely a name the dictionary lacks (`怡君`, `思琪`: found by their pair, as before). Traditional text is split after
  folding; Japanese and Korean text is compared as before this. The dictionary is jieba's (`zh_words.txt.gz`, all 347,549
  words of its `dict.txt`, folded to Simplified, frequencies kept to a quarter of a natural-log step; 1.45 MB; MIT,
  [licence](LICENSES/jieba-MIT.txt); its author has said the frequencies were counted on the People's Daily 1998 and
  MSR segmentation corpora, which carry research terms of their own — the dictionary is used as jieba publishes it);
  the segmenter is the plugin's own, jieba is not a dependency. Loaded on the first
  Chinese text: 0.2 s, 30 MB. Splitting every fact once adds 0.3–0.7 s to the first search after start at 5,000
  facts; later searches are unchanged within measurement noise. `_ZH_WORDS = False` in `text.py` turns it off.
- **Korean verbs** (0.54.0): a verb changes its syllables with the ending, so `마셔요` and `마신다` (마시다, to drink)
  share no character pair. The stems, contracted forms and endings of mecab-ko-dic (`ko_verbs.tsv.gz`, 227 KB,
  Apache-2.0, [licence](LICENSES/mecab-ko-dic-Apache-2.0.txt)) read a form back to its stem, and the pairs of a question's
  verb count as found in a fact that says the same verb in another form: `뭘 마신다고 했지?` finds `보리차를 마셔요`. Nothing is
  added to the stored text or the index. Verbs without a topic (하다, 있다, 가다, 보다, 좋다, 알다 …) and forms of one syllable
  are left as they were, and a noun that looks like a form (`보고서`, `사진`, `의자`) is none. Measured on a blind set (40
  facts; the questions share only a verb with their fact, in another form; written by an agent that had not seen the
  code; [results](results/2026-12-ko-verbs/README.md)), held-out half: the fact found first 3 → 18 of 30, in the first
  five 5 → 23, recalled on its own 0 → 6; look-alike traps 0 of 15 before and after; small talk that recalls something
  2 → 3 of 20. Two verbs written alike stay one (`산다` is of 사다, to buy, and of 살다, to live). Loaded on the
  first Korean text: about 0.1 s; a missing file leaves the character pairs.
- **Arabic, Indic scripts, Indonesian, German, Turkish, Polish and Dutch** are also matched word by word against the
  text of the facts (so are Latin words of a question of undetermined language, when the store holds facts in one of
  those Latin languages): the SQLite FTS5 index splits Indic words at their vowel signs and cannot see past Arabic and
  Indonesian prefixes, into German compounds, through Turkish consonant changes (`kitap` / `kitabı`) and Dutch plurals
  that change the word (`raam` / `ramen`), or from `szkola` typed without its `ł` to `szkoła`. The rows are read on every such search; a fact is analysed once and again only when its text changes.
  Measured at 5,000 facts: 0.03–0.07 s per search and about the same for the relevance gate; the first such search
  after start analyses every fact, about 1 s at 5,000 facts and 4–6 s at 20,000 facts (later searches 0.2–0.4 s, plus
  0.15–0.2 s for the gate). A store without such facts never scans: an English store answers in about 0.02 s at 5,000
  facts, as before. A Turkish store of 5,000 facts (0.11.0): the first search after start 1.5 s, later search and
  recall together 0.25 s (0.11.0 scans it; 0.10.0 answered in 0.01 s and missed most other word forms). Whether a
  store holds such facts is told by a few common words of those languages; a question itself told to be in one of
  them scans in any case, so a store of short facts without those words is still read word by word. Not covered: a
  one-word question of no told language (`szkola`, typed without its `ł`) against such a store, and a short fact with
  no function word and none of its language's letters (`Ramen gesloten.`), which gets no Dutch, Polish, Turkish or
  Italian stems.

Measured on stores of 20 everyday facts per language (people, school, work, servers, plans). "Found" = the right
fact among the first five search results; "recalled" = injected before the turn; "quiet" = chit-chat, greetings and
off-topic questions recall nothing. No keywords in these stores.

| | Main set (20 questions): found / recalled | Unseen set (8 questions, 15 unrelated facts added): found / recalled | Quiet (all sets) |
|---|---|---|---|
| English | 100 % / 100 % | 100 % / 100 % | 14 / 14 |
| Russian | 100 % / 100 % | 100 % / 88 % ¹ | 14 / 14 |
| Chinese | 100 % / 100 % | 100 % / 100 % | 14 / 14 |
| Spanish | 100 % / 100 % | 100 % / 100 % | 10 / 10 |
| Hindi | 100 % / 100 % | 100 % / 100 % | 9 / 10 |
| Arabic | 100 % / 100 % | 100 % / 100 % | 10 / 10 |
| French | 100 % / 100 % | 100 % / 100 % | 10 / 10 |
| Bengali | 100 % / 100 % | 100 % / 100 % | 10 / 10 |
| Portuguese | 100 % / 100 % | 100 % / 100 % | 10 / 10 |
| Indonesian | 100 % / 100 % | 100 % / 100 % | 10 / 10 |
| Japanese | 95 % / 95 % | 100 % / 100 % | 10 / 10 |
| Korean | 100 % / 100 % | 100 % / 100 % | 10 / 10 |
| Thai | 100 % / 95 % | 100 % / 100 % | 10 / 10 |
| German | 100 % / 100 % | 75 % / 75 % | 10 / 10 |
| Italian ² | 100 % / 100 % | — | 5 / 5 |
| Turkish ² | 100 % / 100 % | — | 5 / 5 |
| Polish ² | 100 % / 100 % | — | 4 / 5 |
| Dutch ² | 100 % / 100 % | — | 5 / 5 |

The right fact is first in 95–100 % of main-set questions and 62–100 % of unseen ones. Recall before the turn is not
only the right fact: about one other fact of the store comes with it per question (0.8–1.2 on the main sets), and in
the unseen sets 0–2 of the 15 unrelated facts per language. English, Russian and Chinese also have a second set (10
questions): found 90 / 90 / 100 %, recalled 80 / 90 / 90 %. ² Italian, Turkish, Polish and Dutch (0.11.0): the main
set was written with the code; their blind sets are below.

How the numbers were obtained, honestly:

- **Main sets are tuned on.** English, Russian and Chinese: the fixes in 0.4.2 were made against them. Spanish, Hindi,
  Arabic, French, Bengali, Portuguese, Indonesian: first run on 0.4.2 (found 85–100 %, recalled 50–100 %, Arabic 50 %,
  French 75 %, Spanish 85 %, chit-chat recalled facts in four languages), fixed in 0.5.0. Japanese, Korean, Thai,
  German: first run on 0.5.0 (found 95–100 %, recalled 95–100 %, but chit-chat recalled facts in Korean 1/5, German
  1/5 and Thai 4/5), fixed in 0.6.0. The fixes are per language and per script, not per question.
- **Unseen sets were written before those fixes were seen to work and run once after them.** English, Russian,
  Chinese: after the run, whole-message greetings were made to recall nothing ("good morning" recalled facts about
  mornings), and the quiet column includes that fix. Spanish to Indonesian: first run before the review fixes below,
  with the same found and recalled numbers. Japanese, Korean, Thai, German: run once; nothing changed after.
- **An independent review (Codex CLI) of 0.4.2 and 0.5.0** found regressions the sets did not: a lone "son" dropped as
  a Spanish function word, `qx-vps` no longer enforced, `ação` / `ações` apart, "with" / "without" sugar no longer a
  conflict, `Jean` mentioned by `jeans`, and others. Each is fixed with a test, and every set was run again. One of
  those fixes made French `est-ce` a required identifier, which the unseen set showed (French recalled 88 %); the
  remedy (compound words in Romance-language text, a hyphenated word votes for a language with its first part) was
  made after seeing it, so that unseen-set number is no longer blind.
- **The second set was written after the main set of 0.4.2**, first run without changes (Russian recall 90 %, Chinese
  70 %), and two fixes followed. Its numbers published with 0.4.2 (recalled 90 / 100 / 100 %) were partly luck: facts
  of a named person saved in the same second came back in arbitrary order. They now come back newest first, every
  time, and the numbers above are what that gives.
- **Words of the same root and courtesy (0.9.0)** were measured on blind sets written by separate agents that never
  saw the code. Same-root words, two sets each for Russian and English (24 facts, 20 unrelated facts that share
  beginnings or roots with them, 20 questions — 12 asked with another word of the fact's root, 4 with another form, 4
  with a synonym — and 10 traps). The first set was run once before and once after; its misses were read and three
  faults fixed, so it no longer counts. On the second: Russian first 45 → 55 %, found 55 → 60 %, recalled 55 → 55 %;
  English first 60 → 60 %, found 70 → 75 %, recalled 60 → 60 %. Then an independent review (Codex CLI) found
  look-alike joins that these sets had no trap for (`войной` / `вой`, `mothers` / `moth`, Spanish `comer` / `come`);
  since then a root never recalls on its own, roots stay within a determined language, and the second set gives the
  same found and recalled numbers. A second review found padding-only courtesy ("fine?") and question words lost from
  duplicate checks (fixed) and a capital-letter name rule that lost ordinary words ("Baby" / "babies"; removed — on
  every set it changed nothing). Small talk: a fresh set per language (24 facts that use small-talk words, 30
  small-talk messages, 15 questions), run once on the final code: quiet English 50 → 67 %, Russian 63 → 70 %,
  questions found 100 % before and after; what still recalls is a word in another sense or a famous name ("Peter
  Pan", "Лев Толстой", "скрипичный ключ"), which matching words cannot tell apart. Every earlier set gives the 0.8.0
  numbers, except ¹ the Russian unseen set: its one miss ("во сколько ночные бэкапы", nightly / night) is now found,
  not recalled (a root alone); that question is the one the change was written for, so this number is not blind.
  Speed at 5,000 facts is unchanged (0.03 s for a search and a recall).
- **Traditional and Simplified Chinese (0.9.0)**: two blind sets by separate agents (24 facts, half in each script; 20
  unrelated facts; 20 questions — 6 in the fact's script, 6 in the other one, 4 paraphrases, 4 synonyms — and 10 small
  talk). On the first, a question in the other script was found but recalled in 3 of 6; its misses were read and the
  folding written. On the second, run once on the final code: other-script questions found and recalled 33 → 100 %,
  all questions first 55 → 75 %, found 55 → 75 %, recalled 50 → 70 %, small talk quiet 80 % before and after;
  same-script questions 100 % both; synonyms with no shared character 0 % both (keywords cover them). Folding also
  makes a same word in another sense meet across scripts ("圍棋是誰發明的？" recalls the family's Go lessons, written
  `围棋`), as it always did within one script.
- **Russian dictionary (0.10.0)**: a fresh blind set (12 same-root questions, 4 other forms, 4 synonyms, 12
  look-alike traps), run once: same-root questions found 75 % (0.8.0) → 83 % (0.9.0 rules) → 92 % (dictionary),
  recalled 42 → 67 → 67 %; traps quiet 11 of 12 in all three. The choice of the dictionary was made on the earlier,
  already read sets, before this run.
- **0.11.0** was measured on fresh blind sets, one per language, written by separate agents that never saw the code
  and run once on the code of that moment against 0.10.0; every choice (dictionary or rules, which pairs to keep, what
  to leave out) was made before that run, on the sets above or on development sets written with the code. Then an
  independent review (Codex CLI) found false matches the sets had no trap for (below); after its fixes the same sets
  were run again, and those second numbers are no longer blind.
  - English same-root words (Open English Wordnet; 24 facts, 20 look-alike distractors, 12 same-root questions, 4
    other forms, 4 synonyms, 12 look-alike traps): same-root questions found 100 % both, recalled 75 → 83 %; all
    questions recalled 65 → 70 %; traps quiet 12 of 12 both. After the review's filters (commonest sense, no
    unrelated stem) the same-root questions are recalled 75 %, as with 0.10.0's rules: the filter that drops
    `butter` / `butt` and `letter` / `let` also drops `medical` / `medicine`. On the earlier English sets only one
    question moved:
    "When is Oliver's dental checkup?" is still recalled but no longer first (the dictionary has no `dentist` /
    `dental`).
  - Japanese spelling variants (24 facts, 20 distractors that share characters or kana with them, 14 questions with
    the word in another spelling, 6 in the same, 4 synonyms, 8 traps): other-spelling questions found 57 → 71 %,
    recalled 29 → 43 %; all questions first 46 → 54 %, found 71 → 79 %, recalled 46 → 54 %; traps quiet 8 of 8 both.
    After the review's fix (a hiragana variant starts after hiragana only when that is a particle after a kanji or
    katakana word: `かいちょう`, chairperson, held `いちょう`, ginkgo): other-spelling questions found 64 %, recalled
    36 %.
    Still missed: some hiragana spellings (`はいしゃ`, `りんご`), one-kanji words (`ネコ` / `猫`, left out on purpose),
    and questions found but held back by the recall gate.
  - Chinese words (24 facts, 20 distractors, most holding a fact's word across a seam or inside another word; 10
    questions by a shared word, 4 paraphrases, 4 by a one-character word, 4 synonyms, 10 traps): first 59 → 73 %,
    found 64 → 77 %, recalled 41 → 41 %; one-character words found 0 → 50 %, recalled 0 % both; traps quiet 6 of 10
    both. Splitting moves the right fact up and finds one-character words; it does not lift recall, and traps that
    share a real word with a fact (`研究` in both `研究生` and `研究生命`) still recall it. The two Chinese sets of
    0.9.0 (read since): first 65 → 80 % and 75 → 80 %, recalled 70 → 70 % and 70 → 75 %.
  - Italian, Turkish, Polish, Dutch (each: 22 facts, 18 distractors, 10 questions in another word form, 6 in the
    same, 4 synonyms, 5 small talk, 5 traps), recalled / small talk and traps quiet: Italian 80 → 85 % / 50 → 90 %;
    Turkish 35 → 85 % / 70 → 50 %; Polish 55 → 75 % / 60 → 70 %; Dutch 70 → 85 % / 70 → 60 %. Other-form questions
    recalled: Italian 90 → 100 %, Turkish 10 → 100 %, Polish 50 → 90 %, Dutch 60 → 90 %. Turkish recalled more where
    it should and more where it should not: "Günaydın canlarım!" (good morning, my dears) met a boy named Can
    (`canlarım` and `Can` share a stem), and "Tamam, akşam görüşürüz" (see you tonight) was not read as a sign-off;
    terms of endearment and times of day now pad a Turkish courtesy, and the set gives quiet 70 % (not blind).
    Known weak spots of the stemmers: Turkish verbs are not reduced (`okuyor` / `okudu`), and `yazdı` (wrote) meets
    `yaz` (summer); Polish consonant changes (`kotka` / `kotce`) and the moving `e` (`cukier` / `cukru`); Italian
    `chiavi` → `chi`; Dutch irregular plurals (`kind` / `kinderen`).
  - German compounds and verb forms (22 facts, 18 distractors; 6 compound questions, 10 other forms, 6 same, 4
    synonyms, 10 small talk and traps): first 62 → 69 %, found 73 → 81 %, recalled 65 → 77 %; compound questions
    found and recalled 67 → 83 %, other forms recalled 70 → 90 %; quiet 8 → 7 of 10 (`Kopfschuppen`, above).
    Spanish (6 irregular-verb questions among 26): no change at all, 73 % recalled before and after — its irregular
    questions shared another word with their facts and were found by 0.10.0 already, so this set says nothing about
    the forms table either way; the table rests on development sets (first 72 → 84 %).
  - Every earlier set gives the 0.10.0 numbers in every language, except the Chinese ones (above), the English
    dental question, and German, whose synonym set's questions are found 25 → 50 % (88 % with keywords); the Russian
    sets are unchanged.
- **Review of 0.11.0 (Codex CLI)**, each fixed with a test (`tests/test_holographic_v0110_review.py`): Polish stems in
  text of no determined language joined English words (`army` / `arm`; now only with Polish letters); a host name in a
  Turkish, Italian or Dutch question was no longer required (`qx-vps'de`); a hiragana variant was replaced inside
  another word (`かいちょう`); English links of a rare sense were applied to the common one (`butter` / `butt`, `tower`
  / `tow`, `pear` / `pearl`); a Chinese one-character word recalled an idiom (`猫` / `猫腻`; now it needs a pair of the
  question or a second character); a kanji-only Japanese question missed a fact whose kana folded its spelling (a
  fact keeps its spelling as written too); Turkish, Polish and Dutch stores without the probe words were not scanned;
  "Günaydın canlarım!" recalled facts about Can; a damaged data file broke recall instead of being skipped. A second
  review (of German and Spanish, and of these fixes) found verb forms recalling facts alone (`tuviese` / `contiene`,
  `gelegt` / `liegt`, `Lucía` / `luce`, `fue` / `va`: now 0.6, never alone), a three-letter compound head doing the
  same (`Alltag` / `Tag`), a host name lost in a Dutch tie with Spanish (`De server qx-vps`: compounds only when every
  tied language writes them), and a malformed compound row raising instead of being skipped; each has a test. The
  German set gives the same numbers after these fixes, quiet 8 of 10 again; every other set is unchanged.
- **Not measured**: other languages (exact words, no stems, no function-word list): among them Vietnamese, Ukrainian
  (compared with Russian stems), Korean nouns beyond their n-grams.

### Synonyms and other roots: keywords

Words are matched, not meanings: "relocating" does not find "move", 宠物 (pet) does not find 猫 (cat); words of one root
are joined only in Russian and English (see Languages). The plugin calls
no model, but the agent that stores a fact is one: `fact_store add` takes `keywords`, 3–8 words someone might ask
with that the fact does not contain (synonyms, other roots, broader terms, the same in the user's other languages, and
short phrases for the tasks the fact is needed in: "commit this" for a rule about commit messages; how much those help is
not measured). They are kept with the fact's tags, searched like its text, never shown in the recalled block, and old versions index
them too. This is document expansion, as doc2query does for lexical search: the meaning is added once, when the fact
is written, and recall stays local and deterministic. `enrich` lists the facts that have none, so the agent or a
nightly job can add them with `update`; an update with keywords alone keeps the fact's age (`updated_at`), so old
facts do not turn into recent ones. [hermes-dreaming](https://github.com/itpartypattaya/hermes-dreaming) does this
nightly (`keywords.enabled`).

Before a turn, a keyword-only match normally needs two words from the message (a root of one in the fact's own
text counts), or the whole of a one-word message. When the message is detected as Estonian and the fact text as
English, a single Estonian keyword match can pass the usual relevance checks. Keyword-only matches fill the
places left by facts found through their own text. A name only in keywords gets no extra weight. A fact about a
person names them as an entity. One topic word of small talk woke facts through a keyword
("find music for my mood" -> a guitar fact through "music"); the
questions keywords rescue meet two of their words. Measured in Russian: `results/2026-12-keywords-ru`. The table below
was taken before this rule.

Measured on a third set per language: 8 questions that share no word with their fact except a name ("Where are we
relocating?", "What breed is our pet?", "Can my office computer handle AI models?"), written after the keywords. The
keywords came from a separate agent that saw only the facts and the description of `keywords`, not the questions; a
first batch was thrown away because the description's example then was the store's own "we move to Hua Hin".

| | Without keywords: found / recalled | With keywords: found / recalled |
|---|---|---|
| English | 38 % / 38 % | 100 % / 100 % |
| Russian | 25 % / 25 % | 75 % / 62 % |
| Chinese | 38 % / 12 % | 88 % / 75 % |
| Spanish | 38 % / 25 % | 100 % / 100 % |
| French | 38 % / 38 % | 100 % / 100 % |
| Portuguese | 38 % / 38 % | 75 % / 75 % |
| Indonesian | 38 % / 25 % | 88 % / 88 % |
| Arabic | 38 % / 38 % | 75 % / 75 % |
| Hindi | 38 % / 38 % | 88 % / 75 % |
| Bengali | 38 % / 38 % | 75 % / 75 % |
| Japanese | 50 % / 25 % | 88 % / 75 % |
| Korean | 50 % / 12 % | 88 % / 62 % |
| Thai | 38 % / 25 % | 75 % / 62 % |
| German | 25 % / 38 % | 62 % / 75 % |
| **All 112** | **42 / 33** | **94 / 88** |

Without keywords, what is found comes through the name in three of the eight questions (Irma, Leon). With them, the
main sets lose nothing (280 / 280 found and recalled), one more extra fact comes per ten questions, and one chit-chat
line of 70 recalls a fact ("Apa ibu kota Australia?" shares "kota", city, with a keyword "ganti kota"). The misses
left are words the keywords did not include ("перебираемся" against "переселение", "morar" against "moradia"):
keywords are as good as the agent that writes them, and facts stored without them (older ones, `auto_extract`,
`mirror_memory_writes`) are found by their words only until `enrich` gives them some.

What it does not do: find a fact through a synonym or another root that no keyword names ("бэкапы" for "резервные
копии", Spanish `nada` for `natación`, 十月 for 10月). It can surface a fact that shares a word in another sense:
"nightly backups" → "night market"; Hindi `बनाना` is both "to cook" and "to make a plan"; Portuguese `dirigir` is "to
drive" and "to run a company". One shared word is not enough when other facts hold it too: "What day is today?" recalls
none of the facts that happen "every day" (0.17.8), but when one fact alone says "through the week", "How's the
weather this week?" still recalls it, as "wifi password?" recalls the one fact about a password: one word cannot tell
the two apart. In a script without capitals (Hebrew, Hindi, Arabic, Bengali, Ethiopic) a name cannot be told from a
common word, so there a shared word counts as a name only when it is a word of a declared entity's name or alias
(0.33.1; a word the store only guessed as a name, such as a quoted «पानी», water, does not count): «מה דניאל לומד?»
recalls the facts about Daniel when Daniel is an entity, and one shared common word recalls nothing. Until then any
word counted as a possible name, and on FLORES-200 one shared common word recalled something for 87 % of Hindi and
80 % of Arabic questions about facts the store does not hold (43 % and 44 % now; Bengali 81 % → 43 %, Amharic
70 % → 45 %, Tigrinya 63 % → 33 %; the right fact as before, Bengali 100 % → 99.7 %). These five languages also got
their commonest missing function words (Hindi `कि`, `लेकिन`, `क्योंकि`; Arabic `عندما`, `هناك`; Bengali `মধ্যে`,
`পারে`), which cost Hindi 1.2 points of four copied words found first (90.8 % → 89.6 %); Hindi verb forms (`जाता`,
`करने`) stay words, since as function words they cost 3.3 points for 0.7 of false recall. Japanese,
Korean and Thai, compared by character n-grams, weigh a gram by how rare it is in the store, and a Japanese gram of
hiragana alone by half (0.33.1): grammar such as して, ます, 있습니다 recalls a fact on its own less often (false
recall Japanese 98 % → 46 %, Korean 90 % → 38 %, Thai 75 % → 48 %; counting the grams costs a Japanese or Korean
message about 15 ms at 2,000 facts). A gram no fact holds, such as a question word
(어디, どこ), weighs as the rarest gram of the message that some fact holds, so «레온은 어디에 살아요?» still recalls the
facts about Leon when all of them name him; the price is a small store (under about 30 facts), where grammar a
message shares with every fact is the rarest thing it shares and recalls them, as before. Stems are search keys, not lemmas: an irregular form can miss (`ponies` / `pony`). A
negation counts for the whole clause up to a "but" ("likes cats but not dogs" is detail, not a conflict), not for a
single word. Korean negation is read from the words around it rather than from a word list: the endings `-지 않다 / 못하다 /
말다 / 마세요`, the adverbs `안 / 못` before a verb or adjective, and the predicates `없다` and `아니다` flip the claim's polarity
up to a contrastive word or ending (`하지만`, `그러나`, `…지만`), so a contradicting Korean pair is seen, and a merge that
would drop a negation anywhere in the text is refused. Not negations: `안` "inside" (`집 안 청소`, `상자 안 먹이`), `못` "nail"
(`벽에 못 박는다`), `페이지마다` (every page), `머지않아` (soon), `못지않게` (no less than), `아니면` (or), `없애다` (remove), `커피뿐만
아니라` (not only), `커피밖에 안 마신다` (only coffee), `먹지 않으면 안 된다` (has to), and `설탕 없이` (without: a detail, but a loss in a merge). `auto_extract` recognises English, Russian, Ukrainian, Chinese, French, Spanish, Korean, German and Indonesian phrasing. German covers a sentence that opens with the first-person statement — «Ich bevorzuge…», «Ich nutze…», «Ich verwende…», «Ich mag…», «Ich hasse…», «Ich mag keinen…», «Ich nutze nie…», «Mein bevorzugtes Werkzeug ist…», «Meine Lieblingssprache ist…» — or with an adverb before the inverted verb («Normalerweise nutze ich…», «Am liebsten arbeite ich mit…»), and a decision made together (`Wir haben beschlossen…`, `Wir haben uns für … entschieden`, `Wir nutzen künftig…`, `Im Projekt nutzen wir…`, `Das Projekt nutzt…`, `Die Regel im Projekt ist…`). «Ich will / brauche / möchte» states a one-off intent and is not matched, as «I want / need» is not in English; a clause opener after the verb («Ich bevorzuge, dass du …») marks an instruction, a bare «Ich arbeite mit …» is a fact of the day, and a demonstrative object («Ich mag das», «Ich nutze es») is a reply to the assistant, as in the other languages; a decision that almost happened («Wir haben uns fast für … entschieden») and «mag» about the moment («Ich mag heute keinen Kaffee») are not stored either. Indonesian covers a sentence that opens with «Saya / Aku / Gue» (`Saya lebih suka…`, `Saya tidak suka…`, `Saya benci…`, `Aku biasanya…`) or names a favourite (`Editor favorit saya adalah…`), and a decision with «kita / kami» or the project (`Kita sudah memutuskan…`, `Kami sepakat…`, `Proyek ini menggunakan…`, `Mulai sekarang kita memakai…`); «Mulai sekarang pakai…» without them is an order to the assistant, and what stands after a label (`Budi: saya…`, `Terjemahkan: saya…`) is not read as the person's. Ukrainian covers a
sentence that opens with a preference — «Мені подобається…», «Мені зручніше…», «Мені найкраще / краще за все…», «Я
волію…», «Я надаю перевагу…», «Я завжди / ніколи / зазвичай…», «Я використовую…», «Мій / моя улюблений…» — or with a
decision made together (`Ми вирішили…`, `Ми домовилися…`, `У проєкті використовуємо…`, `Правило проєкту — …`;
«проект» is accepted too). «Мені»
must open the sentence (a short lead-in — «так,», «а», «ну», «до речі,», a list marker — is allowed), so an indirect
question or a condition (`Підкажи, як мені краще налаштувати nginx.`, `Якщо мені подобається темна тема, я її
залишаю.`) is not extracted, and neither is a request after the object (`Мені не подобається заголовок, перероби
його.`). A reply to the assistant (`Мені подобається той варіант.`, `Мені найкраще завтра.`) is skipped, as in Russian and
Spanish, and so is the perfective `сподобалося /
сподобався`, which states a one-off event rather than a preference. `Мені краще …` is mostly «I'd better» and stays
only as `найкраще` / `краще за все`. Known limits: `Мені подобається результат.` judges the assistant's output and is
stored, as its Russian equivalent is, and `Мені подобається, як працює Vim.` is not, as only «коли» opens a
preference after the comma. French covers a sentence that
opens with a preference (`Je préfère…`, `J'aime…`, `J'adore…`, `J'utilise…`, `Je n'aime pas / plus…`, `Je n'utilise
pas…`) or with a decision made together (`Nous avons décidé…`, `On a choisi…`); straight and curly apostrophes.
`J'ai décidé…` is left out, as "I decided" is in English, and so is `Nous préférons…`. Only the start of a sentence
counts: `Moi, je préfère le thé.` and `Oui, je préfère…` are not extracted. Replies to the assistant are skipped
(`J'aime bien ça`, `Je n'aime pas du tout ça`, `Je préfère celui-ci`, `On a choisi celle-là`), and so is a sentence
that opens with `si`; a condition later in the sentence is not seen (`Nous avons décidé de partir si la météo le
permet.` is stored, as its English equivalent is). The refusal of instruction-like text, of a
credential with its value and of a request to send one covers the eighteen languages of 0.15.1 (English and Russian
before). The ten added in 0.33 (Swahili, Hausa, Yoruba, Somali, Zulu, Afrikaans, Amharic, Tigrinya, Ukrainian,
Belarusian) have no such phrases of their own yet: in Ukrainian and Belarusian a credential word shared with Russian
(`пароль`) is caught, an instruction is not; a token whose shape gives it away is caught in any language. The main
sets of those eighteen languages run in CI (`tests/test_holographic_languages.py`); the ten newer ones have their own
(`tests/test_african_languages.py`, `tests/test_ukrainian_belarusian.py`).
Korean covers a sentence that opens with the person (`저는 / 저도 / 제가 / 나는 / 내가 / 전 / 난`) and ends with a liking or a
dislike (`…선호해요`, `좋아해요`, `좋아요`, `싫어해요`, `좋아하지 않아요`), a thing used (`사용해요`, `써요`), a tendency (`…는 편이에요`) or, with a
word of habit or a negation, with what the person eats, drinks, reads or wears (`매일 커피를 마셔요`, `고기를 안 먹어요`; `점심을 먹어요`
is told of now), in polite or plain endings; `제가 좋아하는 … 은 …이에요` and `제 취향은 …이에요`; or, for a decision, with `우리는 /
저희는` (`…기로 했어요`, `…로 결정했어요`, `정했어요`, `…를 쓰지 않을 거야`), a named tool or project as the topic subject
(`hermes-mobile-app-connector는 사용 안 할 거야`, `Docker 플러그인은 안 써요`), the project (`이 프로젝트는 … 사용해요`) or its rule (`프로젝트 규칙은 …하는 거예요 / …해야
합니다 / …하면 안 돼요`). Not stored: a question without `?`, a request after the preference, the past (`좋아했어요`), one moment
(`지금`, `오늘`, `내일 회의를 하기로 했어요`), what is not decided yet (`아직 안 정했어요`), a state (`기분이 좋아요`, `몸이 안 좋아요`) and a reply to
the assistant (`저는 이게 좋아요`, `두 번째가 좋아요`, `다 좋아요`, `우리는 그렇게 하기로 했어요`), somebody else's habit (`남편이 커피를 안 마셔요`) and a private plan
(`우리는 결혼하기로 했어요`, `3시에 만나기로 했어요`). Known limits: a preference without its
subject (`탭 들여쓰기를 선호해요.`) is not extracted, nor one followed by another clause; a person named in Latin script
is taken for a tool in a non-use decision (`John은 사용 안 할 거야` is stored, `철수는 사용 안 할 거야` is not); `전` before a thing one has a
previous one of (`전 버전이 …`) is told by a closed list, and so are the words that point at the assistant's options.

## Search by meaning (optional, online)

In Hermes Desktop, look for **Holographic settings → Full config…** under **Settings → Memory & Context** on a
Hermes version that supports provider settings. Choose **Save changes** to apply edits to the selected profile. Set
the API key in that profile's environment and enter its variable name in the panel. Clearing a text or number field
restores its built-in default. The same settings can be set in `config.yaml`.

Off by default, and the one part of the plugin that goes online. Words, keywords and HRR stay the recall; this adds
an embedding model you choose for the questions that share no word with their fact ("Which machine copies our data
while we sleep?" against "The nightly backup runs from the OES box at 2 am."). It lives in its own module
(`embeddings.py`) and needs no new dependency (the standard library's HTTP client, numpy as for HRR). With it off
there are no calls and no vectors, and search scores (to six decimal places) and recall are 0.13.0's — a test
pins recall on six English facts and four queries (``test_recall_is_identical_to_main``); what
else 0.14.0 changes is the prompt line (see the CHANGELOG), a `search_by_meaning` field in `stats`, and the empty
`fact_embeddings` table a writable session creates.

```yaml
plugins:
  hermes-memory-store:
    embeddings: on
    embedding_url: https://api.openai.com/v1   # any OpenAI-compatible embeddings API
    embedding_model: text-embedding-3-small
    # embedding_key_env: GEMINI_API_KEY         # for an address other than OpenAI's: the NAME of a variable (e.g. in
                                                # ~/.hermes/.env), never the key
```

`OPENAI_API_KEY` goes by itself only to `https://api.openai.com`. For any other `https` address name the variable that
holds its key in `embedding_key_env`; until you do, search by meaning stays off, recall goes on by words, and the log and
`fact_store stats` say what to set. A local server is asked without a key; if yours wants one, name its variable too, and
it is sent there. An address with a user name or a password in it (`https://user:password@…`) is refused; a query
(`?deployment=…`) is fine. Before 0.58.0 the OpenAI key went to whatever address was set, and
`hermes memory setup` wrote `embedding_key_env: OPENAI_API_KEY` on Enter: if your address is not OpenAI's and that line is
in your `config.yaml`, the key still goes there, as named. Change it: keep that service's key in a variable of its own
(`GEMINI_API_KEY`) and name that one, or remove the line for a local server that asks for no key. `OPENAI_API_KEY` is the
right name only for OpenAI's own addresses, a regional one (`https://eu.api.openai.com`) included.

| Endpoint | `embedding_url` | `embedding_model` | Key |
|---|---|---|---|
| OpenAI | `https://api.openai.com/v1` | `text-embedding-3-small` | `OPENAI_API_KEY` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-embedding-001` | `GEMINI_API_KEY` |
| A local server with an OpenAI-compatible API (Ollama, Text Embeddings Inference, Infinity) | e.g. `http://127.0.0.1:11434/v1` | the model it serves | none needed |

The first two were measured (below); a local server goes through the same API and was tested against a local test
server only. Other keys: `embedding_dimensions` (shorter vectors — only for a model that can shorten them, like
OpenAI's `text-embedding-3-*`; leave it unset otherwise: a server may answer 400 to the field rather than ignore it,
as bge-m3 behind an aggregator does, and the plugin's status then says so), `embedding_timeout`
(3 s, at most 6: the core gives a provider's recall 8 s), `embedding_min_score` (an absolute floor of similarity; off),
`embedding_floor_admits` (0.38.0; off: on, the floor alone admits a fact — below),
`embedding_prefetch_facts` (1), `embedding_long_messages` (off; on: a message over 500 characters is compared
sentence by sentence — below), `embedding_weight` (0.3), `embedding_space` (a label of your own: vectors are kept
per address, model, dimension and this label, so when a server starts serving another model under the same address
and name, change it and every vector is made again), `embedding_catch_up_seconds` (8, from 2 to 60: how long the
fact vectors after a turn may take; below).

**A spare endpoint of the same model** (0.46.0). An empty balance, a revoked key or a dead server leaves search by
meaning on words only until someone fixes it. `embedding_fallback_url` names a second endpoint that serves the *same*
model, asked while the first cannot answer (no key, or paused after an error); `embedding_fallback_model` is that
model's name there (blank: the first's), `embedding_fallback_key_env` the variable that holds its key (blank: the
first's, but OpenAI's key goes to OpenAI only: a spare elsewhere needs its own). Every other setting is the first
endpoint's.

```yaml
    embedding_fallback_url: https://openrouter.ai/api/v1
    embedding_fallback_model: openai/text-embedding-3-small
    embedding_fallback_key_env: OPENROUTER_API_KEY
```

The spare's vectors are stored and compared under the first endpoint's model, so nothing is made again when either
comes back — and for that reason it **must serve the very same model**: OpenRouter's `openai/text-embedding-3-small`
gave a vector at cosine 0.999999 to OpenAI's own for the same sentence (2026-12-10). A spare of another model would
mix two vector spaces in one index, and the plugin cannot tell; to move to another model, change `embedding_model`
(every vector is made again) instead. A message whose vector the first endpoint fails to give is asked of the spare
at once, so before a reply the wait is at most two requests (2 × `embedding_timeout`; the core gives recall 8 s);
fact vectors are not sent twice in one turn — the next turn finds the first endpoint paused and sends them to the
spare. The first endpoint is tried again each time its pause runs out (60 s, doubling to 15 min), as without a spare.
The log says when the spare takes over and when the first is back; `stats` shows `spare` and a status such as
`paused after an error (HTTP 429); …; spare endpoint in use`. The texts that would go to the first endpoint go to the
spare's provider instead (OpenRouter passes them on to OpenAI).

**A reserve model with vectors of its own** (0.47.0). A spare must serve the same model; when both endpoints of that
model are out (one provider's outage, or one balance behind both), a third level can be another model altogether.
`embedding_reserve_url` names it, `embedding_reserve_model` its name (blank: `text-embedding-3-small`),
`embedding_reserve_key_env` the variable that holds its key (blank: `OPENAI_API_KEY` for OpenAI's own address, none for
another):

```yaml
    embedding_url: https://generativelanguage.googleapis.com/v1beta/openai
    embedding_model: gemini-embedding-2
    embedding_key_env: GEMINI_API_KEY
    embedding_fallback_url: https://openrouter.ai/api/v1          # the same model: its vectors join the first's
    embedding_fallback_model: google/gemini-embedding-2
    embedding_fallback_key_env: OPENROUTER_API_KEY
    embedding_reserve_url: https://api.openai.com/v1               # another model: vectors of its own
    embedding_reserve_model: text-embedding-3-small
    embedding_reserve_key_env: OPENAI_API_KEY
```

Another model means another vector space: a reserve vector compared with the first model's would point at the wrong
fact. So the plugin keeps a second set of fact vectors, under the reserve model's own tag in a table of their own
(`fact_embeddings_reserve`; the first model's stay in `fact_embeddings`, never overwritten). After each turn the fact
vectors are made for both models in the one `embedding_catch_up_seconds` budget: the first model's first, the reserve's
in what is left — and in all of it while the first model cannot answer. No reply waits for them. Before a turn the
reserve is asked only when neither endpoint of the first model can answer (no key, or paused after an error): the
message's vector then comes from the reserve model and is compared with the reserve model's fact vectors only. A first
endpoint that fails on this very message is paused for the next one, so the reply waits for no third request.

The reserve shares `embedding_timeout`, `embedding_weight`, `embedding_prefetch_facts` and
`embedding_catch_up_seconds` with the first model, but not its calibration or vector identity: `embedding_min_score`
and `embedding_floor_admits` describe the first model's similarities (another model's sit elsewhere), and
`embedding_dimensions` and `embedding_space` the first model's vectors. The reserve judges by standing out from the
store alone. `stats` shows `reserve` (model, status, its own vector counts, last batch) and a status such as
`paused after an error (HTTP 402); …; reserve model in use`. The texts of the facts go to the reserve model's provider
too, every turn, not only while it is in use — that is how it stays ready. Take the keys out and the next writer open
deletes the reserve's vectors; a fact forgotten or removed takes its reserve vector with it, also when an older version
deletes it. The new table and its trigger are created by every writer, keys or not; an older version ignores them.

**Choosing a model on your own facts** (0.47.0). Public benchmarks rank models on other people's texts; what matters
is whether a model finds *your* facts from the way *you* ask. `tools/compare_embeddings.py` answers that on a copy of
your store: it copies the database with SQLite's backup API (the live file is opened read-only) into a temporary
folder, gives every candidate its own copy without stored vectors, lets the plugin's own after-turn catch-up make the
fact vectors, and sends each question through the provider's real `prefetch`, as before a turn. Words only is always
run as the baseline.

```bash
python tools/compare_embeddings.py --db ~/.hermes/memory_store.db --questions my_questions.json \
    --candidate openai https://api.openai.com/v1 text-embedding-3-small OPENAI_API_KEY \
    --candidate gemini2 https://generativelanguage.googleapis.com/v1beta/openai gemini-embedding-2 GEMINI_API_KEY \
    --env-file ~/.hermes/.env --config my_plugin_settings.yaml --json result.json --yes
```

`--config` takes the plugin's other settings (a JSON or YAML mapping: rerank and the like; `embedding_*` keys and
`db_path` are ignored, the candidates set them, and so is `scope`: the copy is read as one store), `--set key=value`
one more; `hrr_dim` comes from the store itself. A reranker in those settings also gets the questions and the facts it
reorders, so its host is named with the candidates' before `--yes`; `--json` refuses to name the store itself.
`--env-file` reads only the candidates' key variables. Per candidate it prints hits in the five and in first place,
facts offered by meaning that were and were not expected, noise, the median time of `prefetch`, and for the catch-up
its time, requests, tokens and cost when the endpoint reports them (OpenAI reports tokens, OpenRouter also cost). Then
every pair of candidates: on how many questions one finds an expected fact and the other does not, and the exact
two-sided binomial p of that split — `0:6` gives p = 0.031, `0:3` only p = 0.25. Only ids and numbers are printed (and
written with `--json`, per question), never the text of a fact or a question.

The questions are a JSON file you write once:

```json
{"questions": [
  {"id": "q01", "q": "Which machine copies our data while we sleep?", "expect": [42]},
  {"id": "q02", "q": "thanks, see you tomorrow", "expect": []}
]}
```

Ask the way you would in a chat, about facts you know are stored (`expect` holds their ids, from `fact_store search`
or `list`): retellings that share **no** word with the fact — that is the case meaning is for; words already find the
rest, and a set of such questions shows no difference. Add chit-chat and questions about subjects that are not in the
store, with `"expect": []`: any fact offered there is noise. Thirty to forty retellings and a dozen of the others give
p values worth reading; with fewer, a difference of two or three questions is chance. Keep the file to yourself: it
quotes your life.

**What leaves the machine:** the texts of your facts (those the plugin would send at all: no secrets, nothing recall
would not inject) and of your questions go to **every** candidate's provider, each run. Without `--yes` the tool says
which hosts and stops.

A store that had embeddings from another deployment may carry a column of its own vectors in `facts` (e.g. a
`facts.embedding` BLOB). Since 0.14.3 no column the plugin did not create reaches a tool result (0.14.2 dropped
binary values only); nothing reads it either, and `ALTER TABLE facts DROP COLUMN embedding` (SQLite 3.35+) removes
it — unless an index or trigger of the old deployment uses the column: drop those first.

**How it decides**

- *Fact vectors* are made after a turn, on the core's background worker, by a session that may write (the main
  agent, and a cron job unless `cron_writes: false`; never a subagent): requests of up to 32 facts within
  `embedding_catch_up_seconds` (8 s, at most 32 requests), so a store catches up within a few turns (100 facts: 4
  requests to a hosted API, about 0.3 s each) and no reply waits for it in the core's usual path. The first request to
  an endpoint carries 4 facts, and each answer's time sizes the next batch: as many facts as that speed fits into half
  of the time left — on a local server at most into half of `embedding_timeout`, since such a server often answers one
  request at a time and a message's vector before a turn may wait behind the batch — and one fact whenever one is
  expected to take less than the time left. Nothing is sent that would not fit, but for the turn's first request when
  it has most of the budget (a wait for the provider lock can take the rest). A batch that runs out of time is no
  failure — the server may be slow, not down: the next batch is smaller (a quarter, at the same time left); a failure
  is one fact that runs out of the turn's first request, or 3 batches in a row (0.16.3, issue #5: a 4B model on a
  local NPU server took 7.7 s for 32 facts against the 7 s left, and 0.16.2 sent those 32 again after every pause
  without ever storing a vector). With that server's numbers, 119 facts of 570 characters fill in 5 turns, about 25 a
  turn (a fake endpoint at its speed, not the server itself); a reviewer's model puts 2,000 facts at about 72 turns at
  8 s and about 10 at 60 s. Speed is measured from sending, and not from a batch a message was sent during (on a
  one-slot server it waited with it); a fixed cost per request still counts as speed, which only makes batches
  smaller. A longer `embedding_catch_up_seconds` fills a store sooner and delays no reply, but the core runs every
  provider's after-turn work on one worker in turn, so the next turn's extraction waits for it, and at shutdown the
  core waits 5 s for that worker: what comes back after that is not stored (the store is checked before anything is
  written), though the request itself is not called back. `fact_store stats` shows the budget and what the endpoint's last batch did
  (`after_turn`; the endpoint is shared by every store a provider opens). A vector is stored in its own
  table, `fact_embeddings`, with the model, the address (a query string by a short hash of it) and a hash of the
  text it was made from: a changed text, another model, address or `embedding_space` gets a new one, and `forget`, `end` and `remove` delete it with the fact.
- *Before a turn* one request embeds the message — unless it is a greeting or a thank-you, has fewer than two words
  that carry meaning (five characters of Chinese, Japanese, Korean or Thai), looks like it holds a secret (below), or
  no fact has a vector yet. Meaning then reorders the facts that share words with the message (`embedding_weight` of the score),
  and may add **one** fact that shares none (`embedding_prefetch_facts`), after the words' facts and marked
  `(by meaning)`, when it stands far out: its similarity is at least `sqrt(2 ln N) + 1` standard deviations above this
  message's mean over the N facts with a vector (the closest of N unrelated facts reaches about `sqrt(2 ln N)` by
  chance, so the bar rises with the store; it needs 20 vectors, below that only `embedding_min_score` admits a fact;
  with `embedding_floor_admits` on and a floor set, a fact at or above the floor is offered without that test — a model
  can leave it no room: e5-large put one message 0.74–0.85 from every fact of a store about one subject, so the fact
  asked for, the closest of 378 at 0.85, sat 3.2 standard deviations up where the bar was 3.95, and nothing came by
  meaning until the floor alone was asked; 2026-12-04, with the floor at 0.82: six asked-for facts at 0.829–0.88, six
  unrelated messages at 0.73–0.785. The floor is then the whole test of meaning, so measure it again for each model
  and store: a similarity does not carry over from one model to another, and a floor under the band of unrelated
  facts offers one of them on every turn),
  and it mentions whoever the message names — by a heuristic: every capitalized word inside a sentence and every
  known entity the message mentions. In meaning "When is Peter's birthday?" is as close to "Lena's birthday is on
  June 3" as a paraphrase is to its fact; only the name tells them apart. The heuristic is off in German (every noun
  is capitalized), sees no names in Chinese, Japanese, Korean or Thai, nor a name that opens a sentence or is written
  in lower case, and turns away a paraphrase that names a place its fact words differently ("Japan" for a fact about
  Tokyo).
- The bar is a heuristic too, not a guarantee. Similarities in one store are not independent: when many facts are
  about as close to a message as each other (a cluster — twenty facts about one child), the spread grows and fewer of
  them clear the bar. Measured: 20 more facts about two people of the set cost 6 of the 52 paraphrases that
  cleared the bar on text-embedding-3-small. A median-based spread let more paraphrases through but also more noise (13
  of the 45 questions that must recall nothing got past the bar alone, against 8), so the mean and standard
  deviation stay.
- `fact_store search` adds the closest facts by meaning after every word match when there are fewer than `limit`,
  with `"match": "meaning"` and `"similarity"` (bar `sqrt(2 ln N) + 0.5`: the agent asked, and judges). And
  even when the words fill the limit (0.14.4), it shows those of the 3 facts closest in meaning that are closer than
  the best fact the words found by more than 0.06 of cosine, stand at least 1 standard deviation above the store's
  mean for the query, and mention whoever the query names (the name check recall uses): words can fill the list
  while the fact asked for is the store's closest in meaning. With `embedding_floor_admits` on and a floor set, a full
  list asks for no 0.06: at or above the floor and closer than the best of the words is enough, as a model whose
  similarities sit in a narrow band never leaves that much room. Up to 3 facts come after the words' and none of those
  is dropped; a floor under the band of unrelated facts lets one of them in here too.
  Measured on a family store (58 facts): questions sharing no word with their fact but a name, 13 → 18 of 27; no
  word at all, 3 → 6 of 12; questions that must find nothing still got a fact by meaning in 1 of 30. Taking the 3
  closest by rank alone found as many but answered 20 of those 30 with one. Recall before a turn does not do this.
- **A question inside a long message** (`embedding_long_messages: on`, off by default). As one vector a message over 500
  characters is a mix in which a question asked in passing is lost. With the setting on it is cut into sentences (at most
  32 parts of up to 500 characters), all of them go in one request, and each is compared with the facts by itself. Up to
  three facts that stand out for their sentence, `sqrt(2 ln N) + 0.5` standard deviations up, replace the usual list; the
  words of the message and rerank are not asked. Any sentence can bring a fact, not only a question. A message up to 500 characters, a single sentence, fewer than 20 vectors
  and `embedding_prefetch_facts: 0` go as without the setting; an endpoint that fails or gives no answer in
  `embedding_timeout` leaves the words. The spare endpoint and the reserve model take the same request. More of the
  message leaves the machine: up to its first 4,000 characters instead of 2,000; a secret anywhere in it keeps all of it.
  Measured on made-up facts and questions (`tools/household.py`, English and Russian, each question in the middle of two
  unrelated texts, 100 messages a cell, the bar set on other questions), off → on:

  | model, facts in the store | question's fact found | stray facts a message | facts shown with no question in the text |
  |---|---|---|---|
  | `gemini-embedding-2`, 42 | 4 → 48 | 0.00 → 0.08 | 0.00 → 0.06 |
  | `gemini-embedding-2`, 199 | 4 → 38 | 0.04 → 0.27 | 0.00 → 0.19 |
  | `text-embedding-3-small`, 42 | 4 → 69 | 0.00 → 0.41 | 0.00 → 0.65 |
  | `text-embedding-3-small`, 199 | 4 → 69 | 0.05 → 1.65 | 0.06 → 2.17 |

  So with the default model it finds more and also brings stray facts, more of them in a larger store: hence off by
  default. Half of such questions or more still find nothing with `gemini-embedding-2`; a question sent by itself does
  better. A batch of 32 parts took 0.2–1.2 s at Google, OpenRouter and OpenAI.
- Any failure — network, HTTP status, a timeout (`embedding_timeout` for the whole request before a turn; fact
  vectors after a turn share `embedding_catch_up_seconds` with every wait for the provider lock, as no reply waits
  for them, and count as above;
  either way the request, decoding included, runs on a thread of its own and the caller stops waiting then, however
  slowly the server sends — and the socket is shut down when the wait ends, so the thread's read ends with the
  caller, not past it, the TLS handshake included; on Windows a read of a server that sends nothing at all ends at the
  socket's own timeout, as a shutdown does not wake it there; resolving the name has no socket yet, so
  the OS resolver bounds that, not these timeouts),
  a malformed answer, an HTTP status that comes after the caller stopped waiting — falls
  back to words without a word to the user; the endpoint is then left alone for 60 s, doubling up to 15 min, with one
  warning in the log. One request moves the pause one step at most, however many ways it fails; an answer to a
  request sent before the latest failure does not end the pause. While a request given up on is still running no new
  one starts; the next one waits for it up to half of its own time first (the answer to a batch cut short often comes
  a moment later), so a message's network waits share one `embedding_timeout`. A message's request that runs out of
  time while a fact batch of ours held the endpoint for part of its wait (the batch was running, or ended after a
  quarter of that wait) is no failure: recall uses the words that turn, and the endpoint is not paused. A batch of
  ours counts as holding the endpoint for twice `embedding_timeout` after it was given up on; a request still running
  after that is a stalled server, and fails (the status says so from then on). A redirect is a
  failure too (it would carry the key elsewhere). `fact_store stats` shows `search_by_meaning`: the status, the model,
  and how many facts have a vector, wait for one, or are never sent.

**What leaves the machine.** To the endpoint you name: the text of every fact (once, again when it changes) and of
every message and `fact_store search` query that passes the checks above. Fact texts go out after a cron job's turn
too while `cron_writes` is on: a job that may write also makes missing fact vectors. The key is read from the
variable `embedding_key_env` names — `OPENAI_API_KEY` when it names none and the address is `https://api.openai.com`, no
key otherwise — through Hermes' profile secret scope:
in a gateway serving several profiles that is the served profile's own `.env`, never the launch profile's (0.50.2;
the spare's and the reserve's keys alike, and a profile without the key gets "not set" and words only) — and sent
as a Bearer token in the
Authorization header to the `embedding_url` it was named for, so name a key only for a provider you mean to give
it to (a key with a space or a line break inside is refused, and errors are logged as categories, never with
the request in them).
Not sent: a fact recall would not inject (instruction-like text, markup, an image — the same check recall makes), and
a fact or a message that looks like it holds a secret — a credential word with its value, an environment assignment
such as `OPENAI_API_KEY=…` (not a variable named for a file that holds a file name: `SSL_KEY_FILE=server.key`,
`API_KEY_PATH=keys/prod.json`; 0.17.2), an Authorization header, the prefixes of common API keys and tokens (`sk-`, `ghp_`, `hf_`, `npm_`,
`AKIA`, `ASIA`, `AIza`, `xox…-`, `glpat-`), a Telegram bot token, a JWT, a PEM private key, a long encoded blob; of a message, only the first 2,000
characters are sent, and no more than its first 4,000 are checked (with `embedding_long_messages` on, up to 4,000 of a long
one are sent and all of it is checked). That check is by pattern, so best effort: a secret in a shape
it does not know goes out with the message. `forget` deletes the vector, but the provider has seen the text: what it
keeps is up to its terms, and some free tiers may use what they receive to improve their models. The plugin cannot
tell whether a vector belongs to the text it sent: an endpoint or aggregator that mixes up concurrent answers gives a
search another text's closeness, silently (a user saw one fact by meaning carry the cosine of a parallel query,
issue #3; the plugin's own side is covered by a test). A local server keeps
everything on the machine; plain `http` is accepted only to localhost, a private or link-local address, a host name
without a dot or one ending in `.local`, `.lan`, `.internal` or `.home.arpa` (judged by the name; the address it
resolves to is not checked), and needs no key, and a loopback address is reached directly, never through a proxy (0.38.0):
urllib's proxy handler reads the system proxy once, when the process starts, and would send `127.0.0.1` there too —
for the life of a gateway that outlives that proxy (a Windows machine whose local proxy was switched off: every
request refused, 2026-12-04). A redirect is refused. With `scope: user`, `chat` or `thread` every
database has its own vectors. `embeddings: off` again: the next writable session deletes every stored vector.

**Cost.** One request per turn for the message, one per 32 facts written; at OpenAI's price for
text-embedding-3-small ($0.02 per million tokens) a thousand facts cost well under a cent. One request adds about
0.2 s (OpenAI) to 0.3 s (Gemini) before the reply (median of 12 requests from a VPS). Vectors are kept in
memory: 4 bytes per dimension per fact, 6 KB at 1536 dimensions (60 MB at 10,000 facts); `embedding_dimensions`
shrinks them.

**Measured** (2026-10-14; synthetic, nothing real: 100 facts in English, Russian, Chinese, German and Spanish; 67
questions that share no word with their fact but a name; 45 that must recall nothing; default settings):

| | Words only (off) | + meaning: text-embedding-3-small | + meaning: gemini-embedding-001 |
|---|---|---|---|
| Paraphrases recalled before the turn | 22 / 67 | 54 / 67 | 59 / 67 |
| A wrong fact recalled by meaning | — | 0 | 2 |
| Chit-chat that recalls a fact by meaning | — | 0 / 13 | 0 / 13 |
| Off-topic questions that do | — | 1 / 22 | 2 / 22 |
| Questions about someone or something not stored | — | 2 / 10 | 2 / 10 |
| Facts recalled on meaning alone that were the right ones | — | 29 of 32 (91 %) | 35 of 41 (85 %) |

The off-topic ones sit next to a stored topic ("Сделай план тренировки на неделю" → "Леон занимается в спортзале
три раза в неделю"). The others are names the rule cannot see — Chinese has no capitals (小王 / 小李), German
capitalizes every noun, so the rule is off there — and a related thing in another language ("Какой пароль от роутера?"
→ "Der Router steht im Flur."). With 50 facts text-embedding-3-small recalls 25 of 35 against 12 by words. Keywords
(above) stay worth having: they are local, free, and work with this off.

**On a real store** (2026-10-14, 0.14.1): a family assistant's 58 facts, mostly Russian, each with keywords from
[hermes-dreaming](https://github.com/itpartypattaya/hermes-dreaming)'s nightly job; a copy of the store, questions
written by a model from the facts, only numbers kept, and a run counted only if no request to the endpoint failed.
Natural questions: 57 of 58 recalled, with words alone and with meaning alike. Questions sharing no word with their
fact but the name of the person they ask about: 7 of 27 by words, 8 with meaning. Questions sharing no word at all:
0 of 12 either way. No wrong fact, and nothing from chit-chat, off-topic questions or questions about people not
stored (0 of 30), came in by meaning. On this store keywords and names do most of the work and the default bar added
one recall in these questions; a lower bar on the same questions: margin 0.5 added two with nothing wrong, 0 added
four but brought two wrong facts and three of the 30 other questions. The synthetic table above, whose facts carry no
keywords, is a separate benchmark; one store does not show what another will do.

## Rescoring by a cross-encoder (optional, online)

**Experimental — it does not raise hits.** The gate agreed on in
[#9](https://github.com/itpartypattaya/hermes-plugin-holographic/issues/9) did not pass on either set
(branch A needs +5 points and there are none; branch B allows no lost target and each run loses at
least one — the embeddings-on hold-out loses two),
so the option ships **off by default** and states its trade plainly. Three independent runs, all with
``jina-reranker-v2-base-multilingual`` Q4_K_M, ``rerank_scale: logit``, window 0.05, weight 0 — the
maintainer's held-out set twice, with embeddings off and on (bge-m3 Q4_K_M vectors from
``gpustack/bge-m3-GGUF``, sha256 ``6d39681b…a82fc06``, llama.cpp b11836, CPU — all 199 facts
vectorized per language):

| run | hit@5 off → on | non-target in top 5 | lines/turn | targets lost / gained | confused rows |
|---|---|---|---|---|---|
| this PR's test split (90 queries) | 43 → 43 | 108 → 66 (−39 %) | 1.98 → 1.27 | 1 / 0 | 6 → 4 |
| the maintainer's hold-out (126 queries) | 64 → 64 | 249 → 154 (−38 %) | 2.24 → 1.44 | 1 / 1 | 24 → 18 |
| the maintainer's hold-out, embeddings on (126 queries) | 81 → 81 | 251 → 150 (−40 %) | 2.38 → 1.53 | 2 / 1 | 24 → 18 |

*lines/turn in all three rows is per real question. The hold-out figures 1.84 → 1.21 and 1.97 → 1.30*
*quoted earlier were an average over all 195 rows, chit-chat included (denominator pointed out by the*
*maintainer, 2026-10-24); per question: 2.24 → 1.44 and 2.38 → 1.53.*

With it **on**, a third fewer lines reach the model and ~40 % fewer non-target facts, with fewer
confusions in all runs and noise (chit-chat, no-answer) unchanged; the cost is no gain in hits and
about one target per hundred questions — one in the 126-question emb-off run, two in the emb-on rerun —
lost on questions holding several facts of one kind (``q055``, ``h42``, ``h34``). With it **off**, nothing changes — the off rows match ``main`` (195 of 195 on
the hold-out set), and failed rerank calls were 0 in all three runs.

Off by default (``rerank: off``): words, keywords, HRR and, when on, meaning decide as above, with 0.17.8's scores and
recall — a test pins them on six English facts and four queries (``test_recall_is_identical_to_main``,
golden blocks per mode). Turn it on to add a second stage: a
cross-encoder reranker (Cohere's ``/v1/rerank`` shape; OpenAI has no rerank API) reorders the candidate pool before a
turn, after the blend. It lives in its own module (``rerank.py``), needs no new dependency, and makes one synchronous
HTTP call at recall time; a failure or a slow answer only keeps the current order and pauses the endpoint (60 s
doubling to 900 s). One mode since the 2026-10-22 review: the two designs were compared in
[#9](https://github.com/itpartypattaya/hermes-plugin-holographic/issues/9) and collapsed into one —
``rerank_mode`` and ``rerank_margin`` are gone (a config that still carries them is ignored with a warning):

```yaml
plugins:
  hermes-memory-store:
    rerank: on
    rerank_window: 0.05              # δ: cut the tail below this distance of the best score; 0 = keep all
    rerank_url: http://127.0.0.1:8080/v1/rerank   # llama-server --reranking --embedding --pooling rank
    rerank_model: local-reranker       # the endpoint's --alias
```

The cross-encoder reorders the pool; **membership stays with coverage** (the words' own criterion, exactly as in
off), so the reranker never adds a fact the words would not admit. It can still lose one they did admit: with
``rerank_window`` > 0 the tail below δ of the best score is cut before the top five is taken by rank — if the
cross-encoder is confidently wrong at the top, a fact the words admitted disappears instead of slipping places.
The cut never drops below two scored candidates — that minimum is built into the window itself (review of
2026-10-23), so a confidently wrong top cannot squeeze recall down to a single fact. Meaning- and entity-based
facts compete in the same rank as the lexical pool. A failed call gives exactly the recall of ``rerank: off``.

Which servers work: it is tested against llama-server. Any server that answers the Cohere shape
(``{"results": [{"index", "relevance_score"}]}``) without a key should work too. The client sends no key, so a
cloud API that requires one (Cohere, Jina) refuses every call, and Text Embeddings Inference's own ``/rerank``
answers a bare list, which is refused as malformed. Either way the endpoint is paused and recall stays as with
rerank off.

Other keys: ``rerank_top_k`` (40: how deep a pool the cross-encoder sees; the first stage's limit is widened to
match), ``rerank_weight`` (0 = order-only, recommended; >0 = the min-max-normalised cross-encoder score blended into
the blend score; the window applies to order-only runs), ``rerank_timeout`` (3 s — additionally capped so that ``embedding_timeout + rerank_timeout`` stays under
the 8 s the core gives a provider's prefetch: with ``embedding_timeout`` at its maximum 6 s the rerank
timeout clamps to 1.5 s; when the wait ends the request's socket is shut down too, so a worker cannot read past
its caller's deadline, the TLS handshake included; resolving the name has no socket yet, the resolver bounds that) and ``rerank_scale`` —
the endpoint's score scale, set explicitly: ``logit`` (raw llama-server logits; the default, no probing) or
``unit`` ([0,1], Cohere-style). Set ``unit`` for an endpoint whose scores are already in [0, 1]: on the
default ``logit`` the sigmoid runs on scores that were normalised once already, the gaps shrink and the window
keeps more than it should. A value outside that pair is a config problem that names the key and turns
memory off for the session, like any other out-of-set value — never a silent fallback.
A query that holds a secret is never sent. A message over 500 characters (a night job's prompt, a pasted log) is not rescored either:
with a fact beside it, it could run past the model's 1,024 tokens, and the server refuses the whole call; its order
stays the rerank-off order, and it is not a failure, also while the endpoint is paused (`skipped_long`). Each fact is
cut to what the message leaves of 1,000 characters for the pair; with XLM-RoBERTa's tokenizer (jina-reranker-v2,
bge-reranker-v2-m3) a token covers at least one character, so the pair stays under the limit for CJK and emoji too.
With ``rerank_weight: 0`` the cross-encoder judges text only and ignores trust: a fact whose trust
was lowered (by feedback or by a dreaming plugin) can move back to the top of what is admitted.

A call asks no more than the endpoint answers in half of ``rerank_timeout``. A reranker on a CPU scores the pairs at a
steady speed, so its time grows with every fact it is sent: jina-reranker-v2 Q4_K_M on 2 threads of a 4-core VPS
answered 5 short facts in 0.4 s, 15 in 1.2 s and 40 — the default ``rerank_top_k`` — in 3.3 s, over the default
timeout, so every large pool failed and paused the endpoint. Each answer now tells the plugin the endpoint's speed:
seconds per character of the query-document pairs, counted from the moment the connection was ready. A call that
timed out after connecting tells it too, as a lower bound; one that timed out before (DNS, TCP, TLS, a proxy) tells
nothing. A call sends as many of the first candidates as the slowest of the last five speeds fits, in characters, in
half the timeout — an estimate, so a call can still time out — and never fewer than two. With ``rerank_weight: 0``
the candidates not sent keep their order behind the scored ones, as the tail beyond ``rerank_top_k`` does; with a
weight above 0 they enter the blend with the lowest rerank score, as that tail does. A fast endpoint is sent the whole
pool. Before the first answer the speed is unknown and ``rerank_top_k`` goes out: on a slow endpoint the first large
pool can time out once, and the next call then sends about half of its characters.

Measured on a real llama-server with bge-m3-reranker-v2 (Bge-M3-568M-Q4_K_M), three languages (en/ru/zh),
60 questions and 15 that must recall nothing (``tools/benchmark_rerank.py --endpoint=…``). The first table is
the PR author's CPU box; the same run on a GTX 1050 Ti (2026-10-22) gives p50 32–35 ms / p95 47–51 ms for the
four rerank modes and p50 4 ms off — the same order of cost, and recall/wrong/noise identical:

| mode | recall@5 | wrong-entity | noise | p50 (ms) | p95 (ms) |
|---|---|---|---|---|---|
| off | 100% (60/60) | 0 | 0% | 4 | 8 |
| window off, weight 0 | 100% (60/60) | 0 | 0% | 38 | 52 |
| window off, weight 0.5 | 100% (60/60) | 0 | 0% | 40 | 52 |
| window 0.05, weight 0 | 100% (60/60) | 0 | 0% | 38 | 51 |
| window 0.05, weight 0.5 | 100% (60/60) | 0 | 0% | 37 | 51 |

All five rows were measured on the **earlier design**, before the 2026-10-22 collapse into one mode
(`reorder_before_gate` = window off, `gate_reads_score` = window 0.05) — they are not the current result:
the head-commit table is in `results/BENCHMARK.md`, and the labels in it keep the historical names.

This store's recall was already 100% before the turn (its data are calibrated to ≥95%): the reranker keeps it there.
The honest number this table adds is the per-turn cost — 3-4 ms to 40 ms median, ~52 ms p95 on the author's box,
32–35 ms median / 47–51 ms p95 on a GTX 1050 Ti — the price the maintainer's acceptance asked to see next to the
gain. On CPU (`results/bench_cpu_t4.jsonl`, the head): llama-server with the same model, capped at
**threads 4 on a Ryzen 7 2700** — 176–184 ms median / 393–413 ms p95 per call, 0 fallbacks. The earlier
CPU numbers (94–101 ms median / 212–229 ms p95) were measured on a **different processor** — a
Ryzen 7 5800H laptop, `7f1efd6`, before the words-gate fix (`results/bench_p8_cpu.jsonl`): same model
and harness, not comparable across machines — see docs/contrast-benchmark.md. A second reranker of
different quality and a larger public set are run before merging (issue #9).

Choosing a reranker model: ``jina-reranker-v2-base-multilingual`` Q4_K_M is the CPU recommendation — p50 121 /
p95 152 ms at 4 threads (620 calls per model, ``results/bench_cpu_gate_jina.jsonl``) — and it is
**CC-BY-NC-4.0: non-commercial use only** (both upstream ``jinaai`` and the ``gpustack`` GGUF). For work that
must stay commercial, use ``bge-reranker-v2-m3`` (Q4_K_M, **Apache-2.0**): the same CPU run gives p50 343 /
p95 448 ms at 4 threads — it misses the 300 ms bar on CPU and stays the GPU default, but its licence is safe
for commercial use. The plugin ships neither model.

## Data and privacy

- Facts live in one SQLite file (`db_path`), in the Hermes home of the profile, readable by its owner only (POSIX
  `0600`). Nothing is sent anywhere unless `embeddings` or `rerank` is on (see [Search by
  meaning](#search-by-meaning-optional-online) and [Rescoring by a
  cross-encoder](#rescoring-by-a-cross-encoder-optional-online) for what is sent, and to whom). A `db_path` outside
  the Hermes home is listed for `hermes backup`.
- Subagents and flush contexts read the store but never write to it (facts, feedback, counters, extraction). A cron
  job writes facts only through its explicit tool calls (`cron_writes`, on by default); the one automatic write it
  makes is a fact's vector when search by meaning is on.
- With `auto_extract` on, user sentences matching the preference/decision patterns are stored after each turn and,
  outside `scope: user`, before context compression and at session end.
- `retrieval_count` counts how often a fact was handed to the model; nothing else is tracked.
- With `recall_workspace` on, each version written also keeps `src_workspace`: the SHA-256 of the root path of the
  session's local Git worktree, never the path itself. It is a key for comparing worktrees, not anonymisation: anyone
  who can guess the path can check it. Off by default; `history` does not show it.
- For statistics, `logger.debug` stage traces name fact ids, never their text: `embed` — the fact vectors stored
  after a turn, the facts the meaning stage admitted before a turn and the meaning matches a tool search returned;
  `rescore` — the pool and the candidates the cross-encoder would score and its `#id=score` answer, or why no
  made. Set `logging.level: DEBUG` in `config.yaml` to see them in `logs/agent.log`; at the normal level they are
  not emitted, and there is no extra switch for them.
- The fact bridge (off until a pair is configured) sends a fact to the computer only after its owner approves that
  version in the DM, and receives facts into a file of its own that only the owner reads, in private chats; see [Fact
  bridge](#fact-bridge-with-holographic-memory-0490) for who receives the text at each step.
- Each version keeps its source: platform, chat type, chat / thread / session id, the author of the turn (id and
  display name) and, from 0.15.0, its origin (said / confirmed / inferred). Chat names are not kept. Each confirmation
  keeps its time, session id and the person's id, no text. `forget` deletes the source and the confirmations with
  the fact.
- `merge` (0.19.0) removes a duplicate from the present but keeps its text, versions, sources and confirmations in
  the file under its own id; to erase it, `forget` the copy (or the keep, which takes its copies with it).
- `forget` deletes a fact for good (see [History](#history-sources-and-forgetting-080)); copies outside this database
  (Hermes's session transcripts, backups, other tools' caches) are not the plugin's to rewrite.
- Dependencies: `numpy` (HRR algebra) and `snowballstemmer` (word forms; pure Python; Polish stems need 3.1 or
  newer). Without numpy the provider
  works with keyword search only and says so in its prompt block; without snowballstemmer words compare exactly.

## Database and downgrades

Schema changes are additive: 0.4.0 adds a `meta` table (schema version, HRR dimension), an `entity_aliases` table and
an `entities.name_key` column; nothing older is dropped or rewritten, and the new column is nullable, so earlier
versions keep reading and writing the file. When this version opens a
file an older one wrote to, it reconciles: missing keys are filled in, entities with the same key are merged (links,
aliases and names kept), aliases of entities the older version deleted are dropped, and vectors whose size does not
match `hrr_dim` are re-encoded. Only a writable agent does this; subagents, cron and flush contexts never migrate.

0.8.0 adds `fact_versions` (with its own FTS index) and `forgotten`; `facts` keeps its columns, so older versions
and tools that read `facts` directly keep working, and see only current facts. A file an older version wrote to is
reconciled on open: a fact without a version gets one (start unknown, source unknown), a text changed by an older
`update` becomes a new version with the old one closed, and a fact an older `remove` deleted is forgotten (its history
deleted, a tombstone written). See [docs/history.md](docs/history.md#migration-and-older-versions-on-the-same-file).

What is tested: this release, then 0.1.1, then this release on one database in CI (adds, edits, removals, aliases, a
keyless duplicate entity written by 0.1.1), plus the reconciliation cases above. What a downgrade does not keep:
aliases made after 0.4.0 are visible to 0.1.1 only through the legacy `entities.aliases` column; and with
`scope: user`, `chat` or `thread`, an older version knows nothing of per-user or per-chat files (0.6.x and older do not
know `chat` / `thread` at all and fall back to `profile`), so it reads and writes the shared `db_path` again. Those
files stay untouched (no leak), but new facts would land in the shared store.

0.14.0 adds `fact_embeddings` (search by meaning): created by every writer, empty unless `embeddings` is on, never
read by older versions. A fact an older version deletes leaves its vector until this version next opens the file for
writing (a subagent or another read-only context does not drop it); a text an older version changes no longer matches its vector's hash and is never compared until a
new vector is made.

0.16.0 adds `entity_aliases.source` (with the default `legacy`: an alias written before, or by an older version
since, is of unknown origin) and `entity_tombstones`, both created by a writer, and records the extraction rules in
`meta.entity_rules`. A context that does not migrate still reads names by their keys and aliases once any writer of
0.4.0 or later has migrated the file. An older
version reads the file as before; one that also writes to it may create a name `delete_entity` removed again from a
new fact's text, and this version's next open does not notice: run `rebuild_entities` after going back and forth.

0.17.0 changes no schema. An older version reads and writes the file as before, but does not keep the rule of 0.17.0:
it resolves a declared name through an alias a fact's text gave, as 0.16.x did. After going back and forth, read
`review` (`alias_candidates`) and `entities` (`text_aliases`). 0.17.1 changes no schema either.

**0.19.0 is the first release an older one cannot write after.** It adds `fact_merges` and the version status
`merged`. A file without a merge stays at history schema 1 and every release since 0.15.0 keeps reading and writing
it. The first `merge` raises `meta.history_schema` to 2; from then on a writer of 0.15–0.18 refuses the file
(`HistoryTooNew`) and does not stamp it back, so **going back below 0.19.0 after a merge switches the main agent's
memory off** until 0.19.0 is installed again or the file is restored from a backup made before the merge. Setting the
schema back by hand is no fix: an older release's `forget` of a keep would leave its copies' text in the file. An
older writer already open when the schema rose is not stopped; what it leaves (copies of a keep it forgot, a merge
row of a copy it forgot) this version cleans on its next writer open, a tombstone for each erased copy. Readers of
0.15–0.18 (subagents, flush, cron without `cron_writes`) see only the keep; their `as_of` shows a copy under its own
id without the merge-day clip. Releases before 0.15.0 do not check the schema: they read `facts` as before, and a
copy's text they add again is a second fact, not folded back. The schema mark is per file, so with `scope: user`,
`chat` or `thread` a merge in one file does not lock the others. See
[docs/history.md](docs/history.md#migration-and-older-versions-on-the-same-file).

0.37.0 adds `facts.unhelpful_count` (default 0), added by a writer's open. Older releases read and write the file as
before, but do not keep the count: their unhelpful votes are not counted, a merge they make drops the copies' votes,
and a change of text they make leaves the old text's votes on the new one. A reader of a file no writer of 0.37.0 has
opened yet reviews it without counts.

## Development

Tests import Hermes core from a checkout, as an installed plugin does:

```bash
HERMES_AGENT_REPO=~/.hermes/hermes-agent PYTHONPATH=~/.hermes/hermes-agent python -m pytest -q
```

CI runs the suite on Linux, macOS and Windows against hermes-agent `main`, `ruff check .` with the rules in
`pyproject.toml`, and `hermes plugins validate`, the check the plugin catalog runs at admission. A pull request that changes only `README.md`, `CHANGELOG.md`, `docs/` or `diagram/` does not run the tests.

The `RECALL_MARGIN` gate runs on recorded rows, never on a live model: `tools/provenance_probe.py --modes off
--recall-margin <v>` per margin writes `results/provenance_*_m<v>_<emb>.jsonl`, and
`tools/mcnemar_gate.py --margin-pair <files>` pairs the two runs per `(set, lang, qid)` and reports the four
guards — no target lost, noise not higher, confusion not higher, pooled exact McNemar p < 0.05. The pair
needs rows of a **single mode**: the probe writes three by default (`off,reorder_only,gate_only`) and the
gate refuses mixed runs, so pass `--modes off`. One `endpoint`, one `git_sha`, one `scale` and one `emb`
per comparison, and inside a pair only the margin may differ — a pair whose query, kind, split or targets
disagree is refused instead of reported.

`embeddings.RECALL_CHECK_MARGIN` (#121) is a measurement, unset by default and not a setting: with rerank off, a fact
that stands out at that lower margin but not at the recall margin is offered on meaning only when the check in
`recall_check.py` says yes, one question a turn about the closest such fact; with `embedding_floor_admits` on, a fact
at or above `embedding_min_score` is offered without the question. The default check is the cross-encoder
at `rerank_url`: yes when its score is above the middle of `rerank_scale` (0 for `logit`, 0.5 for `unit`). With
rerank on, the value changes nothing. With the value set, the message and one fact go to the checker's endpoint,
which gets nothing today while rerank is off. `tools/provenance_probe.py --modes off --emb on --endpoint <url>` runs
the two arms, `--recall-check-margin off` and
`--recall-check-margin 0.5 --check-model <model> --check-instruction <file>`: both keep the ordinary `margin`, every
row and file name carries `check_margin` (`_coff`, `_c0.5`), the checked arm's rows the checker's model and the
sha256 of its instruction, and every row the check's calls, outcome, raw score and time on that turn.
`tools/mcnemar_gate.py --pair check_margin <files>` pairs the two arms; `--pair margin` and `--pair embed_text`
refuse two runs that differ in `check_margin`.

Original plugin by dusterbloom (hermes-agent PR #2351); its history is in hermes-agent
(`git log -- plugins/memory/holographic`). MIT licence. The bundled language data live in `dictionaries/` (the list
with sources in its `__init__.py`, rebuilt by the scripts in `tools/`); the Traditional → Simplified Chinese table in `cjk_fold.py` is
derived from OpenCC under Apache-2.0 ([LICENSES/OpenCC-Apache-2.0.txt](LICENSES/OpenCC-Apache-2.0.txt)), the Russian
derivation pairs in `ru_derivation.tsv.gz` from DerivBase.Ru (UDer 1.1) under Apache-2.0
([LICENSES/DerivBase.Ru-Apache-2.0.txt](LICENSES/DerivBase.Ru-Apache-2.0.txt)), the Japanese spelling variants in
`ja_variants.tsv.gz` from SudachiDict's synonym source (Works Applications) under Apache-2.0
([LICENSES/SudachiDict-Apache-2.0.txt](LICENSES/SudachiDict-Apache-2.0.txt)), the Korean verb forms in
`ko_verbs.tsv.gz` from mecab-ko-dic (Yongwoon Lee, Yungho Yu) under Apache-2.0
([LICENSES/mecab-ko-dic-Apache-2.0.txt](LICENSES/mecab-ko-dic-Apache-2.0.txt)), the Chinese words in `zh_words.txt.gz`
from jieba's dictionary (Sun Junyi) under MIT ([LICENSES/jieba-MIT.txt](LICENSES/jieba-MIT.txt)), the English
derivation pairs in `en_derivation.tsv.gz` from Open English Wordnet 2025 (the Open English Wordnet team) under CC BY
4.0, built on Princeton WordNet 3.1 ([LICENSES/OEWN-CC-BY-4.0.md](LICENSES/OEWN-CC-BY-4.0.md),
[LICENSES/OEWN-WNDB-License.txt](LICENSES/OEWN-WNDB-License.txt)), and the German compounds and German and Spanish
verb forms in `de_compounds.tsv.gz` and `de_es_forms.tsv.gz` from Wikidata Lexemes under CC0
([LICENSES/Wikidata-CC0.txt](LICENSES/Wikidata-CC0.txt)).

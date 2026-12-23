# Fact bridge protocol `bridge/1`

Status: **in implementation** (revision 6, 2026-12-14: the owner forgets a fact in the holomem inbox with `holomem bridge inbox|forget`, 12.1; revision 5, 2026-12-12: the agent picks first on holomem's side too, `holomem bridge
exclude|undo`, and a source never offers back a fact a bridge brought into it, 5.1, 5.2; revision 4, 2026-12-10: on
Hermes the owner's agent picks what to show from every waiting fact and may keep facts back on its own, 5.1;
revision 3: `op_id` carries the run's epoch, the F1 and F2
readings made normative, unsettled facts, see 8.8). Implemented: phase F1 (identity, receipts, `begin_run`, `add`, `link`,
`lookup`) and phase F2 (the endpoint, `export`, the receiving role and every receiver kind but promote) in both
holomem and holographic (Hermes); in holomem also phase F6 (the transport), phase F3 (the orchestrator `holomem
bridge sync|status|rebind`: journal, links, runs, recovery, epochs, the comparison rules, forgets both ways, cleanup)
phase F4 (the inbox as a quarantine, promote into the main store), phase F5 (the owner's answers: `holomem bridge
candidates|show|resolve`, the dream's exchange question) and phase F7 (`holomem bridge setup|check`, the newcomer's
hint), with the rules of revision 3 (an endpoint writes only into a store meant for it, an end carries no text).
Each rule names the test that holds or will hold it (section 15). The same text goes to both plugins' `docs/bridge.md`; the two
plugins share this specification and its fixtures, never code.

Two independent memory plugins keep facts in their own SQLite stores: **holographic-memory** (`holomem`, for Claude
Code, Codex and other local agents) and **holographic** for Hermes. `bridge/1` lets a person pass chosen facts from
one to the other, keep them in step when they change, and make *forget* reach every copy, whichever side it is made
on. Neither plugin imports the other: each implements the endpoints (`identify`, `export`, `lookup`, `apply`) over its
own store, and holomem adds the orchestrator that runs them (`holomem bridge sync`).

The words **must**, **must not**, **should** and **may** are normative.

## Contents

1. Terms
2. Ground rules
3. Stores, identity, addresses
4. What a fact carries: revision, fingerprints, digest
5. Approval: batches, owner, rules
6. Wire format and transport
7. `export`
8. `identify`, `lookup`, `apply`: operations, receipts, idempotency
9. The orchestrator: journal, links, a run
10. Epoch, last operation, generation: restored backups
11. Comparison rules
12. Forget, in both directions
13. Promote (PC inbox → main store)
14. Privacy: where text may be
15. Test catalogue
16. Fixtures
17. Limits of v1

## 1. Terms

| Term | Meaning |
|---|---|
| side | one plugin installation: `holomem` or `hermes` |
| store | one SQLite file of a side (`memory_store.db`, a per-user or per-chat store of Hermes, an inbox) |
| `base_id` | the identity of one store (3.1) |
| address | `base_id:fact_id` — a fact in one store; with a version: `base_id:fact_id@version_id` |
| pair | a configured bridge between named source stores of one side and one receiving store of the other, per direction |
| generation | a number of the pair, raised when the pair is re-bound after a restore (10.4); part of every `op_id` |
| pair key | 32 random bytes the orchestrator keeps for one generation of a pair; keys `op_id` |
| revision | the transferred fields of a fact at one moment (4.1) |
| fingerprint | a keyed hash of a revision, in the key of the store it was read from (4.2); `core fingerprint`: of its text fields only |
| digest | the tombstone hash of a text, in the key of the store it was read from (4.3) |
| link | the orchestrator's record that two facts in two stores are the same fact (9.2) |
| agreed state | the two revisions a link last saw in step, as the receipt of the last operation recorded them (9.4) |
| receipt | a text-free row a store writes in the same transaction as an operation applied to it (8.4) |
| run | one `holomem bridge sync` of one pair |
| epoch | a per-pair counter in every store of the pair, raised once at the start of each run (10.1) |
| inbox | holomem's receiving store `~/.holographic/bridge/<pair>/inbox.db`: quarantine, no recall |
| received store | Hermes's receiving store `$HERMES_HOME/holographic-bridge/<pair>.db`: recalled only for the owner |
| owner | the person the pair belongs to: on Hermes a user id from the gateway's trusted context; on the PC the local session |

## 2. Ground rules

1. **Writes go through each plugin's own write handlers**, the code the agent's tools use (screen, merge check,
   past versions, tombstones, caches), never through raw SQL into another plugin's file.
2. **No fact text outside the stores and the pipe between them.** Text is never in argv, environment, stderr, log
   lines, the orchestrator's journal, receipts, approvals, the dream queue, `--dry-run` output, `check`, `status` or
   error answers (14).
3. **Answers are codes, ids, version numbers and keyed hashes.** A refusal names a code from 8.7, never the text or a
   handler's message (a screen's message may quote the text).
4. **The store written decides.** Every check that guards a write (tombstone, closed versions, expected state, merge
   membership, identity) runs again inside that store's write transaction; the orchestrator's view is a plan, not a
   proof.
5. **Approval to send is not confirmation of truth.** No operation of the bridge records `confirmed` or adds to
   `fact_confirmations`.
6. **Additive schema only.** New tables (3.4) are ignored by older releases; an older release opening the file keeps
   working.
7. **Read paths do not write.** `export`, `lookup`, `check` and `--dry-run` open a store read-only: no DDL, no meta
   key, no receipt; a store without the bridge's tables reads as having none of their rows (T-DRY-01).

## 3. Stores, identity, addresses

### 3.1 `base_id`, and the first contact with a store

Neither plugin has a store identity today (checked against holomem 0.13.1 and holographic 0.47.1: `meta` holds
`schema_version`, `history_schema`, `entity_rules`, `hrr_dim`, `tombstone_key`, and on Hermes `graph_backfilled`; see
`tests/fixtures/bridge/schema-*.json`). `bridge/1` adds the meta key **`bridge_store_id`**: 32 lowercase hex
characters from a CSPRNG. Per pair a store also keeps `bridge_epoch:<pair>` and `bridge_generation:<pair>`; a store
that never took part in the pair has neither, which reads as **epoch 0, generation 0**.

- The key is written by **`identify`** (8.2), the first request the orchestrator sends to any store in a run. It
  creates the bridge tables and the key in one transaction with `INSERT OR IGNORE`, so a repeat, or two first
  contacts at once, return the same value. `identify` carries no `op_id` and writes no receipt: it is idempotent by
  construction. It answers `base_id`, `epoch`, `generation` and `last_op` (the newest receipt of the pair in this
  store, or null).
- Read paths never create the key: a store without it reports `base_id: null`, and `check` shows
  `store_id: none (not used by the bridge yet)` (T-ID-01).
- **First run of a pair**, in this order: `identify` (answers epoch 0, generation 0, `last_op` null) → the journal
  binds the store's path to that `base_id` and starts the pair at generation 1 → `begin_run` with `op_id` computed from
  that `base_id`, `expect_epoch` 0, `last_op` null, header generation 1 → the store records generation 1 and epoch 1
  (T-ID-06).
- A file copy carries the key along. A pair whose two ends, or two of whose source stores, report the same
  `base_id` is refused with `same_store` (T-ID-02).
- A store at a bound path that reports another `base_id` — the file was replaced — freezes the pair with
  `wrong_store`; nothing is written to it (T-ID-05).
- A dump of the base tables restored into a new file (backup scripts do this; it restores `meta` and
  `sqlite_sequence`) keeps the key, the tombstone key and the counters: identity alone does not detect a restore; the
  epoch and the last operation do (10).

### 3.2 Addresses

Every place that names a fact — links, receipts, approvals, batches, dream questions, `status`, logs — uses the
address `base_id:fact_id` (version: `base_id:fact_id@version_id`), never a bare `#12`: a Hermes side may have several
stores, and `#12` in each is a different fact (T-ID-03). Shown to a person, an address may be shortened to the store's
label (`profile`, `inbox`, …) and the number.

### 3.3 Which stores take part

| Side | Source (what may be sent) | Receiver (where received facts are written) |
|---|---|---|
| hermes | the stores the pair names; by default the profile store. Stores the user set apart (`scope` user / chat / thread) are **not** sent unless the pair names them | the **received store** `$HERMES_HOME/holographic-bridge/<pair>.db` |
| holomem | the global store; project stores only when named | the **inbox** `~/.holographic/bridge/<pair>/inbox.db` |

- Neither receiving store lives where its own side or a dream lists stores: not under `holographic-users/`,
  `holographic-chats/` (Hermes lists those in `backup_paths`, `__init__.py` around line 1490) nor under
  `~/.holographic/projects/` (agent-dreaming takes every `projects/*.db` as a profile) (T-PRIV-07).
- **Invariant v1:** nothing moves from the Hermes received store into a store of wider audience, by any path. Only
  holomem's inbox has a way on (`promote`, 13), because on the PC the main store has the same readers.
- A receiving store does not send text: `export` from it is refused with `not_a_source`, except `purpose: promote` on
  the holomem inbox (13) (T-ID-04). Forgets still travel from it (12).

### 3.4 What `bridge/1` adds to a store

In every store that takes part, created by `identify` (`CREATE TABLE IF NOT EXISTS`), none holding text:

| Table | Used for | Section |
|---|---|---|
| `bridge_receipts` | every operation applied to this store | 8.4 |
| `bridge_approvals`, `bridge_batches`, `bridge_rules` | the store as a source (and the inbox for promote) | 5 |

and the meta keys `bridge_store_id`, `bridge_epoch:<pair>`, `bridge_generation:<pair>`. The source tables live in the
source store, not in a file beside it, because the export filter reads approvals and rules **in the same snapshot** as
the facts (7.2). `forget` deletes the forgotten fact's approval rows in its own transaction (T-FGT-09).

## 4. What a fact carries

### 4.1 Transferred fields (a revision)

| Field | From | Note |
|---|---|---|
| `content` | current or head version | the text, exactly as stored |
| `category` | fact / version | changes in place, without a new version |
| `tags` | the plain part of `tags` (before `keywords: `) | changes in place |
| `keywords` | the part after the `keywords: ` marker | changes in place; same marker on both sides |
| `entities` | names linked to the fact, as `entities.name` | may grow on a repeated `add` without a new version; see the note below |
| `origin` | `src_origin` of the version | `said` / `confirmed` / `inferred` / null |
| `valid_from`, `valid_to`, `valid_to_exact` | the version | dates `YYYY-MM-DD` |
| `status` | `current` or `ended` | other statuses are never sent as a revision (7.2) |

Not transferred: trust, counters (`retrieval_count`, `helpful_count`, `unhelpful_count`), confirmations, every
`src_*` field but `origin`, `src_workspace`, HRR vectors, embeddings, experience rows, entity aliases. The store
written records its own source fields: `via=bridge`, `platform=<side the operation comes from>`,
`session_id=<op_id>`, `origin` from the revision (T-APL-08).

**An ended revision carries no names: `entities` is `[]` on both sides.** Both plugins remove an ended fact's entity
links; Hermes keeps the names declared on the closed version (`version_names`, written on `end` too), holomem 0.13.1
writes `version_names` only when a change, correction or update closes a version. Taking those would make the same
`end` give different revisions on the two sides, so neither does; the `end` rule (5.2) uses the core fingerprint,
which leaves names out (T-APR-04).

**Fields are taken as stored.** `content`, `category`, `tags` and each keyword are read and written byte for byte:
no trimming, no case folding, no dropping of keywords equal but for case. Sorting the keywords (4.2) is done for the
fingerprint only; the revision on the wire keeps the stored order (T-REV-04).

### 4.2 Fingerprints

`version_id` alone does not pin what was approved: category, tags, keywords and names change in place, and `end`
keeps the head's id.

**Serialisation.** Every hash input in this specification is a JSON array serialised exactly as Python's
`json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)` and encoded as UTF-8, with no trailing
newline: strings with `"` and `\` escaped and U+0000–U+001F escaped as `\uXXXX` (or `\b \f \n \r \t`), other
characters as themselves; integers in decimal; `null`, `true`, `false`. Both plugins are Python and use exactly this
call.

**Keywords** are taken as stored (each string unchanged, case kept) and sorted by `(s.casefold(), s)`. **Entity keys**
are the store's own name keys (`entity_key`, rules 4 on holomem, 5 on Hermes), sorted by code point.

```
fp_key           = HMAC-SHA256(tombstone_key, b"bridge-fingerprint/1")
fingerprint      = "f1:" + hex(HMAC-SHA256(fp_key, ser(["rev/1", content, category, tags, keywords, entity_keys,
                                                        origin, valid_from, valid_to, valid_to_exact, status])))
core_fingerprint = "c1:" + hex(HMAC-SHA256(fp_key, ser(["core/1", content, category, tags, keywords])))
```

- Keyed, so a fingerprint kept outside the text does not confirm a guessed text (the same reason tombstones are
  HMACs). A fingerprint is comparable only with fingerprints **of the same store** (T-REV-02); equality across stores is
  asked of the store itself (`lookup` with `compare`, 8.3).
- `content` is taken as stored (no normalisation): a changed comma is a new revision.
- `vectors.json` holds cases that tell the readings apart: keywords given in another order give the same fingerprint,
  `room` and `Room` different ones, `["a", "B"]` sorts as `a, B` (code-point order would give `B, a`) (T-REV-03).

### 4.3 Digest

The tombstone hash a store already writes on forget: `HMAC-SHA256(tombstone_key, normalize(text))` as lowercase hex,
where `normalize` = NFKC, casefold, whitespace collapsed to single spaces, then the characters ` .!?;,` stripped from
**both** ends — identical in both plugins (`history.py:normalize`, `digest`). `export` gives the digest of each
revision it sends, `apply` and `lookup` the digest of the target's text, so a link keeps both sides' digests and a
later tombstone on either side can be matched (12.1). The tombstone key never leaves its store.

## 5. Approval: batches, owner, rules

Three actions, never folded into one (T-APR-01):

| Action | Who | Effect | Row |
|---|---|---|---|
| **approve sending** | owner, on the source's side | the revision may leave the source store | `bridge_approvals.decision = send` |
| **allow moving on** | owner, PC only | an inbox revision may be promoted into the main store (13) | `decision = move`, in the inbox |
| **confirm truth** | anyone, the usual `confirmed` feedback | not part of the bridge | — |

### 5.1 Batches

Candidates are queued in **batches** of at most 10 facts of one topic (entity or category) by the dream of the
sending side (`bridge candidates --json` gives addresses and fingerprints; the dream loads the text only to show it).
What is shown is one batch of every waiting fact, up to 50 (revisions 4 and 5, below).
A batch is recorded when shown:

```sql
CREATE TABLE IF NOT EXISTS bridge_batches (
    batch_id  TEXT PRIMARY KEY,          -- random hex
    pair      TEXT NOT NULL,
    purpose   TEXT NOT NULL,             -- send / move
    items     TEXT NOT NULL,             -- JSON [[ordinal, "base_id:fact_id", "f1:…"], …], fixed at showing
    shown_at  TEXT NOT NULL,
    state     TEXT NOT NULL DEFAULT 'open'   -- open / resolved / expired
);
```

- The dream's queue keeps addresses and fingerprints only; the text is loaded at the moment of showing, so a forget at
  the source leaves no copy in the queue (T-APR-09).
- The person is told, with the first batch, that the text shown enters the model's context and the history of the DM
  (Hermes) or the session (PC).
- A dream that skips nights with nothing to do (Hermes's pre-check) counts pending bridge candidates as work
  (T-APR-10). Without a configured pair the bridge step of a dream says nothing.
- **The agent picks first (revision 4 on Hermes, revision 5 on holomem).** The owner's word (10.12.2026): the agent
  should not put every waiting fact to them, ten at a time. When the owner asks, the sending side (Hermes; on the PC
  `holomem bridge show`, for `send` and `move` alike) shows the agent **one batch of every waiting fact**,
  topic after topic, up to 50 (each item with its topic). In the same turn the agent may **keep facts back on its own**
  — technical ones about its own work and setup, transient, outdated, duplicates — with `exclude`: an `exclude`
  decision of the batch, `decided_by = 'agent'` (T-APR-12b). Keeping back never sends anything, so it needs no
  owner's message; the batch stays open. The owner is then shown only what is left, with one question for all of it;
  the answer applies to the batch's items not decided yet (an item the agent kept back stays kept back, even under
  "all"), and `undo` takes back the agent's exclusions with the owner's — those of the numbers the owner names, or
  all of the batch's. The agent never approves (T-APR-11 stands), tells the owner how many facts it kept back and
  of what kind, and keeps nothing back once the owner has answered. **It never keeps back a fact the pair already
  sent or moved** (an approval of an earlier revision): an exclusion is of the whole fact, so it would freeze the
  other side's copy at its old revision — no change and no end would follow — without the owner's word; such an
  item is answered `already_sent` and stays the owner's to decide (T-APR-12d).
  "Never such" in a batch of several topics names the topic (a name or a category a fact of the batch has). The
  queue the dream counts keeps its batches of at most 10 facts of one topic. On the PC the agent is the session that
  runs the dream's skill: `holomem bridge exclude <pair> <batch_id> N…` keeps back (`decided_by = 'agent'`),
  `holomem bridge undo <pair> <batch_id> [N…]` takes back the exclusions of those numbers, or without numbers all
  of a batch's exclusions and its "never such" rule (T-APR-12c).

The answer ("all", "all but 3", "none", "never such") is resolved against `items` as stored, not against a batch built
again (T-APR-02). An item whose current fingerprint differs from the stored one is **not** approved even if the answer
covers it: it becomes `changed_since_approval` and returns as a new question (T-APR-03).

### 5.2 Approvals

```sql
CREATE TABLE IF NOT EXISTS bridge_approvals (
    pair        TEXT NOT NULL,
    fact_id     INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,           -- the approved revision
    batch_id    TEXT,
    decision    TEXT NOT NULL,           -- send / exclude / move
    decided_at  TEXT NOT NULL,
    decided_by  TEXT NOT NULL,           -- the owner id that answered (Hermes user id, or 'local')
    PRIMARY KEY (pair, fact_id, fingerprint, decision)
);
```

- An approval names one revision. A later revision of the same fact needs its own approval (`newer_unapproved`, 11),
  except the changes that carry no new text (T-APR-04):
  - an **end**: the fact is ended and its **core fingerprint** equals the link's agreed core fingerprint — only the
    status and dates changed. The full fingerprint is not used here: an ended fact's names are not comparable (4.1);
  - a **revert** back to a revision approved before: its approval row is still there (rows are per fingerprint);
  - a **forget**: it carries no revision at all.
- Withdrawing an approval stops new revisions, never the forget of copies already sent (T-APR-05).
- **Nothing goes back where it came from (revision 5).** A source offers no fact that a bridge brought into it — one
  with an `add` (a promote's first step included) or `link` receipt of any pair. With both directions set up as two
  pairs (`<pair>-in` moving the agent's facts into the PC's main store, `<pair>-out` sending from that store), the
  agent's own facts would otherwise be offered back to it (T-APR-13).

### 5.3 Who may answer

`bridge resolve` accepts an answer only from the owner:

- Hermes: only through a handler that reads the author from the gateway's trusted turn context (profile, platform,
  user id, chat type and chat id), in the owner's DM with the agent; the text of a message is not trusted to name the
  author. A cron job, a subagent or a turn without identity cannot resolve (`not_owner`, T-APR-06).
- holomem: the local session that runs the dream skill.

### 5.4 Rules of a pair

```sql
CREATE TABLE IF NOT EXISTS bridge_rules (
    pair       TEXT NOT NULL,
    direction  TEXT NOT NULL,            -- 'hermes->holomem' / 'holomem->hermes'
    kind       TEXT NOT NULL,            -- exclude_entity / exclude_category
    value_key  TEXT NOT NULL,            -- entity name key / category, compared exactly
    added_at   TEXT NOT NULL,
    from_batch TEXT,                     -- the answer "never such" it came from
    PRIMARY KEY (pair, direction, kind, value_key)
);
```

- `exclude_entity` matches the store's entity name key exactly; `exclude_category` matches the category exactly. No
  fuzzy match.
- A name the owner chose to exclude is kept as its plain key, and `check` shows it (T-APR-07).
- **Rules are applied with the fingerprint, in the export snapshot** (7.2): a rule added after approval excludes the
  fact (`excluded`) even though the approval stands (T-APR-08).
- Relevance ("not about you": someone else's devices, servers, people outside the owner's circle) is judged by the
  owner's agent when the batch is shown: it may keep such facts back itself (5.1, revisions 4 and 5) and says so;
  everything it does not keep back is the owner's answer.

## 6. Wire format and transport

### 6.1 Messages

- One JSON document per call, UTF-8 **bytes** on stdin / stdout, at most 8 MiB.
- Every request and answer has `"protocol": "bridge/1"`.
- Unknown keys are refused (`unknown_field`), not dropped, at every level: the request, each operation, `revision`,
  `expect`, `identity`, each `lookup` item. A newer orchestrator's condition must not be silently ignored by an older
  endpoint (as holomem's tools refuse unknown arguments) (T-WIRE-02).
- The endpoint checks in this order and answers the first failure, writing nothing and echoing no part of the input
  (T-WIRE-01..03):

| Step | Defect | Code | Fixture in `dirty/` |
|---|---|---|---|
| 1 | not UTF-8, a BOM, UTF-16, empty or blank input, not one JSON document (truncated, data after it), not an object, a key twice in one object, `NaN` / `Infinity`, a lone surrogate (`\ud800`) in a string | `bad_request` | `bad-utf8`\*, `bom.json`, `utf16`\*, `empty.txt`, `whitespace.txt`, `truncated.json`, `trailing-garbage.json`, `not-object.json`, `duplicate-keys.json`, `nan.json`, `lone-surrogate.json` |
| 2 | `protocol` is not `bridge/1` | `protocol_mismatch` | `wrong-protocol.json` |
| 3 | an unknown key at any level | `unknown_field` | `unknown-field.json`, `unknown-field-op.json`, `unknown-field-revision.json`, `unknown-field-expect.json` |
| 4 | an unknown `op` or `kind` | `unknown_op` | `unknown-op.json` |
| 5 | a field missing, of the wrong type or out of range | `bad_request` | — |

\* not kept as files: the repository root is the Claude plugin directory, whose validator reads every file as
UTF-8 text. `dirty-derived.json` describes them as text (which bytes of `control-valid.json` to replace by which hex,
or which encoding to re-encode it in), and a test builds them when it runs. Every file in `dirty/` is UTF-8 without a
NUL byte, with no `.bin` name (Hermes' install scan takes any `.bin` for a binary it cannot scan and marks the
plugin `caution`, which stops its automatic update), and the fixtures are kept byte for byte (`-text` in
`.gitattributes`: a Windows checkout must not turn their LF into CRLF).

`dirty/control-valid.json` is the request every other file is made from by one defect; it must be accepted, and
undoing each file's defect must give it back byte for byte (so each file fails for its own reason).

Error answer (whole request refused):

```json
{"protocol": "bridge/1", "error": {"code": "bad_request"}}
```

Exit codes: 0 — answered (operations may still have been refused, see each `result`); 2 — request refused as a whole
(steps 1–5, `wrong_store`); 3 — store not usable (`no_store`, `store_too_new`, locked beyond the timeout) or
`internal_error` (an exception inside the endpoint: answered with the code only, never its message). Nothing but the
answer is written to stdout; stderr carries at most one line `bridge: <code>`. Every exit, 2 and 3 included, comes
with a complete answer on stdout.

### 6.2 Endpoints and launchers

| Side | Command | Notes |
|---|---|---|
| holomem | `holomem bridge endpoint --db <path>` | through the same launcher as the installed plugin (`uv run` of the Claude Code plugin, or `uv tool`); the orchestrator never assumes `holomem` is on PATH |
| hermes | `python -m <launcher> endpoint --hermes-home <dir> --db <path>` | a public launcher of the plugin that loads Hermes core and the plugin as a package; profile and store path are explicit arguments, never guessed; no site-specific wrapper |

One command serves every request; `op` in the request says which.

- The store path and profile are checked **before** the store is opened for writing (Hermes runs DDL on open): a
  missing file is `no_store` (only `identify` with `create: true` may create a receiving store), a history newer than
  the endpoint knows is `store_too_new` (T-WIRE-04).
- A child process the orchestrator starts gets the request through a pipe (`stdin=PIPE`), never `DEVNULL`, and its
  bytes are decoded as UTF-8 explicitly, independent of the console code page (T-WIRE-05).

### 6.3 ssh

`ssh -o BatchMode=yes -o ConnectTimeout=15 -T <host> <fixed command>`; the remote command is fixed by the pair's
configuration and carries no text; the request goes through the pipe.

**An answer is an answer, whatever the exit status.** The orchestrator reads stdout first: one complete JSON object
with `"protocol": "bridge/1"` is the endpoint's answer, and is handled exactly as the same answer from a local
endpoint — exit 2 or 3 with an error answer is the endpoint refusing, not the transport failing. Only the absence of
an answer is `transport_failed`: ssh's own failure (exit 255), a timeout, empty or unparseable stdout, or a document
without `protocol`. Operations of a request that got no answer become `sent` (unknown outcome) and are recovered by
receipt lookup (9.5) (T-WIRE-06).

| Layout | v1 |
|---|---|
| 1. Hermes and Claude/Codex on one PC | supported: two local launchers |
| 2. Hermes on a VPS, Claude/Codex on the PC | supported (pilot): the PC runs, Hermes is reached by ssh |
| 3. Both on one VPS | not supported yet |
| 4. Hermes on the PC, Claude/Codex on a VPS | not supported yet |

### 6.4 Known limits of the transport

On a timeout the orchestrator kills the endpoint's whole process tree: on Windows `taskkill /T` from the endpoint's
pid, elsewhere the endpoint's own process group. Two cases stay outside it in v1:

- **Windows: a launcher that exits before its child.** When the launcher has already exited and a process it started
  still holds the answer pipe, `taskkill /T` no longer finds that process from the launcher's pid: it is not killed and
  may run on. The launchers of 6.2 (`uv run`, the `python.exe` of a venv) wait for their child, so this takes a
  launcher that does not; closing it would need a Windows Job Object.
- **An endpoint that never reads its stdin.** When the process holding the request pipe does not read it, the
  orchestrator's thread writing the request stays blocked, the request in its memory, until that process exits. An
  endpoint of 6.1 reads its request first.

In both cases the call itself returns no later than its timeout plus 5 seconds, with `transport_failed`: the
operations stay `sent` and are recovered by receipt lookup (9.5).

## 7. `export`

Read-only (rule 7): one read transaction, one snapshot.

### 7.1 Request

```json
{"protocol": "bridge/1", "op": "export", "pair": "p1", "generation": 1, "store": "<base_id>",
 "linked": [{"fact_id": 9, "agreed_version": 11, "agreed_fingerprint": "f1:…", "agreed_core_fingerprint": "c1:…"}],
 "candidates": true}
```

`linked`: the store's facts the orchestrator has links for, with the agreed state. `candidates`: also list approved
facts not yet linked. `purpose`: absent (send) or `promote` (13; holomem inbox only).

### 7.2 Answer

Header: `side`, `base_id` (null for a store never identified), `epoch`, `generation`, `last_op`. Facts, approvals,
rules and tombstones are read in **one snapshot**. For every fact asked for or approved:

| `status` | Meaning | Text? |
|---|---|---|
| `current` / `ended` | the fact; `fingerprint`, `core_fingerprint`, `digest`; `revision` only when sendable | `revision` (the text) only when **its own fingerprint** has a `send` approval (`move` for `purpose: promote`). An end of the agreed revision (5.2) travels without text: the entry carries `valid_to` and `valid_to_exact` instead of `revision` (revision 3, review of F2) |
| `newer_unapproved` | linked, but its revision moved on and the new one is not approved | no |
| `changed_since_approval` | approved, never sent, and it changed since | no |
| `excluded` | a rule or an `exclude` decision covers it | no |
| `screened` | approved, but a field of it holds a password, a key or a token by the store's screen of today; held back by the source, since the receiver's screen (8.3) would see it only after it was sent | no |
| `merged_into` | merged into another fact; `into` = address | no |
| `forgotten` | tombstone; `digests` = its tombstone digests | no |
| `unknown` | no such fact and no tombstone | no |

For a linked fact the entry also has:

- `agreed_now` — the status the **agreed version** has now: `current`, `changed`, `corrected`, `ended`, `merged`, or
  `gone` (no longer in the history). The closing status is written on the closed version itself, so this, not the
  versions after it, tells a change from a correction (11, rows 3–4);
- `history_since_agreed` — the versions after the agreed one by `version_id`, `status`, `fingerprint` (no text), so the
  orchestrator can tell `revert` and `resume` from a new change.

Fingerprint, approvals and rules are evaluated in the same snapshot the packet is built from; a text is emitted only
after all three passed (T-EXP-01). Nothing but `export`'s stdout carries text; the orchestrator reads it into memory
and never stores it (T-EXP-02). Example: `messages/export-request.json`, `export-answer.json`.

## 8. `identify`, `lookup`, `apply`

### 8.1 Request header

| Field | `identify` | `lookup` | `apply` |
|---|---|---|---|
| `protocol`, `op`, `pair` | required | required | required |
| `store` (base_id) | required for `export` | required (or null before the first `identify`) | — |
| `generation` | optional on `export` and `lookup`, for the record (8.8) | | |
| `dst_base` | — | — | required |
| `generation` | — | — | required |
| `epoch` | — | — | required: the value this run's `begin_run` set in this store (or sets, when `ops` starts with it) |
| `src_side` | — | — | required: `holomem` / `hermes`, the side the operations come from (for a forget carried back, the side it was made on; for promote, `holomem`); written to each receipt |
| `create` | optional, `true` only for a receiving store | — | — |
| `items` / `ops` | — | required | required, non-empty |

### 8.2 `identify` and `lookup` (no receipts)

`identify` — 3.1. Answer: `base_id`, `epoch`, `generation`, `last_op`. Example: `messages/identify-*.json`.

`lookup` — read-only, two kinds of item (example `messages/lookup-*.json`):

| Item | Answer |
|---|---|
| `{"op_id": …}` | `receipt`: the stored row's kind, result and `target` snapshot after the operation (null: no receipt), and `target_now`: the target's current state |
| `{"target": fact_id}` | `state`: `status` (`current` / `ended` / `merged` with `into` / `forgotten` with `digests` / `unknown`), `version_id`, `fingerprint`, `digest`, `group` |
| `{"target": fact_id, "compare": revision}` | the same, and `compare`: `same` (the fingerprint this store computes for the revision, with the target's own names, equals the target's), `same_core` (only the core fingerprints are equal: the same text, other dates or status), or `different` |

`group` is the sorted list of fact ids merged into the target (empty when none). In the holomem inbox, the state of a forgotten fact carries `moved: true` when its forget was a promote cleanup (a `promote_clear` receipt flagged `moved`), so the orchestrator tells a move from an owner's forget by the store, not by its journal (10.4). `compare` sends a source text to the
store that already holds an approved copy of it; the answer is a code.

### 8.3 `apply`: the operations

Every operation runs in **its own write transaction**, in order, through the write handlers. Inside that transaction,
**before** its own guards, in this order:

1. `dst_base` is this store's `bridge_store_id` — else the whole request is refused, `wrong_store`;
2. a receipt with this `op_id` exists → answer `repeat` with the stored result and the target's current state;
   nothing else is checked or written (8.5);
3. the header `generation` equals the store's — else `wrong_generation` (only `begin_run` may raise it);
4. the header `epoch` equals the store's — else `epoch_mismatch` (only `begin_run` changes it).

Then the operation's own guards. A refusal is a result: it gets a receipt like a success, so a repeat returns it.
`target` is always a fact id **in the store written**; `src` is `base_id:fact_id@version_id` of the fact the operation
comes from. Every write operation's answer carries `target` (fact id, version id, fingerprint, status, digest, group)
as it is **after** the operation.

| `kind` | Required fields | Effect | Guards in the transaction (refusal codes) | Success |
|---|---|---|---|---|
| `begin_run` | `op_id`, `expect_epoch`, `last_op` | raise the epoch by one; record a higher header `generation` | `last_op` not null and no such receipt → `rolled_back`; store epoch ≠ `expect_epoch` → `epoch_mismatch` (the answer gives the store's epoch); lower header generation → `wrong_generation` | `epoch` |
| `add` | `op_id`, `src`, `src_fingerprint`, `revision` | new fact | current fact with this text → `exists` (with its state); tombstone (`forgotten_match`) → `forgotten_here`; closed version of any fact, `corrected` included (`past_version` over `changed`, `ended`, `corrected`) → `past_version_here`; merged copy's text (`merged_match`) → `merged_here`; screen → `screened` | `added` |
| `link` | `op_id`, `src`, `src_fingerprint`, `revision`, `target`, `expect` | nothing but the receipt: names an existing fact here as the copy (`kind=foreign`, 9.2) | target not in `expect` → `changed_since`; target's text ≠ `revision.content` → `not_same_text`; no confirmations, no names added | `linked` |
| `change` | `op_id`, `src`, `src_fingerprint`, `revision`, `target`, `expect`; optional `restore_of` | new version of the target (`change`) | `expect` (8.6); tombstone → `forgotten_here`; closed version of **another** fact → `past_version_here`; another current fact with this text → `exists` (the plugin's own `change` would end the target instead: refused); screen → `screened` | `changed` |
| `correct` | as `change` | the target's version closed as `corrected`, the revision current | as `change` | `corrected` |
| `end` | `op_id`, `src`, `src_fingerprint`, `target`, `expect`, `valid_to`, `valid_to_exact` | close the target as `ended` | `expect`; already ended → `already` | `ended` |
| `resume` | as `change` | change of an ended target (`change` with `resume`) | `expect` names the ended head; as `change` | `resumed` |
| `revert` | `op_id`, `src`, `src_fingerprint`, `target`, `expect`, `restore_of` | the target's own `revert` | `expect`; the version the revert would make current is not `restore_of` → `changed_since`; tombstone of its text → `forgotten_here`; screen → `screened` | `reverted` |
| `forget` | `op_id`, `src`, `src_fingerprint`, `target`, `identity`, `expect_group` | the target's `forget` | 12.2: identity → `not_same_fact`; a merged copy → `target_merged`; merge group ≠ `expect_group` → `group_changed`; gone already → `already`. **Not** checked: the target's current version or fingerprint (a forget wins over an edit) | `forgotten` (with `scrub`, `merged_copies`) |
| `promote_add` | `op_id`, `src` (inbox address), `src_fingerprint`, `revision` | 13, step 1, in the main store | as `add` | `added` |
| `promote_bind` | `op_id`, `src`, `src_fingerprint`, `target` (inbox fact), `expect`, `main`, `main_op` | 13, step 2, in the inbox | `expect`; no `move` approval for `expect.fingerprint` → `not_approved` | `bound` |
| `promote_clear` | `op_id`, `src`, `src_fingerprint`, `target`, `expect`, `bind_op` | 13, step 3, in the inbox | no `bind_op` receipt → `not_approved`; inbox copy has a tombstone and no `moved` receipt → `user_forgotten`; not in `expect` → `changed_since` | `moved` |

`restore_of` (on `change`, `resume`, `revert`): the version of the target the source's restore corresponds to. The
target's own closed versions never refuse a write of their text; a closed version of any **other** fact always does
(`past_version_here`). When `restore_of` is given, it must name a version of the target holding exactly this text,
else `past_version_here` (T-APL-03). Example of every kind: `messages/apply-request.json` with its
answer `apply-answer.json`; refusals: `apply-refusals.json`.

### 8.4 Receipts

```sql
CREATE TABLE IF NOT EXISTS bridge_receipts (
    op_id                 TEXT PRIMARY KEY,
    pair                  TEXT NOT NULL,
    generation            INTEGER NOT NULL,
    kind                  TEXT NOT NULL,
    src_side              TEXT NOT NULL,   -- from the request header
    src_base              TEXT NOT NULL,
    src_fact_id           INTEGER,
    src_version_id        INTEGER,
    dst_base              TEXT NOT NULL,
    target_fact_id        INTEGER,
    target_version_before INTEGER,
    target_version_after  INTEGER,
    target_fp_after       TEXT,            -- this store's fingerprint of the target after the operation
    target_status_after   TEXT,
    target_digest_after   TEXT,            -- this store's digest of the target's text after the operation
    target_group_after    TEXT,            -- JSON list of fact ids merged into the target
    peer                  TEXT,            -- promote: the other copy's address
    result                TEXT NOT NULL,   -- a code of 8.7
    flags                 TEXT NOT NULL DEFAULT '',  -- comma list: target_forgotten, moved
    at                    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bridge_receipts_target ON bridge_receipts(dst_base, target_fact_id);
```

- Written in the **same transaction** as the operation, refusals included (T-RCP-01). `begin_run` writes one too.
- No text. The `*_after` columns are the agreed state the orchestrator adopts after a lost answer (9.5).
- A receipt outlives the target's forget; the forget's transaction sets `target_forgotten` on every receipt of the
  target (T-RCP-02).
- An older release opening the store ignores the table (T-RCP-03). Example: `messages/receipt-row.json`.

### 8.5 `op_id` and repeats

```
op_id = "op1:" + hex(HMAC-SHA256(pair_key, ser(items)))      ser: the serialisation of 4.2

write operations: items = ["bridge-op/2", generation, epoch, src_base, dst_base, src_fact_id, src_version_id,
                           src_fingerprint, kind, expected_target]          epoch: the request header's (8.1)
begin_run:        items = ["bridge-run/1", generation, base_id, expect_epoch + 1]   (the epoch it sets)

expected_target = null                                                  for add, promote_add
                = "<dst_base>:<target>@<expect.version_id>|<expect.fingerprint>"   for link, change, correct, end,
                                                                                     resume, revert, promote_bind,
                                                                                     promote_clear
                = "<dst_base>:<target>@<identity.version_id>|<identity.digest>"    for forget
```

`src_fingerprint` is the fingerprint, in the source store's key, of the revision the operation stands for (for `end`,
the ended revision; for `forget`, the last agreed one). `vectors.json` gives the exact bytes (`bytes_utf8`) and the
result of each case.

- Different for `add` and a later `end` of the same fact; for two source stores that both have `#12` at version 12
  (T-RCP-04); for a new revision of metadata at the same `version_id` (T-RCP-05); for the next generation.
- **Different for the same transition in two runs** (revision 3). `end` and `revert` keep version ids, so a fact
  ended, reverted and ended again with the same date gives the second `end` the same source version, fingerprint and
  expected target as the first; without `epoch` the receiver would answer `repeat` and never end the fact again. The
  header epoch rises once per run (10.1), so one run never carries one transition twice (row 21 of 11: only the last
  state travels), and two runs never share an `op_id` (T-RCP-08).
- **A retry uses the stored `op_id`, never a recomputed one.** An intent left `sent` is recovered in a later run by
  `lookup` of the `op_id` the journal holds (9.5); only when no receipt answers is the operation planned again, and
  then it gets the new run's `op_id` (the old one never reached the store, so nothing is applied twice).
- A repeat with a known `op_id` writes nothing and answers `repeat`, the stored result (`then`) and the target's
  **current** state, `forgotten` included (T-RCP-06). That closes "the answer was lost, the target's text was changed
  since, the repeat brings the old text back" (T-RCP-07).

### 8.6 Expected state

`expect` is `{"fact_id", "version_id", "fingerprint", "status"}` of the target as the link last agreed it. In the
operation's transaction the store compares **all** of it with its target: the version id through the plugin's own
`expecting` (with `resume` for `resume`), and the fingerprint and status beside it (the fingerprint covers the dates).
Any difference is `changed_since` with the target's current state, nothing written (T-APL-01: category changed in
place; T-APL-02: `end` kept the head id). `forget` has no `expect` (12.2).

### 8.7 Codes

| Code | Meaning | Written |
|---|---|---|
| `added`, `linked`, `changed`, `corrected`, `ended`, `resumed`, `reverted`, `forgotten`, `bound`, `moved` | done | the change and its receipt |
| `epoch` | `begin_run` raised the epoch; `epoch`, `generation` follow | meta and receipt |
| `repeat` | the `op_id` was applied before; `then` (stored result) and `target` (now) follow | nothing |
| `exists` | the text is a current fact here: link it | receipt |
| `forgotten_here` | the text matches a tombstone here | receipt |
| `past_version_here` | the text is a closed version (`changed`, `ended`, `corrected`) of a fact here | receipt |
| `merged_here` | the text is a merged copy's here | receipt |
| `changed_since` | the target is not in the expected state | receipt |
| `target_merged` | the target was merged into another fact (`into`) | receipt |
| `target_forgotten` | the target is gone | receipt |
| `not_same_fact` | `forget`: the identity does not hold (12.2) | receipt |
| `not_same_text` | `link`: the target says something else | receipt |
| `group_changed` | `forget`: other facts were merged into the target since | receipt |
| `screened` | the write screen refused the text (no reason given: the reason may quote it) | receipt |
| `already` | idempotent no-op (end of an ended fact, forget of a forgotten one) | receipt |
| `not_approved` | promote without the owner's `move` approval or without its earlier step | receipt |
| `user_forgotten` | promote step 3: the owner forgot the inbox copy | receipt |
| `rolled_back` | `begin_run`: the receipt of `last_op` is missing (10.2) | nothing |
| `epoch_mismatch`, `wrong_generation` | the store is not where the orchestrator thinks | nothing |
| `wrong_store`, `same_store` | another file at the path; two ends of one file | nothing |
| `no_store`, `store_too_new`, `not_a_source`, `not_a_receiver`, `not_owner`, `internal_error` | set-up and endpoint errors | nothing |
| `bad_request`, `unknown_field`, `unknown_op`, `protocol_mismatch` | the request (6.1) | nothing |
| `transport_failed`, `frozen`, `busy` | the orchestrator's own (no answer; pair frozen; another run holds the lock) | — |

### 8.8 Shapes of answers (revision 3)

The two F1 implementations agreed on these readings where revision 2 was silent; they are normative now.

- **State of a fact**, wherever an answer carries one (`target`, `target_now`, `state`, `then.target`): `{fact_id,
  version_id, fingerprint, status, digest, group}` for `current` / `ended`; `{fact_id, status: "merged", into:
  "<base_id>:<fact_id>"}`; `{fact_id, status: "forgotten"}`, with `digests` only in `lookup` by target;
  `{fact_id, status: "unknown"}` when the store holds neither versions nor a tombstone for it; `{fact_id, status:
  "unsettled"}` (below). A receipt's snapshot (`then.target`, `lookup` by `op_id`) is all of its `*_after` columns.
- **Unsettled facts.** A release older than the history schema may have written a `facts` row that its history does
  not hold yet (a row without versions, or a text other than its head version's). Read paths cannot settle it (rule 7),
  so `export` and `lookup` answer `status: unsettled` with no fingerprint and no text, and the orchestrator plans
  nothing for that fact in this run; `check` counts them. A write transaction settles the history before its own
  guards (8.3), so the next run sees the settled state (T-APL-09).
- **Header refusals** (`wrong_store`, `wrong_generation`, `epoch_mismatch`, `rolled_back`) write no receipt and carry
  no `target`. `epoch_mismatch` carries the store's `epoch`, for every kind, not only `begin_run`. A store without a
  `bridge_store_id` answers `apply` with `wrong_store`: it needs `identify` first.
- **`lookup` names its store.** `store` other than the store's `base_id` — including `null` once the store has one —
  refuses the whole request with `wrong_store` (exit 2) (T-ID-07).
- **`begin_run`'s receipt**: `src_base` = the store's own `base_id`, `src_fact_id`, `src_version_id` and every
  `target_*` null, `result` = `epoch`. Its repeat answers `{"result": "repeat", "then": {"result": "epoch",
  "generation": <the receipt's>}, "now": {"epoch", "generation"}}`; the epoch the lost `begin_run` set is
  `expect_epoch + 1` of the journal's intent — the store keeps no copy of it.
- **A refusal with a target** (`exists`, `changed_since`, `not_same_text`, `target_merged`, `target_forgotten`, …)
  fills the receipt's `target_version_before` with the head before the operation and the `*_after` columns with the
  target's state at the refusal, and the answer carries that state as `target`. `lookup` of a receipt without a
  target (`forgotten_here`, `screened`, …) answers `receipt: {kind, result}` with neither `target` nor `target_now`.
- **`link`** checks the whole `expect` first — a forgotten or merged target is `changed_since` with its state — and
  then the text, compared literally (no trimming): `not_same_text`.
- **`compare`** against a target with no revision (forgotten, merged, unknown, unsettled) is `different`.
- **An endpoint writes only into a store meant for it** (review of F2: a mistaken or hostile orchestrator could
  otherwise write received facts into a shared store, which a group then reads). `apply` on a store without
  `bridge_role:<pair>` = `receiver` accepts only `begin_run`, `forget` (a forget carried back to a source) and, on
  holomem, in the store configured as the main store: `promote_add`, and `change`, `correct`, `end`, `resume`,
  `revert` of a target that store holds a `promote_add` receipt of the pair for (a `promote_add` receipt with result
  `added`; a fact promoted there, so a source's
  later edit still reaches it; the PC's main store has the inbox's readers, 3.3). Any other kind or target refuses
  the whole request with `not_a_receiver` (exit 2), nothing written. `identify` with `create: true` is accepted only for the path the
  side itself assigns to the pair's receiving store (Hermes: `$HERMES_HOME/holographic-bridge/<pair>.db`; holomem:
  `<home>/bridge/<pair>/inbox.db`), and only while that store holds no fact or already has the role; otherwise
  `bad_request`, nothing written (T-ID-08).
- **An owner's answer needs the owner's message.** On Hermes, a batch shown in a turn cannot be resolved in the same
  turn: `resolve` in the turn that showed the batch is refused (`not_owner`), so a model cannot show and approve
  without the owner speaking in between (T-APR-11).
- **A receiving store knows it is one.** `identify` with `create: true` creates the store if missing and writes the
  meta key `bridge_role:<pair>` = `receiver` with `INSERT OR IGNORE`, in the transaction that writes
  `bridge_store_id`; `export` from a store with that key answers `not_a_source` (exit 2) unless the request has
  `purpose: promote` and the side is holomem (T-ID-04). Without `create` the key is never written, so a source never
  becomes a receiver by accident; `identify` with `create: true` on a store that already is a source of the pair
  (it holds `send` approval rows of the pair; `move` and `exclude` rows are the inbox's own, 5.2) is `bad_request`.
- **Read paths check no header.** `export` and `lookup` carry `generation` for the record only: they answer from any
  generation and report the store's own in the header; the orchestrator compares.
- **`add` of an ended revision** (an approved fact that ended before it was first sent) adds the fact and ends it with
  the revision's `valid_to` / `valid_to_exact` in the same transaction. `valid_to` missing, or earlier than
  `valid_from`, is `bad_request` with nothing written; a fact ended on the day it started (`valid_to = valid_from`) is
  accepted.
- **What a store accepts as a revision** (checked as step 5 of 6.1, `bad_request` for the whole request): `content`
  non-empty and equal to itself with edge whitespace removed (both plugins store stripped text, so another text could
  not round-trip byte for byte); `category` non-empty; each keyword non-empty, with no comma, line break or edge
  whitespace (the stored separator is `", "`); all ten fields of 4.1 present. `pair` matches
  `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`. `expect.fact_id` equals `target`; `expect.status` is `current` for `link`,
  `change`, `correct` and `end`, `ended` for `resume`, either for `revert`.
- **A value the store refuses inside an operation** — a date in its future by its own clock, an end before the start, a
  start not after the current version's — rolls that operation back and answers it `bad_request` with **no** receipt;
  the other operations of the request still run and the exit is 0. The orchestrator plans the fact again next run (a
  date in the receiver's future is usually a time-zone edge of one day).
- **`change`, `correct`, `resume` of an ended revision** (the source changed a fact and then ended it between two runs:
  only the last state travels) write the revision and then end it with its own `valid_to` / `valid_to_exact`, in the
  same transaction, as `add` does.
- **`change` / `correct` with the target's current text** change category, tags, keywords and names in place, with no
  new version; names are added, never removed.
- **`end` of a target already ended** at `expect.version_id` is `already`, checked before `expect`.
- **`revert`**: the version it would make current is the ended head (undoing an end) or the version the current one
  superseded; that not being `restore_of`, or nothing to revert, is `changed_since`; another current fact holding that
  text is `exists`.
- **`forget` of a target that is gone**: a tombstone holding `identity.digest` → `already`; a tombstone without it, or
  no versions and no tombstone → `not_same_fact`.
- **Receipts of a target forgotten later** carry `target_forgotten`, the forget's own receipt included.
- **`export` lists** the `linked` facts in request order (`linked` required, may be empty), then, with `candidates:
  true` (default false), every fact with a `send` approval row of the pair that is not linked, by `fact_id`. Order of
  statuses: `unsettled` → `forgotten` / `merged_into` / `unknown` → `excluded` → approval. `excluded`: a rule of the
  direction `<this side>-><other side>` matches, or **any** `exclude` decision of the pair stands for the fact (the
  owner said no to the fact, not to one wording). `newer_unapproved` and `changed_since_approval` carry `version_id`
  only. A linked fact still at its agreed fingerprint but no longer sendable (approval withdrawn) is `current` /
  `ended` with hashes, `agreed_now` and history, without `revision`. An approved, never-sent fact that ended since is
  `changed_since_approval`; approved as ended, it travels as an `add` of an ended revision.
- **`history_since_agreed` fingerprints are the store's own approximation** for closed versions (names of a closed
  version are not always kept); they are compared only within the store, to tell a revert or resume from a change.
- **An end carries no new text**, so an `exclude_entity` rule (which an ended revision, having no names, cannot match)
  does not hold back the end of a linked fact whose text was already sent.
- **Opening**: the endpoint opens the store with the store's own `hrr_dim`, the user's configured trust and the side's
  own clock and time zone; a lock held beyond the timeout is `internal_error` (exit 3).

## 9. The orchestrator

### 9.1 Journal

`~/.holographic/bridge/<pair>/journal.db`, SQLite, readable by the user only; never text.

- `pair`: name, generation, pair key (hex, the only secret), directions, the stores with their path, side, role and
  bound `base_id`; per store the last epoch and the last confirmed `op_id`; frozen flag and reason.
- `intents`: `op_id`, kind, `src` and `dst` addresses, expected state, state `planned` → `sent` → `confirmed` /
  `refused`, result code, `run`.
- `links` (9.2).
- `pending_cleanup`: per store, what is still to scrub (12.4).

Frozen is the journal's state only: stores hold no frozen flag. While a pair is frozen the orchestrator sends no
`apply` to any of its stores except the `begin_run` of a re-bind (10.4); `export`, `lookup` and `check` still work.

### 9.2 Links

| Column | Meaning |
|---|---|
| `a`, `b` | the two addresses (`a`: where the text came from); `origin_a`, `origin_b` keep the first ones through merges and promote until the owner decides |
| `kind` | `own` (created by `add`) / `foreign` (made by `link` to a fact the receiver already had) |
| `agreed_a_version`, `agreed_a_fp`, `agreed_a_core`, `agreed_b_version`, `agreed_b_fp`, `agreed_b_status` | the agreed state |
| `a_digests`, `b_digests` | digests of every revision the link carried, each in its own store's key (12.1) |
| `last_op_a`, `last_op_b` | the `op_id` of the last operation applied in each store for this link |
| `state` | `active`, `frozen` (with reason), `diverged`, `forget_pending`, `merge_question`, `unlinked` |

### 9.3 A run

1. Lock `journal.db` (an exclusive lock file beside it); a second run of the pair exits with `busy` (T-RUN-01).
2. `identify` every store of the pair. A `base_id` other than the bound one → freeze `wrong_store`.
3. `begin_run` on every store (sources too), with `expect_epoch` and `last_op` from the journal; handle the answers
   by 10.1–10.2.
4. Finish intents left `sent`: `lookup` each original `op_id` first (9.5).
5. `export` the sources; `lookup` the linked facts in every store (receivers and the main store after promote), with
   `compare` where a source revision changed.
6. Plan with the rules of 11, **in this order**: forgets, both directions → ends and other changes → new facts. A
   forget is planned before any write so that an old packet does not bring back what was forgotten (T-RUN-02).
7. Record each intent `planned` → `sent` before sending, `confirmed` after the answer.
8. Retry pending cleanup on every store (12.4), even when the run had no operations (T-CLN-01).
9. Report counts and codes; `0 operations` on a repeat after a successful run (T-RUN-03).

**`--dry-run` is a separate read-only path**: no lock file is created, no `identify`, no `begin_run`; it reads each
store's header (`base_id`, `epoch`, `generation`, `last_op`) from `export` and `lookup`, compares them with the
journal without changing it, runs steps 5–6 and prints the plan as kinds, addresses and codes. The stores and the
journal are byte for byte the same afterwards (T-DRY-01, T-PRIV-03).

`holomem bridge check` opens every store of the pair **read-only** (SQLite `mode=ro`) and the journal, and shows each
store's role (source / inbox / received store / main), plugin and history versions, `base_id` (or `none`), epochs
against the journal, link counts by state, pending forgets and cleanup, the pair's rules — no fact text, no write
(T-CHK-01). `holomem bridge setup` asks where each agent runs and prints commands and a config block for that install;
it writes nothing to any store (T-CHK-02).

### 9.4 Intents and agreed state

The agreed state of a link is always taken from **the receipt** of its last operation (`target_*_after`), never from
the target's state read later. The target's current state is compared with it: any difference is a change made in
that store since, and goes through the rules of 11 like any other (T-RCV-01).

### 9.5 Recovery after a timeout or a crash

- For every intent `sent`: `lookup` its **original** `op_id`, even if the target has changed or been forgotten since.
  A receipt → record its result; the receipt's `target_*_after` becomes the agreed state; `target_now` is compared
  with it, and a difference is a local change of that store (so a correction made there between the write and the
  `lookup` turns the source's next edit into a question, row 9 of 11, instead of being overwritten) (T-RCV-01).
- No receipt → the operation did not happen: read the source's status again (it may be forgotten now) and the
  target's, then plan anew (T-RCV-02).

## 10. Epoch, last operation, generation

### 10.1 Epoch

`meta["bridge_epoch:<pair>"]`, in **every** store of the pair, raised by one at the start of each run by `begin_run`
(its own short transaction, with a receipt). Only the bridge writes it, so ordinary writes and forgets never move it:
a forget of a fact's last version does not freeze the pair (T-EPO-01). `max(version_id)` is shown by `check` as a
diagnostic only.

### 10.2 What `begin_run` checks, in order

1. **Repeat** (8.3): a receipt with this `op_id` → the answer to a `begin_run` whose answer was lost; take it.
2. **Generation**: lower than the store's → `wrong_generation`; higher → recorded (a re-bind, 10.4).
3. **Last operation**: `last_op` (the newest `op_id` the journal has confirmed **in this store**, null before the
   first) has no receipt here → `rolled_back`: the store was restored to a copy taken before that operation —
   including a copy taken after the last `begin_run` but before the run's writes, which the epoch alone cannot see.
4. **Epoch**: the store's ≠ `expect_epoch` → `epoch_mismatch` with the store's value.

| Answer | Meaning | Orchestrator |
|---|---|---|
| `epoch` | in step | go on |
| `rolled_back` | restored to a copy older than the last confirmed operation | freeze the pair, question "re-bind" (T-EPO-05, T-EPO-07) |
| `epoch_mismatch`, store's epoch lower | restored to a copy taken before the last run | freeze, question "re-bind" (T-EPO-02, T-EPO-03) |
| `epoch_mismatch`, store's epoch higher | another orchestrator ran the pair | freeze, question |

A copy taken after the last confirmed operation holds everything links refer to: the run goes on (T-EPO-04).
Restore plus new local writes changes neither the epoch nor the receipts: still frozen (T-EPO-03).

A source store receives only `begin_run` (and forgets carried back), so `last_op` there is usually its last
`begin_run`. A source restored to a copy taken after that, which lacks facts made since, may then hand out a fact id
again; that new fact's forget is never carried, because its tombstone does not hold a digest the link carried
(12.1) (T-EPO-02, T-FGT-01).

### 10.3 Frozen pair

Nothing is applied; `export`, `lookup` and `check` still answer; `status` shows the reason and which store; forgets
wait.

### 10.4 Re-binding

`holomem bridge rebind <pair>` starts generation + 1 with a new pair key; its first `begin_run` on each store carries
the new generation, `last_op` null and the store's current epoch as `expect_epoch`, and the store records the new
generation. Links are verified again: a link stays only if, in each store, the version it agreed is still in the
fact's history with the digest the link holds; others become `unlinked` and their facts are candidates again
(T-EPO-06). No forget is carried across a re-bind on its own. Before the new generation starts, every intent left
`sent` is looked up by its own `op_id` and settled from its receipt (9.5), and whether an inbox copy left by a
promote's step 3 comes from the inbox's receipt (`lookup` answers `moved` for it), never from the journal alone: a
lost answer, a frozen pair or a journal restored from an older copy never turns that cleanup into a forget.

## 11. Comparison rules

Compared with the **agreed state** of the link, never with `version_id` alone. "Source" is the store the text came
from; "receiver" is the other one.

| # | Source now (vs. agreed) | Receiver now (vs. agreed) | Operation / outcome | Test |
|---|---|---|---|---|
| 1 | new fact, approved, unlinked | — | `add`; `exists` → `link` with the target `exists` named (`kind=foreign`) | T-CMP-01 |
| 2 | new fact, but the receiver refuses it: `forgotten_here`, `past_version_here` (a closed version of **another** fact) or `merged_here` | — | question; nothing written | T-CMP-02 |
| 3 | `agreed_now = changed`, new revision approved | unchanged | `change` with `expect` | T-CMP-03 |
| 4 | `agreed_now = corrected`, new revision approved | unchanged | `correct` with `expect` | T-CMP-04 |
| 5 | ended; core fingerprint = agreed core | unchanged | `end` with the source's `valid_to`; no approval needed | T-CMP-05 |
| 6 | `agreed_now = ended`, a later version current (resumed), approved | ended as agreed | `resume` | T-CMP-06 |
| 7 | current version is one the link agreed earlier (a revert) | at the matching later version | `revert` with `restore_of`; no approval needed when its approval row stands | T-CMP-07 |
| 8 | a revert to a revision never agreed or approved | — | treated as a change: `newer_unapproved` until approved | T-CMP-08 |
| 9 | changed | changed differently (`compare` = `different`) | question (two different edits) | T-CMP-09 |
| 10 | changed | changed alike: `compare` = `same` or `same_core` (other dates) | adopt both as agreed, silently; no operation; each side keeps its dates | T-CMP-10 |
| 11 | unchanged | changed locally | one-way pair: nothing; the link becomes `diverged` in `status`, and the next source edit is row 9. Two-way pair: a change of the reverse direction | T-CMP-11 |
| 12 | — | the receiver's state equals the receipt of this bridge's last operation | echo: nothing | T-CMP-12 |
| 13 | changed, link `kind=foreign` | — | question first; written only after the owner's answer | T-CMP-13 |
| 14 | `merged_into` | — | question; the link keeps `origin_a` until answered | T-CMP-14 |
| 15 | — | merged into another fact | question "forget the merged fact too?"; `origin_b` kept | T-CMP-15 |
| 16 | forgotten, identity confirmed (12.1) | any | `forget` in the receiver (a forget wins over an edit) | T-CMP-16 |
| 17 | any | forgotten, identity confirmed | `forget` carried back to the source (12.1) | T-CMP-17 |
| 18 | forgotten, identity not confirmed (either side) | any | question; nothing deleted | T-CMP-18 |
| 19 | `excluded` / `newer_unapproved` | — | the link takes no changes; the copy already sent stays; a forget is still carried | T-CMP-19 |
| 20 | `unknown` | — | nothing destructive; link `frozen`, shown in `status` | T-CMP-20 |
| 21 | several edits between two runs | — | only the last state travels (v1 limit) | T-CMP-21 |

A foreign link (`kind=foreign`) carries **nothing** automatically — neither changes (row 13) nor forget (12.3) — until
the owner answers.

## 12. Forget, in both directions

### 12.1 When a forget is carried

A forget travels over an `own` link **from whichever of its two stores it was made in** to the other: from the source
to the receiver (row 16), and from the receiver back to the source (row 17) — the inbox, the Hermes received store,
and, after promote, the PC main store whose fact the link now names (13). So a forget made on the PC reaches the
Hermes store the text came from, and from there that side's own cleanup (12.4) (T-FGT-07). It is carried
automatically only if all hold:

1. the store where it was made reports `forgotten` for the linked fact, with its tombstone digests (`export` for a
   source, `lookup` for any store);
2. at least one digest the link carried **for that store** (`a_digests` or `b_digests`) is among them — the fact
   forgotten is **the** fact the link carried, not a new fact under a reused id after a restore (T-FGT-01);
3. the pair is not frozen (10);
4. the link is `kind=own`.

Otherwise the forget becomes a question in `status` ("unlink, or forget there too?"), nothing deleted (T-FGT-02).

On holomem the inbox is read by nothing but the bridge (2.3), so the owner forgets there with its own commands
(revision 6): `holomem bridge inbox <pair>` lists what the inbox holds — the number, the text, when it arrived — on
stdout only, the texts entering the session that runs it as `show`'s do (14); `holomem bridge forget <pair> ID…` is
the inbox store's own forget (its tombstone and file rewrite, 12.4), answering numbers only: `forgotten`, `already`,
`moved` (moved on by a promote: nothing is done in the inbox — the fact is forgotten in the main store, where the link
now points, 13), `not_found`, and `file_rewrite_pending` (another process held the file; running it again finishes).
The next `sync` carries the forget by this section. A pair with no inbox on this computer refuses with `no_inbox`
(T-FGT-11).

### 12.2 In the transaction of the store that deletes

The `forget` operation names `identity` — `{"version_id", "digest"}`: a version of the target the link agreed and the
digest of its text in this store's key — and `expect_group`, the merge group the link agreed (usually `[]`). In its
transaction the store checks:

- the target's history holds `identity.version_id` and that version's text has `identity.digest` — else
  `not_same_fact`;
- the target is not a merged copy — else `target_merged` (forgetting a copy would leave the keep saying the same);
- the facts merged into the target now are exactly `expect_group` — else `group_changed`, and the owner is asked: a
  fact merged in since may be an independent one, which a keep's forget would delete with it (T-FGT-08);
- the target already gone → `already`.

The target's current version and fingerprint are **not** checked: an edit made in that store since the last run does
not stop a confirmed forget (decision: forget wins over an edit) (T-FGT-10). A keep forgets its copies in
`expect_group` with it and lists them (T-FGT-03).

### 12.3 Foreign links and merges

A `foreign` link never deletes automatically: question "unlink, or forget here too" (T-FGT-04). A forget of a merged
copy in either store: question "forget the fact it was merged into as well?" (T-FGT-05).

### 12.4 Cleanup, store by store

A forget's file rewrite may be left `scrub: pending` (another process holds the file). The orchestrator keeps it in
`pending_cleanup` and retries on every run. The report states separately: fact deleted / file rewritten / backup
history rewritten / dream caches cleaned (T-CLN-02); the last two are done by each side's own maintenance (on Hermes,
backup and dream-cache cleaning by its own scripts), which read the tombstones of **every** store of the pair,
receiving stores included. Each store is cleaned by **its own** tombstones: forgetting `inbox:#12` leaves `main:#12`
alone (T-CLN-03). On Hermes, a forget written by the endpoint process must not be recalled by a running gateway that
holds caches: its next read checks `data_version` and drops cached rows of facts gone (T-CLN-04). A failure to
rewrite backup history is reported as `backup: pending`, never as done (T-CLN-05).

### 12.5 Bound of the promise

Convergence **after a successful run**: while a side is offline, an answer was lost, or a promote is unfinished, the
forget is `pending` in `status`. A packet already in flight may be applied after the source forgot the fact; the next
run carries the forget (T-FGT-06). Not covered: text an external embedding or rerank service already received, old
model answers, transcripts, `hermes backup` archives. The holomem inbox builds no vectors; once a fact is promoted, the
main store's own settings apply (an embedding provider there receives it).

## 13. Promote (PC inbox → main store)

Only on holomem, only on the owner's "allow moving on" (`move` approval in the inbox, 5.2), bound to the inbox
revision shown. Three requests, each to the store it writes, each with that store's epoch:

| Step | Request | Store | What is checked before writing |
|---|---|---|---|
| 0 | `export` with `purpose: promote` | inbox (read-only) | emits only revisions whose fingerprint has a `move` approval, in one snapshot with the facts: the text read is the text approved (T-PRM-01) |
| 1 | `apply` `promote_add` | main store | as `add`; the revision is exactly the one step 0 emitted |
| 2 | `apply` `promote_bind` (`main`, `main_op`) | inbox | the inbox copy is still at the shown revision (`expect`) and the `move` approval for it stands; the receipt records `peer` = the main address |
| 3 | `apply` `promote_clear` (`bind_op`) | inbox | 8.3; then the inbox copy is forgotten in the same transaction, receipt flag `moved` |

Examples: `messages/export-promote-request.json`, `promote-add-*.json`, `promote-bind-*.json`, `promote-clear-*.json`.

- The approved revision is checked **before the first write** (step 0, in the inbox's snapshot). If the inbox copy
  changes between step 0 and step 2, step 2 answers `changed_since`: the main store then holds exactly the revision
  the owner approved, and the change is a question (T-PRM-01).
- `moved` is set **only by the transaction that itself deletes a still-existing inbox copy of the expected revision**
  (T-PRM-02). A cleanup is then not a user's forget, and it is not carried to the source.
- At step 3 the inbox copy already has a tombstone and no `moved` receipt: the owner forgot it (`user_forgotten`).
  Then the main copy is forgotten and the forget goes to the source (T-PRM-03).
- Until step 3 is confirmed, a forget from any store deletes **all** copies (T-PRM-04).
- After step 3 the link names the main fact; a forget made there travels back to the source (12.1, T-FGT-07).
- A crash after each step, and a local forget between steps, converge on the next run with no duplicate and no orphan
  (T-PRM-05).

## 14. Privacy: where text may be

| Place | Text? |
|---|---|
| the stores | yes |
| the pipe of `export` / `apply` / `lookup` with `compare`, the orchestrator's memory while a run lasts | yes |
| the dream's moment of showing a batch, and so the model context and the chat or session history there | yes, the owner was told (5.1) |
| journal, receipts, approvals, batches, rules (names the owner excluded only), `status`, `check`, `--dry-run`, logs, stderr, error answers, argv, environment | **no** |

- **Received store on Hermes** is read only when the turn's author is the owner of the pair — checked by profile,
  platform and user id from the gateway's trusted context — and the chat is a **private chat of the owner**: the DM
  with the agent, or another private chat the owner listed in `inbox_chats` (empty by default). Every read path checks
  it: prefetch, search, historical search, history, probe, a call by id, background tasks, cron. No identity (cron
  without a chat, a subagent) — no access (T-PRIV-01).
- **`inbox_chats` holds private chats only.** A group, a supergroup, a channel or a topic of a group is never a place
  for received facts (the owner's decision): such an id is refused when the configuration is read, and refused again
  at every read by the chat type in the gateway's context, so a group that got into the list anyway still sees nothing
  (T-PRIV-01, T-PRIV-08).
- In `scope=user` the active store follows the turn's author; the received store is attached per turn by the same
  check (T-PRIV-02).
- Ordinary actions on a received fact in the DM (change, add of a related fact, automatic extraction from the
  conversation about it) write to the received store, not the shared one (T-PRIV-04).
- The received store has embeddings, the spare embedding route and the reserve model (0.47.0) **off** and no external
  rerank in v1: local text search only (T-PRIV-05).
- The output of ordinary tools and of importers is never reused by the bridge (it may hold text) (T-PRIV-06).
- Questions about a similar fact are shown in the permitted context of its own store; the orchestrator gets codes and
  addresses.
- Both READMEs name who receives the text at each step: showing a batch (the model provider of the agent that runs the
  dream, and the chat or session history), reading a received fact in the DM (the Hermes agent's model provider),
  moving on into the PC's main store (its embedding provider, if configured), the ssh link (encrypted, no copy kept).

## 15. Test catalogue

Every test asserts the absence of **all** fixture texts (as bytes, UTF-8 and the console code page) wherever 14 says
"no" (helper `assert_no_text`). Each new test must fail without its fix (checked by reverting it); the report says how.

| Id | Phase | Scenario | Expected |
|---|---|---|---|
| T-ID-01 | F1 | `check` / `export` / `lookup` on a store with no `bridge_store_id` | `base_id` null; file unchanged byte for byte |
| T-ID-02 | F3 | pair whose two ends are copies of one file | `same_store`, nothing written |
| T-ID-03 | F3 | two Hermes source stores, both with `#12` | two links, two addresses, two receipts |
| T-ID-04 | F2 | `export` from a receiving store (not promote) | `not_a_source` |
| T-ID-05 | F3 | the receiver file replaced by another store at the same path | `wrong_store`, pair frozen, nothing written |
| T-ID-06 | F1 | first run: `identify` twice at once, then `begin_run` | one `base_id`; epoch 0 → 1, generation 0 → 1 |
| T-ID-07 | F2 | `lookup` naming another store, or `null` after `identify` | `wrong_store`, exit 2 |
| T-ID-08 | F2 | `apply add` into a store without the receiver role; `identify create:true` on a shared store or another path | `not_a_receiver` / `bad_request`, nothing written, the store's own recall unchanged |
| T-REV-01 | F2 | category, keywords, a name changed in place | new fingerprint, same `version_id` |
| T-REV-02 | F2 | same revision in two stores | fingerprints differ (keyed) |
| T-REV-03 | F1 | `vectors.json` | every fingerprint, core fingerprint, digest and `op_id` reproduced byte for byte |
| T-REV-04 | F2 | stored keywords `room, Room, Shelf`, tags with edge spaces | the revision on the wire keeps them as stored; only the fingerprint sorts |
| T-APR-01 | F5 | approve sending | no confirmation row, origin kept |
| T-APR-02 | F5 | "all but 3" after the candidate list changed | resolved against stored `items` |
| T-APR-03 | F2 | approved item edited before export | `changed_since_approval`, no text |
| T-APR-04 | F2 | approved and sent fact **with a declared name**, then `end` / `revert` to approved / new text, on both plugins | end and revert travel; new text `newer_unapproved` |
| T-APR-05 | F3 | approval withdrawn after sending, then forget | forget delivered |
| T-APR-06 | F5 | `resolve` from cron, subagent, group chat, another user | `not_owner` |
| T-APR-07 | F7 | `check` lists rules | rule keys shown, no fact text |
| T-APR-08 | F2 | rule added after approval | `excluded`, no text in stdout |
| T-APR-12 | F2 | `export` of an ended linked fact, never approved, with an `agreed_core_fingerprint` taken from `lookup` | no text in the answer; dates only |
| T-APR-12b | F5 (Hermes) | the agent keeps three facts of a shown batch back in the same turn, the owner later answers "all" | the three are `exclude` by `agent` and never exported; the rest are sent; `undo` makes the three wait again |
| T-APR-12c | F10 (holomem) | 40 waiting facts of three topics; the agent keeps two of a batch back, the owner answers "all" | one batch of 40, each with its topic; the two are `exclude` by `agent`, `already_decided` in the answer, never sent; `undo` before or after the answer makes them the owner's again; `undo` with numbers only those |
| T-APR-12d | F10 (both) | a fact sent, then changed and shown again; the agent tries to keep it back | `already_sent`, no exclusion written; the owner's "all" sends the change |
| T-APR-13 | F10 (holomem) | a fact moved from the inbox into the main store by pair `-in`; pair `-out` sends from the main store | the moved fact is never a candidate of `-out`; the PC's own facts are |
| T-APR-09 | F5 | source forgets a fact while its batch waits | queue holds no text; the item is dropped when shown |
| T-APR-10 | F5 | night with only bridge candidates | the dream runs and asks |
| T-APR-11 | F5 | Hermes: `show` and `resolve` of one batch in one turn | `not_owner`, nothing approved |
| T-CHK-01 | F7 | `check` on a pair | stores unchanged byte for byte; no fact text in output |
| T-CHK-02 | F7 | `setup` | no store written |
| T-WIRE-01..03 | F2 | every file of `dirty/` | the code of 6.1 for it, nothing written, input not echoed |
| T-WIRE-04 | F2 | missing store; history newer | `no_store` / `store_too_new` before any DDL |
| T-WIRE-05 | F6 | Cyrillic, spaces in paths, cp866 console | bytes round-trip, no duplicate |
| T-WIRE-06 | F6 | over ssh (fake command): (a) endpoint answers exit 2 / 3 with an answer; (b) ssh exits 255, times out, or prints nothing; (c) an exception inside `apply` with a marker text | (a) handled as the same answer locally; (b) `transport_failed`, intents `sent`; (c) `internal_error`, marker absent from stdout, stderr, journal and `--dry-run` |
| T-EXP-01 | F2 | edit between approval check and packet build | same snapshot: either all old or refused |
| T-EXP-02 | F2 | excluded and unapproved texts | absent from stdout, stderr, logs |
| T-APL-01 | F2 | `expect` with category changed in place | `changed_since`, nothing written |
| T-APL-02 | F2 | `expect` after a local `end` (same head id) | `changed_since` |
| T-APL-03 | F2 | `restore_of` naming another fact's version | `past_version_here` |
| T-APL-04 | F2 | `add` of a tombstoned text | `forgotten_here`, no row, no FTS entry at any moment |
| T-APL-05 | F2 | `add` of a `corrected` text | `past_version_here` |
| T-APL-06 | F2 | `link` | no new version, no confirmation, no new names; another text → `not_same_text` |
| T-APL-07 | F2 | screen refuses | `screened`, no reason text |
| T-APL-08 | F1 | any write | `via=bridge`, `session_id=op_id`, no `confirmed` |
| T-APL-09 | F2 | a `facts` row an older release wrote without its version / with another text | `export` and `lookup`: `unsettled`, no fingerprint; the next `apply` settles first |
| T-RCP-01 | F1 | refusal | receipt written, repeat returns it |
| T-RCP-02 | F1 | forget of a target | receipt stays, `target_forgotten` |
| T-RCP-03 | F1 | store with the new tables opened by the previous release | opens, reads, writes |
| T-RCP-04 | F1 | two sources, same `#12` and `version_id` | two `op_id`, two receipts |
| T-RCP-05 | F3 | metadata revision after a lost answer | new `op_id`, sent once |
| T-RCP-06 | F1 | repeat `op_id` | nothing written; `then` and current state |
| T-RCP-07 | F3 | answer lost, target text edited, repeat | old text not back |
| T-RCP-08 | F3 | `end` → `revert` → `end` with the same date, over three runs | the second `end` gets a new `op_id` and ends the fact on the receiver |
| T-RUN-01 | F3 | two runs at once | second `busy` |
| T-RUN-02 | F3 | packet with an add of a fact forgotten meanwhile | forget first; add refused |
| T-RUN-03 | F3 | repeat after success | `0 operations` |
| T-DRY-01 | F3 | `--dry-run` on a pair never run, and on one mid-life | stores and journal byte for byte unchanged; no lock file |
| T-RCV-01 | F3 | answer lost after each kind; then the target is corrected locally before the `lookup`; then the source edits again | agreed state = receipt; the source's next edit is a question (row 9), the correction stays |
| T-RCV-02 | F3 | no receipt, source forgot meanwhile | nothing sent but the forget |
| T-EPO-01 | F3 | forget of a fact's last version | pair not frozen |
| T-EPO-02 | F3 | source restored before last run, new `#12`, forgotten | frozen, no forget |
| T-EPO-03 | F3 | restore plus new writes | still frozen |
| T-EPO-04 | F3 | restore of a copy taken after the last confirmed operation | run goes on |
| T-EPO-05 | F3 | receiver restored inside a run | `rolled_back` or `epoch_mismatch` → frozen |
| T-EPO-06 | F3 | re-bind | links re-verified by version and digest |
| T-EPO-07 | F3 | receiver restored, after a successful run, to a copy taken after that run's `begin_run` but before its writes; next ordinary run | `rolled_back`, frozen, nothing written |
| T-CMP-01..21 | F3 | rows of 11 | as the table |
| T-FGT-01 | F3 | tombstone without a link digest | question, no forget |
| T-FGT-02 | F3 | frozen pair, forget at source | `pending`, nothing deleted |
| T-FGT-03 | F2 | forget of a keep / of a copy | copies in `expect_group` listed / `target_merged` |
| T-FGT-04 | F3 | foreign link, source forgets | question |
| T-FGT-05 | F3 | a merged copy is forgotten | question |
| T-FGT-06 | F3 | packet in flight overtakes a forget | next run deletes |
| T-FGT-07 | F4 / F9 | forget in the PC inbox; forget in the PC main store after promote | reaches the Hermes source; F9: its backup and dream caches cleaned |
| T-FGT-08 | F2 | an independent fact merged into the linked target after sync, then the source forgets | `group_changed`, question, the merged fact kept |
| T-FGT-09 | F1 | forget | approval rows of the fact gone |
| T-FGT-10 | F2 | target edited locally since the last run, source forgets | forgotten |
| T-FGT-11 | F9 | `holomem bridge forget` of an inbox fact; of a moved one; of an unknown number; on a pair with no inbox | the next sync forgets it at the source, repeat 0 operations / `moved`, main copy kept / `not_found` / `no_inbox`; numbers only in the answer |
| T-CLN-01 | F3 | `scrub: pending`, empty run | retried |
| T-CLN-02 | F3 | report | four lines, each its own state |
| T-CLN-03 | F4 | `#12` in inbox and main | forgetting one keeps the other |
| T-CLN-04 | F4 | live Hermes gateway, forget from another process | no recall of the text |
| T-CLN-05 | F9 | backup history rewrite fails | `backup: pending` |
| T-PRM-01..05 | F4 | 13 | as listed there |
| T-PRIV-01 | F4 | received fact by every read path: a group chat; the owner's own turn in a group, and in a group's topic, whose id was put into `inbox_chats` past the configuration check; cron; subagent | absent |
| T-PRIV-08 | F4 | configuration with a group, supergroup, channel or topic id in `inbox_chats` | refused when read, with the id named; private chats accepted |
| T-PRIV-02 | F4 | `scope=user`, author changes per turn | attached only for the owner, in a private chat (DM or `inbox_chats`) |
| T-PRIV-03 | F3 | `--dry-run` output | kinds, addresses, codes only |
| T-PRIV-04 | F4 | edit / extraction about a received fact | written to the received store |
| T-PRIV-05 | F4 | received store with embeddings configured globally | no embedding or rerank request |
| T-PRIV-06 | F2 | importer output | never parsed by the bridge |
| T-PRIV-07 | F4 | dreams list stores | inbox and received store not listed |

Acceptance criteria of the plan and their tests: repeat → T-RUN-03, T-RCP-06; crash anywhere incl. promote →
T-RCV-01, T-PRM-05; forget reaches both inbox and main and re-sending is refused → T-CMP-16, T-PRM-04, T-APL-04;
forget on the PC reaches Hermes → T-FGT-07; restored dump, changed `store_id`, tombstone without the digest →
T-EPO-02..07, T-ID-02, T-ID-05, T-FGT-01; unapproved and excluded text nowhere → T-EXP-02, T-APR-08, T-PRIV-03,
T-DRY-01; received fact not in groups → T-PRIV-01; newcomer set-up → manual check of F7.

Manual acceptance on Windows (F6–F7), on a clean install of each supported layout: install → `setup` → one test fact
sent → a forget made while the PC was off is delivered by the next run; with Cyrillic text, a store path with spaces,
the console's own code page, and the ssh key used again after the laptop slept.

## 16. Fixtures

`tests/fixtures/bridge/` (see its `README.md`):

- `schema-holomem.json`, `schema-hermes.json` — the schema of an **empty store made by each plugin's own migration**
  (`scripts/bridge_schema_snapshot.py`): tables with their definitions and columns, indexes and triggers with their
  definitions, meta keys (the tombstone key as its shape); only FTS5's own shadow tables are left out. `facts` and
  `fact_versions` agree but for Hermes's `unhelpful_count` and `src_workspace`, Hermes has `entity_relations`, entity
  rules are 4 and 5. `tests/test_bridge_fixtures.py` in holomem rebuilds the holomem schema and compares it whole;
  the Hermes plugin's copy of the test does the same for its own schema (F1).
- `vectors.json`, `messages/*.json`, `dirty/*` — made by `scripts/bridge_vectors.py` from fixed test keys: hash
  vectors, one consistent run with an example of every request and answer, and the malformed inputs of 6.1. The guard
  test recomputes every hash by the formulas above, checks each message's fields by 8.1–8.3, each answer against its
  request, and each dirty file's defect.

## 17. Limits of v1

- Only the last state between two runs travels (11, row 21).
- Facts with equal text that were never linked are not related by the bridge; `delete_entity` stays local.
- Received facts on Hermes never reach a shared store (3.3) and are never read in a group or a group's topic (14).
- The agent may keep facts back on its own (5.1, revisions 4 and 5); nothing is sent or moved without the owner's
  answer, and no relevance judgement approves anything.
- Layouts 3 and 4 (6.3) are not supported.

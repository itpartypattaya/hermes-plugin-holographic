# Fixtures of the bridge protocol (`docs/bridge.md`)

Shared by both plugins: hermes-plugin-holographic keeps a byte-for-byte copy. No real fact text: every text here is an
invented marker ("Marker 7f3a: …"), so a test can search for its bytes in places where text must not be.

| File | What it is | How it was made |
|---|---|---|
| `schema-holomem.json` | the schema of an empty store made by holographic-memory's own migration: tables, indexes and triggers with their definitions, meta keys | `scripts/bridge_schema_snapshot.py holomem …` |
| `schema-hermes.json` | the same for holographic (Hermes) | `scripts/bridge_schema_snapshot.py hermes … <plugin tree> <hermes-agent checkout>`, run with the Python of the Hermes venv on the tree of the release (`git archive <tag>`) |
| `vectors.json` | fingerprints, core fingerprints, digests and `op_id`s from fixed test keys (sections 4.2, 4.3, 8.5), with the exact bytes hashed and the cases that tell readings apart | `scripts/bridge_vectors.py` |
| `messages/*.json` | one consistent run: `identify`, `export` (and its promote form), `apply` with one operation of every kind a source sends, its answer, refusals, `lookup`, the three promote steps, a forget carried back to the source, an error, a receipt row | `scripts/bridge_vectors.py` |
| `dirty/*` | `control-valid.json` and inputs made from it by one defect each; section 6.1 gives each its code | `scripts/bridge_vectors.py`; LF only |
| `dirty-derived.json` | the two inputs that are not UTF-8 text (invalid UTF-8, UTF-16), described as text and built by the test: every file here must be UTF-8 text for the Claude plugin directory | `scripts/bridge_vectors.py` |

Schemas were taken from holographic-memory 0.13.1 and holographic 0.46.0 (commit `f4e17a6`), both with SQLite 3.53.1
(holomem under Python 3.12 through uv, Hermes under its venv's Python 3.11).

`tests/test_bridge_fixtures.py` checks them without trusting the scripts: it builds an empty store with the current
holographic-memory and compares the schema whole; recomputes every hash from the test keys by the formulas of the
specification; checks each message's fields against sections 7–8, each answer against its request and each result
against the codes of 8.7; and undoes each dirty file's one defect to get the control request back byte for byte. A
migration that changes the schema makes it fail until the fixture is taken again. The Hermes schema is compared the
same way by that plugin's copy of the test (phase F1).

The whole folder is `-text` in `.gitattributes`: its bytes are what the hashes and the dirty-input checks are about,
so a Windows checkout must not turn LF into CRLF; `test_messages_are_bridge_documents` and
`test_stored_dirty_inputs_are_utf8_text` read the files as checked out.

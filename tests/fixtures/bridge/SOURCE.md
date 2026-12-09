# Where these files come from

Everything in this folder but this note is a byte-for-byte copy of `tests/fixtures/bridge/` of holographic-memory
(github.com/itpartypattaya/holographic-memory, `main` at merge commit `3926872`: revision 2 of the specification),
and `docs/bridge.md` of this repository is a copy of that repository's `docs/bridge.md` at the same commit. Two files
are newer: `messages/apply-refusals.json` and `messages/lookup-answer.json` come from commit `59f79d3` (branch
`claude/bridge-lookup-snapshot`: the snapshot of a receipt's target carries `digest` and `group`). The two plugins
share the specification and these fixtures, never code. Do not edit them here: change them there and copy them again
(`.gitattributes` keeps git from converting their line ends).

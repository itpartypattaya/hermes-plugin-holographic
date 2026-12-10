# Where these files come from

Everything in this folder but this note is a byte-for-byte copy of `tests/fixtures/bridge/` of holographic-memory
(github.com/itpartypattaya/holographic-memory, branch `bridge/rev3b` at `882ef1a`: revision 3 of the specification —
`op_id` carries the run's epoch, the shapes of answers in 8.8 with the readings both F2 implementations agreed on,
a receiving store's role; endpoints write only into stores meant for them, ends carry no text, `resolve` needs a
later turn),
and `docs/bridge.md` of this repository is a copy of that repository's `docs/bridge.md` at the same commit.
The two plugins share the specification and these fixtures, never code. Do not edit them here: change them there and
copy them again (`.gitattributes` keeps git from converting their line ends).

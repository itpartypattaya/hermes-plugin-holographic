# Where these files come from

Everything in this folder but this note is a byte-for-byte copy of `tests/fixtures/bridge/` of holographic-memory
(github.com/itpartypattaya/holographic-memory, commit `6abb606` (revision 6: the owner forgets a fact in the holomem inbox, `holomem bridge inbox|forget`, 12.1; revision 5: the agent picks first on holomem's side too, a source never offers back what a bridge brought, 5.1, 5.2; revision 4: the agent picks what to show, 5.1; fixtures unchanged since `4288d4c`): revision 3 of the specification —
`op_id` carries the run's epoch, the shapes of answers in 8.8 with the readings both F2 implementations agreed on,
a receiving store's role; endpoints write only into stores meant for them, ends carry no text, `resolve` needs a
later turn),
and `docs/bridge.md` of this repository is a copy of that repository's `docs/bridge.md` at the same commit.
The two plugins share the specification and these fixtures, never code. Do not edit them here: change them there and
copy them again (`.gitattributes` keeps git from converting their line ends).

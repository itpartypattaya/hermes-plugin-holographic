"""Review 2026-12-22, findings 33 and 34, with `mirror_memory_writes` on: MEMORY.md is tidied, the store is not robbed.

Requirements, in the person's words:
- what I told the agent stays in memory when it tidies its notes: removing the note removes only what the note itself
  put there. It counts as mine when a fact_store call stored it, before or after the note, when I confirmed it, when
  the note took over my fact, and when my fact is merged into it (33);
- two facts I merged stay one when the agent writes the text of the merged one into its notes (34)."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.store import MemoryStore

TEA = "Tola Venn drinks nettle tea in the morning"
COFFEE = "Tola Venn drinks oat coffee in the morning"


@pytest.fixture
def p(tmp_path):
    provider = _provider(tmp_path)
    yield provider
    provider.shutdown()
    MemoryStore._shared.clear()


def _provider(tmp_path, session="s1"):
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64,
                                                 "mirror_memory_writes": True})
    provider.initialize(session_id=session)
    return provider


def _call(p, tool="fact_store", **args):
    return json.loads(p.handle_tool_call(tool, args))


def _note(p, action, content="", before=None):
    p.on_memory_write(action, "memory", content, metadata={"previous_content": before} if before else None)


def _current(p) -> list[str]:
    return [f["content"] for f in p._store.list_facts()]


def _fact(p) -> int:
    (fact,) = p._store.list_facts()
    return fact["fact_id"]


# -- 33 ----------------------------------------------------------------------------------------------------------------

def _said_then_noted(p):
    _call(p, action="add", content=TEA, origin="said")
    _note(p, "add", TEA)


def _noted_then_said(p):  # the same turn: the agent writes the note first, then the fact
    _note(p, "add", TEA)
    _call(p, action="add", content=TEA, origin="said")


def _noted_then_confirmed(p):
    _note(p, "add", TEA)
    assert _call(p, "fact_feedback", action="confirmed", fact_id=_fact(p))["confirmed"] is True


def _said_and_the_note_reworded(p):
    _call(p, action="add", content=COFFEE, origin="said")
    _note(p, "add", COFFEE)
    _note(p, "replace", TEA, before=COFFEE)


def _said_and_merged_into_the_notes(p):
    said = _call(p, action="add", content="Tola Venn has nettle tea in the morning", origin="said")["fact_id"]
    _note(p, "add", TEA)
    noted = next(f["fact_id"] for f in p._store.list_facts() if f["content"] == TEA)
    assert _call(p, action="merge", fact_id=noted, accept_loss=True, **{"from": [said]})["merged"] == [said]


MINE = [_said_then_noted, _noted_then_said, _noted_then_confirmed, _said_and_the_note_reworded,
        _said_and_merged_into_the_notes]


@pytest.mark.parametrize("made", MINE, ids=lambda f: f.__name__.strip("_"))
@pytest.mark.parametrize("leave", [("remove", ""), ("replace", "The router password: Sokol-2026-xyz")],
                         ids=["removed", "replaced by a text the screen refuses"])
def test_tidying_the_notes_keeps_what_the_person_said(p, made, leave):
    made(p)
    before = _call(p, action="history", fact_id=_fact(p))
    _note(p, *leave, before=TEA)
    assert _current(p) == [TEA]
    assert _call(p, action="history", fact_id=_fact(p)) == before


def test_a_note_nobody_else_stored_still_goes_with_its_entry(p):
    _note(p, "add", COFFEE)
    fact = _fact(p)
    _note(p, "replace", TEA, before=COFFEE)
    _note(p, "remove", before=TEA)
    history = _call(p, action="history", fact_id=fact)
    assert _current(p) == [] and history["forgotten"] is True
    assert p._store._meta("scrub_pending") is None, "the file was rewritten, as after a forget"


# -- 34 ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("write", [("add", None), ("replace", "a note no fact holds")], ids=["added", "replaced"])
def test_a_merged_copy_does_not_come_back_from_the_notes(p, write):
    keep = _call(p, action="add", content=TEA)["fact_id"]
    text = "Tola Venn has nettle tea in the morning"
    copy = _call(p, action="add", content=text)["fact_id"]
    _call(p, action="merge", fact_id=keep, accept_loss=True, **{"from": [copy]})
    _note(p, write[0], text, before=write[1])
    assert _current(p) == [TEA]


def test_a_new_note_is_still_stored(p):
    _call(p, action="add", content=TEA)
    _note(p, "add", COFFEE)
    assert sorted(_current(p)) == sorted([TEA, COFFEE])

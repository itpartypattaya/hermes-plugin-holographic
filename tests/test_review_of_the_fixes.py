"""Review 2026-12-22 of the fixes of that day's review: what they left open.

Requirements, in the person's words:
- I confirmed a note's fact; the note was reworded and later removed: what I confirmed is still in the history;
- I asked to forget a message that has a date I wrote and a "tomorrow": read again another day, it does not come back;
- the number of a fact merged long ago is not an invitation to change the fact it was merged into when that one says
  something else by now."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.dates import absolutize
from hermes_plugin_holographic.store import MemoryStore
from datetime import date

ORIN, VELA, TARN = "Luma lives in Orin", "Luma lives in Vela", "Luma lives in Tarn"


@pytest.fixture
def p(tmp_path):
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64,
                                                 "mirror_memory_writes": True})
    provider.initialize(session_id="s1")
    yield provider
    provider.shutdown()
    MemoryStore._shared.clear()


def _call(p, tool="fact_store", **args):
    return json.loads(p.handle_tool_call(tool, args))


def _note(p, action, content="", before=None):
    p.on_memory_write(action, "memory", content, metadata={"previous_content": before} if before else None)


@pytest.mark.parametrize("rewordings", [[VELA], [VELA, TARN]])
def test_a_confirmed_note_reworded_and_removed_leaves_its_history(p, rewordings):
    _note(p, "add", ORIN)
    (fact,) = p._store.list_facts()
    assert _call(p, "fact_feedback", action="confirmed", fact_id=fact["fact_id"])["confirmed"]
    before = ORIN
    for text in rewordings:
        _note(p, "replace", text, before)
        before = text
    _note(p, "remove", before=before)
    texts = [v["content"] for v in p._store.history(fact["fact_id"])["versions"]]
    assert ORIN in texts, "what the person confirmed was erased with the note"


def test_a_note_nobody_confirmed_still_goes_with_its_history(p):
    _note(p, "add", ORIN)
    (fact,) = p._store.list_facts()
    _note(p, "replace", VELA, ORIN)
    _note(p, "remove", before=VELA)
    assert p._store.history(fact["fact_id"])["versions"] == []


@pytest.mark.parametrize("message", [
    "Luma left yesterday (2025-03-01) and returns tomorrow",
    "Luma left yesterday (2025-03-01), calls today and returns tomorrow",
    "Luma left yesterday and returns tomorrow",
])
def test_a_forgotten_message_with_a_date_of_its_own_does_not_come_back(p, message):
    stored, _ = absolutize(message, date(2025, 3, 2))
    store = p._store
    store.forget_fact(store.add_fact(stored))
    assert store.forgotten_match(message) is not None, "read again as it was said"
    assert store.forgotten_match(stored) is not None
    assert store.forgotten_match(message.replace("Luma", "Neri")) is None


@pytest.mark.parametrize("then", ["changed", "corrected", "ended"])
def test_a_merged_number_does_not_send_to_a_fact_that_says_something_else(p, then):
    keep = _call(p, action="add", content=ORIN)["fact_id"]
    copy = _call(p, action="add", content="Luma resides in Orin")["fact_id"]
    assert _call(p, action="merge", fact_id=keep, **{"from": [copy]}, accept_loss=True)["merged"] == [copy]
    if then == "changed":
        _call(p, action="change", fact_id=keep, content=VELA)
    elif then == "corrected":
        _call(p, action="correct", fact_id=keep, content=VELA)
    else:
        _call(p, action="end", fact_id=keep)
    error = _call(p, action="end", fact_id=copy)["error"]
    assert f"#{keep}" in error and "use that number" not in error and "holds it now" not in error
    assert "Nothing was changed" in error and "history" in error


# -- the second reviewer ----------------------------------------------------------------------------------------------

def _names(p) -> tuple[list, list]:
    return ([r[0] for r in p._store.read("SELECT name FROM entities ORDER BY name")],
            [r[0] for r in p._store.read("SELECT alias FROM entity_aliases ORDER BY alias")])


def test_forget_leaves_a_name_whose_nickname_is_a_common_word_of_the_text(p):
    _call(p, action="alias", entity="Vela Design", content="studio")
    fact = _call(p, action="add", content="We rented a studio in May")["fact_id"]
    _call(p, action="end", fact_id=fact)
    _call(p, action="forget", fact_id=fact)
    assert _names(p) == (["Vela Design"], ["studio"])


def test_forget_leaves_a_name_another_ended_fact_gave_too(p):
    office = _call(p, action="add", content="Bram rents the office of Zorvan Quilby")["fact_id"]
    bills = _call(p, action="add", content="Zorvan Quilby pays invoices on Fridays")["fact_id"]
    _call(p, action="alias", entity="Zorvan Quilby", content="ZQ-man")
    _call(p, action="end", fact_id=office)
    _call(p, action="end", fact_id=bills)
    _call(p, action="forget", fact_id=office)
    assert "Zorvan Quilby" in _names(p)[0] and _names(p)[1] == ["ZQ-man"]
    _call(p, action="forget", fact_id=bills)  # the last one that said it
    assert "Zorvan Quilby" not in _names(p)[0] and _names(p)[1] == []


def test_the_day_a_fact_was_recorded_stays_certain(p):
    """docs/history.md: the old version held on the day it was recorded, whatever nobody knows of the change after it."""
    fact = p._store.add_fact("Nora works at Luma")
    write = p._store._conn.execute
    p._store.change_fact(fact, "Nora works at Vela")
    p._store.change_fact(fact, "Nora works at Orin")
    write("UPDATE fact_versions SET valid_from = '2025-01-01', recorded_on = '2025-02-10', recorded_at = "
          "'2025-02-10 08:00:00' WHERE seq = 1")
    write("UPDATE fact_versions SET valid_from = NULL WHERE seq = 2")
    write("UPDATE fact_versions SET valid_from = '2025-11-01' WHERE seq = 3")

    def held(day):
        got = _call(p, action="list", as_of=day)
        return [f["content"] for f in got["facts"]]

    assert held("2025-02-05") == ["Nora works at Luma"]
    assert held("2025-02-10") == ["Nora works at Luma"]
    assert held("2025-06-01") == [], "undetermined: the change to Vela has no day"
    assert held("2025-11-02") == ["Nora works at Orin"]


def test_forget_names_a_current_fact_that_says_the_same_but_for_case_and_a_full_stop(p):
    first = _call(p, action="add", content="Bram likes green tea")["fact_id"]
    twin = p._store.add_fact("bram likes  green tea.")
    assert twin != first
    assert _call(p, action="forget", fact_id=first)["same_text_in"] == [twin]

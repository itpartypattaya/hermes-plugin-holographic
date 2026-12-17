"""feedback_hint: the recalled-facts block carries a closing line that asks for fact_feedback.

The system prompt holds one line about rating recalled facts, far from where a fact is read; with the
config key on, the block itself now ends with the ask. Off by default, so a block is byte-identical to
0.52.2 unless the key is set; the hint counts against prefetch_max_tokens like every other line; and it
precedes the journal's attempt line, which some readers take as the last line of the block.
"""
from __future__ import annotations

import pytest

from hermes_plugin_holographic import _FEEDBACK_HINT, HolographicMemoryProvider, approx_tokens, received
from hermes_plugin_holographic.store import MemoryStore

FACTS = ("The observatory budget is 600 euros.", "Bob Jones runs the observatory night shift.")
QUERY = "What is the observatory budget?"


def _provider(tmp_path, name, **config):
    p = HolographicMemoryProvider({"db_path": str(tmp_path / f"{name}.db"), **config})
    p.initialize(session_id=name)
    for text in FACTS:
        p.handle_tool_call("fact_store", {"action": "add", "content": text, "origin": "said"})
    return p


def test_off_by_default_and_no_hint_in_an_empty_block(tmp_path):
    off = _provider(tmp_path, "off")
    on = _provider(tmp_path, "on", feedback_hint="on")
    try:
        assert "fact_feedback" not in off.prefetch(QUERY, session_id="turn-off")
        # Nothing recalled: there is no block, so no hint either (the hint is never a block on its own).
        assert on.prefetch("zxqv wubble flibbertigibbet", session_id="turn-empty") == ""
    finally:
        off.shutdown()
        on.shutdown()


def test_on_appends_the_hint_after_the_facts(tmp_path):
    p = _provider(tmp_path, "on", feedback_hint="on")
    try:
        block = p.prefetch(QUERY, session_id="turn")
        lines = block.splitlines()
        assert lines[0].startswith("## Holographic Memory")
        assert any(line.startswith("- #") for line in lines[1:])
        assert lines[-1] == _FEEDBACK_HINT  # after the fact lines, not between the header and them
        assert "fact_feedback" in lines[-1] and "helpful" in lines[-1]
    finally:
        p.shutdown()


def test_hint_counts_against_prefetch_max_tokens(tmp_path):
    def block(name, **config):
        p = _provider(tmp_path, name, **config)
        try:
            return p.prefetch(QUERY, session_id="turn")
        finally:
            p.shutdown()

    facts_alone = approx_tokens(block("plain"))
    with_hint = approx_tokens(block("free", feedback_hint="on"))
    assert block("tight", feedback_hint="on", prefetch_max_tokens=facts_alone) == ""  # no room for a fact and the line
    fits = block("fits", feedback_hint="on", prefetch_max_tokens=with_hint)
    assert FACTS[0] in fits and _FEEDBACK_HINT in fits and approx_tokens(fits) <= with_hint


def test_hint_precedes_the_attempt_line(tmp_path):
    p = _provider(tmp_path, "journal", feedback_hint="on", experience="on")
    try:
        lines = p.prefetch(QUERY, session_id="turn").splitlines()
        assert lines[-2] == _FEEDBACK_HINT
        assert lines[-1].startswith("Memory attempt: ")
    finally:
        p.shutdown()


def _reader(tmp_path, context, **config):
    """The same store, opened as a subagent or a cron job opens it."""
    _provider(tmp_path, "shared").shutdown()
    p = HolographicMemoryProvider({"db_path": str(tmp_path / "shared.db"), "feedback_hint": "on", **config})
    p.initialize(session_id=context, agent_context=context)
    return p


@pytest.mark.parametrize("context, config", [("subagent", {}), ("cron", {"cron_writes": False})])
def test_no_ask_where_the_vote_would_be_refused(tmp_path, context, config):
    # fact_feedback answers "read-only in this context" there: the line would ask for a call that always fails.
    p = _reader(tmp_path, context, **config)
    try:
        block = p.prefetch(QUERY, session_id="turn")
        assert FACTS[0] in block and _FEEDBACK_HINT not in block
        assert "read-only" in p.handle_tool_call("fact_feedback", {"action": "helpful", "fact_id": 1})
    finally:
        p.shutdown()


def test_the_budget_keeps_no_room_for_a_hint_that_is_not_shown(tmp_path):
    plain = _reader(tmp_path, "subagent", feedback_hint="off")
    try:
        exact = approx_tokens(plain.prefetch(QUERY, session_id="turn"))  # what the facts alone take
    finally:
        plain.shutdown()
    tight = _reader(tmp_path, "subagent", prefetch_max_tokens=exact)
    try:
        assert FACTS[0] in tight.prefetch(QUERY, session_id="turn")
    finally:
        tight.shutdown()


def test_a_cron_job_that_may_vote_is_asked(tmp_path):
    p = _reader(tmp_path, "cron")
    try:
        assert p.prefetch(QUERY, session_id="turn").splitlines()[-1] == _FEEDBACK_HINT
    finally:
        p.shutdown()


def test_facts_received_over_the_bridge_bring_no_second_ask(tmp_path):
    # A received fact is rated with `store` as well as its number, and the hint names only the number: the vote would
    # be refused, or count for another fact with that number in the usual store.
    home = tmp_path / "hermes_test"
    theirs = MemoryStore(db_path=str(home / received.RECEIVED_DIR / "pc.db"), hrr_dim=64)
    theirs.bridge_identify("pc", create=True)
    theirs.add_fact("The observatory budget was cut to 500 euros.")
    theirs.close()
    p = HolographicMemoryProvider({"db_path": str(home / "memory_store.db"), "hrr_dim": 64, "feedback_hint": "on",
                                   "bridge_received": {"pc": {"owner_platform": "telegram", "owner_user_id": "111"}}})
    p.initialize(session_id="dm", hermes_home=str(home), platform="telegram", agent_context="primary",
                 chat_type="dm", chat_id="111", user_id="111")
    try:
        p.on_turn_start(1, QUERY, author_id="111", author_name="Anna", platform="telegram")
        only_theirs = p.prefetch(QUERY, session_id="dm")
        assert "cut to 500 euros" in only_theirs and _FEEDBACK_HINT not in only_theirs
        p.handle_tool_call("fact_store", {"action": "add", "content": FACTS[0], "origin": "said"})
        both = p.prefetch(QUERY, session_id="dm-2")
        assert FACTS[0] in both and "cut to 500 euros" in both
        assert both.count(_FEEDBACK_HINT) == 1
        assert both.index(FACTS[0]) < both.index(_FEEDBACK_HINT) < both.index("Received from the owner")
    finally:
        p.shutdown()


@pytest.mark.parametrize("saved, shown", [(True, "true"), (False, "false"), (None, "false"),
                                          ("on", "true"), ("off", "false"), ("Off", "false")])
def test_the_setup_wizard_keeps_the_saved_answer(tmp_path, saved, shown):
    # `feedback_hint: on` is the bool True once YAML is read. A default that is none of the choices makes the wizard
    # take the first one, so Enter through `hermes memory setup` would switch the line.
    p = HolographicMemoryProvider({"db_path": str(tmp_path / "w.db"),
                                   **({} if saved is None else {"feedback_hint": saved})})
    field = next(f for f in p.get_config_schema() if f["key"] == "feedback_hint")
    assert field["default"] == shown and shown in field["choices"]

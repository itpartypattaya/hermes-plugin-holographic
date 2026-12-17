"""A refresh of facts the session already holds records no new attempt.

With the presence gate off (the default), ``prefetch_repeat_turns`` is a safety net: a fact this session
injected comes back once the window expires, in case the context was trimmed without a compaction event. If
the earlier block is still in context, the core (NousResearch/hermes-agent#148069) drops the repeated bullets,
and a fresh ``Memory attempt:`` line, the only line the window does not carry, kept a heading-only block alive
every few turns and recorded an attempt for facts the model had already seen. The earlier block, with its own
attempt line, is what the model still reads, so a refresh-only block carries no attempt line.
"""
import json
import sqlite3

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider

FACT = "Alice Smith works on the observatory project"
OTHER = "Bob Jones runs the observatory night shift"
QUERY = "Alice observatory"


@pytest.fixture
def make(tmp_path):
    made = []

    def _make(**config):
        p = HolographicMemoryProvider({"db_path": str(tmp_path / f"facts{len(made)}.db"), "experience": "on",
                                       **config})
        p.initialize(session_id="s")
        made.append(p)
        return p

    yield _make
    for p in made:
        p.shutdown()


def add(p, content):
    return json.loads(p.handle_tool_call("fact_store", {"action": "add", "content": content, "origin": "said"}))


def attempts(p):
    return json.loads(p.handle_tool_call("fact_experience", {"action": "recent"}))["attempts"]


def expire_window(p):
    """Advance this session past ``prefetch_repeat_turns`` without injecting anything in between."""
    for key in p._turns:
        p._turns[key] += p._repeat_turns + 1


def test_a_refresh_after_the_window_expires_carries_no_attempt_line(make):
    p = make()
    add(p, FACT)
    first = p.prefetch(QUERY, session_id="s")
    assert FACT in first and "Memory attempt:" in first
    recorded = len(attempts(p))

    expire_window(p)
    refresh = p.prefetch(QUERY, session_id="s")

    assert FACT in refresh  # the safety net still re-delivers the fact
    assert "Memory attempt:" not in refresh
    assert len(attempts(p)) == recorded  # and no attempt names facts the model already holds


def test_a_refresh_after_a_failed_journal_write_records_its_attempt(make, monkeypatch):
    """The first injection's attempt was never written (the journal was locked): nothing names the fact yet, so
    its next delivery records the attempt instead of counting as a refresh."""
    p = make()
    add(p, FACT)
    written = p._store.record_attempt

    def locked(*_args, **_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(p._store, "record_attempt", locked)
    first = p.prefetch(QUERY, session_id="s")
    assert FACT in first and "Memory attempt:" not in first
    monkeypatch.setattr(p._store, "record_attempt", written)
    expire_window(p)

    again = p.prefetch(QUERY, session_id="s")

    assert FACT in again and "Memory attempt:" in again
    assert len(attempts(p)) == 1


def test_a_block_with_a_new_fact_records_its_attempt(make):
    p = make()
    add(p, FACT)
    p.prefetch(QUERY, session_id="s")
    expire_window(p)
    add(p, OTHER)

    block = p.prefetch("Alice Bob observatory", session_id="s")

    assert OTHER in block and FACT in block
    assert "Memory attempt:" in block


def test_after_a_compaction_the_re_delivery_records_its_attempt(make):
    """Gate off, a compaction clears what the session injected: the fact comes back as a new delivery."""
    p = make()
    add(p, FACT)
    p.prefetch(QUERY, session_id="s")
    p.on_pre_compress([{"role": "user", "content": QUERY}])

    block = p.prefetch(QUERY, session_id="s")

    assert FACT in block and "Memory attempt:" in block


def test_with_the_gate_on_and_no_view_a_refresh_carries_no_attempt_line(make):
    """Gate on before any view of the context: the window decides alone, as with the gate off."""
    p = make(prefetch_presence_gate="true")
    add(p, FACT)
    p.prefetch(QUERY, session_id="s")
    expire_window(p)

    refresh = p.prefetch(QUERY, session_id="s")

    assert FACT in refresh and "Memory attempt:" not in refresh


def test_with_the_gate_on_a_compaction_since_the_injection_records_its_attempt(make):
    """Gate on, a compaction keeps the record (no view yet to say what left): the fact may be gone, so its return
    is a real re-delivery."""
    p = make(prefetch_presence_gate="true")
    add(p, FACT)
    p.prefetch(QUERY, session_id="s")
    p.on_pre_compress([{"role": "user", "content": QUERY}])
    expire_window(p)

    block = p.prefetch(QUERY, session_id="s")

    assert FACT in block and "Memory attempt:" in block


def test_with_the_gate_on_a_fact_shown_gone_records_its_attempt(make):
    """Gate on, a view of the context that no longer shows the fact proves it left: a real re-delivery."""
    p = make(prefetch_presence_gate="true")
    add(p, FACT)
    p.prefetch(QUERY, session_id="s")
    expire_window(p)
    p.sync_turn("u", "a", session_id="s", messages=[{"role": "user", "content": "unrelated"}])

    block = p.prefetch(QUERY, session_id="s")

    assert FACT in block and "Memory attempt:" in block


def test_a_failed_attempt_after_a_compaction_does_not_leave_the_old_receipt(make, monkeypatch):
    """Gate on: the fact was injected with an attempt, a compaction followed, and its re-delivery could not write
    its attempt (the journal was locked). The old receipt names the block before the compaction, which may be gone;
    kept, it made every later delivery of the fact a "refresh", and the fact never got an attempt again
    (Codex review of #79)."""
    p = make(prefetch_presence_gate="true")
    add(p, FACT)
    first = p.prefetch(QUERY, session_id="s")
    assert "Memory attempt:" in first
    p.on_pre_compress([{"role": "user", "content": QUERY}])
    expire_window(p)
    written = p._store.record_attempt

    def locked(*_args, **_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(p._store, "record_attempt", locked)
    redelivery = p.prefetch(QUERY, session_id="s")
    assert FACT in redelivery and "Memory attempt:" not in redelivery  # the write failed: no id to show
    monkeypatch.setattr(p._store, "record_attempt", written)
    recorded = len(attempts(p))

    expire_window(p)
    block = p.prefetch(QUERY, session_id="s")

    assert FACT in block and "Memory attempt:" in block  # the journal is back: this delivery records its attempt
    assert len(attempts(p)) == recorded + 1


def test_a_failed_attempt_after_the_view_showed_the_fact_gone_does_not_leave_the_old_receipt(make, monkeypatch):
    """Gate on, no compaction: a view of the context proves the fact left, its re-delivery could not write its attempt,
    and the next view cannot be used. The receipt names a block the model no longer reads, so the delivery after that
    records an attempt of its own (Codex review of #87)."""
    p = make(prefetch_presence_gate="true")
    add(p, FACT)
    assert "Memory attempt:" in p.prefetch(QUERY, session_id="s")
    p.sync_turn("u", "a", session_id="s", messages=[{"role": "user", "content": "unrelated"}])
    expire_window(p)
    written = p._store.record_attempt

    def locked(*_args, **_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(p._store, "record_attempt", locked)
    redelivery = p.prefetch(QUERY, session_id="s")
    assert FACT in redelivery and "Memory attempt:" not in redelivery
    monkeypatch.setattr(p._store, "record_attempt", written)
    p.sync_turn("u", "a", session_id="s", messages=None)  # the core gave no messages: the view is dropped
    recorded = len(attempts(p))

    expire_window(p)
    block = p.prefetch(QUERY, session_id="s")

    assert FACT in block and "Memory attempt:" in block
    assert len(attempts(p)) == recorded + 1


def test_with_a_view_after_the_compaction_the_delivery_records_its_attempt(make):
    """Guard (review of 0.26.3): the test above runs without any view of the context; with the gate on the core
    also syncs after the compaction. A view that no longer shows the fact makes its return a real delivery, which
    records an attempt — with or without the receipt left from before."""
    p = make(prefetch_presence_gate="true")
    add(p, FACT)
    assert "Memory attempt:" in p.prefetch(QUERY, session_id="s")
    p.on_pre_compress([{"role": "user", "content": QUERY}])
    p.sync_turn("u", "a", session_id="s", messages=[
        {"role": "user", "content": "[CONTEXT COMPACTION — REFERENCE ONLY] the earlier turns"}])
    expire_window(p)

    block = p.prefetch(QUERY, session_id="s")

    assert FACT in block and "Memory attempt:" in block


def test_a_refresh_within_the_token_budget_does_not_pay_for_an_attempt_line(make):
    """A refresh carries no attempt line, so the budget must not keep room for one: with exactly the header and
    the fact's line, the refresh delivers the fact instead of dropping it."""
    from hermes_plugin_holographic import _PREFETCH_HEADER, approx_tokens

    p = make()
    add(p, FACT)
    first = p.prefetch(QUERY, session_id="s")
    assert FACT in first and "Memory attempt:" in first
    line = next(x for x in first.split("\n") if FACT in x)
    p._max_tokens = approx_tokens(_PREFETCH_HEADER) + approx_tokens("\n" + line)
    expire_window(p)

    refresh = p.prefetch(QUERY, session_id="s")

    assert FACT in refresh and "Memory attempt:" not in refresh


@pytest.mark.parametrize("gate", ["false", "true"])
def test_a_failed_attempt_without_a_compaction_keeps_the_earlier_receipt(make, monkeypatch, gate):
    """No compaction came between: the fact's first block, with its attempt line, is still what the model reads.
    A later block that also carried a new fact and could not write its attempt does not make the fact's next
    refresh record an attempt again (review of 0.26.4: 0.26.3 dropped the receipt with or without a compaction)."""
    p = make(prefetch_presence_gate=gate)
    add(p, FACT)
    first = p.prefetch("Alice Smith", session_id="s")
    assert FACT in first and "Memory attempt:" in first
    add(p, OTHER)
    expire_window(p)
    written = p._store.record_attempt

    def locked(*_args, **_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(p._store, "record_attempt", locked)
    both = p.prefetch("Alice Smith and Bob Jones", session_id="s")
    assert FACT in both and OTHER in both and "Memory attempt:" not in both
    monkeypatch.setattr(p._store, "record_attempt", written)
    recorded = len(attempts(p))

    expire_window(p)
    refresh = p.prefetch("Alice Smith", session_id="s")

    assert FACT in refresh and OTHER not in refresh
    assert "Memory attempt:" not in refresh
    assert len(attempts(p)) == recorded


def test_a_block_the_budget_turns_into_a_refresh_does_not_pay_for_an_attempt_line(make):
    """A new fact that does not fit is left out; what remains is a refresh, which carries no attempt line, so the
    room kept for one must not push out a fact that fits with the header alone (review of 0.26.4)."""
    from hermes_plugin_holographic import _PREFETCH_HEADER, approx_tokens

    p = make()
    add(p, FACT)
    first = p.prefetch(QUERY, session_id="s")
    assert FACT in first and "Memory attempt:" in first
    line = next(x for x in first.split("\n") if FACT in x)
    longer = ("Alice Smith also leads the observatory outreach programme for the local schools every summer, "
              "writes the reports for the board and keeps the visitor logs")
    add(p, longer)
    p._max_tokens = approx_tokens(_PREFETCH_HEADER) + approx_tokens("\n" + line)
    expire_window(p)

    block = p.prefetch(QUERY, session_id="s")

    assert FACT in block and longer not in block and "Memory attempt:" not in block
    assert p._budget_last["kept"] == 1 and p._budget_last["dropped"] == 1

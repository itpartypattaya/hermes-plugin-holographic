"""feedback_hint: the recalled-facts block carries a closing line that asks for fact_feedback (0.42.0).

The system prompt holds one line about rating recalled facts, far from where a fact is read; with the
config key on, the block itself now ends with the ask. Off by default, so a block is byte-identical to
0.41.0 unless the key is set; the hint counts against prefetch_max_tokens like every other line; and it
precedes the journal's attempt line, which some readers take as the last line of the block.
"""
from __future__ import annotations

from hermes_plugin_holographic import HolographicMemoryProvider, _FEEDBACK_HINT, approx_tokens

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
    p = _provider(tmp_path, "budget", feedback_hint="on", prefetch_max_tokens=120)
    try:
        block = p.prefetch(QUERY, session_id="turn")
        assert any(line.startswith("- #") for line in block.splitlines())  # a fact still fits
        assert _FEEDBACK_HINT in block
        assert approx_tokens(block) <= 120
    finally:
        p.shutdown()


def test_hint_precedes_the_attempt_line(tmp_path):
    p = _provider(tmp_path, "journal", feedback_hint="on", experience="on")
    try:
        lines = p.prefetch(QUERY, session_id="turn").splitlines()
        assert lines[-2] == _FEEDBACK_HINT
        assert lines[-1].startswith("Memory attempt: ")
    finally:
        p.shutdown()

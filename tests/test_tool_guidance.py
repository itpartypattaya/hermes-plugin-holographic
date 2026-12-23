"""What the tool descriptions ask of the agent that writes a fact (2026-12-23), and that the store does what they rest on.

- Keywords: among them a few short phrases for the tasks the fact is needed in, in the person's words and language ("commit
  this" for a rule about commit messages); the limits of 12 and 40 stay said. How much it helps is not measured here; that
  such a phrase finds its fact is.
- A new text says what is true now, not how it changed: the store keeps the history. A ban, or an end still asked about, is
  a fact of its own.
The short descriptions (compact_tools) ask for both too, inside their 2,500 bytes (test_compact_tools.py).
"""
from __future__ import annotations

import json

import pytest

from hermes_plugin_holographic import COMPACT_STORE_SCHEMA, FACT_STORE_SCHEMA, HolographicMemoryProvider


@pytest.fixture
def call(tmp_path):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 64})
    p.initialize(session_id="s")
    yield lambda action, **args: json.loads(p.handle_tool_call("fact_store", {"action": action, **args}))
    p.shutdown()


def test_keywords_ask_for_the_tasks_a_fact_is_needed_in():
    said = FACT_STORE_SCHEMA["parameters"]["properties"]["keywords"]["description"]
    for part in ("2-3 short phrases", "tasks", "language", "12", "40 characters"):
        assert part in said, part


def test_enrich_asks_for_them_too(call):
    call("add", content="Commit messages are written in English")
    assert "tasks" in call("enrich")["hint"]


def test_a_new_text_says_what_is_true_now():
    for part in ("true now", "not how it changed", "history", "ban"):
        assert part in FACT_STORE_SCHEMA["description"], part


def test_the_short_descriptions_ask_for_both():
    assert "true now" in COMPACT_STORE_SCHEMA["description"]
    assert "task" in COMPACT_STORE_SCHEMA["parameters"]["properties"]["keywords"]["description"]


def test_a_task_phrase_finds_its_fact(call):
    rule = call("add", content="Сообщения коммитов пишутся на английском", origin="said",
                keywords=["закоммить это", "оформи PR"])["fact_id"]
    call("add", content="Отчёты сдаются по пятницам", origin="said")
    assert [r["fact_id"] for r in call("search", query="закоммить")["results"]] == [rule]

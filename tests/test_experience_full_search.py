"""A search that fills its limit and adds facts found by meaning: every fact shown belongs to the attempt (review of #46).

The requirement: "forget this" erases the fact and every note kept about a task that used it. `search` with the largest
limit (100) can show up to three more facts found by meaning; the journal kept the first 100, so a note about one of
the last three outlived the fact it was about.
"""
import json

import pytest

np = pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider, embeddings  # noqa: E402

TARGET = "Lena's birthday is on June 3"
NOTE = "The amber warehouse is the corrected destination."


@pytest.mark.parametrize("trace", ["off", "on"])
def test_forgetting_the_last_fact_shown_erases_the_note_about_it(tmp_path, monkeypatch, trace):
    monkeypatch.setenv("TEST_EMBEDDINGS_KEY", "sk-test-not-a-real-key")
    p = HolographicMemoryProvider({"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "experience": "on",
                                   "experience_trace": trace, "embeddings": "on", "embedding_model": "m",
                                   "embedding_url": "https://embeddings.example.net/v1",
                                   "embedding_key_env": "TEST_EMBEDDINGS_KEY"})
    p.initialize(session_id="s1")

    def call(tool, **args):
        return json.loads(p.handle_tool_call(tool, args))

    try:
        ids = {f"The garden shelf {i} holds pot {i}": 0 for i in range(100)}
        ids[TARGET] = 0
        for text in ids:
            ids[text] = p._store.add_fact(text)
        meaning = embeddings.Meaning(list(ids.values()), np.array([0.8 if t == TARGET else 0.1 for t in ids]), 0.3,
                                     [embeddings.text_hash(t) for t in ids])
        monkeypatch.setattr(p, "_meaning_of", lambda q, before_turn: meaning)

        found = call("fact_store", action="search", query="garden shelf", limit=100)
        assert len(found["results"]) == 101 and found["results"][-1]["fact_id"] == ids[TARGET]

        attempt = found["memory_attempt"]
        shown = call("fact_experience", action="explain", attempt_id=attempt)["emitted"]
        assert [f["fact_id"] for f in shown] == [f["fact_id"] for f in found["results"]]

        assert call("fact_experience", action="outcome", attempt_id=attempt, event_id="e1", outcome="corrected",
                    reason="wrong_entity", correction=NOTE)["recorded"]
        assert call("fact_store", action="forget", fact_id=ids[TARGET])["forgotten"]
        assert not p._store.read("SELECT * FROM memory_outcomes")
        assert b"amber warehouse" not in p._store.db_path.read_bytes()
    finally:
        p.shutdown()

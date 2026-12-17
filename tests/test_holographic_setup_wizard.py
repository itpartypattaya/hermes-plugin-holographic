"""`hermes memory setup` keeps the saved switches.

The need: going through the wizard with Enter on every question changes nothing. `recall_history: off` in config.yaml
is the bool False once YAML is read, the wizard was offered "false" among "on" and "off", took the first choice and
saved "on"; `embeddings: on` was switched off the same way. The wizard here is Hermes' own code, with Enter pressed.
"""
import pytest

from hermes_cli import memory_setup

from hermes_plugin_holographic import HolographicMemoryProvider

ON, OFF = ("on", "true"), ("off", "false")


def _switches(provider) -> list:
    return [f["key"] for f in provider.get_config_schema() if set(f.get("choices") or ()) in ({"on", "off"}, {"true", "false"})]


def _enter_through(monkeypatch, provider) -> dict:
    """What the wizard would save when every question is answered with Enter."""
    monkeypatch.setattr(memory_setup, "_curses_select", lambda title, items, default=0, **kw: default)
    monkeypatch.setattr(memory_setup, "_prompt", lambda label, default=None, secret=False: default or "")
    saved: dict = {}
    assert memory_setup._prompt_schema_fields("holographic", provider.get_config_schema(), saved, {})
    return saved


@pytest.mark.parametrize("value, words", [(True, ON), ("on", ON), ("Yes", ON), ("1", ON),
                                          (False, OFF), ("off", OFF), ("No", OFF), ("0", OFF)])
def test_enter_keeps_every_saved_switch(tmp_path, monkeypatch, value, words):
    db = str(tmp_path / "w.db")
    keys = _switches(HolographicMemoryProvider({"db_path": db}))
    assert {"recall_history", "embeddings", "rerank", "auto_extract"} <= set(keys)
    changed = {key: saved[key] for key in keys
               if (saved := _enter_through(monkeypatch, HolographicMemoryProvider({"db_path": db, key: value})))[key]
               not in words}
    assert changed == {}


def test_enter_on_a_fresh_install_keeps_the_factory_switches(tmp_path, monkeypatch):
    provider = HolographicMemoryProvider({"db_path": str(tmp_path / "w.db")})
    saved = _enter_through(monkeypatch, provider)
    assert {key for key in _switches(provider) if saved[key] in ON} == {"recall_indicator", "recall_history",
                                                                        "absolute_dates", "cron_writes"}


def test_recall_source_keeps_both_answers(tmp_path, monkeypatch):
    for value, kept in ((False, "off"), ("off", "off"), ("short", "short")):
        provider = HolographicMemoryProvider({"db_path": str(tmp_path / "w.db"), "recall_source": value})
        assert _enter_through(monkeypatch, provider)["recall_source"] == kept


@pytest.mark.parametrize("key, value, kept", [("recall_source", "Short", "short"), ("rerank_scale", " Unit ", "unit"),
                                              ("rerank_scale", "Logit", "logit")])
def test_enter_keeps_a_choice_written_in_another_case(tmp_path, monkeypatch, key, value, kept):
    """The plugin reads «Short» as short; the wizard took the first choice of the list instead."""
    provider = HolographicMemoryProvider({"db_path": str(tmp_path / "w.db"), key: value})
    assert _enter_through(monkeypatch, provider)[key] == kept


def test_every_default_the_wizard_offers_is_one_of_its_choices(tmp_path):
    for value in ("off", False, "Short"):
        provider = HolographicMemoryProvider({"db_path": str(tmp_path / "w.db"), "recall_source": value})
        assert [f["key"] for f in provider.get_config_schema() if f.get("choices") and f["default"] not in f["choices"]] == []

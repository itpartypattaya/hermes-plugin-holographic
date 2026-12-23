"""Hermes Desktop edits the existing embedding settings for the selected profile."""
from __future__ import annotations

import runpy
from pathlib import Path

import hermes_yaml as yaml
import pytest

import hermes_plugin_holographic as holographic
from hermes_plugin_holographic import HolographicMemoryProvider, embeddings


def test_desktop_schema_matches_runtime_and_cli_defaults(_isolated_hermes_home):
    path = Path(holographic.__file__).with_name("config_schema.py")
    assert path.is_file(), "Hermes cannot discover a Holographic settings panel without config_schema.py"
    schema = runpy.run_path(str(path))["CONFIG_SCHEMA"]
    assert (schema.name, schema.storage) == ("holographic", "provider")
    assert all(not field.is_secret for field in schema.fields)
    assert all(not field.inline for field in schema.fields)  # inline Desktop edits autosave
    fields = {field.key: field for field in schema.fields}

    assert len(fields) == len(schema.fields)
    defaults = embeddings.Settings({})
    assert embeddings.settings_from({}) is None
    assert {key: field.default for key, field in fields.items()} == {
        "embeddings": "off",
        "embedding_url": defaults.url,
        "embedding_model": defaults.model,
        # blank, not the OPENAI_API_KEY it stands for at OpenAI's address: a form or the wizard that offers the name
        # saves it for any other address too, and the key goes there (test_embedding_key_address.py)
        "embedding_key_env": "",
        # 0.46.0: a spare endpoint of the same model; blank — none (spare_settings_from)
        "embedding_fallback_url": "",
        "embedding_fallback_model": "",
        "embedding_fallback_key_env": "",
        # 0.47.0: a reserve model with vectors of its own; blank — none (reserve_settings_from)
        "embedding_reserve_url": "",
        "embedding_reserve_model": "",
        "embedding_reserve_key_env": "",
        "embedding_dimensions": "" if defaults.dimensions is None else str(defaults.dimensions),
        "embedding_timeout": str(defaults.timeout),
        "embedding_min_score": "" if defaults.min_score is None else str(defaults.min_score),
        "embedding_floor_admits": "on" if defaults.floor_admits else "off",
        "embedding_prefetch_facts": str(defaults.recall_facts),
        "embedding_long_messages": "on" if defaults.long_messages else "off",
        "embedding_weight": str(defaults.weight),
        "embedding_space": defaults.space,
        "embedding_catch_up_seconds": "" if defaults.catch_up is None else str(defaults.catch_up),
    }
    cli_fields = {
        field["key"]: field for field in HolographicMemoryProvider().get_config_schema()
        if field["key"] == "embeddings" or field["key"].startswith("embedding_")
    }
    assert set(cli_fields) == {
        "embeddings", "embedding_url", "embedding_model", "embedding_key_env", "embedding_prefetch_facts",
    }
    for key, field in cli_fields.items():
        assert fields[key].default == field["default"]
        assert fields[key].allowed_values() == set(field.get("choices", []))


def test_desktop_reads_only_saved_embedding_fields_in_selected_profile(tmp_path, monkeypatch):
    home = tmp_path / "selected"
    home.mkdir()
    config = home / "config.yaml"
    before = """plugins:
  hermes-memory-store:
    embeddings: true
    embedding_floor_admits: false
    embedding_prefetch_facts: 0
    embedding_model: ${TEST_EMBEDDING_MODEL}
    embedding_key_env: CUSTOM_EMBEDDING_KEY
    rerank: on
"""
    config.write_text(before, encoding="utf-8")
    monkeypatch.setenv("TEST_EMBEDDING_MODEL", "profile-model")

    assert HolographicMemoryProvider().read_config_fields(str(home)) == {"values": {
        "embeddings": "on",
        "embedding_floor_admits": "off",
        "embedding_prefetch_facts": 0,
        "embedding_model": "${TEST_EMBEDDING_MODEL}",
        "embedding_key_env": "CUSTOM_EMBEDDING_KEY",
    }}
    assert config.read_text(encoding="utf-8") == before


def test_desktop_saves_and_clears_only_submitted_fields(tmp_path, _isolated_hermes_home):
    home = tmp_path / "selected"
    home.mkdir()
    config = home / "config.yaml"
    config.write_text(
        "model:\n  default: keep-me\nplugins:\n  hermes-memory-store:\n"
        "    rerank: true\n    embedding_dimensions: 256\n    embedding_model: existing\n",
        encoding="utf-8",
    )
    provider = HolographicMemoryProvider()
    provider.write_config_fields({
        "embeddings": "on", "embedding_prefetch_facts": 0, "embedding_dimensions": None,
        "embedding_space": None, "embedding_key_env": "CUSTOM_EMBEDDING_KEY", "db_path": "ignored.db",
    }, str(home))
    raw = yaml.safe_load(config.read_text(encoding="utf-8"))
    stored = raw["plugins"]["hermes-memory-store"]
    assert raw["model"]["default"] == "keep-me"
    assert stored == {
        "rerank": True, "embedding_model": "existing", "embeddings": "on",
        "embedding_prefetch_facts": 0, "embedding_key_env": "CUSTOM_EMBEDDING_KEY",
    }
    assert not (_isolated_hermes_home / "config.yaml").exists()
    assert provider.read_config_fields(str(home))["values"] == {
        key: value for key, value in stored.items() if key != "rerank"
    }


@pytest.mark.parametrize("method", ["save_config", "write_config_fields"])
def test_config_write_refuses_pasted_key_without_saving_other_fields(method, _isolated_hermes_home):
    config = _isolated_hermes_home / "config.yaml"
    before = "plugins:\n  hermes-memory-store:\n    embedding_key_env: CUSTOM_EMBEDDING_KEY\n"
    config.write_text(before, encoding="utf-8")
    invalid_name = "sk-" + "not-an-environment-variable"

    with pytest.raises(ValueError, match="name of an environment variable") as exc:
        getattr(HolographicMemoryProvider(), method)(
            {"embedding_key_env": invalid_name, "embeddings": "on"}, str(_isolated_hermes_home)
        )
    assert invalid_name not in str(exc.value)
    assert config.read_text(encoding="utf-8") == before


def test_desktop_does_not_return_a_pasted_key_from_legacy_yaml(_isolated_hermes_home):
    config = _isolated_hermes_home / "config.yaml"
    config.write_text(
        "plugins:\n  hermes-memory-store:\n    embedding_key_env: sk-" + "legacy-invalid-name\n",
        encoding="utf-8",
    )

    assert HolographicMemoryProvider().read_config_fields(str(_isolated_hermes_home)) == {"values": {}}


def test_clearing_a_field_needs_no_private_name_of_the_core(_isolated_hermes_home, monkeypatch):
    """The core's private lock may go in any release (review of the catalog entry): clearing a field in Desktop must
    still remove it, and only it."""
    from hermes_cli import config_backend
    monkeypatch.delattr(config_backend, "CONFIG_MUTATION_LOCK", raising=False)
    config = _isolated_hermes_home / "config.yaml"
    config.write_text("model:\n  default: keep-me\nplugins:\n  hermes-memory-store:\n    rerank: true\n"
                      "    embedding_model: ${TEST_EMBEDDING_MODEL}\n    embedding_dimensions: 256\n", encoding="utf-8")

    HolographicMemoryProvider().write_config_fields({"embedding_dimensions": None}, str(_isolated_hermes_home))

    raw = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert raw["model"]["default"] == "keep-me"
    assert raw["plugins"]["hermes-memory-store"] == {"rerank": True, "embedding_model": "${TEST_EMBEDDING_MODEL}"}


def test_clearing_a_field_never_replaces_a_config_that_cannot_be_read(_isolated_hermes_home):
    config = _isolated_hermes_home / "config.yaml"
    broken = "model:\n  default: keep-me\nplugins: [unclosed\n"
    config.write_text(broken, encoding="utf-8")
    with pytest.raises(Exception):  # noqa: B017 - the core's own refusal, whatever its type
        HolographicMemoryProvider().write_config_fields({"embedding_dimensions": None, "embeddings": "on"},
                                                        str(_isolated_hermes_home))
    assert config.read_text(encoding="utf-8") == broken


def test_two_forms_saved_at_once_both_clear_their_field(_isolated_hermes_home, monkeypatch):
    """Each reset rewrites the file it read: without turns the second brought back what the first cleared."""
    import threading
    import time

    from hermes_cli import config as core_config
    config = _isolated_hermes_home / "config.yaml"
    config.write_text("plugins:\n  hermes-memory-store:\n    rerank: true\n    embedding_dimensions: 256\n"
                      "    embedding_weight: 0.5\n", encoding="utf-8")
    read = core_config.read_raw_config

    def slow_read():
        raw = read()
        time.sleep(0.2)  # the other form reads meanwhile
        return raw

    monkeypatch.setattr(core_config, "read_raw_config", slow_read)
    forms = [threading.Thread(target=HolographicMemoryProvider().write_config_fields,
                              args=({field: None}, str(_isolated_hermes_home)))
             for field in ("embedding_dimensions", "embedding_weight")]
    for form in forms:
        form.start()
    for form in forms:
        form.join(10)
    raw = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert raw["plugins"]["hermes-memory-store"] == {"rerank": True}


def test_a_form_saved_while_another_clears_a_field_is_kept(_isolated_hermes_home, monkeypatch):
    """Clearing a field writes config.yaml whole: what a form without a cleared field saved in between was undone."""
    import threading

    from hermes_cli import config as core_config
    config = _isolated_hermes_home / "config.yaml"
    config.write_text("plugins:\n  hermes-memory-store:\n    rerank: false\n    embedding_dimensions: 256\n", encoding="utf-8")
    read, reading, other_done = core_config.read_raw_config, threading.Event(), threading.Event()

    def slow_read():
        raw = read()
        if threading.current_thread() is clearing:
            reading.set()
            other_done.wait(0.5)  # the other form is saved meanwhile, unless it waits for its turn
        return raw

    def save_another():
        reading.wait(10)
        HolographicMemoryProvider().write_config_fields({"embedding_weight": 0.7}, str(_isolated_hermes_home))
        other_done.set()

    monkeypatch.setattr(core_config, "read_raw_config", slow_read)
    clearing = threading.Thread(target=HolographicMemoryProvider().write_config_fields,
                                args=({"embedding_dimensions": None}, str(_isolated_hermes_home)))
    other = threading.Thread(target=save_another)
    for form in (clearing, other):
        form.start()
    for form in (clearing, other):
        form.join(10)
    stored = yaml.safe_load(config.read_text(encoding="utf-8"))["plugins"]["hermes-memory-store"]
    assert stored == {"rerank": False, "embedding_weight": 0.7}

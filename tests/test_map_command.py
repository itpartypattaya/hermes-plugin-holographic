"""`hermes holographic map` (cli.py): the memory map from Hermes's own command line.

Requirements, in the words of who calls it (a dashboard that runs only `hermes`, never a plugin's file):
- with this plugin as the memory provider, `hermes holographic map --json` prints the document `memory_map.py --json`
  prints for the same store, in UTF-8 whatever the console's encoding, and exits 0; an empty store is a map too;
- the command finds the store by itself, where the provider would open it (`db_path`, `$HERMES_HOME` included), with
  the night's files of that home and the search settings of its config.yaml;
- no store, or one store per person or chat (`scope`): exit 2, nothing on stdout, one line on stderr that says why;
- looking does not touch: the store is not made, changed or migrated;
- what fails says its kind, never a text the store holds.

The main cases (_hermes) go through the core's own argparse tree in a process of its own, with the plugin installed
the way `hermes plugins install` leaves it. Not through `hermes_cli.main.main()`: that one also repairs and updates
the Hermes checkout it runs from, which here may be a developer's own. The variants (_command) run the same two
functions in this process: a start of Hermes takes seconds. The family is invented."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import HERMES_AGENT_REPO

from hermes_plugin_holographic import HolographicMemoryProvider, cli

REPO_ROOT = Path(__file__).resolve().parent.parent
FACTS = ("Варя ходит на плавание по вторникам.", "Барсик ест только сухой корм.", "Дача закрывается в октябре.")
# The core's parser with whatever the active memory provider adds to it, then the command's handler and its exit code
HERMES = ("import sys; from hermes_cli import main; sys.argv[0] = 'hermes'; parser = main._build_cli_parser()[0]; "
          "args = parser.parse_args(); sys.exit(args.func(args) or 0)")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A Hermes home with this plugin chosen as the memory provider; no store yet."""
    home = tmp_path / "дом"  # a path that is not ASCII, as a Windows user's name may be
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    _settings(home)
    return home


@pytest.fixture
def installed(home):
    """The same home with the plugin's files in it."""
    plugin = home / "plugins" / "holographic"
    plugin.mkdir(parents=True)
    for path in (*REPO_ROOT.glob("*.py"), REPO_ROOT / "plugin.yaml"):
        shutil.copy2(path, plugin)
    shutil.copytree(REPO_ROOT / "dictionaries", plugin / "dictionaries")
    return home


@pytest.fixture
def command(capfdbinary):
    def run(*args) -> subprocess.CompletedProcess:
        parser = argparse.ArgumentParser(prog="hermes holographic")
        cli.register_cli(parser)
        code = cli.holographic_command(parser.parse_args(["map", *args]))
        sys.stderr.flush()
        said = capfdbinary.readouterr()
        return subprocess.CompletedProcess(args, code, said.out, said.err)
    return run


def _settings(home: Path, **settings) -> None:
    (home / "config.yaml").write_text(json.dumps(  # JSON is YAML
        {"memory": {"provider": "holographic"}, "plugins": {"hermes-memory-store": settings}}), encoding="utf-8")


def _remember(db: Path, facts=FACTS) -> None:
    p = HolographicMemoryProvider(config={"db_path": str(db), "hrr_dim": 64})
    p.initialize(session_id="s1", hermes_home=str(db.parent), platform="telegram", user_id="101", user_name="Дмитрий")
    try:
        for text in facts:
            out = json.loads(p.handle_tool_call("fact_store", {"action": "add", "content": text, "origin": "said"}))
            assert out.get("status") == "added", out
    finally:
        p.shutdown()


def _python(home: Path, *args) -> subprocess.CompletedProcess:
    env = {**os.environ, "HERMES_HOME": str(home), "PYTHONPATH": str(HERMES_AGENT_REPO), "PYTHONIOENCODING": "cp1251",
           "PYTHONUTF8": "0", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, *args], capture_output=True, env=env, cwd=home, timeout=120)


def _hermes(home: Path, *args) -> subprocess.CompletedProcess:
    return _python(home, "-c", HERMES, "holographic", "map", *args)


def _map(run: subprocess.CompletedProcess) -> dict:
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    return json.loads(run.stdout.decode("utf-8"))


def _refusal(run: subprocess.CompletedProcess, code: int = 2) -> str:
    """The one line of a run that gives no map."""
    said = run.stderr.decode("utf-8", "replace")
    assert (run.returncode, run.stdout) == (code, b""), said
    assert len(said.splitlines()) == 1, said
    return said


def _files(home: Path) -> dict:
    """The stores and the settings of a home. Not SQLite's own `-wal` and `-shm`: any reader of a store in WAL mode
    leaves them, empty, beside it."""
    return {str(p.relative_to(home)): hashlib.sha256(p.read_bytes()).hexdigest() for p in home.rglob("*")
            if p.suffix == ".db" or p.name == "config.yaml"}


def test_the_command_prints_the_document_of_memory_map_py(installed):
    home = installed
    db = home / "memory_store.db"
    _remember(db)
    _settings(home, min_trust_threshold=0.42)
    (home / "cache").mkdir(exist_ok=True)
    (home / "cache" / "dream-proposals.json").write_text("not JSON", encoding="utf-8")  # the home's night is read
    before = _files(home)
    asked = ("--json", "--tz", "+07:00", "--max-facts", "2")
    from_hermes = _map(_hermes(home, *asked))
    assert _files(home) == before
    from_file = _map(_python(home, str(REPO_ROOT / "memory_map.py"), "--store", str(db), "--hermes-home", str(home),
                             "--config", str(home / "config.yaml"), *asked))
    assert from_hermes["SNAP"].pop("made")[:16] <= from_file["SNAP"].pop("made")[:16]  # two runs, a moment apart
    assert from_hermes == from_file
    assert from_hermes["schema_version"] == 1 and from_hermes["SNAP"]["tz"] == "+07:00"
    assert {f["text"] for f in from_hermes["FACTS"]} < set(FACTS) and len(from_hermes["FACTS"]) == 2
    assert from_hermes["SNAP"]["limits"]["facts"] == {"max": 2, "total": 3, "shown": 2}
    assert from_hermes["SNAP"]["ranking"]["min_trust"] == 0.42
    assert from_hermes["SNAP"]["dreaming"]["files"]["proposals"] == "unreadable"


def test_the_map_ranks_by_the_settings_memory_runs_on(home, command, monkeypatch):
    """The provider takes its settings from the core, which puts ${VAR} in and lays the administrator's file over the
    owner's. A map that reads config.yaml by itself would call the reranker off and mark other facts as low trust."""
    _remember(home / "memory_store.db")
    monkeypatch.setenv("MAP_RERANK", "on")
    monkeypatch.setenv("MAP_TRUST", "0.9")
    _settings(home, rerank="${MAP_RERANK}", min_trust_threshold="${MAP_TRUST}", temporal_decay_half_life=30)
    ranking = {"source": "config", "min_trust": 0.9, "half_life": 30, "rerank": True, "meaning": False}
    found = _map(command("--json"))
    assert found["SNAP"]["ranking"] == ranking
    assert all("low_trust" in fact["weak"] for fact in found["FACTS"])

    managed = home / "managed"
    managed.mkdir()
    (managed / "config.yaml").write_text(json.dumps(
        {"plugins": {"hermes-memory-store": {"rerank": False, "min_trust_threshold": 0.1}}}), encoding="utf-8")
    monkeypatch.setenv("HERMES_MANAGED_DIR", str(managed))
    found = _map(command("--json"))
    assert found["SNAP"]["ranking"] == {**ranking, "rerank": False, "min_trust": 0.1}
    assert not any("low_trust" in fact["weak"] for fact in found["FACTS"])


def test_the_map_says_when_there_is_no_settings_file(home, command):
    """Memory runs on the defaults then, and the map names them as such: "config" is said of a file that was read."""
    _remember(home / "memory_store.db")
    assert _map(command("--json"))["SNAP"]["ranking"]["source"] == "config"  # a file without this plugin's settings
    (home / "config.yaml").unlink()
    ranking = _map(command("--json"))["SNAP"]["ranking"]
    assert ranking == {"source": "absent", "min_trust": 0.3, "half_life": 0, "rerank": False, "meaning": False}


def test_a_text_is_screened_once_for_a_map(home, command, monkeypatch):
    """A map of a large store is mostly this check, and the command may run on a schedule: 12,000 facts took 16 s, each text
    checked for the fact, for its version and for its author's name again. Nothing of it stays in memory after the map: a text may
    be forgotten before the next one."""
    from hermes_plugin_holographic import memory_map

    asked = []
    real = memory_map._secret_in
    monkeypatch.setattr(memory_map, "_secret_in", lambda text: asked.append(text) or real(text))
    _remember(home / "memory_store.db")
    for _ in range(2):  # the second map checks them anew
        asked.clear()
        assert {f["text"] for f in _map(command("--json"))["FACTS"]} == set(FACTS)
        assert {text: asked.count(text) for text in (*FACTS, "Дмитрий")} == dict.fromkeys((*FACTS, "Дмитрий"), 1)


def test_an_empty_store_is_a_map_and_the_options_are_optional(installed):
    _remember(installed / "memory_store.db", facts=())
    empty = _map(_hermes(installed, "--json"))
    assert (empty["schema_version"], empty["FACTS"], empty["ENT"]) == (1, [], [])
    assert empty["SNAP"]["limits"]["facts"]["max"] == 1000


def test_the_store_is_found_where_the_provider_opens_it(home, command):
    _remember(home / "memory_store.db", facts=("Старая база, её больше не открывают.",))
    (home / "семья").mkdir()
    _remember(home / "семья" / "facts.db")
    _settings(home, db_path="${HERMES_HOME}/семья/facts.db")
    assert {f["text"] for f in _map(command("--json"))["FACTS"]} == set(FACTS)
    _settings(home, db_path=None)  # an empty `db_path:` line is the default store
    assert len(_map(command("--json"))["FACTS"]) == 1


def test_no_store_is_one_line_and_none_is_made(installed):
    before = _files(installed)
    assert "no store" in _refusal(_hermes(installed, "--json", "--tz", "+07:00", "--max-facts", "400"))
    assert _files(installed) == before


def test_a_store_per_person_has_no_map_from_hermes(installed):
    _remember(installed / "memory_store.db")
    _settings(installed, scope="user")
    assert "scope" in _refusal(_hermes(installed, "--json", "--tz", "+07:00", "--max-facts", "400"))


@pytest.mark.parametrize("scope", ["user", " Chat ", "users", False])
def test_a_store_per_person_or_chat_has_no_map_here(home, command, scope):
    """`users` and `false` are no scope: the provider keeps memory off for them, so there is no store to show."""
    _remember(home / "memory_store.db")
    _settings(home, scope=scope)
    said = _refusal(command("--json"))
    assert "scope" in said and not any(text in said for text in FACTS)


@pytest.mark.parametrize("scope", ["profile", " Profile ", "", None])
def test_a_profile_scope_however_written_has_a_map(home, command, scope):
    _remember(home / "memory_store.db")
    _settings(home, scope=scope)
    assert len(_map(command("--json"))["FACTS"]) == 3


@pytest.mark.parametrize("column, value", [("content", b"\xff" + FACTS[0].encode()), ("trust_score", FACTS[0])],
                         ids=["a text that is not UTF-8", "a trust that is no number"])
def test_a_store_that_cannot_be_read_says_the_kind_of_the_error_only(home, command, column, value):
    """SQLite quotes a text it cannot decode, Python a text that is no number: neither message may be passed on."""
    db = home / "memory_store.db"
    _remember(db)
    con = sqlite3.connect(db)
    con.execute("DROP TRIGGER IF EXISTS facts_au")
    con.execute(f"UPDATE facts SET {column} = CAST(? AS TEXT) WHERE fact_id = 1", (value,))
    con.commit()
    con.close()
    said = _refusal(command("--json"), code=1)
    assert "Error" in said and "Варя" not in said and "плавание" not in said


@pytest.mark.parametrize("zone", ["Mars/Base", "+24:00", "../UTC", "America"])
def test_a_wrong_zone_is_named(home, command, zone):
    """No such name, an offset past a day, a path, a folder of the zone files: each fails in its own way in Python."""
    _remember(home / "memory_store.db")
    assert repr(zone) in _refusal(command("--json", "--tz", zone))


def test_after_hermes_has_said_its_file_is_broken_the_last_line_is_the_commands(installed):
    """Hermes keeps the last copy it could read and tells the person about the file in lines of its own, before the command."""
    home = installed
    _settings(home, scope="user")
    assert "scope" in _refusal(_hermes(home, "--json"))
    with (home / "config.yaml").open("a", encoding="utf-8") as file:  # saved half-way
        file.write("\n bad: [")
    run = _hermes(home, "--json")
    said = run.stderr.decode("utf-8", "replace").strip().splitlines()
    assert (run.returncode, run.stdout) == (2, b"")
    assert len(said) > 1 and said[-1].startswith("holographic: no map: ") and "scope" in said[-1], said


def test_settings_that_cannot_be_read_give_no_map(home, command, monkeypatch):
    """Nothing says then whether each person has a store of their own: the provider keeps memory off as well."""
    import hermes_cli.config as core_config

    _remember(home / "memory_store.db")

    def broken():
        raise ValueError("line 3: OPENAI_API_KEY: sk-proj-not-a-real-key")

    monkeypatch.setattr(core_config, "load_config_readonly", broken)
    assert "config.yaml" in _refusal(command("--json"))

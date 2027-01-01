"""`hermes holographic stats` (cli.py): two numbers of the store for a caller that shows nothing else.

Requirements, in the words of who reads the numbers (a line of a pinned message: "Memory: 43 facts · 3 new in a week"):
- `current` is the number of current facts the memory map shows for the same store: nothing forgotten, ended, merged into
  another fact or refused by the screen;
- `new_7d` is how many of them were first told today or in the six days before; a fact reworded today is not new;
- only numbers leave the command: no text of the store on stdout or stderr, whatever happens;
- the numbers are of this profile or there are none: another home, a store outside the profile (the settings of a copied
  profile still name the old one's), one store per person or chat, no store, settings nobody could read: exit 3;
- a store that cannot be read is another matter, exit 1: the caller may keep the last numbers then, and not on 3;
- looking does not touch the store, and nobody who writes to it waits while the texts are checked.

The main cases go through the core's own argparse tree in a process of its own, as in test_map_command.py. The people are
invented."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import test_memory_map as family_of
from test_map_command import FACTS, HERMES, _files, _python, _remember, _settings, home, installed  # noqa: F401
from test_memory_map import _one_day  # noqa: F401
from test_restored_store import _restored

from hermes_plugin_holographic import cli, memory_map
from hermes_plugin_holographic.memory_map import export_map
from hermes_plugin_holographic.store import MemoryStore

TEXTS = (*family_of.FORGOTTEN, *family_of.SECRETS, *FACTS, family_of.CORRECTED, "Варя", "Барсик", "Дмитрий", "Сосновка",
         "плавание", "домофон")


@pytest.fixture
def command(capfdbinary):
    def run(*args) -> subprocess.CompletedProcess:
        parser = argparse.ArgumentParser(prog="hermes holographic")
        cli.register_cli(parser)
        code = cli.holographic_command(parser.parse_args(["stats", *args]))
        sys.stdout.flush()
        sys.stderr.flush()
        said = capfdbinary.readouterr()
        return subprocess.CompletedProcess(args, code, said.out, said.err)
    return run


def _hermes(where: Path, *args) -> subprocess.CompletedProcess:
    return _python(where, "-c", HERMES, "holographic", "stats", *args)


def _numbers(run: subprocess.CompletedProcess) -> tuple[int, int]:
    """(current, new_7d) of an answer that is one line of JSON with three whole numbers and nothing else."""
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    assert len(run.stdout.splitlines()) == 1, run.stdout
    found = json.loads(run.stdout)
    assert found.keys() == {"schema_version", "current", "new_7d"} and found["schema_version"] == 1
    assert {type(value) for value in found.values()} == {int}
    return found["current"], found["new_7d"]


def _refusal(run: subprocess.CompletedProcess, code: int = 3) -> str:
    said = run.stderr.decode("utf-8", "replace")
    assert (run.returncode, run.stdout) == (code, b""), said
    assert len(said.splitlines()) == 1, said
    assert not any(text in said for text in TEXTS)
    return said


def _sql(db: Path, *statements) -> None:
    con = sqlite3.connect(db)
    for statement, values in statements:
        con.execute(statement, values)
    con.commit()
    con.close()


def _at(ago: int, clock: str = "12:00") -> str:
    """That time of the machine's clock so many days ago, as the store writes a moment: in UTC."""
    day = (family_of.NOW.date() - timedelta(days=ago)).isoformat()
    return family_of._ts(datetime.fromisoformat(f"{day}T{clock}").astimezone())


# -- the numbers ----------------------------------------------------------------------------------------------------

def test_hermes_prints_the_numbers_and_touches_nothing(installed):  # noqa: F811
    _remember(installed / "memory_store.db")
    before = _files(installed)
    run = _hermes(installed, "--json", "--home", str(installed))
    assert _files(installed) == before
    assert _numbers(run) == (3, 3)
    assert run.stderr == b""


def test_the_numbers_are_those_of_the_map_and_no_text_comes_with_them(home, command):  # noqa: F811
    """A family's store with every kind of fact: ended, forgotten, merged, corrected, a password an old release kept."""
    ids = family_of._family(home)
    before = _files(home)
    run = command("--json", "--home", str(home))
    assert _files(home) == before
    # of the 16: the kindergarten ended, the debt is forgotten, one of two about the internet is merged, two are refused by
    # the screen. Of the 11 left the cat and the intercom are 400 days old and the milk 90.
    assert _numbers(run) == (11, 8)
    assert export_map(ids["db"])["SNAP"]["counts"]["current"] == 11
    said = (run.stdout + run.stderr).decode("utf-8", "replace")
    assert not any(text in said for text in TEXTS), said


def test_what_is_forgotten_is_not_counted_even_when_a_backup_put_it_back(tmp_path):
    def build(store):
        keep = store.add_fact("Синие стулья клуба стоят в сарае.")
        copy = store.add_fact("В сарае стоят синие стулья клуба.")
        store.merge_facts(keep, [copy])
        store.add_fact("Клуб собирается по пятницам.")
        return keep

    db, _ = _restored(tmp_path, build)
    counted = memory_map.count_facts(db)
    assert counted["current"] == export_map(db)["SNAP"]["counts"]["current"] == 1


def test_new_is_by_the_day_a_fact_was_first_told(home, command):  # noqa: F811
    db = home / "memory_store.db"
    _remember(db, (*FACTS, "Гараж сдан до весны."))
    first = "UPDATE fact_versions SET recorded_at = ? WHERE fact_id = ? AND seq = 1"
    # the column of `facts` says the opposite each time: a copied or repaired file may have it anew
    created = "UPDATE facts SET created_at = ? WHERE fact_id = ?"
    _sql(db, (first, (_at(6, "00:10"), 1)), (created, (_at(400), 1)),
         (first, (_at(7, "23:50"), 2)), (created, (_at(0), 2)),
         # the day beside the moment is by the zone of Hermes's settings, which may be a day ahead of the machine
         ("UPDATE fact_versions SET recorded_on = ?", (family_of.NOW.date().isoformat(),)),
         (first, (_at(0), 3)),
         (first, (_at(300), 4)))
    assert _numbers(command()) == (4, 2)  # the seventh day back is out, as is the garage
    store = MemoryStore(str(db), hrr_dim=64)
    try:
        store.change_fact(4, "Гараж сдан до лета.")  # said anew today: the fact is as old as it was
    finally:
        store.close()
    assert _numbers(command()) == (4, 2)


def test_a_store_without_a_history_goes_by_the_day_of_the_row(home, command):  # noqa: F811
    db = family_of._older_store(home, history=False)
    assert _numbers(command()) == (2, 2)
    _sql(db, ("UPDATE facts SET created_at = ? WHERE fact_id = 1", (_at(30),)))
    assert _numbers(command()) == (2, 1)


def test_an_empty_store_is_two_zeros(home, command):  # noqa: F811
    _remember(home / "memory_store.db", facts=())
    assert _numbers(command()) == (0, 0)


def test_a_writer_does_not_wait_while_the_texts_are_checked(home, command, monkeypatch):  # noqa: F811
    """The check of a large store takes seconds, and in this journal mode a COMMIT waits for whoever reads."""
    db = home / "memory_store.db"
    _remember(db)
    con = sqlite3.connect(db)
    assert con.execute("PRAGMA journal_mode = delete").fetchone()[0] == "delete"
    con.close()
    wrote = []
    real = memory_map._screen

    def screen(text):
        writer = sqlite3.connect(db, timeout=0)
        writer.execute("UPDATE facts SET helpful_count = helpful_count + 1 WHERE fact_id = 1")
        writer.commit()
        writer.close()
        wrote.append(1)
        return real(text)

    monkeypatch.setattr(memory_map, "_screen", screen)
    assert _numbers(command()) == (3, 3)
    assert len(wrote) == 3


# -- whose numbers --------------------------------------------------------------------------------------------------

def test_another_home_is_refused_and_this_one_may_be_written_in_any_way(home, command, tmp_path):  # noqa: F811
    _remember(home / "memory_store.db")
    other = tmp_path / "other"
    other.mkdir()
    assert "--home" in _refusal(command("--home", str(other)))
    assert "--home" in _refusal(command("--home", str(tmp_path / "нет такого")))
    assert _numbers(command("--home", str(home) + os.sep)) == _numbers(command("--home", str(other / ".." / home.name))) \
        == _numbers(command()) == (3, 3)


def test_a_copied_profile_does_not_answer_with_the_facts_of_the_old_one(home, command, monkeypatch):  # noqa: F811
    """`db_path` written out in full is copied with config.yaml, and goes on naming the store of the first profile."""
    _remember(home / "memory_store.db")
    _settings(home, db_path=str(home / "memory_store.db"))
    assert _numbers(command()) == (3, 3)
    copy = home / "profiles" / "work"
    copy.mkdir(parents=True)
    shutil.copy(home / "config.yaml", copy)
    monkeypatch.setenv("HERMES_HOME", str(copy))
    said = _refusal(command())
    assert "db_path" in said and str(home) not in said


def test_the_store_may_lie_deeper_in_the_home(home, command):  # noqa: F811
    (home / "семья").mkdir()
    _remember(home / "семья" / "facts.db")
    _settings(home, db_path="$HERMES_HOME/семья/facts.db")
    assert _numbers(command()) == (3, 3)


def test_no_store_is_one_line_and_none_is_made(installed):  # noqa: F811
    before = sorted(installed.rglob("*.db"))
    assert "no store" in _refusal(_hermes(installed, "--json", "--home", str(installed)))
    assert sorted(installed.rglob("*.db")) == before == []


@pytest.mark.parametrize("scope", ["user", " Chat ", "users", False])
def test_a_store_per_person_or_chat_has_no_numbers(home, command, scope):  # noqa: F811
    _remember(home / "memory_store.db")
    _settings(home, scope=scope)
    assert "scope" in _refusal(command())


def test_settings_nobody_could_read_give_no_numbers(home, command, monkeypatch):  # noqa: F811
    import hermes_cli.config as core_config

    _remember(home / "memory_store.db")

    def broken():
        raise ValueError("line 3: OPENAI_API_KEY: sk-proj-not-a-real-key")

    monkeypatch.setattr(core_config, "load_config_readonly", broken)
    said = command()
    assert (said.returncode, said.stdout) == (3, b"")
    assert b"config.yaml" in said.stderr and b"sk-proj" not in said.stderr


def test_the_last_good_settings_still_give_the_numbers(installed):  # noqa: F811
    """Memory goes on with them, so its numbers do too; what Hermes says of the file is not ours to hide."""
    _remember(installed / "memory_store.db")
    assert _numbers(_hermes(installed)) == (3, 3)
    with (installed / "config.yaml").open("a", encoding="utf-8") as file:  # saved half-way
        file.write("\n bad: [")
    run = _hermes(installed)
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    assert json.loads(run.stdout.splitlines()[-1])["current"] == 3


# -- a store that cannot be read ------------------------------------------------------------------------------------

def test_a_text_sqlite_cannot_decode_is_the_kind_of_the_error_only(home, command):  # noqa: F811
    db = home / "memory_store.db"
    _remember(db)
    _sql(db, ("DROP TRIGGER IF EXISTS facts_au", ()),
         ("UPDATE facts SET content = CAST(? AS TEXT) WHERE fact_id = 1", (b"\xff" + FACTS[0].encode(),)))
    assert "Error" in _refusal(command(), code=1)


@pytest.mark.parametrize("left", [b"not a database, FILLER " * 400, b""], ids=["another file", "an empty file"])
def test_a_file_that_is_no_store(home, command, left):  # noqa: F811
    (home / "memory_store.db").write_bytes(left)
    assert "could not be read" in _refusal(command(), code=1)

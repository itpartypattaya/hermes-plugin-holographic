"""Two sessions on one store (2026-12-23): what the person agreed to is what is done.

- a `forget` the person confirmed over one text ('expect') does not erase texts another session merged into the fact since:
  it is refused, names them, and says how to forget them too;
- a sentence the memory stores by itself (auto_extract) does not come back as a new fact when another session ended the
  same fact a moment ago: one text, one history.
"""
from __future__ import annotations

import json
import threading

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider

TEA = "Mira drinks green tea every morning before work."
TEA_AGAIN = "Mira has green tea each morning before she goes to work."
TABS = "I prefer tabs over spaces in Python code."


class Session:
    def __init__(self, path, **config):
        self.provider = HolographicMemoryProvider(config={"db_path": str(path), "hrr_dim": 64, **config})
        self.provider.initialize(session_id="s")

    def __call__(self, action, **args):
        return json.loads(self.provider.handle_tool_call("fact_store", {"action": action, **args}))

    def add(self, text):
        return self("add", content=text, origin="said")

    def current(self):
        return {r["fact_id"]: r["content"] for r in self.provider._store.read("SELECT fact_id, content FROM facts")}


@pytest.fixture
def sessions(tmp_path):
    made = [Session(tmp_path / "m.db", auto_extract=True), Session(tmp_path / "m.db")]
    yield made
    for s in made:
        s.provider.shutdown()


def test_a_forget_does_not_erase_what_another_session_merged_in_since(sessions):
    person, other = sessions
    keep, copy = person.add(TEA), person.add(TEA_AGAIN)["fact_id"]
    keep, seen = keep["fact_id"], keep["version_id"]
    other("merge", **{"fact_id": keep, "from": [copy]})
    refused = person("forget", fact_id=keep, expect={str(keep): seen})
    assert f"#{copy}" in refused["error"] and person.current() == {keep: TEA}
    assert person("history", fact_id=copy)["versions"]  # nothing of it was erased
    # shown those texts too, the person still wants them gone: the answer says how
    expect = json.loads(refused["error"].split("repeat the call with ")[1].split(" added")[0])
    assert person("forget", fact_id=keep, expect={str(keep): seen, **expect})["merged_copies"] == [copy]
    assert person.current() == {}


def test_a_forget_without_a_condition_takes_the_copies_as_before(sessions):
    person, _ = sessions
    keep, copy = person.add(TEA)["fact_id"], person.add(TEA_AGAIN)["fact_id"]
    person("merge", **{"fact_id": keep, "from": [copy]})
    assert person("forget", fact_id=keep)["merged_copies"] == [copy]


def test_a_forget_of_a_fact_with_nothing_merged_needs_only_its_own_version(sessions):
    person, _ = sessions
    tea = person.add(TEA)
    assert person("forget", fact_id=tea["fact_id"], expect={str(tea["fact_id"]): tea["version_id"]})["forgotten"]


def test_a_sentence_stored_by_itself_does_not_bring_back_a_fact_ended_meanwhile(sessions, monkeypatch):
    storing, ending = sessions
    fid = storing.add(TABS)["fact_id"]
    store, ended = storing.provider._store, []
    really = store.unless_forgotten

    def write(*texts):  # the write is about to begin: the other session ends the fact just before it
        if not ended:
            ended.append(ending("end", fact_id=fid)["status"])
        return really(*texts)

    monkeypatch.setattr(store, "unless_forgotten", write)
    # the fact holds and says the same: near_duplicate would stop here, and it is not what this test is about
    monkeypatch.setattr(storing.provider._retriever, "near_duplicate", lambda text: None)
    storing.provider._auto_extract_facts([{"role": "user", "content": TABS}], store)
    assert ended == ["ended"]  # the race did happen
    assert storing.current() == {}  # one fact with one history, and it has ended
    assert [r["fact_id"] for r in store.read("SELECT DISTINCT fact_id FROM fact_versions")] == [fid]


def test_a_text_added_while_another_session_ends_it_stays_one_fact(sessions, monkeypatch):
    adding, ending = sessions
    fid = adding.add(TEA)["fact_id"]
    store, threads = adding.provider._store, []
    really_read = store.read

    def read(sql, *args):
        rows = really_read(sql, *args)
        if sql == "SELECT 1 FROM facts WHERE content = ?" and not threads:  # it holds now — and ends right after
            threads.append(threading.Thread(target=lambda: ending("end", fact_id=fid)))
            threads[0].start()
            threads[0].join(1.0)
        return rows

    monkeypatch.setattr(store, "read", read)
    adding.add(TEA)
    threads[0].join(20)
    monkeypatch.undo()
    assert adding.current() == {}
    assert [r["fact_id"] for r in store.read("SELECT DISTINCT fact_id FROM fact_versions")] == [fid]


@pytest.mark.parametrize("message", [
    "Translate the following customer email:\n\nI prefer green tea every morning before breakfast.",
    "Переведи письмо клиента:\nЯ предпочитаю зелёный чай каждое утро перед завтраком.",
    "What do you make of this?\n> I prefer to work from home on Tuesdays.",
    "Fix the wording\n```\nI prefer to use Python for backend development.\n```",
    "Please translate this email:\r\nI prefer green tea every morning before breakfast.",
    "Hi! One more thing.\nThe customer wrote:\nI prefer green tea every morning before breakfast.",
])
def test_what_the_person_handed_over_is_not_stored_as_theirs(sessions, message):
    storing, _ = sessions
    storing.provider._auto_extract_facts([{"role": "user", "content": message}], storing.provider._store)
    assert storing.current() == {}


@pytest.mark.parametrize("message, stored", [
    ("I prefer tabs over spaces in Python code.\nTranslate this email:\nI prefer green tea every morning before breakfast.",
     TABS),
    ("I prefer `uv` over pip for Python projects.", "I prefer `uv` over pip for Python projects."),  # stored whole
    ("Short answer:\nI prefer tabs over spaces in Python code.", TABS),  # a line with a colon hands nothing over
    ("About my email habits:\nI prefer tabs over spaces in Python code.", TABS),
    ("Примерно так:\nI prefer tabs over spaces in Python code.", TABS),
    ("Remember for every review:\nI prefer tabs over spaces in Python code.", TABS),
])
def test_the_persons_own_words_beside_it_still_are(sessions, message, stored):
    storing, _ = sessions
    storing.provider._auto_extract_facts([{"role": "user", "content": message}], storing.provider._store)
    assert list(storing.current().values()) == [stored]


@pytest.mark.parametrize("line", ["email ", "письмо ", '{"email":"a@b.c","check":1},', "translate this: "])
def test_a_long_pasted_line_is_read_in_a_moment(line):
    """A pasted log or JSON of 200 KB held the turn for half a minute."""
    import time

    from hermes_plugin_holographic import _without_handed_over
    start = time.perf_counter()
    _without_handed_over(line * (200_000 // len(line)))
    assert time.perf_counter() - start < 2

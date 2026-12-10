"""Phase F4 of the fact bridge on Hermes: the received store (docs/bridge.md 3.3, 12.4, 14, 15).

The requirement, in the owner's words: facts I send from my PC to Hermes land in a store of their own,
`$HERMES_HOME/holographic-bridge/<pair>.db`. Hermes shows them to me and to nobody else, and only in my private chats:
my DM with the agent, and the private chats I list in `inbox_chats`. Never in a group, a supergroup, a channel or a
group's topic — not even my own message there, not even when such an id got into the list by mistake. Cron jobs and
subagents have no person behind them and see nothing. What I change or add about a received fact in my DM stays in the
received store. No outside service (embeddings, rerank) ever gets their text. A forget the bridge writes from another
process is not recalled by the gateway that is already running.

Every test asserts the absence of the received fact's words from every output a context without access gets."""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider, received
from hermes_plugin_holographic.store import MemoryStore

OWNER, STRANGER = "111", "222"
PAIR = "pc"
STORE = f"received:{PAIR}"
SECRET = "Quillon keeps the amber ledger in the cedar vault"
WORDS = ("quillon", "amber", "cedar", "vault")  # each alone marks the received fact's text
QUESTION = "Where does Quillon keep the amber ledger?"
SHARED = "Mirela waters the fern every Sunday"
REPO = Path(__file__).resolve().parent.parent
HERMES_AGENT_REPO = Path(os.environ.get("HERMES_AGENT_REPO") or Path.home() / ".hermes" / "hermes-agent").expanduser()


@pytest.fixture
def home(_isolated_hermes_home):
    return _isolated_hermes_home


def received_path(home, pair=PAIR) -> Path:
    """Where the provider reads a pair's received store (and where the endpoint is told to write it)."""
    return Path(home) / received.RECEIVED_DIR / f"{pair}.db"


def make_received(home, *facts, pair=PAIR) -> list[int]:
    """A received store as the bridge endpoint leaves it: identified as the pair's receiver (8.8), then facts."""
    store = MemoryStore(db_path=str(received_path(home, pair)), hrr_dim=64)
    try:
        store.bridge_identify(pair, create=True)
        return [store.add_fact(text) for text in facts]
    finally:
        store.close()


def pair_config(**more) -> dict:
    return {PAIR: {"owner_platform": "telegram", "owner_user_id": OWNER, **more}}


def provider(home, *, context="primary", platform="telegram", chat_type="dm", chat_id=OWNER, user_id=OWNER,
             thread_id=None, profile=None, pairs=None, **config) -> HolographicMemoryProvider:
    p = HolographicMemoryProvider(config={"db_path": str(Path(home) / "memory_store.db"), "hrr_dim": 64,
                                          "bridge_received": pair_config() if pairs is None else pairs, **config})
    ident = {k: v for k, v in (("chat_type", chat_type), ("chat_id", chat_id), ("user_id", user_id),
                               ("thread_id", thread_id), ("agent_identity", profile)) if v}
    p.initialize(session_id=f"s-{context}-{chat_type}-{chat_id}", hermes_home=str(home), platform=platform,
                 agent_context=context, **ident)
    return p


def turn(p, author=OWNER, *, bot=False, message=QUESTION) -> None:
    p.on_turn_start(1, message, author_id=author, author_name="Ann", author_is_bot=bot)


def assert_no_text(outputs) -> None:
    for out in outputs:
        low = (out or "").lower()
        assert not any(word in low for word in WORDS), out


def every_read(p, rid: int) -> list[str]:
    """Every read path a turn has: recall before it, every reading action of fact_store with and without the
    received store named, a call by id, rating, the system prompt; the after-turn work and the session's end."""
    out = [p.system_prompt_block(), p.prefetch(QUESTION)]
    reads = ({"action": "search", "query": "amber ledger"},
             {"action": "search", "query": "amber ledger", "as_of": date.today().isoformat()},
             {"action": "probe", "entity": "Quillon"}, {"action": "related", "entity": "Quillon"},
             {"action": "reason", "entities": ["Quillon"]}, {"action": "list"}, {"action": "contradict"},
             {"action": "history", "fact_id": rid}, {"action": "export"}, {"action": "stats"},
             {"action": "entities"}, {"action": "review"})
    for args in reads:
        out.append(p.handle_tool_call("fact_store", args))
        out.append(p.handle_tool_call("fact_store", {**args, "store": STORE}))
    out.append(p.handle_tool_call("fact_feedback", {"action": "helpful", "fact_id": rid, "store": STORE}))
    p.sync_turn(QUESTION, "I do not know.", session_id="", turn_author={"id": OWNER, "name": "Ann", "is_bot": False})
    p.on_session_end([{"role": "user", "content": QUESTION}])
    out.append(p.prefetch(QUESTION + " again"))
    return out


# -- T-PRIV-01: nobody but the owner, nowhere but the owner's private chats -------------------------------------------

def test_priv01_owner_dm_reads_received_store(home):
    """The control: in the owner's DM the received fact is recalled, found and readable by its number."""
    rid, = make_received(home, SECRET)
    p = provider(home)
    turn(p)
    block = p.prefetch(QUESTION)
    assert f"- {STORE}#{rid} " in block and "cedar vault" in block
    found = json.loads(p.handle_tool_call("fact_store", {"action": "search", "query": "amber ledger"}))
    assert [(r["store"], r["fact_id"]) for r in found["results"]] == [(STORE, rid)]
    assert found["results"][0]["address"].endswith(f":{rid}")
    history = p.handle_tool_call("fact_store", {"action": "history", "fact_id": rid, "store": STORE})
    assert "cedar vault" in history
    p.shutdown()


def _past_config(p, chat_id: str) -> None:
    """The id got into inbox_chats past the configuration check (edited in memory, a future bug)."""
    p._pairs = [dataclasses.replace(p._pairs[0], inbox_chats=frozenset({chat_id}))]


DENIED = {
    "group": dict(chat_type="group", chat_id="-100555"),
    "owner_group_listed": dict(chat_type="group", chat_id="-100555", listed=True),
    "owner_topic_listed": dict(chat_type="forum", chat_id="-100555", thread_id="7", listed=True),
    "owner_thread_listed": dict(chat_type="thread", chat_id="-100555", thread_id="7", listed=True),
    "channel_listed": dict(chat_type="channel", chat_id="-100555", listed=True),
    "cron": dict(context="cron"),
    "cron_without_chat": dict(context="cron", platform="cron", chat_type=None, chat_id=None, user_id=None),
    "subagent": dict(context="subagent"),
    "flush": dict(context="flush"),
    "stranger_dm": dict(chat_id=STRANGER, user_id=STRANGER, author=STRANGER),
    "stranger_in_owner_chat": dict(author=STRANGER),
    "bot_author": dict(bot=True),
    "unlisted_private_chat": dict(chat_id="555"),
    "other_platform": dict(platform="discord"),
    "other_profile": dict(profile="default", pairs=pair_config(owner_profile="work")),
    "cli_no_identity": dict(platform="cli", chat_type=None, chat_id=None, user_id=None, author=None),
}


@pytest.mark.parametrize("case", sorted(DENIED))
def test_priv01_received_fact_absent_from_every_read_path(home, case):
    rid, = make_received(home, SECRET)
    settings = dict(DENIED[case])
    listed, author, bot = settings.pop("listed", False), settings.pop("author", OWNER), settings.pop("bot", False)
    p = provider(home, **settings)
    p._store.add_fact(SHARED)
    if listed:
        _past_config(p, settings["chat_id"])
    turn(p, author, bot=bot)
    assert_no_text(every_read(p, rid))
    p.shutdown()


def test_priv01_received_store_as_db_path_is_refused(home):
    """db_path pointed at the received store would make it everyone's store: it does not open as one."""
    make_received(home, SECRET)
    p = provider(home, chat_type="group", chat_id="-100555",
                 db_path=str(received_path(home)))
    turn(p)
    out = [p.system_prompt_block(), p.prefetch(QUESTION),
           p.handle_tool_call("fact_store", {"action": "search", "query": "amber ledger"})]
    assert_no_text(out)
    assert "received store" in out[0]
    p.shutdown()


# -- T-PRIV-08: inbox_chats holds private chats only -------------------------------------------------------------------

@pytest.mark.parametrize("chat", ["-100123456", "-4567", "-100123456:45", "123/7", "555#2", "room 5"])
def test_priv08_group_supergroup_channel_topic_refused_with_the_id(home, chat, caplog):
    pairs, problems = received.pairs_from({"bridge_received": pair_config(inbox_chats=["555", chat])})
    assert pairs == [] and len(problems) == 1 and chat in problems[0] and "refused" in problems[0]
    rid, = make_received(home, SECRET)
    with caplog.at_level(logging.ERROR):
        p = provider(home, pairs=pair_config(inbox_chats=["555", chat]))
    assert any(chat in r.getMessage() for r in caplog.records)
    turn(p)  # the owner's own DM: the pair is refused whole, so nothing of it is read even there
    assert_no_text([p.prefetch(QUESTION), p.handle_tool_call("fact_store", {"action": "search", "query": "amber"})])
    p.shutdown()


def test_priv08_private_chats_accepted_and_read_there(home):
    pairs, problems = received.pairs_from({"bridge_received": pair_config(inbox_chats=["555", 777])})
    assert problems == [] and pairs[0].inbox_chats == {"555", "777"} and pairs[0].dm_chat_id == OWNER
    make_received(home, SECRET)
    p = provider(home, chat_id="555", pairs=pair_config(inbox_chats=["555"]))
    turn(p)
    assert "cedar vault" in p.prefetch(QUESTION)
    p.shutdown()


# -- T-PRIV-02: scope=user, the author changes per turn ------------------------------------------------------------------

def test_priv02_user_scope_attaches_per_turn_for_the_owner_only(home):
    make_received(home, SECRET)
    p = provider(home, scope="user")
    search = {"action": "search", "query": "amber ledger"}
    turn(p, OWNER)
    assert "cedar vault" in p.prefetch(QUESTION)
    turn(p, STRANGER, message=QUESTION + " please")
    assert p._scope_key.endswith(STRANGER)  # the active store followed the author
    assert_no_text([p.prefetch(QUESTION + " please"), p.handle_tool_call("fact_store", search),
                    p.handle_tool_call("fact_store", {**search, "store": STORE})])
    turn(p, OWNER, message=QUESTION + " now")
    assert "cedar vault" in p.handle_tool_call("fact_store", search)
    p.shutdown()
    g = provider(home, scope="user", chat_type="group", chat_id="-100555")
    turn(g, OWNER)
    assert_no_text([g.prefetch(QUESTION), g.handle_tool_call("fact_store", search)])
    g.shutdown()


# -- T-PRIV-04: edits and extraction about a received fact stay in the received store --------------------------------

def _texts(path) -> list[str]:
    conn = sqlite3.connect(str(path))
    try:
        return [r[0] for r in conn.execute("SELECT content FROM facts ORDER BY fact_id")]
    finally:
        conn.close()


def test_priv04_change_and_add_about_a_received_fact_go_to_the_received_store(home):
    rid, = make_received(home, SECRET)
    p = provider(home)
    p._store.add_fact(SHARED)
    turn(p)
    changed = json.loads(p.handle_tool_call("fact_store", {
        "action": "change", "fact_id": rid, "store": STORE, "origin": "said",
        "content": "Quillon keeps the amber ledger in the cedar vault upstairs"}))
    assert changed.get("store") is None and "error" not in changed, changed
    added = json.loads(p.handle_tool_call("fact_store", {
        "action": "add", "store": STORE, "origin": "said", "content": "The cedar vault key hangs by the door"}))
    assert "error" not in added, added
    received_texts = _texts(received_path(home))
    assert "Quillon keeps the amber ledger in the cedar vault upstairs" in received_texts
    assert "The cedar vault key hangs by the door" in received_texts
    assert_no_text(_texts(Path(home) / "memory_store.db"))
    p.shutdown()


def test_priv04_extraction_about_a_received_fact_goes_to_the_received_store(home):
    make_received(home, SECRET)
    p = provider(home, auto_extract=True)
    owner = {"id": OWNER, "name": "Ann", "is_bot": False}
    turn(p, message="I prefer to keep the amber ledger in the cedar vault at night.")
    p.sync_turn("I prefer to keep the amber ledger in the cedar vault at night.", "Noted.", turn_author=owner)
    turn(p, message="I prefer green tea in the morning.")
    p.sync_turn("I prefer green tea in the morning.", "Noted.", turn_author=owner)
    p.shutdown()
    # A whole transcript (session end): the DM of a core that names no author per turn is the person named at start
    p = provider(home, auto_extract=True)
    p.on_session_end([{"role": "user", "content": "I always lock the cedar vault before I sleep."},
                      {"role": "user", "content": "I always walk the dog at seven."}])
    shared = _texts(Path(home) / "memory_store.db")
    inbox = _texts(received_path(home))
    assert_no_text(shared)
    assert any("green tea" in t for t in shared) and any("walk the dog" in t for t in shared)  # not everything moves
    assert any("amber ledger in the cedar vault at night" in t for t in inbox)
    assert any("lock the cedar vault" in t for t in inbox)
    p.shutdown()


# -- T-PRIV-05: no embedding, spare, reserve or rerank request about the received store -------------------------------

def test_priv05_no_outside_request_about_received_facts(home, monkeypatch):
    pytest.importorskip("numpy")
    from hermes_plugin_holographic import embeddings, rerank
    from test_holographic_embedding_spare import _Response, fake_vector

    class Wire:
        """Every embeddings and rerank endpoint: records each request body, answers as the service would."""

        def __init__(self):
            self.bodies: list[str] = []

        def open(self, request, timeout=None):
            body = request.data.decode("utf-8")
            self.bodies.append(body)
            data = json.loads(body)
            if "documents" in data:
                n = len(data["documents"])
                answer = {"results": [{"index": i, "relevance_score": float(n - i)} for i in range(n)]}
            else:
                answer = {"data": [{"object": "embedding", "index": i, "embedding": fake_vector(t)}
                                   for i, t in enumerate(data["input"])], "model": data["model"]}
            return _Response(json.dumps(answer).encode())

    wire = Wire()
    monkeypatch.setattr(embeddings, "_OPENER", wire)
    monkeypatch.setattr(rerank, "_OPENER", wire)
    for name in ("FIRST_KEY", "SPARE_KEY", "RESERVE_KEY"):
        monkeypatch.setenv(name, "sk-not-real")
    rid, _ = make_received(home, SECRET, "Quillon brews the amber tea")
    p = provider(home, embeddings="on", embedding_url="https://first.example.net/v1", embedding_model="fake-1",
                 embedding_key_env="FIRST_KEY", embedding_fallback_url="https://spare.example.org/v1",
                 embedding_fallback_key_env="SPARE_KEY", embedding_reserve_url="https://reserve.example.com/v1",
                 embedding_reserve_model="other-small", embedding_reserve_key_env="RESERVE_KEY",
                 rerank="on", rerank_url="https://rerank.example.net/v1/rerank", rerank_model="stub")
    # Vectors of the received facts, as if a model had once made them: were search by meaning on for this store, a
    # message's vector would be asked to meet them
    planted = MemoryStore(db_path=str(received_path(home)), hrr_dim=64)
    try:
        for (tag, table) in ((p._embedding.tag, embeddings.VECTORS),
                             (p._reserve_embedding.tag, embeddings.RESERVE_VECTORS)):
            planted.put_vectors(tag, [(fact_id, embeddings.text_hash(embeddings.vector_text(content, "")),
                                       embeddings.to_blob(fake_vector(content)))
                                      for fact_id, content in planted.read("SELECT fact_id, content FROM facts")],
                                table)
    finally:
        planted.close()
    for text in (SHARED, "Quillon owns an amber umbrella", "The amber lamp is in the hall"):
        p._store.add_fact(text)
    for _ in range(4):  # the shared store's vectors: the endpoints work and are asked
        p.sync_turn("x", "y")
    assert wire.bodies, "the shared store's vectors were never asked: the test would prove nothing"
    turn(p)
    before = len(wire.bodies)
    for args in ({"action": "search", "query": "amber ledger"}, {"action": "probe", "entity": "Quillon"},
                 {"action": "list"}, {"action": "history", "fact_id": rid}):
        assert "cedar" in p.handle_tool_call("fact_store", {**args, "store": STORE})
    assert len(wire.bodies) == before  # a call on the received store alone asks no outside service
    assert "cedar vault" in p.prefetch(QUESTION)
    assert "cedar vault" in p.handle_tool_call("fact_store", {"action": "search", "query": "amber ledger"})
    for _ in range(4):
        p.sync_turn(QUESTION, "In the cedar vault.", turn_author={"id": OWNER, "name": "Ann", "is_bot": False})
    assert len(wire.bodies) > before  # the shared store's recall did use them
    assert not any("cedar" in body or "brews" in body for body in wire.bodies)
    conn = sqlite3.connect(str(received_path(home)))
    try:
        vectors = sum(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                      for table in (embeddings.VECTORS, embeddings.RESERVE_VECTORS)
                      if conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone())
    finally:
        conn.close()
    assert vectors == 4  # the planted ones: none made for the received store
    p.shutdown()


# -- T-PRIV-07: the received store is not where stores are listed ------------------------------------------------------

def test_priv07_received_store_not_listed_with_stores(home, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    p = provider(home, scope="user", db_path=str(elsewhere / "memory_store.db"))
    turn(p)
    p._store.add_fact(SHARED)  # a per-user store exists, so listing finds something
    make_received(home, SECRET)
    path = p._pairs[0].path(str(home))
    assert path.is_file()
    listed = set(p.backup_paths())
    for base in (Path(home), elsewhere):  # where Hermes and a dream list stores
        for folder in ("holographic-users", "holographic-chats"):
            listed |= {str(f.resolve()) for f in (base / folder).glob("*.db")}
    assert listed, "nothing listed: the check would prove nothing"
    assert str(path.resolve()) not in listed
    assert not any(part in ("holographic-users", "holographic-chats") for part in path.parts)
    p.shutdown()


# -- T-CLN-04: a forget written by another process is not recalled by a running gateway ------------------------------

def _forget_elsewhere(home, db: Path, fact_id: int) -> None:
    """A forget through the store's own handler, in another process (as the bridge endpoint writes it)."""
    script = "\n".join([
        "import importlib.util, sys",
        f"sys.path.insert(0, {str(HERMES_AGENT_REPO)!r})",
        f"spec = importlib.util.spec_from_file_location('hermes_plugin_holographic', {str(REPO / '__init__.py')!r},"
        f" submodule_search_locations=[{str(REPO)!r}])",
        "m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m)",
        "from hermes_plugin_holographic.store import MemoryStore",
        f"s = MemoryStore(db_path={str(db)!r}, hrr_dim=64)",
        f"assert s.forget_fact({fact_id})['forgotten']",
        "s.close()"])
    done = subprocess.run([sys.executable, "-c", script], stdin=subprocess.DEVNULL, capture_output=True, timeout=180,
                          env={**os.environ, "HERMES_HOME": str(home)})
    assert done.returncode == 0, done.stderr.decode(errors="replace")[-400:]


def _held(p, key: str) -> str:
    """What the running provider keeps of recalled facts: the lines it injected (presence gate), the analysed texts
    and the ids of every revision it tracks for the store of *key*."""
    retriever = p._stores[key][1]
    return repr([p._emitted, p._injected, p._snapshots, retriever.held_ids(),
                 [text for text, _ in retriever._current.cache.values()]])


@pytest.mark.parametrize("where", ["received", "shared"])
def test_cln04_forget_from_another_process_is_not_recalled(home, where):
    if where == "received":
        rid, = make_received(home, SECRET)
        db, key = received_path(home), STORE
    p = provider(home, prefetch_presence_gate=True)
    if where == "shared":
        rid, db, key = p._store.add_fact(SECRET), Path(home) / "memory_store.db", ""
    turn(p)
    assert "cedar vault" in p.prefetch(QUESTION)
    assert "cedar vault" in p.handle_tool_call("fact_store", {"action": "search", "query": "amber ledger"})
    assert "cedar vault" in _held(p, key)  # the running gateway holds the fact's text
    _forget_elsewhere(home, db, rid)
    turn(p, message="Where is the amber ledger now?")
    assert_no_text([p.prefetch("Where is the amber ledger now?"),
                    p.handle_tool_call("fact_store", {"action": "search", "query": "amber ledger"})])
    assert "cedar vault" not in _held(p, key) and f"({rid}, " not in _held(p, key)
    p.shutdown()

"""Phase F5 of the fact bridge on Hermes: the owner approves what may go to the PC (docs/bridge.md 5, 7, 14, 15).

The requirement, in the owner's words: the facts of my profile store wait for my decision before anything of them may
leave for my PC. My agent's dream counts them in batches of at most ten facts of one topic; my agent shows them
to me all at once (revision 4, see test_bridge_preselect.py). Only I can answer, and
only in my DM with the agent — not a cron job, not a subagent, not a group, not another person. My answer ("all", "all
but 3", "none", "never such") applies to exactly the facts I was shown, as they were shown: a fact changed since then is
asked again, one forgotten while its batch waited is not shown at all. The first batch tells me where the shown text
goes. Approving a fact to be sent never says it is true. Until a pair is set to send from here, none of this exists.

The queue the dream keeps (`candidates`) holds addresses and fingerprints, never a text or a name."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider, bridge
from hermes_plugin_holographic.store import MemoryStore

OWNER, STRANGER = "111", "222"
PAIR = "pc"
REPO = Path(__file__).resolve().parent.parent
QUILLON = [f"Quillon keeps amber ledger number {n} in the cedar vault" for n in range(1, 13)]  # 12 facts, one name
PREFS = ["Mirela prefers oolong tea in the evening", "Mirela takes the night train to Ostrava",
         "Mirela waters the fern every Sunday"]
WORDS = ("quillon", "amber", "cedar", "mirela", "oolong", "ostrava", "fern")


@pytest.fixture
def home(_isolated_hermes_home):
    return _isolated_hermes_home


def pair_config(send=True, **more) -> dict:
    return {PAIR: {"owner_platform": "telegram", "owner_user_id": OWNER, **({"send_from": ["profile"]} if send else {}),
                   **more}}


def provider(home, *, context="primary", platform="telegram", chat_type="dm", chat_id=OWNER, user_id=OWNER,
             thread_id=None, pairs=None, **config) -> HolographicMemoryProvider:
    p = HolographicMemoryProvider(config={"db_path": str(Path(home) / "memory_store.db"), "hrr_dim": 64,
                                          **({"bridge_received": pairs} if pairs is not False else {}), **config})
    ident = {k: v for k, v in (("chat_type", chat_type), ("chat_id", chat_id), ("user_id", user_id),
                               ("thread_id", thread_id)) if v}
    p.initialize(session_id=f"s-{context}-{chat_type}-{chat_id}", hermes_home=str(home), platform=platform,
                 agent_context=context, **ident)
    return p


def owner(home, **config) -> HolographicMemoryProvider:
    p = provider(home, pairs=pair_config(), **config)
    turn(p)
    return p


def turn(p, author=OWNER, *, bot=False) -> None:
    p.on_turn_start(1, "what may go to my PC?", author_id=author, author_name="Ann", author_is_bot=bot)


def add(p, text, *, names=(), category="general", origin="said") -> int:
    return p._store.add_fact_status(text, category=category, entities=list(names),
                                    source={"via": "tool", "origin": origin})[0]


def call(p, **args) -> dict:
    return json.loads(p.handle_tool_call("fact_bridge", args))


def assert_no_text(*outputs) -> None:
    for out in outputs:
        low = (out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)).lower()
        assert not any(word in low for word in WORDS), out


def rows(db, sql, params=()) -> list:
    store = MemoryStore(db_path=str(db), hrr_dim=64)
    try:
        return [tuple(r) for r in store.read(sql, params)]
    finally:
        store.close()


def queued(p) -> dict:
    """What the dream gets: `candidates` of the profile store, read-only."""
    return bridge.candidates(p._store.db_path, PAIR)


# -- candidates: batches of at most 10 facts of one topic, addresses and fingerprints only ----------------------------

def test_candidates_are_batches_of_at_most_ten_facts_of_one_topic_without_text(home):
    p = owner(home)
    quillon = [add(p, t, names=["Quillon"]) for t in QUILLON]
    prefs = [add(p, t, category="user_pref") for t in PREFS]
    single = add(p, "Ostrava station has a cedar bench", names=["Ostrava"])  # a name only one waiting fact has
    p._store.bridge_identify(PAIR)
    answer = queued(p)
    assert_no_text(answer)
    assert answer["pending"] == 16
    base = p._store.bridge_store_id()
    batches = [[int(item[1].split(":")[1]) for item in b["items"]] for b in answer["batches"]]
    assert [b["topic"] for b in answer["batches"]] == ["entity", "entity", "category", "category"]
    assert batches == [quillon[:10], quillon[10:], prefs, [single]]  # one topic each, never more than 10
    for b in answer["batches"]:
        assert [item[0] for item in b["items"]] == list(range(1, len(b["items"]) + 1))
        for _, address, fp in b["items"]:
            assert address.startswith(base + ":")
            state = bridge.lookup(p._store.db_path, {"pair": PAIR, "store": base,
                                                     "items": [{"target": int(address.split(":")[1])}]})
            assert state["items"][0]["state"]["fingerprint"] == fp
    p.shutdown()


def test_approved_excluded_and_ruled_out_facts_are_no_candidates(home):
    p = owner(home)
    sent, kept, ruled, waiting = (add(p, t) for t in PREFS[:2] + ["Quillon keeps the ledger", "Ostrava is cold"])
    p._store.bridge_identify(PAIR)
    fp = {item[1]: item[2] for b in queued(p)["batches"] for item in b["items"]}
    base = p._store.bridge_store_id()
    p._store.bridge_decide(PAIR, sent, fp[f"{base}:{sent}"], decided_by=OWNER)
    p._store.bridge_decide(PAIR, kept, fp[f"{base}:{kept}"], decided_by=OWNER, decision="exclude")
    p._store.change_fact(ruled, "Quillon keeps the ledger in the vault", category="secret_stuff")
    p._store.bridge_rule(PAIR, "exclude_category", "secret_stuff")
    answer = queued(p)
    assert answer["pending"] == 1
    assert [item[1] for b in answer["batches"] for item in b["items"]] == [f"{base}:{waiting}"]
    p.shutdown()


# -- showing: the text only now, the first batch tells where it goes ---------------------------------------------------

def test_the_first_batch_tells_the_owner_where_the_text_goes_and_later_ones_do_not(home):
    p = owner(home)
    for t in QUILLON[:4]:  # the larger topic comes first in the batch
        add(p, t, names=["Quillon"])
    for t in PREFS:
        add(p, t, category="user_pref")
    first = call(p, action="show")
    assert "notice" in first and "history of this DM" in first["notice"]
    # every waiting fact at once, topic after topic (revision 4: the agent picks from all of them)
    assert [f["n"] for f in first["facts"]] == list(range(1, 8))
    assert [f["text"] for f in first["facts"]] == QUILLON[:4] + PREFS
    assert first["facts"][0]["topic"] == {"kind": "entity", "name": "Quillon"}
    assert first["facts"][-1]["topic"] == {"kind": "category", "name": "user_pref"}
    again = call(p, action="show")  # not answered: the same facts, the earlier batch expires
    assert "notice" not in again and [f["text"] for f in again["facts"]] == QUILLON[:4] + PREFS
    turn(p)  # the owner's reply comes in a later message (T-APR-11)
    assert call(p, action="resolve", batch_id=first["batch_id"], answer="all")["error"].startswith("expired:")
    assert call(p, action="resolve", batch_id=again["batch_id"], answer="all")["approved"] == list(range(1, 8))
    assert call(p, action="show")["waiting"] == 0
    assert rows(p._store.db_path, "SELECT state FROM bridge_batches ORDER BY rowid") == [("expired",), ("resolved",)]
    p.shutdown()


# -- T-APR-01: approving to send is no confirmation of truth -------------------------------------------------------------

def test_apr01_approving_writes_no_confirmation_and_keeps_the_origin(home):
    p = owner(home)
    facts = [add(p, t, category="user_pref", origin="inferred") for t in PREFS]
    trust = rows(p._store.db_path, "SELECT fact_id, trust_score FROM facts ORDER BY fact_id")
    shown = call(p, action="show")
    turn(p)  # the owner's reply comes in a later message (T-APR-11)
    done = call(p, action="resolve", batch_id=shown["batch_id"], answer="all")
    assert done["approved"] == [1, 2, 3]
    db = p._store.db_path
    assert rows(db, "SELECT COUNT(*) FROM fact_confirmations") == [(0,)]
    assert rows(db, "SELECT src_origin FROM fact_versions ORDER BY fact_id") == [("inferred",)] * 3
    assert rows(db, "SELECT fact_id, trust_score FROM facts ORDER BY fact_id") == trust
    assert rows(db, "SELECT fact_id, decision, decided_by, batch_id FROM bridge_approvals ORDER BY fact_id") == [
        (f, "send", OWNER, shown["batch_id"]) for f in facts]
    sent = bridge.export(db, {"pair": PAIR, "store": p._store.bridge_store_id(), "linked": [], "candidates": True})
    assert {f["fact_id"]: f["revision"]["origin"] for f in sent["facts"]} == {f: "inferred" for f in facts}
    p.shutdown()


# -- T-APR-02: the answer is resolved against the items as shown -------------------------------------------------------

def test_apr02_all_but_after_the_candidate_list_changed_applies_to_the_stored_items(home):
    p = owner(home)
    first, middle, last = (add(p, t, category="user_pref") for t in PREFS)
    shown = call(p, action="show")
    assert [f["text"] for f in shown["facts"]] == PREFS
    # the list changes before the answer: #1 is approved through another batch, and a new fact waits
    base = p._store.bridge_store_id()
    fp = {item[1]: item[2] for b in queued(p)["batches"] for item in b["items"]}
    p._store.bridge_decide(PAIR, first, fp[f"{base}:{first}"], decided_by=OWNER)
    newcomer = add(p, "Mirela fixed the bike on Friday", category="user_pref")
    turn(p)  # the owner's reply comes in a later message (T-APR-11)
    done = call(p, action="resolve", batch_id=shown["batch_id"], answer="all_but", **{"except": [2]})
    assert (done["approved"], done["excluded"]) == ([1, 3], [2])
    decided = dict(rows(p._store.db_path, "SELECT fact_id, decision FROM bridge_approvals"))
    assert decided == {first: "send", middle: "exclude", last: "send"}  # a rebuilt batch would keep #2, drop #3
    assert [item[1] for b in queued(p)["batches"] for item in b["items"]] == [f"{base}:{newcomer}"]
    p.shutdown()


def test_never_such_adds_a_rule_from_the_batch_and_its_facts_stop_waiting(home):
    p = owner(home)
    for t in QUILLON[:3]:
        add(p, t, names=["Quillon"])
    other = add(p, PREFS[0], category="user_pref")
    shown = call(p, action="show")
    turn(p)  # the owner's reply comes in a later message (T-APR-11)
    done = call(p, action="resolve", batch_id=shown["batch_id"], answer="never", never="entity", name="Quillon")
    assert done["rule"] == {"kind": "exclude_entity", "value": "quillon"}
    assert rows(p._store.db_path, "SELECT kind, value_key, from_batch FROM bridge_rules") == [
        ("exclude_entity", "quillon", shown["batch_id"])]
    assert rows(p._store.db_path, "SELECT COUNT(*) FROM bridge_approvals") == [(0,)]
    assert [item[1] for b in queued(p)["batches"] for item in b["items"]] == [f"{p._store.bridge_store_id()}:{other}"]
    again = call(p, action="resolve", batch_id=shown["batch_id"], answer="all")
    assert again["error"].startswith("resolved:")
    p.shutdown()


# -- T-APR-03 at the answer: a fact changed after it was shown is not approved ------------------------------------------

def test_apr03_an_item_changed_after_showing_is_not_approved_and_asked_again(home):
    p = owner(home)
    first, changed, last = (add(p, t, category="user_pref") for t in PREFS)
    shown = call(p, action="show")
    p._store.change_fact(changed, "Mirela takes the morning train to Ostrava")
    turn(p)  # the owner's reply comes in a later message (T-APR-11)
    done = call(p, action="resolve", batch_id=shown["batch_id"], answer="all")
    assert (done["approved"], done["changed_since_approval"]) == ([1, 3], [2])
    assert sorted(r[0] for r in rows(p._store.db_path, "SELECT fact_id FROM bridge_approvals")) == [first, last]
    again = call(p, action="show")
    assert [f["text"] for f in again["facts"]] == ["Mirela takes the morning train to Ostrava"]
    p.shutdown()


# -- T-APR-06: only the owner, only in the owner's DM -----------------------------------------------------------------

DENIED = {
    "cron": dict(context="cron"),
    "cron_without_chat": dict(context="cron", platform="cron", chat_type=None, chat_id=None, user_id=None),
    "subagent": dict(context="subagent"),
    "group": dict(chat_type="group", chat_id="-100555"),
    "owner_topic": dict(chat_type="forum", chat_id="-100555", thread_id="7"),
    "owner_inbox_chat": dict(chat_id="555", pairs=pair_config(inbox_chats=["555"])),
    "stranger_dm": dict(chat_id=STRANGER, user_id=STRANGER, author=STRANGER),
    "stranger_in_owner_dm": dict(author=STRANGER),
    "bot_author": dict(bot=True),
    "other_platform": dict(platform="discord"),
    "cli_no_identity": dict(platform="cli", chat_type=None, chat_id=None, user_id=None, author=None),
}


@pytest.mark.parametrize("case", sorted(DENIED))
def test_apr06_show_and_resolve_outside_the_owners_dm_are_not_owner(home, case):
    keeper = owner(home)
    for t in PREFS:
        add(keeper, t, category="user_pref")
    keeper._store.bridge_identify(PAIR)
    waiting = queued(keeper)["batches"][0]["items"]
    batch = keeper._store.bridge_show(PAIR, waiting)["batch_id"]
    db = keeper._store.db_path
    keeper.shutdown()
    settings = dict(DENIED[case])
    author, bot = settings.pop("author", OWNER), settings.pop("bot", False)
    p = provider(home, **{"pairs": pair_config(), **settings})
    if author is not None:
        turn(p, author, bot=bot)
    outputs = [p.handle_tool_call("fact_bridge", {"action": "show"}),
               p.handle_tool_call("fact_bridge", {"action": "resolve", "batch_id": batch, "answer": "all"})]
    for out in outputs:
        assert json.loads(out)["error"].startswith("not_owner:"), out
    assert_no_text(*outputs)
    assert rows(db, "SELECT state FROM bridge_batches") == [("open",)]
    assert rows(db, "SELECT COUNT(*) FROM bridge_approvals") == [(0,)]
    p.shutdown()
    control = owner(home)  # the same call in the owner's DM goes through
    assert call(control, action="resolve", batch_id=batch, answer="all")["approved"] == [1, 2, 3]
    control.shutdown()


# -- T-APR-09: a fact forgotten while its batch waits ------------------------------------------------------------------

def test_apr09_a_fact_forgotten_while_queued_is_dropped_when_shown_and_the_queue_holds_no_text(home):
    p = owner(home)
    first, gone, last = (add(p, t, category="user_pref") for t in PREFS)
    p._store.bridge_identify(PAIR)
    queue = queued(p)  # the dream's queue
    assert_no_text(queue)
    items = queue["batches"][0]["items"]
    assert p._store.forget_fact(gone)["forgotten"]
    shown = p._store.bridge_show(PAIR, items)
    base = p._store.bridge_store_id()
    assert [(i["n"], i["address"], i["content"]) for i in shown["items"]] == [
        (1, f"{base}:{first}", PREFS[0]), (2, f"{base}:{last}", PREFS[2])]
    assert shown["dropped"] == 1
    stored = json.loads(rows(p._store.db_path, "SELECT items FROM bridge_batches")[0][0])
    assert [i[1] for i in stored] == [f"{base}:{first}", f"{base}:{last}"]
    assert_no_text(rows(p._store.db_path, "SELECT * FROM bridge_batches"))
    p.shutdown()


# -- without a sending pair, nothing of this ----------------------------------------------------------------------------

@pytest.mark.parametrize("pairs", [False, pair_config(send=False)], ids=["no_pair", "receiving_only"])
def test_without_a_sending_pair_there_is_no_tool_and_no_candidate(home, pairs):
    p = provider(home, pairs=pairs)
    turn(p)
    add(p, PREFS[0])
    assert "fact_bridge" not in [s["name"] for s in p.get_tool_schemas()]
    assert "Unknown tool" in json.loads(p.handle_tool_call("fact_bridge", {"action": "show"}))["error"]
    assert rows(p._store.db_path, "SELECT name FROM sqlite_master WHERE name LIKE 'bridge_%'") == []
    p.shutdown()
    sending = owner(home)
    assert "fact_bridge" in [s["name"] for s in sending.get_tool_schemas()]
    sending.shutdown()


def test_send_from_other_than_the_profile_store_refuses_the_pair(home):
    p = provider(home, pairs=pair_config(send_from=["user"]))
    assert p._pairs == [] and any("send_from" in problem for problem in p._bridge_problems)
    p.shutdown()


# -- the dream's question through the launcher ---------------------------------------------------------------------------

def test_the_launcher_gives_the_dream_candidates_without_text(home):
    p = owner(home)
    for t in PREFS:
        add(p, t, category="user_pref")
    p._store.bridge_identify(PAIR)
    base = p._store.bridge_store_id()
    p.shutdown()
    (home / "config.yaml").write_text(
        "plugins:\n  hermes-memory-store:\n    hrr_dim: 64\n    bridge_received:\n      pc:\n"
        f"        owner_platform: telegram\n        owner_user_id: '{OWNER}'\n        send_from: [profile]\n",
        encoding="utf-8")
    env = {**os.environ, "HERMES_AGENT_REPO": os.environ.get("HERMES_AGENT_REPO", "")}
    run = subprocess.run([sys.executable, "-m", "bridge_endpoint", "candidates", "--hermes-home", str(home)], cwd=REPO,
                         env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    assert (run.returncode, run.stderr) == (0, b""), run.stderr[-400:]
    answer = json.loads(run.stdout.decode("utf-8"))
    (found,) = answer["pairs"]
    assert (found["pair"], found["base_id"], found["pending"]) == (PAIR, base, 3)
    assert [len(b["items"]) for b in found["batches"]] == [3]
    assert_no_text(run.stdout.decode("utf-8"))

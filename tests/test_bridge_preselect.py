"""The agent picks what is worth sending before the owner is asked (docs/bridge.md 5.1, revision 4; 10.12.2026).

The requirement, in the owner's words: when I say «мост», my agent looks through every fact waiting to go to my PC
itself, keeps back the technical and unimportant ones on its own, and shows me only what is worth sending — once, with
one question for all of it, not seven batches in a row. It may keep a fact back without me, never send one without me:
my answer still comes in a later message than the one that showed the facts. What it kept back I can take back.
Outside my DM nobody can do any of this."""
from __future__ import annotations

import pytest

from hermes_plugin_holographic import bridge
from test_bridge_f5 import OWNER, PAIR, PREFS, QUILLON, add, assert_no_text, call, owner, pair_config, provider, \
    queued, rows, turn

# technical facts of the agent's own work, which the owner does not want shown
TECH = ["Cron job 7c3d checks the embeddings endpoint at minute 17", "The reranker listens on 127.0.0.1:8095",
        "Gateway restarts need loginctl enable-linger"]


@pytest.fixture
def home(_isolated_hermes_home):
    return _isolated_hermes_home


def test_one_show_offers_every_waiting_fact_at_once_each_with_its_topic(home):
    p = owner(home)
    for t in QUILLON:
        add(p, t, names=["Quillon"])
    for t in PREFS:
        add(p, t, category="user_pref")
    shown = call(p, action="show")
    assert len(shown["facts"]) == 15 and shown["waiting_after"] == 0, "every waiting fact, in one batch"
    assert [f["n"] for f in shown["facts"]] == list(range(1, 16))
    assert {f["text"] for f in shown["facts"]} == set(QUILLON) | set(PREFS)
    topics = {f["text"]: f["topic"] for f in shown["facts"]}
    assert topics[QUILLON[0]] == {"kind": "entity", "name": "Quillon"}
    assert topics[PREFS[0]] == {"kind": "category", "name": "user_pref"}
    p.shutdown()


def test_a_long_queue_is_offered_fifty_at_a_time(home):
    p = owner(home)
    for n in range(60):
        add(p, f"Ledger entry {n} of the cedar vault", category="project")
    shown = call(p, action="show")
    assert (len(shown["facts"]), shown["waiting_after"]) == (bridge.REVIEW_SIZE, 10) == (50, 10)
    p.shutdown()


def test_the_agent_keeps_technical_facts_back_itself_and_the_owner_answers_once_for_the_rest(home):
    p = owner(home)
    tech = [add(p, t, category="general") for t in TECH]
    prefs = [add(p, t, category="user_pref") for t in PREFS]
    shown = call(p, action="show")
    number = {f["text"]: f["n"] for f in shown["facts"]}
    kept_back = sorted(number[t] for t in TECH)
    # the same turn that showed them: keeping back needs no owner's message, it sends nothing
    done = call(p, action="exclude", batch_id=shown["batch_id"], numbers=kept_back)
    assert done["excluded"] == kept_back and done["left"] == sorted(number[t] for t in PREFS)
    assert_no_text(done)
    assert rows(p._store.db_path, "SELECT fact_id, decision, decided_by FROM bridge_approvals ORDER BY fact_id") == [
        (f, "exclude", "agent") for f in tech]
    # sending still needs the owner's own reply in a later message (T-APR-11)
    assert call(p, action="resolve", batch_id=shown["batch_id"], answer="all")["error"].startswith("not_owner:")
    turn(p)
    answered = call(p, action="resolve", batch_id=shown["batch_id"], answer="all")
    assert answered["approved"] == sorted(number[t] for t in PREFS) and answered["excluded"] == []
    assert answered["already_decided"] == kept_back
    db = p._store.db_path
    sent = bridge.export(db, {"pair": PAIR, "store": p._store.bridge_store_id(), "linked": [], "candidates": True})
    assert sorted(f["fact_id"] for f in sent["facts"]) == prefs, "what the agent kept back never leaves"
    assert queued(p)["pending"] == 0, "and nothing is asked about again"
    p.shutdown()


def test_the_owner_takes_back_what_the_agent_kept_back(home):
    p = owner(home)
    tech = [add(p, t) for t in TECH]
    shown = call(p, action="show")
    call(p, action="exclude", batch_id=shown["batch_id"], numbers=[1, 2, 3])
    assert queued(p)["pending"] == 0
    turn(p)
    assert call(p, action="undo", batch_id=shown["batch_id"])["excluded_lifted"] == 3
    assert queued(p)["pending"] == len(tech), "its facts wait again"
    p.shutdown()


def test_exclude_refuses_numbers_the_batch_does_not_have_and_a_batch_that_is_not_open(home):
    p = owner(home)
    for t in PREFS:
        add(p, t, category="user_pref")
    shown = call(p, action="show")
    assert call(p, action="exclude", batch_id=shown["batch_id"], numbers=[4])["error"].startswith("bad_request:")
    assert call(p, action="exclude", batch_id=shown["batch_id"], numbers=[])["error"].startswith("bad_request:")
    assert rows(p._store.db_path, "SELECT COUNT(*) FROM bridge_approvals") == [(0,)]
    turn(p)
    call(p, action="resolve", batch_id=shown["batch_id"], answer="none")
    assert call(p, action="exclude", batch_id=shown["batch_id"], numbers=[1])["error"].startswith("resolved:")
    p.shutdown()


@pytest.mark.parametrize("where", ["group", "stranger"])
def test_exclude_outside_the_owners_dm_is_not_owner(home, where):
    keeper = owner(home)
    for t in PREFS:
        add(keeper, t, category="user_pref")
    batch = call(keeper, action="show")["batch_id"]
    db = keeper._store.db_path
    keeper.shutdown()
    settings = {"group": {"chat_type": "group", "chat_id": "-100"}, "stranger": {"user_id": "222", "chat_id": "222"}}
    p = provider(home, pairs=pair_config(), **settings[where])
    turn(p, "222" if where == "stranger" else OWNER)
    out = call(p, action="exclude", batch_id=batch, numbers=[1])
    assert out["error"].startswith("not_owner:")
    assert rows(db, "SELECT COUNT(*) FROM bridge_approvals") == [(0,)]
    p.shutdown()


def test_never_such_in_a_mixed_batch_names_the_topic(home):
    p = owner(home)
    for t in QUILLON[:4]:  # the larger topic: a batch of one topic would hold these, without the user_pref facts
        add(p, t, names=["Quillon"])
    for t in PREFS:
        add(p, t, category="user_pref")
    shown = call(p, action="show")
    turn(p)
    done = call(p, action="resolve", batch_id=shown["batch_id"], answer="never", never="category", name="user_pref")
    assert done["rule"] == {"kind": "exclude_category", "value": "user_pref"}
    assert len(queued(p)["batches"]) == 1 and queued(p)["pending"] == 4, "only the Quillon facts wait"
    turn(p)
    shown = call(p, action="show")
    turn(p)
    assert call(p, action="resolve", batch_id=shown["batch_id"], answer="never", never="entity",
                name="Mirela")["error"].startswith("bad_request:"), "a name no fact of the batch has"
    p.shutdown()


def test_an_answer_that_approves_says_the_pc_takes_the_facts_at_its_next_sync(home):
    """The owner's words (11.12.2026): the agent said «отправила факты на твой ПК» right after the answer, while nothing had
    left yet — the PC takes approved facts at its next sync. The answer tells the agent so; an answer that approves
    nothing does not."""
    p = owner(home)
    for t in PREFS:
        add(p, t, category="user_pref")
    shown = call(p, action="show")
    turn(p)
    done = call(p, action="resolve", batch_id=shown["batch_id"], answer="all_but", **{"except": [1]})
    assert done["approved"] == [2, 3]
    assert "next sync" in done["delivery"] and "not that" in done["delivery"]
    for t in QUILLON[:2]:
        add(p, t, names=["Quillon"])
    turn(p)
    shown = call(p, action="show")
    turn(p)
    assert "delivery" not in call(p, action="resolve", batch_id=shown["batch_id"], answer="none")
    p.shutdown()


def test_the_agent_cannot_keep_back_a_fact_the_pair_already_sent(home):
    """Fable review 12.12.2026 (T-APR-12d): an exclusion is of the whole fact; on a fact already sent it would freeze the
    PC's copy at its old revision without the owner's word. Such an item stays the owner's."""
    p = owner(home)
    fact = add(p, PREFS[0], category="user_pref")
    first = call(p, action="show")
    turn(p)
    assert call(p, action="resolve", batch_id=first["batch_id"], answer="all")["approved"] == [1]
    p._store.change_fact(fact, "Mirela takes the morning train to Ostrava")  # the owner edits the sent fact
    again = call(p, action="show")
    kept = call(p, action="exclude", batch_id=again["batch_id"], numbers=[1])
    assert (kept["already_sent"], kept["excluded"], kept["left"]) == ([1], [], [1])
    assert rows(p._store.db_path, "SELECT decision FROM bridge_approvals WHERE decision = 'exclude'") == []
    p.shutdown()


def test_undo_with_numbers_takes_back_only_those(home):
    p = owner(home)
    for t in TECH:
        add(p, t)
    shown = call(p, action="show")
    call(p, action="exclude", batch_id=shown["batch_id"], numbers=[1, 2, 3])
    turn(p)
    assert "error" in call(p, action="undo", batch_id=shown["batch_id"], numbers=[7])
    assert call(p, action="undo", batch_id=shown["batch_id"], numbers=[2])["excluded_lifted"] == 1
    done = call(p, action="resolve", batch_id=shown["batch_id"], answer="all")
    assert (done["approved"], done["already_decided"]) == ([2], [1, 3]), "the others stay kept back"
    p.shutdown()

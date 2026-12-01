"""Code review of 0.33.2 (2026-11-29): the findings that held up when checked against the code.

Requirements, one per block below:
- a scheduled job (cron, writes on) does not bring back a forgotten text written with a relative day word by change,
  correct or update: absolute_dates turns "tomorrow" into "tomorrow (date)" before the check, and the forgotten text
  is the one as written (add already checked both forms);
- tags that are not a string are refused with an answer that names tags, not "failed (AttributeError)", and nothing
  is written; update with "trust_delta": null is an update without a trust change, not "failed (TypeError)";
- an empty category is no category on a write: add stores "general" (so list and search by "general" find the
  fact), and an update with category "" leaves the fact's category as it was, in the fact and in its history alike;
  list by "" still finds the "" an older release stored; "_as_written" is the plugin's own, a caller's is ignored;
- revert: the confirmations the undone text earned do not stay on the text that comes back (undoing a resume drops
  them even when the resumed text was the same); undoing a resume leaves no "replaced by" on the ended version
  pointing at the undone one; undoing an end brings back the names declared on the fact, not only those its text
  gives, and never the names of an earlier end an older release undid;
- correct and revert do not make a fact say the last text of a copy merged into another fact (change and update
  already refused it: that other fact says it);
- recall_history: a text changed recently is still marked, with the day of the change, after its start date alone
  is corrected; a damaged history link does not hang it;
- search explain counts the words a fact holds in its keywords, not only in its text, and not the mark they are
  stored under;
- "the  day after tomorrow" with two spaces is two days ahead, not "tomorrow"; a phrase does not run across a
  paragraph break.
After 0.33.3 (Anton's check of the release): undoing an end does not bring back a merged copy's text either; a
null min_trust or limit is the default, not "failed (TypeError)"; tags that start a line with the "keywords: " mark
are refused (they read back as keywords, and a change dropped them).
Tests marked by the Codex review of PR #162 came after the first round. Names and facts are made up.
"""
from __future__ import annotations

import json
import threading
from datetime import date, timedelta

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.dates import absolutize


def _provider(db, **init):
    p = HolographicMemoryProvider(config={"db_path": str(db), "hrr_dim": 64})
    p.initialize(session_id=init.pop("session_id", "s1"), **init)
    return p


@pytest.fixture
def p(tmp_path):
    provider = _provider(tmp_path / "m.db")
    yield provider
    provider.shutdown()


def store(provider, **args):
    return json.loads(provider.handle_tool_call("fact_store", args))


def feedback(provider, **args):
    return json.loads(provider.handle_tool_call("fact_feedback", args))


def _row(provider, sql, params=()):
    rows = provider._store.read(sql, params)
    return rows[0] if rows else None


# -- cron and absolute_dates ---------------------------------------------------------------------------------------

FORGOTTEN = "Zoe Quinn returns the drill tomorrow"
OTHER = "Zoe Quinn returns the ladder on Friday"


@pytest.fixture
def cron(tmp_path):
    db = tmp_path / "memory_store.db"
    main = _provider(db)
    gone = store(main, action="add", content=FORGOTTEN, origin="said", dates="keep")["fact_id"]
    store(main, action="forget", fact_id=gone)
    other = store(main, action="add", content=OTHER, origin="said")["fact_id"]
    main.shutdown()
    job = _provider(db, session_id="cron1", agent_context="cron", platform="cron")
    yield job, other
    job.shutdown()


@pytest.mark.parametrize("action", ["change", "correct", "update"])
def test_a_cron_write_of_a_forgotten_text_with_a_day_word_is_not_stored(cron, action):
    job, other = cron
    result = store(job, action=action, fact_id=other, content=FORGOTTEN)
    assert result.get("status") == "forgotten" and result.get("stored") is False, result
    assert _row(job, "SELECT content FROM facts WHERE fact_id = ?", (other,))["content"] == OTHER
    assert not [r for r in job._store.read("SELECT content FROM facts") if "drill" in r["content"]]


# -- argument types ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("action", ["add", "change", "update"])
def test_tags_that_are_no_string_are_refused_by_name(p, action):
    fid = store(p, action="add", content="The observatory opens at nine", origin="said")["fact_id"]
    args = {"content": "The observatory opens at ten", "tags": ["astronomy", "hours"]}
    if action != "add":
        args["fact_id"] = fid
    answer = store(p, action=action, **args)
    assert "error" in answer and "tags" in answer["error"], answer
    assert [r["content"] for r in p._store.read("SELECT content FROM facts")] == ["The observatory opens at nine"]


def test_update_with_a_null_trust_delta_updates_the_text(p):
    fid = store(p, action="add", content="The observatory opens at nine", origin="said")["fact_id"]
    answer = store(p, action="update", fact_id=fid, content="The observatory opens at ten", trust_delta=None)
    assert "error" not in answer, answer
    assert _row(p, "SELECT content FROM facts WHERE fact_id = ?", (fid,))["content"] == "The observatory opens at ten"


def test_update_with_a_null_trust_delta_leaves_the_trust(p):
    fid = store(p, action="add", content="The observatory opens at nine", origin="said")["fact_id"]
    store(p, action="update", fact_id=fid, trust_delta=0.2)
    before = _row(p, "SELECT trust_score FROM facts WHERE fact_id = ?", (fid,))["trust_score"]
    assert "error" not in store(p, action="update", fact_id=fid, tags="hours", trust_delta=None)
    assert _row(p, "SELECT trust_score FROM facts WHERE fact_id = ?", (fid,))["trust_score"] == pytest.approx(before)


def test_list_by_an_empty_category_still_finds_what_an_older_release_stored(p):
    legacy = store(p, action="add", content="The observatory opens at nine", origin="said")["fact_id"]
    store(p, action="add", content="The dome is painted white", origin="said", category="project")
    p._store._conn.execute("UPDATE facts SET category = '' WHERE fact_id = ?", (legacy,))
    assert [f["fact_id"] for f in store(p, action="list", category="")["facts"]] == [legacy]


def test_the_text_as_written_is_the_plugins_own_not_the_callers(cron):
    job, other = cron
    answer = store(job, action="update", fact_id=other, tags="tools", _as_written=["x"])
    assert "error" not in answer, answer
    answer = store(job, action="update", fact_id=other, content="Zoe Quinn returns the ladder on Monday",
                   _as_written=FORGOTTEN)
    assert answer.get("updated") is True, answer


@pytest.mark.parametrize("category", ["", None])
def test_add_without_a_category_is_general_everywhere(p, category):
    fid = store(p, action="add", content="The observatory opens at nine", origin="said", category=category)["fact_id"]
    assert _row(p, "SELECT category FROM facts WHERE fact_id = ?", (fid,))["category"] == "general"
    assert [f["fact_id"] for f in store(p, action="list", category="general")["facts"]] == [fid]


@pytest.mark.parametrize("content", [None, "The observatory opens at ten"])
def test_update_with_an_empty_category_keeps_the_category(p, content):
    fid = store(p, action="add", content="The observatory opens at nine", origin="said", category="project")["fact_id"]
    args = {"tags": "hours"} if content is None else {"content": content}
    assert "error" not in store(p, action="update", fact_id=fid, category="", **args)
    assert _row(p, "SELECT category FROM facts WHERE fact_id = ?", (fid,))["category"] == "project"
    assert _row(p, "SELECT category FROM fact_versions WHERE fact_id = ? AND status = 'current'",
                (fid,))["category"] == "project"


# -- revert --------------------------------------------------------------------------------------------------------

def _confirmations(provider, fid):
    return _row(provider, "SELECT COUNT(*) AS n FROM fact_confirmations WHERE fact_id = ?", (fid,))["n"]


def test_a_revert_drops_the_confirmations_of_the_undone_text(tmp_path):
    db = tmp_path / "m.db"
    a = _provider(db, platform="telegram", user_id="111")
    fid = store(a, action="add", content="The dome is painted white", origin="said")["fact_id"]
    store(a, action="change", fact_id=fid, content="The dome is painted blue", origin="said")
    a.shutdown()
    b = _provider(db, session_id="s2", platform="telegram", user_id="222")
    assert feedback(b, action="confirmed", fact_id=fid)["confirmed"] is True
    assert _confirmations(b, fid) == 1
    assert store(b, action="revert", fact_id=fid)["status"] == "reverted"
    assert _row(b, "SELECT content FROM facts WHERE fact_id = ?", (fid,))["content"] == "The dome is painted white"
    assert _confirmations(b, fid) == 0
    b.shutdown()


def test_a_revert_of_a_date_alone_keeps_the_confirmations(tmp_path):
    db = tmp_path / "m.db"
    a = _provider(db, platform="telegram", user_id="111")
    fid = store(a, action="add", content="The dome is painted white", origin="said")["fact_id"]
    store(a, action="correct", fact_id=fid, valid_from="2026-01-05")
    a.shutdown()
    b = _provider(db, session_id="s2", platform="telegram", user_id="222")
    feedback(b, action="confirmed", fact_id=fid)
    assert store(b, action="revert", fact_id=fid)["status"] == "reverted"
    assert _confirmations(b, fid) == 1
    b.shutdown()


def test_undoing_a_resume_with_the_same_text_drops_its_confirmations(tmp_path):
    db = tmp_path / "m.db"
    a = _provider(db, platform="telegram", user_id="111")
    fid = store(a, action="add", content="The dome is painted white", origin="said")["fact_id"]
    store(a, action="end", fact_id=fid)
    assert store(a, action="change", fact_id=fid, content="The dome is painted white", origin="said")["status"] \
        == "resumed"
    a.shutdown()
    b = _provider(db, session_id="s2", platform="telegram", user_id="222")
    assert feedback(b, action="confirmed", fact_id=fid)["confirmed"] is True
    assert store(b, action="revert", fact_id=fid)["status"] == "reverted"  # the resume
    assert store(b, action="revert", fact_id=fid)["status"] == "reverted"  # the end
    assert _confirmations(b, fid) == 0
    b.shutdown()


def test_undoing_a_resume_leaves_the_ended_version_replaced_by_nothing(p):
    fid = store(p, action="add", content="The dome is painted white", origin="said")["fact_id"]
    store(p, action="end", fact_id=fid)
    store(p, action="change", fact_id=fid, content="The dome is painted blue", origin="said")
    assert store(p, action="revert", fact_id=fid)["status"] == "reverted"
    versions = store(p, action="history", fact_id=fid)["versions"]
    ended = [v for v in versions if v["status"] == "ended"]
    assert len(ended) == 1 and "replaced_by_version" not in ended[0], versions


def test_undoing_an_end_brings_back_the_declared_names(p):
    fid = store(p, action="add", content="My teacher plays jazz on Fridays.", origin="said",
                entities=["Ben Cole"])["fact_id"]
    store(p, action="end", fact_id=fid)
    assert store(p, action="revert", fact_id=fid)["status"] == "reverted"
    assert [r["content"] for r in store(p, action="probe", entity="Ben Cole")["results"]] == \
        ["My teacher plays jazz on Fridays."]


def _declared(provider, fid):
    return sorted(r["name"] for r in provider._store.read(
        "SELECT e.name FROM fact_entities fe JOIN entities e ON e.entity_id = fe.entity_id WHERE fe.fact_id = ?",
        (fid,)))


def test_an_end_an_older_release_undid_brings_back_no_stale_names(p, monkeypatch):
    """An older release ignores version_names: it undoes the end without using the record, declares another name and
    ends the fact again without one. Undoing that second end must not bring back the name of the first."""
    from hermes_plugin_holographic.store import MemoryStore

    fid = store(p, action="add", content="My teacher plays jazz on Fridays.", origin="said",
                entities=["Ben Cole"])["fact_id"]
    store(p, action="end", fact_id=fid)
    with monkeypatch.context() as older:
        older.setattr(MemoryStore, "_take_version_names", lambda *a, **k: None)
        older.setattr(MemoryStore, "_record_version_names", lambda *a, **k: None)
        assert store(p, action="revert", fact_id=fid)["status"] == "reverted"
        assert "error" not in store(p, action="update", fact_id=fid, entities=["Omar Reid"])
        assert _declared(p, fid) == ["Omar Reid"]
        store(p, action="end", fact_id=fid)
    assert store(p, action="revert", fact_id=fid)["status"] == "reverted"
    assert "Ben Cole" not in _declared(p, fid)


def _merged_copy(provider, text):
    keep = store(provider, action="add", content="The dome is painted sky blue", origin="said")["fact_id"]
    copy = store(provider, action="add", content=text, origin="said")["fact_id"]
    assert "error" not in store(provider, action="merge", fact_id=keep, **{"from": [copy]})
    return keep


def test_correct_does_not_take_the_text_of_a_merged_copy(p):
    fid = store(p, action="add", content="The dome is painted white", origin="said")["fact_id"]
    keep = _merged_copy(p, "The dome is painted blue")
    answer = store(p, action="correct", fact_id=fid, content="The dome is painted blue", origin="said")
    assert answer.get("duplicate_of") == keep, answer
    assert _row(p, "SELECT content FROM facts WHERE fact_id = ?", (fid,))["content"] == "The dome is painted white"


def test_revert_does_not_bring_back_the_text_of_a_merged_copy(p):
    """A corrected text never held, so it may be added again; merged into another fact, that fact says it."""
    fid = store(p, action="add", content="The dome is painted blue", origin="said")["fact_id"]
    store(p, action="correct", fact_id=fid, content="The dome is painted white", origin="said")
    _merged_copy(p, "The dome is painted blue")
    assert "error" in store(p, action="revert", fact_id=fid)
    assert _row(p, "SELECT content FROM facts WHERE fact_id = ?", (fid,))["content"] == "The dome is painted white"


# -- recall_history ------------------------------------------------------------------------------------------------

def test_a_changed_text_stays_marked_after_its_start_date_is_corrected(p):
    """The change was recorded yesterday, the date fix today: the mark says the day of the change."""
    fid = store(p, action="add", content="Alice Smith lives in Berlin", origin="said")["fact_id"]
    store(p, action="change", fact_id=fid, content="Alice Smith lives in Hamburg", origin="said")
    yesterday = (date.fromisoformat(p._store.today()) - timedelta(days=1)).isoformat()
    p._store._conn.execute("UPDATE fact_versions SET recorded_on = ? WHERE fact_id = ? AND status = 'current'",
                           (yesterday, fid))
    assert store(p, action="correct", fact_id=fid, valid_from=yesterday)["status"] == "corrected"
    block = p.prefetch("Alice Smith Hamburg", session_id="s1")
    line = [ln for ln in block.splitlines() if ln.startswith(f"- #{fid} ")][0]
    assert line.endswith(f"Alice Smith lives in Hamburg (changed {yesterday})"), block


def test_a_damaged_history_link_does_not_hang_recall(p):
    fid = store(p, action="add", content="Alice Smith lives in Berlin", origin="said")["fact_id"]
    store(p, action="correct", fact_id=fid, valid_from="2026-01-05")
    first = _row(p, "SELECT version_id FROM fact_versions WHERE fact_id = ? AND seq = 1", (fid,))["version_id"]
    p._store._conn.execute("UPDATE fact_versions SET supersedes = ? WHERE version_id = ?", (first, first))
    done = []
    worker = threading.Thread(target=lambda: done.append(p._store.recent_revisions([fid], "2000-01-01")),
                              daemon=True)
    worker.start()
    worker.join(5)
    hung = worker.is_alive()
    if hung:
        p._store._conn.interrupt()
        worker.join(5)
    assert not hung and done == [{}]


# -- explain -------------------------------------------------------------------------------------------------------

def test_explain_counts_a_word_found_in_the_keywords(p):
    store(p, action="add", content="The observatory budget is 600 euros", origin="said", keywords=["telescope"])
    explained = store(p, action="search", query="telescope budget", explain=True)
    assert explained["results"][0]["why"] == {"kind": "words", "words": ["budget", "telescope"]}, explained


def test_explain_does_not_count_the_mark_the_keywords_are_stored_under(p):
    store(p, action="add", content="The observatory budget is 600 euros", origin="said", keywords=["telescope"])
    explained = store(p, action="search", query="keywords budget telescope", explain=True)
    assert explained["results"][0]["why"]["words"] == ["budget", "telescope"], explained


# -- dates ---------------------------------------------------------------------------------------------------------

def test_two_spaces_inside_a_day_phrase_keep_the_phrase():
    text, added = absolutize("The parcel comes the  day after tomorrow", date(2026, 11, 27))
    assert text == "The parcel comes the  day after tomorrow (2026-11-29)", (text, added)


def test_a_day_phrase_does_not_run_across_a_paragraph_break():
    text, _ = absolutize("I will take the day after\n\nTomorrow we return.", date(2026, 11, 27))
    assert text == "I will take the day after\n\nTomorrow (2026-11-28) we return.", text


# -- after 0.33.3 (Anton's check of the release) ---------------------------------------------------------------------

def test_undoing_an_end_does_not_bring_back_the_text_of_a_merged_copy(p):
    """add refuses an ended fact's text, but another fact may change into it and be merged into a third one."""
    fid = store(p, action="add", content="The dome is painted blue", origin="said")["fact_id"]
    store(p, action="end", fact_id=fid)
    other = store(p, action="add", content="The dome is painted green", origin="said")["fact_id"]
    assert store(p, action="change", fact_id=other, content="The dome is painted blue", origin="said")["status"] \
        == "changed"
    keep = store(p, action="add", content="The dome is painted sky blue", origin="said")["fact_id"]
    assert "error" not in store(p, action="merge", fact_id=keep, **{"from": [other]})
    assert "error" in store(p, action="revert", fact_id=fid)
    assert _row(p, "SELECT 1 AS x FROM facts WHERE fact_id = ?", (fid,)) is None


@pytest.mark.parametrize("action,extra", [
    ("search", {"query": "observatory"}), ("list", {}), ("probe", {"entity": "observatory"}),
    ("related", {"entity": "observatory"}),
])
@pytest.mark.parametrize("key", ["min_trust", "limit"])
def test_a_null_number_is_the_default(p, action, extra, key):
    store(p, action="add", content="The observatory opens at nine", origin="said", entities=["observatory"])
    answer = store(p, action=action, **extra, **{key: None})
    assert "error" not in answer, answer


@pytest.mark.parametrize("tags", ["keywords: seo, ads", "seo\nkeywords: ads", " keywords: ads", "\tkeywords: ads"])
def test_tags_that_read_as_the_keywords_mark_are_refused(p, tags):
    answer = store(p, action="add", content="Leo plays chess", origin="said", tags=tags)
    assert "error" in answer and "tags" in answer["error"], answer
    assert p._store.read("SELECT 1 FROM facts") == []


def test_tags_that_only_mention_keywords_are_stored(p):
    fid = store(p, action="add", content="Leo plays chess", origin="said", tags="seo keywords: ads")["fact_id"]
    store(p, action="change", fact_id=fid, content="Leo plays go", origin="said")
    assert _row(p, "SELECT tags FROM facts WHERE fact_id = ?", (fid,))["tags"] == "seo keywords: ads"

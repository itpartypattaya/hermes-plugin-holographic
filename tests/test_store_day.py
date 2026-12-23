"""The store's day is the person's day, also when Hermes has no timezone configured (review of PR #270).

Hermes without a `timezone` lives by the machine's own clock (hermes_time.now), the store took UTC. At 03:00 in Bangkok the
person's 24 December was "in the future": an add, change, end or search as_of with today's date was refused until 07:00.
West of UTC the evening was already tomorrow: a fact stored then did not hold today, and tomorrow's date was accepted.
"""
import json
from datetime import datetime, timedelta, timezone, tzinfo

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider, history, memory_map


def machine_clock(moment: datetime, offset: int):
    """datetime as a machine at UTC+*offset* has it at *moment*: with no zone given, now() and astimezone() use the
    machine's, which knows no day before 1970 (as Windows has it; elsewhere the real clock would not refuse one)."""
    here = timezone(timedelta(hours=offset))

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None):
            at = moment.astimezone(tz or here)  # a Clock again, or its astimezone() would be the real machine's
            return cls(*at.timetuple()[:6], at.microsecond, tzinfo=tz)

        def astimezone(self, tz: tzinfo | None = None):
            if tz is None and self.year < 1970:
                raise OSError(22, "Invalid argument")
            return super().astimezone(tz or here)

    return Clock


@pytest.fixture
def at(tmp_path, monkeypatch):
    import hermes_time

    made = []

    def _at(moment: str, offset: int, configured: tzinfo | None = None):
        monkeypatch.setattr(history, "datetime", machine_clock(datetime.fromisoformat(moment + "+00:00"), offset))
        monkeypatch.setattr(hermes_time, "get_timezone", lambda: configured)
        if made:
            return made[0]
        p = HolographicMemoryProvider({"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64})
        p.initialize(session_id="s", platform="cli")
        made.append(p)
        return p

    yield _at
    for p in made:
        p.shutdown()


def call(p, action, **args):
    return json.loads(p.handle_tool_call("fact_store", {"action": action, **args}))


def held(p, day):
    found = call(p, "search", query="Dan Acme", as_of=day)
    return [r["content"] for r in found["results"]], [r["content"] for r in found["undetermined"]]


FACT = "Dan works at Acme"


def test_early_morning_east_of_utc_today_is_today(at):
    p = at("2026-12-23T20:00:00", 7)  # 03:00 on the 24th in Bangkok
    fact = call(p, "add", content=FACT, origin="said", valid_from="2026-12-24")
    assert fact.get("status") == "added", fact
    assert held(p, "2026-12-24") == ([FACT], [])
    assert "future" in call(p, "add", content="Eve works at Initech", valid_from="2026-12-25")["error"]


def test_evening_west_of_utc_is_not_tomorrow(at):
    p = at("2026-12-24T01:00:00", -5)  # 20:00 on the 23rd in New York
    call(p, "add", content=FACT, origin="said")
    assert held(p, "2026-12-23") == ([FACT], [])  # known from the day it was recorded, which is today
    assert "future" in call(p, "add", content="Eve works at Initech", valid_from="2026-12-24")["error"]


def test_a_configured_timezone_wins_over_the_machines(at):
    p = at("2026-12-23T20:00:00", -5, configured=timezone(timedelta(hours=7)))
    assert call(p, "add", content=FACT, origin="said", valid_from="2026-12-24").get("status") == "added"
    assert held(p, "2026-12-24") == ([FACT], [])


def versions(p, fact):
    return [(v["valid_from"], v["valid_to"], bool(v["valid_to_exact"]), v["status"]) for v in p._store.read(
        "SELECT * FROM fact_versions WHERE fact_id = ? ORDER BY seq", (fact,))]


@pytest.fixture
def tomorrows(at):
    """A fact that began "tomorrow" for this machine: 20:00 on the 23rd in New York, written by 0.59.2 (which lived by
    UTC there) or by a machine further east that shares the store."""
    p = at("2026-12-24T01:00:00", -5, configured=timezone.utc)
    fact = call(p, "add", content=FACT, origin="said", valid_from="2026-12-24")["fact_id"]
    p._store.tz = None
    assert p._store.today() == "2026-12-23"
    return p, fact


def test_an_undated_end_is_not_before_the_start(tomorrows):
    p, fact = tomorrows
    assert call(p, "end", fact_id=fact)["valid_to"] == "2026-12-24"
    assert versions(p, fact) == [("2026-12-24", "2026-12-24", False, "ended")]


def test_an_undated_change_is_not_before_the_start(tomorrows):
    p, fact = tomorrows
    assert call(p, "change", fact_id=fact, content="Dan works at Globex")["previous_until"] == "before 2026-12-24"
    assert versions(p, fact)[0] == ("2026-12-24", "2026-12-24", False, "changed")


def test_a_change_into_a_fact_already_there_is_not_before_the_start(tomorrows):
    p, fact = tomorrows
    call(p, "add", content="Dan works at Globex", origin="said")
    assert call(p, "change", fact_id=fact, content="Dan works at Globex")["ended"] == fact
    assert versions(p, fact) == [("2026-12-24", "2026-12-24", False, "ended")]


def test_an_undated_end_is_not_before_the_day_it_was_recorded(at):
    """No start given: it is known from the day it was recorded, the 24th by UTC. Its end is not before that day."""
    p = at("2026-12-24T01:00:00", -5, configured=timezone.utc)
    fact = call(p, "add", content=FACT, origin="said")["fact_id"]
    p._store.tz = None
    assert call(p, "end", fact_id=fact).get("status") == "ended"
    assert versions(p, fact) == [(None, "2026-12-24", False, "ended")]


def test_the_map_has_the_days_of_the_store(at, monkeypatch):
    """03:00 on the 24th in Bangkok: a fact stored now is in the map's week and has one day everywhere in it."""
    p = at("2026-12-23T20:00:00", 7)
    fact = call(p, "add", content=FACT, origin="said")["fact_id"]
    call(p, "end", fact_id=fact)
    monkeypatch.setattr(memory_map, "datetime", history.datetime)
    made = memory_map.export_map(p._store.db_path)
    assert made["SNAP"]["made"].startswith("2026-12-24T03:00:00") and made["SNAP"]["tz"] == "+07:00"
    assert {(f["k"], f["d"]) for f in made["FEED"]} == {("new", "2026-12-24"), ("end", "2026-12-24")}


def test_the_export_dates_a_merge_by_the_stores_day(at, monkeypatch):
    p = at("2026-12-23T20:00:00", 7)
    keep = call(p, "add", content="Dan works at Acme in Oslo", origin="said")["fact_id"]
    copy = call(p, "add", content="Dan works at Acme", origin="said")["fact_id"]
    monkeypatch.setattr(p._store, "_now", lambda: "2026-12-23 20:00:00")
    assert call(p, "merge", **{"fact_id": keep, "from": [copy]})["merged"] == [copy]
    assert f"#{copy} → #{keep} (2026-12-24)" in call(p, "export")["markdown"]


@pytest.mark.parametrize("moment", ["1960-05-05 00:00:00", "9999-12-31 23:00:00"])
def test_a_moment_the_machine_cannot_place_keeps_its_utc_day(at, moment):
    """A row another program wrote with a date no local clock holds: Windows has none before 1970, no calendar one after
    9999. The fact gets its first version instead of failing every read and write of the store."""
    p = at("2026-12-24T05:00:00", 7)
    with p._store._tx():
        p._store._write("INSERT INTO facts (content, category, tags, trust_score, created_at, updated_at) "
                        "VALUES (?, 'general', '', 0.5, ?, ?)", (FACT, moment, moment))
    fact = call(p, "search", query="Dan Acme")["results"][0]["fact_id"]
    assert call(p, "change", fact_id=fact, content="Dan works at Globex").get("status") == "changed"
    assert p._store.read("SELECT recorded_on FROM fact_versions WHERE seq = 1")[0][0] == moment[:10]

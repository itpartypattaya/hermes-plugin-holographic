"""The store's day is the person's day, also when Hermes has no timezone configured (review of PR #270).

Hermes without a `timezone` lives by the machine's own clock (hermes_time.now), the store took UTC. At 03:00 in Bangkok the
person's 24 December was "in the future": an add, change, end or search as_of with today's date was refused until 07:00.
West of UTC the evening was already tomorrow: a fact stored then did not hold today, and tomorrow's date was accepted.
"""
import json
from datetime import datetime, timedelta, timezone, tzinfo

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider, history


def machine_clock(moment: datetime, offset: int):
    """datetime as a machine at UTC+*offset* has it at *moment*: with no zone given, now() and astimezone() use the machine's."""
    here = timezone(timedelta(hours=offset))

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None):
            return moment.astimezone(tz) if tz else moment.astimezone(here).replace(tzinfo=None)

        def astimezone(self, tz: tzinfo | None = None):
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


def test_a_fact_recorded_by_the_utc_day_ends_after_the_update(at):
    """A row an older release wrote at 20:00 in New York is recorded on the next day (UTC). After the update the store's
    day is one less than that: the fact can still be changed and ended, and its history reads."""
    p = at("2026-12-24T01:00:00", -5, configured=timezone.utc)  # as the older release dated it
    fact = call(p, "add", content=FACT, origin="said")["fact_id"]
    p._store.tz = None
    assert call(p, "change", fact_id=fact, content="Dan works at Globex").get("status") == "changed"
    assert call(p, "end", fact_id=fact).get("status") == "ended"
    assert [v["status"] for v in call(p, "history", fact_id=fact)["versions"]] == ["changed", "ended"]


@pytest.mark.parametrize("moment", ["1960-05-05 00:00:00", "9999-12-31 23:00:00"])
def test_a_moment_the_machine_cannot_place_keeps_its_utc_day(at, monkeypatch, moment):
    """A row another program wrote with a date no local clock holds: Windows has none before 1970, no calendar one after
    9999. The fact gets its first version instead of failing every read and write of the store."""
    p = at("2026-12-24T05:00:00", 7)
    if moment < "1970":  # the machine's real clock: that is what refuses it on Windows
        monkeypatch.setattr(history, "datetime", datetime)
    with p._store._tx():
        p._store._write("INSERT INTO facts (content, category, tags, trust_score, created_at, updated_at) "
                        "VALUES (?, 'general', '', 0.5, ?, ?)", (FACT, moment, moment))
    fact = call(p, "search", query="Dan Acme")["results"][0]["fact_id"]
    assert call(p, "change", fact_id=fact, content="Dan works at Globex").get("status") == "changed"
    assert p._store.read("SELECT recorded_on FROM fact_versions WHERE seq = 1")[0][0] == moment[:10]

"""Review 2026-12-22, finding 36: "where did Neri live in 2024?" has one answer, whatever the question names.

Neri lived in Luma from 2020, moved to Vela (nobody knows when), and lives in Orin since 2023. Requirements:
- on a day in 2024 it is Orin for certain; `search` for Luma or Vela does not answer that he lived there, nor that he
  may have, and `list` says the same;
- on a day in 2021 the move to Vela may or may not have happened: neither city is said for certain, by either;
- on the day Luma is known to have begun it is Luma;
- a file an earlier release wrote answers the same: the dates stored are right, only the reading was not."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.store import MemoryStore

CITIES = ("Luma", "Vela", "Orin")


def _call(p, **args):
    return json.loads(p.handle_tool_call("fact_store", args))


@pytest.fixture
def p(tmp_path):
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64})
    provider.initialize(session_id="s1")
    yield provider
    provider.shutdown()
    MemoryStore._shared.clear()


@pytest.fixture
def moved(p):
    fact = _call(p, action="add", content="Neri Odd lives in Luma", valid_from="2020-01-01")["fact_id"]
    assert _call(p, action="change", fact_id=fact, content="Neri Odd lives in Vela")["status"] == "changed"
    assert _call(p, action="change", fact_id=fact, content="Neri Odd lives in Orin",
                 valid_from="2023-01-01")["status"] == "changed"
    return p


def _city(entry) -> str:
    return entry["content"].rsplit(" ", 1)[1]


def _listed(p, day) -> tuple[list, list]:
    out = _call(p, action="list", as_of=day)
    return [_city(e) for e in out["facts"]], [_city(e) for e in out["undetermined"]]


def _searched(p, day, city) -> tuple[list, list]:
    out = _call(p, action="search", query=f"Neri Odd lives in {city}", as_of=day)
    return [_city(e) for e in out["results"]], [_city(e) for e in out["undetermined"]]


@pytest.mark.parametrize("day", ["2023-01-01", "2024-06-01"])
@pytest.mark.parametrize("city", CITIES)
def test_after_the_known_start_only_the_last_city_is_an_answer(moved, day, city):
    assert _listed(moved, day) == (["Orin"], [])
    assert _searched(moved, day, city) == (["Orin"], [])


@pytest.mark.parametrize("city", CITIES)
def test_between_two_known_starts_nothing_is_certain(moved, city):
    certain, maybe = _listed(moved, "2021-06-01")
    assert certain == [] and maybe == ["Luma"]
    certain, maybe = _searched(moved, "2021-06-01", city)
    assert certain == [] and len(maybe) == 1 and maybe[0] in ("Luma", "Vela")
    reason = _call(moved, action="list", as_of="2021-06-01")["undetermined"][0]["reason"]
    assert reason == "held on 2020-01-01; changed at some point before 2023-01-01"


def test_on_the_day_it_is_known_to_have_begun_it_holds(moved):
    assert _listed(moved, "2020-01-01") == (["Luma"], [])
    assert _searched(moved, "2020-01-01", "Luma") == (["Luma"], [])


def test_a_known_end_before_the_next_start_is_still_the_end(p):
    """An ended fact that holds again later: nothing in between."""
    fact = _call(p, action="add", content="Neri Odd rents the boat", valid_from="2020-01-01")["fact_id"]
    _call(p, action="end", fact_id=fact, valid_to="2021-01-01")
    _call(p, action="change", fact_id=fact, content="Neri Odd rents the boat again", valid_from="2023-01-01")
    for day, texts in (("2020-06-01", ["Neri Odd rents the boat"]), ("2022-01-01", []),
                       ("2024-01-01", ["Neri Odd rents the boat again"])):
        assert [e["content"] for e in _call(p, action="list", as_of=day)["facts"]] == texts
        assert [e["content"] for e in _call(p, action="search", query="Neri Odd rents boat", as_of=day)["results"]] == texts


def test_a_change_with_an_unknown_date_and_nothing_known_after_it_reads_as_before(p):
    fact = _call(p, action="add", content="Neri Odd lives in Luma", valid_from="2020-01-01")["fact_id"]
    _call(p, action="change", fact_id=fact, content="Neri Odd lives in Vela")
    assert _listed(p, "2021-06-01") == (["Luma"], [])

"""fusion.py: RRF over the recall arms, and the time window a query names."""

from __future__ import annotations

from datetime import date

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic.fusion import rrf, time_window
from hermes_plugin_holographic.retrieval import FactRetriever
from hermes_plugin_holographic.store import MemoryStore

TODAY = date(2026, 12, 20)


# --- RRF -----------------------------------------------------------------------------------------------------------

def test_rrf_consensus_wins_over_a_single_strong_arm():
    # 1 leads one arm; 2 is second there but first in two others: agreement beats one loud vote
    scores = rrf([[1, 2], [2], [2]])
    assert max(scores, key=scores.get) == 2
    assert scores[2] > scores[1]


def test_rrf_counts_a_repeated_id_once_per_arm():
    assert rrf([[1, 1, 2]]) == rrf([[1, 2]])


def test_rrf_of_no_arm_is_empty():
    assert rrf([]) == {} and rrf([[], []]) == {}


# --- time window ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("query, expected", [
    ("что было в 2024", ("2024-01-01", "2024-12-31")),
    ("in 2023", ("2023-01-01", "2023-12-31")),
    ("в марте 2025", ("2025-03-01", "2025-03-31")),
    ("March 2025", ("2025-03-01", "2025-03-31")),
    ("2025-11-17", ("2025-11-17", "2025-11-17")),
    ("после 2024", ("2024-01-01", None)),
    ("до марта 2024", (None, "2024-03-31")),
    ("прошлой весной", ("2025-03-01", "2025-05-31")),
    ("этой зимой", ("2026-12-01", "2027-02-28")),
    ("last year", ("2025-01-01", "2025-12-31")),
    ("в этом году", ("2026-01-01", "2026-12-31")),
])
def test_time_window_reads_the_period(query, expected):
    assert time_window(query, TODAY) == expected


def test_a_month_without_a_year_is_the_latest_one_that_started():
    assert time_window("в марте", TODAY) == ("2026-03-01", "2026-03-31")
    assert time_window("в декабре", TODAY) == ("2026-12-01", "2026-12-31")


@pytest.mark.parametrize("query", [
    "кот бегемот", "3 яблока", "may be later", "который час", "код ошибки 20 24", "",
])
def test_no_time_is_named(query):
    assert time_window(query, TODAY) is None


# --- the store's version intervals ---------------------------------------------------------------------------------

@pytest.fixture
def store(tmp_path):
    s = MemoryStore(str(tmp_path / "facts.db"), hrr_dim=128)
    yield s
    s.close()


def test_window_reads_the_version_intervals(store):
    fact = store.add_fact_status("Подписка стоит 5 долларов", valid_from="2024-02-01")[0]
    store.change_fact(fact, "Подписка стоит 9 долларов", valid_from="2024-08-02")
    # the current version started in August; the spring window finds the fact through its older version
    assert store.fact_ids_in_window("2024-03-01", "2024-03-31") == [fact]
    # overlap, not containment: the open-ended fact is in every later window too
    assert store.fact_ids_in_window("2025-01-01", "2025-12-31") == [fact]
    assert store.fact_ids_in_window("2024-01-01", None) == [fact]


def test_an_ended_fact_leaves_the_current_window(store):
    old = store.add_fact_status("Старый адрес: Таллин", valid_from="2023-01-01")[0]
    store.end_fact(old, valid_to="2024-01-01")
    # history keeps it (history(), search_as_of); the window arm searches current memory, as recall before a turn does
    assert store.fact_ids_in_window("2023-06-01", "2023-06-30") == []


def test_window_open_sides(store):
    fact = store.add_fact_status("Ключ от старой квартиры", valid_from="2023-05-01")[0]
    assert store.fact_ids_in_window(None, "2023-05-01") == [fact]
    assert store.fact_ids_in_window(None, "2023-04-30") == []


def test_unknown_dates_do_not_claim_a_window(store):
    plain = store.add_fact("Факт без даты")
    dated = store.add_fact_status("Факт с датой", valid_from="2024-01-01")[0]
    assert store.fact_ids_in_window("2024-01-01", "2024-12-31") == [dated]
    assert plain not in store.fact_ids_in_window("2024-01-01", "2024-12-31")


def test_a_fact_that_started_in_the_window_ranks_before_one_still_in_force(store):
    earlier = store.add_fact_status("Держим дом в Таллине", valid_from="2023-01-01")[0]
    that_day = store.add_fact_status("Продали дом в Таллине", valid_from="2026-12-19")[0]
    assert store.fact_ids_in_window("2026-12-19", "2026-12-19") == [that_day, earlier]


def test_window_respects_category(store):
    a = store.add_fact_status("Переезд в Лиссабон", category="project", valid_from="2024-01-01")[0]
    store.add_fact_status("Любимая книга", category="general", valid_from="2024-01-01")[0]
    assert store.fact_ids_in_window("2024-01-01", "2024-12-31", category="project") == [a]


def test_window_without_history_is_empty_not_an_error(tmp_path):
    store = MemoryStore(str(tmp_path / "plain.db"), hrr_dim=128)
    try:
        store.add_fact("Обычный факт")
        store._conn.execute("DROP TABLE fact_versions")  # a file no history writer touched
        store._entry.pop("versions", None)
        assert store.fact_ids_in_window("2024-01-01", "2024-12-31") == []
    finally:
        store.close()


# --- fusion in the retriever ---------------------------------------------------------------------------------------

def test_the_time_arm_reaches_a_fact_the_words_never_matched(store):
    moved = store.add_fact_status("Переехали в Лиссабон", valid_from="2024-05-01")[0]
    store.add_fact_status("Купили велосипед", valid_from="2025-05-01")[0]
    retriever = FactRetriever(store, hrr_dim=128)
    retriever.fusion = "rrf"
    out = retriever.search("что было в 2024 году", limit=5)
    assert [f["fact_id"] for f in out][0] == moved


def test_fusion_keeps_the_arms_order_when_only_one_arm_has_anything(store):
    bike = store.add_fact("Купили велосипед")
    retriever = FactRetriever(store, hrr_dim=128)
    retriever.fusion = "rrf"
    out = retriever.search("велосипед", limit=5)
    assert [f["fact_id"] for f in out] == [bike]

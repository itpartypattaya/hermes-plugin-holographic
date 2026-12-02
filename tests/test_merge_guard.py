"""merge does not drop a detail only a copy says (plan 2026-12-02-merge-guard-keywords-ru, П11).

Requirements, in the user's words:
- `merge` keeps the text of the fact that stays; a copy leaves the present. So when a copy says a number, a date, a
  version, a host, a path or an address the fact that stays does not say, or one of the two says "not" and the other
  does not, the merge would silently drop what is true now. Such a merge is refused whole: nothing is written, and the
  answer names the copy and what it would lose, and what to do instead (correct the fact that stays, or change / end).
- An honest merge is not refused: a retelling in other words, a fact that stays saying more than the copy, a number
  inside a longer one of the fact that stays ("9" in "9:00"), the same digit in another script, hyphenated words and
  abbreviations without digits, the same negation on both sides, a number only in the copy's keywords.
- The earlier refusals keep their order and meaning: a version the caller did not see (`expect`), a scheduled job
  merging what it did not store, the same merge again (nothing to do)."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.history import HistoryMixin

DIM = 256


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(HistoryMixin, "_now", staticmethod(lambda: "2026-12-02 12:00:00"))
    monkeypatch.setattr(HistoryMixin, "_today", lambda self: "2026-12-02")


def _provider(tmp_path, config=None, **init):
    cfg = {"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": DIM, **(config or {})}
    p = HolographicMemoryProvider(config=cfg)
    p.initialize(session_id=init.pop("session_id", "s1"), **init)
    return p


@pytest.fixture
def provider(tmp_path, clock):
    p = _provider(tmp_path)
    yield p
    p.shutdown()


def _call(provider, **args):
    return json.loads(provider.handle_tool_call("fact_store", args))


def _add(provider, content, **args):
    result = _call(provider, action="add", content=content, **args)
    assert result.get("status") == "added", result
    return result["fact_id"]


def _snapshot(store) -> dict:
    """Everything a refused merge must leave as it was."""
    tables = ("facts", "fact_versions", "fact_entities", "entities", "fact_confirmations", "fact_merges", "meta",
              "fact_embeddings", "memory_banks", "entity_aliases", "forgotten")
    return {t: [tuple(r) for r in store.read(f"SELECT * FROM {t}")] for t in tables}


def _merge(provider, keep, *copies, **args):
    return _call(provider, action="merge", fact_id=keep, **{"from": list(copies)}, **args)


def _refused(provider, keep, *copies) -> str:
    before = _snapshot(provider._store)
    result = _merge(provider, keep, *copies)
    assert "error" in result, result
    assert _snapshot(provider._store) == before
    return result["error"]


# -- refused: the copy would take a detail out of the present ---------------------------------------------------------

def test_a_date_only_the_copy_says_stops_the_merge(provider):
    keep = _add(provider, "День рождения Андрея в мае")
    copy = _add(provider, "Андрей родился 9 мая")
    error = _refused(provider, keep, copy)
    assert error.startswith("Not merged") and f"#{copy}" in error and "«9»" in error
    assert "correct" in error and "change" in error


def test_a_host_or_a_version_only_the_copy_says_stops_the_merge(provider):
    keep = _add(provider, "Бэкапы сайта лежат на сервере в подвале")
    copy = _add(provider, "Бэкапы сайта лежат на сервере pve-01")
    assert "«pve-01»" in _refused(provider, keep, copy)
    keep = _add(provider, "Плагин zorblat обновлён на ноутбуке")
    copy = _add(provider, "Плагин zorblat обновлён до 0.33.4")
    assert "«0.33.4»" in _refused(provider, keep, copy)
    keep = _add(provider, "На сервере стоит quxxle 0.33.4")
    copy = _add(provider, "На сервере стоит quxxle 0.33.0")  # another version, not the same one written otherwise
    assert "«0.33.0»" in _refused(provider, keep, copy)


def test_an_address_without_digits_counts_too(provider):
    keep = _add(provider, "У Ани есть рабочая почта")
    copy = _add(provider, "Рабочая почта Ани — anya@mail.example")
    assert "«anya@mail.example»" in _refused(provider, keep, copy)


@pytest.mark.parametrize("keep_text, copy_text", [
    ("Маша любит острое", "Маша не любит острое"),
    ("Маша не любит острое", "Маша любит острое"),
    ("Соня рисует фломастерами", "Соня рисует фломастерами, но не карандашами"),
    ("Кофе Антон пьёт с сахаром", "Кофе Антон пьёт без сахара"),
    ("Маше можно орехи", "Маше нельзя орехи"),
    ("Dan eats meat", "Dan doesn't eat meat"),
    ("我吃辣", "我不吃辣"),
    ("ผมกินเผ็ด", "ผมไม่กินเผ็ด"),
])
def test_a_negation_on_one_side_only_stops_the_merge(provider, keep_text, copy_text):
    keep = _add(provider, keep_text)
    copy = _add(provider, copy_text)
    error = _refused(provider, keep, copy)
    assert f"#{copy}" in error and "negation" in error


def test_one_copy_with_a_detail_stops_the_whole_merge(provider):
    keep = _add(provider, "Лена ходит в бассейн по субботам")
    plain = _add(provider, "По субботам Лена плавает в бассейне")
    detailed = _add(provider, "Лена ходит в бассейн по субботам в 10:30")
    error = _refused(provider, keep, plain, detailed)
    assert f"#{detailed}" in error and f"#{plain}" not in error and "«10:30»" in error


@pytest.mark.parametrize("keep_text, copy_text, lost", [
    ("Доза витамина 5.1 мг", "Доза витамина 1.5 мг", "«1.5»"),  # the same digits in another order (Codex, #169)
    ("Рост Лены 1.5 метра", "Рост Лены 1.05 метра", "«1.05»"),  # a zero inside a number is part of it
    ("На сервере стоит quxxle 0.33.4", "На сервере стоит quxxle 0.4.33", "«0.4.33»"),
    ("Сдача проекта 03.04.2026", "Сдача проекта 04.03.2026", "«04.03.2026»"),  # day and month swapped
])
def test_the_same_digits_in_another_order_are_another_number(provider, keep_text, copy_text, lost):
    keep = _add(provider, keep_text)
    copy = _add(provider, copy_text)
    assert lost in _refused(provider, keep, copy)


def test_an_address_with_a_query_counts_too(provider):  # Codex, #169: "?", "=" and "&" hid the whole URL
    keep = _add(provider, "Отчёт по продажам открывается по ссылке")
    copy = _add(provider, "Отчёт по продажам открывается по ссылке https://example.com/report?period=week&view=full")
    assert "«https://example.com/report?period=week&view=full»" in _refused(provider, keep, copy)


# Found by the review of the same guard in holographic-memory (PR #10, Codex and Fable), all silent in 0.34.0.
@pytest.mark.parametrize("keep_text, copy_text, lost", [
    ("Созвон в 10:30", "Созвон в 10:00", "10:00"),  # ":00" is a time of its own, not a bare 10 inside 10:30
    ("Встреча 02.12.2026 в офисе", "Встреча в офисе в 12", "12"),  # a part of a date is not a number said
    ("Сервер 10.0.0.5", "5 серверов", "5"),  # nor a part of an address
    ("Running version 2.15", "Running version 15", "15"),  # nor the tail of a version
    ("Бэкапы на диске", "Бэкапы на /hdd10, хранить 1 копию", "1"),  # "1" is not hidden by the "1" inside /hdd10
    ("Логи лежат в папке", "Логи лежат в /var/log", "/var/log"),  # a path without digits
    ("Бэкапы лежат на сервере", "Бэкапы лежат на build.example.org", "build.example.org"),  # a host without digits
    ("Проект лежит в документах", r"Проект лежит в C:\Users\passo\Documents\mafia", r"c:\users\passo\documents\mafia"),
    ("Конфиг лежит в документах", r"Конфиг лежит в Documents\Hermes", r"documents\hermes"),  # a Windows path
    ("会議は3時", "会議は４時", "4"),  # full-width digits
    ("ราคา 500 บาท", "ราคา ๖๐๐ บาท", "600"),  # Thai digits
    ("Тест при 5 градусах", "Тест при -5 градусах", "-5"),  # a sign
    ("Тест при 5 градусах", "Тест при −5 градусах", "-5"),  # the minus sign itself
])
def test_details_the_first_guard_let_go(provider, keep_text, copy_text, lost):
    keep = _add(provider, keep_text)
    copy = _add(provider, copy_text)
    assert f"«{lost}»" in _refused(provider, keep, copy)


def test_a_traditional_negation_character_counts(provider):
    keep = _add(provider, "我吃辣")
    copy = _add(provider, "我沒吃辣")
    assert "negation" in _refused(provider, keep, copy)


@pytest.mark.parametrize("keep_text, copy_text, lost", [
    ("The dataset is data/test", "The dataset is data/train", "data/train"),  # Codex, #171: a relative path
    ("Код лежит в src", "Код лежит в src/app", "src/app"),
])
def test_a_relative_path_with_one_slash_counts(provider, keep_text, copy_text, lost):
    keep = _add(provider, keep_text)
    copy = _add(provider, copy_text)
    assert f"«{lost}»" in _refused(provider, keep, copy)


def test_a_unit_with_a_slash_is_read_as_a_path_so_the_merge_is_refused(provider):
    """Known limit, intended direction: "km/h" cannot be told from "data/train", so a copy's own unit with a slash
    is a refusal, never a silent loss of a path; accept_loss merges it."""
    keep = _add(provider, "Limit is 90 km per hour")
    copy = _add(provider, "Limit is 90 km/h")
    assert "«km/h»" in _refused(provider, keep, copy)
    assert _merge(provider, keep, copy, accept_loss=True)["merged"] == [copy]


def test_a_number_written_as_a_word_is_not_read_so_the_merge_is_refused(provider):
    """Known limit, intended direction: "seven" is not read as 7, so "at 7 am" is a detail the keep does not say in
    digits. A refusal, never a silent loss; the refusal names accept_loss for a keep that says it in other words."""
    keep = _add(provider, "The bakery opens at seven")
    copy = _add(provider, "The bakery opens at 7 am")
    assert "«7»" in _refused(provider, keep, copy)


def test_a_huge_number_is_a_detail_not_a_crash():
    """A fact holds at most 1000 characters here, but the check reads any two texts: a run of digits past Python's
    int() limit for text (4300) is a detail like any other, not a ValueError."""
    from hermes_plugin_holographic.text import merge_loss

    huge = "1" * 4301
    assert merge_loss("Номер заказа у поставщика есть", "Номер заказа у поставщика " + huge)["details"] == [huge]


def test_the_store_counts_only_true_as_accept_loss(provider):
    from hermes_plugin_holographic.history import DetailsLost

    keep = _add(provider, "Маша любит острое")
    copy = _add(provider, "Маша не любит острое")
    for loose in ("false", "true", 1):
        with pytest.raises(DetailsLost):
            provider._store.merge_facts(keep, [copy], accept_loss=loose)


def test_the_keyword_join_runs_only_for_a_merge_that_happens(provider):
    from hermes_plugin_holographic.history import ChangedSince, DetailsLost

    store = provider._store
    keep = _add(provider, "День рождения Андрея в мае")
    copy = _add(provider, "Андрей родился 9 мая")
    calls = []

    def tags(keep_tags, copy_tags):
        calls.append(copy_tags)
        return None

    stale = {keep: store._current_version(keep)["version_id"] - 1}
    with pytest.raises(ChangedSince):
        store.merge_facts(keep, [copy], tags=tags, expect=stale)
    with pytest.raises(DetailsLost):
        store.merge_facts(keep, [copy], tags=tags)
    assert calls == []
    store.merge_facts(keep, [copy], tags=tags, accept_loss=True)
    assert len(calls) == 1


# -- merged: no detail leaves the present -----------------------------------------------------------------------------

@pytest.mark.parametrize("keep_text, copy_text", [
    ("Маша ходит на плавание по вторникам", "По вторникам Маша плавает"),  # a retelling
    ("Андрей родился 9 мая", "День рождения Андрея в мае"),  # the fact that stays says more
    ("Созвон с командой каждый день в 9:00", "Созвон с командой каждый день в 9"),  # 9 inside 9:00
    ("Созвон с командой каждый день в 9 утра", "Созвон с командой каждый день в 09:00"),  # the same number written
    ("Рост Лены 1.5 метра", "Рост Лены 1,5 метра"),  # another way: the keep says it already, no correct can help
    ("Аренда кондо 25000 бат в месяц", "Аренда кондо 25 000 бат в месяц"),
    ("На сервере стоит holographic 0.33.4", "На сервере стоит holographic v0.33.4"),
    ("Сдача проекта 02.12.2026", "Сдача проекта 2026-12-02"),
    ("会议在3点", "3点开会"),  # an unsegmented run: the digit, not the whole run, is the detail
    ("Дома есть беспроводной интернет", "Дома wi-fi, т.е. беспроводной интернет"),  # no digits: not a detail
    ("У Лейлы 3 кошки", "У Лейлы ۳ кошки"),  # the same digit in another script
    ("Маша не ест мясо", "Мясо Маша не ест"),  # the same negation on both sides
    ("Созвон в 10:30", "Созвон в 10"),  # the hour is the first number of the time that stays
    ("Running version 2.15", "Running version 2"),
    ("Андрей родился 09.05.1990", "Андрей родился 9 мая"),  # the day is the date's first number
    ("Отпуск 21–23 мая", "Отпуск 21-23 мая"),  # an en dash and a hyphen are the same range
    ("Ok, and/or later", "Later, and/or ok"),  # the keep says it too
    ("Мерж в 9:00", "Мерж в ９:００"),  # the same time in full-width digits
])
def test_an_honest_merge_still_goes_through(provider, keep_text, copy_text):
    keep = _add(provider, keep_text)
    copy = _add(provider, copy_text)
    result = _merge(provider, keep, copy)
    assert result.get("merged") == [copy], result


def test_a_number_only_in_the_copys_keywords_is_not_a_detail(provider):
    keep = _add(provider, "Квартиру в Джомтьене снимаем у Сомчая")
    copy = _add(provider, "Квартиру снимаем у Сомчая в Джомтьене", keywords=["аренда", "2026", "кондо"])
    assert _merge(provider, keep, copy).get("merged") == [copy]


# -- "merge, I know": accept_loss -------------------------------------------------------------------------------------

def test_accept_loss_merges_and_says_what_left_the_present(provider):
    keep = _add(provider, "День рождения Андрея в мае")
    copy = _add(provider, "Андрей родился 9 мая")
    _refused(provider, keep, copy)
    result = _merge(provider, keep, copy, accept_loss=True)
    assert result["merged"] == [copy]
    assert result["dropped"] == [{"fact_id": copy, "details": ["9"], "negation": False}]
    assert "dropped" in result["hint"] and "Tell the person" in result["hint"]
    history = _call(provider, action="history", fact_id=keep)
    assert "Андрей родился 9 мая" in json.dumps(history, ensure_ascii=False)  # the copy's text stays in history


def test_accept_loss_must_be_true_itself(provider):
    keep = _add(provider, "Маша любит острое")
    copy = _add(provider, "Маша не любит острое")
    for loose in ("true", "yes", 1):
        before = _snapshot(provider._store)
        assert "error" in _merge(provider, keep, copy, accept_loss=loose)
        assert _snapshot(provider._store) == before


def test_accept_loss_on_an_honest_merge_drops_nothing(provider):
    keep = _add(provider, "Маша ходит на плавание по вторникам")
    copy = _add(provider, "По вторникам Маша плавает")
    result = _merge(provider, keep, copy, accept_loss=True)
    assert result["merged"] == [copy] and "dropped" not in result


def test_the_refusal_names_the_way_to_merge_anyway(provider):
    keep = _add(provider, "Рабочая почта Ани есть")
    copy = _add(provider, "Рабочая почта Ани — anya@mail.example")
    assert "accept_loss: true" in _refused(provider, keep, copy)


# -- the earlier refusals keep their order ----------------------------------------------------------------------------

def test_a_version_the_caller_did_not_see_is_still_the_answer(provider):
    keep = _add(provider, "День рождения Андрея в мае")
    copy = _add(provider, "Андрей родился 9 мая")
    seen = {str(keep): provider._store._current_version(keep)["version_id"] - 1,
            str(copy): provider._store._current_version(copy)["version_id"]}
    result = _merge(provider, keep, copy, expect=seen)
    assert "error" in result and "«9»" not in result["error"], result


def test_the_same_merge_again_changes_nothing(provider):
    keep = _add(provider, "Маша ходит на плавание по вторникам")
    copy = _add(provider, "По вторникам Маша плавает")
    assert _merge(provider, keep, copy)["merged"] == [copy]
    again = _merge(provider, keep, copy)
    assert again["merged"] == [] and again["already"] == [copy]


def test_a_scheduled_job_is_refused_for_what_it_did_not_store_first(tmp_path, clock):
    main = _provider(tmp_path)
    keep = _add(main, "День рождения Андрея в мае")
    copy = _add(main, "Андрей родился 9 мая")
    main.shutdown()
    cron = _provider(tmp_path, agent_context="cron", platform="cron", session_id="cron1")
    error = _merge(cron, keep, copy)["error"]
    assert "only facts it stored in this session" in error and "«9»" not in error
    cron.shutdown()

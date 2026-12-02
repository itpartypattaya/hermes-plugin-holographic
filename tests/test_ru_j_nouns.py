"""Russian nouns in a vowel + «й» (Андрей, Николай, музей, герой, Китай) and «-ея» (идея, аллея) meet their own
case forms in word search (2026-12-02).

Snowball cuts their forms to different stems: «Андрей» to «андр», «Андрея» to «андре»; «Николай» to «никола»,
«Николая» to «никол»; «музей» / «музея», «хоккей» / «хоккея», «идея» / «идей» the same. The stems share no key, so a
question with «Андрей» did not find «Отпуск Андрея …» by its word at all (only the entity of a name the store knows
brought it), and «Музей?» found nothing about «музея». Requirement: such forms are one word for search, at full
strength; words that only look alike stay apart: a surname in «-ев» is not the first name («Андреев» / «Андрей»), a
patronymic is not the name either. The facts are synthetic."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic import text


def _strength(question_word: str, fact: str) -> float:
    terms = text.query_terms(question_word)
    assert terms, question_word
    return max(t.match(text.analyze(fact)) for t in terms)


@pytest.mark.parametrize("asked, written", [
    ("Андрей", "Отпуск Андрея начинается в июле."),
    ("Андрея", "Андрей едет в отпуск в июле."),
    ("Андреем", "Подарок Андрею купили заранее."),
    ("Сергей", "Мы с Сергеем ездили на рыбалку."),
    ("Алексей", "Машина Алексея стоит во дворе."),
    ("Николая", "Николай работает в порту."),
    ("Матвей", "Тренер Матвея сменился."),
    ("музей", "Билеты до музея купили на субботу."),
    ("хоккей", "Сын увлёкся хоккеем прошлой зимой."),
    ("герой", "Книга про героя войны лежит на полке."),
    ("Китай", "Из Китая пришла посылка."),
    ("урожай", "Урожая яблок хватило на всю зиму."),
    ("случая", "На всякий случай взяли зонт."),
    ("юбилей", "До юбилея бабушки месяц."),
    ("идея", "Идей для подарка пока нет."),
    ("аллея", "Вдоль аллей посадили липы."),
])
def test_case_forms_of_one_noun_meet_in_full(asked, written):
    """Without the fix: 0.0 (no shared key) or 0.6 (only a same-root guess) instead of 1.0."""
    assert _strength(asked, written) == 1.0


@pytest.mark.parametrize("asked, written", [
    ("Андрей", "Андреев прислал отчёт."),
    ("Сергей", "Сергеев прислал отчёт."),
    ("Андрей", "Иван Андреевич прислал отчёт."),
    ("Алексей", "Алексеевы переехали в Москву."),
])
def test_a_surname_or_patronymic_is_not_the_first_name(asked, written):
    """«Андреев» is another person than «Андрей»: no full match (it was none before the fix either)."""
    assert _strength(asked, written) < 1.0


def test_short_nouns_are_left_to_the_form_list():
    """«май» / «мая», «чай» / «чая»: a three-letter beginning «ма», «ча» is a key of too many words («мая» is also
    a verb form); the experiment _RU_FORM_GROUPS handles them, this rule does not."""
    assert _strength("май", "Поездка в начале мая.") == 0.0


@pytest.fixture
def provider(tmp_path):
    pytest.importorskip("numpy")
    from hermes_plugin_holographic import HolographicMemoryProvider
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 512})
    p.initialize(session_id="s")
    for fact in ("Отпуск Андрея начинается в июле.", "Билеты до музея купили на субботу.",
                 "Лена работает в больнице медсестрой.", "Кот Барсик боится пылесоса.",
                 "Дача стоит у озера в сорока километрах от города."):
        p.handle_tool_call("fact_store", {"action": "add", "content": fact})
    yield p
    p.shutdown()


def _recalled(provider, message: str) -> list[str]:
    provider.on_session_switch("s-" + message, reset=True)
    return [line.split("] ", 1)[1] for line in provider.prefetch(message).splitlines() if line.startswith("- #")]


@pytest.mark.parametrize("message, fact", [
    ("Андрей?", "Отпуск Андрея начинается в июле."),
    ("Музей?", "Билеты до музея купили на субботу."),
    ("Когда идём в музей?", "Билеты до музея купили на субботу."),
])
def test_a_message_with_one_form_recalls_a_fact_with_another(provider, message, fact):
    """Before a turn, and in fact_store search: without the fix nothing is recalled for these messages."""
    assert fact in _recalled(provider, message)
    found = json.loads(provider.handle_tool_call("fact_store", {"action": "search", "query": message}))
    assert fact in [r.get("content") for r in found.get("results", [])]

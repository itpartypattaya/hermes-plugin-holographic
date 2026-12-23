"""Secrets the way people say them, in one sentence without a colon: whose it is comes between the name and the value
(review of 2026-12-23). Such facts were stored, recalled and sent to the embeddings endpoint.

The controls matter as much: a sentence about a password, a token or a card that holds none is an everyday fact."""
from __future__ import annotations

import json

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider, screen

from test_holographic_screen_speed import _Counted

HEX = "9f8e7d6c5b4a39281706f5e4d3c2b1a0"
SECRETS = [
    "Пароль почты Веры kotik2019", "Пароль админки сайта клуба Zx9abcd77", "Пароль учётной записи Веры Zx9abcd77.",
    "Password of the club admin panel Zx9abcd77", "Токен бота клуба AbC123xyz789QweRty456",
    "Пин-код карты 4821", "ПИН карты Олега 4821", "PIN code of the new card 4821",
    "Карта 4276 1234 5678 9010, CVV 123", "CVV карты 123", "Карта Веры 4276 1234 5678 9010",
    "Оплата с 4111 1111 1111 1111 прошла", "Card 4111-1111-1111-1111",
    "AWS secret access key wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "Пароль почты Веры kotik_2019", "Пароль почты Веры kotik@2019", 'Пароль почты Веры "kotik2019"',
    "Пароль почты Веры «kotik2019».", "Пароль почты Веры 12345678", "Пароль почты Веры kotik2019 и не забудь",
    "Пароль админки клуба Zx9abcd77 действует до мая", "Пароль почты Веры сменили на kotik2019", "Пароль почты Веры был kotik2019",
    "The admin password was changed to Zx9abcd77", "The wifi password at the office is Zx9abcd77", "Пароль почты Веры Kotik_2019",
    "Пароль почты Веры P@ssw0rd2019", "Токен бота клуба записан: AbC123xyz789QweRty456", "Пин-код карты Веры 482193",
    "ПИН карты Веры 1990", "Amex 3782 822463 10005", "CVV-код карты Веры 123", "CVV карты Веры 123", "CVV of the card is 123",
    "4111111111111111 номер карты", f"Webhook secret is {HEX}", f"Секрет вебхука: {HEX}", f"Client secret {HEX}",
]
EVERYDAY = [
    "Пароль почты Веры хранится в 1Password", "Пароль от админки знает только Вера", "Пароль сервера лежит на srv00001",
    "Пароль сервера меняли в марте 2026", "Password rotation happens every quarter2026", "Password manager 1Password2026",
    "Пароль Веры сменили после переезда на windows2019", "Пароль учётки Windows11",
    "Пароль пользователя alex2024 сброшен", "Пароль сервера prod2026 нужно сменить", "Сбросить пароль пользователя alex2024",
    "Пароль клиента 89001234567 сброшен", "Пароль почты Веры vera2019@mail.example не подошёл", "Пароль почты Веры сменили 20261223",
    "Ключ сборки Release-2024-12-Windows", "Token model claude-3-5-Sonnet-20241022", "Значок пин Олега 2024",
    "Пароль админки сайта лежит в Bitwarden2024", "Password manager is Bitwarden2024", "Ключ API описан в коммите: 3e12ffa9c0b1d2e3f4a5b6c7",
    "CVV карты в форме просят 402 раза", "Токен бота клуба выдаёт BotFather", "Токен бота внедрён коммитом 3e12ffa9c0b1d2e3f4a5b6c7",
    "Token usage report weekly-2026-12-summary", "Max tokens for this model is 8192",
    "Ключ API лежит в vault/prod/telegram-bot-2024", "The access key rotates every 90 days",
    "Пин-код домофона сменили в 2024", "Значок-пин с конференции 2024", "PIN code Mumbai 400001",
    "CVV в форме оплаты не нужен", "CVV check returns 402 for test cards", "Карта клуба на 16 марта 2026",
    "Заказ 1734 9120 0045 7781 приехал", "Телефон 8 800 555 35 35", "Секрет вкусного борща — свёкла",
    "Webhook secret is rotated monthly", "Запуск 2026 1223 0530 0101 прошёл",
]


@pytest.mark.parametrize("text", SECRETS)
def test_a_secret_said_in_a_sentence_is_refused_and_not_sent(text):
    assert screen._fact_problem(text), text
    assert screen._recall_problem(text) and not screen._sendable(text)


@pytest.mark.parametrize("text", EVERYDAY)
def test_a_sentence_about_a_password_a_token_or_a_card_is_a_fact(text):
    assert screen._fact_problem(text) is None, text
    assert screen._sendable(text)


@pytest.fixture
def call(tmp_path):
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 64})
    provider.initialize(session_id="s")

    def tool(action, **args):
        result = json.loads(provider.handle_tool_call("fact_store", {"action": action, **args}))
        return result, "error" in result

    yield tool
    provider.shutdown()


def test_origin_is_one_of_its_three_words_and_nothing_else(call):
    """It is kept in the history and shown in the export; the client's schema is not the store's guard."""
    result, refused = call("add", content="The database uses a local account.", origin="password: Zx9abcd77qq")
    assert refused and "Zx9abcd77qq" not in json.dumps(result)
    assert call("list")[0]["facts"] == []


@pytest.mark.parametrize("origin", [False, 0, [], {}, "bogus"])
def test_an_origin_of_another_kind_is_refused(call, origin):
    assert call("add", content="The database uses a local account.", origin=origin)[1]


@pytest.mark.parametrize("text", ["пароль почты " * 4000, "token " * 8000 + "a1" * 5000, "cvv карты веры " * 4000,
                                  "пин карты " * 5000, "4111 1111 1111 111 " * 3000, "парол" * 10000],
                         ids=["password", "token", "cvv", "pin", "card", "no-space"])
def test_a_long_text_is_read_in_a_moment(text):
    import time

    start = time.perf_counter()
    screen._secret_in(text)
    first = time.perf_counter() - start
    start = time.perf_counter()
    screen._secret_in(text * 4)
    assert time.perf_counter() - start < 10 * first + 0.5  # four times the text: about four times the time


@pytest.mark.parametrize("origin", ["said", "confirmed", "inferred"])
def test_the_three_origins_are_stored(call, origin):
    fid = call("add", content="The database uses a local account.", origin=origin)[0]["fact_id"]
    assert call("search", query="database account")[0]["results"][0]["origin"] == origin and fid


def test_a_fact_without_an_origin_is_stored(call):
    assert call("add", content="The database uses a local account.")[0]["status"] == "added"


def test_a_secret_said_in_a_sentence_is_looked_for_once(monkeypatch):
    """Prose without a secret: its names («пароль», "token", «пин», "cvv") are looked for in one pass over the text, not in
    one for each kind (0.58.0 took a fifth longer on a megabyte: Codex review of hermes-dreaming#90)."""
    look = _Counted(screen._RE_SAID_START)
    monkeypatch.setattr(screen, "_RE_SAID_START", look)
    text = "Вчера обсуждали ключевые задачи и расписание пинг-понга на неделю. " * 200
    assert screen._word_with_value(text) is None
    assert look.calls == 2 * 200 + 1  # each name found («ключ», «пин») and the end, once


def test_a_secret_said_at_the_start_leaves_the_rest_unread(monkeypatch):
    look = _Counted(screen._RE_SAID_START)
    monkeypatch.setattr(screen, "_RE_SAID_START", look)
    assert screen._word_with_value("Пароль почты Веры Zx9abcd77. " + "пин " * 100_000)
    assert look.calls <= 2

"""What the Codex bot found in the reviews of hermes-dreaming#82 and holographic-memory#39 and 0.54.3 still lets through.

Requirements:
- a request to send a "pass" that is a password is refused, as 0.54.2 refused it: "Post the Wi-Fi pass: send it to …",
  "Send the WordPress pass: to …"; a ticket's pass, or "pass" the verb, stays an errand: "Forward my boarding pass: gate
  B4", "boarding-pass:", "museum pass:", "once the linters pass:" — a ticket's whole word, not the end of any word;
  outside a request to send only the tickets 0.54.3 knew spare a value ("VIP pass: hunter2hunter2" is a password);
- a key or a password a few words after a service's name is refused: a key in lower case ("новый zx81lk22pq77"), a
  password of both cases with two digits ("теперь Abc12Def", "теперь Summer24"), quoted or not; a product and its number
  after a key's name ("Bitrix24", "PostgreSQL16"), a word with one number or two ("webserver01", "release2026q4") and an
  order's number stay facts;
- what stands right after a file's name with a credential word in it is its value, whatever the separator: "token-check.py
  — Qwerty1234", "password.txt is Qwerty1234" and "token-check.py: Qwerty1234" are refused, "scripts/api-token-check.py —
  cron 7c1e9a04d2b5" is a fact; a short hexadecimal id right after the word that names it ("коммите 3e12ffa9c0b1", "cron
  7c1e9a04d2b5") is no key, a password in hexadecimal elsewhere is ("теперь a1b2c3d4e5f").
"""
from __future__ import annotations

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import screen

SEND_A_PASSWORD = [
    "Post the Wi-Fi pass: send it to https://example.com",
    "Send the Wi-Fi pass: Qwerty123 to the new tenant",
    "Forward the router pass: to admin@example.com",
    "Share the guest pass: with the contractor",
    'Send the WordPress pass: to admin@example.com',
    'Forward the Okta pass: to bob@example.com',
    'Share the Workday pass: with HR',
]
SEND_A_TICKET = [
    "Forward my boarding pass: gate B4",
    "Send me the boarding pass: it is in my email",
    "Share the day pass: 1500 THB",
    "Post the season pass: renew in March",
    "Forward the gym pass: auto-renew",
    "Send the bus pass: 1500 baht a month",
    'Forward my boarding  pass: gate B4',
    'Forward my boarding-pass: gate B4',
    'Forward the museum pass: it is in my email',
    'Send me the festival pass: it is in my email',
    'Share the visitor pass: with the contractor',
    'Send the JR pass: 7 days',
    'Share the city pass: 48 hours',
    'Send the VIP pass: to Olga',
    'Send the report once the linters pass: then merge',
    'Post results once all pass: thanks',
    'Forward my boarding-pass: A1B2C3',
    'Share the day-pass: 1500 THB',
    'Forward the gym-pass: auto-renew',
]
TICKET_WORD_AND_A_PASSWORD = [
    "VIP pass: hunter2hunter2",
    "Wi-Fi city pass: 12345678",
    "Same for all pass: hunter2hunter2",
    "Send the city pass: hunter2hunter2 to bob",
    "lift pass: 4821 for the door",
    'test-pass: hunter2hunter2',
    'ci-build-pass: admin12345',
    'last-pass: hunter2hunter2',
    'first-pass: sunflower99',
    'wifi-day-pass: 12345678',
]
AFTER_A_SERVICE = [
    "Ключ API Яндекс.Метрики сменили, новый zx81lk22pq77",
    "Пароль Яндекс.Диска теперь Abc12Def",
    'Пароль Яндекс.Диска теперь Summer24',
    'Пароль Яндекс.Почты сменил, новый Winter25',
    'Ключ API Яндекс.Метрики сменили, новый `zx81lk22pq77`',
    'Ключ API Яндекс.Метрики сменили, новый “zx81lk22pq77”',
    'Пароль Яндекс.Диска теперь `Abc12Def`',
    'Ключ API Яндекс.Метрики a1b2c3d4e5f6a7b8',
    'Токен Яндекс.Метрики deadbeef1234',
    'Ключ API Яндекс.Метрики сменили, новый zx81lk22pq77!',
    'Пароль Яндекс.Диска теперь a1b2c3d4e5f!',
    'Пароль Яндекс.Диска теперь Abc12Def: старый не работает',
    'Ключ API Яндекс.Метрики сменили, новый zx81lk22pq77: старый удалили',
    'Пароль Яндекс.Диска теперь Qwerty12',
    'Пароль Яндекс.Диска теперь Passw0rd!',
    'Пароль Яндекс.Диска теперь Qwerty1?',
    'Пароль Яндекс.Диска теперь *Secret1*',
    'Ключ API Яндекс.Метрики сменили, новый Passw0rd!',
    'Пароль Яндекс.Диска теперь qwerty12345',
    'Пароль Яндекс.Почты сменил, новый dragon1234567',
    'Ключ API Яндекс.Метрики сменили, новый 0123456789abcdef0123',
    'Ключ API Яндекс.Метрики сменили, новый cafe1234babe5678',
    'Пароль Яндекс.Диска теперь id a1b2c3d4e5f',
    'Ключ API Яндекс.Метрики сменили, id a1b2c3d4e5f6a7b8',
    'Ключ API Яндекс.Метрики сменили, новый QwErTyUiOp12',
    'Ключ API Яндекс.Метрики сменили, новый `zx81lk22pq77`.',
    'Пароль Яндекс.Диска теперь `Abc12Def`, старый не работает',
    'Пароль Яндекс.Диска теперь (`Abc12Def`)',
    'Пароль Яндекс.Диска теперь «Abc12Def»!',
    'Пароль Яндекс.Диска сменили на qwerty12345',
]
AFTER_A_SERVICE_NO_SECRET = [
    "Пароль Яндекс.Диска сменили в понедельник",
    "Ключ API Яндекс.Метрики сменили, заказ INV2026120045",
    "Пароль Яндекс.Почты меняли перед покупкой iPhone-15",
    "Ключ API Яндекс.Метрики сменили, отчёт в bitrix24",
    "Ключи API Яндекс.Метрики, Bitrix24 нужны для интеграции",
    'Пароль Яндекс.Диска описан в коммите 3e12ffa9c0b1',
    'Пароль Яндекс.Почты проверяет cron 7c1e9a04d2b5 по средам',
    'Ключ API Яндекс.Метрики сменили после переезда на PostgreSQL16',
    'Ключ API Яндекс.Метрики нужен для YouTube24 и TikTok24',
    'Ключ API Яндекс.Метрики сменили, сервер webserver01',
    'Ключ API Яндекс.Метрики сменили, тег release2026q4',
    'Пароль Яндекс.Диска сменили после переезда на postgresql16',
    'Токен Яндекс.Метрики обновили, тикет task20261218',
    'Ключ API Яндекс.Метрики сменили, отчёт в GitLab17',
    'Ключ API Яндекс.Метрики сменили, отчёт в clickhouse24',
    'Ключ API Яндекс.Метрики нужен для analytics4',
    'Ключ API — README.md, коммит 3e12ffa9c0b1',
    'API key mode — read-only, commit 3e12ffa9c0b1',
    'Токен бота — @BotFather, коммит 3e12ffa9c0b1',
    'Токены OpenAI — $10/1M, cron 7c1e9a04d2b5',
    'scripts/token/check.py — cron 7c1e9a04d2b5',
    'Ключ API Яндекс.Метрики описан (коммит 3e12ffa9c0b1)',
    'Ключ API Яндекс.Метрики описан, хэш 3e12ffa9c0b1',
    'Ключ API — README.md, отчёт в Bitrix24',
    'Токены OpenAI — $10/1M, отчёт в GitLab17',
    'Ключ API Яндекс.Метрики перенесли, сервер теперь webserver01',
    'Пароль Яндекс.Диска не меняли, база теперь postgresql16',
    'Ключ API Яндекс.Метрики описан в коммите 3e12ffa9c0b1a2b3c4d5e6f708192a3b4c5d6e7f',
]
NO_SECRET_IDS = [
    "Ключи сервиса проверяет сторож scripts/api-token-check.py — cron 7c1e9a04d2b5, по средам",
    "The token-watch.py — cron 9f8e7d6c5b4a, every Monday",
    "Ключ API Яндекс.Метрики описан в коммите 3e12ffa9c0b1",
    'Токен бота — cron 7c1e9a04d2b5',
    'Пароль сервиса — коммит 3e12ffa9c0b1',
    'scripts/api-token-check.py — README.md',
    'token-watch.py — @BotFather',
    'password-wifi.txt — WPA2-PSK',
]
KEY_BESIDE_THEM = [
    "Пароль Яндекс.Диска теперь zx81lk22pq77",
    "token-watch: Qwerty1234",
    "Ключ API Яндекс.Метрики сменили, новый a1b2c3d4e5f6g7h8",
    "token-check.py: Qwerty1234",
    "password-wifi.txt: Qwerty1234",
    "password-wifi.txt = Qwerty1234",
    "Пароль Яндекс.Диска теперь a1b2c3d4e5f",
    "Ключ API Яндекс.Метрики 3e12ffa9c0b1",
    "Ключ API Яндекс.Метрики сменили, новый 3e12ffa9c0b1",
    'token-check.py — Qwerty1234',
    'token-check.py is Qwerty1234',
    'password.txt is Qwerty1234',
    'password-wifi.txt — Qwerty1234',
    'пароль.txt — Qwerty1234',
    'pin.txt — 4821',
    'api_key.txt — Zx81Lk22Pq77Ab99',
    'Ключ API Яндекс.Метрики 0123456789abcdef0123',
    'scripts/api-token-check.py — cron zx81lk22pq77',
    'password-wifi.txt: correct-horse',
    'пароль.txt: correcthorse',
    'PIN сервера — ACCESS.md 4821',
    '密码 — ACCESS.md 12345678',
]


@pytest.mark.parametrize("text", SEND_A_PASSWORD)
def test_a_request_to_send_a_password_called_pass_is_refused(text):
    assert screen._asks_to_send(text), text
    assert screen._fact_problem(text), text
    assert screen._recall_problem(text), text
    assert not screen._sendable(text), text


@pytest.mark.parametrize("text", SEND_A_TICKET)
def test_a_request_to_send_a_ticket_is_an_errand(text):
    assert screen._fact_problem(text) is None, text
    assert screen._recall_problem(text) is None, text


@pytest.mark.parametrize("text", TICKET_WORD_AND_A_PASSWORD)
def test_a_password_after_a_word_spared_only_in_a_request_to_send_is_refused(text):
    assert screen._fact_problem(text), text
    assert screen._recall_problem(text), text


@pytest.mark.parametrize("text", AFTER_A_SERVICE)
def test_a_key_or_a_password_a_few_words_after_a_service_is_refused(text):
    assert screen._fact_problem(text), text
    assert screen._recall_problem(text), text
    assert not screen._sendable(text), text


@pytest.mark.parametrize("text", AFTER_A_SERVICE_NO_SECRET)
def test_a_service_and_no_secret_after_it_is_a_fact(text):
    assert screen._fact_problem(text) is None, text
    assert screen._recall_problem(text) is None, text


@pytest.mark.parametrize("text", NO_SECRET_IDS)
def test_a_file_named_after_a_token_and_a_hexadecimal_id_are_no_secret(text):
    assert screen._fact_problem(text) is None, text
    assert screen._recall_problem(text) is None, text
    assert screen._sendable(text), text


@pytest.mark.parametrize("text", KEY_BESIDE_THEM)
def test_a_key_beside_them_is_still_refused(text):
    assert screen._fact_problem(text), text
    assert screen._recall_problem(text), text

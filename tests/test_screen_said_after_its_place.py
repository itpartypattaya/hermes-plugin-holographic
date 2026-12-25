"""What a review by Gemini 4 Neon found in the filter of 0.59.6 and 0.59.7 (2026-12-25): a password that a person gives after the place
it is kept in was stored when its name was a German plural or a letter in it had a mark, and an ordinary sentence after the
place, or after a ticket's number, was taken for the password."""
from __future__ import annotations

import time

import pytest

from hermes_plugin_holographic import screen

SECRETS = [
    # German plurals and the genitive
    "Die Kennwörter liegen im Tresor: Zx9abcd77", "Die Benutzerkennwörter liegen im Tresor: kotik2019",
    "Die Gastkennworte liegen im Tresor: Zx9abcd77", "Die Gästepassworte liegen im Tresor: Zx9abcd77",
    "Der Zettel des Passwortes liegt im Tresor: Zx9abcd77",
    # a letter with a mark in the password
    "Das Passwort liegt im Tresor, es ist Büro2026", "Das Passwort liegt im Tresor: Bü9ro!2026",
    "Le mot de passe est dans le coffre, c'est Éléphant2026", "La contraseña está en la caja fuerte, es Niño2026x",
    # "they are", and the Dutch "and is"
    "Die Passwörter liegen im Tresor, sie sind kotik2019", "Die Passwörter liegen bei Vera und lauten kotik2019",
    "Het wachtwoord ligt in de kluis en is kotik2019", "De wachtwoorden liggen in de kluis, ze zijn kotik2019",
    # a name in configuration, as ADMIN_PASSWORD is
    "admin_passwort = MySecretPassword", "admin_passwort: correct-horse", "admin_passwort: P@ssword!", "wifi_wachtwoord = geheim-huis",
    # the number of a request that is the secret, and the sentence says so
    "The PIN was reset by Vera, request ID: 482190, enter that at the prompt", "Пин-код сменили, номер заявки: 482190, им и входить",
    "Пароль сменили, номер заявки: Summer2026, это новый пароль", "Я сменил пин-код — номер заявки: 482190, им и входить",
    "Пин-код сменили, номер заявки: 482190, он же пин-код", "Пароль сменили, номер заявки: 482190, это пароль от вайфая",
    "The password was reset, ticket number: Zx9abcd77 is the new password for the wifi",
    "The PIN was reset by Vera, ticket number: 482190, which is also the PIN",
    "The gate PIN — the order: 482190", "Пин-код — номер заказа: 482190",
    # still refused: a secret after the place, next to an ordinary clause
    "The password is stored with KeePassXC2, it is Zx9abcd77", "The password is stored with KeePassXC2, it is changed to kotik2019",
    "The password is stored with KeePassXC2, it is backed up daily, kotik2019",
    "The password is stored with KeePassXC2 since May 12, 2026: kotik2019", "The password is stored with KeePassXC2 and KittyCat2019",
]
KEPT = [
    "The password was reset by Vera, ticket number: INC0045321. The new password is in Bitwarden.",
    "The PIN was reset by Vera, ticket number: 482190. The new PIN is in the safe.",
    "The password was reset by Vera, ticket number: INC0045321, login is vera.",
    "The password was reset by Vera, ticket number: INC0045321. The password expires in May.",
    "Пароль сменили, номер заявки: 482190, новый пароль Вере отправили", "Пин-код сменили, номер заявки: 482190. Новый пин-код у Веры.",
    "The password is stored with KeePassXC2, rotated on May 12, 2026", "The password is stored with KeePassXC2 since 12 May 2026",
    "The password is stored with KeePassXC2, it is backed up daily", "The password is stored with KeePassXC2, it is shared with Vera",
    "The password is stored with KeePassXC2 and synced to Synology2NAS",
    "Die Passwörter liegen im Tresor, sie sind 12 Zeichen lang", "Die Kennwörter liegen im Tresor, Raum 1204",
    "Die Kennwörter wurden am 15.10.2026 geändert", "wlan_passwort steht in KeePassXC2",
    # a name with a mark is a name, as "Miller2024" is
    "Das Passwort liegt im Ordner Müller2024", "Das Passwort hängt an der Tür von Café2",
]


@pytest.mark.parametrize("text", SECRETS)
def test_the_secret_is_refused(text):
    assert "credential" in (screen._fact_problem(text) or "")
    assert screen._recall_problem(text) and not screen._sendable(text)


@pytest.mark.parametrize("text", KEPT)
def test_the_fact_is_kept(text):
    assert screen._fact_problem(text) is None and screen._recall_problem(text) is None and screen._sendable(text)


@pytest.mark.xfail(strict=True, reason="nothing says that the number is the password: it may as well be a ticket's")
def test_a_number_of_a_request_after_a_word_about_the_password():
    assert screen._recall_problem("Пароль простой, номер заявки: Summer2026")


@pytest.mark.parametrize("text", [
    "Passwort " + "ü" * 20_000, "Passwort " + "ü1-" * 7_000, "The password is stored with KeePassXC2 " + "May 12 " * 4_000,
    "The password is stored with KeePassXC2 " + "synced to " * 3_000, "The PIN was reset, ticket number: 482190" + " the" * 7_000],
    ids=["one run", "digits and marks", "dates", "copied to", "after the number"])  # pytest puts an id in the environment
def test_a_long_text_is_read_in_a_moment(text):
    start = time.perf_counter()
    screen._recall_problem(text)
    assert time.perf_counter() - start < 0.6

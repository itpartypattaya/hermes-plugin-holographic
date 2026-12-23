"""A number in a message says how many or when, not what the message is about (review of 2026-12-23).

Every number was read as an identifier like pve-01: facts without it were left out before they were weighed, and a fact
that held it came whatever it said. "Update Node on the server" brought the rule "never update Node there"; "… to version
20" brought nothing. The rule asked here: a message with a number brings what the same message without it brings."""
from __future__ import annotations

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


PHONE = "Телефон Веры 8-916-123-45-67"
FACTS = ("На сервере app-box нельзя обновлять Node v18", "Оплата аренды квартиры 5 числа каждого месяца",
         "Команда планирует переезд в Коимбру весной 2027 года", "Встречи клуба проходят по четвергам в баре у пляжа",
         "Дима любит зелёный чай без сахара", "Реранкер слушает порт 8095", "Сайт магазина переехал на 10.0.0.7",
         "The staging database is backed up on pve-01", "The garage in Riga has 3 rooms",
         "Lena orders coffee beans from the roastery every Friday")


def _provider(tmp_path, facts):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 64})
    p.initialize(session_id="s")
    for text in facts:
        p._store.add_fact(text)
    return p


@pytest.fixture
def ask(tmp_path):
    p = _provider(tmp_path, FACTS)
    turn = iter(range(1000))

    def ask(message):
        block = p.prefetch(message, session_id=f"s{next(turn)}")
        return {f for f in FACTS if f in block}
    yield ask
    p.shutdown()


@pytest.mark.parametrize("plain, numbered, wanted", [
    ("Обнови Node на сервере", "Обнови Node на сервере до версии 20", FACTS[0]),
    ("Обнови Node на сервере", "Обнови Node на сервере до 20.11 к 25.12.2026", FACTS[0]),
    ("Напомни про оплату аренды квартиры", "Напомни про оплату аренды квартиры за 2027 год", FACTS[1]),
    ("Где проходят встречи клуба?", "Где проходят встречи клуба 25 декабря?", FACTS[3]),
    ("Где проходят встречи клуба?", "Где проходят встречи клуба 25-го в 21:00?", FACTS[3]),
    ("Напиши пост про переезд в Коимбру", "Напиши 3 поста про переезд в Коимбру", FACTS[2]),
    ("Order coffee beans from the roastery", "Order 12 bags of coffee beans from the roastery", FACTS[9]),
    ("Order coffee beans from the roastery", "Order 5kg of coffee beans from the roastery", FACTS[9]),
    ("Order coffee beans from the roastery", "Order 1,500 coffee beans from the roastery", FACTS[9]),
    ("Order coffee beans from the roastery", "Order coffee beans from the roastery with a 50% discount", FACTS[9]),
    ("Обнови Node на сервере", "Обнови Node на сервере, там 16гб", FACTS[0]),
    ("Напомни про оплату аренды квартиры", "Напомни про оплату аренды квартиры, 25000р", FACTS[1]),
    ("Напомни про оплату аренды квартиры", "Напомни про оплату аренды квартиры 25000 руб", FACTS[1]),
    ("Order coffee beans from the roastery", "Order 500ml of cream and coffee beans from the roastery", FACTS[9]),
])
def test_a_number_takes_nothing_away_from_the_recall(ask, plain, numbered, wanted):
    before, after = ask(plain), ask(numbered)
    assert wanted in before and before <= after


@pytest.mark.parametrize("message", ["router", "router 99", "router 3", "router 2027"])
def test_a_one_word_message_is_one_with_a_number_too(tmp_path, message):
    facts = ("The router has 3 antennas", "The router stands in the hall", "The router was bought by Lena")
    p = _provider(tmp_path, facts)
    block = p.prefetch(message, session_id="x")
    p.shutdown()
    assert [f for f in facts if f not in block] == []


@pytest.mark.parametrize("message", ["Напиши 3 коротких поста для канала", "Give me 3 ideas for the newsletter",
                                     "Составь список праздников на 2027 с датами"])
def test_a_shared_small_number_or_year_alone_brings_no_fact(ask, message):
    assert ask(message) == set()


@pytest.mark.parametrize("message, wanted", [("Что слушает порт 8095?", FACTS[5]), ("8095", FACTS[5]),
                                             ("Remind me please which service on the laptop now runs at 8095, I forgot", FACTS[5]),
                                             ("Что переехало на 10.0.0.7?", FACTS[6]), ("Is pve-01 alive?", FACTS[7])])
def test_a_port_an_address_or_a_host_still_finds_its_fact(ask, message, wanted):
    assert ask(message) == {wanted}


def test_a_message_naming_a_host_is_still_about_that_host_only(ask):
    assert ask("Is the staging database backed up on pve-02?") == set()


SIBLINGS = ("Ticket 4521 is about the broken lift", "Ticket 4522 is about the parking gate", "The lift is on the left",
            "Order 48213 is a desk lamp", "Order 48214 is a garden chair", PHONE, "Заказ кофе у обжарщика номер 2024-0045")


@pytest.mark.parametrize("message, wanted, other", [
    ("What is ticket 4521 about?", SIBLINGS[0], SIBLINGS[1]), ("ticket 4522", SIBLINGS[1], SIBLINGS[0]),
    ("What is order 48213?", SIBLINGS[3], SIBLINGS[4]), ("Чей номер 8-916-123-45-67?", PHONE, SIBLINGS[6]),
])
def test_the_number_asked_about_leaves_its_neighbours_out(tmp_path, message, wanted, other):
    """A ticket, an order, a phone: the fact with that number, not the one with another."""
    p = _provider(tmp_path, SIBLINGS)
    block = p.prefetch(message, session_id="x")
    p.shutdown()
    assert wanted in block and other not in block


@pytest.mark.parametrize("message", ["ticket 4999", "What is ticket 4999 about?", "What is order #48999?", "Что с тикетом 4999?"])
def test_a_number_the_store_does_not_hold_brings_no_neighbour(tmp_path, message):
    """Another ticket's details are no answer about a ticket nobody stored (Codex review of #262)."""
    p = _provider(tmp_path, (*SIBLINGS, "Тикет 4521 про сломанный лифт", "Тикет 4522 про ворота парковки"))
    block = p.prefetch(message, session_id="x")
    p.shutdown()
    assert block == ""


def test_an_amount_in_the_message_leaves_a_fact_with_another_amount(tmp_path):
    rent = "Аренда квартиры стоит 4500 в месяц"
    p = _provider(tmp_path, (*FACTS, rent))
    block = p.prefetch("Напомни про аренду квартиры, отложил на неё 5000", session_id="x")
    p.shutdown()
    assert rent in block

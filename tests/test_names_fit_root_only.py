"""A name is mentioned by its own forms, not by a word of the same root (0.35.3).

names_fit asks that a fact offered on meaning alone hold every name the message names; reason asks that a fact hold
every name it is given that is not a known entity. Both counted any match of a name's term, a same-root word at
_DERIV_WEIGHT too (the derivation dictionary links «свет» / «светать», «болт» / «болтать», «слава» / «славный»), so
«Когда приедет Света?» took «Светает рано» as a fact about Sveta. Found in the review of 0.35.2 (PR #177), where the
rebuilt dictionary showed the same for «Чита» / «читает», «Лина» / «линяет». A name now needs its own form (the word,
a shared stem) or a capitalized word that may be a case form of it (text.name_lemmas), as before; a same-root word is
no mention. Known, not changed: a lower-case word with the name's whole stem («болта» / «Болт», «свет» / «Света»)
still counts. The facts are synthetic; none of them is anyone's."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64})
    p.initialize(session_id="s1")
    yield p
    p.shutdown()


def _add(p, text, entities=()) -> int:
    args = {"action": "add", "content": text, **({"entities": list(entities)} if entities else {})}
    result = json.loads(p.handle_tool_call("fact_store", args))
    assert "fact_id" in result, result
    return result["fact_id"]


def _fact(p, text) -> dict:
    return p._retriever._rows([_add(p, text)], None, 0.0)[0]


# -- a name in another case still fits ----------------------------------------------------------------------------------

@pytest.mark.parametrize("query, text", [
    ("Когда приедет Света?", "Свете купили билет на поезд до Казани."),
    ("Что подарить Свете?", "Света любит пионы и шоколад."),
    ("Где сейчас Слава?", "Славу записали в секцию плавания."),
    ("Когда вернётся Слава?", "Со Славой договорились на субботу."),
    ("Где сейчас Болт?", "Болта выгуливают утром и вечером."),
])
def test_a_case_form_of_the_name_fits(provider, query, text):
    assert provider._retriever.names_fit(query, _fact(provider, text))


# -- a word of the same root is no mention --------------------------------------------------------------------------------

@pytest.mark.parametrize("query, text", [
    ("Когда приедет Света?", "Светает летом рано, в пять утра."),
    ("Когда приедет Света?", "Летом рано светает, будильник не нужен."),
    ("Где сейчас Слава?", "Славный был вечер на пляже."),
    ("Где сейчас Болт?", "Сосед болтает по телефону весь вечер."),
])
def test_a_same_root_word_does_not_fit(provider, query, text):
    assert not provider._retriever.names_fit(query, _fact(provider, text))


def test_reason_requires_the_name_not_its_root(provider):
    """reason with a name that is no known entity searches the facts' words for it: a fact with a same-root word
    («светает») is not a fact about Sveta, one with her name in another case («Свете») is."""
    dawn = _add(provider, "Летом рано светает, а Дима встаёт в шесть.")
    ticket = _add(provider, "Свете и Диме купили билеты на поезд.")
    assert [f["fact_id"] for f in provider._retriever.reason(["Света", "Дима"])] == [ticket], dawn

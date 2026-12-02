"""A Ukrainian name whose dative or locative changes its last consonant is still that name (0.35.3).

In Ukrainian г, к, х before the ending «-і» become з, ц, с: «Ольга» -> «Ользі», «Наталка» -> «Наталці», «Лука» -> «Луці»,
«Солоха» -> «Солосі». The two forms share no key (only an unsure same-root key of the Ukrainian text, which a name
never counted for), and text.name_lemmas read «-і» as «-а» / «-я» / no ending only, so a fact offered on meaning alone
that gave flowers «Ользі» was not about «Ольга», and a fact naming «Ользі» was not linked to the person «Ольга».
Found in the review of 0.35.3. Only Ukrainian: Belarusian writes the same change with «-е» / «-э» («Вользе»), and
Russian names end so too («Лизе», «Мусе»), which would read as «Ліга», «Муха». The facts are synthetic."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.text import name_lemmas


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


@pytest.mark.parametrize("form, first", [("ользі", "ольга"), ("наталці", "наталка"), ("луці", "лука"),
                                         ("солосі", "солоха"), ("ольці", "олька")])
def test_the_dative_with_a_changed_consonant_reads_back_to_the_first_form(form, first):
    assert first in name_lemmas(form)


@pytest.mark.parametrize("query, text", [
    ("Коли приїде Ольга?", "Ользі подарували квіти на день народження."),
    ("Що подарувати Ользі?", "Ольга любить півонії та шоколад."),
    ("Де зараз Наталка?", "Наталці купили квитки до Львова."),
    ("Где сейчас Лука?", "Луці купили новий рюкзак до школи."),  # a Russian question, a Ukrainian fact
])
def test_a_ukrainian_case_form_of_the_name_fits(provider, query, text):
    assert provider._retriever.names_fit(query, _fact(provider, text))


@pytest.mark.parametrize("query, text", [
    ("Де зараз Оля?", "Ользі подарували квіти на день народження."),  # «Оля» and «Ольга» are two names
    ("Коли приїде Ольга?", "Олені подарували квіти на день народження."),
])
def test_another_name_still_does_not_fit(provider, query, text):
    assert not provider._retriever.names_fit(query, _fact(provider, text))


def test_a_fact_naming_her_in_the_dative_is_linked_to_her(provider):
    _add(provider, "Ольга працює в бібліотеці.", ["Ольга"])
    gift = _add(provider, "Ользі подарували квіти на день народження.")
    assert gift in [f["fact_id"] for f in provider._retriever.probe("Ольга")]

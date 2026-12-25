"""A new fact that says something else about the same person is listed in possible_conflicts, also when the agent gave
the word that differs (the employer, the city, the manager) as an entity: the tool asks for the names in a fact.
Found while measuring issue #269 (2026-12-25): the names of every entity were left out of both claims, so
"Nina works at Vela" and "Nina works at Orin" compared as the same claim."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")
pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 1024})
    p.initialize(session_id="s1")
    yield p
    p.shutdown()


def _add(provider, content, entities):
    return json.loads(provider.handle_tool_call("fact_store", {"action": "add", "content": content, "origin": "said",
                                                               "entities": entities}))


def _flagged(answer):
    return [c["fact_id"] for c in answer.get("possible_conflicts", [])]


@pytest.mark.parametrize("old, old_names, new, new_names", [
    ("Nina works at Vela.", ["Nina", "Vela"], "Nina works at Orin.", ["Nina", "Orin"]),
    ("Tom lives in Berlin.", ["Tom", "Berlin"], "Tom lives in Madrid.", ["Tom", "Madrid"]),
    ("Tom's manager is Ann.", ["Tom", "Ann"], "Tom's manager is Bob.", ["Tom", "Bob"]),
    ("Atlas uses cedar-7b as the default model.", ["Atlas", "cedar-7b"],
     "Atlas uses birch-1 as the default model.", ["Atlas", "birch-1"]),
    ("Тексты для проекта «Маяк» пишет Игорь.", ["Маяк", "Игорь"],
     "Тексты для проекта «Маяк» пишет Лена.", ["Маяк", "Лена"]),
    ("Nina works at Vela.", ["Nina", "Vela"], "Nina works at Orin.", ["Nina"]),  # only one side names the value
    ("The new lead of The Orbit is Ann.", ["The Orbit", "Ann"], "The new lead of The Orbit is Bob.", ["The Orbit", "Bob"]),
    # names are found whole, as the store finds them: two Johns, a French article, a short Russian name in a case form
    ("John Smith reports to Ann.", ["John Smith", "Ann"], "John Smith reports to John Doe.", ["John Smith", "John Doe"]),
    ("Le journal préféré de Paul est Le Monde.", ["Paul", "Le Monde"],
     "Le journal préféré de Paul est Le Figaro.", ["Paul", "Le Figaro"]),
    ("У Евы учитель Игорь.", ["Ева", "Игорь"], "У Евы учитель Лена.", ["Ева", "Лена"]),
    # a name counts once, however many words or characters it has
    ("Nina works at Marlow Dental North.", ["Nina", "Marlow Dental North"],
     "Nina works at Orin Print House.", ["Nina", "Orin Print House"]),
    ("张明住在旧金山", ["张明", "旧金山"], "张明住在纽约", ["张明", "纽约"]),
    ("ทอมอยู่กรุงเทพ", ["ทอม", "กรุงเทพ"], "ทอมอยู่เชียงใหม่", ["ทอม", "เชียงใหม่"]),
    # flagged before the fix too: a long name of its own on each side must not dilute what is alike
    ("Pat's router is an Acorn AX3 in the hallway.", ["Pat", "Acorn AX3"],
     "Pat's router is a Maple BE7 in the office.", ["Pat", "Maple BE7"]),
    # a Chinese name is where it stands as a word: 和服 is not in 和服务员, before 张明
    ("和服务员说张明买和服", ["张明", "和服"], "和服务员说张明买羽绒大衣", ["张明", "羽绒大衣"]),
])
def test_another_value_given_as_an_entity_is_a_possible_conflict(provider, old, old_names, new, new_names):
    first = _add(provider, old, old_names)
    assert _flagged(_add(provider, new, new_names)) == [first["fact_id"]]


@pytest.mark.parametrize("old, old_names, new, new_names", [
    # the new fact only adds to the old one
    ("Tom lives in Berlin.", ["Tom"], "Tom lives in Berlin with Ann.", ["Tom", "Ann"]),
    ("Tom and Ann live in Berlin.", ["Tom", "Ann", "Berlin"], "Tom lives in Berlin.", ["Tom", "Berlin"]),
    # another topic about the same two
    ("Nina works at Vela.", ["Nina", "Vela"], "Nina met Paul in Rome.", ["Nina", "Paul", "Rome"]),
    # the names both facts share are the subject, not the claim: nothing else is alike here
    ("Marlow Dental North opens at nine.", ["Marlow Dental North"],
     "Marlow Dental North hired Dana.", ["Marlow Dental North", "Dana"]),
    # only the value is shared: two people, both true (Fable review)
    ("Tom lives in Berlin.", ["Tom", "Berlin"], "Ann lives in Berlin.", ["Ann", "Berlin"]),
    ("Tom works at Vela.", ["Tom", "Vela"], "Nina works at Vela.", ["Nina", "Vela"]),
    ("Игорь работает в «Севере».", ["Игорь", "Север"], "Лена работает в «Севере».", ["Лена", "Север"]),
    ("汤姆住在北京", ["汤姆", "北京"], "安娜住在北京", ["安娜", "北京"]),
    # two names with words in common, in two topics (Antigravity review)
    ("Nina audits Marlow Dental North.", ["Nina", "Marlow Dental North"],
     "Nina called Marlow Dental South.", ["Nina", "Marlow Dental South"]),
    # "nothing" is a brand here, not a negation: the first fact only adds to the second
    ("Tom owns a Nothing phone.", ["Tom", "Nothing"], "Tom owns a phone.", ["Tom"]),
    # the new fact only adds to the old one, and the agent linked the employer in one of them
    ("Nina works remotely at Vela.", ["Nina", "Vela"], "Nina works remotely at Vela on billing tools.", ["Nina"]),
    ("Nina works remotely at Vela on billing tools.", ["Nina"], "Nina works remotely at Vela.", ["Nina", "Vela"]),
    ("Dental nurse Tom works at Marlow Dental.", ["Tom", "Marlow Dental"],
     "Dental nurse Ann works at Marlow Dental.", ["Ann", "Marlow Dental"]),
    # names the agent linked that neither text mentions say nothing about the claim
    ("Nina likes tea.", ["Nina", "Kitchen"], "Nina likes green tea.", ["Nina", "Office"]),
    # two names both texts mention, linked in one of them only: they are alike in both, and no reason to flag the rest
    ("Nina sends Vela and Orin books.", ["Nina"], "Nina does not send Vela and Orin money.", ["Nina", "Vela", "Orin"]),
    ("Nina sends Vela and Orin books.", ["Nina", "Vela", "Orin"], "Nina does not send Vela and Orin money.", ["Nina"]),
    ("Nina visited Vela, Orin.", ["Nina"], "Nina called Vela, Orin.", ["Nina", "Vela", "Orin"]),
])
def test_detail_and_other_topics_with_linked_names_are_not_conflicts(provider, old, old_names, new, new_names):
    _add(provider, old, old_names)
    assert _flagged(_add(provider, new, new_names)) == []


def test_a_shorter_name_known_since_does_not_hide_the_conflict(provider):
    """A second John is known by the time of the new fact: "John" is in "John Smith" of both, and says nothing of either."""
    first = _add(provider, "John Smith works at Vela.", ["John Smith", "Vela"])
    _add(provider, "John likes coffee.", ["John"])
    assert _flagged(_add(provider, "John Smith works at Orin.", ["John Smith", "Orin"])) == [first["fact_id"]]


@pytest.mark.parametrize("old, new", [("Tom อยู่กรุงเทพ (ทอม)", "Tom อยู่เชียงใหม่ (ทอม)"), ("ทอม (Tom) อยู่กรุงเทพ", "ทอม (Tom) อยู่เชียงใหม่")])
def test_a_name_and_its_alias_in_one_text_count_where_the_first_stands(provider, old, new):
    _add(provider, "Tom likes tea.", ["Tom"])
    provider.handle_tool_call("fact_store", {"action": "alias", "entity": "Tom", "content": "ทอม"})
    first = _add(provider, old, ["Tom", "กรุงเทพ"])
    assert first["fact_id"] in _flagged(_add(provider, new, ["Tom", "เชียงใหม่"]))


def test_a_fact_that_calls_the_person_by_an_alias_is_compared(provider):
    _add(provider, "Bob likes tea.", ["Bob"])
    provider.handle_tool_call("fact_store", {"action": "alias", "entity": "Bob", "content": "Robert"})
    first = _add(provider, "Robert reports to Ann.", ["Robert", "Ann"])
    assert first["fact_id"] in _flagged(_add(provider, "Robert reports to Eva.", ["Robert", "Eva"]))


@pytest.mark.xfail(strict=True, reason="known limit: a sentence that starts with the employer or the city reads as being about it")
@pytest.mark.parametrize("old, old_names, new, new_names", [
    ("Vela hired Tom.", ["Vela", "Tom"], "Vela hired Nina.", ["Vela", "Nina"]),
    ("В «Севере» работает Игорь.", ["Север", "Игорь"], "В «Севере» работает Лена.", ["Север", "Лена"]),
])
def test_two_people_after_the_shared_employer_are_not_a_conflict(provider, old, old_names, new, new_names):
    _add(provider, old, old_names)
    assert _flagged(_add(provider, new, new_names)) == []


def test_a_conflict_in_other_words_keeps_its_line_before_those_in_a_linked_name(provider):
    """Three lines are shown, and "Tom works remotely" was one of them before linked names were compared."""
    remote = _add(provider, "Tom works remotely.", ["Tom"])
    for employer in ("Vela", "Acme", "Zeta"):
        _add(provider, f"Tom works onsite at {employer}.", ["Tom", employer])
    flagged = _flagged(_add(provider, "Tom works onsite at Orin.", ["Tom", "Orin"]))
    assert flagged[0] == remote["fact_id"] and len(flagged) == 3


def test_colleagues_do_not_push_out_the_persons_own_fact(provider):
    own = _add(provider, "Tom works remotely.", ["Tom"])
    for name in ("Ann", "Leo", "Eva"):
        _add(provider, f"{name} works onsite at Vela.", [name, "Vela"])
    assert _flagged(_add(provider, "Tom works onsite at Vela.", ["Tom", "Vela"])) == [own["fact_id"]]


def test_the_same_fact_with_a_misspelt_name_stays_a_near_duplicate(provider):
    """`similar` carries the merge hint; a conflict would tell the agent to change one of them."""
    first = _add(provider, "Nina works at Vela in the payments team since spring 2026.", ["Nina", "Vela"])
    again = _add(provider, "Nina works at Vella in the payments team since spring 2026.", ["Nina", "Vella"])
    assert [s["fact_id"] for s in again["similar"]] == [first["fact_id"]] and _flagged(again) == []

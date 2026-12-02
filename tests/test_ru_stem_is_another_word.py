"""A Snowball stem of one Russian word that is spelled like another whole word does not make the two one word
(2026-12-03).

Every word keeps its own form among its comparison keys, next to its stem. Snowball keeps a vowel in the stem of
some words: «Китай» -> «кита», «сарай» -> «сара», «делаю» -> «дела», «менять» -> «меня», «летает» -> «лета». That
stem is spelled like a case form of another word («кита», genitive of «кит»; the name «Сара»; «дела»; «меня»;
«лета»), and the form is that word's key: a question about China met a fact about a whale at full strength, a shed
the name «Сара», and a fact with «сарай» was linked to the person «Сара».

Requirement: a vowel-final form whose stem Snowball takes shorter («кита» -> «кит», «сара» -> «сар») is not met by
another word's stem; it still meets the forms of its own word through that stem. What must not change: forms of one
word meet at full strength, also where Snowball cuts the first form too short and only the form itself joins them
(«режим» -> «реж», «режиме» -> «режим»; «диван», «канал», «визит», «Иванов»): those forms end in a consonant.
Measured on the Russian words of the repository's sets and tests and of a local memory store (5 784 words): 161
pairs met only through a form equal to another word's stem; the consonant-final ones are forms of one word, the
vowel-final ones other words or derivations. The facts are synthetic."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic import text


def _strength(question_word: str, fact: str) -> float:
    terms = text.query_terms(question_word)
    if not terms:  # not an AssertionError: the xfail tests below expect only their own assert to fail
        pytest.fail(f"no query term in {question_word!r}")
    return max(t.match(text.analyze(fact)) for t in terms)


@pytest.mark.parametrize("asked, written", [
    ("Китай", "Видели кита у берега."),
    ("сарай", "Сара приедет в пятницу."),
    ("Сара", "Велосипеды стоят в сарае."),
    ("летает", "До лета осталось два месяца."),
    ("добраться", "Помню добра от соседей много."),
])
def test_another_words_stem_does_not_meet_a_form(asked, written):
    """Without the fix: 1.0 for each (the stem of the asked word is the written form)."""
    assert _strength(asked, written) == 0.0


@pytest.mark.parametrize("asked, written", [
    ("менять", "У меня новый ноутбук."),
    ("гулять", "Гуля приедет в субботу."),
    ("пинать", "Пина прислала фото."),
    ("Читу", "Мия читает книги перед сном."),
    ("Лине", "Кот линяет весной."),
    ("Рона", "Мия роняет ложку."),
    ("Гуля", "Мия гуляет в парке."),
    ("купить", "Дочка купалась в море."),
    ("копить", "Сосед копал грядки."),
    ("путь", "Навигатор путает повороты."),
    ("пыль", "Камин пылает весь вечер."),
])
def test_a_three_letter_stem_and_a_verb_on_it_stay_apart(asked, written):
    """Review of afc37c5 (Fable 5.2): the dictionary rebuilt with every three-letter stem + а / я linked «чит» / «чита»,
    «лин» / «линя», «гул» / «гуля», «куп» / «купа», «пут» / «пута»…: a root match (0.6) there, and names_fit counts any
    match as a mention, so a question about Чита or Лина took a fact about reading or shedding as one about them. Only
    pairs read by hand are added (tools/build_ru_derivation.py, SHORT_VOWEL_PAIRS). Fails with that table: 0.6."""
    assert _strength(asked, written) == 0.0


@pytest.mark.parametrize("asked, written", [
    ("болтает", "Длина болта десять сантиметров."),
    ("светает", "Света привезла пирог."),
])
def test_a_dictionary_root_spelled_like_another_word_is_no_full_match(asked, written):
    """The derivation dictionary links «болт» / «болта», «свет» / «света» (before this branch too); the written forms
    are other words (a bolt, a name). A same-root match (0.6), as on main; 1.0 with the form kept as a key where the
    dictionary links it (d24826d, reverted: it also linked «Светает» to the person «Света»)."""
    assert _strength(asked, written) < 1.0


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="known, left for a decision (2026-12-03). «Китая» -> "
                   "«кит» (-ая read as an adjective ending), as «кита»; «Николаев» -> «никола» (-ев read as a genitive "
                   "plural), as «Николай». «Иванов» -> «иван», «Петров» -> «петр»: the name's own form, which ends in a "
                   "consonant and stays a key, since it is what joins «режим» / «режиме»")
@pytest.mark.parametrize("asked, written", [
    ("кита", "Посылка пришла из Китая."),
    ("Николай", "Николаев прислал отчёт."),
    ("Иван", "Иванов прислал отчёт."),
    ("Пётр", "Петров прислал отчёт."),
])
def test_known_one_stem_for_two_words(asked, written):
    """A whale is not China, a first name not a surname built on it. Fails today with 1.0: the two words share
    their Snowball stem, and that stem is also needed to join their own forms («кит» / «киты», «Иванов» / «Иванова»)."""
    assert _strength(asked, written) < 1.0


def test_a_verb_form_is_no_full_match_for_a_noun_spelled_like_its_stem():
    """«делаю» (I do) and «дела» (affairs) share a root at most: no full match. Without the fix: 1.0."""
    assert _strength("делаю", "Как у тебя дела?") < 1.0


@pytest.mark.parametrize("asked, written", [
    ("режим", "В спящем режиме телефон молчит."),
    ("диван", "Кот спит на диване."),
    ("канал", "Новости публикуем в канале."),
    ("визит", "Перенесли дату визита к врачу."),
    ("Иванов", "Отчёт отправили Ивановой."),
    ("кит", "Видели кита у берега."),
    ("кита", "Кит выбросился на берег."),
    ("Китай", "Из Китая пришла посылка."),
    ("сарай", "Велосипеды стоят в сарае."),
    ("Сара", "Подарок для Сары купили."),
    ("Сары", "Сара приедет в пятницу."),
    ("Маша", "Подарок Маше купили."),
    ("работа", "Работу нашла в мае."),
    ("встреча", "Встречу перенесли на среду."),
    ("лета", "Этим летом ездили на море."),
    ("обе", "Обеих девочек забрали из школы."),
])
def test_forms_of_one_word_still_meet_in_full(asked, written):
    """Passes before and after the fix: what it must not break."""
    assert _strength(asked, written) == 1.0


@pytest.mark.parametrize("asked, written", [
    ("система", "Починили систему охлаждения."),
    ("теорема", "Доказали теорему Пифагора."),
    ("работа", "Ксюша работает из дома."),
])
def test_a_form_without_its_own_key_is_still_found_through_its_beginning(asked, written):
    """Snowball cuts «систему» to «сист» (-ему read as an adjective ending): the form itself was what the shorter
    beginning of «система» (Term.short_loose) met. Review of 534ce5f (Fable 5.2): 0.0 there, 0.6 on main. «работа» /
    «работает» was 1.0 on main through the form «работа» as a key, which this branch takes away: a same-root match
    now, like «работу» / «работает» always was."""
    assert _strength(asked, written) == text._DERIV_WEIGHT


@pytest.mark.parametrize("asked, written", [
    ("семя", "В упаковке осталось пять семян."),
    ("семян", "Купили семя укропа."),
    ("время", "Не хватает времён года для всего."),
])
def test_a_neuter_noun_in_mya_meets_its_forms(asked, written):
    """«семя» -> «сем», «семян» -> «семя»: the first form's own key is the only bridge (review of 534ce5f, Codex):
    1.0 before it, 0.0 after."""
    assert _strength(asked, written) == 1.0


@pytest.mark.parametrize("asked, written", [
    ("игра", "Антон играет в мафию по пятницам."),
    ("играть", "Новая игра понравилась детям."),
    ("дела", "Что Ксюша делает по выходным?"),
])
def test_a_short_noun_meets_its_verb_as_a_same_root_word(asked, written):
    """«игра» / «играет»: one root, «игр» / «игра» as stems. The derivation dictionary kept a three-letter stem only
    with н, ов, ев, ск, ин (tools/build_ru_derivation.py), so the two shared nothing once «игра» was no key of its own:
    0.0 without the rebuilt table. A same-root match, as «работу» / «работает»: _DERIV_WEIGHT."""
    assert _strength(asked, written) == text._DERIV_WEIGHT


# -- entities: a word whose stem is spelled like a name is no mention of that person ---------------------------------

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider  # noqa: E402


@pytest.fixture
def p(tmp_path):
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "stems.db"), "hrr_dim": 1024})
    provider.initialize(session_id="stems")
    yield provider
    provider.shutdown()


def _call(provider, **args):
    return json.loads(provider.handle_tool_call("fact_store", args))


def _add(provider, content, *entities):
    args = {"action": "add", "content": content}
    if entities:
        args["entities"] = list(entities)
    result = _call(provider, **args)
    assert "fact_id" in result, result
    return result["fact_id"]


def _probed(provider, entity):
    result = _call(provider, action="probe", entity=entity)
    return {f["fact_id"] for f in result.get("results", result.get("facts", []))}


def test_a_shed_is_no_mention_of_sara(p):
    """«Сарай» (stem «сара») was linked to the person «Сара». Without the fix the shed fact comes up in her probe."""
    about_her = _add(p, "Сара переезжает в Бангкок в марте.", "Сара")
    shed = _add(p, "Сарай покрасили в субботу.")
    probed = _probed(p, "Сара")
    assert about_her in probed
    assert shed not in probed


@pytest.mark.parametrize("asked, written", [
    ("ёлка", "Украсили ёлками сцену."),
    ("берёза", "Дорога идёт между берёзами."),
])
def test_a_word_with_yo_finds_its_forms_in_search(p, asked, written):
    """The index keeps «ё», the stem is folded to «е» («елк»): the own form «ёлка» was the prefix that found
    «ёлками». Review of 534ce5f (Codex): found before it, not after."""
    fact = _add(p, written)
    found = _call(p, action="search", query=asked)
    assert fact in {r["fact_id"] for r in found.get("results", [])}, found


def test_a_case_form_of_sara_still_links_to_her(p):
    """Passes before and after the fix: «Сары» stays a mention of «Сара»."""
    _add(p, "Сара переезжает в Бангкок в марте.", "Сара")
    gift = _add(p, "Подарок для Сары купили заранее.")
    assert gift in _probed(p, "Сара")

"""Plan P12 (a), 2026-12-02: a keyword alone does not recall a fact by itself.

The measurement (results/2026-12-keywords-ru) found keywords waking facts on small talk: one word of the message met
one keyword of a fact that holds none of the message's words in its own text ("Найди музыку под настроение" recalled
"Сергей учится играть на гитаре" through its keyword "Сергей музыка"). The questions keywords rescued met two words of
a fact's keywords ("десерт" and "вечер"). Requirement: before a turn, a fact found only through its keywords is
recalled when its keywords hold at least two of the message's words, one of them the word itself; and it comes after
the facts found through their own text. A fact the message meets in its own text is recalled as before."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider

GUITAR = "Сергей учится играть на гитаре по вечерам."
IELTS = "Ольга сдала IELTS на 7.5."
SWEET = "После шести Андрей не пьёт сладкое."
OTHER = ["Лена работает в больнице медсестрой.", "Кот Барсик боится пылесоса.",
         "Дача стоит у озера в сорока километрах от города.", "Машину меняли зимой на новую."]


@pytest.fixture
def provider(tmp_path):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 512})
    p.initialize(session_id="s")
    for text in OTHER:
        _call(p, action="add", content=text)
    _call(p, action="add", content=GUITAR, keywords=["Сергей музыка", "уроки гитары", "хобби Сергея вечером"])
    _call(p, action="add", content=IELTS, keywords=["экзамен по английскому", "балл IELTS", "уровень английского"])
    _call(p, action="add", content=SWEET, keywords=["сладкое", "ограничение", "вечер", "диета", "десерт"])
    yield p
    p.shutdown()


def _call(provider, **args):
    return json.loads(provider.handle_tool_call("fact_store", args))


def _recalled(provider, message: str, session: str) -> list[str]:
    provider.on_session_switch(session, reset=True)
    block = provider.prefetch(message)
    return [line.split("] ", 1)[1] for line in block.splitlines()[1:] if line.startswith("- #")]


def _has(lines: list[str], text: str) -> bool:
    return any(line.startswith(text) for line in lines)


@pytest.mark.parametrize("message, fact", [
    ("Найди музыку под настроение.", GUITAR),
    ("Переведи фразу на английский.", IELTS),
])
def test_one_keyword_word_does_not_recall_a_fact(provider, message, fact):
    """The small talk of the measurement: one word of it is among the fact's keywords, none in its text."""
    assert not _has(_recalled(provider, message, "one-" + message), fact)


@pytest.mark.parametrize("message, keyword, fact", [
    ("kus mu turvavõtit hoitakse", "turvavõti", "The security key is in the top drawer of my desk."),
    ("mis on mu nutikoduga valesti", "nutikodu", "The smart home stopped working after the router rebooted."),
])
def test_one_estonian_keyword_recalls_an_english_fact_in_a_longer_query(provider, message, keyword, fact):
    _call(provider, action="add", content=fact, keywords=[keyword])
    assert _has(_recalled(provider, message, "translated-keyword"), fact)


@pytest.mark.parametrize("fact", [
    "Mu võti on esikus laua peal.",
    "Keys: top drawer.",
    "The key is in the top drawer. Ключ в ящике.",
])
def test_one_estonian_keyword_still_needs_two_words_without_an_english_fact(provider, fact):
    _call(provider, action="add", content=fact, keywords=["turvavõti"])
    assert not _has(_recalled(provider, "kus mu turvavõtit hoitakse", "guard"), fact)


def test_two_keyword_words_still_recall_a_fact(provider):
    """The rescue of the measurement (household q063): "десерт" and "вечер" are both among the keywords."""
    assert _has(_recalled(provider, "Разрешает ли он десерт к вечернему закату?", "two"), SWEET)


def test_a_one_word_message_held_by_the_keywords_recalls_a_fact(provider):
    """A message of one word is about that word: the keywords hold the whole of it."""
    assert _has(_recalled(provider, "Музыка?", "one-word"), GUITAR)


def test_a_word_of_the_text_recalls_as_before(provider):
    """"гитаре" is in the fact's own text: one keyword-free word recalls it, as it always did."""
    assert _has(_recalled(provider, "Как у Сергея дела с гитарой?", "text"), GUITAR)


def test_the_same_word_in_the_text_and_in_the_keywords_recalls(provider):
    """"IELTS" is both in the text and among the keywords: the text decides, the rule does not apply."""
    assert _has(_recalled(provider, "Какой балл IELTS у Ольги?", "both"), IELTS)


def test_a_fact_found_only_through_keywords_comes_after_one_found_through_its_text(tmp_path):
    """Two facts pass the gate for "рецепт пасты карбонара": one holds "пасту" in its text (a third of the message),
    the other "рецепт" and "карбонара" in its keywords only (two thirds). The one found through its own text comes
    first."""
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 512})
    p.initialize(session_id="s")
    try:
        for text in OTHER:
            _call(p, action="add", content=text)
        _call(p, action="add", content="Дима готовит ужин по субботам.", keywords=["карбонара", "рецепт ужина"])
        _call(p, action="add", content="Лена любит пасту с грибами.")
        lines = _recalled(p, "рецепт пасты карбонара", "order")
        assert _has(lines, "Лена любит пасту") and _has(lines, "Дима готовит ужин"), lines
        assert lines.index(next(x for x in lines if x.startswith("Лена"))) < \
            lines.index(next(x for x in lines if x.startswith("Дима"))), lines
    finally:
        p.shutdown()


def test_an_identifier_among_the_keywords_still_recalls_on_its_own(tmp_path):
    """An identifier is decisive on its own (pve-01, v0.21.6): the rule is about words, it is unchanged."""
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 512})
    p.initialize(session_id="s")
    try:
        for text in OTHER:
            _call(p, action="add", content=text)
        _call(p, action="add", content="Сервер в подвале перезагружают по воскресеньям.", keywords=["pve-01"])
        assert _has(_recalled(p, "что с pve-01 сегодня?", "id"), "Сервер в подвале")
    finally:
        p.shutdown()


def test_two_forms_of_one_word_are_one_word(provider):
    """"музыку" and "музыкальное" are one word of the message twice, not two (review, Fable 2026-12-02)."""
    assert not _has(_recalled(provider, "Найди музыку, что-нибудь музыкальное.", "forms"), GUITAR)


def test_a_number_does_not_count_as_a_word_of_the_message(provider):
    """"Музыка 2024?" is a message of one word: a number is no word for the gate (review, Fable 2026-12-02)."""
    assert _has(_recalled(provider, "Музыка 2024?", "number"), GUITAR)


def test_a_capital_inside_the_sentence_is_no_exception(provider):
    """A capital alone does not make a topic word a name (every German noun has one): "Музыка" written with a capital
    inside the sentence is still one keyword word (review, Codex 2026-12-02)."""
    assert not _has(_recalled(provider, "А как Музыка влияет на сон?", "capital"), GUITAR)


@pytest.mark.parametrize("message", ["keywords?", "Найди музыку, keywords"])
def test_the_mark_keywords_are_stored_under_is_no_word_of_the_fact(provider, message):
    """Keywords are kept after a "keywords:" line in the tags; that mark is not a word of the fact: alone it recalled
    every fact with keywords, and beside one keyword word it made two (review, Codex 2026-12-02)."""
    lines = _recalled(provider, message, "mark-" + message)
    assert not any(_has(lines, fact) for fact in (GUITAR, IELTS, SWEET)), lines


def test_a_users_tag_is_the_facts_own_text(tmp_path):
    """Tags the user gave are the fact's own words, not keywords: one of them recalls the fact as its text does."""
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 512})
    p.initialize(session_id="s")
    try:
        for text in OTHER:
            _call(p, action="add", content=text)
        _call(p, action="add", content=GUITAR, tags="музыка", keywords=["уроки гитары", "хобби Сергея вечером"])
        assert _has(_recalled(p, "Найди музыку под настроение.", "user-tag"), GUITAR)
    finally:
        p.shutdown()


class _KeywordFactFirst:
    """A reranker that puts the fact found only through its keywords first: it reads the fact's text only."""

    def __init__(self):
        self.calls = 0

    def open(self, request, timeout=None):
        self.calls += 1
        documents = json.loads(request.data)["documents"]
        order = sorted(range(len(documents)), key=lambda i: (0 if "по субботам" in documents[i] else 1, i))
        results = [{"index": i, "relevance_score": float(len(order) - pos)} for pos, i in enumerate(order)]
        return _Answer(json.dumps({"results": results}).encode())


class _Answer:
    def __init__(self, body: bytes):
        self.body, self.at = body, 0

    def read(self, n=-1):
        piece = self.body[self.at:] if n is None or n < 0 else self.body[self.at:self.at + n]
        self.at += len(piece)
        return piece

    read1 = read

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


RECIPES = ["Рецепт пасты от бабушки лежит в синей тетради.", "Рецепт пасты с грибами Лена прислала в чат.",
           "Для рецепта пасты Дима берёт сливки.", "Рецепт пасты без глютена — для Оли.",
           "Рецепт пасты с томатами висит на холодильнике."]


def test_with_rerank_a_fact_found_only_through_keywords_takes_no_place_of_one_found_through_its_text(
        tmp_path, monkeypatch):
    """Five facts hold "рецепт пасты" in their text; a sixth holds "рецепт" and "карбонара" only in its keywords, and
    the reranker, which reads the text only, puts it first. It takes only a place the five leave free: none."""
    from hermes_plugin_holographic import rerank
    endpoint = _KeywordFactFirst()
    monkeypatch.setattr(rerank, "_OPENER", endpoint)
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 512, "rerank": "on",
                                          "rerank_url": "https://rerank.example.net/v1/rerank",
                                          "rerank_model": "fake-reranker", "rerank_window": "0.0"})
    p.initialize(session_id="s")
    try:
        for text in OTHER + RECIPES:
            _call(p, action="add", content=text)
        _call(p, action="add", content="Дима готовит по субботам.", keywords=["карбонара", "рецепт ужина"])
        lines = _recalled(p, "рецепт пасты карбонара", "rerank")
        assert endpoint.calls >= 1, "the reranker was not asked"
        assert sorted(lines) == sorted(RECIPES), lines
    finally:
        p.shutdown()


def test_with_rerank_a_fact_found_only_through_keywords_comes_after_the_others_when_all_fit(tmp_path, monkeypatch):
    """Two facts hold "рецепт пасты" in their text, a third "рецепт" and "карбонара" only in its keywords; all three
    fit in the five. The reranker puts the third first; it still comes last (review, Codex 2026-12-02)."""
    from hermes_plugin_holographic import rerank
    endpoint = _KeywordFactFirst()
    monkeypatch.setattr(rerank, "_OPENER", endpoint)
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "m.db"), "hrr_dim": 512, "rerank": "on",
                                          "rerank_url": "https://rerank.example.net/v1/rerank",
                                          "rerank_model": "fake-reranker", "rerank_window": "0.0"})
    p.initialize(session_id="s")
    try:
        for text in OTHER + RECIPES[:2]:
            _call(p, action="add", content=text)
        _call(p, action="add", content="Дима готовит по субботам.", keywords=["карбонара", "рецепт ужина"])
        lines = _recalled(p, "рецепт пасты карбонара", "rerank-fit")
        assert endpoint.calls >= 1, "the reranker was not asked"
        assert len(lines) == 3 and lines[-1].startswith("Дима готовит"), lines
    finally:
        p.shutdown()

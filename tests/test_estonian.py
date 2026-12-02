"""Estonian (0.36.0, issue #170): Snowball's Estonian stemmer, Estonian function words and the language told by them;
negation read by the language of the text. Measured on FLORES-200 and UD Estonian-EWT by tools/et_fi_probe.py
(thresholds: results/2026-12-et-fi/README.md)."""

from __future__ import annotations

import pytest

pytest.importorskip("numpy")
pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic import text as _text
from hermes_plugin_holographic.retrieval import FactRetriever
from hermes_plugin_holographic.store import MemoryStore
from hermes_plugin_holographic.text import STOPWORDS, analyze, fold, merge_loss

DIM = 512
needs_estonian = pytest.mark.skipif("et" not in _text._STEMMERS,
                                    reason="snowballstemmer older than 3.0 has no Estonian")


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(str(tmp_path / "facts.db"), hrr_dim=DIM)
    yield s
    s.close()


def _found(store, query):
    return [f["content"] for f in FactRetriever(store, hrr_dim=DIM).search(query, min_trust=0)]


def _recalled(store, query):
    r = FactRetriever(store, hrr_dim=DIM)
    return [f["content"] for f in r.relevant(query, r.search(query, min_trust=0))]


def _clear_caches():
    for f in (_text.stem, _text._keys, _text._native_stems, _text._native_keys, analyze):
        f.cache_clear()


# -- case forms ------------------------------------------------------------------------------------------------------
# Estonian has fourteen cases: a question rarely names a thing in the form a fact or a keyword wrote it. The issue's
# store keeps English facts with English and Estonian keywords; a question in Estonian must still reach them.

SMART_HOME = ("The smart home runs Home Assistant on a Raspberry Pi in the hallway.", "smart home, nutikodu")
HOMEWORK = ("TalTech homework: the algorithms assignment needs a written report.", "homework, kodutööd")
CAR = ("The car is parked in the underground garage, level minus two.", "car, auto")


@needs_estonian
@pytest.mark.parametrize("fact, query", [
    (SMART_HOME, "mis on mu nutikoduga valesti"),  # comitative of nutikodu
    (HOMEWORK, "kas mul on kodutööga probleeme"),  # comitative of kodutöö, keyword in the plural
    (CAR, "kas mul on autoga probleeme"),
    (("Meie nutikodu töötab Raspberry Pi peal.", ""), "mis on nutikoduga valesti"),
])
def test_an_estonian_case_form_finds_the_fact(store, fact, query):
    store.add_fact(fact[0], tags=fact[1])
    store.add_fact("The dentist appointment is next Tuesday at nine.", tags="dentist, hambaarst")
    assert _found(store, query)[:1] == [fact[0]]


@needs_estonian
def test_the_issue_prefetch_recalls_the_homework_fact(store):
    """Issue #170: "help me with the TalTech homework" in Estonian. Before: search found the fact, automatic recall
    dropped it (one of four words covered)."""
    store.add_fact(HOMEWORK[0], tags=HOMEWORK[1])
    store.add_fact(CAR[0], tags=CAR[1])
    assert _recalled(store, "aita mul TalTech kodutööga") == [HOMEWORK[0]]


@needs_estonian
@pytest.mark.xfail(strict=True, reason="known limit: Snowball's Estonian keeps the stem vowel of a case form; the key "
                   "without it was measured and dropped (results/2026-12-et-fi)")
@pytest.mark.parametrize("query, fact", [
    ("Mul on homme hambaarstiga aeg", ("The dentist appointment is next Tuesday at nine.", "dentist, hambaarst")),
    ("kas sa tead, mis koolis juhtus", ("Mari's school is closed on Friday.", "school, kool")),
])
def test_an_oblique_form_finds_a_nominative_keyword(store, query, fact):
    """Wanted: the question's case form finds the fact that names the word in the nominative. Snowball's Estonian
    keeps the stem vowel (hambaarstiga -> hambaarsti, koolis -> kooli), and a prefix query of hambaarsti cannot reach
    hambaarst. Not met in 0.36.0: the fix tried (option В2-б) missed its committed threshold."""
    store.add_fact(fact[0], tags=fact[1])
    store.add_fact(CAR[0], tags=CAR[1])
    assert _found(store, query)[:1] == [fact[0]]


# -- the language ----------------------------------------------------------------------------------------------------

@needs_estonian
@pytest.mark.parametrize("text", ["kus on mu auto", "Mul on homme hambaarstiga aeg", "Ta on kodus",
                                  "mis on õpetaja nimi", "aita mul TalTech kodutööga"])
def test_an_estonian_text_is_told_estonian(text):
    a = analyze(text)
    assert a.determined and "et" in a.langs


@pytest.mark.parametrize("text", ["see you on Monday", "on Monday", "see meetings", "call me on Sunday",
                                  "toi et moi", "Pierre et Marie", "mis hijos", "veel geld", "nad rzeką",
                                  "voi siete qui", "Kas and Oma went home", "Mina is at school", "ja klar",
                                  "te lo dico", "ma non è vero", "ta książka",
                                  "Wuxuu ka yimid magaalada ka baxsan", "Waxay ka timid Muqdisho, ma aha?"])
def test_old_languages_do_not_turn_estonian(text):
    assert "et" not in analyze(text).langs


def test_a_french_hyphenated_word_stays_a_word():
    """A tie of French with Estonian would make "Marie-Claire" an identifier (hyphenated compounds only in languages
    that write them)."""
    word = [w for w in analyze("Pierre et Marie-Claire sont partis en vacances").words if w.text == "marie-claire"][0]
    assert not word.identifier


@pytest.mark.parametrize("word", ["see", "kas", "oma", "aga", "mina"])
def test_english_words_and_names_are_no_language_neutral_function_words(word):
    """STOPWORDS serves checks that do not know the language (a Latin word in Chinese text, the sides of "aka"):
    "see", "Kas", "Oma", "Aga", "Mina" are English words or names there."""
    assert fold(word) not in STOPWORDS


def test_an_english_fact_with_estonian_keywords_stays_english(store):
    store.add_fact("The meeting notes are in the shared drive.", tags="meeting, koosolek, märkmed")
    assert _found(store, "where are my meetings") == ["The meeting notes are in the shared drive."]


@needs_estonian
def test_a_short_estonian_stem_does_not_meet_an_english_word(store):
    """Snowball cuts Tartu to "tar": a question about Tartu must not recall a fact about tar."""
    store.add_fact("Tar pits are in Los Angeles.")
    assert _recalled(store, "kus on Tartu") == []


def test_a_lone_word_without_function_words_or_õ_is_not_read_estonian(store):
    """Accepted (plan В1-а): "nutikodus" alone tells no language, and Estonian is not stemmed in text of no known
    language (it would give every short English question Estonian stems: tablet -> table)."""
    store.add_fact(SMART_HOME[0], tags=SMART_HOME[1])
    assert _found(store, "nutikodus") == []


# -- negation by the language of the text ----------------------------------------------------------------------------

@pytest.mark.parametrize("keep, copy", [("Mari sööb liha", "Mari ei söö liha"),
                                        ("Jaan on täna kodus, ta on puhkusel", "Jaan pole täna kodus, ta on tööl"),
                                        ("Auto on garaažis", "Auto pole garaažis")])
def test_estonian_negation_is_seen_by_merge(keep, copy):
    """"Auto pole garaažis" alone is too short to be told Estonian; the two texts of a merge are told together."""
    assert merge_loss(keep, copy)["negation"]
    assert merge_loss(copy, keep)["negation"]


@pytest.mark.parametrize("keep, copy", [
    ("Das Haus steht in der Mitte des Dorfes", "Das Haus steht in der Mitte des Dorfes am See"),
    ("Mamy duże pole kukurydzy", "Mamy duże pole kukurydzy za domem"),
    ("Эстонский и финский — одним релизом", "Эстонский и финский выходят одним релизом, правка «ne» в нём"),
    ("Il film ha ricevuto 26 premi", "Il film ne ha ricevuti 26"),
    ("Bu yol uzun sürer", "Bu yol ne kadar uzun sürer"),
    ("Wannan gidan da muka saya a bara", "Wannan shi ne gidan da muka saya a bara"),
])
def test_words_that_negate_in_another_language_do_not_negate_here(keep, copy):
    """German Mitte, Polish pole, the French ne quoted in a Russian sentence, Italian ne (of it), Turkish ne (what),
    Hausa ne (is): no negation. The last three were negations before 0.36.0 (FLORES: 8 Italian, 8 Turkish and 177
    Hausa sentences of 1012)."""
    assert not merge_loss(keep, copy)["negation"]


# -- forms Snowball keeps apart ---------------------------------------------------------------------------------------

@needs_estonian
@pytest.mark.parametrize("fact, query", [
    ("Meie ristimine oli väga ilus.", "kas ristimisega on kõik korras"),  # "ristimine" and "ristimisega": "ristimise"
    ("See eriline päev oli meil juunis.", "kas erilisel päeval on kõik korras"),
])
def test_a_form_in_ne_is_found_by_its_other_forms(store, fact, query):
    """Snowball writes "-ne" as "-se", so the stem is no beginning of the first form and a prefix query on it missed
    the fact; the first form is searched as a word too."""
    store.add_fact(fact)
    assert _found(store, query) == [fact]


@needs_estonian
@pytest.mark.parametrize("fact, query", [
    ("See trahv on minu arvates liiga suur.", "kas ma olen trahvi saanud"),  # Snowball keeps the stem vowel
    ("Kas ma olen juba trahvi saanud?", "kui suur see trahv on"),
    ("Teadus ei ole minu jaoks dogma.", "mis on teaduses uut"),  # "teaduses" is "teaduse", "teadus" "teadu"
])
def test_a_form_with_the_stem_vowel_meets_the_form_without_it(store, fact, query):
    store.add_fact(fact)
    assert _found(store, query) == [fact]


@needs_estonian
def test_the_stem_vowel_alone_recalls_nothing(store):
    """The stem without its vowel is a same-root key: it ranks a fact, and a fact needs a word of the message itself
    to be recalled."""
    store.add_fact("See trahv on minu arvates liiga suur.")
    store.add_fact("Kas ma olen juba trahvi saanud?")
    assert _recalled(store, "miks ma selle trahvi sain") == ["Kas ma olen juba trahvi saanud?"]
    assert _found(store, "miks ma selle trahvi sain")[1:] == ["See trahv on minu arvates liiga suur."]


@needs_estonian
def test_the_estonian_root_is_built_in_estonian_text_only():
    assert not any(w.roots for w in analyze("the pasta and the pizza were cold").words if w.root_lang == "et")
    assert all(w.root_lang != "et" for w in analyze("la pasta era fredda").words)
    assert [sorted(w.roots) for w in analyze("kas ma olen trahvi saanud").words if w.text == "trahvi"] == [["trahv"]]


# -- without the stemmer ---------------------------------------------------------------------------------------------

def test_estonian_without_its_stemmer_still_works(monkeypatch):
    """snowballstemmer older than 3.0 has no Estonian: words compare as written (folded); the function words and
    the detection of the language are unchanged."""
    _clear_caches()
    monkeypatch.setattr(_text, "_STEMMERS", {k: v for k, v in _text._STEMMERS.items() if k != "et"})
    try:
        a = analyze("kus on mu auto")
        assert a.determined and "et" in a.langs
        assert "auto" in [w.text for w in a.words if not w.stop]
    finally:
        monkeypatch.undo()
        _clear_caches()

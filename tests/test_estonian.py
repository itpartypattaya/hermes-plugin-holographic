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
@pytest.mark.parametrize("query, fact", [
    ("Mul on homme hambaarstiga aeg", ("The dentist appointment is next Tuesday at nine.", "dentist, hambaarst")),
    ("kas sa tead, mis koolis juhtus", ("Mari's school is closed on Friday.", "school, kool")),
    ("mis toidust on puudu", ("The cat food is on the top shelf of the pantry.", "cat food, toit")),  # t / d
    ("mis selles kohas on", ("The parking spot is number 14, behind the building.", "parking spot, koht")),  # ht / h
    ("millise hinnaga ma selle ostsin", ("The bike cost 450 euros in May.", "price, hind")),  # nd / nn
    ("mis vees on", ("The water filter needs a new cartridge in March.", "water, vesi")),  # a stem of its own
    ("kas lapsega on kõik korras", ("Liis has a cold and stays home this week.", "child, laps")),
    ("mis magamistoas on", ("The bedroom has blackout curtains.", "bedroom, magamistuba")),  # the end of a compound
    ("millal me emaga kohtume", ("Mom's flight lands at six on Friday.", "mom, ema")),  # a stem of three letters
])
def test_an_oblique_form_finds_a_nominative_keyword(store, query, fact):
    """The question's case form finds the fact that names the word in its first form (the nominative), as a keyword
    does. Snowball's Estonian keeps the stem vowel (hambaarstiga -> hambaarsti, koolis -> kooli) and knows nothing of
    the stems that change (toidust / toit, vees / vesi): a prefix query of the stem cannot reach the first form. The
    first two were the known limit of 0.36.0 (xfail there); the first forms a case form may have are now searched and
    met as whole words (text._et_first)."""
    store.add_fact(fact[0], tags=fact[1])
    store.add_fact(CAR[0], tags=CAR[1])
    assert _found(store, query)[:1] == [fact[0]]


@needs_estonian
@pytest.mark.parametrize("fact, query", [
    ("Toit on külmkapi alumisel riiulil.", "mis toidust on puudu"),
    ("Ostsin eile koerale toidu ära.", "kus on toit"),  # the question has the first form, the fact the weak stem
    ("Meie koht on teises reas akna all.", "mis meie kohas on"),
    ("Vanaema juures on vesi kaevust.", "mis vees on"),
    ("Meie lasteaias on reedel pidu.", "millal on lasteaed kinni"),  # "lasteaias": laste + aed, "aias"
])
def test_a_case_form_and_the_first_form_meet_in_estonian_facts(store, fact, query):
    store.add_fact(fact)
    store.add_fact("Auto on maa-aluses garaažis.")
    assert _found(store, query)[:1] == [fact]


@needs_estonian
def test_work_is_found_by_its_case_forms_and_is_not_english_too(store):
    """"töö" folds to "too": its case forms ("tööle", "tööl", "tööga") meet it as written, not the English word."""
    store.add_fact("The soup was too salty for the kids.")
    store.add_fact("Minu töö algab kell üheksa.")
    assert _found(store, "millal ma tööle lähen") == ["Minu töö algab kell üheksa."]


def _marks(text):
    """The Estonian marks of a text: of its words (keys) and of the first forms they may be case forms of (roots)."""
    return {k for w in analyze(text).words for k in w.keys | w.roots if k.startswith("et=:")}


@needs_estonian
def test_first_forms_are_marked_in_estonian_text_only():
    assert {"et=:koolis", "et=:kool", "et=:peoga", "et=:pidu"} <= _marks("kas koolis on homme peoga probleeme")
    assert _marks("the pasta and the pizza were cold") == set()
    assert _marks("la pasta era fredda") == set()
    # a case form of a function word has no first form: "sellest" is "selle" (of this), not a word "sell"
    assert {k for k in _marks("mis mul sellest kasu on") if k.startswith("et=:sel")} == {"et=:sellest"}


@needs_estonian
def test_a_first_form_guessed_from_the_bare_word_does_not_recall_an_english_fact(store):
    """"olla" (to be) would be a case form of "old" by the rules, "vastu" (against) of "vast": in a fact of another
    language such a guess is a same-root word at most, which never recalls a fact alone."""
    store.add_fact("The old barn is vast and needs a new roof.")
    assert _recalled(store, "kas see võib nii olla") == []
    assert _recalled(store, "mis sul selle vastu on") == []


# -- the language ----------------------------------------------------------------------------------------------------

@needs_estonian
@pytest.mark.parametrize("text", ["kus on mu auto", "Mul on homme hambaarstiga aeg", "Ta on kodus",
                                  "mis on õpetaja nimi", "aita mul TalTech kodutööga"])
def test_an_estonian_text_is_told_estonian(text):
    a = analyze(text)
    assert a.determined and "et" in a.langs


@pytest.mark.parametrize("text", [
    "kas uks on lukus", "kas vesi on soe",  # "kas" opens a question; "on" alone is English, French and Polish too
    "õpetaja nimi on Mari", "võtmed ja sõrmus", "müüa on vana jalgratas",  # õ, üü beside a shared word or twice
    "lapsed mängivad ja laulavad", "külalised on lahkunud",  # -vad, -nud
])
def test_a_short_estonian_text_is_told_estonian_alone(text):
    """Short questions had one shared function word ("on", "ja") and were read as English, French and Polish, or as
    German and Dutch: no Estonian stems, no Estonian function words. Estonian's own letters and verb endings beside
    such a word tell the language."""
    a = analyze(text)
    assert a.determined and a.langs == ("et",)


@pytest.mark.parametrize("text", ["see you on Monday", "on Monday", "see meetings", "call me on Sunday",
                                  "toi et moi", "Pierre et Marie", "mis hijos", "veel geld", "nad rzeką",
                                  "voi siete qui", "Kas and Oma went home", "Mina is at school", "ja klar",
                                  "te lo dico", "ma non è vero", "ta książka",
                                  "Wuxuu ka yimid magaalada ka baxsan", "Waxay ka timid Muqdisho, ma aha?",
                                  # a name with õ, "Kas" as a name, Portuguese õ, endings other languages have
                                  "Kas is on leave today",
                                  "milhões de ações", "as opções são boas", "she speaks on Monday",
                                  "me gusta la actitud de Ortega", "Rashid said on Monday"])
def test_old_languages_do_not_turn_estonian(text):
    assert "et" not in analyze(text).langs


@pytest.mark.parametrize("text", ["Tõnu called", "Jõgeva weather tomorrow"])
def test_one_word_with_õ_does_not_decide(text):
    """A name as often as not: the text stays of no known language (stemmed in English, and in Estonian for the õ)."""
    a = analyze(text)
    assert not a.determined and "en" in a.langs


@needs_estonian
@pytest.mark.xfail(strict=True, reason="known limit: a text whose only function word is one other languages have "
                   "(mis: Spanish; on: English, French, Polish; ja: German, Dutch) and that has no õ, üü or verb "
                   "ending of Estonian is not told Estonian, and gets no Estonian stems or first forms")
@pytest.mark.parametrize("query, fact", [
    ("mis lapsega juhtus", ("Liis has a cold and stays home this week.", "child, laps")),
    ("millal on lasteaed kinni", ("Lasteaias on reedel pidu.", "")),  # the question is told, the fact is not
])
def test_a_text_with_one_shared_function_word_is_not_told_estonian(store, query, fact):
    store.add_fact(fact[0], tags=fact[1])
    store.add_fact(CAR[0], tags=CAR[1])
    assert _found(store, query)[:1] == [fact[0]]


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
def test_a_case_form_recalls_the_fact_with_the_first_form(store):
    """In 0.36.0 "trahvi" met "trahv" only as a word of the same root, which ranks a fact and never recalls it (the
    test here was "the stem vowel alone recalls nothing"). The first form of a case form is the word itself."""
    store.add_fact("See trahv on minu arvates liiga suur.")
    store.add_fact(CAR[0], tags=CAR[1])
    assert _recalled(store, "miks ma selle trahvi sain") == ["See trahv on minu arvates liiga suur."]


@needs_estonian
def test_the_estonian_root_is_built_in_estonian_text_only():
    assert not any(w.roots for w in analyze("the pasta and the pizza were cold").words if w.root_lang == "et")
    assert all(w.root_lang != "et" for w in analyze("la pasta era fredda").words)
    # the stem without its vowel, and the mark of the first form "trahvi" may be a case form of
    assert [sorted(w.roots) for w in analyze("kas ma olen trahvi saanud").words if w.text == "trahvi"] == [
        ["et=:trahv", "trahv"]]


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

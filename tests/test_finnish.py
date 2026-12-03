"""Finnish (0.36.0, with Estonian): Snowball's Finnish stemmer, Finnish function words and the language told by them,
words whose letters folding drops told by their written form, Finnish negation read by the language of the text.
Measured on FLORES-200 and UD Finnish-TDT by tools/et_fi_probe.py (thresholds: results/2026-12-et-fi/README.md)."""

from __future__ import annotations

import pytest

pytest.importorskip("numpy")
pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic.retrieval import FactRetriever
from hermes_plugin_holographic.store import MemoryStore
from hermes_plugin_holographic.text import STOPWORDS, analyze, merge_loss

DIM = 512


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


# -- the language ----------------------------------------------------------------------------------------------------
# Before 0.36.0 Finnish text was read as Portuguese, Polish, English or French by the few function words it shares
# with them ("ja", "on", "se") and stemmed in those languages: its keys met nothing.

@pytest.mark.parametrize("text", [
    "Matti asuu Helsingissä ja hänen tyttärensä käy koulua Espoossa.",
    "Hän on töissä pankissa, mutta ei pidä työstään.",
    "Se oli hyvä kirja, ja me luimme sen yhdessä.",
    "Missä on autoni?",
    "Milloin on Liisan syntymäpäivä?",
    "Äitini nimi on Liisa.",
    "Minulla on huomenna hammaslääkäri.",
    "Mikä on opettajan nimi?",
    # 0.36.1: no ä or ö and no function word, told by a word that stays a word ("huomenna", "paljon": _VOTE_ONLY)
    "Tuletko huomenna?", "Kiitos paljon!", "Soitan sitten kotona.",
    # ... and two different words Finnish shares with other languages, where none of those has as many
    "Ei se löydy.", "Se ei ole totta.",
    # beside a Turkish word ("en", "ne", "sen") ö still counts in a shape Turkish does not write
    "En syö lihaa.", "Sen työ on tärkeää.",
])
def test_finnish_text_is_finnish(text):
    assert analyze(text).langs == ("fi",)


def test_the_words_that_tell_finnish_stay_words():
    """"huomenna" (tomorrow) tells the language and is still what the question asks about."""
    a = analyze("Tuletko huomenna?")
    assert a.langs == ("fi",) and not any(w.stop for w in a.words)


@pytest.mark.parametrize("text", [
    # Finnish function words that are words of languages read before it
    "He is on time.", "call me Leon", "see you on Monday", "Te quiero mucho", "ja genau, morgen", "Leon en Irma",
    "il ne vient pas", "la silla está rota",
    # words of other languages that a Finnish function word becomes once folding drops its ä or ö: "nämä" / "nama",
    # "täksi" / "taksi", "tätä" / "tata", "sillä" / "silla"; and Finnish names that are function words with the marks
    # ("Mika" / "mikä", "Milla" / "millä")
    "nama saya Budi", "mille grazie", "taksi nerede", "tata jest w domu", "Mika and Milla are coming tomorrow",
    # ö and y are Turkish letters too ("söyledi"), ä and ö German ones; "se", "en", "te", "et" French, Spanish and
    # Afrikaans words (FLORES sentences and four-word spans an earlier draft read as Finnish)
    "Björn is on time", "Ne zaman döneceksin?",
    "Televizyon haberleri santralden yükselen beyaz dumanı gösteriyor.",
    "Polisleri, 150 metre ileride bulunan siyah Oldsmobile Intrigue marka arabasına yönlendirdi.",
    "se westelike en noordelike", "te laat en slaag", "touristique en Afrique et", "se réunir en fonction",
    # 0.36.1: Turkish questions with "ne" (what), "sen" (you), "en" (most) and a word with ö, but none of ı ş ğ ç ü
    "Ne söyledi?", "Sen ne söyledin?", "Ne önerirsin?", "En önemli konu ne?", "Ne göndereyim?", "Köpek ne yedi?",
    # German "ja" beside words with ö and ä; a painter's name that is a Finnish word ("monet", many)
    "Ja, schöne Mädchen", "Claude Monet et Renoir",
])
def test_text_of_another_language_is_not_finnish(text):
    assert "fi" not in analyze(text).langs


@pytest.mark.parametrize("text", [
    "Ta on kõik ära teinud ja ei taha rohkem.",
    "See ei ole hüvastijätt. See on ühe peatüki lõpp ja teise algus.",
    # ä is Estonian too: "päev", "suurepärane" are no Finnish words beside Estonian ones ("mis", "ja")
    "Mängud algasid ilusa ilmaga kell 10:00 ja peale keskhommikust uduvihma, mis kiiresti selgines, oli see "
    "suurepärane päev ragbi-7 jaoks.",
])
def test_estonian_text_is_not_finnish(text):
    """õ and ü are no Finnish letters: Estonian text that shares "on", "ja", "ei ole" with Finnish stays Estonian."""
    assert "fi" not in analyze(text).langs


# -- function words -------------------------------------------------------------------------------------------------

def test_finnish_function_words_are_dropped_and_names_are_not():
    a = analyze("Hän sanoi, että Mika ja Milla asuvat Turussa, mutta minä en usko sitä.")
    stops = {w.text for w in a.words if w.stop}
    assert {"han", "etta", "ja", "mutta", "mina", "en", "sita"} <= stops
    # "Mika" and "Milla" are names; their folded forms are "mikä" (what) and "millä" (with what) without the marks
    assert {"mika", "milla", "asuvat", "turussa"}.isdisjoint(stops)


def test_a_word_that_is_a_folded_function_word_stays_a_word_in_finnish():
    """"taksi" (taxi) is "täksi" (into this) without its marks."""
    a = analyze("Taksi tulee kahdeksalta kotiin.")
    assert not next(w for w in a.words if w.text == "taksi").stop


def test_finnish_function_words_that_are_words_elsewhere_are_no_stopwords_for_any_language():
    """STOPWORDS serves checks that do not know the language (the sides of "aka", a Latin word in Chinese text)."""
    for word in ("mika", "milla", "taksi", "nama", "tata", "oli", "tai", "jos", "mille", "silla"):
        assert word not in STOPWORDS, word


# -- word forms -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("fact, query", [
    ("Tyttäreni käy koulua Espoossa.", "Missä koulussa tytär käy?"),
    ("Auto on korjaamolla Vantaalla.", "Missä autoni on?"),
    ("Kissan nimi on Mirri.", "Mikä on kissani nimi?"),
    ("Kirjasto on suljettu maanantaisin.", "Onko kirjastossa auki maanantaina?"),
    ("Hammaslääkäri on torstaina kello 10.", "Milloin menen hammaslääkärille?"),
])
def test_a_finnish_case_form_finds_the_fact(store, fact, query):
    store.add_fact(fact)
    store.add_fact("Mummo sai uuden puhelimen joululahjaksi.")
    store.add_fact("Lapset harrastavat jalkapalloa tiistaisin.")
    assert _found(store, query)[:1] == [fact]


@pytest.mark.parametrize("query", ["Kiitos paljon!", "Hyvää huomenta", "Moi, mitä kuuluu?", "Hei hei"])
def test_finnish_small_talk_recalls_nothing(store, query):
    for fact in ("Matti asuu Helsingissä.", "Kiitos-kortit ovat laatikossa.", "Huomenna on hammaslääkäri."):
        store.add_fact(fact)
    assert _recalled(store, query) == []


# -- negation -------------------------------------------------------------------------------------------------------
# Finnish says "not" with a verb of its own, inflected for the person: "en" (I), "et" (you), "ei", "emme", "ette",
# "eivät". "en" and "et" are French and Spanish words, so they count only in Finnish text; "ne" (they) is no negation
# there, as it is in French.

@pytest.mark.parametrize("keep, copy", [
    # 0.36.1: no ä or ö, no word and no ending that tells Finnish; the verb does ("juon" / "en juo", "juot" / "et juo")
    ("Juon kahvia aamulla.", "En juo kahvia aamulla."),
    ("Juon kahvia", "En juo kahvia"),
    ("En juo kahvia", "Juon kahvia"),
    ("Juot kahvia.", "Et juo kahvia."),
    ("Asun Tampereella.", "En asu Tampereella."),
    ("Luen kirjaa iltaisin.", "En koskaan lue kirjaa iltaisin."),
    ("Pidän kahvista.", "En pidä kahvista."),
    ("Matti juo kahvia.", "Matti ei juo kahvia."),
    ("Liisa asuu Helsingissä.", "Liisa ei asu Helsingissä."),
    ("Lapset käyvät koulua Espoossa.", "Lapset eivät käy koulua Espoossa."),
    ("Me lähdemme huomenna Tampereelle.", "Me emme lähde huomenna Tampereelle."),
    ("Olet oikeassa.", "Et ole oikeassa."),
    ("Syön lihaa.", "En syö lihaa."),
    ("Rakastan jäätelöä.", "En rakasta jäätelöä."),
])
def test_a_finnish_negation_is_a_negation(keep, copy):
    assert merge_loss(keep, copy)["negation"]


def test_finnish_ne_is_no_negation():
    """Finnish by its endings: -vat (they), -ssa (in)."""
    assert not merge_loss("Ne asuvat Oulussa.", "Lapset asuvat Oulussa.")["negation"]


@pytest.mark.parametrize("keep, copy", [
    ("Vivo en Madrid.", "Vivo Madrid."),  # Spanish "en" (in)
    ("En casa Ana come pizza.", "Los niños comen pizza."),  # "come" / "comen" as "juo" / "juon", in text told Spanish
    ("Pierre et Marie", "Pierre Marie"),  # French "et" (and)
    ("Jan en Piet komen morgen.", "Jan en Piet komen."),  # Dutch "en" (and) in both
])
def test_en_and_et_of_other_languages_are_no_negation(keep, copy):
    """Guards of the rule above (they hold without it too): "en" and "et" negate only by the verb's person, and
    only where the pair without the word is told no language."""
    assert not merge_loss(keep, copy)["negation"]


# -- what Snowball's Finnish gets wrong (0.36.1, text._fi_stems) -------------------------------------------------------

def test_a_child_is_not_lapland(store):
    """Snowball read "lapsi" (child) as "lap" + "-si" (your): the stem of "Lapissa" (in Lapland)."""
    store.add_fact("Viime kesänä kävimme Lapissa.")
    store.add_fact("Mummo sai uuden puhelimen joululahjaksi.")
    assert _recalled(store, "Milloin lapsi syntyi?") == []


@pytest.mark.parametrize("fact, query", [
    ("Lapsen syntymäpäivä on toukokuussa.", "Milloin lapsi on syntynyt?"),  # "lapsi" was "lap", "lapsen" is "laps"
    ("Veitsen terä on tylsä.", "Missä veitsi on?"),  # "veitsi" was "veit", "veitsen" is "veits"
    ("Pankin vieressä on hyvä kahvila.", "Missä pankki on?"),  # "pankin" was "pan" + "-kin" (too)
    ("Vanhan pyörän myin eilen.", "Onko se vanha?"),  # "vanhan" was "van" + "-han"
    ("Ihmisten määrä kasvaa täällä.", "Mitä ihmiset tekevät?"),  # "ihmisten" was "ihmist", "ihmiset" is "ihmis"
])
def test_a_finnish_form_snowball_misreads_finds_the_fact(store, fact, query):
    store.add_fact(fact)
    store.add_fact("Mummo sai uuden puhelimen joululahjaksi.")
    store.add_fact("Kirjasto on suljettu maanantaisin.")
    assert _found(store, query)[:1] == [fact]

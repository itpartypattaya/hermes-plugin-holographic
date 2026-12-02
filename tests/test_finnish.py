"""Finnish (0.36.0, with Estonian): Snowball's Finnish stemmer, Finnish function words and the language told by them,
words whose letters folding drops told by their written form, Finnish negation read by the language of the text.
Measured on FLORES-200 and UD Finnish-TDT by tools/et_fi_probe.py (thresholds: results/2026-12-et-fi/README.md)."""

from __future__ import annotations

import pytest

pytest.importorskip("numpy")
snowballstemmer = pytest.importorskip("snowballstemmer")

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
])
def test_finnish_text_is_finnish(text):
    assert analyze(text).langs == ("fi",)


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

_SHORT_UNMARKED = ("known limit: a short Finnish text with no ä or ö and no function word of Finnish's own is not told "
                   "Finnish, so its negation is read by the languages it is told in")


@pytest.mark.parametrize("keep, copy", [
    pytest.param("Juon kahvia aamulla.", "En juo kahvia aamulla.",
                 marks=pytest.mark.xfail(strict=True, reason=_SHORT_UNMARKED)),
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

"""German sentences close to those of PR #261's reviews: what is no lasting preference or decision stays out, and a
plain preference next to it is kept. Reviews by Claude Fable 5.2 and Gemini 4 Neon of 2026-12-25."""

import time

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="german-near-misses")
    yield instance
    instance.shutdown()


@pytest.mark.parametrize("sentence", [
    # A decision that was not taken, or a word that only refers to one.
    "Wir haben uns fast für PostgreSQL entschieden.",
    "Wir haben uns beinahe auf MySQL geeinigt.",
    "Wir haben uns für PostgreSQL fast entschieden.",
    "Wir haben uns für PostgreSQL fast schon entschieden.",
    "Wir haben uns fast schon für PostgreSQL entschieden.",
    "Wir haben uns fast dafür entschieden, das Projekt abzubrechen.",
    "Wir haben fast alles beschlossen, nur der Termin fehlt.",
    "Wir haben wie vereinbart geliefert.",
    "Wir entscheiden uns für nichts.",
    "Wir entscheiden uns für keine der Optionen.",
    "Wir entscheiden uns für gar nichts.",
    # Verbs of a decision in another sense.
    "Wir bleiben weiter dran.",
    "Wir bleiben weiter auf Kurs.",
    "Wir bleiben weiterhin in Kontakt.",
    "Wir bleiben ab heute zu Hause.",
    "Wir nehmen weiter am Kurs teil.",
    "Wir nehmen weiter an der Studie teil und melden uns.",
    "Wir nehmen grundsätzlich an, dass der Kunde zahlt.",
    "Wir nehmen generell zu viel mit.",
    "Wir nehmen grundsätzlich Urlaub im August.",
    "Wir nehmen weiterhin Rücksicht darauf.",
    # More and more often is a trend, as «immer mehr» is.
    "Wir nutzen immer öfter KI im Alltag.",
    "Wir nutzen immer häufiger Docker.",
    "Wir nutzen immer seltener E-Mail.",
    "Wir nutzen immer mal wieder Docker.",
    # «mag» as "feel like": about the moment.
    "Ich mag heute keinen Kaffee.",
    "Ich mag gerade nichts essen.",
    "Ich mag heute lieber Tee.",
    "Ich mag jetzt gehen.",
    "Ich mag grad nicht.",
    "Ich mag im Moment nicht reden.",
    "Ich mag einfach nicht mehr warten.",
    "Ich mag gar nicht mehr warten.",
    "Ich mag nimmer.",
    "Ich mag heut nicht.",
    "Ich mag wirklich nicht mehr.",
    "Ich mag morgen nicht arbeiten.",
    # Replies to the assistant.
    "Ich mag das irgendwie nicht.",
    "Ich mag das so nicht.",
    "Ich mag das nicht so.",
    "Ich mag das hier nicht.",
    "Ich mag das gar nicht mehr.",
    "Ich mag das viel besser.",
    "Ich mag das viel lieber.",
    "Ich mag das schon eher.",
    "Ich mag das am liebsten.",
    "Ich nutze das bereits.",
    "Ich mag sowas nicht.",
    "Ich hasse sowas.",
    "Ich mag so etwas nicht.",
    "Normalerweise nutze ich das.",
    "Eigentlich nutze ich das nicht.",
    "Am liebsten nutze ich es.",
    # A reply with a remark after the comma, not a clause that names the object.
    "Ich mag das, passt gut zusammen.",
    "Ich mag das, bin total zufrieden.",
    "Ich mag das, passt zu den anderen.",
    "Ich mag das, aber es ist zu trocken.",
    "Ich mag das, wie besprochen.",
    "Ich mag diesen Vorschlag, wie gesagt.",
    "Ich mag das, wie schon gesagt.",
    "Ich mag es, wie es ist.",
    "Ich mag das, gut zu wissen.",
    "Ich mag das, ist leicht zu lesen.",
])
def test_german_near_miss_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


# Lost before the fix.
_KEPT_NOW = [
    ("Ich mag es auch, wenn Antworten kurz sind.", "user_pref"),
    ("Ich mag es lieber, wenn Antworten kurz sind.", "user_pref"),
    ("Ich mag es, alleine zu sein.", "user_pref"),
    ("Ich mag es, das selbst zu tun.", "user_pref"),
    ("Ich mag es viel lieber, wenn Antworten kurz sind.", "user_pref"),
    ("Ich mag es schon, wenn Code kommentiert ist.", "user_pref"),
    ("Wir haben fast einstimmig beschlossen, PostgreSQL zu nehmen.", "project"),
    ("Ich mag nicht gern scharfes Essen.", "user_pref"),
]
# Kept before the fix, next to a sentence above: the guards must not take these too.
_STILL_KEPT = [
    ("Ich mag es am liebsten, wenn Antworten kurz sind.", "user_pref"),
    ("Wir haben uns für FastAPI entschieden.", "project"),
    ("Wir haben uns für PostgreSQL in fast allen Projekten entschieden.", "project"),
    ("Wir haben gestern beschlossen, wie vereinbart PostgreSQL zu nehmen.", "project"),
    ("Wir haben wie besprochen beschlossen, PostgreSQL zu nehmen.", "project"),
    ("Wir haben uns fast einstimmig für PostgreSQL entschieden.", "project"),
    ("Wir haben uns beinahe einstimmig auf Go geeinigt.", "project"),
    ("Wir entscheiden uns für PostgreSQL.", "project"),
    ("Wir bleiben weiterhin bei PostgreSQL.", "project"),
    ("Wir bleiben ab sofort beim alten Format.", "project"),
    ("Wir bleiben künftig lieber bei REST.", "project"),
    ("Wir bleiben ab sofort im Backend bei Go.", "project"),
    ("Wir bleiben weiterhin dabei, PostgreSQL zu nutzen.", "project"),
    ("Wir bleiben weiterhin auf Python 3.12.", "project"),
    ("Wir bleiben weiterhin auf dem alten Server.", "project"),
    ("Ich mag einfach nicht gern telefonieren.", "user_pref"),
    ("Wir nehmen künftig PostgreSQL.", "project"),
    ("Wir nehmen grundsätzlich MIT, nicht GPL.", "project"),
    ("Wir nehmen künftig Postgres und geben MySQL auf.", "project"),
    ("Wir nehmen künftig Pull Requests nur mit Tests an.", "project"),
    ("Wir nehmen weiterhin Ansible für alle Server.", "project"),
    ("Wir nutzen immer Docker.", "project"),
    ("Ich mag keinen Kaffee.", "user_pref"),
    ("Ich mag gar keinen Kaffee.", "user_pref"),
    ("Ich nutze jetzt Neovim.", "user_pref"),
    ("Ich mag gerade Linien und klare Formen.", "user_pref"),
    ("Ich nutze das Tool täglich.", "user_pref"),
    ("Normalerweise nutze ich das Terminal.", "user_pref"),
    ("Am liebsten nutze ich diese Tastatur.", "user_pref"),
    ("Normalerweise nutze ich das, was im Team üblich ist.", "user_pref"),
    ("Ich nutze einfach nicht gern Windows.", "user_pref"),
    ("Ich mag es eher, wenn Antworten kurz sind.", "user_pref"),
    ("Ich mag es so, dass jede Funktion einen Docstring hat.", "user_pref"),
    ("Ich mag es, früh aufzustehen.", "user_pref"),
    ("Ich liebe es, neue Tools auszuprobieren.", "user_pref"),
    ("Ich mag es, anderen zuzuhören.", "user_pref"),
    ("Ich mag es, morgens zu programmieren und abends zu lesen.", "user_pref"),
    ("Ich mag es, wie Python Fehler anzeigt.", "user_pref"),
    ("Ich mag es, zu den Fragen Beispiele zu geben.", "user_pref"),
    ("Ich hasse es, alles durcheinanderzubringen.", "user_pref"),
    ("Ich mag es gar nicht mehr, wenn Meetings zu lang sind.", "user_pref"),
]


@pytest.mark.parametrize("sentence,category", _KEPT_NOW + _STILL_KEPT)
def test_german_preference_or_decision_next_to_a_near_miss_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert [(f["content"], f["category"]) for f in provider._store.list_facts(limit=10)] == [(sentence, category)]


@pytest.mark.parametrize("text", [
    ("Ich mag es, " + "zu" * 450)[:900],
    "Ich mag das" + " so sehr" * 22 + " x",
    "Ich mag es" + " so sehr" * 22 + " x",
    "Normalerweise nutze ich das" + " so sehr" * 22 + " x",
], ids=["letters", "words", "words before a clause", "adverb first"])
def test_german_patterns_read_a_repeated_word_in_time(text):
    """A run of letters took cubic time (seconds for 900), and with «so sehr» listed next to «so» and «sehr» a run of
    words exponential time (seconds for 22 of them). Each takes about a millisecond; the limit leaves room for a
    loaded machine."""
    import hermes_plugin_holographic as plugin
    start = time.perf_counter()
    for pattern in (plugin._RE_REACTION, *plugin._DE_EXTRACT):
        pattern.search(text)
    assert time.perf_counter() - start < 0.3

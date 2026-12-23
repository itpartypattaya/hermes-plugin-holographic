"""German preferences and decisions follow the existing opt-in extraction path."""

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="german-extraction")
    yield instance
    instance.shutdown()


@pytest.mark.parametrize("sentence,category", [
    ("Ich bevorzuge kurze, präzise Antworten.", "user_pref"),
    ("Ich präferiere dunkle Themen im Dashboard.", "user_pref"),
    ("Ich nutze Linux auf meinem Arbeitsrechner.", "user_pref"),
    ("Ich benutze eigentlich immer die Matrix-Bridge für Cron-Jobs.", "user_pref"),
    ("Ich verwende PostgreSQL für neue Projekte.", "user_pref"),
    ("Ich mag grünen Tee ohne Zucker.", "user_pref"),
    ("Ich liebe die Berge im Herbst.", "user_pref"),
    ("Ich hasse Aufschieberitis.", "user_pref"),
    # A lasting dislike: negation before the object and at the end of the clause.
    ("Ich mag keinen Kaffee.", "user_pref"),
    ("Ich nutze nie Windows auf dem Server.", "user_pref"),
    ("Ich verwende kein WhatsApp beruflich.", "user_pref"),
    ("Ich mag Kaffee nicht.", "user_pref"),
    ("Ich nutze Windows nicht mehr.", "user_pref"),
    # Adverb first, the verb second.
    ("Normalerweise nutze ich Vim im Terminal.", "user_pref"),
    ("Am liebsten arbeite ich mit Ansible.", "user_pref"),
    ("In der Regel verwende ich Debian statt Ubuntu.", "user_pref"),
    ("Ich arbeite immer mit tmux.", "user_pref"),
    # A preference named by its favourite or preferred tool.
    ("Mein bevorzugtes Werkzeug ist Neovim.", "user_pref"),
    ("Meine Lieblingssprache ist Go.", "user_pref"),
    # A colon names the object and goes on, as "I prefer this format: JSON" does in English.
    ("Ich bevorzuge dieses Format: JSON mit zwei Leerzeichen.", "user_pref"),
    # Decisions of the group or the project.
    ("Wir haben beschlossen, SQLite für das Projekt zu behalten.", "project"),
    ("Wir haben uns für PostgreSQL als Datenbank entschieden.", "project"),
    ("Wir haben uns gegen einen Wechsel auf MySQL entschieden.", "project"),
    ("Wir haben vereinbart, jede Änderung zu dokumentieren.", "project"),
    ("Wir entscheiden uns für Ansible als Konfigurationswerkzeug.", "project"),
    ("Wir nutzen künftig Proxmox Backup Server für alle Clients.", "project"),
    ("Wir setzen ab sofort auf OPNsense.", "project"),
    ("Im Projekt nutzen wir Ceph für den Speicher.", "project"),
    ("Das Projekt nutzt MODX als CMS.", "project"),
    ("Die Regel im Projekt ist: keine Secrets im Repository.", "project"),
    ("WIR HABEN BESCHLOSSEN, DIE BACKUPS ZU VERSCHLÜSSELN.", "project"),
])
def test_german_sentence_is_stored_verbatim_with_its_category(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]
    assert facts[0]["trust_score"] == pytest.approx(0.4)


@pytest.mark.parametrize("sentence", [
    # A question, with and without a question mark.
    "Ich bevorzuge kurze Antworten?",
    "Bevorzuge ich dunkle Themen im Dashboard",
    "Ich nutze was für ein Werkzeug",
    # A condition or a quote, not the person's own statement.
    "Wenn ich dunkle Themen bevorzuge, stelle ich sie ein.",
    "Wenn wir beschlossen haben zu warten, ändert sich nichts.",
    "Marco sagt, ich bevorzuge dunkle Themen.",
    "Er bevorzugt dunkle Themen im Dashboard.",
    # A one-off intent, as "I want / need" in English.
    "Ich will die dunkle Darstellung ausprobieren.",
    "Ich brauche ein neues Werkzeug für die Logs.",
    "Ich möchte kurz etwas fragen.",
    # An instruction to the assistant behind the verb.
    "Ich bevorzuge, dass du das gleich prüfst.",
    "Ich mag, wie du die Ergebnisse erklärst.",
    "Ich mag es, wenn die Antworten kurz sind.",
    # The bare "Ich arbeite mit …" is no preference of its own.
    "Ich arbeite mit Marco an dem Projekt.",
    # Personal facts that name no preference.
    "Mein Name ist Marco Gabriel.",
    "Meine E-Mail-Adresse ist alt.",
    # A reply to the assistant states nothing on its own.
    "Ich mag das sehr.",
    "Ich mag diesen Vorschlag, danke.",
    "Ich nutze es ab jetzt.",
    "Ich mag das, das ist gut.",
    # A one-off decision of the person, as "j'ai décidé" in French and "I decided" in English.
    "Ich habe beschlossen, morgen früher anzufangen.",
    # A reply to the assistant's proposal, no decision anyone could recall later.
    "Wir haben uns dafür entschieden.",
    "Wir haben uns für das entschieden.",
    "Wir nutzen das Plugin nur kurz.",
    # A transcript of the assistant's own words.
    "Ich bevorzuge es, wenn du die Datei prüfst.",
    # Unsafe content stays screened out.
    "Ich nutze den Schlüssel sk-proj-abcdef1234567890 für die API.",
])
def test_german_question_reaction_intent_or_unsafe_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


def test_german_extraction_stays_opt_in(tmp_path):
    instance = HolographicMemoryProvider(config={"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64})
    instance.initialize(session_id="no-auto-extract")
    try:
        instance.on_session_end([{"role": "user", "content": "Ich bevorzuge kurze, präzise Antworten."}])
        assert instance._store.list_facts(limit=10) == []
    finally:
        instance.shutdown()


@pytest.mark.parametrize("sentence", [
    "Ich mag das sehr.",
    "Ich mag diesen Vorschlag, danke.",
    "Ich nutze es ab jetzt.",
    "Ich mag es.",
])
def test_german_reply_to_the_assistant_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


def test_german_reply_followed_by_a_preference_keeps_the_sentence(provider):
    """'Ich mag das, ich bevorzuge grünen Tee': the reply is taken out and what is left still states a
    preference, so the sentence is stored, as "I like that, I always use tabs" is in English."""
    sentence = "Ich mag das, ich bevorzuge grünen Tee."
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert [(f["content"], f["category"]) for f in provider._store.list_facts(limit=10)] == [(sentence, "user_pref")]


def test_german_conditional_in_the_middle_is_still_stored(provider):
    """Known limit, documented in the README: only a sentence that opens with "wenn" is left out. A condition
    later in the sentence is not seen, as in English ("We decided to leave if the weather allows")."""
    sentence = "Wir haben beschlossen zu warten, wenn die Messe ausbleibt."
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert [(f["content"], f["category"]) for f in provider._store.list_facts(limit=10)] == [(sentence, "project")]

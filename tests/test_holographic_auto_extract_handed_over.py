"""Text handed over to work on, or quoted from somebody else, is not the person's own statement, in every language
auto_extract reads: what follows "Traduis cet e-mail :" or "El cliente escribió:" was stored as the person's preference."""

import time
import unicodedata

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider

FR, ES, EN, UK = ("Je préfère le thé vert.", "Prefiero el té verde.", "I prefer green tea.", "Я завжди п'ю зелений чай.")
RU = "Я предпочитаю зелёный чай."


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="handed-over")
    yield instance
    instance.shutdown()


def _stored(provider, *messages):
    provider.on_session_end([{"role": "user", "content": message} for message in messages])
    return sorted(fact["content"] for fact in provider._store.list_facts(limit=50))


@pytest.mark.parametrize("opening,sentence", [
    # French
    ("Traduis cet e-mail :", FR),
    ("Traduisez en anglais :", FR),
    ("Peux-tu traduire ce message :", FR),
    ("S'il te plaît, traduis ceci :", FR),
    ("Reformule ce paragraphe :", FR),
    ("Réécris ce texte :", FR),
    ("Résume cet article :", FR),
    ("Corrige ce texte :", FR),
    ("Corrige les fautes :", FR),
    ("Réponds à ce message :", FR),
    ("Le client a écrit :", FR),
    ("Le client m'a écrit :", FR),
    ("Les voisins ont écrit :", FR),
    ("Mon collègue écrit :", FR),
    ("Elle m'écrit :", FR),
    ("Paul a envoyé :", FR),
    ("Le client a ecrit :", FR),
    # Spanish
    ("Traduce este correo:", ES),
    ("Tradúceme esto al inglés:", ES),
    ("¿Puedes traducir este mensaje?:", ES),
    ("Por favor, traduce este correo:", ES),
    ("Reescribe este párrafo:", ES),
    ("Resume este artículo:", ES),
    ("Corrige este texto:", ES),
    ("Responde a este mensaje:", ES),
    ("El cliente escribió:", ES),
    ("El cliente escribio:", ES),
    ("El cliente escribe:", ES),
    ("Mi jefe me ha escrito:", ES),
    ("Los vecinos escribieron:", ES),
    ("Ana envió:", ES),
    # German: its own sentences are not extracted yet, so the text handed over is an English one
    ("Übersetze diese E-Mail:", EN),
    ("Uebersetze bitte:", EN),
    ("Übersetzen Sie diesen Text:", EN),
    ("Bitte übersetze das ins Deutsche:", EN),
    ("Kannst du diese E-Mail übersetzen:", EN),
    ("Fasse diesen Text zusammen:", EN),
    ("Formuliere diesen Absatz um:", EN),
    ("Korrigiere diesen Text:", EN),
    ("Antworte auf diese E-Mail:", EN),
    ("Der Kunde schrieb:", EN),
    ("Der Kunde schreibt:", EN),
    ("Der Kunde hat mir geschrieben:", EN),
    ("Meine Kollegin hat geschickt:", EN),
    # Ukrainian: the past tense ends otherwise than in Russian
    ("Клієнт написав:", UK),
    ("Клієнтка написала:", UK),
    ("Замовник надіслав:", UK),
    # a greeting before the request
    ("Bonjour, traduis ce texte :", FR),
    ("Salut ! Peux-tu traduire ce message :", FR),
    ("Hola, traduce este correo:", ES),
    ("Hallo Nora, übersetze diese E-Mail:", EN),
    ("Hi, translate this email:", EN),
    ("Hello! Could you please translate this:", EN),
    ("Привет, переведи это письмо:", RU),
    ("Привіт, переклади цей лист:", UK),
    # when, or to whom, somebody wrote
    ("Le client nous a écrit hier :", FR),
    ("Paul a écrit ce matin :", FR),
    ("El cliente escribió ayer:", ES),
    ("Mi jefe me ha escrito esta mañana:", ES),
    ("Der Kunde schrieb mir gestern:", EN),
    ("The customer wrote yesterday:", EN),
    ("The customer wrote to me this morning:", EN),
    ("Клиент написал мне вчера:", RU),
    ("Клієнт написав мені сьогодні:", UK),
    ("Клієнт пише:", UK),
    ("Клієнт написав учора:", UK),
    ("The customer wrote the following:", EN),
    ("Le client a écrit hier à 10h :", FR),
    ("Le client a écrit la semaine dernière :", FR),
    ("Der Kunde schrieb gestern um 10 Uhr:", EN),
    # the person wrote first, somebody else answered
    ("J'ai écrit au client et il a écrit :", FR),
    ("Я написал клиенту, а он написал:", RU),
    ("I think she wrote:", EN),
    # the usual polite forms
    ("Peux-tu me traduire ce message :", FR),
    ("Est-ce que tu peux traduire ce texte :", FR),
    ("Corrige-moi ce texte :", FR),
    ("Corrígeme este texto:", ES),
    ("Resúmeme este artículo:", ES),
    ("Korrigiere bitte diesen Text:", EN),
    ("Please, translate this:", EN),
    ("Good morning, translate this:", EN),
    ("Зоя, переведи это письмо:", RU),
    ("Зоя, привет! Переведи это письмо:", RU),
    ("Доброго дня, переклади цей лист:", UK),
])
def test_what_follows_a_handover_is_not_the_persons(provider, opening, sentence):
    assert _stored(provider, f"{opening}\n{sentence}") == []


def test_what_was_said_before_the_handover_is_kept(provider):
    assert _stored(provider, f"{FR}\nTraduis cet e-mail :\nJ'adore le café noir.") == [FR]


@pytest.mark.parametrize("request_and_text,sentence", [
    ("Translate this: Hello there. " + EN, "I prefer black coffee."),
    ("Please, translate this: Hello there. " + EN, "I prefer black coffee."),
    ("¿Puedes traducir este mensaje?: Hola. " + ES, "Prefiero el café solo."),
    ("Hi, please rewrite this email: Hello there. " + EN, "I prefer black coffee."),
    ("Fix this text: Hello there. " + EN, "I prefer black coffee."),
    ("Привет! Переведи: Всем привет. " + RU, "Я предпочитаю чёрный кофе."),
    ("Traduis : Bonjour à tous. " + FR, "J'adore le café noir."),
    ("Traduce: Hola a todos. " + ES, "Prefiero el café solo."),
    ("Übersetze: Hallo zusammen. " + EN, "I prefer black coffee."),
])
def test_a_text_on_the_line_of_the_request_ends_with_that_line(provider, request_and_text, sentence):
    # as «Переведи: …» is read: the next line is the person's again
    assert _stored(provider, f"{request_and_text}\n{sentence}") == [sentence]


@pytest.mark.parametrize("message,kept", [
    ("I prefer black coffee.\nTranslate this: Hello there. " + EN, "I prefer black coffee."),
    ("Я люблю чёрный кофе.\nПереведи: Всем привет. " + RU, "Я люблю чёрный кофе."),
    ("J'adore le café noir.\nTraduis : Bonjour à tous. " + FR, "J'adore le café noir."),
])
def test_a_request_is_found_on_any_line(provider, message, kept):
    assert _stored(provider, message) == [kept]


def test_a_handover_written_in_parts_is_the_same_handover(provider):
    # macOS writes «é» as «e» and an accent
    assert _stored(provider, unicodedata.normalize("NFD", f"Le client a écrit :\n{FR}")) == []
    assert _stored(provider, unicodedata.normalize("NFD", f"Résume : Bonjour à tous. {FR}")) == []


@pytest.mark.parametrize("opening,sentence", [
    ("Retiens :", FR),
    ("Note bien :", FR),
    ("Mes préférences :", FR),
    ("Résumé :", FR),  # a heading, not «résume»
    ("J'ai écrit :", FR),
    ("Je t'ai déjà écrit :", FR),
    ("Par écrit :", FR),
    ("Dans nos règles il est écrit :", FR),
    ("Corrige ta mémoire :", FR),
    ("Recuerda:", ES),
    ("Toma nota:", ES),
    ("Resumen:", ES),
    ("Mejora:", ES),
    ("Escribe:", ES),
    ("Corrige tu memoria:", ES),
    ("Merke dir:", EN),
    ("Notiere:", EN),
    ("Zusammenfassung:", EN),
    ("Übersetzung:", EN),
    ("Ich schrieb:", EN),
    ("Ich habe geschrieben:", EN),
    ("Korrigiere deine Notizen:", EN),
    ("Запам'ятай:", UK),
    ("Bonjour, retiens ceci :", FR),
    ("J'ai écrit hier :", FR),
    ("Escribí ayer:", ES),
    ("Ich schrieb gestern:", EN),
    ("I wrote yesterday:", EN),
    ("Я написал вчера:", RU),
    ("The client wrote and I answered:", EN),
    ("I wrote:", EN),
    ("Я вчера написал:", RU),
    ("Я щойно написав:", UK),
    ("Comme écrit :", FR),
    ("J'avais écrit :", FR),
    ("J'ai aussi déjà écrit :", FR),
    ("Le client et moi avons écrit :", FR),
    ("Wie ich gestern schrieb:", EN),
    ("Ahora escribe:", ES),
    # a correction of the memory or a wish about the answers, not a text
    ("Corrige la mémoire :", FR),
    ("Corrige la memoria:", ES),
    ("Améliore les réponses :", FR),
    ("Mejora las respuestas:", ES),
    ("Revisa la configuración:", ES),
    ("Résume nos décisions :", FR),
    ("Kannst du deine Notizen korrigieren:", EN),
    ("Hi, remember this:", EN),
])
def test_the_persons_own_words_after_a_colon_are_kept(provider, opening, sentence):
    assert _stored(provider, f"{opening}\n{sentence}") == [sentence]


@pytest.mark.parametrize("message", [
    "Fix the config: the project uses port 8080.",  # what to fix, in the person's own words
    "Improve the plan: we decided to use Go.",
    "Rewrite the plan: we decided to use Go.",
    "Fix the message format: we decided to use JSON.",
    "Translate my messages into Spanish from now on: I prefer formal Spanish.",
    "Shorten your answers: I prefer three sentences at most.",
    "Summarize our decisions so far: we decided to use Go and we chose Postgres.",
])
def test_a_task_that_names_a_decision_keeps_it(provider, message):
    assert _stored(provider, message) == [message]


def _seconds(provider, text):
    started = time.perf_counter()
    provider.on_session_end([{"role": "user", "content": text}])
    return time.perf_counter() - started


@pytest.mark.parametrize("opening", ["Hello", "Hi,", "Hola, ", "Зоя,", "Bonjour Paul"])
def test_a_long_run_of_spaces_is_read_in_linear_time(provider, opening):
    # "Hello", 16,000 spaces and a word took seven seconds in a draft of the greeting (review by Fable and Codex)
    assert _seconds(provider, opening + " " * 16_000 + "x") < 1.0


@pytest.mark.parametrize("line", [
    "Kannst du " + "übersetzen und " * 12 + ":\n",  # nearly a handover, line after line
    "der Kunde hat " * 14 + ":\n",
    "le client a " * 16 + ":\n",
    "wrote to me " * 16 + ":\n",
])
def test_a_long_paste_of_near_handovers_is_read_in_linear_time(provider, line):
    size = 200_000 // len(line)
    _seconds(provider, line * 10)  # warm up
    short, long = _seconds(provider, line * (size // 4)), _seconds(provider, line * size)
    assert long < max(short * 12, 1.0), (short, long)  # four times the text: quadratic would be sixteen

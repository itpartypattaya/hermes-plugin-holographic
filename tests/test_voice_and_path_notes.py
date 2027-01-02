"""A spoken message recalls and is remembered like the same words typed.

Reported from a live deployment (0.63.0): 27 questions typed brought 19 facts, the same questions sent as voice
messages 3. Hermes quotes what it heard and writes where the recording lies under it (gateway/run_inbound_media.py
``audio_marker``), and recall searched with that path too: its words are in no fact, so the person's own fell under
the share of words a fact must cover. The note is not always last: Hermes puts it in front of a caption, and one after
another for several recordings (gateway/run_inbound_transcription.py ``_enrich_message_with_transcription``). A photo's
``[Image attached at: <path>]`` (agent/image_routing.py) and a recording nobody could transcribe cost the same facts.

Requirement: what selects facts, what is compared with prefetch_skip_phrases and what is remembered is what the person
said or typed, without Hermes' quotes and without the line that names a file. The note formats are copied from
hermes-agent v1.1.3."""

from __future__ import annotations

import json
import time

import pytest

pytest.importorskip("numpy")
pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic import HolographicMemoryProvider, _own_words, _person_speech

FACTS = {
    "dentist": ("Lena's dentist appointment is on Tuesday at ten at the Pratumnak clinic", ["Lena"]),
    "maintainer": ("Leon maintains the holographic memory provider for Hermes Agent", ["Leon", "Hermes Agent"]),
    "cron_cache": ("The weekly cron job that cleans the photo cache is scheduled every Monday", []),
    "weather": ("The weather forecast for Pattaya comes from the Thai Meteorological Department", []),
}
QUESTIONS = {
    "maintainer": "Who maintains the holographic provider?",
    "weather": "What does the weather forecast for Pattaya come from?",
    "cron_cache": "When does the cron job clean the photo cache?",
}
CLIP = "/opt/data/cache/audio/aud_3c4d5e6f7a8b.ogg"
CLIP_2 = "/opt/data/cache/audio/aud_9f8e7d6c5b4a.ogg"
DOCUMENT = "/opt/data/cache/documents/doc_1a2b3c4d5e6f_report.pdf"
PHOTO = "/opt/data/cache/images/img_3c4d5e6f7a8b.jpg"


def voice(words: str, path: str = CLIP) -> str:
    return f'"{words}"\n[User sent audio: {path}]'


@pytest.fixture
def make(tmp_path):
    made = []

    def _make(session=None, **config):
        provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / f"m{len(made)}.db"), "hrr_dim": 1024,
                                                     **config})
        provider.initialize(session_id="s0", **(session or {}))
        made.append(provider)
        return provider

    yield _make
    for provider in made:
        provider.shutdown()


@pytest.fixture
def recalled(make):
    provider = make()
    back = {}
    for key, (text, entities) in FACTS.items():
        added = json.loads(provider.handle_tool_call("fact_store", {"action": "add", "content": text,
                                                                    "entities": entities}))
        back[added["fact_id"]] = key
    turn = iter(range(10**6))

    def _recalled(message, author=""):
        provider.on_session_switch(f"t{next(turn)}", reset=True)  # a fresh session: nothing held back as a repeat
        if author:
            provider.on_turn_start(1, "", author_id="101", author_name=author)
        block = provider.prefetch(message)
        return {back[int(line.split()[1][1:])] for line in block.splitlines()[1:]} if block else set()

    return _recalled


NOTES = {
    "voice": lambda q: voice(q),
    "voice, then a caption": lambda q: voice("Hi there") + f"\n\n{q}",
    "two recordings": lambda q: voice(q) + "\n\n" + voice("Thanks a lot", CLIP_2),
    "the second recording asks": lambda q: voice("Hi there") + "\n\n" + voice(q, CLIP_2),
    "voice under a quote": lambda q: f'[Replying to: "Weekly notes about the garden"]\n\n{voice(q)}',
    "a Windows path with a space": lambda q: voice(q, r"C:\Users\Jo Doe\AppData\Local\hermes\cache\audio\aud_3c4d.ogg"),
    "queued text, then voice": lambda q: f"{q}\n\n" + voice("Thanks a lot"),
    "photo": lambda q: f"{q}\n\n[Image attached at: {PHOTO}]",
    "two photos": lambda q: f"{q}\n\n[Image attached at: {PHOTO}]\n[Image attached: https://img.example/a/b/c.png]",
    "a document beside it": lambda q: f"{q}\n\n[document 'report [v2].pdf' saved at: {DOCUMENT}]",
    "reply to a photo": lambda q: f"{q}\n\n[Replied-to image 'photo.jpg' saved at: {PHOTO}]",
    "reply to a photo out of reach": lambda q: f"{q}\n\n[Replied-to image 'photo.jpg' unavailable in this sandbox]",
    "voice on Discord": lambda q: ("[Triggering message id: `132` — use as `message_id` for reply/react/pin via the "
                                   f"discord tools.]\n\n{voice(q)}"),
    "queued photo": lambda q: f"{q}\n[User sent an image: {PHOTO}]",
    "transcription off": lambda q: f"[The user sent a voice message: {CLIP} (duration: 0:05)]\n\n{q}",
    "transcription failed": lambda q: ("[voice message could not be transcribed automatically; the audio is "
                                       f"available at: {CLIP}]\n\n{q}"),
    "no words heard": lambda q: ("[The user sent a voice message but it came through empty or inaudible — "
                                 "speech-to-text returned no words. Do not guess at the content; ask the user to "
                                 "resend or type it out.]\n[The user sent that recording; it is saved at: "
                                 f"{CLIP}]\n\n{q}"),
}


@pytest.mark.parametrize("fact", QUESTIONS)
@pytest.mark.parametrize("wrap", NOTES.values(), ids=NOTES)
def test_a_note_with_a_file_costs_no_fact(recalled, wrap, fact):
    question = QUESTIONS[fact]
    assert recalled(question) == {fact}
    assert recalled(wrap(question)) == {fact}


@pytest.mark.parametrize("message", [
    "[Leon] " + voice("When is Lena's dentist appointment?"),  # a recording transcribed while it waited its turn
    voice("When is Lena's dentist appointment?") + "\n\n[Leon] ",
    voice("When is Lena's dentist appointment?") + "\n\n[Leon]",
], ids=["label first", "label last", "label last, trimmed"])
def test_the_speakers_name_in_a_shared_chat_does_not_select_their_facts(recalled, message):
    assert recalled(message, author="Leon") == {"dentist"}


@pytest.mark.parametrize("words", ["go", "Go."])
def test_a_spoken_approval_is_an_approval(make, words):
    """Without the file but with Hermes' quotes, "go" was no longer the phrase on the list."""
    fact = "The compiler is written in Go."
    asked, listed = make(), make(prefetch_skip_phrases=["go"])
    for provider in (asked, listed):
        provider.handle_tool_call("fact_store", {"action": "add", "content": fact})
    assert fact in asked.prefetch(voice(words))
    assert listed.prefetch(voice(words)) == ""


@pytest.mark.parametrize("message", [
    "Who maintains the [User sent audio: /a/b.ogg] provider?",
    "[User sent audio: /a/b.ogg] Who maintains the provider? [Hermes]",
    "see this\n[Image attached: /a/b.png] who maintains it? [v2]",
    "Log\n[Image attached: pending] [retry]\nEnd",
    "Log\n[Image attached: pending]\nEnd",
    'He wrote "fine"\nWho maintains the provider?',
    '"Who maintains the provider?"',
    "[document 'x'] saved at: /a/b.pdf",
    "Log\n[The user sent an image but I refused]\nEnd",
    "Log\n[voice message could not be transcribed by our tool]\nEnd",
    "Log\n[voice message could not be transcribed automatically; retry tomorrow]\nEnd",
    "[Triggering message id: 123]\n\nplease check",
    '"go"\n[User sent audio: pending]',
])
def test_what_only_resembles_a_note_stays_the_persons(message):
    assert _own_words(message) == message
    assert _person_speech(message) == message


REPLIED = ("[Replied-to audio 'voice_12.ogg' saved at: {}] [Any transcript quoted above is that replied-to voice note, "
           "not this message.]")
NOWHERE = "unavailable in this sandbox"
REPLIED_NOWHERE = REPLIED.replace("saved at: {}", NOWHERE)
UNHEARD = f"[voice message could not be transcribed automatically; the audio is {NOWHERE}]"
INAUDIBLE = ("[The user sent a voice message but it came through empty or inaudible — speech-to-text returned no words. Do "
             "not guess at the content; ask the user to resend or type it out.]")
NO_WORDS = "[voice message could not be transcribed]"


@pytest.mark.parametrize("message, words", [
    (voice("go"), "go"),
    (voice('She said "yes"\nand left'), 'She said "yes"\nand left'),
    (voice("one") + "\n\n" + voice("two", CLIP_2) + "\n\nthree", "one\n\ntwo\n\nthree"),
    ('"OK"\n\n' + voice("go"), '"OK"\n\ngo'),  # a typed quote, then a queued recording
    ('"Done" means merged.\n\n' + voice("go"), '"Done" means merged.\n\ngo'),
    ("OK\n\n" + voice("go"), "OK\n\ngo"),
    ("[User message]\n" + voice("go") + "\n\n[Internal notification, not user input]\nDone",
     "[User message]\ngo\n\n[Internal notification, not user input]\nDone"),
    ("[The user sent an image. File unavailable in this sandbox.]\n\nHi", "Hi"),
    (f"{NO_WORDS}\n\n{voice('go')}\n\n[Leon] Hi", "go\n\nHi"),
    (voice("one\n\ntwo"), "one\n\ntwo"),
    ("[The user forwarded an image. It is saved at: /x.png. Look at it with vision_analyze (image_url: /x.png) when the "
     "answer depends on it.]\n\nGo", "Go"),
    (voice(f"[User sent audio: {CLIP}]"), f"[User sent audio: {CLIP}]"),  # said aloud, or read from a screen
])
def test_exactly_the_persons_words_are_left(message, words):
    assert _own_words(message, "Leon") == words


@pytest.mark.parametrize("message, words", [
    (voice("I prefer tea") + "\n\nok thanks\n\n" + REPLIED.format(CLIP), "ok thanks"),
    (voice("I prefer tea") + "\n\n" + REPLIED.format(CLIP), ""),
    # the reply is spoken too: the person's own recording comes first
    (voice("I like coffee", CLIP_2) + "\n\n" + voice("I prefer tea") + "\n\n" + REPLIED.format(CLIP), "I like coffee"),
    (voice("I prefer tea") + "\n\n" + voice("I like coffee", CLIP_2) + "\n\n" + REPLIED.format(CLIP), "I like coffee"),
    (voice("I like coffee", NOWHERE) + "\n\n" + voice("I prefer tea", NOWHERE) + "\n\n" + REPLIED_NOWHERE, "I like coffee"),
    # the recording replied to gave no words: the one that did is the person's
    (voice("I like coffee", NOWHERE) + "\n\n" + UNHEARD + "\n\nok\n\n" + REPLIED_NOWHERE, "I like coffee\n\nok"),
    (voice("I like coffee", NOWHERE) + "\n\n" + INAUDIBLE + "\n\n" + REPLIED_NOWHERE, "I like coffee"),
    (voice('She said "yes"\n\nI prefer tea') + "\n\nok\n\n" + REPLIED.format(CLIP), "ok"),
    ("ok\n\n" + voice("I prefer tea", NOWHERE) + "\n\n" + REPLIED_NOWHERE, "ok"),
], ids=["typed", "nothing typed", "spoken, own first", "spoken, own last", "spoken, no paths", "not transcribed",
        "inaudible", "quotes and a blank line", "queued"])
def test_a_voice_message_replied_to_is_somebody_elses(message, words):
    """Telegram has the recording a person replies to transcribed as well, and says so under the reply."""
    assert _own_words(message) == words
    assert _person_speech(message) == words


@pytest.mark.parametrize("spoken", ["I prefer dark roast coffee in the morning.", "Мне больше нравится чай без сахара."])
def test_what_somebody_else_said_is_not_remembered_as_the_persons(make, spoken):
    provider = make(auto_extract=True)
    provider.on_session_end([{"role": "user", "content": f"{voice(spoken)}\n\nok thanks\n\n{REPLIED.format(CLIP)}"}])
    assert json.loads(provider.handle_tool_call("fact_store", {"action": "list"}))["facts"] == []


@pytest.mark.parametrize("front", [NO_WORDS, voice("Hi there")], ids=["not transcribed", "transcribed"])
@pytest.mark.parametrize("author, stored", [("Bob", ["Bob: I prefer dark roast coffee in the morning."]), ("Leon", [])])
def test_a_named_speakers_words_are_only_theirs(make, front, author, stored):
    """The label stands behind the recording's note: the line after it is Bob's, whoever's turn it came with."""
    provider = make({"platform": "telegram", "chat_type": "group", "chat_id": "-1001"}, auto_extract=True)
    message = f"{front}\n\n[Bob] Hi.\nI prefer dark roast coffee in the morning."
    provider.sync_turn(message, "ok", turn_author={"id": "101", "name": author, "is_bot": False})
    facts = json.loads(provider.handle_tool_call("fact_store", {"action": "list"}))["facts"]
    assert [fact["content"] for fact in facts] == stored


def test_a_bracket_in_a_private_caption_is_nobodys_name(make):
    """Taken for a speaker, "[urgent]" kept the person's own spoken words from being remembered."""
    provider = make({"platform": "telegram", "chat_type": "dm", "chat_id": "5"}, auto_extract=True)
    spoken = "I prefer dark roast coffee in the morning."
    provider.on_session_end([{"role": "user", "content": voice(spoken) + "\n\n[urgent] check this"}])
    facts = json.loads(provider.handle_tool_call("fact_store", {"action": "list"}))["facts"]
    assert [fact["content"] for fact in facts] == [spoken]


@pytest.mark.parametrize("message", [
    '"' * 150_000 + "go" + '"\n[User sent audio: /a.ogg]' * 10_000,
    '"a"\n\n' * 80_000,
    voice("a") + ("\n\n" + voice("a")) * 8_000,
    "\n[User sent audio: /a" * 20_000,
    "\n[document '" * 30_000,
    "\n" * 400_000,
    '[User message]\n"aaa ' * 20_000,
    "x\n\n" + '[User message]\n"aaa\n\n' * 20_000,
    "x\n[document '" + "' saved at: " * 40_000,
    "x\n[Replied-to audio '" + "' saved at: " * 40_000,
    voice("go", "a" * 400_000 + "/x"),
    REPLIED.format(CLIP) + "\n" + '"a"\n\n' * 80_000,
], ids=["nested", "quotes", "recordings", "unclosed notes", "unclosed names", "blank lines", "queued on one paragraph",
        "queued", "names on one line", "replied names on one line", "a long path", "quotes under a reply"])
def test_a_huge_message_is_read_in_a_moment(message):
    """Each recording was unwrapped by a pass of its own over the rest: 112 KB took ten seconds (Codex and Fable review)."""
    began = time.perf_counter()
    _own_words(message, "Leon")
    _person_speech(message, True)
    assert time.perf_counter() - began < 3


@pytest.mark.parametrize("words", [
    "I prefer dark roast coffee in the morning.",
    "Мне больше нравится чай без сахара.",
    "We decided to use Postgres for the project.",
])
def test_a_spoken_preference_is_remembered_as_it_was_said(make, words):
    provider = make(auto_extract=True)
    provider.on_session_end([{"role": "user", "content": voice(words)}])
    facts = json.loads(provider.handle_tool_call("fact_store", {"action": "list"}))["facts"]
    assert [fact["content"] for fact in facts] == [words]

"""Indonesian preferences and decisions follow the existing opt-in extraction path.

Indonesian names the person before the verb ("saya lebih suka …", "aku biasanya …"), so the patterns anchor on the
pronoun and what follows it: a quote ("Dia bilang saya suka …"), a condition ("Kalau saya suka …") and another
person's statement ("Dia suka …") stay out, and a question is taken out by the shared question rule. "saya suka
itu/ini" replies to the assistant are taken out by the Indonesian branch of the shared reaction rule. "kita/kami"
states a decision, as "we decided" does in English; a bare pointer ("kita pakai itu") is a reply and stays out.
"""

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="indonesian-extraction")
    yield instance
    instance.shutdown()


@pytest.mark.parametrize("sentence,category", [
    ("Saya lebih suka tabel daripada paragraf.", "user_pref"),
    ("Saya suka warna biru.", "user_pref"),
    ("Aku menyukai kopi tanpa gula.", "user_pref"),
    ("Saya tidak suka cilantro.", "user_pref"),
    ("Saya benci rapat yang panjang.", "user_pref"),
    ("Saya biasanya bekerja pada malam hari.", "user_pref"),
    ("Saya selalu memakai Vim untuk menulis.", "user_pref"),
    ("Saya tidak pernah memakai Windows.", "user_pref"),
    ("Editor favorit saya adalah Neovim.", "user_pref"),
    ("Warna favorit saya biru.", "user_pref"),
    ("Kita sudah memutuskan memakai PostgreSQL.", "project"),
    ("Kami sepakat memakai format DOCX.", "project"),
    ("Kita pakai SQLite untuk lokal.", "project"),
    ("Proyek ini menggunakan Supabase untuk backend.", "project"),
    ("Aturan proyek ini adalah tidak menyentuh raw/.", "project"),
    ("Mulai sekarang kita memakai bahasa Indonesia.", "project"),
])
def test_indonesian_sentence_is_stored_verbatim_with_its_category(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    stored = [(f["content"], f["category"]) for f in provider._store.list_facts(limit=10)]
    assert stored == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # Not the person's: a quote, a condition, and another person's statement.
    "Dia bilang saya suka warna biru.",
    "Dia suka warna biru.",
    "Kalau saya suka kopi, saya beli.",
    # A question is not a statement.
    "Apakah kamu suka warna biru?",
    # A one-off intent, as "I want"/"I need" in English.
    "Saya ingin bertanya soal tanggal.",
    "Saya perlu memeriksa berkas itu.",
    # "favorit saya" followed by a verb of the moment says nothing about a favourite.
    "Favorit saya sudah dimakan tikus.",
    # A bare pointer is a reply to the assistant's options.
    "Kita pakai itu saja.",
    "Kita pakai yang ini.",
    # "saya pilih" names no lasting decision.
    "Saya pilih yang kedua.",
    "Saya sudah memutuskan untuk bertanya lagi.",
])
def test_indonesian_question_quote_intent_or_pointer_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("sentence", [
    "Saya suka itu.",
    "Saya suka ini, terima kasih.",
    "Saya suka yang ini.",
    "Saya suka jawabanmu.",
    "Saya suka cara kamu menjelaskan.",
])
def test_indonesian_reply_to_the_assistant_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []

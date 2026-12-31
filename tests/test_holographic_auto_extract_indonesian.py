"""Indonesian preferences and decisions follow the existing opt-in extraction path.

Indonesian names the person before the verb ("saya lebih suka …", "aku biasanya …"), so the patterns anchor on the
pronoun and what follows it: a quote ("Dia bilang saya suka …"), a condition ("Kalau saya suka …") and another
person's statement ("Dia suka …") stay out, and a question is taken out by the shared question rule. "saya suka
itu/ini" replies to the assistant are taken out by the Indonesian branch of the shared reaction rule. "kita/kami"
states a decision, as "we decided" does in English; a bare pointer ("kita pakai itu") is a reply and stays out. No label
is let in before the pronoun ("Budi: saya biasanya …"), and an order to the assistant ("Mulai sekarang pakai …") is not
stored in any language.
"""

import time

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
    # "jawaban" and "penjelasan" with a plain word name what the person likes; only "-mu", "-nya", "kamu", "Anda",
    # "ini" or "itu" makes them the assistant's.
    ("Saya lebih suka jawaban singkat.", "user_pref"),
    ("Saya suka penjelasan singkat.", "user_pref"),
    # A name that begins like "tak", "mau" or "suka" is no verb of the moment.
    ("Makanan favorit saya takoyaki.", "user_pref"),
    ("Pulau favorit saya Maui.", "user_pref"),
    ("Kota favorit saya itu Sukabumi.", "user_pref"),
    # A noun with "ini" is a reply only where the clause ends.
    ("Saya suka kopi ini karena tidak pahit.", "user_pref"),
    ("Saya suka kopi ini dingin.", "user_pref"),
    ("Saya suka sekali kopi hitam.", "user_pref"),
    ("Saya suka - jujur saja - kopi hitam.", "user_pref"),
    # A degree word before the negation or the dislike.
    ("Saya sangat tidak suka durian.", "user_pref"),
    ("Saya paling benci rapat pagi.", "user_pref"),
    ("Gue gak suka rapat pagi.", "user_pref"),
    ("Warna kesukaan saya hijau.", "user_pref"),
    ("Proyek ini pakai Supabase untuk backend.", "project"),
    ("Proyek kami menggunakan Next.js.", "project"),
    ("Kami memilih PostgreSQL untuk produksi.", "project"),
    ("Mulai sekarang, kita beralih ke PostgreSQL.", "project"),
    ("Kami sepakat memakai versi ini untuk produksi.", "project"),
    # The reply goes, the preference after it stays.
    ("Saya suka itu, saya selalu memakai Vim.", "user_pref"),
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
    "Kalau favorit saya habis, beli yang lain.",
    "Kita pakai Redis kalau anggarannya cukup.",
    # For this once only.
    "Kita pakai Zoom untuk rapat hari ini saja.",
    # A question is not a statement.
    "Apakah kamu suka warna biru?",
    "Saya suka warna biru?",
    # A one-off intent, as "I want"/"I need" in English.
    "Saya ingin bertanya soal tanggal.",
    "Saya perlu memeriksa berkas itu.",
    # "favorit saya" followed by a verb of the moment says nothing about a favourite.
    "Favorit saya sudah dimakan tikus.",
    "Favorit saya itu sudah habis.",
    # Nor does a favourite that only points at something said before.
    "Warna favorit saya itu.",
    "Ini favorit saya juga!",
    "Ini favorit saya dari dulu.",
    "Warna favorit saya adalah yang ini.",
    "Favorit saya ga ada.",
    "Favorit saya belum sampai.",
    "Favorit saya yang kedua.",
    "Tim favorit saya kalah tadi malam.",
    "Restoran favorit saya tutup hari ini.",
    # A bare pointer is a reply to the assistant's options.
    "Kita pakai itu saja.",
    "Kita pakai yang ini.",
    "Mulai sekarang kita pakai itu.",
    "Kami memilih yang ini.",
    "Kita sudah memutuskan itu.",
    "Kami sepakat dengan itu.",
    "Kita sepakat ya.",
    "Kita pakai versi ini saja.",
    "Kita pakai yang kedua saja.",
    "Kita pakai opsi B.",
    "Saya lebih suka yang kedua.",
    # "saya pilih" names no lasting decision.
    "Saya pilih yang kedua.",
    "Saya sudah memutuskan untuk bertanya lagi.",
])
def test_indonesian_question_quote_intent_or_pointer_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("sentence", [
    # An order to the assistant names no "kita" / "kami"; no language stores one (#283).
    "Mulai sekarang pakai bahasa Indonesia.",
    "Mulai sekarang beralih ke mode singkat.",
    "Saya lebih suka kamu menjawab dalam bahasa Indonesia.",
    "Saya tidak suka kalau kamu pakai emoji.",
    # What stands after a label is another person's, a text to work on, or a thing to remember by order.
    "Budi: saya biasanya bekerja malam hari.",
    "Klien: kami sudah memutuskan memakai Oracle.",
    "Terjemahkan ke bahasa Inggris: Saya lebih suka teh hijau.",
    "Perbaiki kalimat ini: Saya suka makan nasi goreng.",
    "Ingat: saya tidak suka kopi.",
])
def test_indonesian_order_or_labelled_text_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("message", [
    "Terjemahkan email ini:\nSaya lebih suka teh hijau.",
    "Tolong terjemahkan ke bahasa Inggris:\nKami sudah memutuskan memakai Oracle.",
    "Tolong perbaiki kalimat ini:\nSaya suka makan nasi goreng.",
    "Bisa ringkas artikel berikut:\nKita pakai SQLite untuk lokal.",
    "Terjemahkan: Halo semua. Saya lebih suka teh hijau.",
    "Halo, edit email ini:\nSaya biasanya bekerja malam hari.",
    "Selamat pagi, tolong cek kalimat ini:\nSaya suka makan nasi goreng.",
    "Halo tolong terjemahin pesan ini:\nSaya lebih suka teh hijau.",
    "Terjemahkan jawaban klien ini:\nKami sepakat memakai Oracle.",
    "Perbaiki ini:\nSaya suka makan nasi goreng.",
    "Tolong ringkas:\nSaya suka kopi hitam.",
    "Mohon diterjemahkan ke bahasa Inggris:\nSaya lebih suka teh hijau.",
    "Bisakah kamu menerjemahkan teks ini:\nSaya lebih suka teh hijau.",
    "Tolong bantu rapikan teks ini:\nSaya lebih suka teh hijau.",
    "Klien menulis sebagai berikut:\nKami sepakat memakai format DOCX.",
    "Klien membalas:\nKami sepakat memakai format DOCX.",
    "Klien saya menulis:\nSaya suka kopi hitam.",
    "Klien menulis pesan ini:\nKami sepakat memakai Oracle.",
    "Klien menulis:\nKami sepakat memakai format DOCX.",
    "Budi mengirim pesan kemarin:\nSaya biasanya bekerja malam hari.",
])
def test_indonesian_text_handed_over_to_work_on_is_not_stored(provider, message):
    provider.on_session_end([{"role": "user", "content": message}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("message,fact", [
    # Not a text to work on: what the person wrote, and a wish about the answers or the plan.
    ("Saya sudah menulis kemarin:\nSaya lebih suka teh hijau.", "Saya lebih suka teh hijau."),
    ("Tadi saya menulis:\nSaya lebih suka teh hijau.", "Saya lebih suka teh hijau."),
    ("Terjemahkan jawabanmu mulai sekarang:\nSaya lebih suka teh hijau.", "Saya lebih suka teh hijau."),
    ("Perbaiki jawabanmu:\nSaya lebih suka teh hijau.", "Saya lebih suka teh hijau."),
    ("Ringkas keputusan kita:\nKita pakai SQLite untuk lokal.", "Kita pakai SQLite untuk lokal."),
    ("Cara menulis:\nSaya selalu memakai huruf kecil.", "Saya selalu memakai huruf kecil."),
    ("Gaya menulis:\nSaya selalu memakai huruf kecil.", "Saya selalu memakai huruf kecil."),
    ("Aplikasi untuk menulis:\nSaya selalu memakai Vim.", "Saya selalu memakai Vim."),
    # English words that look Indonesian: "edit" and "ini" hand nothing over here.
    ("Edit my email config.ini:\nI always use Vim.", "I always use Vim."),
    ("Edit email settings in the INI file:\nI prefer plain text.", "I prefer plain text."),
    # The text ends with the line of the request.
    ("Terjemahkan: Halo semua.\nSaya lebih suka teh hijau.", "Saya lebih suka teh hijau."),
])
def test_indonesian_statement_beside_a_request_is_stored(provider, message, fact):
    provider.on_session_end([{"role": "user", "content": message}])
    assert [f["content"] for f in provider._store.list_facts(limit=10)] == [fact]


@pytest.mark.parametrize("sentence", [
    "Saya suka itu.",
    "Saya suka ini, terima kasih.",
    "Saya suka yang ini.",
    "Saya suka jawabanmu.",
    "Saya suka cara kamu menjelaskan.",
    "Saya suka caramu menjelaskan.",
    "Saya suka caramu menjelaskan hal ini.",
    "Saya suka jawaban Anda.",
    # Dislike replies as liking does.
    "Saya tidak suka itu.",
    "Saya nggak suka ini.",
    "Saya benci itu.",
    "Saya tidak suka jawabanmu.",
    # Nothing is named.
    "Saya suka banget!",
    "Aku suka sekali, terima kasih.",
    "Saya suka 😍",
    "Saya tidak suka sama sekali.",
    "Aku gak suka gitu.",
    "Saya suka deh.",
    # The degree word or "dengan" stands before what is pointed at.
    "Saya suka banget jawabanmu.",
    "Saya suka sekali cara kamu menjelaskan.",
    "Saya tidak suka dengan jawabanmu.",
    # Other things the assistant makes.
    "Saya suka saranmu.",
    "Saya tidak suka ide kamu.",
    "Saya suka hasilnya.",
    "Saya suka format tabel ini.",
    "Saya suka ide tersebut.",
    # A reason after a bare pointer names nothing either.
    "Saya suka ini karena ringkas.",
    # One noun that is pointed at, and the clause ends.
    "Saya suka ide ini.",
    "Saya suka versi ini.",
])
def test_indonesian_reply_to_the_assistant_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("head,unit", [
    ("saya ", "lebih tidak "), ("saya suka ", "ide ini "), ("kita pakai ", "versi ini "), ("terjemahkan ", "teks ini "),
    ("klien ", "saya menulis "), ("", "tolong "), ("warna favorit saya ", "itu "),
    ("kita pakai ", " "), ("warna favorit saya ", " "),
])
def test_long_indonesian_input_is_read_in_a_moment(head, unit):
    # Some tens of milliseconds when the time grows with the text, several seconds when it grows with its square.
    from hermes_plugin_holographic import _ID_EXTRACT, _RE_REACTION, _without_handed_over

    for tail in ("", "#"):
        line = head + unit * (16_000 // len(unit)) + tail
        start = time.perf_counter()
        _without_handed_over(line)
        for pattern in (*_ID_EXTRACT, _RE_REACTION):
            pattern.search(line)
        assert time.perf_counter() - start < 1.0

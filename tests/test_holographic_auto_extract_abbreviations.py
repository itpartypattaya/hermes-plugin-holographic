"""The dot of an abbreviation does not end a sentence: "I prefer e.g. Vim and tmux on the server." was stored as
"I prefer e.g.". A fact goes in whole or not at all."""

import time

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="abbreviations")
    yield instance
    instance.shutdown()


def _stored(provider, content):
    provider.on_session_end([{"role": "user", "content": content}])
    return sorted(fact["content"] for fact in provider._store.list_facts(limit=50))


@pytest.mark.parametrize("sentence", [
    "I prefer e.g. Vim and tmux on the server.",
    "I prefer e. g. Vim and tmux on the server.",
    "I prefer short answers, i.e. three sentences at most.",
    "I always sleep approx. 8 hours a night.",
    "I always sleep ca. 8 hours a night.",
    "I prefer z.B. Vim and tmux on the server.",
    "I prefer z. B. Vim and tmux on the server.",
    "I prefer Vim vs. Emacs on the server.",
    "I use Vim, tmux, etc. on the server.",
    "I always see Dr. Smith on Mondays.",
    "Je préfère p. ex. Vim sur le serveur.",
    "Prefiero p. ej. Vim en el servidor.",
    "Я предпочитаю Vim, т.к. он быстрый.",
    "Я предпочитаю Vim, т. е. редактор в терминале.",
    "Я предпочитаю напр. Vim на сервере.",
    "Я люблю чай, кофе и т. д.",
    "Я використовую Vim, tmux і т. п. на сервері.",
    "I prefer the U.S. keyboard layout.",
    "I prefer U.S. English in documents.",
    "I prefer approx. $50 per night.",
    "I always wake up at 6 a.m. on weekdays.",
    "I love J. K. Rowling and her books.",
    "I love J.K. Rowling and her books.",
    "I like the speeches of John F. Kennedy a lot.",
    "Я люблю А. С. Пушкина и его сказки.",
    "Я обычно трачу 5 тыс. рублей в месяц.",
    "Я обычно трачу 300 руб. в день на обед.",
    "Мы решили в 2024 г. перейти на Go.",
    "Я зазвичай витрачаю 5 тис. гривень на місяць.",
])
def test_a_sentence_with_an_abbreviation_is_stored_whole(provider, sentence):
    assert _stored(provider, sentence) == [sentence]


@pytest.mark.parametrize("content", [
    "I prefer e.g.",
    "I prefer e.g.\nVim and tmux on the server",  # a line that ends there: the rest is another line's
    "Я предпочитаю Vim, т.к.\nон быстрый",
])
def test_a_sentence_cut_off_at_an_abbreviation_is_not_stored(provider, content):
    assert _stored(provider, content) == []


@pytest.mark.parametrize("content,sentences", [
    # what may end a sentence ends it when another one begins
    ("I like tea, coffee, etc. We decided to use Go.", ["I like tea, coffee, etc.", "We decided to use Go."]),
    ("i like tea, coffee, etc. i use vim daily.", ["i like tea, coffee, etc.", "i use vim daily."]),
    ("Я люблю чай, кофе и т.д. Я всегда встаю рано.", ["Я люблю чай, кофе и т.д.", "Я всегда встаю рано."]),
    ("я люблю чай, кофе и т. д. мы решили перейти на Go.", ["мы решили перейти на Go.", "я люблю чай, кофе и т. д."]),
    ("I love living in the U.S. We decided to use Go.", ["I love living in the U.S.", "We decided to use Go."]),
    ("I like to run at 6 a.m. i use vim daily.", ["I like to run at 6 a.m.", "i use vim daily."]),
    ("I love living in the U.S. The project uses Go.", ["I love living in the U.S.", "The project uses Go."]),
    ("Я обычно трачу 5 тыс. Мы решили перейти на Go.", ["Я обычно трачу 5 тыс.", "Мы решили перейти на Go."]),
    ("Я люблю Казань с 2019 г. я всегда встаю рано.", ["Я люблю Казань с 2019 г.", "я всегда встаю рано."]),
    # the same letters that are no abbreviation
    # a question after it takes no fact away
    ("I prefer living in the U.S. Should we move?", ["I prefer living in the U.S."]),
    ("I use Vim, tmux, etc. can you send me a config?", ["I use Vim, tmux, etc."]),
    ("I always get up at 6 a.m. what about you?", ["I always get up at 6 a.m."]),
    ("я всегда плачу 300 руб. это много?", ["я всегда плачу 300 руб."]),
    ("мы решили платить 5 тыс. норм?", ["мы решили платить 5 тыс."]),
    ("I prefer Python over C. Which one is faster?", ["I prefer Python over C."]),
    ("We decided to ship version B. Does that work?", ["We decided to ship version B."]),
    ("Мы выбрали тариф Б. Сколько он стоит?", ["Мы выбрали тариф Б."]),
    ("I always charge with USB-C. Black cables are fine.", ["I always charge with USB-C."]),
    ("I always pick size M. Black is my favorite color.", ["I always pick size M."]),
    ("We decided on Series A. Money comes in May.", ["We decided on Series A."]),
    ("I prefer working in the U.S. Every day I use Vim.", ["I prefer working in the U.S.", "Every day I use Vim."]),
    ("i use vim, tmux etc. the project uses go.", ["i use vim, tmux etc.", "the project uses go."]),
    ("I always take vitamin C. Oranges are fine.", ["I always take vitamin C."]),
    ("I always choose plan B. My favorite editor is Vim.", ["I always choose plan B.", "My favorite editor is Vim."]),
    ("I always keep the room at 21 °C. Cold air is bad.", ["I always keep the room at 21 °C."]),
    ("We decided to answer in 5 ms. I use vim daily.", ["We decided to answer in 5 ms.", "I use vim daily."]),
    ("J'aime ca. Je préfère le thé vert.", ["J'aime ca.", "Je préfère le thé vert."]),
    ("I prefer VS. I use vim daily.", ["I prefer VS.", "I use vim daily."]),
    ("I like living in CA. I use vim daily.", ["I like living in CA.", "I use vim daily."]),
    ("I always buy at shop.ca. I use vim daily.", ["I always buy at shop.ca.", "I use vim daily."]),
])
def test_two_sentences_stay_two(provider, content, sentences):
    assert _stored(provider, content) == sorted(sentences)


def test_a_question_with_an_abbreviation_in_it_is_no_fact(provider):
    assert _stored(provider, "Do you think I prefer U.S. English?") == []


def _seconds(provider, text):
    started = time.perf_counter()
    provider.on_session_end([{"role": "user", "content": text}])
    return time.perf_counter() - started


@pytest.mark.parametrize("piece", ["e.g. ", "z. B. ", "т. ", "etc. on ", "J. ", "U.S. ", "U.", "They say e.g. Vim. "])
def test_a_long_text_of_abbreviations_is_read_in_linear_time(provider, piece):
    size = 200_000 // len(piece)
    _seconds(provider, piece * 10)  # warm up
    short, long = _seconds(provider, piece * (size // 4)), _seconds(provider, piece * size)
    assert long < max(short * 12, 1.0), (short, long)  # four times the text: quadratic would be sixteen

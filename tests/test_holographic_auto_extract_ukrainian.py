"""Ukrainian preferences and decisions follow the existing opt-in extraction path."""

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="ukrainian-extraction")
    yield instance
    instance.shutdown()


@pytest.mark.parametrize("sentence,category", [
    ("Мені подобається темна тема інтерфейсу.", "user_pref"),
    ("Мені більше подобається PostgreSQL, ніж MySQL.", "user_pref"),
    ("Мені не подобається шумний інтерфейс.", "user_pref"),
    ("Мені не дуже подобається світла тема.", "user_pref"),
    ("Мені подобається працювати вранці.", "user_pref"),
    ("Мені подобається, коли тести зелені.", "user_pref"),
    ("Мені зручніше відповідати короткими повідомленнями.", "user_pref"),
    ("Мені зручніше, коли повідомлення короткі.", "user_pref"),
    ("Мені найкраще працюється зранку.", "user_pref"),
    ("Я волію писати тести до коду.", "user_pref"),
    ("Я надаю перевагу коротким відповідям без списків.", "user_pref"),
    ("Я завжди використовую Vim для правок.", "user_pref"),
    ("Мій улюблений формат конфігів — YAML.", "user_pref"),
    ("Ми вирішили використовувати SQLite для цього проєкту.", "project"),
    ("У проєкті використовуємо Python 3.12.", "project"),
    ("Правило проєкту — жодних force push.", "project"),
    # A short lead-in is allowed, as «А мне …» / «Кстати, мне …» are in Russian.
    ("Так, мені подобається темна тема.", "user_pref"),
    ("А мені зручніше працювати зранку.", "user_pref"),
    ("До речі, мені подобається Vim.", "user_pref"),
    # «я люблю» is the Russian pattern's and reads Ukrainian too: the language is judged by the words, not by a
    # detector, so a sentence the Russian branch already stores must not be stored twice.
    ("Я люблю працювати вранці.", "user_pref"),
])
def test_ukrainian_sentence_is_stored_verbatim_with_its_category(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]
    assert facts[0]["trust_score"] == pytest.approx(0.4)


@pytest.mark.parametrize("sentence", [
    # A question is not a preference, whatever its subject.
    "Тобі подобається темна тема?",
    "Чи подобається тобі темна тема",
    "Мені подобається темна тема?",
    # «мені» mid-sentence is an indirect question or a condition, not a preference.
    "Як вважаєш, що мені краще вибрати",
    "Підкажи, як мені краще налаштувати nginx.",
    "Якщо мені подобається темна тема, я її залишаю.",
    # A reply to the assistant: it points at what the assistant just said and stores nothing on its own.
    "Мені подобається цей варіант.",
    "Мені подобається це.",
    "Мені подобається так.",
    "Мені подобається твій останній текст.",
    "Мені подобається :)",
    "Мені подобається.",
    "Мені подобається, дякую.",
    "Ок, подобається.",
    # A request to the assistant after the object.
    "Мені не подобається заголовок, перероби його.",
    "Мені не подобається колір — зроби синім.",
    "Мені не подобається цей шрифт, змініть його.",
    # The perfective is a one-off event, not a lasting preference.
    "Мені сподобалося, як ти відповів.",
    "Мені сподобався цей фільм.",
    # «мені краще» is mostly «I'd better», and a «давай + we-verb» is how a person gives the assistant a task.
    "Мені краще піти.",
    "Давай зробимо міграцію на вихідних.",
    "Зроби мені таблицю з даними.",
    # After the comma only «коли» opens a preference, as in Russian.
    "Мені подобається, як працює Vim.",
])
def test_ukrainian_question_request_or_reaction_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


def test_ukrainian_extraction_stays_opt_in(tmp_path):
    instance = HolographicMemoryProvider(config={"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64})
    instance.initialize(session_id="ukrainian-no-extraction")
    try:
        instance.on_session_end([{"role": "user", "content": "Мені подобається темна тема інтерфейсу."}])
        assert instance._store.list_facts(limit=10) == []
    finally:
        instance.shutdown()


def test_ukrainian_reply_followed_by_a_preference_keeps_the_sentence(provider):
    # The reply ends at the comma and the person's own preference after «але» stays (as the Russian branch does).
    sentence = "Мені подобається цей варіант, але я завжди використовую Vim."
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [fact["content"] for fact in facts] == [sentence]

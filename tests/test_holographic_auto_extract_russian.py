"""Russian preferences and decisions follow the existing opt-in extraction path."""

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="russian-extraction")
    yield instance
    instance.shutdown()


@pytest.mark.parametrize("sentence,category", [
    ("Мне нравится тёмная тема интерфейса.", "user_pref"),
    ("Мне очень нравится работать в Vim.", "user_pref"),
    ("Мне не нравится шумный интерфейс.", "user_pref"),
    ("Мне больше нравится PostgreSQL.", "user_pref"),
    ("Мне не очень нравится светлый интерфейс.", "user_pref"),
    ("Мне тоже нравится PostgreSQL.", "user_pref"),
    ("Мне нравиться работать в Vim.", "user_pref"),  # the common misspelling
    ("Мне удобнее отвечать короткими сообщениями.", "user_pref"),
    ("Мне удобнее, когда сообщения короткие.", "user_pref"),
    ("Мне лучше всего работается утром.", "user_pref"),
    ("Мне нравится, когда тесты зелёные.", "user_pref"),
    ("Мне не нравится, когда интерфейс шумит.", "user_pref"),
    # A short lead-in is allowed (review of #158); «твой стиль» is a lasting preference. A bare «результат» judges
    # the assistant's output and is a reply (Unreleased), «результат тренировок» names a thing.
    ("Кстати, мне нравится тёмная тема.", "user_pref"),
    ("А мне удобнее Vim.", "user_pref"),
    ("Мне нравится твой стиль.", "user_pref"),
    ("Мне нравится результат тренировок.", "user_pref"),
    # Round 3 (taken over from #158): «да,» and a list marker open a sentence as «а / ну / кстати» do; an ordinal is
    # matched by its stem and ending, so a noun that starts like one («пятница») is not an ordinal; after the comma
    # only an imperative is a request, so an adjective there («крепкий») keeps the preference; «тоже» before
    # «удобнее» names an object like any other.
    ("Да, мне нравится тёмная тема.", "user_pref"),
    ("- Мне нравится тёмная тема.", "user_pref"),
    ("Мне нравится пятница.", "user_pref"),
    ("Мне нравится кофе, крепкий и горячий.", "user_pref"),
    ("Мне тоже удобнее Vim.", "user_pref"),
    ("Мне нравится Python, особенно его типы.", "user_pref"),
    # Round 3, after Fable's review of it: a request is one of the verbs people give the assistant, not any word that
    # ends like an imperative — so lists of infinitives, plural nouns, -ой / -ей words and particles after a comma
    # keep the preference, and so does a second «когда» clause; «тво… / ваш…» is the possessive only («творог»,
    # «Вашингтон» are things); «всё, что …» names something.
    ("Мне нравится гулять, читать и готовить.", "user_pref"),
    ("Мне нравятся кошки, собаки и попугаи.", "user_pref"),
    ("Мне нравится январь, февраль уже нет.", "user_pref"),
    ("Мне нравится, когда код чистый, есть тесты и CI.", "user_pref"),
    ("Мне нравится тёмная тема, кстати.", "user_pref"),
    ("Мне нравится чай, ведь он полезный.", "user_pref"),
    ("Мне нравится гулять, зимой особенно.", "user_pref"),
    ("Мне нравится кофе, густой и крепкий.", "user_pref"),
    ("Мне нравится творог.", "user_pref"),
    ("Мне нравится творческая работа.", "user_pref"),
    ("Мне нравится всё, что связано с космосом.", "user_pref"),
    ("Мне удобнее работать утром, днём я занят.", "user_pref"),
    # A reply, then a preference of its own after «но»: the reply ends at the comma, the rest is the person's
    # (Codex review of #189).
    ("Мне нравится этот вариант, но я всегда использую Vim.", "user_pref"),
])
def test_russian_sentence_is_stored_verbatim_with_its_category(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]
    assert facts[0]["trust_score"] == pytest.approx(0.4)


@pytest.mark.parametrize("sentence", [
    # A question is not a preference, whatever its subject.
    "Тебе нравится тёмная тема?",
    "А мне нравится этот формат?",
    "Давай сделаем миграцию на выходных?",
    # Third person: somebody else's like, not the person's own.
    "Ему нравится тёмная тема.",
    "Ей нравится пить кофе по утрам.",
    # «мне нравится» with nothing named after it: a comma, or the end of the clause.
    "Мне нравится, спасибо.",
    "Мне нравится.",
    "Мне нравится, когда.",
    # A reply to the assistant states nothing on its own: a pointer object, a possessive or an ordinal of the
    # assistant's turn, a «то что / как …» clause without a comma, a bare «так», a text smiley, a request after the
    # comma. «твой стиль» is NOT among the possessive nouns — a lasting preference, kept above.
    "Мне нравится это.",
    "Мне нравится этот формат.",
    "Мне нравится то, что ты предложил.",
    "Мне нравится то что ты предложил.",
    "Мне нравится как получилось.",
    "Мне не нравится эта идея.",
    "Мне нравится твой ответ.",
    "Мне нравится твой тон.",
    "Мне нравится твою подачу.",
    "Мне нравится твоя подача.",
    "Мне нравится вот это.",
    "Мне нравится идея.",
    "Мне нравится так.",
    "Мне нравится этот.",
    "Мне нравится этот вариант больше.",
    "Мне нравится :)",
    "Мне больше нравится второй вариант.",
    "Мне удобнее этот вариант.",
    "Мне не нравится заголовок, переделай.",
    # «мне лучше» is mostly "I'd better" / "I feel better", not a preference: bare, after a lead-in word, or with an
    # infinitive / a time word. A choice among the assistant's options is a reply. Impersonal advice and third
    # person have no «мне».
    "Мне лучше.",
    "Сегодня мне лучше.",
    "Мне лучше уйти.",
    "Мне лучше подождать.",
    "Мне лучше в пятницу.",
    "Мне лучше этот вариант.",
    "Мне лучше то, что ты предложил.",
    "Лучше писать тесты до кода.",
    "Ему лучше отдохнуть.",
    "Мне лучше сделать так?",
    # The sentence must OPEN with «мне» (review of #158): «мне» anywhere in it is an indirect question or a
    # condition, which states no preference of its own.
    "Подскажи, как мне лучше настроить nginx.",
    "Посоветуй, что мне лучше выбрать.",
    "Не знаю, что мне нравится больше.",
    "Если мне нравится тёмная тема, я её оставляю.",
    # A «давай + we-verb» proposal is a task for the assistant, a one-off, not a durable decision (review of #158,
    # as «хочу» was in 0.17.6): the pattern is out of this PR, «теперь» does not save it.
    "Давай напишем пост для канала.",
    "Давай добавим тест на этот баг.",
    "Давай попробуем ещё раз.",
    "Давай сделаем перерыв.",
    "Давай возьмём первый вариант.",
    "Давай теперь сделаем вторую часть.",
    # An order to the assistant, or the speaker acting alone, is not the project's decision.
    "Давай сделаешь это сегодня.",
    "Давай я сделаю миграцию сам.",
    # Round 3 (the 19 replies of the second review, taken over from #158). 1: forms a word list does not hold —
    # «е» for «ё», feminine and bare ordinals, «последний», plural and formal possessives, «вариант N», «всё», «оба».
    "Мне нравится твое предложение.",
    "Мне нравится вторая версия.",
    "Мне нравится последняя версия.",
    "Мне нравится четвертый вариант.",
    "Мне нравится второй.",
    "Мне больше нравится первый.",
    "Мне нравятся твои идеи.",
    "Мне нравится ваш ответ.",
    "Мне нравится вариант 2.",
    "Мне нравится всё.",
    "Мне нравятся оба варианта.",
    # 2: nothing named after the verb but a smiley, and a bare «удобнее» without «так».
    "Мне нравится ^_^",
    "Мне нравится xD",
    "Мне удобнее :)",
    "Мне удобнее.",
    # 3: two replies in one sentence, and «тоже» before a reply's «удобнее».
    "Мне нравится это, мне удобнее этот вариант.",
    "Мне тоже удобнее этот вариант.",
    # 4: any imperative after the comma is a request, not only the eight verbs of round 2.
    "Мне не нравится заголовок, сократи его.",
    "Мне не нравится результат, попробуй ещё раз.",
    "Мне нравится минимализм, убери лишние иконки.",
    "Мне не нравится цвет, сделайте темнее.",
    # «так» points at the assistant's turn: «Мне так удобнее.» / «Мне так лучше.» name nothing to remember (changed
    # requirement, Fable's review of round 3 — the PR stored them).
    "Мне так удобнее.",
    "Мне так лучше.",
    # Replies without punctuation, and more pointers: «такой», a digit or a letter for an option, «все варианты»,
    # two ordinals, «идея с …», a possessive with two words, a pointer followed by a comparison.
    "Мне нравится спасибо",
    "Мне нравится супер",
    "Мне нравится он",
    "Мне нравится продолжай",
    "Мне нравится такой вариант.",
    "Мне нравится 2 вариант.",
    "Мне нравится 2-й вариант.",
    "Мне нравится вариант Б.",
    "Мне нравятся все варианты.",
    "Мне нравится первая и третья.",
    "Мне нравится идея с кнопкой.",
    "Мне нравится ваш последний текст.",
    "Мне нравится второй вариант, но первый тоже норм.",
    "Мне нравится этот вариант больше чем первый.",
    # Requests after a dash, a colon, a semicolon or a bracket, a short verb, a word before the verb, «надо / нужен»,
    # and after «удобнее».
    "Мне не нравится заголовок - сократи его.",
    "Мне не нравится заголовок: поменяй.",
    "Мне не нравится заголовок; поменяй.",
    "Мне не нравится этот цвет, дай другой.",
    "Мне не нравится заголовок, пожалуйста поменяй.",
    "Мне не нравится цвет, а поменяй на синий.",
    "Мне не нравится заголовок, надо короче.",
    "Мне удобнее таблицей, переделай в таблицу.",
    # «лучше всего» + a pointer or a day is a choice or a one-off; a question without «?».
    "Мне лучше всего подходит второй вариант.",
    "Мне лучше всего этот.",
    "Мне лучше всего завтра после обеда.",
    "Мне нравится ли это",
    "Мне нравится тёмная тема или светлая, как думаешь",
    # More of the same kinds, found by Fable on round 3's code: a request word that is not a verb from the list
    # («давай», «хочу», «можешь», «плиз»), a request joined by «и», a reply word with a word after it, a position
    # in the list («нижний», «во втором»), «в целом», «вот так».
    "Мне не нравится заголовок, давай короче.",
    "Мне не нравится цвет, хочу синий.",
    "Мне не нравится цвет, плиз поменяй.",
    "Мне не нравится шрифт и убери рамку.",
    "Мне нравится спасибо большое",
    "Мне нравится оставляем",
    "Мне нравится погнали дальше",
    "Мне нравится в целом",
    "Мне нравится в целом, но поправь заголовок.",
    "Мне нравится нижний вариант.",
    "Мне удобнее во втором варианте.",
    "Мне удобнее вот так.",
    # «лучше всего» asked, or followed by a request (Codex review of #189).
    "Мне лучше всего писать на Python или на Java, как думаешь",
    "Мне лучше всего пишется утром, переделай расписание.",
])
def test_russian_question_reaction_or_other_subject_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


def test_russian_extraction_stays_opt_in(tmp_path):
    instance = HolographicMemoryProvider(config={"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64})
    instance.initialize(session_id="no-auto-extract")
    try:
        instance.on_session_end([{"role": "user", "content": "Мне нравится тёмная тема интерфейса."}])
        assert instance._store.list_facts(limit=10) == []
    finally:
        instance.shutdown()


def test_russian_reply_followed_by_a_preference_keeps_the_sentence(provider):
    """'Мне нравится это, мне удобнее тёмная тема': the reply is taken out and what is left still states a
    preference, as "I like that, I always use tabs" is in English."""
    sentence = "Мне нравится это, мне удобнее тёмная тема."
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert [(f["content"], f["category"]) for f in provider._store.list_facts(limit=10)] == [(sentence, "user_pref")]


# Known limits of the Russian branch, fixed together with their Ukrainian twins (after the #224 probes of 0.52.0):
# an ordinal names a lasting thing unless its noun is one of the assistant's options, a «такие …»-object followed by a
# relative clause names a kind, a «когда»-clause with «и нужно» in it is not a request, a day word ahead of a verb
# is not a one-off answer, «любимец» is not «любимый».
@pytest.mark.parametrize("sentence,category", [
    ("Мне нравится первый снег.", "user_pref"),
    ("Мне нравится, когда правила простые и нужно думать самому.", "user_pref"),
    ("Мне нравятся такие книги, в которых нет счастливого конца.", "user_pref"),
    ("Мне лучше всего в среду работается из дома.", "user_pref"),
    ("Мне нравится работать с тобой.", "user_pref"),
    # «и хочу» goes on the person's own habit, as «и нужно» goes on a «когда»-clause.
    ("Я обычно работаю утром и хочу так продолжать.", "user_pref"),
])
def test_russian_known_limit_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # A demonstrative points at the assistant's turn however many words its object has, and so does what «ты»
    # proposed: stored, the sentence would not say what «этот вариант оформления» is.
    "Мне нравится этот вариант оформления.",
    "Мне нравится предложенный тобой вариант.",
    # A request after a habit is a request, as it is after «мне нравится …».
    "Я использую Vim, сбрось настройки.",
    # A one-off plan for a day is not a decision of the project.
    "Мы решили сегодня поужинать в семь.",
    # A day for a meeting, as before, with the time after it.
    "Мне лучше всего завтра в семь вечера.",
    # The person's own pet is not a favourite.
    "Мой любимец сегодня заболел.",
    # Outside a «когда»-clause «и нужно» after the object still asks for something.
    "Мне не нравится заголовок и нужно короче.",
])
def test_russian_known_limit_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("content", [
    "Переведи, пожалуйста: я обычно работаю утром.",
    # The text to work on may come on its own lines after the colon.
    "Переведи на английский:\n\nЯ обычно работаю утром. Мы решили использовать SQLite.",
])
def test_russian_text_handed_over_to_translate_is_not_stored(provider, content):
    """A message that hands the assistant a text to translate, fix or check carries the text, not the person's own
    statements: «я обычно работаю утром» there is what to translate."""
    provider.on_session_end([{"role": "user", "content": content}])
    assert provider._store.list_facts(limit=10) == []


# Review of the known-limits fix (Codex, Fable): what the first version of it lost or stored wrongly.
@pytest.mark.parametrize("sentence,category", [
    # «хочу» is the person's own intent, and a request is looked for only after the habit.
    ("Я пользуюсь айфоном, но хочу перейти на андроид.", "user_pref"),
    ("Я люблю кофе, но хочу пить его меньше.", "user_pref"),
    ("Кстати, хочу сказать, что я не ем мясо.", "user_pref"),
    ("Слушай, давай так: я предпочитаю короткие ответы.", "user_pref"),
    # A rule with a weekday, a day in another clause, a day naming when it was decided, «выходные данные».
    ("Мы решили не деплоить в пятницу.", "project"),
    ("Мы выбрали Postgres, релиз в пятницу.", "project"),
    ("Мы решили сегодня, что переходим на Go.", "project"),
    ("Мы решили проверять схему на выходных данных пайплайна.", "project"),
    # «цветы» are flowers, not the colours on offer; «тобой» without a participle is not what the assistant proposed.
    ("Мне нравятся первые весенние цветы.", "user_pref"),
    ("Мне нравится пользоваться тобой для проверки текстов.", "user_pref"),
    # A reply's tail stops before the person's own «и я …».
    ("Мне нравится этот вариант оформления и я всегда использую тёмную тему.", "user_pref"),
])
def test_russian_review_of_the_limits_fix_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # «можешь» after «и» in a «когда»-clause still asks.
    "Мне нравится, когда всё работает и можешь уже выкатывать.",
    # The time of a day said in words.
    "Мне лучше всего завтра ближе к вечеру.",
    "Мне лучше всего завтра после работы.",
    # The assistant's option with a relative clause about it.
    "Мне нравится такой вариант, который ты предложил первым.",
    # More of the nouns the assistant offers.
    "Мне нравится вторая формулировка.",
    "Мне больше нравится первое письмо.",
    "Мне нравится первая иллюстрация.",
    "Мне удобнее в первой таблице.",
])
def test_russian_review_of_the_limits_fix_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("content,stored", [
    # A colon of an address or a time is no text handed over; the person's own sentence after it is kept.
    ("Проверь https://example.com/page. Кстати, я предпочитаю короткие ответы.",
     ["Кстати, я предпочитаю короткие ответы."]),
    ("Проверь почту в 10:30. Я обычно работаю утром.", ["Я обычно работаю утром."]),
    # «Напиши себе: …» hands over the person's own words.
    ("Напиши себе: я предпочитаю короткие ответы.", ["Напиши себе: я предпочитаю короткие ответы."]),
    # A dot inside a file name is not the end of the lead.
    ("Переведи для README.md: Я обычно работаю утром.", []),
])
def test_russian_text_handed_over_is_told_from_an_address_or_a_time(provider, content, stored):
    provider.on_session_end([{"role": "user", "content": content}])
    assert [fact["content"] for fact in provider._store.list_facts(limit=10)] == stored


# Known limits of 0.52.1, fixed in both languages (see the Ukrainian twins): a decision to switch with a day ahead of
# it is the project's, «нужно это помнить» after a habit asks the assistant to keep it, not to do something, a bare
# «результат» judges the assistant's output, «, как + a thing that does something now» is a preference, a question
# with «ли» is no decision.
@pytest.mark.parametrize("sentence,category", [
    ("Мы решили завтра перейти на Go.", "project"),
    ("Мы решили перейти на Go в понедельник.", "project"),
    ("Я всегда пью кофе, нужно это помнить.", "user_pref"),
    ("Мне нравится тёмная тема, нужно это запомнить.", "user_pref"),
    ("Мне нравится, как работает Vim.", "user_pref"),
    ("Мне нравится как работает Vim.", "user_pref"),
    ("Мне нравится, как выглядит тёмная тема.", "user_pref"),
    # «ли» in another clause, as «чи» in Ukrainian, keeps the habit.
    ("Не знаю, важно ли это, но я всегда пью кофе.", "user_pref"),
])
def test_russian_limit_of_0_52_1_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # What the assistant made, the participle after a comma.
    "Мне нравится вариант, сделанный вами.",
    "Мне нравится вариант, предложенный тобой.",
    # A bare «результат» judges the assistant's output.
    "Мне нравится результат.",
    "Мне не нравится итог.",
    # «как» about what the assistant did, about «это» or about its option.
    "Мне нравится, как ты это сделал.",
    "Мне нравится, как это работает.",
    "Мне нравится, как работает новая версия.",
    "Мне нравится, как получилось.",
    # A question with «ли» before the subject, in its clause or before «, что».
    "Правда ли, что мы решили перейти на Go.",
    "Скажи, действительно ли мы решили перейти на Go.",
    "Скажи, правда ли, что я всегда пью кофе.",
    # A one-off plan for a day stays a plan; «нужно» with any other verb still asks.
    "Мы решили завтра поужинать в семь.",
    "Я использую Vim, нужно сбросить настройки.",
])
def test_russian_limit_of_0_52_1_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("content", [
    "Перескажи, пожалуйста: я обычно работаю утром.",
    "Резюмируй: мы решили использовать SQLite.",
    "Вычитай: я всегда пишу тесты до кода.",
])
def test_russian_text_handed_over_to_retell_is_not_stored(provider, content):
    """Retelling, summing up and proofreading work on a text as translating does."""
    provider.on_session_end([{"role": "user", "content": content}])
    assert provider._store.list_facts(limit=10) == []


# Review of the 0.52.1-limits fix (Codex, Fable): what its first version lost or stored wrongly.
@pytest.mark.parametrize("sentence,category", [
    # «ли» about something else, or before a subject that is not the decision's.
    ("Не помню, говорили ли, что сервер уже обновили, но мы решили перейти на Go.", "project"),
    ("Независимо от того, обновили ли мы сервер, мы решили вести журнал изменений.", "project"),
    ("Не знаю, помнишь ли ты, что я никогда не ем мясо.", "user_pref"),
    ("Вряд ли я передумаю: я всегда использую Vim.", "user_pref"),
    ("Не знаю, правда ли, но я всегда пью кофе.", "user_pref"),
    # «тобой» with a thing the assistant does not offer; «результат, а не …» is the person's own.
    ("Мне нравится чай, заваренный тобой в чайнике, а не в кружке.", "user_pref"),
    ("Мне нравится результат, а не процесс.", "user_pref"),
    ("Я всегда пью кофе, нужно всегда это учитывать.", "user_pref"),
    ("Мне нравится, как поёт соловей.", "user_pref"),
])
def test_russian_review_of_the_0_52_1_limits_fix_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # «начать» with a day is a one-off as often as not.
    "Мы решили завтра начать встречу на час раньше.",
    "Мы договорились начать завтра в 10:00.",
    # «учитывать / учесть + an object» is a request; only «это» keeps it a reminder.
    "Мне не нравится код, надо учитывать регистр.",
    "Я всегда храню чек, нужно учесть доставку при расчёте.",
    # A «как»-clause about the result, an option by ordinal, «всё», or with no subject («смотрится»).
    "Мне нравится, как выглядит результат.",
    "Мне нравится, как смотрится на телефоне.",
    "Мне нравится, как звучит второй.",
    "Мне нравится, как всё работает.",
    # A reply of any length.
    "Мне нравится как ты одним простым примером объяснил разницу между старым и новым подходом к разработке"
    " внутренних сервисов для нашей небольшой команды и ещё привёл несколько очень удачных примеров из практики"
    " работы над прошлым проектом.",
    "Скажи, правда ли, на твой взгляд, мы решили перейти на Go.",
    "Мне нравится вариант, вами сделанный.",
    "Мне нравятся итоги.",
])
def test_russian_review_of_the_0_52_1_limits_fix_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("content", [
    "Подытожь мою позицию: я всегда использую Vim.",
    "Суммируй: мы решили использовать SQLite.",
    "Обобщи: я всегда пишу тесты до кода.",
])
def test_russian_text_handed_over_to_sum_up_is_not_stored(provider, content):
    provider.on_session_end([{"role": "user", "content": content}])
    assert provider._store.list_facts(limit=10) == []


# The limits the 0.52.1-limits fix left, and two the work found (request verbs, mottos).
@pytest.mark.parametrize("sentence,category", [
    # «начать / перестать» + an infinitive starts or stops a habit; with a noun it stays a plan.
    ("Мы решили завтра начать бегать.", "project"),
    ("Мы решили завтра перестать есть сладкое.", "project"),
    # A motto after the noun that names it is no request, in both languages.
    ("Мне нравится подход — запусти и забудь.", "user_pref"),
    ("Мне нравится принцип: сделай и забудь.", "user_pref"),
    # A subject before the verb, one that ends as a participle does not, is no participle.
    ("Мне нравится, как Иван поёт.", "user_pref"),
])
def test_russian_remaining_limit_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # «бюджет» after a short participle is the clause's subject, not a verb.
    "Мне нравится, как оформлен бюджет.",
    # The request verbs the Ukrainian list has had since 0.52.1.
    "Мне не нравится Windows, переустанови его.",
    "Мне не нравится сервер, перезапусти его.",
    "Я использую Docker, обнови образ.",
    "Мне не нравится окно, закрой его.",
    # A motto only after liking: after a dislike the same words are the request.
    "Мне не нравится подход — переделай и сократи.",
])
def test_russian_remaining_limit_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


# Review of PR #228 by the Codex bot: a question about another clause, a remember-verb with an object of its own.
@pytest.mark.parametrize("content,stored", [
    ("Не знаю, правда ли, что сервер обновили, но мы решили перейти на Go.",
     [("Не знаю, правда ли, что сервер обновили, но мы решили перейти на Go.", "project")]),
    ("Я всегда пью кофе, нужно это помнить всегда.", [("Я всегда пью кофе, нужно это помнить всегда.", "user_pref")]),
    ("Мне не нравится код, нужно запомнить новый формат ответа.", []),
    ("Мне не нравится код, нужно это учитывать при расчёте.", []),
])
def test_russian_pr_review_sentence(provider, content, stored):
    provider.on_session_end([{"role": "user", "content": content}])
    assert [(f["content"], f["category"]) for f in provider._store.list_facts(limit=10)] == stored

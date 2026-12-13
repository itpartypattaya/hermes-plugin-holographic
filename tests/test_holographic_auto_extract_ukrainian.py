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
    # After the comma «як» opens a preference only for a thing that does something now (Unreleased); what the
    # assistant did, or a clause about «це», is a reply.
    "Мені подобається, як ти це зробив.",
    "Мені подобається, як це виглядає.",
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


def test_ukrainian_reply_followed_by_a_mene_preference_keeps_the_sentence(provider):
    # The remainder after the reply opens with «мені …» itself: it is tried without its leading space, as in Russian
    # («Мне нравится это, мне удобнее тёмная тема.»).
    sentence = "Мені подобається це, мені зручніше темна тема."
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert [fact["content"] for fact in provider._store.list_facts(limit=10)] == [sentence]


def test_ukrainian_reply_followed_by_a_project_rule_keeps_the_sentence(provider):
    # «правило проєкту» opens the sentence only; after a reply it opens the remainder, which counts the same.
    sentence = "I like that, правило проєкту — використовувати SQLite."
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert [fact["content"] for fact in provider._store.list_facts(limit=10)] == [sentence]


# Review of #224: each sentence below is a lasting preference or decision a Ukrainian speaker writes this way.
@pytest.mark.parametrize("sentence,category", [
    # Every gender and number of «улюблений», as «мой / моя / моё / мои любимый» are in Russian.
    ("Моя улюблена мова — Rust.", "user_pref"),
    ("Моє улюблене місто — Львів.", "user_pref"),
    ("Мої улюблені фільми — комедії.", "user_pref"),
    # «проект» is a common spelling next to «проєкт», in both project patterns.
    ("У проекті використовуємо Python 3.12.", "project"),
    ("Правило проекту — жодних force push.", "project"),
    ("До речі, правило проєкту — коміти англійською.", "project"),
    # The other habit and decision words the patterns list.
    ("Я віддаю перевагу коротким відповідям.", "user_pref"),
    ("Я ніколи не п’ю каву після обіду.", "user_pref"),
    ("Я зазвичай працюю зранку.", "user_pref"),
    ("Я користуюся Linux на роботі.", "user_pref"),
    ("Ми домовилися писати коміти англійською.", "project"),
    ("Ми обрали PostgreSQL для звітів.", "project"),
    ("У проєкті потрібен Python 3.12.", "project"),
    # A demonstrative that opens a longer object is not a pointer at the assistant's turn.
    ("Мені подобається ця тема інтерфейсу.", "user_pref"),
    # «підстав» / «постави» are also nouns («grounds», «postures»), not only requests.
    ("Мені не подобаються звільнення без пояснень, підстав для них часто немає.", "user_pref"),
    ("Мені подобається дизайн і постави персонажів.", "user_pref"),
    # «чи» blocks only the subject right after it: a later «чи я / чи ми» clause keeps the habit or decision.
    ("Я зазвичай працюю вдома, чи я сам, чи з колегами.", "user_pref"),
    ("Ми вирішили залишити SQLite, байдуже, чи ми змінюватимемо хостинг.", "project"),
    ("Ми ухвалили писати тести до коду.", "project"),
    ("У проєкті використовується Python 3.12.", "project"),
    # «перестав», «встав» are also the past tense («I stopped», «I got up»), not only requests.
    ("Мені більше подобається чай, перестав пити каву.", "user_pref"),
    ("Мені подобається ранок, встав о шостій і працюю.", "user_pref"),
    # «все, що …» opens a lasting preference, not a reply.
    ("Мені подобається все, що пов’язано з Rust.", "user_pref"),
    # A rule named as «our / the main» rule of the project still opens the sentence.
    ("Наше правило проєкту — коміти англійською.", "project"),
])
def test_ukrainian_review_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # A request after the object, in the imperative forms people use: a bare stem («виправ», «перевір»), «-уй»
    # («продовжуй», «перефразуй»), the plural «-те», and verbs the Russian list has («спробуй», «придумай»).
    "Мені не подобається заголовок, виправ його.",
    "Мені не подобається заголовок, виправте його.",
    "Мені не подобається висновок, перевір його.",
    "Мені не подобається лист, відправ інший.",
    "Мені не подобається приклад, встав інший.",
    "Мені подобається Vim, продовжуй.",
    "Мені подобається продовжуй",
    "Мені не подобається абзац, перефразуй його.",
    "Мені не подобається вступ, переформулюй.",
    "Мені не подобається текст, спробуй ще раз.",
    "Мені не подобається назва, придумай іншу.",
    "Мені не подобається колір, поміняй його.",
    "Мені не подобається заголовок, скоротіть його.",
    "Мені не подобається вступ, перефразуйте його.",
    "Мені не подобається заголовок, будь ласка, скороти його.",
    "Мені не подобається заголовок, треба коротше.",
    "Мені не подобається вступ, можеш переписати.",
    "Мені не подобається таблиця, залиш тільки два стовпці.",
    # «найкраще / краще за все» + an option or a day is a reply or a one-off, as «мне лучше всего этот / завтра».
    "Мені краще за все цей варіант.",
    "Мені найкраще цей.",
    "Мені найкраще підходить другий варіант.",
    "Мені краще за все завтра.",
    "Мені найкраще завтра після обіду.",
    "Мені найкраще в п’ятницю.",
    # Pointers at the assistant's options the Russian branch already knows.
    "Мені подобається той варіант.",
    "Мені подобається оцей варіант.",
    "Мені подобається те, що ти написав.",
    "Мені подобається те що вийшло.",
    "Мені подобається як вийшло.",
    "Мені подобаються всі варіанти.",
    "Мені подобаються обидва варіанти.",
    "Мені подобається перший і третій.",
    "Мені подобається другий варіант.",
    "Мені зручніше третього травня.",
    "Мені подобається варіант 2.",
    "Мені подобається все.",
    "Мені подобається що вийшло.",
    "Мені подобається в цілому.",
    "Мені подобається у другому.",
    "Мені подобається ідея.",
    "Мені подобається він.",
    "Мені подобається варіант №2.",
    "Мені подобається, ок.",
    "Мені подобається супер",
    "Мені подобається цей варіант більше.",
    "Мені зручніше так.",
    # The Ukrainian apostrophe comes as ’, ' or ʼ (U+02BC): a word with any of them is one word.
    "Мені подобається пʼятий варіант.",
    "Мені подобається п’ятий варіант.",
    "Мені подобається це інтерв’ю.",
    "Мені подобається це інтерв'ю.",
    # A question without «?»: «чи» or «або» in the clause, for the «мені» sentences and the habit / decision ones.
    "Мені подобається темна тема чи світла",
    "Чи ми вирішили залишити SQLite",
    "Скажи, чи я завжди використовую Vim",
    # «улюбленець» is a pet, not a favourite.
    "Мій улюбленець сьогодні захворів.",
    # «правило проекту» opens a project rule only at the start of the sentence.
    "Це правило проекту — тільки на шкоду.",
    "Translate правило проекту: use tabs.",
])
def test_ukrainian_review_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


# The PR author's probes of 0.52.0 (#224): everyday forms the first lists missed.
@pytest.mark.parametrize("sentence,category", [
    ("Мені найбільше подобається темна тема інтерфейсу.", "user_pref"),
    ("Мені імпонує темна тема.", "user_pref"),
    ("Я користуюсь Vim для правок.", "user_pref"),
    ("Я обираю Vim для правок.", "user_pref"),
    ("Я вибираю короткі відповіді без списків.", "user_pref"),
    ("Ми домовились використовувати SQLite для цього проєкту.", "project"),
    ("Правила проєкту — жодних force push.", "project"),
    ("Наші правила проєкту: коміти англійською.", "project"),
    # «замість» is a preposition, not a request; «чи» in the middle is «or».
    ("Мені подобається чай замість кави.", "user_pref"),
    ("Я зазвичай п’ю чай чи каву.", "user_pref"),
    # Review of the fix: «3D» is not an option number, and «чи» after a word and a comma may still be «or».
    ("Мені більше подобається 3D версія.", "user_pref"),
    ("Чай, чи радше кава, — ось що я зазвичай п’ю вранці.", "user_pref"),
])
def test_ukrainian_author_probe_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # A request after the object, with the verbs people use for settings and files.
    "Мені не подобається шумний інтерфейс, увімкни темну тему.",
    "Мені не подобається звук, вимкни його.",
    "Мені подобається Vim, запусти його.",
    "Мені не подобається сервер, зупини його.",
    "Мені подобається конфіг, онови його.",
    "Мені подобається тема, покращ її.",
    "Мені подобається Vim, скинь конфіг.",
    "Мені подобається Vim, перезавантаж сервіс.",
    "Мені подобається Vim, закрий вікно.",
    "Мені подобається редактор, відкрий файл.",
    "Мені подобається схема, прикріпи її до листа.",
    "Мені не подобається абзац, виріж його.",
    # A reply by option number with its ordinal ending, as «2-й вариант» in Russian.
    "Мені подобається 2-й варіант.",
    "Мені подобається 3-я версія.",
    # The new verbs and degree words keep the reply rules.
    "Мені найбільше подобається цей варіант.",
    "Мені імпонує цей варіант.",
    # A sentence that opens with «чи» is a question, with words between «чи» and the subject too.
    "Чи зазвичай я використовую Vim",
    "Скажи, чи справді ми вирішили залишити SQLite",
    "Скажи мені будь ласка, чи справді я користуюсь Vim",
    # «я обираю / вибираю» + the assistant's option is a choice, not a habit, as «я использую это» is in Russian.
    "Я обираю другий варіант.",
    "Я вибираю цей.",
    "Я теж обираю варіант Б.",
    # A request after the rule's dash is a request.
    "Правила проєкту — надішли мені їх.",
])
def test_ukrainian_author_probe_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


# Second review of the fix: «чи» marks a question only in the subject's own clause, an imperative is a fine way to
# state a rule, and «використовую / волію» + an object stays a habit.
@pytest.mark.parametrize("sentence,category", [
    ("Чи то вранці, чи ввечері — я завжди п’ю каву.", "user_pref"),
    ("Чи вдома, чи в офісі, я завжди використовую Vim.", "user_pref"),
    ("Чи не щодня я використовую Vim для правок.", "user_pref"),
    ("Не знаю, чи це важливо, але я завжди використовую Vim.", "user_pref"),
    ("Байдуже, чи це модно: я завжди використовую Vim.", "user_pref"),
    ("Питання, чи варто це робити, закрите: ми вирішили залишити SQLite.", "project"),
    ("Чимало часу я завжди витрачаю на тести.", "user_pref"),
    ("Правило проєкту — перевір тести перед комітом.", "project"),
    ("Головні правила проєкту — коміти англійською.", "project"),
    ("Я використовую останню версію.", "user_pref"),
    ("Я використовую це щодня.", "user_pref"),
    ("Я волію перший поверх.", "user_pref"),
    ("Мені подобається 64-біт версія.", "user_pref"),
    ("Мені імпонують короткі відповіді.", "user_pref"),
    ("Мені найменше подобаються довгі списки.", "user_pref"),
    # A bracket, a spaced hyphen and «…» end a clause too.
    ("На роботі (навіть удома) я завжди використовую Vim.", "user_pref"),
    ("Чи вдома, чи в офісі - я завжди використовую Vim.", "user_pref"),
    # An imperative with an object of its own states a rule.
    ("Правило проєкту — онови його перед кожним релізом.", "project"),
])
def test_ukrainian_second_review_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    "А чи справді ми вирішили залишити SQLite",
    "Скажи, будь ласка, чи справді ми вирішили залишити SQLite",
    "Не пам’ятаю, чи справді ми вирішили залишити SQLite",
    "Я вибираю його.",
    "Я користуюсь цим.",
    "Мені подобається 2й варіант.",
    "Мені не подобається тема, ввімкни темну.",
    "Мені не подобається сервер, перезапусти його.",
    "Мені не подобається версія, встанови оновлення.",
    "Мені не подобається шрифт, налаштуй його.",
    "Мені не подобається приклад, знайди інший.",
    "Мені не подобається таблиця, створи нову.",
    "Мені не подобається файл, завантаж інший.",
    "Мені не подобається тема, віднови стару.",
    # A quote opens a clause; «чи не я / ми» asks («isn't it me who…»), unlike «чи не щодня».
    "Скажи: «Чи справді я завжди використовую Vim»",
    "Чи не я завжди нагадую тобі про дедлайни",
    "Правила проєкту — будь ласка, надішли мені їх.",
    "Я вибираю 2-гу версію.",
    "—Я вибираю його.",
])
def test_ukrainian_second_review_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


# Third review: «чи» asks only when it opens its clause (after «а / і / ну» at most); between two words it is «or».
@pytest.mark.parametrize("sentence,category", [
    ("Рано чи пізно я завжди повертаюся до Vim.", "user_pref"),
    ("Так чи інакше ми вирішили залишити SQLite.", "project"),
    ("Вдома чи в офісі я завжди використовую Vim.", "user_pref"),
    ("Чай чи каву я зазвичай п’ю вранці.", "user_pref"),
    ("1) я завжди пишу тести до коду.", "user_pref"),
    ("У Vim (мій редактор) я завжди вмикаю нумерацію.", "user_pref"),
    ("Чи то вранці, чи ввечері … я завжди п’ю каву.", "user_pref"),
])
def test_ukrainian_third_review_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    "Ну чи ми вирішили залишити SQLite",
    "Скажи; чи я завжди використовую Vim",
    "Правила проєкту — надішли нам їх.",
    "Я вибираю 3-тю версію.",
    "Я користуюсь ним.",
    "Я волію так.",
    "Я використовую це.",
    "Мені найменше подобається цей варіант.",
    "Мені не подобається файл, завантажи інший.",
])
def test_ukrainian_third_review_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


# Known limits kept after 0.52.0 «as in the Russian branch», fixed in both languages: see the Russian twins in
# test_holographic_auto_extract_russian.py.
@pytest.mark.parametrize("sentence,category", [
    ("Мені подобається перший сніг.", "user_pref"),
    ("Мені імпонує перший сніг.", "user_pref"),
    ("Мені подобається, коли правила прості й потрібно думати самостійно.", "user_pref"),
    ("Мені подобаються такі книги, у яких немає щасливого кінця.", "user_pref"),
    ("Мені найкраще в середу працюється з дому.", "user_pref"),
    ("Мені подобається працювати з тобою.", "user_pref"),
    # «запусти», «зміни», «переклади» are nouns here, items of the list, not requests to the assistant.
    ("Мені подобаються колядки й запусти.", "user_pref"),
    ("Мені не подобаються конфлікти, зміни в останній момент і дедлайни.", "user_pref"),
    ("Мені подобаються книги, переклади і вірші.", "user_pref"),
])
def test_ukrainian_known_limit_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    "Мені подобається цей варіант оформлення.",
    "Мені імпонує запропонований тобою варіант.",
    "Я користуюсь Vim, скинь налаштування.",
    "Ми вирішили сьогодні повечеряти о сьомій.",
    "Мені найкраще завтра о сьомій вечора.",
    # The same words as a request: an object right after it, or alone after a comma.
    "Мені не подобаються кольори, зміни їх.",
    "Мені не подобаються заголовки, переклади.",
    # After «і» and a word that is no plural it is the request.
    "Мені подобається Vim і запусти.",
])
def test_ukrainian_known_limit_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("content", [
    "Переклади, будь ласка: я зазвичай працюю зранку.",
    "Переклади англійською:\n\nЯ зазвичай працюю зранку. Ми вирішили використовувати SQLite.",
])
def test_ukrainian_text_handed_over_to_translate_is_not_stored(provider, content):
    provider.on_session_end([{"role": "user", "content": content}])
    assert provider._store.list_facts(limit=10) == []


# Review of the known-limits fix (Codex, Fable), as in Russian.
@pytest.mark.parametrize("sentence,category", [
    ("Я користуюсь айфоном, але хочу перейти на андроїд.", "user_pref"),
    ("Ми вирішили перевіряти схему на вихідних даних пайплайна.", "project"),
    ("Мені подобається користуватися тобою для перевірки текстів.", "user_pref"),
    ("Мені подобається цей варіант оформлення і я завжди використовую темну тему.", "user_pref"),
])
def test_ukrainian_review_of_the_limits_fix_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    "Мені подобається, коли все працює й давай залишимо цей заголовок.",
    # A request with its object: «переклади перший абзац» after a singular noun is the verb.
    "Мені не подобається текст, переклади перший абзац і заголовок.",
    "Мені найкраще завтра ближче до вечора.",
    "Мені подобається такий варіант, який ти запропонував першим.",
    # The locative with «ц» and the genitive plural of an option's noun.
    "Мені подобається у другому блоці.",
    "Мені зручніше в другій чернетці.",
    "Мені подобається друга обкладинка.",
    "Мені подобаються ці п’ять зображень для обкладинки.",
])
def test_ukrainian_review_of_the_limits_fix_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("content,stored", [
    ("Перевір https://example.com/page. До речі, я волію короткі відповіді.", ["До речі, я волію короткі відповіді."]),
    ("Переклади для README.md: Я зазвичай працюю зранку.", []),
])
def test_ukrainian_text_handed_over_is_told_from_an_address(provider, content, stored):
    provider.on_session_end([{"role": "user", "content": content}])
    assert [fact["content"] for fact in provider._store.list_facts(limit=10)] == stored


def test_ukrainian_choice_with_degree_words_stays_linear():
    """Codex: «Я обираю цей варіант » × n + «більше » × n made one _reaction search quadratic once an option's noun
    took any number of words after it; 2 s at n = 256 against 2 ms before."""
    import time

    from hermes_plugin_holographic import _reaction
    text = "Я обираю цей варіант " * 256 + "більше " * 256 + "#"
    start = time.perf_counter()
    _reaction(text)
    assert time.perf_counter() - start < 0.2


# Known limits of 0.52.1, fixed in both languages (see the Russian twins).
@pytest.mark.parametrize("sentence,category", [
    ("Ми вирішили завтра перейти на Go.", "project"),
    ("Я завжди п’ю каву, треба це пам’ятати.", "user_pref"),
    ("Мені подобається темна тема, потрібно це запам’ятати.", "user_pref"),
    ("Мені подобається, як працює Vim.", "user_pref"),
    ("Мені подобається результат тренувань.", "user_pref"),
    # Two spaces around the comma or «і» of a list of plurals keep the list.
    ("Мені подобаються книги,  переклади і вірші.", "user_pref"),
    ("Мені подобаються колядки  й запусти.", "user_pref"),
    ("Не знаю, чи це важливо, але я завжди п’ю каву.", "user_pref"),
])
def test_ukrainian_limit_of_0_52_1_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    "Мені подобається варіант, зроблений вами.",
    "Мені подобається результат.",
    # «чи» before a parenthesis, or «чи правда, що …», asks.
    "Скажи, чи, на твою думку, ми вирішили перейти на Go.",
    "Чи правда, що ми вирішили перейти на Go.",
    "Чи правда, що я завжди п’ю каву.",
    # «та» joins a request as «і» does.
    "Мені не подобається текст, та переклади його.",
    # Two spaces do not make a request a list.
    "Мені не подобаються кольори,  зміни їх.",
    "Ми вирішили завтра повечеряти о сьомій.",
])
def test_ukrainian_limit_of_0_52_1_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


@pytest.mark.parametrize("content", [
    "Перекажи, будь ласка: я зазвичай працюю зранку.",
    "Підсумуй: ми вирішили використовувати SQLite.",
])
def test_ukrainian_text_handed_over_to_retell_is_not_stored(provider, content):
    provider.on_session_end([{"role": "user", "content": content}])
    assert provider._store.list_facts(limit=10) == []


# Review of the 0.52.1-limits fix (Codex, Fable), as in Russian.
@pytest.mark.parametrize("sentence,category", [
    ("Не пам’ятаю, чи казали, що сервер уже оновили, але ми вирішили перейти на Go.", "project"),
    ("Не знаю, чи пам’ятаєш ти, що я ніколи не їм м’яса.", "user_pref"),
    ("Не знаю, чи правда, але я завжди п’ю каву.", "user_pref"),
    # The last item of a list after «та» with words after it.
    ("Мені подобаються оповідання та переклади з польської.", "user_pref"),
    ("Мені подобається чай, заварений тобою в чайнику, а не в чашці.", "user_pref"),
    ("Мені подобається результат, а не процес.", "user_pref"),
])
def test_ukrainian_review_of_the_0_52_1_limits_fix_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    "Ми вирішили завтра почати зустріч на годину раніше.",
    "Ми домовилися почати завтра о десятій.",
    "Мені не подобається дизайн, потрібно враховувати бренд.",
    "Я завжди зберігаю чек, треба врахувати доставку під час розрахунку.",
    "Мені подобається, як виглядає результат.",
    "Мені подобається, як усе працює.",
    "Мені подобається, як звучить другий.",
    # «моє» is no verb.
    "Мені подобається, як зроблено моє резюме.",
    "Мені подобаються підсумки.",
])
def test_ukrainian_review_of_the_0_52_1_limits_fix_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


def test_ukrainian_text_handed_over_to_sum_up_is_not_stored(provider):
    provider.on_session_end([{"role": "user", "content": "Узагальни: я завжди використовую Vim."}])
    assert provider._store.list_facts(limit=10) == []


# The limits the 0.52.1-limits fix left, as in Russian.
@pytest.mark.parametrize("sentence,category", [
    # The third person in «-е» («пише», «пахне») when no neuter noun follows it.
    ("Мені подобається, як пише Жадан.", "user_pref"),
    ("Мені подобається, як пахне хліб.", "user_pref"),
    ("Ми вирішили завтра почати бігати.", "project"),
    ("Мені подобається підхід — запусти і забудь.", "user_pref"),
])
def test_ukrainian_remaining_limit_sentence_is_stored(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]


@pytest.mark.parametrize("sentence", [
    # «нове» before a neuter noun is its adjective.
    "Мені подобається, як зроблено нове оновлення.",
    # A choice of any length is a reply, as the «мені подобається, як …» one is.
    "Я обираю як ти пояснив різницю між старим і новим підходом до розробки внутрішніх сервісів для нашої"
    " невеликої команди та ще навів кілька дуже вдалих прикладів з практики роботи над минулим проєктом у нашій"
    " компанії.",
    "Мені не подобається підхід — перероби і скороти.",
])
def test_ukrainian_remaining_limit_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


# Review of PR #228 by the Codex bot, as in Russian.
@pytest.mark.parametrize("content,stored", [
    ("Не знаю, чи правда, що сервер оновили, але ми вирішили перейти на Go.",
     [("Не знаю, чи правда, що сервер оновили, але ми вирішили перейти на Go.", "project")]),
    ("Мені не подобається код, треба запам’ятати новий формат відповіді.", []),
])
def test_ukrainian_pr_review_sentence(provider, content, stored):
    provider.on_session_end([{"role": "user", "content": content}])
    assert [(f["content"], f["category"]) for f in provider._store.list_facts(limit=10)] == stored


def test_ukrainian_choice_with_a_how_clause_stays_linear():
    """«я обираю як працює» × n + «#»: the reply's words after «як» had no bound, so each «як» read the rest of the
    line (0.6 s at n = 512 in 0.52.1, 1.4 s with the first «як»-clause check); both are read in steps of fixed size."""
    import time

    from hermes_plugin_holographic import _reaction
    text = "я обираю як працює " * 512 + "#"
    start = time.perf_counter()
    _reaction(text)
    assert time.perf_counter() - start < 0.2

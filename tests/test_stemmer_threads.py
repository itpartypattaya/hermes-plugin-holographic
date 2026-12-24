"""Issue #274: two turns start in one gateway process at the same moment (cron jobs of the same minute).

Requirements, in the person's words:
- both turns get their facts: neither goes on without them because the other was reading words at that moment;
- a word means the same whether one turn reads it or two do: a wrong stem says nothing and stays in the cache.

A Snowball stemmer keeps the word it works on, and its place in it, on itself; the plugin has one per language."""

from __future__ import annotations

import logging
import sys
import threading

import pytest

pytest.importorskip("numpy")
pytest.importorskip("snowballstemmer")

from hermes_plugin_holographic import HolographicMemoryProvider, text
from hermes_plugin_holographic.store import MemoryStore

# one text per way to a stemmer: stem (ru, en), the Arabic keys (_keys), words stemmed as written (_native_stems: tr),
# a word with ı in a text of another language (_undotted)
TEXTS = {
    "ru": "расходы показами напоминание договорились переезжает синхронизация рассказывала путешествиями",
    "en": "the travelling neighbours were discussing organizations and generalizations beautifully",
    "ar": "المكتبات والمدرسون يكتبون الرسائل للمهندسين ويسافرون بالسيارات",
    "tr": "bir toplantılarımızdan arkadaşlarımızla konuşuyorduk ve kitaplarındaki değerlendirmeler",
    "undotted": "the Kadıköylülerinden travelling Işıklarımızdan organizations Kapalıçarşılardan",
}


@pytest.fixture
def often():
    """Threads change places every few steps instead of every 5 ms: what happens once in a day of cron jobs happens in
    a second. The words and the stemmers are the real ones."""
    before = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(before)


def _forget_words():
    """What a word was read as, forgotten: a gateway meets new words all day."""
    for value in vars(text).values():
        if getattr(value, "__module__", None) == text.__name__ and hasattr(value, "cache_clear"):
            value.cache_clear()


def _at_once(*jobs) -> list:
    """The jobs in threads of their own, started together; what each returned, or the exception it ended with."""
    start, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def run(i):
        start.wait()
        try:
            out[i] = jobs[i]()
        except Exception as exc:  # noqa: BLE001 - returned, and compared with what the job should have returned
            out[i] = exc

    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(jobs))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not any(t.is_alive() for t in threads), "a thread never came back"
    return out


@pytest.mark.parametrize("lang", TEXTS)
def test_words_read_by_two_turns_at_once_have_the_keys_one_turn_gives_them(often, lang):
    words = TEXTS[lang].split()

    def read(order):
        return lambda: {w: [t.keys for t in text.analyze(f"{w} {TEXTS[lang]}").words] for w in order}

    _forget_words()
    alone = read(words)()
    assert all(any(len(keys) > 1 for keys in found) for found in alone.values()), "the fixture: no word has a stem"
    for _ in range(15):
        _forget_words()
        assert _at_once(read(words), read(words[::-1])) == [alone, alone]
        assert read(words)() == alone  # nor is a wrong one left in the cache


def test_two_turns_that_start_at_once_both_get_their_facts(often, tmp_path, caplog):
    facts = {"Соседи договорились о расходах на синхронизацию календарей":
             "О каких расходах договаривались соседи, что с синхронизацией календаря?",
             "Бабушка рассказывала о путешествиях с напоминаниями":
             "Что бабушка рассказывает про путешествие и напоминание?"}
    turns = []
    try:
        for i in range(len(facts)):  # two sessions of one process, on one store
            p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64,
                                                  "prefetch_repeat_turns": 0})
            p.initialize(session_id=f"job{i}")
            turns.append(p)
        for fact in facts:
            turns[0].handle_tool_call("fact_store", {"action": "add", "content": fact})
        questions = list(facts.values())
        with caplog.at_level(logging.WARNING):
            for _ in range(15):
                _forget_words()
                blocks = _at_once(*(lambda p=p, q=q: p.prefetch(q) for p, q in zip(turns, questions)))
                assert [fact in str(block) for fact, block in zip(facts, blocks)] == [True, True], (blocks, caplog.text)
        assert "recall before a turn failed" not in caplog.text
    finally:
        for p in turns:
            p.shutdown()
        MemoryStore._shared.clear()

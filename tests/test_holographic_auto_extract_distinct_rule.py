"""auto_extract keeps a rule that differs from a stored one by a step, a word or the order (found in the review of
#251): such a sentence was taken for a restatement — 70 % of the words shared — and dropped without a trace, while a
sentence stored twice is only a duplicate for `review` to show."""
from __future__ import annotations

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def stored(tmp_path):
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True})
    p.initialize(session_id="s1")

    def run(*sentences):
        for sentence in sentences:
            p.on_session_end([{"role": "user", "content": sentence}])
        return sorted(f["content"] for f in p._store.list_facts(limit=10))
    yield run
    p.shutdown()


@pytest.mark.parametrize("first, second", [
    # a step more, a step less
    ("I always want you to edit, commit, push.", "I always want you to edit, stage, commit, push."),
    ("I always want you to edit, stage, commit, push.", "I always want you to edit, commit, push."),
    ("I prefer green tea without sugar in the morning.", "I prefer green tea without sugar in the morning at work."),
    ("Мы решили писать тесты, ревью, релиз и анонс.", "Мы решили писать тесты, ревью, линтер, релиз и анонс."),
    # a function word that carries the sense
    ("I prefer to commit before the push.", "I prefer to commit after the push."),
    ("Мы решили делать бэкап до обновления сервера.", "Мы решили делать бэкап после обновления сервера."),
    # the same words the other way round
    ("I prefer to run the tests before the build.", "I prefer to run the build before the tests."),
    # a number, a sign
    ("We decided to keep backups of the server.", "We decided to keep 3 backups of the server."),
    ("I prefer C++ for the new service.", "I prefer C# for the new service."),
    ("我偏好所有回覆一律使用繁體中文與台灣用語。", "我偏好所有郵件回覆一律使用繁體中文與台灣用語。"),
])
def test_a_rule_of_its_own_is_stored(stored, first, second):
    assert stored(first, second) == sorted([first, second])


@pytest.mark.parametrize("first, second", [
    ("I prefer green tea without sugar in the morning.", "I prefer green tea without sugar in the mornings!"),
    ("I always want you to edit, commit, push.", "i always want you to edit, commit, push"),
    ("Мы решили делать бэкап до обновления сервера.", "Мы решили делать бэкапы до обновления сервера"),
    ("我偏好所有回覆一律使用繁體中文與台灣用語。", "我偏好所有的回覆都一律使用繁體中文與台灣用語。"),
    ("저는 커피를 선호해요.", "저는 커피를 선호해요!"),
])
def test_the_same_words_again_are_stored_once(stored, first, second):
    assert stored(first, second) == [first]

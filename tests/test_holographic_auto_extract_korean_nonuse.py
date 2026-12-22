"""A named subject's non-use decision is kept as a project decision (issue #252)."""

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def stored(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="korean-nonuse")

    def run(text):
        instance.on_session_end([{"role": "user", "content": text}])
        return [(fact["content"], fact["category"]) for fact in instance._store.list_facts(limit=10)]
    yield run
    instance.shutdown()


@pytest.mark.parametrize("sentence", [
    # The live example from issue #252.
    "hermes-mobile-app-connector는 사용 안 할 거야.",
    "hermes-mobile-app-connector는 사용하지 않을 거야.",
    "hermes-mobile-app-connector는 안 쓸 거야.",
    "hermes-mobile-app-connector는 사용 안 해.",
    "hermes-mobile-app-connector는 쓰지 않을 거예요.",
    "hermes-mobile-app-connector는 사용안할거야.",
    "hermes-mobile-app-connector는 안 사용할 거야.",
    "hermes-mobile-app-connector는 이용하지 않을 거예요.",
    "hermes-mobile-app-connector는 사용하지 않아요.",
    "hermes-mobile-app-connector는 사용 안 할게요.",
    "hermes-mobile-app-connector는 사용하지 않을게요.",
    "hermes-mobile-app-connector는 사용하지 않겠어.",
    "hermes-mobile-app-connector는 사용 안 할 예정이야.",
    "hermes-mobile-app-connector는 안 쓸 예정이야.",
    # A lasting modifier before the non-use verb.
    "hermes-mobile-app-connector는 앞으로 사용 안 할 거야.",
    "hermes-mobile-app-connector는 앞으로도 사용 안 할 거야.",
    "hermes-mobile-app-connector는 더 이상 사용하지 않을 거야.",
    "hermes-mobile-app-connector는 이제 안 쓸 거야.",
    "hermes-mobile-app-connector는 계속 사용 안 할 거야.",
    # A decision expressed with «-기로 하다».
    "hermes-mobile-app-connector는 사용하지 않기로 했어.",
    "hermes-mobile-app-connector는 사용 안 하기로 했어.",
    "hermes-mobile-app-connector는 사용 안 하기로 결정했어.",
    "hermes-mobile-app-connector는 사용하지 않기로 결정했어요.",
    "hermes-mobile-app-connector는 안 쓰기로 했어요.",
    "hermes-mobile-app-connector는 사용을 안 하기로 했어요.",
    # A Korean tool noun as the topic subject.
    "커넥터는 사용하지 않을 거야.",
    "앱은 사용 안 할 거야.",
    # A collective decision with the thing as an object.
    "우리는 hermes-mobile-app-connector를 사용하지 않을 거야.",
    "저희는 이 도구를 쓰지 않을 거예요.",
])
def test_named_subject_nonuse_decision_is_stored(stored, sentence):
    assert stored(sentence) == [(sentence, "project")]


@pytest.mark.parametrize("sentence", [
    # A question is not a decision, with or without «?».
    "hermes-mobile-app-connector는 사용 안 할 거야?",
    "hermes-mobile-app-connector는 사용 안 하나요",
    "hermes-mobile-app-connector는 뭐 사용 안 할 거야",
    "hermes-mobile-app-connector는 앞으로 사용 안 할 거야?",
    "hermes-mobile-app-connector는 사용하지 않기로 했어?",
    # A request is not a decision.
    "hermes-mobile-app-connector는 사용 안 하게 해줘.",
    "hermes-mobile-app-connector는 사용하지 않게 해주세요.",
    "hermes-mobile-app-connector는 앞으로 사용 안 하게 해줘.",
    # Somebody else's decision.
    "그는 hermes-mobile-app-connector를 사용하지 않을 거야.",
    "철수는 사용 안 할 거야.",
    "동료는 hermes-mobile-app-connector를 사용 안 할 거야.",
    # A one-off or a past event.
    "hermes-mobile-app-connector는 어제 사용 안 했어.",
    "hermes-mobile-app-connector는 오늘은 사용 안 할 거야.",
    "hermes-mobile-app-connector는 당분간 사용 안 할 거야.",
    "hermes-mobile-app-connector는 내일 사용 안 할 거야.",
    # A reply pointing at the assistant's option.
    "우리는 이거를 사용하지 않을 거야.",
])
def test_not_a_named_nonuse_decision(stored, sentence):
    assert stored(sentence) == []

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


@pytest.mark.parametrize("sentence", [
    # Polite, formal and note endings; a tool noun after its name; «글» and «돈» inside other words and phrases.
    "Docker는 안 써요",
    "Docker는 사용 안 해요",
    "Docker는 사용 안 합니다",
    "Docker는 안 씁니다",
    "Docker는 안 쓴다",
    "Docker는 사용 안 함",
    "Docker는 사용하지 않습니다",
    "Docker는 사용하지 않음",
    "Docker는 사용 안 하겠습니다",
    "Docker는 안 쓰겠어요",
    "Docker 플러그인은 사용 안 할 거야",
    "카카오톡 앱은 안 쓸 거예요",
    "우리는 Docker를 안 쓸 거야.",
    "우리는 앞으로 Docker를 쓰지 않을 거야",
    "우리는 Docker를 더 이상 안 써요",
    "우리는 돈 관리 앱을 안 쓸 거야",
    "우리는 구글을 안 쓸 거야",
    "우리는 이메일을 사용하지 않을 거야",
    "저희는 Redis를 사용 안 합니다",
    "앱은 사용 안 할 거야",
])
def test_every_ending_and_a_named_tool_noun(stored, sentence):
    assert stored(sentence) == [(sentence, "project")]


@pytest.mark.parametrize("sentence", ["John은 사용 안 할 거야.", "Google은 사용하지 않아요."])
def test_a_name_in_latin_script_is_taken_for_a_tool(stored, sentence):
    """A known limit (README): 은 / 는 marks a person and a tool alike."""
    assert stored(sentence) == [(sentence, "project")]


@pytest.mark.parametrize("sentence", [
    # 쓰다 to write, to spend, to wear, to mind; the «안» of «초안»; 애쓰다; fragments, half a question, reported words;
    # nothing named; reuse is not use.
    "우리는 초안 쓸 거야.",
    "우리는 초안을 쓸 거야",
    "우리는 초안을 안 쓸 거야",
    "우리는 신경 안 써.",
    "우리는 돈을 안 써.",
    "우리는 편지를 안 쓸 거야.",
    "우리는 마스크 안 써.",
    "우리는 돈을 앞으로 안 쓸 거야",
    "우리는 돈을 쓰지 않을 거야",
    "우리는 애쓰지 않을 거야",
    "우리는 너무 애쓰지 않아요",
    "Docker는 안 쓸",
    "Docker는 사용 안 하",
    "Docker는 안 쓸지",
    "Docker는 안 쓰래",
    "Docker는 안 쓰지",
    "Docker는 사용 안 할지",
    "Docker는 안 쓰다",
    "Docker는 사용 안 하음",
    "Docker는 사용하지 않을",
    "우리는 안 쓸 거야",
    "우리는 더 이상 안 쓸 거야",
    "우리는 앞으로 사용 안 할 거야",
    "우리는 이제 안 써",
    "이런 앱은 안 써",
    "다른 앱은 안 써",
    "오늘 앱은 사용 안 할 거야",
    "이 앱은 안 써",
    "철수는 안 써",
    "우리는 Docker를 재사용하지 않을 거야",
    "Docker는 재사용하지 않아요",
    "Docker는 안 쓸 거야?",
    "Docker는 안 썼어",
])
def test_other_senses_fragments_and_nothing_named_stay_out(stored, sentence):
    assert stored(sentence) == []

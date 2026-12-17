"""Korean preferences and decisions follow the existing opt-in extraction path (issue #234)."""

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="korean-extraction")
    yield instance
    instance.shutdown()


@pytest.mark.parametrize("sentence,category", [
    # The two sentences from issue #234.
    ("저는 탭 들여쓰기를 선호해요.", "user_pref"),
    ("우리는 PostgreSQL로 하기로 했어요.", "project"),
    # Preferences: polite and plain declarative endings, 하-verbs and the contracted 쓰다 / 즐기다.
    ("나는 탭 들여쓰기를 선호합니다.", "user_pref"),
    ("저는 다크 모드를 좋아해요.", "user_pref"),
    ("제가 좋아하는 색은 파란색이에요.", "user_pref"),
    ("저는 커피를 좋아합니다.", "user_pref"),
    ("저는 Vim을 주로 사용해요.", "user_pref"),
    ("저는 Vim을 써요.", "user_pref"),
    ("저는 매일 커피를 마셔요.", "user_pref"),
    ("저는 이 편집기를 주로 사용해요.", "user_pref"),
    ("저는 이 편집기에서 Vim을 사용해요.", "user_pref"),
    ("저는 아침에 일하는 편이에요.", "user_pref"),
    ("저는 커피를 항상 마셔요.", "user_pref"),
    ("저는 주말에 등산을 즐겨요.", "user_pref"),
    ("제 취향은 미니멀한 디자인이에요.", "user_pref"),
    ("저는 커피가 좋아요.", "user_pref"),
    # A short lead-in before the subject and a list marker are allowed, as in the other languages.
    ("사실 저는 탭 들여쓰기를 선호해요.", "user_pref"),
    ("아, 저는 Vim을 주로 사용해요.", "user_pref"),
    ("- 저는 다크 모드를 좋아해요.", "user_pref"),
    # Decisions: 하기로 했어요 / 결정했어요 / 정했어요, and the project as the subject.
    ("우리는 PostgreSQL로 하기로 했어요.", "project"),
    ("우리는 Go를 사용하기로 결정했어요.", "project"),
    ("저희는 Rust를 쓰기로 했습니다.", "project"),
    ("우리는 탭을 쓰기로 정했어요.", "project"),
    ("우리는 SQLite로 정했어요.", "project"),
    ("우리 팀은 PostgreSQL로 하기로 했어요.", "project"),
    ("이 프로젝트는 Python 3.12를 사용해요.", "project"),
    ("프로젝트에서는 탭을 써요.", "project"),
    ("프로젝트 규칙은 커밋 전에 테스트를 돌리는 거예요.", "project"),
    ("우리 팀 규칙은 탭을 쓰는 거예요.", "project"),
])
def test_korean_sentence_is_stored_verbatim_with_its_category(provider, sentence, category):
    provider.on_session_end([{"role": "user", "content": sentence}])
    facts = provider._store.list_facts(limit=10)
    assert [(fact["content"], fact["category"]) for fact in facts] == [(sentence, category)]
    assert facts[0]["trust_score"] == pytest.approx(0.4)


@pytest.mark.parametrize("sentence", [
    # A question is not a preference, with or without a question mark.
    "저는 탭 들여쓰기를 선호해요?",
    "저는 탭 들여쓰기를 선호하나요",
    "저는 커피를 좋아할까요",
    "저는 뭘 좋아해요",
    "저는 뭐가 좋아요.",
    "제가 좋아하는 색은 뭐예요.",
    "제 취향은 무엇이에요.",
    "저는 누가 좋아요.",
    "저는 어디에 사는 게 좋아요.",
    "우리는 PostgreSQL로 하기로 했어요?",
    "우리는 뭐 하기로 했어요",
    "우리는 뭘로 하기로 했어요.",
    "프로젝트 규칙은 뭐예요?",
    # Somebody else's preference: first person only.
    "그는 커피를 좋아해요.",
    "그녀는 Vim을 선호합니다.",
    "동료가 다크 모드를 좋아해요.",
    "우리 엄마는 파란색을 선택했어요.",
    # A reply to the assistant points at its turn and says nothing on its own.
    "저는 이게 좋아요.",
    "저는 그게 좋아해요.",
    "저는 그거 좋아요.",
    "저는 이걸 선호해요.",
    "저는 이 프로젝트를 좋아해요.",
    "저는 이것을 좋아해요.",
    "저는 그것을 좋아해요.",
    "저는 이거를 좋아해요.",
    # A request after the preference is not the preference.
    "저는 탭 들여쓰기를 선호해요, 바꿔주세요.",
    "저는 다크 모드를 좋아해요, 바꿔주세요.",
    "제가 좋아하는 색은 파란색이에요, 바꿔줘요.",
    "제 취향은 미니멀한 디자인이에요, 수정해줘요.",
    # Not a preference: an adverb before a state, and a project rule that negates, defers or asks.
    "저는 정말 항상 피곤해요.",
    "저는 정말 보통 사람이에요.",
    "프로젝트 규칙은 없어요.",
    "프로젝트 규칙은 아직 정하지 않았어요.",
    "프로젝트 규칙은 무시해주세요.",
    "프로젝트 규칙은 참고만 하세요.",
    # A statement about another subject, or a sentence with no first-person subject.
    "탭 들여쓰기를 선호해요.",
    "PostgreSQL로 하기로 했어요.",
    # Not extraction patterns: descriptions and questions phrased differently.
    "저는 아침에 일해요.",
    "이 프로젝트는 Python 3.12를 사용하나요",
    # A text handed over to translate is not the person's own statement.
    "Translate: 저는 탭 들여쓰기를 선호해요.",
])
def test_korean_question_request_or_reaction_sentence_is_not_stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    assert provider._store.list_facts(limit=10) == []


def test_korean_extraction_stays_opt_in(tmp_path):
    instance = HolographicMemoryProvider(config={"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64})
    instance.initialize(session_id="korean-no-extraction")
    try:
        instance.on_session_end([{"role": "user", "content": "저는 탭 들여쓰기를 선호해요."}])
        assert instance._store.list_facts(limit=10) == []
    finally:
        instance.shutdown()

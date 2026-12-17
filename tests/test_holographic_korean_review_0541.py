"""What the review of 0.54.0 found in the Korean rules (Antigravity): other people's choices, answers to the assistant and
questions are no facts; a verb is found by its own forms only; a «안» after a place is still "not" before a verb."""
import pytest

import hermes_plugin_holographic.text as text
from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.retrieval import FactRetriever


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True})
    instance.initialize(session_id="korean-0541")
    yield instance
    instance.shutdown()


def stored(provider, sentence):
    provider.on_session_end([{"role": "user", "content": sentence}])
    return [fact["content"] for fact in provider._store.list_facts(limit=10)]


@pytest.mark.parametrize("sentence", [
    "저희 엄마는 파란색을 선택했어요.",  # my mother chose, not we
    "저희 아내는 부산으로 이사하기로 결정했어요.",
    "저희 고객사는 AWS를 도입했어요.",
    "우리는 그걸로 바꾸기로 했어요.",  # points at the assistant's option
    "우리는 그 방법으로 진행하기로 했어요.",
    "우리는 이 옵션으로 사용하기로 했어요.",
    "내 취향은 아니야.",  # "not my taste": of what?
    "제가 좋아하는 스타일은 아니야.",
    "저는 언제가 좋아요.",  # "when suits me": a question
    "우리는 언제로 정했어요.",
    "우리는 언제로 하기로 했어요.",
])
def test_no_fact(provider, sentence):
    assert stored(provider, sentence) == []


@pytest.mark.parametrize("sentence", [
    "저희 팀은 AWS를 도입했어요.",
    "저희는 백엔드에 Go를 쓰기로 했어요.",
    "저흰 배포에 도커를 쓰기로 했어요.",
    "우리는 이 프로젝트에 Go를 쓰기로 했어요.",
    "내 취향은 재즈야.",
    "저는 언제나 창가 자리를 선호해요.",  # always
])
def test_a_fact(provider, sentence):
    assert stored(provider, sentence) == [sentence]


@pytest.mark.parametrize("word, stem", [("살고", "살"), ("살면", "살"), ("남고", "남"), ("감고", "감"), ("알겠어요", "알")])
def test_a_form_of_one_verb_is_of_no_other(word, stem):
    assert text.ko_verbs(word) == {stem}


@pytest.mark.parametrize("word, stem", [
    ("가르친다", "가르치"), ("예쁜데", "예쁘"), ("큰가요", "크"), ("마신대요", "마시"), ("마실까", "마시"), ("마실래", "마시"),
    ("마실게요", "마시"), ("마실수록", "마시"), ("마실지", "마시"), ("마십니다", "마시"), ("마심", "마시"), ("팝니다", "팔"), ("산다", "사"), ("산다", "살"),
])
def test_the_endings_in_a_bare_consonant_are_read(word, stem):
    assert stem in text.ko_verbs(word)


@pytest.mark.parametrize("fact, question, about", [
    ("시장에서 사과를 샀어요.", "어디서 살고 있어?", "사과 언제 샀어?"),  # bought / living
    ("새가 하늘을 날아요.", "시간이 남고 있어?", "새가 날고 있어?"),  # flies / is left
])
def test_search_does_not_take_one_verb_for_another(provider, fact, question, about):
    provider._store.add_fact(fact)
    assert provider._retriever.search(question, limit=5) == []
    assert [hit["content"] for hit in provider._retriever.search(about, limit=5)] == [fact]


@pytest.mark.parametrize("plain, negated", [
    ("사용자는 냉장고 닫아", "사용자는 냉장고 안 닫아"),
    ("사용자는 녹차 즐김", "사용자는 녹차 안 즐김"),  # 녹차 ends as 차 (a car) does
    ("사용자는 집 팔아", "사용자는 집 안 팔아"),
])
def test_a_merge_does_not_drop_a_not_after_a_place(plain, negated):
    assert text.merge_loss(plain, negated)["negation"]
    assert FactRetriever._claim(negated, set())[1] and not FactRetriever._claim(plain, set())[1]


@pytest.mark.parametrize("sentence", ["사용자는 집 안 먼지를 닦는다.", "사용자는 집 안 의자를 산다.", "사용자는 방 안 조명을 켠다.",
                                      "사용자는 집 안 청소를 한다."])
def test_inside_is_no_negation(sentence):
    assert not FactRetriever._claim(sentence, set())[1]


def test_only_the_stage_is_no_but():
    """«스테이지만» is "only the stage": the «안» after it is of the same clause; «학생이지만» is "a student, but"."""
    assert FactRetriever._claim("사용자는 스테이지만 안 나간다.", set())[1]
    assert not FactRetriever._claim("사용자는 학생이지만 학교에 안 간다.", set())[1]

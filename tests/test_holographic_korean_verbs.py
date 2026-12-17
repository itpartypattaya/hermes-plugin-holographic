"""Korean verbs in their forms (ko_verbs.tsv.gz, from mecab-ko-dic): a message finds the fact that says the same verb with
another ending (마셔요 / 마신다), while a noun that looks like a verb form (보고서, 의자) and a verb of another meaning do not."""

import json
import time

import pytest

import hermes_plugin_holographic.text as text
from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.retrieval import FactRetriever


@pytest.fixture
def without_dictionary(monkeypatch):
    """An install whose data file is missing: the table is empty, as _ko_table leaves it."""
    def clear():
        for cached in (text.ko_verbs, text.analyze):
            cached.cache_clear()
    clear()
    monkeypatch.setattr(text, "_KO_TABLE", [])
    monkeypatch.setattr(text, "_KO_FILE", text._KO_FILE.with_name("missing.tsv.gz"))
    yield
    clear()


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={"db_path": str(tmp_path / "ko.db"), "hrr_dim": 64})
    instance.initialize(session_id="korean-verbs")
    for content in ("저는 아침마다 따뜻한 보리차를 마셔요.", "아들은 주말마다 개울가에서 돌을 주워요.", "사무실 의자가 낡았다.",
                    "할아버지는 텃밭에서 상추를 길러요.", "회의 보고서는 금요일에 나온다."):
        instance.handle_tool_call("fact_store", {"action": "add", "content": content})
    yield instance
    instance.shutdown()


def _found(provider, query):
    answer = json.loads(provider.handle_tool_call("fact_store", {"action": "search", "query": query}))
    return [fact["content"] for fact in answer.get("results", answer.get("facts", []))]


@pytest.mark.parametrize("query, fact", [
    ("일어나서 뭘 마신다고 했지?", "저는 아침마다 따뜻한 보리차를 마셔요."),
    ("산책하다 뭘 줍는다고 했더라?", "아들은 주말마다 개울가에서 돌을 주워요."),
    ("누가 채소를 기른다고 했어?", "할아버지는 텃밭에서 상추를 길러요."),
])
def test_a_question_finds_the_fact_in_another_form_of_its_verb(provider, query, fact):
    assert _found(provider, query)[:1] == [fact]


def test_without_the_dictionary_the_verb_is_not_found_and_nothing_breaks(without_dictionary, provider):
    assert _found(provider, "일어나서 뭘 마신다고 했지?") == []
    assert _found(provider, "보리차 어디 있어?") == ["저는 아침마다 따뜻한 보리차를 마셔요."]
    assert FactRetriever._claim("사용자는 커피를 안 마셔", set())[1] is True


@pytest.mark.parametrize("forms, stem", [
    ("마셔요 마신다 마시는 마셨어요 마십니다 마실까요 마시지만 마셨었겠지만", "마시"),
    ("추워요 춥다 추운 추웠다", "춥"),          # ㅂ goes
    ("걸어요 걷는다 걸었습니다", "걷"),          # ㄷ turns into ㄹ
    ("지어요 짓는다 지었어요", "짓"),            # ㅅ goes
    ("몰라요 모른다 모르는 몰랐어요", "모르"),    # 르 turns into ㄹ라
    ("팔아요 판다 팝니다 팔까요 파는", "팔"),     # ㄹ goes
    ("일해요 일한다 일하는 일했어요", "일하"),  # 해 of 하
    ("말해요 말한다 말했다", "말하"),
    ("만나요 만나는 만나고 만난다", "만나"),  # 만나 is manna too
    ("배워요 배우는 배우고 배운다", "배우"),  # 배우 is an actor too
    ("써요 쓴다 씁니다 쓰는 썼어요", "쓰"),
])
def test_the_forms_of_a_verb_share_its_stem(forms, stem):
    assert {form: stem in text.ko_verbs(form) for form in forms.split()} == dict.fromkeys(forms.split(), True)


@pytest.mark.parametrize("word", "보고서 의자 사진 사진을 다리를 고기를 어머니 먹이를 서울 피자 자바 카드 메시지 파일 치킨 구름 딸기 편지를 먼지가 피해를 날씨예요 날씨에는 날씨입니다 날씨마다 여자야 이야기요 편지요 다음부터 다음에도 그리고 우린 우리 우리는 저는 가끔 매일 커피를 사용자는 해결책 돼지 안경".split())
def test_a_noun_is_no_verb_form(word):
    assert text.ko_verbs(word) == frozenset()


@pytest.mark.parametrize("query", ["주간 보고서 양식 좀 찾아 줘.", "의자 다리가 흔들려.", "안녕, 잘 있었어?", "서울", "피자", "그건 나도 잘 모르겠어."])
def test_small_talk_and_look_alikes_recall_nothing_by_a_verb(provider, query):
    block = provider.prefetch(query)
    assert "보리차" not in block and "상추" not in block and "개울가" not in block


@pytest.mark.parametrize("sentence, negated", [
    ("사용자는 매운 음식을 안 즐김", True),
    ("사용자는 고기 안 구움", True),
    ("사용자는 창문 안 닫아", True),
    ("사용자는 서류 안 해결책을 읽었다", False),  # 안 "inside": nouns that begin as 해, 돼, 먹 do
    ("사용자는 농장 안 돼지 우리를 치운다", False),
    ("사용자는 상자 안 먹이를 꺼낸다", False),
])
def test_the_dictionary_tells_not_from_inside(sentence, negated):
    assert FactRetriever._claim(sentence, set())[1] is negated


def test_a_pasted_run_is_read_fast():
    """A run of words without spaces is not parsed as one verb form (12 syllables at most)."""
    start = time.perf_counter()
    text.query_grams("마시었겠지만요" * 3_000)
    assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize("query, content", [("서울", "사람들이 줄을 서요."), ("피자", "마당에 꽃이 핀다."), ("자바", "아이는 낮마다 잔다.")])
def test_a_noun_spelled_like_a_stem_and_an_ending_finds_no_verb(provider, query, content):
    provider.handle_tool_call("fact_store", {"action": "add", "content": content})
    assert content not in _found(provider, query)

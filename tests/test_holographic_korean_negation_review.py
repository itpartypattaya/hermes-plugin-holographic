"""What the review of PR #235 found in Korean negation (issue #233): a syllable of a noun is no negation, "only X" and
"not only X" assert, and what follows "but" is another clause; the spoken and the note-like forms are negations."""

import json

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.retrieval import FactRetriever
from hermes_plugin_holographic.text import merge_loss


def _negated(text):
    return FactRetriever._claim(text, set())[1]


@pytest.mark.parametrize("sentence", [
    # «-지마다» is a noun in «지» and "every"; «머지않아» is "soon", «못지않게» "no less than"
    "페이지마다 광고가 있다.",
    "이미지마다 설명이 있다.",
    "사용자는 강아지마다 이름을 지어준다.",
    "사용자는 머지않아 서울로 이사한다.",
    "사용자는 머지 않아 서울로 이사한다.",
    "사용자는 영어 못지않게 한국어를 잘한다.",
    "사용자는 코지마 게임을 좋아한다.",
    "사용자는 아버지 말다툼을 기억한다.",
    "사용자는 돼지말고기를 먹는다.",
    # "not only coffee but tea", "drinks only coffee", "cannot but use"
    "사용자는 커피뿐만 아니라 차도 마신다.",
    "사용자는 커피밖에 안 마신다.",
    "사용자는 커피밖에 마시지 않는다.",
    "사용자는 그 앱을 쓸 수밖에 없다.",
    # certain, constant
    "사용자는 틀림없는 개발자다.",
    "사용자는 빠짐없이 운동한다.",
    "사용자는 설탕 없이 커피를 마신다.",  # "without" is the claim's detail, as in English
    # another clause, as "likes cats but not dogs"
    "사용자는 고양이를 좋아하지만 개는 안 좋아한다.",
    "사용자는 커피를 마시지만 차는 안 마신다.",
    "사용자는 학생이지만 일을 하지 않는다.",
    # «안» "inside"
    "사용자는 방 안 의자 위에서 잔다.",
    "사용자는 회의실 안 의자를 샀다.",
    "사용자는 집 안 청소한다.",
    "사용자는 안경을 쓴다.",
    "사용자는 안마시술소를 운영한다.",
    "사용자는 못생긴 개를 좋아한다.",
    "사용자는 마지못해 갔다.",
    "사용자는 안 선생님을 좋아한다.",
    # "has to": two negations make none
    "사용자는 약을 먹지 않으면 안 된다.",
    "사용자는 약을 안 먹으면 안 돼요.",
    "여권이 없으면 안 됩니다.",
    "팀에 없어서는 안 될 사람이다.",
    "사용자는 약을 먹지 않을 수 없다.",
    "사용자는 커피를 마시지 않을 수가 없다.",
    "이미지 말고 텍스트로 보낸다.",
    "사용자는 안내해요.",
    "아니요, 사용자는 커피를 마신다.",
])
def test_no_negation(sentence):
    assert _negated(sentence) is False


@pytest.mark.parametrize("sentence", [
    # spoken, note-like and adnominal forms after «안» / «못»
    "사용자는 커피를 안 마셔",
    "사용자는 커피를 안 마심",
    "사용자는 커피 안 마심",
    "사용자는 커피를 안 좋아함",
    "사용자는 커피를 안 먹는 편이다.",
    "사용자는 안 매운 음식을 좋아한다.",
    "사용자는 수영을 못 함",
    "사용자는 피아노를 못 치는 사람이다.",
    "사용자는 학교 안 가요.",
    "사용자는 양복을 안 입니다.",
    # written together
    "사용자는 커피를 안마신다.",
    "사용자는 커피를 못마신다.",
    "그렇게 하면 안된다.",
    "사용자는 이 앱이 필요없다.",
    "사용자는 그 영화가 재미없다고 한다.",
    "사용자는 의사가 아님",
    "여기서 담배 피우지 말 것",
    "여기서 담배 피우지 말아야 한다.",
    "사용자는 밖에 안 나간다.",
    "사용자는 바지만 안 입는다.",  # noun + «만», not the ending «-지만»
    "사용자는 개를 안 좋아하지만 고양이는 좋아한다.",
    "사용자는 오렌지만 안 먹는다.",
    "사용자는 한 가지만 안 먹는다.",
    "사용자 방은 창밖에 바다가 안 보인다.",
    "집밖에 안 나간다.",
    "늦게 자면 안 된다.",
    "비가 오면 사용자는 안 나간다.",
    "사용자는 운전할 수 없다.",
    "비가 오는데 우산이 없다.",  # the background of what follows, not "but"
    "하지만 사용자는 커피를 안 마신다.",  # no clause before it
    "그건 사실이 아니거든요.",
    "사용자는 학생이 아니잖아요.",
    "이건 버그 아님",
    "이 파일은 쓰지 말아주세요.",
    "기다리지 마시고 가세요.",
    "거기 안가요.",
    "사용자는 술 안해요.",
    "화면이 안보여요.",
    "권한없음",
])
def test_negation(sentence):
    assert _negated(sentence) is True


@pytest.mark.parametrize("keep, copy", [
    # wherever it stands, also past "but" (as "…, but not pencils" counts in English)
    ("사용자는 고양이를 좋아하고 개도 좋아한다.", "사용자는 고양이를 좋아하지만 개는 안 좋아한다."),
    ("사용자는 고양이를 좋아한다.", "사용자는 고양이를 좋아한다. 하지만 개는 좋아하지 않는다."),
    ("사용자는 설탕 넣은 커피를 마신다.", "사용자는 설탕 없이 커피를 마신다."),
])
def test_merge_sees_the_negation(keep, copy):
    assert merge_loss(keep, copy)["negation"] and merge_loss(copy, keep)["negation"]


@pytest.mark.parametrize("keep, copy", [
    ("페이지 광고가 있다.", "페이지마다 광고가 있다."),
    ("사용자는 서울로 이사한다.", "사용자는 머지않아 서울로 이사한다."),
    ("사용자는 개발자다.", "사용자는 틀림없이 개발자다."),  # certainly, every time: nothing is taken away (bot review of #239)
    ("사용자는 매일 운동한다.", "사용자는 매일 빠짐없이 운동한다."),
])
def test_merge_is_not_refused_for_a_noun(keep, copy):
    assert not merge_loss(keep, copy)["negation"]


@pytest.mark.parametrize("first, second, conflict", [
    ("사용자는 커피를 마신다", "사용자는 커피를 마시지 않는다", True),  # the minimal pair of the issue
    ("사용자는 커피를 마신다", "사용자는 커피를 안 마셔", True),
    ("사용자는 닭고기를 다른 고기와 섞어서 받기를 선호한다", "사용자는 닭고기를 다른 고기와 섞지 않기를 선호한다", True),
    ("사용자는 커피를 마신다", "사용자는 설탕 없이 커피를 마신다", False),  # only adds detail
])
def test_adding_the_opposite_answers_possible_conflicts(tmp_path, first, second, conflict):
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "ko.db"), "hrr_dim": 64})
    provider.initialize(session_id="korean-conflict")
    try:
        ids = [json.loads(provider.handle_tool_call("fact_store", {"action": "add", "content": text,
                                                                  "entities": ["사용자"]})) for text in (first, second)]
        found = [c["fact_id"] for c in ids[1].get("possible_conflicts", [])]
        assert (ids[0]["fact_id"] in found) is conflict
    finally:
        provider.shutdown()

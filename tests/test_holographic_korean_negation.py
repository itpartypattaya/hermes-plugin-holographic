"""Korean negation is read by the conflict check and by merge_loss (issue #233).

Korean writes negation as an auxiliary after the verb stem («마시지 않는다», «마시지 못한다», «마시지 마라»), as the
adverbs «안» / «못» before the verb, and in the predicates «없다» and «아니다». The script has no word boundary a
regular expression can use and Korean words are all Hangul runs, so the negation is found on the analyzed tokens, not
with one NEGATORS word list: a Hangul token goes through the character branch of _claim, where a word list is never
read."""

import json

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider
from hermes_plugin_holographic.retrieval import FactRetriever
from hermes_plugin_holographic.text import merge_loss


def _claim(text):
    return FactRetriever._claim(text, set())


@pytest.mark.parametrize("sentence", [
    "사용자는 커피를 마시지 않는다.",
    "사용자는 커피를 마시지 않아요.",
    "사용자는 커피를 마시지 않습니다.",
    "사용자는 커피를 마시지 못한다.",
    "사용자는 커피를 마시지 못해요.",
    "사용자는 커피를 안 마신다.",
    "사용자는 커피를 못 마신다.",
    "사용자는 커피를 마시지 않는다고 했다.",
    "사용자는 커피를 마시지마",
    "사용자는 커피가 없다.",
    "사용자는 커피를 마시는 사람이 아니다.",
    "사용자는 커피를 마시는 사람이 아니에요.",
    "사용자는 커피를 마시는 사람이 아니예요.",
    "사용자는 그렇게 하면 안돼요.",
    "사용자는 그렇게 하면 안됩니다.",
    "사용자는 커피를 마시지 말게요.",
])
def test_korean_negation_sets_the_claim_polarity(sentence):
    assert _claim(sentence)[1] is True


@pytest.mark.parametrize("sentence", [
    "사용자는 커피를 마신다.",
    "사용자는 커피를 마셔요.",
    "사용자는 커피를 마시고 싶어한다.",
    "사용자는 커피를 좋아한다.",
    "사용자는 안녕하세요라고 말한다.",
    "사용자는 한국어를 말한다.",
    "사용자는 아침마다 커피를 마신다.",
    "사용자는 커피를 매일 마신다.",
    "사용자는 커피 아니면 차를 마신다.",
    "사용자는 벽에 못을 박는다.",
    "사용자는 벽에 못 박는다.",
    "사용자는 버그를 없앤다.",
    "사용자는 그 문제를 없애요.",
    "사용자는 집 안 청소를 한다.",
    "사용자는 집 안 분위기를 좋아한다.",
])
def test_plain_korean_sentence_is_not_negated(sentence):
    assert _claim(sentence)[1] is False


def test_opposite_polarity_korean_claims_are_a_conflict():
    positive, negative = _claim("사용자는 커피를 마신다."), _claim("사용자는 커피를 마시지 않는다.")
    assert positive[1] is False and negative[1] is True
    assert FactRetriever._conflicting(positive, negative) >= 0.6


@pytest.mark.parametrize("keep, copy", [
    ("사용자는 커피를 마신다.", "사용자는 커피를 마시지 않는다."),
    ("사용자는 커피를 마신다.", "사용자는 커피를 안 마신다."),
    ("사용자는 커피가 있다.", "사용자는 커피가 없다."),
    ("사용자는 개발자다.", "사용자는 개발자가 아니다."),
])
def test_korean_negation_is_seen_by_merge(keep, copy):
    assert merge_loss(keep, copy)["negation"]
    assert merge_loss(copy, keep)["negation"]


@pytest.mark.parametrize("keep, copy", [
    ("사용자는 커피를 마신다.", "사용자는 차를 마신다."),
    ("사용자는 커피를 좋아한다.", "사용자는 커피를 자주 마신다."),
    ("사용자는 한국어를 말한다.", "사용자는 한국어를 자주 말한다."),
    ("사용자는 버그를 없앤다.", "사용자는 버그를 제거한다."),
    ("사용자는 집 안 분위기를 좋아한다.", "사용자는 집 안 분위기를 싫어한다."),
])
def test_plain_korean_pair_has_no_negation_loss(keep, copy):
    assert not merge_loss(keep, copy)["negation"]


def test_contradict_finds_the_korean_pair(tmp_path):
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "korean.db"), "hrr_dim": 64})
    provider.initialize(session_id="korean-negation")
    try:
        first = provider.handle_tool_call("fact_store", {"action": "add", "content": "사용자는 커피를 마신다.",
                                                         "entities": ["사용자"]})
        second = provider.handle_tool_call("fact_store", {"action": "add", "content": "사용자는 커피를 마시지 않는다.",
                                                          "entities": ["사용자"]})
        found = provider._retriever.contradict()
        assert len(found) == 1
        assert {found[0]["fact_a"]["fact_id"], found[0]["fact_b"]["fact_id"]} == {
            json.loads(first)["fact_id"], json.loads(second)["fact_id"]}
    finally:
        provider.shutdown()

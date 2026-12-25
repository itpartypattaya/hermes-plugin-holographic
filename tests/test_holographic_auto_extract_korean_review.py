"""What the review of PR #235 found in Korean auto_extract (issue #234): a lasting preference or a decision made together
is kept, a one-off, a state of the moment, a reply to the assistant and a decision not made yet are not. The phrasings
are those of the other languages' tests (Russian, Ukrainian, Spanish)."""

import time
import unicodedata

import pytest

import hermes_plugin_holographic as plugin
from hermes_plugin_holographic import HolographicMemoryProvider


@pytest.fixture
def stored(tmp_path):
    instance = HolographicMemoryProvider(config={
        "db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True,
    })
    instance.initialize(session_id="korean-extraction-review")

    def run(text):
        instance.on_session_end([{"role": "user", "content": text}])
        return [(fact["content"], fact["category"]) for fact in instance._store.list_facts(limit=10)]
    yield run
    instance.shutdown()


@pytest.mark.parametrize("sentence", [
    # «정했» / «결정했» inside another verb: fixed, measured, adjusted, admitted, set up
    "우리는 버그를 수정했어요.",
    "우리는 속도를 측정했어요.",
    "우리는 일정을 조정했어요.",
    "우리는 그 주장을 인정했어요.",
    "우리는 옵션을 설정했어요.",
    # not decided yet, or could not decide
    "우리는 아직 안 정했어요.",
    "우리는 데이터베이스를 아직 안 정했어요.",
    "우리는 이름을 못 정했어요.",
    # names nothing: "we decided (that)", "we already decided"
    "우리는 이미 정했어요.",
    "우리는 그렇게 하기로 했어요.",
    "우리는 그걸로 하기로 했어요.",
    "우리는 안 하기로 했어요.",
    "우리는 여기로 정했어요.",
    # a plan for one day, as «Мы решили завтра провести встречу» is
    "우리는 내일 회의를 하기로 했어요.",
    "우리는 금요일에 저녁을 먹기로 했어요.",
    "우리는 오늘 만나기로 했어요.",
    "우리는 3시에 만나기로 했어요.",
    "우리는 헤어지기로 했어요.",
    "우리는 내년에 결혼하기로 했어요.",
    "우리는 안 가기로 했어요.",
    "우리는 답을 선택했어요.",
    "우리는 주말에 등산을 가기로 했어요.",
    "우리는 점심 메뉴를 정했어요.",
    "우리는 그 방법으로 하기로 했어요.",
    "우리는 장소를 여기로 정했어요.",
    "우리는 오늘만 택시를 타기로 했어요.",
    "우리는 내일 회의를 안 하기로 했어요.",
    "우리는 어떻게 하기로 했어요.",
    # the word «project» without being about what it uses
    "프로젝트 보고서를 써요.",
    "프로젝트에서 도움이 필요해요.",
    "이 프로젝트는 지금 테스트 서버를 사용해요.",
    # says something about the rule, not the rule
    "프로젝트 규칙은 이미 읽었어요.",
    "프로젝트 규칙은 복잡해요.",
    "프로젝트 규칙은 바뀌었어요.",
    "우리 규칙은 작년에 바뀐 거예요.",
    "팀 규칙은 제가 만든 거예요.",
    "회사 규칙은 엄격한 편이에요.",
    "이 프로젝트는 시간이 좀 더 필요해요.",
])
def test_not_a_decision(stored, sentence):
    assert stored(sentence) == []


@pytest.mark.parametrize("sentence", [
    # a one-off: now, today, yesterday; an activity with nothing habitual about it
    "저는 지금 점심을 먹어요.",
    "저는 점심을 먹어요.",
    "저는 오늘 커피를 마셔요.",
    "저는 지금 보고서를 써요.",
    "저는 이력서를 써요.",
    "저는 책을 읽어요.",
    "저는 내일 이 편집기를 사용해요.",
    # the past: an event, or a liking that is over
    "저는 지하철을 이용했어요.",
    "저는 커피를 좋아했어요.",
    # names nothing: "I'm fine with all of them", "anything is fine", "I really like it"
    "저는 다 좋아요.",
    "저는 둘 다 좋아요.",
    "저는 아무거나 좋아요.",
    "저는 뭐든 좋아요.",
    "저는 정말 좋아요.",
    "저는 정말 좋아해요.",
    "저는 절대 안 마셔요.",
    "저는 전혀 좋아하지 않아요.",
    "저는 더 이상 안 써요.",
    # somebody else's
    "저는 남편이 커피를 안 마셔요.",
    "저는 엄마가 매운 음식을 싫어해요.",
    "난 괜찮으니까 네가 써.",
    "난 됐으니까 너만 먹어.",
    # a state, not a liking: «좋다» is "good" too
    "저는 기분이 좋아요.",
    "저는 몸이 안 좋아요.",
    "저는 머리가 좋아요.",
    "저는 컨디션이 별로 안 좋아요.",
    "저는 요즘 상황이 안 좋아요.",
    "저는 느낌이 좋아요.",
    "저는 그 일에 신경을 많이 써요.",
    "저는 돈을 많이 써요.",
    # an appointment that suits
    "저는 오후 3시가 좋아요.",
    "저는 금요일이 좋아요.",
    # a comment on what is in front of the person, a permission
    "저는 편해서 좋아요.",
    "저는 늦어도 좋아요.",
    "저는 빨리 끝나면 좋아요.",
    "저는 네 좋아요.",
    "저는 여기가 좋아요.",
    # a reply to the assistant's options and words
    "저는 두 번째가 좋아요.",
    "저는 첫 번째 옵션이 좋아요.",
    "저는 2번이 좋아요.",
    "저는 추천해 주신 두 번째 답변이 더 좋아요.",
    "저는 둘 중에 첫 번째가 더 좋아요.",
    "저는 기분이 좋아.",
    "저는 한 번만 이 약을 먹어요.",
    "저는 후자가 더 좋아요.",
    "저는 그 아이디어가 좋아요.",
    "저는 이 색이 더 좋아요.",
    "저는 당신의 답변이 좋아요.",
    "저는 네 생각이 좋아요.",
    "나는 네가 좋아.",
    "저는 위에 있는 게 더 좋아요.",
    "저는 앞의 것을 선호합니다.",
    "저는 긴 버전을 선호해요.",
    "저는 요약본이 좋아요.",
    "저는 제안이 마음에 들고 좋아요.",
    # «전» is "the previous" and "all" too, not only "as for me"
    "전 버전이 더 좋아요.",
    "전 직장이 좋아요.",
    "전 세계가 좋아해요.",
    # «제가 좋아하는 …» opens a plan or a request, not a statement of what it is
    "제가 좋아하는 식당에 내일 갑니다.",
    "제가 좋아하는 식당은 내일 문을 닫습니다.",
    "제가 좋아하는 식당 예약해 주세요.",
    # "that's not to my taste", "I've told you my taste"
    "제 취향은 아니에요.",
    "제 취향은 이미 말했어요.",
])
def test_not_a_preference(stored, sentence):
    assert stored(sentence) == []


@pytest.mark.parametrize("sentence", [
    # a lasting dislike, as «мне не нравится», "no me gusta", "je n'aime pas" are
    "저는 고수를 싫어해요.",
    "저는 고수가 싫어요.",
    "나는 고수를 싫어한다.",
    "저는 커피를 좋아하지 않아요.",
    "저는 커피를 안 좋아해요.",
    "저는 Windows를 사용하지 않습니다.",
    # what the person does not eat or drink, as «я не ем», «я не пью»
    "저는 고기를 안 먹어요.",
    "저는 고기를 먹지 않아요.",
    "저는 땅콩을 못 먹어요.",
    "저는 술을 마시지 않습니다.",
    # a habit
    "저는 언제나 다크 모드를 사용해요.",
    "저는 몇 년째 Vim을 사용해요.",
    "저는 디카페인만 마셔요.",
    "나는 매일 책을 읽어.",
    "나는 다크 모드가 좋아.",
    "저는 하루에 한 번만 커피를 마셔요.",
    "저는 아침마다 신문을 읽어요.",
    "저는 아이폰을 쓰고 있어요.",
    "저는 재즈를 즐겨 들어요.",
    "저는 커피를 좋아하거든요.",
    "저는 엄마가 좋아요.",
    "저는 일찍 자는 편이에요.",
    "저는 보통 이메일을 짧게 써요.",
    # words that begin like a one-off or a question and are none
    "저는 막걸리를 좋아해요.",
    "저는 어떤 언어보다 Go를 좋아해요.",
    "저는 오늘부터 Neovim을 사용해요.",
    "저는 최신 버전을 선호해요.",
    "저는 짧은 답변을 선호해요.",
    "저는 한국어도 좋아해요.",
    # «전» / «난» as "as for me"
    "전 커피를 좋아해요.",
    "난 커피를 좋아해.",
    # what it is that the person likes
    "제가 가장 좋아하는 색은 파란색이에요.",
    "내가 좋아하는 색은 파란색이야.",
    "제가 좋아하는 언어는 Go입니다.",
    "내가 좋아하는 가수는 아이유야.",
    "제가 싫어하는 음식은 고수예요.",
    "저는 커피를 좋아해요 ㅎㅎ",
])
def test_lasting_preference_is_stored(stored, sentence):
    assert stored(sentence) == [(sentence, "user_pref")]


@pytest.mark.parametrize("sentence", [
    "우리는 DB를 PostgreSQL로 바꾸기로 했어요.",
    "우리는 Redis를 쓰지 않기로 했어요.",
    "우리는 금요일에 배포를 안 하기로 했어요.",
    "우리는 내일 Go로 전환하기로 했어요.",
    "우리는 매주 금요일에 회의를 하기로 했어요.",
    "우리는 오늘 배포 도구를 GitHub Actions로 하기로 했어요.",
    "우리는 이 프로젝트에 Go를 쓰기로 했어요.",
    "우리는 PostgreSQL을 쓰기로 함.",
    "우리는 이름을 Foo로 정했어요.",
    "저희는 배포일을 금요일로 확정했습니다.",
    "우리는 재택근무를 안 하기로 했어요.",
    "우리는 PostgreSQL을 선택했어요.",
    "우리 프로젝트는 Go를 사용해요.",
    # a rule that forbids is a rule
    "프로젝트 규칙은 main에 직접 푸시하지 않는 거예요.",
    "프로젝트 규칙은 main에 직접 푸시하면 안 돼요.",
    "프로젝트 규칙은 커밋 전에 테스트를 돌려야 합니다.",
])
def test_decision_is_stored(stored, sentence):
    assert stored(sentence) == [(sentence, "project")]


def test_a_decomposed_sentence_is_read_and_stored_as_written(stored):
    """macOS writes Hangul in parts (NFD) in file names and in what is pasted from them."""
    sentence = unicodedata.normalize("NFD", "저는 커피를 좋아해요.")
    assert stored(sentence) == [(sentence, "user_pref")]


@pytest.mark.parametrize("unit", ["저는 ", "저는 정말 ", "저는 이 ", "우리는 그렇게 ", "우리는 금요일에 안 ", "가", "ㅋ", "기로 했",
                                  "프로젝트 규칙은 안 ", "제가 좋아하는 것은 ", "해 ", "저는 어떤 ", "좋아", "첫 번째 ", "1"])
def test_korean_patterns_read_a_long_line_in_linear_time(unit):
    """on_session_end reads 300 characters of a sentence, a direct call on a pasted line may read more. A run of spaces
    is not among them: _auto_extract_facts reads it as one space before any pattern does (_RE_SPACE_RUN).

    16 times the text takes about 16 times the time, and 256 times if quadratic: the limit of 64 is four times away from
    both. A busy machine only adds time, so a round it spoiled is measured again, for two seconds; slow patterns are slow in every round."""
    def spent(n):
        texts = [head + unit * (n // len(unit)) + end for end in ("좋", " 회의하기로 했어요") for head in ("저는 ", "우리는 ", "프로젝트 규칙은 ", "제 취향은 ")]
        start = time.perf_counter()
        for text in texts:
            for pattern in plugin._KO_EXTRACT:
                pattern.search(text)
        return time.perf_counter() - start
    small = large = float("inf")
    rounds, started = 0, time.perf_counter()
    while rounds < 3 or time.perf_counter() - started < 2:
        rounds += 1
        small = min(small, *(spent(300) for _ in range(5)))
        large = min(large, spent(4_800))
        if large < small * 64:
            return
    pytest.fail(f"300 characters: {small * 1000:.1f} ms, 4,800: {large * 1000:.1f} ms, {large / small:.0f} times the time")

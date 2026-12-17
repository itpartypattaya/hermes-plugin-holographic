"""prefetch_skip_phrases (issue #231): a message that is only an approval ("go") brings no facts.

The need: "go" typed as an approval recalled "The compiler is written in Go.". Which words are approvals is the
owner's call ("Go" also answers "which language?"), so the list is theirs and empty by default. Only the recall before
a turn is skipped: the turn is counted as before, and a search by name finds the fact.
"""
import json
import unicodedata

import pytest

from hermes_plugin_holographic import HolographicMemoryProvider

FACT = "The compiler is written in Go."
PHRASES = ["go", "go all", "πάμε", "ναι", "προχώρα"]


@pytest.fixture
def make(tmp_path):
    made = []

    def _make(**config):
        provider = HolographicMemoryProvider({"db_path": str(tmp_path / f"facts{len(made)}.db"), **config})
        provider.initialize(session_id="s")
        made.append(provider)
        if provider._store is not None:
            provider._store.add_fact(FACT)
        return provider

    yield _make
    for provider in made:
        provider.shutdown()


def recalled(provider, message: str) -> bool:
    return FACT in provider.prefetch(message, session_id=f"turn:{message}")


def test_by_default_the_word_still_recalls(make):
    assert recalled(make(), "go")


@pytest.mark.parametrize("message", ["go", "Go", "GO!", " go. ", "go…", "go all", "Go  all!"])
def test_a_listed_phrase_brings_no_facts(make, message):
    provider = make(prefetch_skip_phrases=PHRASES)
    assert provider.prefetch(message, session_id="s") == ""


@pytest.mark.parametrize("message", ["go?", "go compiler", "is the compiler in Go", "compiler: go"])
def test_a_question_or_a_longer_message_still_recalls(make, message):
    assert recalled(make(prefetch_skip_phrases=PHRASES), message)


def test_greek_phrases_match_in_any_case_and_unicode_form(make):
    provider = make(prefetch_skip_phrases=["προχώρα", "ναι"])
    provider._store.add_fact("Ναι is the Greek word for yes; προχώρα means go on.")
    for message in ("Προχώρα!", unicodedata.normalize("NFD", "προχώρα"), "ΝΑΙ"):  # NFD: the accent apart, as on macOS
        assert provider.prefetch(message, session_id=message) == "", message
    assert "Greek word" in provider.prefetch("what does ναι mean", session_id="ask")


def test_a_quoted_message_above_the_approval_does_not_bring_facts_back(make):
    # Telegram: a reply "go" arrives with the quoted message in front of it.
    provider = make(prefetch_skip_phrases=["go"])
    assert provider.prefetch('[Replying to: "The compiler is written in Go. Shall I build it?"]\n\ngo',
                             session_id="s") == ""


def test_a_skipped_turn_still_counts(make):
    # The repeat window is counted in turns: eight approvals are eight turns, and a fact shown before them may return.
    provider = make(prefetch_skip_phrases=["go"], prefetch_repeat_turns=6)
    ask = "which language is the compiler written in"
    assert FACT in provider.prefetch(ask, session_id="s")
    assert FACT not in provider.prefetch(ask, session_id="s")
    for _ in range(8):
        assert provider.prefetch("go", session_id="s") == ""
    assert FACT in provider.prefetch(ask, session_id="s")


def test_the_indicator_does_not_keep_the_last_turns_count(make):
    provider = make(prefetch_skip_phrases=["go"])
    assert recalled(provider, "which language is the compiler written in")
    provider.prefetch("go", session_id="s")
    assert provider._last_recall == 0


def test_an_explicit_search_for_the_word_finds_the_fact(make):
    provider = make(prefetch_skip_phrases=["go"])
    found = json.loads(provider.handle_tool_call("fact_store", {"action": "search", "query": "go"}))
    assert [f["content"] for f in found["results"]] == [FACT]


def test_the_setup_wizard_writes_one_line_of_text(make):
    provider = make(prefetch_skip_phrases="go, go all , πάμε")
    assert provider.prefetch("go all", session_id="a") == "" and provider.prefetch("go", session_id="b") == ""
    assert recalled(provider, "go compiler")


@pytest.mark.parametrize("empty", [None, "", "  ", [], [""], ",", ["!"]])
def test_an_empty_setting_skips_nothing(make, empty):
    provider = make(prefetch_skip_phrases=empty)
    assert not provider._config_problems
    assert recalled(provider, "go")


@pytest.mark.parametrize("wrong", [["go", True], [False], True, 5, {"go": 1}, [["go"]]])
def test_a_value_that_is_no_text_is_named(make, wrong):
    # An unquoted `yes` or `no` in a YAML list is a bool: read as text it would be a phrase nobody types.
    provider = make(prefetch_skip_phrases=wrong)
    assert any("prefetch_skip_phrases" in problem and "quotes" in problem for problem in provider._config_problems)
    # The message sends the owner to `hermes memory setup`, which reads the schema: it has to open.
    assert any(field["key"] == "prefetch_skip_phrases" for field in provider.get_config_schema())


def test_a_comma_inside_a_phrase_survives_the_setup_wizard(make):
    provider = make(prefetch_skip_phrases=["go, please"])
    saved = next(f["default"] for f in provider.get_config_schema() if f["key"] == "prefetch_skip_phrases")
    again = make(prefetch_skip_phrases=saved)  # Enter on every question writes the defaults back
    for each in (provider, again):
        assert each.prefetch("go, please", session_id="a") == "" and each.prefetch("Go please!", session_id="b") == ""
        assert recalled(each, "go")


def test_the_setting_is_in_the_setup_schema(make):
    keys = {field["key"]: field for field in make().get_config_schema()}
    assert keys["prefetch_skip_phrases"]["default"] == ""
    listed = {f["key"]: f for f in make(prefetch_skip_phrases=["go", "go all"]).get_config_schema()}
    assert listed["prefetch_skip_phrases"]["default"] == "go, go all"

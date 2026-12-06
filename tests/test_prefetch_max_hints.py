"""prefetch_max_hints: at most N wiki pointers in one recall block, so page stubs stop crowding out claims.

A store with substantial wiki ingest can fill most of a recall block with page stubs. The layouts apply the cap
while selecting up to five eligible facts. Other eligible facts can take slots freed by the cap. It runs BEFORE
the token budget: the budget is greedy in rank order, so a pointer ranked above a claim would otherwise take the
claim's tokens and be capped away afterwards, losing a fact that would have fit. `0` disables the cap.

A pointer is a fact whose own text starts the pointer line (entities.is_wiki_pointer, the shape _wiki_page_entities
links) — never a substring, and never the rendered line: the plugin's own tests store facts that quote the marker as
ordinary facts.
"""

from __future__ import annotations

import io
import json
import re
import types

import pytest

pytest.importorskip("numpy")

from hermes_plugin_holographic import HolographicMemoryProvider, approx_tokens, rerank
from hermes_plugin_holographic.entities import is_wiki_pointer

HINT_A = "[WIKI HINT - consult when relevant] Wiki page: ai-agents/entities/llama-cpp.md | type: entity"
HINT_B = "[WIKI HINT - consult when relevant] Wiki page: ai-agents/concepts/graph.md | type: concept"
CLAIM = "The plugin caps wiki pointers per recall block"
# The delivered-block tests query "zebracorn": every pointer has to share that word, or the coverage gate leaves it
# out before the cap ever sees it.
POINTERS = [HINT_A + " | zebracorn note one", HINT_B + " | zebracorn note two",
            "[WIKI HINT - consult when relevant] Wiki page: beta/three.md | zebracorn note three"]


def _capped(cap: int, facts: list[dict]) -> list[dict]:
    return HolographicMemoryProvider._capped_hints(types.SimpleNamespace(_max_hints=cap), facts)


def test_zero_is_off_and_keeps_the_list_exactly():
    facts = [{"fact_id": 1, "content": HINT_A}, {"fact_id": 2, "content": HINT_B}]
    assert _capped(0, facts) is facts


def test_past_the_cap_the_lowest_ranked_pointers_go_and_ranking_order_is_kept():
    facts = [{"fact_id": 1, "content": HINT_A}, {"fact_id": 2, "content": CLAIM},
             {"fact_id": 3, "content": HINT_B}]
    assert [f["fact_id"] for f in _capped(1, facts)] == [1, 2]
    assert [f["fact_id"] for f in _capped(2, facts)] == [1, 2, 3]


def test_a_claim_is_never_dropped_to_make_room():
    facts = [{"fact_id": 1, "content": HINT_A}, {"fact_id": 2, "content": HINT_B},
             {"fact_id": 3, "content": CLAIM}]
    assert [f["fact_id"] for f in _capped(1, facts)] == [1, 3]


def test_only_a_fact_whose_first_line_is_the_pointer_counts():
    """A fact quoting or showing the marker is a claim: counting it would drop a claim to make room for nothing."""
    quoted = "Example: `[WIKI HINT] Wiki page: gaming/openmw.md` marks a page"
    fenced = "```\n[WIKI HINT] Wiki page: gaming/morrowind.md\n```"
    prose = "Only a line starting with [WIKI HINT before Wiki page: is read as a pointer"
    later_line = "How pointers look:\n[WIKI HINT] Wiki page: gaming/morrowind.md"
    url = "[WIKI HINT] Wiki page: //example.com/wiki/foo.md | type: entity"

    assert is_wiki_pointer(HINT_A) and is_wiki_pointer(HINT_B)
    for text in (quoted, fenced, prose, later_line, url, CLAIM):
        assert not is_wiki_pointer(text), text

    facts = [{"fact_id": 1, "content": quoted}, {"fact_id": 2, "content": later_line}]
    assert _capped(1, facts) is facts, "a fact quoting the marker is no pointer: nothing to cap"


def test_the_cap_counts_exactly_what_the_linker_links(tmp_path):
    """One definition: the cap counts a pointer exactly when _wiki_page_entities links a page from it.

    A single-segment path ("page.md") is the wiki's shape, and a page whose namespace and slug are both structural
    names nothing, so the linker makes no entity. With cap 1 such a line ranked above a real page pointer used to take
    the one slot the real pointer had.
    """
    single = "[WIKI HINT - consult when relevant] Wiki page: llama-cpp.md | type: entity"
    nameless = "[WIKI HINT - consult when relevant] Wiki page: index/index.md | type: entity"
    url = "[WIKI HINT - consult when relevant] Wiki page: //example.com/wiki/foo.md | type: entity"
    # A backticked path is code, and the linker blanks code: it is documentation, so it is not counted either — both
    # sides read the text the same way, or such a line takes a capped slot from a real page pointer (review).
    backticked = "[WIKI HINT - consult when relevant] Wiki page: `ai-agents/llama-cpp.md` | type: entity"
    second_line = f"Pointers look like this:\n{HINT_A}"

    provider = HolographicMemoryProvider({"db_path": str(tmp_path / "link.db")})
    provider.initialize(session_id="link")
    try:
        for text in (HINT_A, HINT_B, single, nameless, url, backticked, CLAIM):
            linked = provider._store._wiki_page_entities(text)
            assert is_wiki_pointer(text) is bool(linked), (text, linked)
        # The one intended difference, and the README says so: the linker reads the whole text, the cap only its
        # first line, so a pointer that opens a second line is linked as a page but is not capped.
        assert provider._store._wiki_page_entities(second_line) and not is_wiki_pointer(second_line)
    finally:
        provider.shutdown()

    assert not is_wiki_pointer(single) and not is_wiki_pointer(nameless) and not is_wiki_pointer(backticked)
    facts = [{"fact_id": 1, "content": backticked}, {"fact_id": 2, "content": single},
             {"fact_id": 3, "content": nameless}, {"fact_id": 4, "content": HINT_A}]
    assert [f["fact_id"] for f in _capped(1, facts)] == [1, 2, 3, 4], \
        "a line that links no page was counted and took the cap from a real pointer"
    assert [f["fact_id"] for f in _capped(1, [{"fact_id": 4, "content": HINT_A}])] == [4]


def test_a_fraction_a_negative_or_a_bool_is_refused_not_truncated(tmp_path):
    """`0.5` must not become `0` (cap off), `1.5` must not become `1`, and `true` must not become `1` (a bool is an
    int): prefetch_max_tokens above it refuses a fraction the same way."""
    for value in (0.5, 1.5, -1, True, False):
        provider = HolographicMemoryProvider({"db_path": str(tmp_path / f"refused-{value}.db"),
                                              "prefetch_max_hints": value})
        try:
            assert provider._max_hints == 0, value
            assert any("prefetch_max_hints" in problem for problem in provider._config_problems), \
                provider._config_problems
        finally:
            provider.shutdown()
    # A whole number written as a float is not a fraction: it is taken, and named in nothing.
    provider = HolographicMemoryProvider({"db_path": str(tmp_path / "whole.db"), "prefetch_max_hints": 2.0})
    try:
        assert provider._max_hints == 2 and not provider._config_problems, provider._config_problems
    finally:
        provider.shutdown()


def _block(tmp_path, cap: int, max_tokens: int = 0) -> str:
    provider = HolographicMemoryProvider({
        "db_path": str(tmp_path / f"facts-{cap}-{max_tokens}.db"), "prefetch_max_hints": cap,
        "prefetch_max_tokens": max_tokens, "prefetch_min_coverage": 0, "prefetch_repeat_turns": 0,
    })
    provider.initialize(session_id="cap")
    try:
        for text in POINTERS:
            provider._store.add_fact_status(text, category="wiki", trust=0.9)
        provider._store.add_fact_status("zebracorn is a test animal", category="general", trust=0.3)
        return provider.prefetch("zebracorn", session_id="cap")
    finally:
        provider.shutdown()


def _lines(block: str) -> list[str]:
    return [line for line in block.splitlines() if line.startswith("- #")]


def test_a_capped_pointer_leaves_its_slot_to_the_claims(tmp_path):
    """Review of #168, item 1: the cap makes room, it does not leave a hole.

    Five pointers at trust 0.9 and three claims at 0.5, all matching the query, default coverage. With cap 1 the
    first turn must carry one pointer AND the three claims: the slots the cap frees go to the next facts that passed
    the gate. Without the cap the same store fills the block with five pointers, and the claims only arrive on a later
    turn (the repeat window then holds the pointers back).
    """
    def block(cap: int) -> str:
        provider = HolographicMemoryProvider({
            "db_path": str(tmp_path / f"slots-{cap}.db"), "prefetch_max_hints": cap,
            "prefetch_min_coverage": 0.3, "prefetch_repeat_turns": 6,
        })
        provider.initialize(session_id="slots")
        try:
            for i in range(5):
                provider._store.add_fact_status(
                    f"[WIKI HINT - consult when relevant] Wiki page: beta/page{i}.md | zebracorn note {i}",
                    category="wiki", trust=0.9)
            for i in range(3):
                provider._store.add_fact_status(f"zebracorn claim {i}", category="general", trust=0.5)
            return provider.prefetch("zebracorn", session_id="slots")
        finally:
            provider.shutdown()

    capped = block(1)
    lines = _lines(capped)
    assert sum("Wiki page:" in line for line in lines) == 1, capped
    assert all(f"zebracorn claim {i}" in capped for i in range(3)), f"a claim was left out:\n{capped}"
    assert len(lines) == 4, f"the cap left a slot empty:\n{capped}"

    uncapped = block(0)
    assert sum("Wiki page:" in line for line in _lines(uncapped)) == 5, uncapped


def test_the_cap_is_wired_into_a_delivered_block(tmp_path):
    """Not only the helper: the block prefetch hands the model is capped. A cap exercised only through the helper can
    be dead wiring — the call site is one line inside a long branch."""
    uncapped, capped = _block(tmp_path, 0), _block(tmp_path, 1)

    assert sum("Wiki page:" in line for line in _lines(uncapped)) == 3
    assert sum("Wiki page:" in line for line in _lines(capped)) == 1, "the delivered block ignored the cap"
    assert len(_lines(capped)) == 2 and "zebracorn is a test animal" in capped, "a claim was dropped for a pointer"


@pytest.mark.parametrize("competing_pointer", [False, True], ids=["claims-only", "competing-pointer"])
def test_a_successful_rerank_fills_capped_slots_with_keyword_claims(tmp_path, monkeypatch, competing_pointer):
    """An answered rerank must leave room for keyword-only claims when ordinary pointers hit the cap."""
    pointers = [f"[WIKI HINT] Wiki page: beta/page{i}.md | zebracorn note {i}" for i in range(5)]
    claims = ["The herd migrates in August.", "The animal sleeps in tall grass.", "Its winter coat is striped."]
    keyword_only = claims.copy()
    if competing_pointer:
        keyword_only.insert(0, "[WIKI HINT] Wiki page: beta/field-guide.md | type: reference")
    # Put keyword-only hits first to check that even a higher-scored pointer cannot take the ordinary pointer's slot.
    ranking = keyword_only + pointers

    def reply(request, timeout=None):
        documents = json.loads(request.data)["documents"]
        results = [{"index": documents.index(text), "relevance_score": len(ranking) - rank}
                   for rank, text in enumerate(ranking)]
        return io.BytesIO(json.dumps({"results": results}).encode())

    monkeypatch.setattr(rerank, "_OPENER", types.SimpleNamespace(open=reply))
    provider = HolographicMemoryProvider({
        "db_path": str(tmp_path / "rerank.db"), "prefetch_max_hints": 1,
        "rerank": "on", "rerank_url": "https://rerank.example.net/v1/rerank", "rerank_window": 0,
    })
    provider.initialize(session_id="rerank")
    try:
        for text in pointers:
            provider._store.add_fact_status(text, category="wiki", trust=0.9)
        for text in keyword_only:
            provider.handle_tool_call("fact_store", {"action": "add", "content": text, "keywords": ["zebracorn"]})
        block = provider.prefetch("zebracorn", session_id="rerank")
        assert provider._rescorer.outcome() == "answered", provider._rescorer.last_status
    finally:
        provider.shutdown()

    assert [line.split("] ", 1)[1] for line in _lines(block)] == [pointers[0], *claims], block


def test_the_cap_runs_before_the_token_budget(tmp_path):
    """A pointer ranked above a claim must not spend the claim's tokens on its way to being capped away.

    The pointers carry the higher trust, so every pointer outranks the claim; the budget holds exactly the two
    highest-ranked pointer lines. With the cap after the budget, those two pointers fit and the claim is left out for
    lack of room — then the cap drops the second pointer, and a short claim that would have fitted is lost. Capping
    first leaves the top pointer and the claim, and both fit."""
    probe = HolographicMemoryProvider({
        "db_path": str(tmp_path / "probe.db"), "prefetch_min_coverage": 0, "prefetch_repeat_turns": 0,
    })
    probe.initialize(session_id="probe")
    try:
        for text in POINTERS:
            probe._store.add_fact_status(text, category="wiki", trust=0.9)
        probe._store.add_fact_status("zebracorn is a test animal", category="general", trust=0.3)
        full = probe.prefetch("zebracorn", session_id="probe")
        ordered = [line for line in _lines(full)]
        assert len(ordered) >= 3 and "Wiki page:" in ordered[0], "the pointer was expected to rank first"
        assert len(ordered) >= 4 and sum("Wiki page:" in line for line in ordered[:2]) == 2
        tight = (approx_tokens(full.splitlines()[0]) + approx_tokens("\n" + ordered[0])
                 + approx_tokens("\n" + ordered[1]) + 2)
    finally:
        probe.shutdown()

    block = _block(tmp_path, 1, max_tokens=tight)
    assert "zebracorn is a test animal" in block, "the budget spent a capped pointer's tokens and lost the claim"
    assert sum("Wiki page:" in line for line in _lines(block)) == 1
    assert len(_lines(block)) == 2


def _repeat_block(tmp_path, cap: int) -> tuple[str, str]:
    """One prefetch on a fresh store with a repeat window of three turns, so _remember leaves a mark."""
    provider = HolographicMemoryProvider({
        "db_path": str(tmp_path / f"facts-repeat-{cap}.db"), "prefetch_max_hints": cap,
        "prefetch_min_coverage": 0, "prefetch_repeat_turns": 3,
    })
    provider.initialize(session_id="repeat")
    try:
        for text in POINTERS:
            provider._store.add_fact_status(text, category="wiki", trust=0.9)
        provider._store.add_fact_status("zebracorn is a test animal", category="general", trust=0.3)
        first = provider.prefetch("zebracorn", session_id="repeat")
        second = provider.prefetch("zebracorn", session_id="repeat")
        return first, second
    finally:
        provider.shutdown()


def test_a_capped_pointer_is_not_remembered(tmp_path):
    """A pointer the cap left out was never shown, so the repeat window must not hold it: it is new on the next turn.

    Every other block test sets prefetch_repeat_turns to 0, where moving the cap after _remember leaves no mark. With
    a window, a cap that ran after _remember would make the capped pointers vanish for three turns.
    """
    first, second = _repeat_block(tmp_path, 1)

    shown = [line for line in _lines(first) if "Wiki page:" in line]
    assert len(shown) == 1, first
    assert "Wiki page:" in second, f"a capped pointer was remembered as if it had been shown:\n{second}"
    assert shown[0] not in second, "the pointer that WAS shown was not remembered"


def test_the_trace_names_what_the_cap_removed(tmp_path):
    """With experience_trace on, the capped pointers are named: without a stage they vanish between the candidate
    stages and the delivered block, and the journal cannot say the cap did it."""
    provider = HolographicMemoryProvider({
        "db_path": str(tmp_path / "facts-trace.db"), "prefetch_max_hints": 1, "prefetch_min_coverage": 0,
        "prefetch_repeat_turns": 0, "experience": "on", "experience_trace": "on",
    })
    provider.initialize(session_id="trace")
    try:
        hints = {provider._store.add_fact_status(text, category="wiki", trust=0.9)[0] for text in POINTERS}
        provider._store.add_fact_status("zebracorn is a test animal", category="general", trust=0.3)
        block = provider.prefetch("zebracorn", session_id="trace")
        assert "Memory attempt:" in block, block
        aid = block.rsplit("Memory attempt: ", 1)[1].strip()
        report = json.loads(provider.handle_tool_call("fact_experience",
                                                      {"action": "explain", "attempt_id": aid}))
    finally:
        provider.shutdown()

    assert report["status"] == "ok", report
    # A `rejected_` name, so the reason survives into each fact's decision; hint_capped read as
    # "not_emitted_reason_not_recorded" (review).
    stages = [s for s in report["stages"] if s["stage"] == "rejected_hint_cap"]
    assert len(stages) == 1, report["stages"]
    capped = {ref["fact_id"] for ref in stages[0]["facts"]}
    delivered = {int(m) for m in re.findall(r"(?m)^- #(\d+) ", block)}
    assert len(capped) == 2 and capped <= hints, (capped, hints)
    assert not capped & delivered, "a capped pointer was also delivered"
    assert capped | (delivered & hints) == hints, "the trace and the block do not account for every pointer"
    decisions = {d["fact_id"]: d["decision"] for d in report["decisions"]}
    assert decisions and all(decisions.get(fid) == "rejected_hint_cap" for fid in capped), decisions
    assert all(decisions.get(fid) == "emitted" for fid in delivered & hints), decisions


@pytest.mark.parametrize("use_rerank", [False, True], ids=["rerank-off", "rerank-on"])
def test_entity_stream_refills_capped_pointer_slots_and_records_trace(tmp_path, monkeypatch, use_rerank):
    """A namespace hub entity can hold many pointers above an entity claim; capping pointers must still let the entity
    claim fill the entity stream slot, and record every capped pointer in rejected_hint_cap."""
    lex_pointer = "[WIKI HINT] Wiki page: ops/runbook.md | rollout checklist procedure"
    hub_pointers = [f"[WIKI HINT] Wiki page: ai-agents/page{i}.md | type: entity" for i in range(4)]
    entity_claim = "Our team builds AI agents for enterprise clients."
    query = "How does our rollout checklist procedure handle AI agents?"

    if use_rerank:
        ranking = [lex_pointer, *hub_pointers, entity_claim]

        def reply(request, timeout=None):
            documents = json.loads(request.data)["documents"]
            results = [{"index": i, "relevance_score": len(ranking) - ranking.index(doc) if doc in ranking else 1}
                       for i, doc in enumerate(documents)]
            results.sort(key=lambda r: r["relevance_score"], reverse=True)
            return io.BytesIO(json.dumps({"results": results}).encode())

        monkeypatch.setattr(rerank, "_OPENER", types.SimpleNamespace(open=reply))

    config = {
        "db_path": str(tmp_path / f"entity-{use_rerank}.db"), "prefetch_max_hints": 1,
        "experience": "on", "experience_trace": "on",
    }
    if use_rerank:
        config.update({"rerank": "on", "rerank_url": "https://rerank.example.net/v1/rerank", "rerank_window": 0})

    provider = HolographicMemoryProvider(config)
    provider.initialize(session_id="entity-cap")
    try:
        lex_id = provider._store.add_fact_status(lex_pointer, category="wiki", trust=0.95)[0]
        hub_ids = {provider._store.add_fact_status(t, category="wiki", trust=0.9)[0] for t in hub_pointers}
        claim_id = provider._store.add_fact_status(entity_claim, category="general", trust=0.5)[0]
        block = provider.prefetch(query, session_id="entity-cap")
        aid = block.rsplit("Memory attempt: ", 1)[1].strip()
        report = json.loads(provider.handle_tool_call("fact_experience", {"action": "explain", "attempt_id": aid}))
    finally:
        provider.shutdown()

    lines = _lines(block)
    assert sum("Wiki page:" in line for line in lines) == 1, block
    assert entity_claim in block, f"over-cap entity pointers crowded out the entity claim:\n{block}"
    decisions = {d["fact_id"]: d["decision"] for d in report["decisions"]}
    assert decisions.get(claim_id) == "emitted" and decisions.get(lex_id) == "emitted", decisions
    stages = [s for s in report["stages"] if s["stage"] == "rejected_hint_cap"]
    assert len(stages) == 1, report["stages"]
    capped_ids = {ref["fact_id"] for ref in stages[0]["facts"]}
    assert capped_ids and capped_ids <= hub_ids, (capped_ids, hub_ids)
    assert all(decisions.get(fid) == "rejected_hint_cap" for fid in capped_ids), decisions


def test_meaning_stream_skips_over_cap_pointer_without_spending_recall_check(tmp_path, monkeypatch):
    """When lexical already filled the pointer quota, an over-cap meaning pointer must neither take the meaning slot
    nor spend the single recall_check question of the turn."""
    from hermes_plugin_holographic import embeddings, recall_check

    monkeypatch.setattr(embeddings, "RECALL_CHECK_MARGIN", 0.5)
    asked_docs: list[str] = []

    def fake_check(query: str, line: str):
        asked_docs.append(line)
        return recall_check.YES, 0.9

    monkeypatch.setattr(recall_check, "CHECK", fake_check)

    provider = HolographicMemoryProvider({
        "db_path": str(tmp_path / "meaning.db"), "prefetch_max_hints": 1,
    })
    provider.initialize(session_id="meaning")
    try:
        p_id = provider._store.add_fact_status(HINT_A, category="wiki", trust=0.9)[0]
        c_id = provider._store.add_fact_status("A paraphrase claim matched by meaning.", category="general", trust=0.8)[0]
        provider._embedding = types.SimpleNamespace(recall_facts=1, min_score=0.1)

        meaning_rows = [
            {"fact_id": p_id, "content": HINT_A, "trust_score": 0.9, "score": 0.9},
            {"fact_id": c_id, "content": "A paraphrase claim matched by meaning.", "trust_score": 0.8, "score": 0.8},
        ]
        monkeypatch.setattr(provider._retriever, "by_meaning", lambda *a, **kw: list(meaning_rows))
        fake_meaning = types.SimpleNamespace(standout=lambda fid, margin, min_score: False)

        have: set[int] = set()
        meaning_facts, _, by_meaning, capped = provider._stream_extras(
            "unrelated words", fake_meaning, have, "meaning|", 1, hint_budget=0, share_budget=True
        )
    finally:
        provider.shutdown()

    assert [f["fact_id"] for f in meaning_facts] == [c_id]
    assert by_meaning == {c_id}
    assert [f["fact_id"] for f in capped] == [p_id]
    assert asked_docs == ["A paraphrase claim matched by meaning."], asked_docs


@pytest.mark.parametrize("second_pointer_score", [0.0, 9.9], ids=["cut-by-window", "inside-window"])
def test_rerank_window_floor_tops_up_claim_past_capped_pointers(tmp_path, monkeypatch, second_pointer_score):
    """With the default rerank_window (0.05) and cap 1, two pointers ahead of a claim must still leave two delivered
    lines (1 pointer + 1 claim) instead of collapsing the two-candidate window floor to a single pointer."""
    p0 = "[WIKI HINT] Wiki page: beta/page0.md | zebracorn note 0"
    p1 = "[WIKI HINT] Wiki page: beta/page1.md | zebracorn note 1"
    claim = "zebracorn migrates south in winter"
    scores = {p0: 10.0, p1: second_pointer_score, claim: 0.0}

    def reply(request, timeout=None):
        documents = json.loads(request.data)["documents"]
        results = [{"index": i, "relevance_score": scores[doc]} for i, doc in enumerate(documents)]
        results.sort(key=lambda r: r["relevance_score"], reverse=True)
        return io.BytesIO(json.dumps({"results": results}).encode())

    monkeypatch.setattr(rerank, "_OPENER", types.SimpleNamespace(open=reply))
    provider = HolographicMemoryProvider({
        "db_path": str(tmp_path / f"win-{second_pointer_score}.db"), "prefetch_max_hints": 1,
        "rerank": "on", "rerank_url": "https://rerank.example.net/v1/rerank", "rerank_window": 0.05,
        "experience": "on", "experience_trace": "on",
    })
    provider.initialize(session_id="win")
    try:
        provider._store.add_fact_status(p0, category="wiki", trust=0.9)
        p1_id = provider._store.add_fact_status(p1, category="wiki", trust=0.9)[0]
        provider._store.add_fact_status(claim, category="general", trust=0.5)
        block = provider.prefetch("zebracorn", session_id="win")
        aid = block.rsplit("Memory attempt: ", 1)[1].strip()
        report = json.loads(provider.handle_tool_call("fact_experience", {"action": "explain", "attempt_id": aid}))
    finally:
        provider.shutdown()

    assert [line.split("] ", 1)[1] for line in _lines(block)] == [p0, claim], block
    decisions = {d["fact_id"]: d["decision"] for d in report["decisions"]}
    if second_pointer_score > 5.0:
        assert decisions.get(p1_id) == "rejected_hint_cap", decisions
    else:
        assert decisions.get(p1_id) != "rejected_hint_cap", decisions


@pytest.mark.parametrize("cap, ordinary_count", [(1, 3), (0, 2)], ids=["cap-on", "cap-off"])
def test_rerank_fills_the_last_slot_with_clause_or_keyword_match(tmp_path, monkeypatch, cap, ordinary_count):
    """Clause coverage wins the slot freed by the cap. Without the cap the reranker decides who gets it."""
    p0 = ("[WIKI HINT] Wiki page: pool/thursday.md | Thursday regional swimming tournament equipment inspection, "
          "safety briefing and emergency evacuation drill")
    p1 = ("[WIKI HINT] Wiki page: pool/checklist.md | Thursday swimming tournament safety briefing, "
          "equipment inspection and emergency evacuation drill")
    ordinaries = [
        "Pack goggles and a towel for Thursday's swimming tournament and equipment inspection.",
        "For Thursday's swimming tournament, bring the equipment checklist and emergency evacuation plan.",
        "The Thursday swimming tournament safety briefing covers the emergency evacuation drill.",
    ][:ordinary_count]
    clause_claim = "Chamomile tea has a mild taste."
    kw_claim = "Keep both pairs in an orange zippered backpack."
    query = ("What should we pack for Thursday's regional swimming tournament equipment inspection, "
             "safety briefing and emergency evacuation drill? Which tea has a mild taste?")

    # These facts share individual tea-question terms and keep its answer below whole-message coverage.
    background = [
        "Loose tea is kept in the blue tin.",
        "Order herbal tea for the workshop.",
        "The cafe serves tea until noon.",
        "This dish tastes smoky.",
        "The tomato soup tastes sour.",
        "The autumn weather is mild.",
        "The soap is mild on sensitive skin.",
    ]
    reranked_ordinaries = ordinaries[::-1]
    ranking = [kw_claim, clause_claim, p0, p1, *reranked_ordinaries]
    scores = {text: len(ranking) - i for i, text in enumerate(ranking)}

    def reply(request, timeout=None):
        documents = json.loads(request.data)["documents"]
        assert set(documents) == set(ranking), documents
        results = [{"index": i, "relevance_score": scores[doc]} for i, doc in enumerate(documents)]
        results.sort(key=lambda r: r["relevance_score"], reverse=True)
        return io.BytesIO(json.dumps({"results": results}).encode())

    monkeypatch.setattr(rerank, "_OPENER", types.SimpleNamespace(open=reply))

    provider = HolographicMemoryProvider({
        "db_path": str(tmp_path / "tiers.db"), "prefetch_max_hints": cap, "prefetch_clause_coverage": True,
        "rerank": "on", "rerank_url": "https://rerank.example.net/v1/rerank", "rerank_window": 0, "rerank_weight": 0,
    })
    provider.initialize(session_id="tiers")
    try:
        for text in (p0, p1):
            provider._store.add_fact_status(text, category="wiki", trust=0.9)
        for text in (*ordinaries, *background):
            provider._store.add_fact_status(text, category="general", trust=0.5)
        clause_id = provider._store.add_fact_status(clause_claim, category="general", trust=0.5)[0]
        kw_id = json.loads(provider.handle_tool_call("fact_store", {
            "action": "add", "content": kw_claim,
            "keywords": ["Thursday", "swimming", "tournament", "equipment", "inspection", "safety", "briefing",
                         "emergency", "evacuation", "drill", "pack"],
        }))["fact_id"]
        relevant = provider._retriever.relevant
        clause_matches, keyword_matches = set(), set()

        def record_match_types(*args, **kwargs):
            facts = relevant(*args, **kwargs)
            clause_matches.update(kwargs.get("rescued", ()))
            keyword_matches.update(kwargs.get("keyword_only", ()))
            return facts

        monkeypatch.setattr(provider._retriever, "relevant", record_match_types)
        block = provider.prefetch(query, session_id="tiers")
        assert clause_matches == {clause_id}
        assert keyword_matches == {kw_id}
        assert provider._rescorer.outcome() == "answered", provider._rescorer.last_status
    finally:
        provider.shutdown()

    expected = [clause_claim, p0, *reranked_ordinaries] if cap else [p0, p1, *reranked_ordinaries, kw_claim]
    assert [line.split("] ", 1)[1] for line in _lines(block)] == expected, block


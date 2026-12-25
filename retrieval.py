"""Fact retrieval for the memory store: FTS5 keyword candidates reranked with Jaccard and HRR similarity, weighted by
trust (ported from KIK memory_agent.py); entity recall straight from the entity index."""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .store import MemoryStore

from . import holographic as hrr
from .entities import _MAX_COUNTED_IDS
from .graph import GRAPH_MAX_ENTITY_DEGREE, GRAPH_NEIGHBOUR_CAP
from . import text as _text
from .embeddings import FIRST_MODEL_FLOOR, VECTORS, Meaning, VectorIndex, z_bar
from .history import CLOSED, HistoryMixin, error_kind, version_state
from .text import (CJK_NEGATORS, CLAIM_WORDS, UNSEGMENTED, analyze, content_chars, contrastive, korean_negation,
                   negators, content_keys, content_stems, gram_coverage, gram_held, is_chinese, is_greeting, is_sea, name_forms,
                   name_lemmas, query_grams, query_terms, question_parts, run_grams, soft_jaccard, soft_overlap, words,
                   zh_char_text)

logger = logging.getLogger(__name__)

# A long message compared sentence by sentence (by_sentences, embedding_long_messages): the bar is z_bar with this margin.
# Set 2026-12-23 on the dev half of tools/household.py (made-up facts, English and Russian, questions put inside unrelated
# texts), stores of 42 and 199 facts, gemini-embedding-2 and text-embedding-3-small. A z grows with the store: a fixed
# 3.5, which holographic-memory uses, found less among 42 facts. On the test half, run once: hits 4 -> 48 of 100 at 42 facts
# and 4 -> 38 at 199 with gemini-embedding-2; 4 -> 69 at both with text-embedding-3-small, with 0.4 and 1.7 stray facts.
SENTENCE_FACTS, SENTENCE_PAIRS, SENTENCE_MARGIN = 5, 5, 0.5


def _only_latin_language(text: str, language: str) -> bool:
    """Require a single detected language. Analysis.langs describes Latin words only in mixed-script text."""
    analysis = analyze(text)
    return analysis.determined and analysis.langs == (language,) and all(
        not char.isalpha() or _text.word_script(char) == "latin" for char in text)


_FACT_COLUMNS = "fact_id, content, category, tags, trust_score, retrieval_count, helpful_count, created_at, updated_at"
_F_COLUMNS = ", ".join(f"f.{c.strip()}" for c in _FACT_COLUMNS.split(","))
_ROLE_ENTITY, _ROLE_CONTENT = hrr.ROLE_ENTITY, hrr.ROLE_CONTENT
# FTS5 operator characters. Inside a token they become spaces of a quoted phrase: "pve-01" -> "pve 01", the same two
# tokens unicode61 indexed, adjacent (deleting them gave "pve01", which matches nothing).
_FTS_OPERATORS = str.maketrans({c: " " for c in '"()*^:-+'})
_RE_UNSEGMENTED = UNSEGMENTED



def _says_little(number: str) -> bool:
    """A number too common to pick a fact out: of one digit or two, or a year. "443", "3.12", "8095" are not."""
    digits = "".join(c for c in number if c.isdigit())
    return len(digits) < 3 or bool(re.fullmatch(r"(?:19|20)\d\d", digits))


def _numbered(text: str) -> list[tuple[str, str]]:
    """The numbers of *text* that name one thing (_names_one_thing), each with the first four letters of the word before
    it, whatever its case form: ("tick", "4521"), («тике», "4999"); "" for a short word or none («за 5000»)."""
    return [((m[1] or "")[:4].casefold(), m[2]) for m in re.finditer(
        r"(?:(?<![^\W\d_])([^\W\d_]{4,24})[ \t]{1,3}[#№]?)?(?<![\w.,:/-])(\d{4,})(?![\w:/-])", text) if _names_one_thing(m[2])]


def _names_one_thing(number: str) -> bool:
    """Four digits and more in a row that are not a year: a port, a ticket, an order. A fact that holds it is what a
    message of any length asks about (seven and more are identifiers: text.is_plain_number)."""
    return bool(re.fullmatch(r"\d{4,}", number)) and not _says_little(number)


# A letter or digit written against unsegmented script ("用keyring保存"): FTS5 holds the two as one token (_glued).
# One character of that script, not a run (Codex review on GitHub: UNSEGMENTED's runs made a long run with no letter
# after it n² steps, 16 s for 30,000 characters).
_UNSEGMENTED_CHAR = "[" + "".join(re.findall(r"\[([^\]]*)\]", UNSEGMENTED.pattern)) + "]"
_GLUED = re.compile(rf"[a-z0-9]{_UNSEGMENTED_CHAR}|{_UNSEGMENTED_CHAR}[a-z0-9]")


def _glued_at(text: str, start: int, end: int) -> bool:
    """Does the word at text[start:end] touch unsegmented script on a side, and no letter or digit of another script
    on either (Codex review: "яkeyring保存" holds no "keyring"; Term._bounded stops only ASCII ones)?"""
    sides = [text[k] for k in (start - 1, end) if 0 <= k < len(text)]
    return any(UNSEGMENTED.match(c) for c in sides) and not any(c.isalnum() and not UNSEGMENTED.match(c) for c in sides)
# The commonest Indonesian function words: a store with none of them holds no Indonesian, and Latin words of a query
# of undetermined language need no word scan (Indonesian prefixes are what hides a word from FTS5).
_INDONESIAN_PROBE = '"yang" OR "dengan" OR "untuk" OR "tidak" OR "adalah" OR "sudah" OR "belum"'
# ... and of German, whose compounds hide their last word from a prefix query ("Katze" in "Familienkatze").
_GERMAN_PROBE = '"und" OR "nicht" OR "ist" OR "sind" OR "der" OR "das" OR "eine" OR "mit"'
# ... Dutch (plurals that change the word: "raam" / "ramen"), Turkish (consonant changes: "kitap" / "kitabı") and
# Polish (ł, and words typed without their marks), with words no other supported language writes as a word of its own.
_DUTCH_PROBE = '"het" OR "een" OR "niet" OR "zijn" OR "wordt" OR "naar"'
_TURKISH_PROBE = '"bir" OR "için" OR "değil" OR "gibi" OR "olarak" OR "çok"'
_POLISH_PROBE = '"się" OR "jest" OR "oraz" OR "który" OR "przez" OR "jak"'
_SCAN_PROBE = " OR ".join((_INDONESIAN_PROBE, _GERMAN_PROBE, _DUTCH_PROBE, _TURKISH_PROBE, _POLISH_PROBE))
# A question told to be in one of these languages scans whatever the store holds: the probe words above are a sample,
# and a store of short facts may have none of them ("Kitabı masada bıraktım." asked as "Kitap nerede?")
_SCAN_LANGUAGES = frozenset({"id", "de", "tr", "pl", "nl", "ha", "et"})  # Estonian: "Toit on kapis" asked as "toidust"
# A store with a fact that writes a Hausa hooked letter (ɓ ɗ ƙ ƴ) scans too: the index keeps those letters, so
# "kwallon kafa" typed without them cannot reach "ƙwallon ƙafa" by a prefix query, whatever language the store is in.
# Only words the analysis marks for the scan are scanned: a question in Hausa or of undetermined language, not one told
# to be English or Spanish ("Who plays kwallon kafa?"), as with Polish ł typed as l from English text.
_HOOKED_GLOB = "*[ɓɗƙƴƁƊƘƳ]*"


# Search by meaning: what a message names (_inner_names).
_RE_NAME_WORD = re.compile(r"[^\W\d_]+")
_RE_SENTENCE_END = re.compile(r"[.!?…。！？]+(?:\s+|$)")


def _inner_names(query: str) -> list[str]:
    """Capitalized words inside a sentence ("When is Peter's birthday?" -> Peter): what a message names. Not a
    sentence's first word, and nothing in German, where every noun is capitalized."""
    if not query or analyze(query).german:
        return []
    return _inner_capitals(query)


def _inner_capitals(query: str) -> list[str]:
    """Capitalized words inside a sentence, German nouns among them: what may be a name."""
    names = []
    for sentence in _RE_SENTENCE_END.split(query):
        for i, m in enumerate(_RE_NAME_WORD.finditer(sentence)):
            word = m.group(0)
            if i and len(word) > 1 and word[0].isupper() and word[1:].islower():
                names.append(word)
    return names


def _capitalized(text: str, inner: bool) -> str:
    """*text* with every word that is not written with a capital (or, when *inner*, is the first of its sentence) cut
    out as a line break: what store.mentioned_entity_ids may read as a name, and nothing a lower-case word says («чай»
    is no mention of a «Чай»)."""
    ends = [m.end() for m in _RE_SENTENCE_END.finditer(text or "")]
    out, last, e, first = [], 0, 0, True
    for m in _RE_NAME_WORD.finditer(text or ""):
        while e < len(ends) and ends[e] <= m.start():
            e, first = e + 1, True
        word = m.group(0)
        capital = len(word) > 1 and word[0].isupper() and word[1:].islower() and not (inner and first)
        out += [text[last:m.start()], word if capital else "\n"]
        last, first = m.end(), False
    return "".join(out) + (text or "")[last:]


def _name_forms(analysis) -> frozenset:
    """Keys of a fact's words read as names (text.name_forms): the short stems a plain text drops, by which a case
    form of a known name is found in it («Яны» holds «ян»). Not its function words: «и» is no form of «Ия»."""
    return frozenset().union(*(name_forms(w.text) for w in analysis.words if not w.stop and not w.identifier))


def _distinct_words(terms) -> int:
    """How many words of a message the terms are: two forms of one word, or two words of one root ("музыку",
    "музыкальное"), are one."""
    groups: list = []
    for t in terms:
        for g in groups:
            if not (t.keys | t.roots).isdisjoint(g):
                g |= t.keys | t.roots
                break
        else:
            groups.append(set(t.keys | t.roots))
    return len(groups)


def _fact_text(fact: dict) -> str:
    """What a fact is searched by: its text, the user's tags and the agent's keywords (README, keywords) — not the
    "keywords:" mark they are stored under: "keywords?" or "music keywords" met it in every fact that had keywords
    (Codex review 2026-12-02)."""
    tags, keywords = _text._split_tags(fact.get("tags"))
    return " ".join([fact.get("content", ""), tags, *keywords])


_WARNED: set[str] = set()  # failures said once each (a damaged index fails on every turn)
# Each line is a fixed place and an error's kind, so the set stays small by itself; the bound only stops a fault
# from growing it for ever. 64 was reached by the provider's actions alone and hid the next new failure (Codex
# review of 0.17.8).
_WARNED_MAX = 4096


def _warn_once(what: str, exc: Exception) -> None:
    text = f"{what} ({error_kind(exc)})"
    if text not in _WARNED and len(_WARNED) < _WARNED_MAX:
        _WARNED.add(text)
        logger.warning("holographic: %s", text)


def _fact_row(row) -> dict:
    """A fact row as a dict with our own columns only: a store migrated from another embedding deployment can carry
    e.g. a ``facts.embedding`` BLOB, and ``SELECT *`` / ``f.*`` would hand it to the tool result, where JSON
    serialization fails on every search (reported on a live store, 0.14.1) — and a foreign text column would leak
    whatever it holds. ``hrr_vector`` stays: scoring reads it and pops it before anything is returned."""
    return {k: v for k, v in dict(row).items() if k in _ROW_KEYS}


def _scan_language(query: str) -> bool:
    """Is *query* in a language whose other word forms the FTS index cannot reach (told by its function words)?"""
    if not query:
        return False
    analysis = analyze(query)
    return analysis.determined and not _SCAN_LANGUAGES.isdisjoint(analysis.langs)


# Graph recall (Phase 4) is bounded, and inside search() a graph discovery never displaces a text hit: it fills the
# result list only where the text side left room. Measured on a keyword-rich live store (807 facts), a discovery
# scores ~0.05 against text hits of 0.17-0.42, so interleaving one into slot 4 would push a genuine hit out for
# filler. A caller that rescores the whole pool afterwards (the memory_search tool, prefetch with the reranker on)
# judges order again and may put a discovery above a text hit; that is the rescorer's call, not this rule's.
_GRAPH_FACT_CAP = 40        # extra facts admitted from the neighbours of the query's entities
_GRAPH_MIN_REL_RATIO = 0.5  # a discovery must carry >= half the WEAKEST shown text hit to be shown at all
_GRAPH_SEED_CAP = 25        # entity ids resolved from one query that seed the walk


class _Corpus:
    """What a search runs over: the current facts, or (``as_of``) the versions that may have held on a date. *source*
    is a table or a subquery with the columns of ``facts``, *key* its row id, *fts* the FTS5 index over it."""

    __slots__ = ("source", "params", "fts", "key", "cache")

    def __init__(self, source: str, params: tuple, fts: str, key: str, cache: dict):
        self.source, self.params, self.fts, self.key, self.cache = source, params, fts, key, cache


# Versions that may have held on a date (as_of): corrected ones never did. Trust: the fact's while the version is
# current, else the snapshot taken when it was closed.
_AS_OF_TEMPLATE = (
    "(SELECT v.version_id, v.fact_id, v.seq, v.content, v.category, v.tags, v.status, v.valid_from, v.valid_to, "
    "v.valid_to_exact, v.recorded_on, " + HistoryMixin.NEXT_BY + " AS next_by, v.recorded_at AS created_at, COALESCE(v.closed_at, v.recorded_at) AS updated_at, "
    "COALESCE(c.trust_score, v.trust_score, ?) AS trust_score, 0 AS retrieval_count, NULL AS hrr_vector{merged} "
    "FROM fact_versions v LEFT JOIN facts c ON c.fact_id = v.fact_id AND v.status = 'current' {join}"
    "WHERE v.status != 'corrected' AND (v.valid_from IS NULL OR v.valid_from <= ?) AND (v.valid_to IS NULL OR "
    + HistoryMixin.ENDS + " > ?){gone})")
# A merged version (0.19.0) carries its merge row: the day it was merged clips it (HistoryMixin.clip_version). A file
# no writer of 0.19.0 has opened has no fact_merges table: a reader of it takes the source without the join.
_AS_OF_MERGED = {"merged": ", m.merged_at, m.into_fact_id AS merged_into",
                 "join": "LEFT JOIN fact_merges m ON m.from_fact_id = v.fact_id AND v.status = 'merged' "}
_AS_OF_SOURCE = _AS_OF_TEMPLATE.format(**_AS_OF_MERGED, gone="")
_AS_OF_SOURCE_PLAIN = _AS_OF_TEMPLATE.format(merged="", join="", gone="")
# Every column a candidate read may return: the facts table's, the as_of source's extras and the FTS rank. Anything
# else in a row (a column left by another program) is not ours and never reaches a result (_fact_row).
_AS_OF_EXTRA = ("version_id", "seq", "status", "valid_from", "valid_to", "valid_to_exact", "recorded_on", "next_by", "merged_at",
                "merged_into")
# unhelpful_count (0.37.0) is ours but not in _FACT_COLUMNS: a reader of a file no 0.37.0 writer migrated has none
_ROW_KEYS = frozenset([c.strip() for c in _FACT_COLUMNS.split(",")] + ["unhelpful_count", "hrr_vector",
                                                                        "fts_rank_raw", *_AS_OF_EXTRA])


def _shift(sim: float) -> float:
    """Cosine similarity [-1, 1] -> [0, 1]."""
    return (sim + 1.0) / 2.0


def _related_floor(dim: int) -> float:
    """Residual similarity a fact must reach to count as structurally tied to an entity in `related`. Measured at
    dim=1024 on 400 facts with one to four entities: tied facts >= 0.35, the best of 17k untied pairs 0.088; 0.2 sits
    in the gap with a wide margin. Small dimensions get a proportionally higher floor (8 sd of chance similarity)."""
    return min(0.5, max(0.2, 8.0 * math.sqrt(0.5 / max(dim, 1))))


class FactRetriever:
    """Multi-strategy fact retrieval with trust-weighted scoring."""

    def __init__(self, store: MemoryStore, temporal_decay_half_life: int = 0,  # days, 0 = disabled
                 fts_weight: float = 0.4, jaccard_weight: float = 0.3, hrr_weight: float = 0.3, hrr_dim: int = 1024):
        self.store, self.half_life, self.hrr_dim = store, temporal_decay_half_life, hrr_dim
        self._configured = (fts_weight, jaccard_weight, hrr_weight)
        self._weights: tuple[float, float, float] | None = None  # settled on the first search, not here (#145156)
        # row id -> (text, Analysis), for word-level scans: one cache for the current facts, one for versions
        self._current = _Corpus("facts", (), "facts_fts", "fact_id", {})
        self._version_cache: dict[int, tuple[str, object]] = {}
        self._glued_cache: tuple | None = None  # (facts_version, _glued_rows of the current facts)
        # search by meaning, built on first use: one index per (table, model) in use — the first model's, and the
        # reserve model's when one is set (0.47.0)
        self._vectors: dict[tuple[str, str], VectorIndex] = {}
        # prefetch_clause_coverage (an experiment, off by default): relevant() gives a fact it left out a second look
        # against each of a message's two questions (_clause_rescue)
        self.clause_coverage = False
        # Graph recall (Phase 4), off by default until it is measured on a real store: a discovery is a fact the
        # words never matched, reached through a co-occurrence edge.
        self.graph_expansion = False

    def _settled(self) -> tuple[float, float, float]:
        """(fts, jaccard, hrr) weights, settled on first use: without numpy the HRR share goes to the words. Asking
        has_numpy() here and not in __init__ keeps a provider that only starts from importing numpy (#145156)."""
        if self._weights is None:
            fts, jaccard, structure = self._configured
            if structure > 0 and not hrr.has_numpy():
                fts, jaccard, structure = 0.6, 0.4, 0.0
            self._weights = (fts, jaccard, structure)
        return self._weights

    @property
    def fts_weight(self) -> float:
        return self._settled()[0]

    @property
    def jaccard_weight(self) -> float:
        return self._settled()[1]

    @property
    def hrr_weight(self) -> float:
        return self._settled()[2]

    def _as_of(self, day: str) -> _Corpus:
        if self.store._merges_ready():
            # Merged versions that no longer hold on the day leave before ranking (they would take the pool).
            gone = self.store.merged_gone_by(day)
            source = _AS_OF_TEMPLATE.format(**_AS_OF_MERGED, gone=f" AND v.version_id NOT IN "
                                            f"({','.join(str(int(i)) for i in gone)})" if gone else "")
        else:
            source = _AS_OF_SOURCE_PLAIN
        return _Corpus(source, (self.store.default_trust, day, day), "fact_versions_fts", "version_id",
                       self._version_cache)

    def _atom(self, word: str):
        return hrr.encode_atom(word, self.hrr_dim)

    def _phases(self, blob: bytes):
        """Decode a stored vector; None for a blob of another dimension or a damaged one (logged, row skipped)."""
        try:
            return hrr.bytes_to_phases(blob, dim=self.hrr_dim)
        except (ValueError, TypeError) as exc:
            logger.warning("holographic: skipping an unreadable HRR vector (%s)", exc)
            return None

    def search(self, query: str, category: str | None = None, min_trust: float = 0.3, limit: int = 10,
               corpus: _Corpus | None = None, roots: bool = True, meaning: Meaning | None = None) -> list[dict]:
        """FTS5 candidates (limit*3) → Jaccard + HRR rerank → trust weighting → optional temporal decay
        0.5^(age_days / half_life). Returns fact dicts with 'score', sorted desc. *corpus*: the current facts by
        default; search_as_of passes the versions of a date. *roots*=False matches words exactly, as 0.8.0 did (the
        candidates of write_check: a word of the same root must not crowd a conflict out). *meaning* (search by
        meaning on: prefetch and fact_store search only) adds closeness in meaning to the rerank; the candidates are
        still the words' (by_meaning offers the rest)."""
        corpus = corpus or self._current
        key = corpus.key
        terms = query_terms(query or "")
        candidates = {f[key]: f for f in self._fts_candidates(query, category, min_trust, limit * 3, corpus)
                      if self._contains_a_term(terms, f, exact=not roots)}
        extra = " OR ".join(e for e in (t.fts_extra() for t in terms if t.fts_ok) if e) if roots else ""
        first = False  # Estonian: a fact was brought in by the first form of a case form ("koolis" / "kool")
        if extra:  # words of the same root: only what the words' own forms missed, ranked below them
            for fact in self._fts_query(extra, category, min_trust, limit * 3, corpus):
                if fact[key] not in candidates and self._contains_a_term(terms, fact):
                    fact["fts_rank"] *= _text._DERIV_WEIGHT
                    candidates[fact[key]] = fact
                    first = first or any(t.guesses for t in terms)
        for fact in [*self._ngram_candidates(query, category, min_trust, limit * 3, corpus),
                     *self._glued_candidates(terms, category, min_trust, limit * 3, corpus)]:
            if fact[key] not in candidates or candidates[fact[key]].get("fts_rank", 0) < fact["fts_rank"]:
                candidates[fact[key]] = fact
        for fact in self._scan_candidates(terms, category, min_trust, limit * 3, corpus, exact=not roots, query=query):
            candidates.setdefault(fact[key], fact)  # fills in what FTS cannot see; FTS ranks what it found
        # BM25 does not see roots: a fact holding "Марина" and "по ночам" ranks with every other fact about Marina for
        # "ночная подработка Марины", and "The walker" matches the prefix "walk"* as fully as a fact with "walk". When
        # any candidate meets any term only through a root (its own or the fact's), all of them are ranked by the
        # weighted share of the query they hold, which counts the root at _DERIV_WEIGHT (as as_of always is). The
        # same when an Estonian first form brought a fact in: it holds the word itself, and BM25 ranked it for the
        # other query (above) only.
        # Ranking runs on the TEXT candidates, before any discovery is added: a discovery carries fts_rank 0 by
        # construction, but one that holds part of a query word would otherwise flip the coverage test for the whole
        # set and rewrite every text hit's rank — text order must not depend on the graph.
        if corpus is not self._current:
            self._corpus_rank(query, terms, list(candidates.values()), category, min_trust, corpus)
        elif roots and (first or any(0.0 < t.match(analyze(_fact_text(f))) < 1.0
                                     for f in candidates.values() for t in terms)):
            self._coverage_rank(query, terms, list(candidates.values()))
        # Graph recall: one hop out of the entities the query resolves to. Only over the current facts, only in
        # the roots=True mode a user's query takes (write_check's exact mode asks a different question), and only
        # when the graph is enabled.
        expanded = self._expand_by_graph(query, candidates, category, min_trust) \
            if self.graph_expansion and corpus is self._current and roots else set()
        return self._rerank(query, list(candidates.values()), limit,
                            meaning if corpus is self._current else None, expanded=expanded)

    def _expand_by_graph(self, query: str, candidates: dict, category, min_trust: float) -> set[int]:
        """Add the facts of entities one hop from the query's entities; returns their fact_ids.

        Bounded on both ends: an entity touching more than GRAPH_MAX_ENTITY_DEGREE others is a hub (a namespace, a
        project every fact mentions), and expanding from it — or into it — offers arbitrary neighbours, not related
        ones. Facts are added through _rows so category and min_trust still filter them.
        """
        # A store opened without migrating has no entity_relations (the graph schema is a writer's business):
        # discoveries are simply absent there, and search must not raise.
        if not self.store._graph_ready():
            return set()
        # Seed from the names the query MENTIONS only: "Realm Forge" and "llama.cpp" are one entity each, while a
        # whitespace split never seeds a multi-word name and turns a generic word ("the", "please") into a seed.
        entity_ids: set[int] = set(self.store.mentioned_entity_ids(query or ""))
        if not entity_ids:
            return set()
        # entity_degrees and entity_neighbors bind each id twice. A message naming hundreds of known names is not
        # realistic, but the cap costs nothing and keeps every bound below the parameter limit by construction.
        entity_ids = set(sorted(entity_ids)[:_GRAPH_SEED_CAP])
        degree = self.store.entity_degrees(list(entity_ids))
        specific = [eid for eid in entity_ids if degree.get(eid, 0) <= GRAPH_MAX_ENTITY_DEGREE]
        if not specific:
            return set()
        connected = self.store.entity_neighbors(specific, limit=GRAPH_NEIGHBOUR_CAP,
                                                max_degree=GRAPH_MAX_ENTITY_DEGREE)
        if not connected:
            return set()
        rows = self.store.read("SELECT DISTINCT fact_id FROM fact_entities WHERE entity_id IN ("
                               + ",".join("?" * len(connected)) + ") ORDER BY fact_id", list(connected))
        wanted = [int(r["fact_id"]) for r in rows if int(r["fact_id"]) not in candidates]
        # Neighbour degree is bounded, the facts behind those neighbours are not: twenty neighbours can carry
        # thousands of facts, and one IN list of them fails on stores built before SQLite 3.32 (999 bound
        # parameters). Read in the plugin's usual batches, and stop as soon as the discovery budget is full, so a
        # run stays bounded even when a few hundred links are ineligible.
        found: dict[int, dict] = {}
        for start in range(0, len(wanted), _MAX_COUNTED_IDS):
            if len(found) >= _GRAPH_FACT_CAP:
                break
            for fact in self._rows(wanted[start:start + _MAX_COUNTED_IDS], category, min_trust):
                found[int(fact["fact_id"])] = fact
        expanded: set[int] = set()
        # The cap counts candidates that survive _rows (category, min_trust), not raw links: counting the links first
        # let forty ineligible facts spend the whole budget and starve the discoveries that do qualify.
        for fact_id in wanted:
            if len(expanded) >= _GRAPH_FACT_CAP:
                break
            fact = found.get(fact_id)
            if fact is None:
                continue
            fact["fts_rank"] = 0.0  # a discovery matches no query word: it is reached through the graph
            fact["_why"] = "graph"  # why it was recalled (0.32.0); the provider strips "_" keys from what it returns
            candidates[fact_id] = fact
            expanded.add(fact_id)
        return expanded

    def _corpus_rank(self, query: str, terms, candidates: list[dict], category, min_trust, corpus: _Corpus) -> None:
        """FTS5's BM25 counts every row of its index; the versions index holds corrected versions and every other
        date too, so for as_of its rank would weigh words by versions that are not in the corpus. Here the weights
        come from the corpus itself: the IDF-weighted share of the query's terms a version contains, or (an
        unsegmented script) the share of the query's n-grams, whichever is higher."""
        if not candidates:
            return
        texts = self._texts(category, min_trust, corpus)
        df = {t: sum(1 for _, _, a in texts if t.found_in(a)) for t in terms}
        weight = {t: math.log(1.0 + len(texts) / df[t]) for t in terms if df[t]}
        # A word no version of the date contains still says what the query is about (as in `relevant`): it counts
        # against coverage, weighted like the commonest present word.
        total = sum(weight.values()) + sum(1 for t in terms if not df[t]) * (min(weight.values()) if weight else 0.0)
        grams, zh = query_grams(query), is_chinese(query or "")
        for fact in candidates:
            analysis = analyze(_fact_text(fact))
            share = sum(w * t.match(analysis) for t, w in weight.items()) / total if total else 0.0
            fact["fts_rank"] = max(share, gram_coverage(grams, analysis, zh) if grams else 0.0)

    def _coverage_rank(self, query: str, terms, candidates: list[dict]) -> None:
        """The same weighted share for the current facts, cheaply: document frequencies from the FTS index (one COUNT
        per term, as the recall gate takes them), the share computed on the candidates only, not on every fact."""
        total_facts = max(self.store.count_facts(), 1)
        df = self._doc_freqs(terms)
        weight = {t: math.log(1.0 + total_facts / df[t]) for t in terms if df[t]}
        if not weight:
            return
        total = sum(weight.values()) + sum(1 for t in terms if not df[t]) * min(weight.values())
        grams, zh = query_grams(query), is_chinese(query or "")
        for fact in candidates:
            analysis = analyze(_fact_text(fact))
            share = sum(w * t.match(analysis) for t, w in weight.items()) / total
            fact["fts_rank"] = max(share, gram_coverage(grams, analysis, zh) if grams else 0.0)

    def search_as_of(self, query: str, day: str, category: str | None = None, min_trust: float = 0.3,
                     limit: int = 10) -> dict:
        """What held on *day*: the search runs over the versions that may have held then (candidates, IDF, the
        floor and the limit are all computed over them, so limit=1 is the best version for that date). Versions
        known to hold go to 'results', those whose start or end is not known to the day to 'undetermined'."""
        self.store.require_history()
        held, maybe = [], {}
        # A wide pool: FTS5 picks candidates by its global rank, which knows nothing of the date; the corpus rank
        # (_corpus_rank) then orders them by the versions of that date only.
        for found in self.search(query, category=category, min_trust=min_trust, limit=max(limit * 10, 100),
                                 corpus=self._as_of(day)):
            v = self.store.clip_version(found)  # a merged version (0.19.0) holds until the day of the merge
            if v is None:
                continue
            state, why = version_state(v, day)
            entry = {"fact_id": v["fact_id"], "version": v["seq"], "content": v["content"], "category": v["category"],
                     "valid_from": v["valid_from"] or "unknown",
                     "valid_to": v["valid_to"] if not v["valid_to"] or v["valid_to_exact"] else f"before {v['valid_to']}",
                     "status": v["status"], "score": round(v["score"], 4)}
            if v["status"] == "merged":
                entry["merged_into"] = v["merged_into"]
            if state == "holds" and all(h["fact_id"] != v["fact_id"] for h in held):
                held.append(entry)
            elif state == "undetermined":
                maybe.setdefault(v["fact_id"], {**entry, "reason": why})
        known = {h["fact_id"] for h in held}
        undetermined = [e for fact_id, e in maybe.items() if fact_id not in known]
        return {"as_of": day, "results": held[:limit], "undetermined": undetermined[:limit]}

    @staticmethod
    def _contains_a_term(terms, fact: dict, exact: bool = False) -> bool:
        """A stem prefix ("contra"*) also matches other words: keep a candidate only when it really contains a query
        term (same word, same stem, the same identifier with word boundaries, or, unless *exact*, a word of the same
        root)."""
        if not terms:
            return True
        analysis = analyze(_fact_text(fact))
        return any(t._exact(analysis) if exact else t.found_in(analysis) for t in terms)

    def _texts(self, category: str | None = None, min_trust: float | None = None,
               corpus: _Corpus | None = None) -> list[tuple[int, float, object]]:
        """(row id, trust, Analysis) of every fact (or version) passing the filters. The rows are read on every call
        (the table is the truth; another process may have written); a row is analysed again only when its text
        changed, so the first scan after start analyses every fact and later ones only what changed."""
        corpus = corpus or self._current
        where = [c for c, on in (("f.trust_score >= ?", min_trust is not None), ("f.category = ?", category)) if on]
        params = [p for p, on in ((min_trust, min_trust is not None), (category, category)) if on]
        rows = self.store.read(f"SELECT f.{corpus.key} AS rid, f.content, f.tags, f.trust_score FROM {corpus.source} f"
                               + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY rid",
                               [*corpus.params, *params])
        cache, out = corpus.cache, []
        for row in rows:
            text = f'{row["content"]} {row["tags"] or ""}'
            hit = cache.get(row["rid"])
            if hit is None or hit[0] != text:
                hit = cache[row["rid"]] = (text, analyze(text))
            out.append((row["rid"], row["trust_score"], hit[1]))
        if corpus is self._current and not where and len(cache) > len(out) + 1024:  # deleted facts: only an
            kept = {fact_id: cache[fact_id] for fact_id, _, _ in out}  # unfiltered read of the facts sees every one
            cache.clear()
            cache.update(kept)
        elif corpus is not self._current and len(cache) > 20_000:
            cache.clear()
        return out

    def _scan_terms(self, terms, corpus: _Corpus | None = None, query: str = "") -> list:
        """The terms matched word by word: Arabic and Indic always; Latin ones (Indonesian, German, Dutch, Turkish,
        Polish, or a query of undetermined language) only when the store holds facts in one of those languages or a
        fact with a Hausa hooked letter, so an English store never pays for a scan."""
        corpus = corpus or self._current
        fts = corpus.fts
        scan = [t for t in terms if t.scan]
        if any(t.fts_ok for t in scan) and not _scan_language(query):
            try:
                needed = bool(self.store.read(f"SELECT 1 FROM {fts} WHERE {fts} MATCH ? LIMIT 1", (_SCAN_PROBE,))) \
                    or bool(self.store.read(f"SELECT 1 FROM {corpus.source} WHERE content GLOB ? OR tags GLOB ? LIMIT 1",
                                            (*corpus.params, _HOOKED_GLOB, _HOOKED_GLOB)))
            except Exception:  # noqa: BLE001 - a damaged index: the scan does not need it
                needed = True
            if not needed:
                scan = [t for t in scan if not t.fts_ok]
        return scan

    def _rows(self, ids: list[int], category: str | None = None, min_trust: float | None = None,
              corpus: _Corpus | None = None) -> list[dict]:
        """Full rows of *ids*, the filters applied again: the fact may have changed since its text was read."""
        if not ids:
            return []
        corpus = corpus or self._current
        sql = (f"SELECT * FROM {corpus.source} f WHERE f.{corpus.key} IN ({','.join('?' * len(ids))})"
               + (" AND f.trust_score >= ?" if min_trust is not None else "") + (" AND f.category = ?" if category else ""))
        params = [*corpus.params, *ids, *([min_trust] if min_trust is not None else []), *([category] if category else [])]
        return [_fact_row(r) for r in self.store.read(sql, params)]

    def _scan_candidates(self, terms, category: str | None, min_trust: float, limit: int,
                         corpus: _Corpus | None = None, exact: bool = False, query: str = "") -> list[dict]:
        """Facts containing the query's scan terms (Arabic, Indic, Indonesian: words whose other forms the FTS5
        index cannot find), matched word by word against the text of every fact and ranked by the IDF-weighted share
        of those terms they contain ('fts_rank'). A scan, like the n-gram path: milliseconds at the size this store
        is meant for."""
        corpus = corpus or self._current
        scan = self._scan_terms(terms, corpus, query)
        if not scan:
            return []
        texts = self._texts(category, min_trust, corpus)
        strength = (lambda t, a: float(t._exact(a))) if exact else (lambda t, a: t.match(a))
        found = [(rid, trust, {t: s for t in scan if (s := strength(t, a))}) for rid, trust, a in texts]
        df = {t: sum(t in hit for _, _, hit in found) for t in scan}
        weight = {t: math.log(1.0 + len(texts) / df[t]) for t in scan if df[t]}
        total = sum(weight.values()) or 1.0
        # ties: the more trusted fact, then the newer one
        ranked = sorted(((sum(weight[t] * s for t, s in hit.items()) / total, trust, rid) for rid, trust, hit in found
                         if hit), reverse=True)[:limit]
        rank = {rid: score for score, _, rid in ranked}
        rows = [f for f in self._rows([rid for _, _, rid in ranked], category, min_trust, corpus)
                if self._contains_a_term(scan, f, exact=exact)]
        for fact in rows:
            fact["fts_rank"] = rank[fact[corpus.key]]
        return rows

    def _glued(self, terms, category: str | None = None, min_trust: float | None = None,
               corpus: _Corpus | None = None) -> list[tuple[int, float, object, list]]:
        """Facts holding a word of the query written into unsegmented script with no space between ("用户用keyring保存
        密钥", hermes-agent#83593): FTS5 indexes the letters and the characters around them as one token, so its index
        never finds the word. Only words of ASCII letters, digits and the joiners of identifiers ("web_server",
        "pve-01"); each found whole (Term._bounded: not "key" in "keyring") and touching a character of that script,
        where the index cannot see it. (row id, trust, Analysis, the terms found so) of each."""
        glued = [t for t in terms if t.fts_ok and t.word.isascii() and any(c.isalnum() for c in t.word)]
        if not glued:
            return []
        out = []
        for rid, trust, cat, analysis in self._glued_rows(corpus or self._current):
            if (min_trust is not None and trust < min_trust) or (category and cat != category):
                continue
            folded = analysis.text
            found = [t for t in glued if t.word in folded and any(
                _glued_at(folded, m.start(), m.end()) for m in t._bounded.finditer(folded))]
            if found:
                out.append((rid, trust, analysis, found))
        return out

    def _glued_rows(self, corpus: _Corpus) -> list[tuple[int, float, str, object]]:
        """(row id, trust, category, Analysis) of the facts where a letter or digit touches unsegmented script: few or
        none in most stores. Reading every fact's text takes milliseconds per thousand facts, too slow for every
        message, so for the current facts the list is kept until a fact's text may have changed (facts_version)."""
        version = self.store.facts_version() if corpus is self._current else None
        if version is not None and self._glued_cache is not None and self._glued_cache[0] == version:
            return self._glued_cache[1]
        rows = self.store.read(f"SELECT f.{corpus.key} AS rid, f.content, f.tags, f.trust_score, f.category "
                               f"FROM {corpus.source} f ORDER BY rid", corpus.params)
        out = []
        for row in rows:
            text = f'{row["content"]} {row["tags"] or ""}'
            if UNSEGMENTED.search(text):
                analysis = analyze(text)
                if _GLUED.search(analysis.text):
                    out.append((row["rid"], row["trust_score"], row["category"], analysis))
        if version is not None:
            self._glued_cache = (version, out)
        return out

    def _doc_freqs(self, terms) -> dict:
        """term -> the facts that may hold it: the FTS count (_doc_freq) and the facts holding it glued to
        unsegmented script (_glued) that the index does not find too, each fact once (Codex review: a word at the start
        of a glued run, "keyring保存", is an FTS prefix match; a fact may hold the word apart as well)."""
        glued: dict = {}
        for rid, _, _, found in self._glued(terms):
            for t in found:
                glued.setdefault(t, []).append(rid)
        out = {}
        for t in terms:
            out[t] = self._doc_freq(t)
            ids = glued.get(t)
            if ids:
                try:
                    seen = {row[0] for row in self.store.read(
                        f"SELECT rowid FROM facts_fts WHERE facts_fts MATCH ? AND rowid IN ({','.join('?' * len(ids))})",
                        (self._df_expression(t), *ids))}
                except Exception:  # noqa: BLE001 - a damaged index: _doc_freq counted nothing either
                    seen = set()
                out[t] += len(set(ids) - seen)
        return out

    def _glued_candidates(self, terms, category: str | None, min_trust: float, limit: int,
                          corpus: _Corpus | None = None) -> list[dict]:
        """The facts of _glued, ranked by the share of the query's terms they hold ('fts_rank'), as the n-gram path
        ranks by the share of its grams."""
        corpus = corpus or self._current
        hits = self._glued(terms, category, min_trust, corpus)
        if not hits:
            return []
        ranked = sorted(((sum(t.match(a) for t in terms) / len(terms), trust, rid) for rid, trust, a, _ in hits),
                        reverse=True)[:limit]
        rank = {rid: score for score, _, rid in ranked}
        rows = self._rows(list(rank), category, min_trust, corpus)
        for fact in rows:
            fact["fts_rank"] = rank[fact[corpus.key]]
        return sorted(rows, key=lambda f: f["fts_rank"], reverse=True)

    def _ngram_candidates(self, query: str, category: str | None, min_trust: float, limit: int,
                          corpus: _Corpus | None = None) -> list[dict]:
        """Facts sharing character n-grams with the query's unsegmented runs, ranked by the share of n-grams they
        contain ('fts_rank'). A substring scan: no extra index, so nothing to migrate or keep in sync; at the size
        this store is meant for (hundreds to thousands of facts) it takes milliseconds."""
        corpus = corpus or self._current
        grams = query_grams(query)
        if not grams:
            return []
        # Matched against each fact's folded text (content and tags: the agent's keywords are searched like the text),
        # so Traditional and Simplified characters meet; the analysis is cached per fact, as for the word scan. A
        # Chinese query's pairs are matched as they stand in Chinese facts (gram_coverage, inlined: it runs per fact).
        zh, total = is_chinese(query or ""), sum(weight for _, weight in grams)
        plain = [(g.replace(_text.SEAM, "") if _text.SEAM in g else g, w) for g, w in grams]
        texts = self._texts(category, min_trust, corpus)
        held = ((sum(w for g, w in grams if g in a.seamed) if zh and a.seamed else
                 sum(w for g, w in plain if gram_held(g, a)), trust, rid) for rid, trust, a in texts)
        ranked = sorted(((share / total, trust, rid) for share, trust, rid in held), reverse=True)
        rank = {rid: score for score, _, rid in ranked[:limit] if score > 0}
        rows = self._rows(list(rank), category, min_trust, corpus)
        for fact in rows:
            fact["fts_rank"] = rank[fact[corpus.key]]
        return sorted(rows, key=lambda f: f["fts_rank"], reverse=True)

    def _rerank(self, query: str, candidates: list[dict], limit: int, meaning: Meaning | None = None,
                expanded: set[int] | None = None) -> list[dict]:
        query_tokens = content_stems(query)
        # Query vector is loop-invariant; encode lazily on the first candidate that carries an HRR vector
        # so stores whose hrr_vector was never backfilled don't pay for it.
        query_vec = None  # bind(encode_text(query), ROLE_CONTENT): the shape a fact's content is stored in
        decays = self.decays(candidates) if self.half_life > 0 else None
        for i, fact in enumerate(candidates):
            jaccard = self._jaccard_similarity(query_tokens, content_stems(_fact_text(fact)))
            hrr_sim = 0.5  # neutral
            fact_vec = self._phases(fact["hrr_vector"]) if self.hrr_weight > 0 and fact.get("hrr_vector") else None
            if fact_vec is not None:
                if query_vec is None:
                    query_vec = hrr.bind(hrr.encode_text(query, self.hrr_dim), self._atom(_ROLE_CONTENT))
                hrr_sim = _shift(hrr.similarity(query_vec, fact_vec))
            relevance = self.fts_weight * fact.get("fts_rank", 0.0) + self.jaccard_weight * jaccard + self.hrr_weight * hrr_sim
            if meaning is not None:  # the words keep (1 - weight) of the say; off, the score is 0.13.0's to the bit
                fits = meaning.fits(fact["fact_id"], fact["content"], fact.get("tags"))
                cos = meaning.cos(fact["fact_id"]) if fits else meaning.neutral
                relevance = (1.0 - meaning.weight) * relevance + meaning.weight * cos
            fact["score"] = relevance * fact["trust_score"]
            if decays is not None:
                fact["score"] *= decays[i]
        ranked = sorted(candidates, key=lambda x: x["score"], reverse=True)
        if expanded:
            # A graph discovery is not a better text match, and it never takes a text hit's place. It fills the tail
            # of the list where the text side left room; when the text hits already fill `limit`, the graph is inert
            # for that query. Measured on a keyword-rich live store: discoveries ~0.05 against text hits of
            # 0.17-0.42, so any interleaving rule (slot 4, or a ratio against the top hit) either displaced real
            # hits or never fired at all.
            text_hits = [f for f in ranked if f["fact_id"] not in expanded]
            room = limit - len(text_hits)
            if room > 0:
                floor = _GRAPH_MIN_REL_RATIO * (text_hits[-1]["score"] if text_hits else 0.0)
                discoveries = [f for f in ranked if f["fact_id"] in expanded and f["score"] >= floor]
                ranked = text_hits + discoveries[:room]
            else:
                ranked = text_hits
        results = ranked[:limit]
        for fact in results:
            fact.pop("hrr_vector", None)  # callers expect JSON-serializable dicts
        return results

    # -- search by meaning (embeddings.py; optional, online) -----------------------------------------------------

    def vector_index(self, tag: str, table: str = VECTORS) -> VectorIndex:
        """This store's vectors of model *tag* in *table* (an index per table, kept between queries)."""
        index = self._vectors.get((table, tag))
        if index is None:
            # another model in this table (the config changed): its old index goes
            self._vectors = {key: kept for key, kept in self._vectors.items() if key[0] != table}
            index = self._vectors[(table, tag)] = VectorIndex(self.store, tag, table)
        return index

    def meaning(self, vector, tag: str, weight: float, floor_admits: bool = False, min_score=FIRST_MODEL_FLOOR,
                table: str = VECTORS) -> Meaning | None:
        """Closeness of every current fact with a vector of *tag* in *table* to a message whose vector is *vector* — a
        vector of that same model; None when no fact has one of that size yet."""
        ids, matrix, hashes = self.vector_index(tag, table).matrix_with_hashes(int(vector.shape[0]))
        return Meaning(ids, matrix @ vector, weight, hashes, floor_admits, min_score) if ids else None

    def meanings(self, vectors: list, tag: str, weight: float, floor_admits: bool = False, min_score=FIRST_MODEL_FLOOR,
                 table: str = VECTORS) -> list[Meaning] | None:
        """meaning() for each of several *vectors* of one model, over one reading of the store."""
        ids, matrix, hashes = self.vector_index(tag, table).matrix_with_hashes(int(vectors[0].shape[0]))
        return [Meaning(ids, matrix @ v, weight, hashes, floor_admits, min_score) for v in vectors] if ids else None

    @staticmethod
    def matched_words(query: str, content: str) -> list[str]:
        """The informative words of *query* that *content* holds, in any word form (0.32.0, why a fact was recalled):
        the query's own words, lower-cased, sorted; a run of an unsegmented script counts as one word."""
        theirs = content_keys(content)
        found = set()
        for w in analyze(query).words:
            if UNSEGMENTED.search(w.text):
                keys = [frozenset({g}) for g, weight in run_grams(w.text) if weight]
            elif w.identifier or (not w.stop and len(w.text) > 1):
                keys = [w.keys - w.forms if w.forms else w.keys]
            else:
                continue
            if any(not k.isdisjoint(t) for k in keys for t in theirs):
                found.add(w.text)
        return sorted(found)

    def names_fit(self, query: str, fact: dict) -> bool:
        """Does a fact offered on meaning alone mention whoever the message names: every capitalized word inside a
        sentence, in any word form (or among the fact's keywords), and every known entity the message mentions? In
        meaning "When is Peter's birthday?" is as close to "Lena's birthday is on June 3" as a paraphrase is to its
        fact (calibration 2026-10-14); only the name tells them apart."""
        analysis, capitals = analyze(_fact_text(fact)), None
        for name in _inner_names(query):
            terms = query_terms(name)
            # the name's own forms (the word, a shared stem), never a word of the same root: «Светает» is no «Света»,
            # «болтает» no «Болт» (0.35.3)
            if not terms or any(t._exact(analysis) for t in terms):
                continue
            # «Ася» and «Асю» share only «ас», a stem under _MIN_STEM that plain text keeps out of a word's keys, so the
            # fact read as being about someone else (2026-10-30); «Лев» and «Льва» share no stem at all. A name also
            # meets a word of the fact written with a capital that may be a case form of the same first form
            # (text.name_lemmas), and never a lower-case word: «Мая» is no «в мае». A shared short stem alone was
            # not enough: it joined «Аня» and «Анна», «Ян» and «Яной» (0.25.1).
            if capitals is None:
                capitals = frozenset().union(*(name_lemmas(w.text) for w in analyze(
                    _capitalized(fact.get("content", ""), inner=False)).words if not w.stop and not w.identifier))
            if frozenset().union(*(name_lemmas(t.word) for t in terms if not t.identifier)).isdisjoint(capitals):
                return False
        known = self.store.mentioned_entity_ids(query)
        if known:
            linked = {r[0] for r in self.store.read("SELECT entity_id FROM fact_entities WHERE fact_id = ?",
                                                    (fact["fact_id"],))}
            if not known <= linked:
                return False
        return True

    def by_meaning(self, meaning: Meaning, *, exclude=(), category: str | None = None, min_trust: float = 0.3,
                   limit: int = 1, margin: float, min_score: float | None = None) -> list[dict]:
        """The current facts closest in meaning that stand out from the rest of the store for this message
        (Meaning.standout), closest first, filters applied: 'similarity' is the cosine, 'score' similarity x trust."""
        # The filters first, so facts of another category or below the trust floor never use up the places.
        eligible = {r[0] for r in self.store.read(
            "SELECT fact_id FROM facts WHERE trust_score >= ?" + (" AND category = ?" if category else ""),
            [min_trust] + ([category] if category else []))}
        picked = []
        for fact_id, _ in meaning.ranked():  # standout falls with similarity: the first miss ends the list
            if not meaning.standout(fact_id, margin, min_score):
                break
            if fact_id not in exclude and fact_id in eligible:
                picked.append(fact_id)
                if len(picked) >= limit * 3 + 10:  # room for a row changed meanwhile
                    break
        rows = {f["fact_id"]: f for f in self._rows(picked, category, min_trust)}
        out = []
        for fact_id in picked:
            fact = rows.get(fact_id)
            # changed meanwhile: not its score
            if fact is not None and meaning.fits(fact_id, fact["content"], fact.get("tags")):
                fact.pop("hrr_vector", None)
                fact["similarity"] = round(meaning.sims[fact_id], 4)
                fact["score"] = meaning.sims[fact_id] * fact["trust_score"]
                out.append(fact)
                if len(out) >= limit:
                    break
        return out

    def by_sentences(self, sentences: list[str], meanings: list[Meaning], *, min_trust: float,
                     min_score: float | None = None) -> list[dict]:
        """A long message, sentence by sentence (*meanings*: one for each): of each sentence's SENTENCE_FACTS closest
        facts, the SENTENCE_PAIRS closest pairs of the whole message, and of those the facts that stand out for their
        sentence (z_bar with SENTENCE_MARGIN; with embedding_floor_admits the owner's floor alone, as in Meaning.standout) and
        name whoever it names; closest first, each fact once."""
        eligible = {r[0] for r in self.store.read("SELECT fact_id FROM facts WHERE trust_score >= ?", (min_trust,))}
        pairs = []
        for n, meaning in enumerate(meanings):
            closest = [(fact_id, sim) for fact_id, sim in meaning.ranked() if fact_id in eligible][:SENTENCE_FACTS]
            pairs += [(-sim, n, fact_id) for fact_id, sim in closest]
        floor_alone = min_score is not None and meanings[0].floor_admits
        bar = z_bar(len(meanings[0].sims), SENTENCE_MARGIN)
        pairs = [(n, fact_id) for sim, n, fact_id in sorted(pairs)[:SENTENCE_PAIRS]
                 if (floor_alone or meanings[n].z(fact_id) >= bar) and (min_score is None or -sim >= min_score)]
        rows = {f["fact_id"]: f for f in self._rows(list({fact_id for _, fact_id in pairs}), None, min_trust)}
        out: dict[int, dict] = {}
        for n, fact_id in pairs:
            fact = rows.get(fact_id)
            if fact_id in out or fact is None or not meanings[n].fits(fact_id, fact["content"], fact.get("tags")) \
                    or not self.names_fit(sentences[n], fact):
                continue
            fact.pop("hrr_vector", None)
            fact["similarity"] = round(meanings[n].sims[fact_id], 4)
            fact["score"] = meanings[n].sims[fact_id] * fact["trust_score"]
            out[fact_id] = fact
        return list(out.values())

    def beyond_words(self, meaning: Meaning, query: str, words: list[dict], *, exclude=(), category: str | None = None,
                     min_trust: float = 0.3, k: int, beat: float, z_min: float, min_score: float | None = None) -> list[dict]:
        """fact_store search: of the *k* facts closest in meaning, those closer than the best fact the words found (by
        *beat*), standing out a little (z >= *z_min*) and naming whoever the query names. The words' results can fill
        the limit while the fact asked for is the store's closest in meaning — then by_meaning is never asked (issue
        #3: semantic rank 1 of 78, twice). Not before a turn: there a fact arrives unasked and by_meaning's bar stays."""
        if not words:
            return []
        have = {f["fact_id"] for f in words} | set(exclude)
        bar = max(meaning.cos(f["fact_id"]) if meaning.fits(f["fact_id"], f["content"], f.get("tags")) else meaning.neutral
                  for f in words) + beat
        top = [fact_id for fact_id, s in meaning.ranked()[:k]
               if fact_id not in have and s > bar and meaning.z(fact_id) >= z_min and (min_score is None or s >= min_score)]
        rows = {f["fact_id"]: f for f in self._rows(top, category, min_trust)} if top else {}
        out = []
        for fact_id in top:
            fact = rows.get(fact_id)
            if (fact is None or not meaning.fits(fact_id, fact["content"], fact.get("tags"))
                    or not self.names_fit(query, fact)):
                continue
            fact.pop("hrr_vector", None)
            fact["similarity"] = round(meaning.sims[fact_id], 4)
            fact["score"] = meaning.sims[fact_id] * fact["trust_score"]
            out.append(fact)
        return out

    def _linked_facts(self, entity_groups: list[list[int]], category: str | None, min_trust: float, limit: int) -> list[dict]:
        """Facts linked to at least one entity of EVERY group (each group = the ids one name resolves to)."""
        joins = " INTERSECT ".join(
            f"SELECT fact_id FROM fact_entities WHERE entity_id IN ({','.join('?' * len(g))})" for g in entity_groups)
        params = [i for g in entity_groups for i in g] + [min_trust] + ([category] if category else []) + [limit]
        sql = (f"SELECT {_F_COLUMNS} FROM facts f WHERE f.fact_id IN ({joins}) AND f.trust_score >= ? "
               + ("AND f.category = ? " if category else "") + "ORDER BY f.trust_score DESC, f.updated_at DESC, f.fact_id DESC LIMIT ?")
        results = [dict(r) for r in self.store.read(sql, params)]
        for fact in results:
            fact["score"] = fact["trust_score"]
        return results

    def entity_facts(self, entity_id: int, *, min_trust: float, limit: int) -> list[dict]:
        """The facts linked to one entity, most trusted first (recall of the names a message mentions)."""
        return self._linked_facts([[entity_id]], None, min_trust, limit)

    def held_ids(self) -> set[int]:
        """The facts this retriever holds anything of: an analysed text, a hash or a vector (drop_cached drops them)."""
        held = set(self._current.cache)
        for index in self._vectors.values():
            held |= index.held_ids()
        return held

    def drop_cached(self, fact_id: int) -> None:
        """Forget what this retriever holds of a fact: its analysed text, every version's, and its vector (forget)."""
        self._current.cache.pop(fact_id, None)
        self._version_cache.clear()
        for index in self._vectors.values():
            index.drop(fact_id)

    def probe(self, entity: str, category: str | None = None, limit: int = 10, min_trust: float = 0.3) -> list[dict]:
        """Every fact linked to the entity (exact, by the entity index; name or alias, any letter case), most trusted
        first. A name never linked as an entity (e.g. a one-word name) falls back to keyword search."""
        ids = self.store.entity_ids(entity)
        if not ids:
            return self.search(entity, category=category, min_trust=min_trust, limit=limit)
        return self._linked_facts([ids], category, min_trust, limit)

    def reason(self, entities: list[str], category: str | None = None, limit: int = 10, min_trust: float = 0.3) -> list[dict]:
        """Facts linked to ALL the given entities. When some name is not a known entity, keyword search that still
        requires every name (FTS5 AND of the names as phrases), never facts about just one of them."""
        names = [e for e in (entities or []) if isinstance(e, str) and e.strip()]
        if not names:
            return []
        groups = [self.store.entity_ids(name) for name in names]
        if all(groups):
            return self._linked_facts(groups, category, min_trust, limit)
        unknown = [name for name, ids in zip(names, groups) if not ids]
        known = [ids for ids in groups if ids]
        spaced = [n for n in unknown if not UNSEGMENTED.search(n)]
        glued = [n.strip().lower() for n in unknown if UNSEGMENTED.search(n)]
        required = []
        # every word of the name, in any word form ("allergy" finds "allergic"), not a word of the same root (0.35.3)
        for name in spaced:
            terms = query_terms(name)
            if not terms:
                return []
            required += terms
        if required:  # every constraint first, then the 500 most trusted (newest on ties)
            allowed = {f["fact_id"] for f in self._linked_facts(known, category, min_trust, 10_000)} if known else None
            hits = sorted(((trust, fact_id) for fact_id, trust, a in self._texts(category, min_trust)
                           if (allowed is None or fact_id in allowed) and all(t._exact(a) for t in required)),
                          reverse=True)[:500]
            lexical = self._rows([fact_id for _, fact_id in hits], category, min_trust)
        elif known:
            lexical = self._linked_facts(known, category, min_trust, 500)
        else:
            lexical = self._ngram_candidates(" ".join(glued), category, min_trust, 500)
        # each name in the fact's text as search reads it (content and tags, folded: Traditional and Simplified
        # characters as one); as typed, reason dropped the «医生» fact search finds for «醫生» (review 2026-11-17, H17)
        folded = [_text.fold(g) for g in glued]
        lexical = [f for f in lexical if all(g in analyze(f'{f.get("content") or ""} {f.get("tags") or ""}').text
                                             for g in folded)]
        if known:  # known names by identity (aliases included), unknown names by their words
            allowed = {f["fact_id"] for f in self._linked_facts(known, category, min_trust, 10_000)}
            lexical = [f for f in lexical if f["fact_id"] in allowed]
        return self._rerank(" ".join(names), lexical, limit)

    def related(self, entity: str, category: str | None = None, limit: int = 10, min_trust: float = 0.3) -> list[dict]:
        """Facts structurally connected to an entity (the entity's atom unbinds to a role), above a noise floor.
        Keyword search without numpy, vectors, or any fact over the floor."""
        if not hrr.has_numpy():
            return self.search(entity, category=category, min_trust=min_trust, limit=limit)
        entity_vec = self._atom(entity.strip().lower())  # bare atom, not role-bound: ANY structural match
        roles = (self._atom(_ROLE_ENTITY), self._atom(_ROLE_CONTENT))  # loop-invariant: encode once
        floor = _related_floor(self.hrr_dim)
        scored = []
        for row in self._vector_rows(category, min_trust):
            fact = dict(row)
            fact_vec = self._phases(fact.pop("hrr_vector"))
            if fact_vec is None:
                continue
            sim = max(hrr.similarity(hrr.unbind(fact_vec, entity_vec), role) for role in roles)
            if sim >= floor:
                fact["score"] = _shift(sim) * fact["trust_score"]
                scored.append(fact)
        if not scored:
            return self.search(entity, category=category, min_trust=min_trust, limit=limit)
        return sorted(scored, key=lambda x: x["score"], reverse=True)[:limit]

    def contradict(self, category: str | None = None, threshold: float = 0.3, limit: int = 10,
                   min_trust: float = 0.0) -> list[dict]:
        """Candidate conflicts: pairs about the same subject (shared linked entities) making a similar but not
        identical claim ("Alice lives in Paris" / "Alice lives in London", a changed number, a flipped preference).
        Score = entity overlap x word overlap of the two claims with the entity names left out. Identical claims,
        a claim that only adds detail to the other ("likes apples" / "likes apples and bananas") and different
        topics about the same subject do not qualify. ``content_similarity`` is that word overlap. Word sets, so
        word order is ignored. Works without numpy."""
        sql = ("SELECT fact_id, content, category, tags, trust_score, created_at, updated_at FROM facts "
               "WHERE trust_score >= ?" + (" AND category = ?" if category else "")
               + " ORDER BY COALESCE(updated_at, created_at) DESC LIMIT 500")  # bound: the most recently changed facts
        rows = self.store.read(sql, [min_trust] + ([category] if category else []))
        if len(rows) < 2:
            return []
        ids = [r["fact_id"] for r in rows]
        names_by_fact: dict[int, set[str]] = {}
        for r in self.store.read("SELECT fe.fact_id, e.name FROM fact_entities fe JOIN entities e ON e.entity_id = fe.entity_id "
                                 f"WHERE fe.fact_id IN ({','.join('?' * len(ids))})", ids):
            names_by_fact.setdefault(r["fact_id"], set()).add(r["name"].lower())
        facts = []  # (public dict, lower-cased entity names, claim)
        for row in rows:
            names = names_by_fact.get(row["fact_id"])
            if names:
                entity_words = {w for name in names for w in words(name)}
                facts.append((dict(row), names, self._claim(row["content"], entity_words)))
        # Only pairs that share an entity can qualify: group by entity instead of comparing every pair.
        by_entity: dict[str, list[int]] = {}
        for index, (_, names, _) in enumerate(facts):
            for name in names:
                by_entity.setdefault(name, []).append(index)
        pairs = sorted({(a, b) for group in by_entity.values() for i, a in enumerate(group) for b in group[i + 1:]})
        contradictions = []
        for i, j in pairs:
            (f1, ents1, claim1), (f2, ents2, claim2) = facts[i], facts[j]
            entity_overlap = len(ents1 & ents2) / len(ents1 | ents2)
            if entity_overlap < 0.3:
                continue  # different subjects
            claim_sim = self._conflicting(claim1, claim2)
            contradiction_score = entity_overlap * claim_sim
            if contradiction_score >= threshold:
                contradictions.append({
                    "fact_a": f1, "fact_b": f2,
                    "entity_overlap": round(entity_overlap, 3),
                    "content_similarity": round(claim_sim, 3),
                    "contradiction_score": round(contradiction_score, 3),
                    "shared_entities": sorted(ents1 & ents2),
                })
        return sorted(contradictions, key=lambda x: x["contradiction_score"], reverse=True)[:limit]

    def _vector_rows(self, category: str | None, min_trust: float = 0.0) -> list:
        """All facts that carry an HRR vector and pass the trust filter, optionally within a category."""
        where = "WHERE hrr_vector IS NOT NULL AND trust_score >= ?" + (" AND category = ?" if category else "")
        return self.store.read(f"SELECT {_FACT_COLUMNS}, hrr_vector FROM facts {where}",
                               [min_trust] + ([category] if category else []))

    def _fts_candidates(self, query: str, category: str | None, min_trust: float, limit: int,
                        corpus: _Corpus | None = None) -> list[dict]:
        """FTS5 candidates for a natural-language query; [] when nothing in it is searchable."""
        expression = self._sanitize_fts_query(query)
        return self._fts_query(expression, category, min_trust, limit, corpus) if expression else []

    def _fts_query(self, expression: str, category: str | None, min_trust: float, limit: int,
                   corpus: _Corpus | None = None) -> list[dict]:
        """Raw FTS5 MATCH candidates with rank normalized to [0, 1] as 'fts_rank'."""
        corpus = corpus or self._current
        fts = corpus.fts
        category_clause = "AND f.category = ? " if category else ""
        params = [*corpus.params, expression] + ([category] if category else []) + [min_trust, limit]
        sql = (f"SELECT f.*, {fts}.rank as fts_rank_raw FROM {fts} JOIN {corpus.source} f ON f.{corpus.key} = {fts}.rowid "
               f"WHERE {fts} MATCH ? {category_clause}AND f.trust_score >= ? ORDER BY {fts}.rank LIMIT ?")
        try:
            results = [_fact_row(row) for row in self.store.read(sql, params)]
        except Exception as exc:  # noqa: BLE001 - a damaged index (expressions are built to be valid)
            # Logged, not raised: recall must not take the turn down; a silent [] hides a broken index.
            logger.warning("holographic: FTS5 search failed (%s)", error_kind(exc))
            return []
        # FTS5 rank is negative (lower = better); normalize |rank| / max to [0, 1] (1e-6 floor avoids div by zero)
        max_rank = max([abs(f["fts_rank_raw"]) for f in results] + [1e-6])
        for fact in results:
            fact["fts_rank"] = abs(fact.pop("fts_rank_raw")) / max_rank
        return results

    @staticmethod
    def _sanitize_fts_query(query: str) -> str:
        """Natural-language query -> FTS5-safe OR expression. FTS5 AND-joins a multi-word MATCH by default, which
        tanks recall on prose: informative terms only (English and Russian stopwords dropped), each as its exact
        word OR its stem as a prefix ("маши" -> ("маши" OR "маш"*)), FTS5 operator characters inside a token
        turned into a phrase ("pve-01" -> "pve 01"). Nothing left -> "" (no search, never a raw MATCH)."""
        return " OR ".join(term.fts(_FTS_OPERATORS) for term in query_terms(query or "") if term.fts_ok)

    # -- prefetch relevance --------------------------------------------------------------------------------------

    def _doc_freq(self, term) -> int:
        """Facts that may hold the term: its own forms, and the words of its root when it has any (the population the
        coverage counts it in: "ночные" is weighed by every fact with a night word, not only by the one that says
        "ночные")."""
        try:
            return int(self.store.read("SELECT COUNT(*) FROM facts_fts WHERE facts_fts MATCH ?",
                                       (self._df_expression(term),))[0][0])
        except Exception as exc:  # noqa: BLE001 - a damaged index: the term weighs nothing, and that is said (as _fts_query does)
            _warn_once("FTS5 count failed; recall weighs that word as absent", exc)
            return 0

    @staticmethod
    def _df_expression(term) -> str:
        """The FTS5 expression _doc_freq counts a term by: its own forms, and the words of its root when it has any."""
        extra = term.fts_extra()
        return term.fts(_FTS_OPERATORS) if not extra else f"({term.fts(_FTS_OPERATORS)} OR {extra})"

    def _named_terms(self, terms) -> dict:
        """term -> the keys it shares with a name the store knows (an entity's name or alias) and not with its own
        forms. «Яне», «Яны» and «Яна» share the stem «ян», which plain Russian text keeps out of a word's keys
        (_MIN_STEM: "ян"* would find «январь» in the index) but name_keys reads in a name, so a fact that says «у Яны»
        did not meet a question about «Яне» though «Маши» meets «Маша» (0.18.3). Only by the keys of names the store
        holds: «ель» and «ела» share «ел» too, and stay apart. A Latin name matches as written and gives no key."""
        known = self.store.known_name_forms()
        out = {}
        if known:
            for t in terms:
                if not t.identifier and len(t.tokens) == 1 and (probe := (name_forms(t.word) - t.keys) & known):
                    out[t] = probe
        return out

    def relevant(self, query: str, candidates: list[dict], min_coverage: float = 0.3,
                 rescued: set | None = None, keyword_only: set | None = None) -> list[dict]:
        """Keep the candidates that answer the query, not merely share a word with it.

        Coverage = IDF-weighted share of the query's informative terms the fact contains (exact word or same stem).
        Terms no fact contains are left out of the total (they cannot be matched by anything), and a matched
        identifier (pve-01, v0.21.6) is decisive on its own. A query with no informative term ("ok, thanks",
        "да, это так") recalls nothing, and a fact sharing one word of a longer message, a word other facts hold too
        and no name inside the sentence ("What day is today?"), is left out. Order is preserved, except that facts let
        in by clause coverage come after the others, and facts the message meets only in their keywords last. A
        minimum applies to keyword-only matches (see the loop). *rescued*, when given, receives the ids of the facts let
        in only by prefetch_clause_coverage (_clause_rescue), *keyword_only* those met only in their keywords: the
        final selection gives both only the places the others leave free (_unified_stream)."""
        if is_greeting(query):  # "good morning", "доброе утро", "早上好": a courtesy, not a question about mornings
            return []
        grams, zh = query_grams(query or ""), is_chinese(query or "")
        gram_kept = []
        if grams and candidates and not zh:
            # Japanese, Korean, Thai (0.33.1): a gram most facts hold (して, ます; 있습, 니다) says as little as a
            # common word, so grams weigh by how rare they are in the store, as words do. A gram no fact holds (a
            # question word, 어디서, どこ) weighs as the rarest gram of the message that some fact holds: weighed as the
            # rarest of the whole store, it outweighed a topic every fact shares, and «레온은 어디에 살아요?» (where
            # does Leon live) recalled none of the facts about Leon. Japanese grammar is written in hiragana (して,
            # ました): a gram of hiragana alone weighs half. Chinese, read in words, keeps its weights. FLORES-200
            # devtest (tools/african_probe.py, gate): false recall Japanese 98 % -> 46 %, Korean 90 % -> 38 %, Thai
            # 75 % -> 48 %, the right fact as before.
            texts = self._texts()
            n = max(len(texts), 1)
            df = {g: sum(1 for _, _, a in texts if gram_held(g, a)) for g, _ in grams}
            idf = {g: math.log(1.0 + n / d) for g, d in df.items() if d}
            unheld = max(idf.values(), default=1.0)
            grams = [(g, w * idf.get(g, unheld) * (0.5 if all("\u3041" <= c <= "\u309f" for c in g) else 1.0))
                     for g, w in grams]
        if grams and candidates:
            # Unsegmented script: weighted coverage of the query's n-grams, or (stricter, since one character says
            # less than a word) IDF-weighted coverage of its meaningful characters: in Chinese a one-character
            # word (猫, cat) or a reordered phrase (名字 / 名叫) shares characters, not bigrams.
            char_weights = self._char_weights(content_chars(query))
            pairs = [(g, w) for g, w in grams if len(g.replace(_text.SEAM, "")) > 1]  # not the one-character words
            char_total = sum(char_weights.values())
            for f in candidates:
                analysis = analyze(_fact_text(f))  # lower-cased and folded
                chars = zh_char_text(grams, analysis) if zh else analysis.text  # not the halves of a split pair
                char_cov = sum(w for c, w in char_weights.items() if c in chars) / char_total if char_total else 0.0
                # a Chinese one-character word (猫) never recalls alone: a pair of the question is there too, or
                # (characters one by one) two of its characters ("猫几岁了" / "合同里有猫腻" share 猫 only)
                paired = not zh or not pairs or gram_coverage(pairs, analysis, zh, 1.0) > 0
                two = not zh or len(char_weights) < 2 or sum(1 for c in char_weights if c in chars) >= 2
                if (gram_coverage(grams, analysis, zh) >= min_coverage and paired) or \
                        (char_cov >= max(0.5, min_coverage) and two):
                    gram_kept.append(f)
        terms = [t for t in query_terms(_RE_UNSEGMENTED.sub(" ", query or "")) if t.word]
        # A count, a time or a date ("3", "15:30", "17.11.2026", "16gb") is kept exact by is_identifier, but it says when
        # or how many, not what a message is about: never required of a fact nor enough on its own (review 2026-11-17,
        # H1: "Сегодня 17.11, на каком байке ездит Леон?" recalled nothing), and it lowers no coverage: a message with a
        # number recalls what it recalls without it (2026-12-23). A message of numbers alone is about them.
        numbers = {t for t in terms if t.identifier and _text.is_plain_number(t.word)}
        if len(numbers) == len(terms):
            numbers = set()
        identifiers = [t for t in terms if t.identifier and t not in numbers]
        # "What is ticket 4521 about?" is not about ticket 4522: while a candidate holds the number asked about, those that
        # hold another of its kind and not it are left out. A fact without such a number stays: the number may be an amount.
        # When no candidate holds it, only those that number the same kind of thing go: "ticket 4999" is not ticket 4521
        # (Codex review of #262).
        asked = [t for t in numbers if _names_one_thing(t.word)]
        if asked:
            held_by = {f["fact_id"]: any(t.found_in(analyze(_fact_text(f))) for t in asked) for f in candidates}
            kinds, known = {k for k, n in _numbered(query or "")}, any(held_by.values())
            candidates = [f for f in candidates if held_by[f["fact_id"]] or not any(
                known or (k and k in kinds) for k, n in _numbered(_fact_text(f)))]
            stay = {f["fact_id"] for f in candidates}
            gram_kept = [f for f in gram_kept if f["fact_id"] in stay]
        if identifiers:  # "qx-vps" inside Chinese text: the character overlap must not stand in for the host
            gram_kept = [f for f in gram_kept
                         if any(t.found_in(analyze(_fact_text(f))) for t in identifiers)]
        if not terms or not candidates:
            return gram_kept
        total_facts = max(self.store.count_facts(), 1)
        scan = self._scan_terms(terms, query=query)
        named = self._named_terms(terms)
        texts = self._texts() if scan or named else []
        scan_df = {t: sum(1 for _, _, a in texts if t.found_in(a)) for t in scan}
        # A form of a name the store knows is held by the facts that hold any form of it («Яне» by «у Яны балет»),
        # which the FTS index cannot count (it finds "яне"*, not "яны"); counted over the texts, as a scan term is.
        scan_df.update({t: sum(1 for _, _, a in texts if t.found_in(a) or not probe.isdisjoint(_name_forms(a)))
                        for t, probe in named.items()})
        index_df = self._doc_freqs([t for t in terms if t not in scan_df])  # the scan counts its terms itself
        weights, unknown, freq = {}, [], {}
        for term in terms:
            df = scan_df[term] if term in scan_df else index_df[term]
            if df:
                weights[term], freq[term] = math.log(1.0 + total_facts / df), df
            else:
                unknown.append(term)
        if not weights:
            return gram_kept
        # A word no fact contains still says what the message is about: it counts against coverage, weighted like the
        # most common known word, so "do submarines deploy on Jupiter?" is not "about" a fact that mentions deploy.
        # Numbers are left out: each counts for the facts that hold it (below).
        total = sum(w for t, w in weights.items() if t not in numbers) \
            + sum(t not in numbers for t in unknown) * min(weights.values())
        # keys of the words that may be names: compared by keys, as "José" is "jose" and "Peter's" "peter" to a term
        name_keys = {k for name in _inner_capitals(query or "") for w in analyze(name).words for k in w.keys}
        held: dict = {}  # term -> facts that hold the word itself (the FTS count also takes "carpet" for "car")

        def by_name(term, analysis) -> bool:
            """A form of a name the store knows, in a fact holding another form of it: «Яне» in «у Яны балет»."""
            return term in named and not named[term].isdisjoint(_name_forms(analysis))

        def held_by_others(term) -> bool:
            if term not in held:
                held[term] = sum(1 for _, _, a in self._texts() if term.match(a) == 1.0 or by_name(term, a))
            return held[term] > 1

        safe_names = self.store.safe_name_forms()
        estonian_query = _only_latin_language(query or "", "et")
        kept, left_out, by_keyword_only = [], [], []
        for fact in candidates:
            analysis = analyze(_fact_text(fact))
            if identifiers and not any(t.found_in(analysis) for t in identifiers):
                continue  # a message naming pve-01 or v0.21.6 is about that, not about pve-010
            strength = {t: t.match(analysis) for t in weights}  # 1.0 the word itself, _DERIV_WEIGHT its root
            for t in named:  # the name's other case form is the word itself: «Яна» and «Яны» are «Яне»
                if t in strength and strength[t] < 1.0 and by_name(t, analysis):
                    strength[t] = 1.0
            # A root alone never recalls: suffix rules cannot tell a derivation from a look-alike ("войной" / "вой",
            # "полный" / "пол"), so a fact needs a word of the message itself, and its roots only add to that.
            # A shared number is no such word either: "Give me 3 reasons" is not about the printer with 3 trays.
            exact = any(s == 1.0 for t, s in strength.items() if t not in numbers)
            # One shared word picks a fact out only when no other fact holds it: "What day is today?" shares "day"
            # with everything that happens every day and is about none of it. A message of that word alone ("Lena?")
            # is about it, and so is one that may name someone inside the sentence ("What is Dina studying?" of
            # "Dina takes a pottery course"; in German any capitalized word; in a script without capitals, such as
            # Hebrew or Hindi, a word of a declared entity's name: 0.33.1, since any word let one shared common word
            # recall, 87 % of Hindi and 80 % of Arabic questions about facts the store does not hold recalled one); a
            # known entity's facts the message mentions come by the entity (prefetch).
            matched = [t for t, s in strength.items() if s]
            # Numbers count neither as words of the message ("router 99" is a message of one word) nor, small ones and
            # years, as a shared word ("3 posts" and "3 rooms", two things of one year).
            telling = [t for t in matched if not (t in numbers and _says_little(t.word))]
            lone = len(terms) - len(numbers) > 1 and len(telling) == 1 and freq[telling[0]] > 1 \
                and (any(c.lower() != c.upper() for c in telling[0].word) or (name_forms(telling[0].word) | {telling[0].word}).isdisjoint(safe_names)) \
                and telling[0].keys.isdisjoint(name_keys) and held_by_others(telling[0])
            held_numbers = sum(weights[t] for t in matched if t in numbers)
            # A keyword alone usually does not recall a fact (plan P12 (a), 2026-12-02): when no word of the message is in the
            # fact's own text, only in its keywords, the fact needs two words of the message — two words, not two
            # forms of one ("музыку", "музыкальное"), not numbers; a root in its own text counts as one — or the whole
            # of a one-word message; and it takes only the places the others leave free. One topic word woke facts on
            # small talk ("Найди музыку под настроение" -> a guitar fact through "Сергей музыка"); the questions
            # keywords rescue meet two of their words ("десерт", "вечер"). results/2026-12-keywords-ru. A name the
            # store knows needs no exception: its facts come by the entity (prefetch, stream 3); a capital alone is
            # no name (every German noun has one).
            by_keywords = exact and not self._own_word(fact, strength, numbers, by_name)
            if by_keywords and _distinct_words([t for t in matched if t not in numbers]) < \
                    min(2, sum(1 for t in terms if t not in numbers)):
                # #193: an English fact may hold the Estonian topic only in its keywords. It still fills spare
                # slots only, and must pass the usual exact-match, coverage and shared-word checks.
                exact = estonian_query and _only_latin_language(fact.get("content") or "", "en")
            if any(t.identifier and s for t, s in strength.items() if t not in numbers or _names_one_thing(t.word)) \
                    or fact in gram_kept:
                kept.append(fact)
            elif exact and not lone \
                    and sum(weights[t] * s for t, s in strength.items()) / (total + held_numbers) >= min_coverage:
                (by_keyword_only if by_keywords else kept).append(fact)
            elif self.clause_coverage and exact and not grams and not by_keywords:
                left_out.append((fact, strength))
        if left_out:
            back = self._clause_rescue(query, terms, weights, set(unknown), named, name_keys, left_out, min_coverage)
            kept += back
            if rescued is not None:
                rescued.update(f["fact_id"] for f in back)
        if keyword_only is not None:
            keyword_only.update(f["fact_id"] for f in by_keyword_only)
        return kept + by_keyword_only

    @staticmethod
    def _own_word(fact: dict, strength: dict, numbers: set, by_name) -> bool:
        """Whether a word of the message itself (not its root, not a number) is in the fact's own text — the content
        and the user's tags — and not only among its keywords. A fact without keywords: always."""
        user_tags, keywords = _text._split_tags(fact.get("tags"))
        if not keywords:
            return True
        own = analyze(f'{fact.get("content", "")} {user_tags}')
        return any(t.match(own) == 1.0 or by_name(t, own) for t, s in strength.items() if s and t not in numbers)

    def _clause_rescue(self, query: str, terms, weights: dict, unknown: set, named: dict, name_keys: set,
                       left_out: list, min_coverage: float) -> list:
        """Facts the gate left out that answer one of a message's two questions (prefetch_clause_coverage, off by
        default): each question's own terms, read in the whole message (text.question_parts), weighed as the gate
        weighs them. A fact is let in when it holds at least two of that question's own words exactly and covers
        min_coverage of the question, and only when whose answer it is can be told:
        - a question with a word no fact holds lets nothing in: it may be a name the store does not know («какой чай
          любит клара?»);
        - a question about a person is bound to exactly one entity the store knows, by a name written with a capital
          inside the sentence (or, for «она» / «он», to the one person the other question names); a word that is also a
          form of a known name but is written in lower case («чай» when a «Чай» is known, «злата») leaves it unbound,
          and so does a name the store does not know or two people: nothing is let in;
        - the fact must then name that person itself, with a capital: an ordinary word or a shared stem («чай» for
          «Чай») never says who it is about.
        In the order of the candidates, after every fact the gate kept."""
        parts = question_parts(query)
        if parts is None or not weights:
            return []
        known = self.store.known_name_forms()

        def name_like(t) -> bool:  # a word that may name someone (as the gate reads names)
            return t in named or not t.keys.isdisjoint(name_keys) or bool(
                known and not (t.keys | name_forms(t.word)).isdisjoint(known))

        def bound(own, said) -> tuple[bool, set]:
            """(can tell, the entities the question is about: empty = about nobody in particular)."""
            names = {t for t in own if name_like(t)}
            if not names:
                return True, set()
            if any(t.keys.isdisjoint(name_keys) for t in names):
                return False, set()  # a known name's form in lower case, or at the start: a word or a name
            people = self.store.mentioned_entity_ids(_capitalized(said, inner=True))
            return len(people) == 1, people

        by_key = {t.stem: t for t in terms}
        questions = []  # (own terms, «она»?, whose it is can be told, nothing unknown in it, the people, the names)
        for keys, pronoun, said in parts:
            own = {by_key[k] for k in keys if k in by_key}
            told, people = bound(own, said)
            questions.append((own, pronoun, told, not (own & unknown), people, {t for t in own if name_like(t)}))
        floor = min(weights.values())
        rescued, about = [], {}
        for fact, strength in left_out:
            for i, (own, pronoun, told, all_known, people, names) in enumerate(questions):
                if not told or not all_known:
                    continue
                said = set(own)
                if not people and pronoun:
                    _, _, other_told, _, people, other_names = questions[1 - i]
                    if not other_told or len(people) != 1:
                        continue  # «она» of nobody, or of one of two: whose answer it is cannot be told
                    said |= other_names
                    names = other_names
                strength = dict(strength)
                if people:
                    if fact["fact_id"] not in about:
                        about[fact["fact_id"]] = self.store.mentioned_entity_ids(
                            _capitalized(_fact_text(fact), inner=False))
                    if not people <= about[fact["fact_id"]]:
                        continue
                    strength.update({t: 1.0 for t in names})  # the fact names that person, in whatever case form
                if sum(1 for t in own if strength.get(t, 0.0) == 1.0) < 2:
                    continue
                share = sum(weights[t] * strength.get(t, 0.0) for t in said if t in weights) / \
                    sum(weights.get(t, floor) for t in said)
                if share >= min_coverage:
                    rescued.append(fact)
                    break
        return rescued

    def _char_weights(self, chars: list[str]) -> dict[str, float]:
        """IDF weight of each character over the store; a character no fact contains weighs like the most common
        one that is present (it still says what the message is about)."""
        if not chars:
            return {}
        texts = [a.text for _, _, a in self._texts()]  # folded: 醫 counts where 医 is written
        total = max(len(texts), 1)
        weights, missing = {}, []
        for c in chars[:16]:
            df = sum(1 for t in texts if c in t)
            if df:
                weights[c] = math.log(1.0 + total / df)
            else:
                missing.append(c)
        if weights:
            floor = min(weights.values())
            weights.update({c: floor for c in missing})
        return weights

    # -- write-time checks and housekeeping ----------------------------------------------------------------------

    @staticmethod
    def _claim(text: str, entity_words: set[str]) -> tuple[tuple, bool]:
        """(the claim without the entity names, negators and function words, negated?). Words compare by their keys
        (word and stems); unsegmented text (Chinese, Thai) by its characters, which is what a short claim shares with
        a contradicting one."""
        claim, contrast = [], False
        a = analyze(text)
        negs, contrasts = negators(a), contrastive(a)  # with those of the text's language ("ei", "aga" in Estonian)
        negated = korean_negation(a.words, contrasts)  # Hangul runs go through the character branch below
        for word in a.words:
            w = word.text
            if w in entity_words:
                continue
            if UNSEGMENTED.search(w):
                for name in entity_words:
                    if UNSEGMENTED.search(name):
                        w = w.replace(name, " ")
                if is_sea(w):  # Thai letters mean nothing alone: trigrams, and "ไม่" (not)
                    negated = negated or ("ไม่" in w and not contrast)
                    claim += [frozenset({g}) for run in UNSEGMENTED.findall(w) for g, weight in run_grams(run) if weight]
                    continue
                for ch in w:
                    if ch in CJK_NEGATORS:
                        negated = negated or not contrast
                    elif ch.isalnum():
                        claim.append(frozenset({ch}))
            elif w in contrasts:  # "likes cats but not dogs": the negation is another clause's
                contrast = True
            elif w in negs:
                negated = negated or not contrast
            elif not word.stop or w in CLAIM_WORDS:  # "with" / "without" sugar is the claim
                claim.append(word.keys - word.forms if word.forms else word.keys)  # a case-form group: recall only
        return tuple(dict.fromkeys(claim)), negated

    @classmethod
    def _conflicting(cls, a: tuple[frozenset, bool], b: tuple[frozenset, bool]) -> float:
        """Claim overlap when two claims about one subject look like a conflict, else 0: the same statement with
        the opposite polarity ("likes apples" / "does not like apples": at least 60 % of the shorter claim is in the
        other, so "eats meat every day" / "does not eat meat" counts and "likes cats" / "does not like cooking" does
        not), or a similar but different statement where neither only adds detail to the other ("lives in Paris" /
        "lives in London"). Lexical candidates for a person to judge; word order (who paid whom) is not modelled."""
        (claim_a, neg_a), (claim_b, neg_b) = a, b
        a_in_b, b_in_a = soft_overlap(list(claim_a), list(claim_b))
        if neg_a != neg_b:
            shorter = min(len(claim_a), len(claim_b))
            contained = min(a_in_b, b_in_a) / shorter if shorter else 0.0
            return contained if contained >= 0.6 else 0.0
        overlap = soft_jaccard(list(claim_a), list(claim_b))
        if a_in_b == len(claim_a) or b_in_a == len(claim_b):  # identical, or one only adds detail
            return 0.0
        return overlap

    @staticmethod
    def _named_claim(claim: tuple[tuple, bool], places: dict, shared: set, others: set) -> tuple[tuple, bool] | None:
        """*claim* (a text's, without its linked names) with each entity of *others* the text mentions (*places*:
        entity_mentions) as one word: not its words, so a long name, a common part ("Marlow Dental") or a negation in it
        does not count. None when the text does not mention a *shared* entity first: "Nina works at Vela" is about Nina,
        not about Vela."""
        said = others & places.keys()
        subject = min((places[e] for e in shared if e in places), default=None)
        if subject is None or any(places[e] <= subject for e in said):
            return None
        return claim[0] + tuple(frozenset({f"entity {e}"}) for e in sorted(said)), claim[1]

    def _both_claims(self, texts: tuple[str, str], linked: tuple[set, set], names: set) -> tuple:
        """The claims of two texts without the words of each one's linked names, and of *names* (words) in either."""
        return tuple(self._claim(text, words_ | names) for text, words_ in zip(texts, linked))

    def write_check(self, fact_id: int, limit: int = 3) -> dict:
        """Facts that look like a near-duplicate of fact *fact_id* or a possible conflict with it (advisory: the
        agent decides; nothing is changed). Candidates: facts sharing an entity, plus the keyword neighbours."""
        rows = self.store.read("SELECT fact_id, content FROM facts WHERE fact_id = ?", (fact_id,))
        if not rows:
            return {"similar": [], "possible_conflicts": []}
        content = rows[0]["content"]
        own_entities = {r[0] for r in self.store.read("SELECT entity_id FROM fact_entities WHERE fact_id = ?", (fact_id,))}
        candidate_ids = {r[0] for r in self.store.read(
            "SELECT DISTINCT fact_id FROM fact_entities WHERE entity_id IN ({}) AND fact_id != ? ORDER BY fact_id DESC LIMIT 50".format(
                ",".join("?" * len(own_entities)) or "NULL"), [*own_entities, fact_id])}
        candidate_ids |= {f["fact_id"] for f in self.search(content, min_trust=0.0, limit=10, roots=False)} - {fact_id}
        if not candidate_ids:
            return {"similar": [], "possible_conflicts": [],
                    "past_versions": self._past_versions(fact_id, content, content_keys(content), limit)}
        entity_names = {r["entity_id"]: r["name"] for r in self.store.read(
            "SELECT entity_id, name FROM entities WHERE entity_id IN (SELECT entity_id FROM fact_entities WHERE fact_id IN ({}))".format(
                ",".join("?" * (len(candidate_ids) + 1))), [fact_id, *sorted(candidate_ids)])}
        links: dict[int, set[int]] = {}
        for r in self.store.read("SELECT fact_id, entity_id FROM fact_entities WHERE fact_id IN ({})".format(
                ",".join("?" * len(candidate_ids))), sorted(candidate_ids)):
            links.setdefault(r["fact_id"], set()).add(r["entity_id"])
        own_words = {w for e in own_entities for w in words(entity_names.get(e, ""))}
        own_keys, own_claim = content_keys(content), self._claim(content, own_words)
        own_places = self.store.entity_mentions(content) if own_entities else {}
        similar, conflicts, by_name = [], [], []
        for other in self.store.read("SELECT fact_id, content FROM facts WHERE fact_id IN ({})".format(
                ",".join("?" * len(candidate_ids))), sorted(candidate_ids)):
            other_entities = links.get(other["fact_id"], set())
            overlap = soft_jaccard(own_keys, content_keys(other["content"]))
            entry = {"fact_id": other["fact_id"], "content": other["content"], "word_overlap": round(overlap, 2)}
            shared = own_entities & other_entities
            other_words = {w for e in other_entities for w in words(entity_names.get(e, ""))}
            other_claim = self._claim(other["content"], other_words)
            score = self._conflicting(own_claim, other_claim)
            if (shared and score >= 0.3) or (not own_entities and not other_entities and score >= 0.5):
                conflicts.append(entry)  # before duplicates: "budget is 500" / "budget is 600" is an update
            elif overlap >= 0.7 and own_claim[1] == other_claim[1]:
                similar.append(entry)
            elif shared:
                # A linked name only one of them has may be the claim: without it "Nina works at Vela" and "Nina works at
                # Orin" are the same (#269).
                differ, places = own_entities ^ other_entities, self.store.entity_mentions(other["content"])
                # One that both texts mention is no difference, whichever of them the agent linked it to, nor is a shorter
                # name inside a shared one, "John" in "John Smith": it is left out of both, as a name linked to both is.
                both = differ & own_places.keys() & places.keys()
                said = {w for e in both for w in words(entity_names.get(e, ""))}
                own, its = self._both_claims((content, other["content"]), (own_words, other_words), said) \
                    if both else (own_claim, other_claim)
                own_named = self._named_claim(own, own_places, shared, differ - both)
                other_named = self._named_claim(its, places, shared, differ - both)
                if own_named and other_named and self._conflicting(own_named, other_named) >= 0.3:
                    by_name.append(entry)
        by_overlap = lambda xs: sorted(xs, key=lambda e: e["word_overlap"], reverse=True)[:limit]  # noqa: E731
        return {"similar": by_overlap(similar), "possible_conflicts": (by_overlap(conflicts) + by_overlap(by_name))[:limit],
                "past_versions": self._past_versions(fact_id, content, own_keys, limit)}

    @staticmethod
    def _said_words(text: str) -> list[frozenset]:
        """Every word of *text* in its order, function words included, by its keys (word and stems); unsegmented text
        by its characters, without the Chinese particles that say nothing (的, 都, 了)."""
        out = []
        for word in analyze(text).words:
            if UNSEGMENTED.search(word.text):
                out += [frozenset({ch}) for ch in word.text if ch.isalnum() and ch not in "的都了"]
            else:
                out.append(word.keys - word.forms if word.forms else word.keys)
        return out

    def near_duplicate(self, content: str) -> int | None:
        """A current fact that says what *content* says: the same words in the same order, whatever their form, case and
        punctuation — or None. auto_extract stores nothing then and tells nobody, so anything else is a fact of its own:
        a step more or less, "before" / "after", another number. Kept twice is what `review` shows and `merge` mends;
        not kept is lost (write_check's "similar", word overlap of 0.7, is only advice)."""
        own, signs = self._said_words(content), sorted(re.findall(r"[+#%$€£<>=]", content))
        for other in self.search(content, min_trust=0.0, limit=10, roots=False):
            said = self._said_words(other["content"])
            if len(said) == len(own) and not any(a.isdisjoint(b) for a, b in zip(own, said)) \
                    and sorted(re.findall(r"[+#%$€£<>=]", other["content"])) == signs:
                return other["fact_id"]
        return None

    def _past_versions(self, fact_id: int, content: str, own_keys, limit: int) -> list[dict]:
        """Closed versions (changed / ended, never corrected) of other facts that say nearly the same: "a fact that
        came back" is a new version of that fact (change), not a fact of its own. A merged version (0.19.0) says
        which current fact it is part of now (`merged_into`): that fact is the one to change or confirm."""
        expression = self._sanitize_fts_query(content)
        if not expression or not self.store.history_ready():
            return []
        statuses = (*CLOSED, "merged") if self.store._merges_ready() else CLOSED
        marks = ",".join("?" * len(statuses))
        try:
            rows = self.store.read(
                "SELECT v.fact_id, v.seq, v.content, v.status, v.valid_to, v.valid_to_exact FROM fact_versions_fts "
                "JOIN fact_versions v ON v.version_id = fact_versions_fts.rowid WHERE fact_versions_fts MATCH ? "
                f"AND v.status IN ({marks}) AND v.fact_id != ? ORDER BY fact_versions_fts.rank LIMIT 20",
                (expression, *statuses, fact_id))
        except Exception as exc:  # noqa: BLE001 - a damaged index: the hint is advisory
            logger.warning("holographic: history search failed (%s)", error_kind(exc))
            return []
        out: dict[int, dict] = {}
        for r in rows:
            overlap = soft_jaccard(own_keys, content_keys(r["content"]))
            if overlap < 0.7 or r["fact_id"] in out:
                continue
            entry = {"fact_id": r["fact_id"], "content": r["content"], "status": r["status"],
                     "word_overlap": round(overlap, 2)}
            if r["status"] == "merged":
                target = self.store.merge_target(r["fact_id"])
                if target is None or int(target["into_fact_id"]) == fact_id or not self.store.read(
                        "SELECT 1 FROM facts WHERE fact_id = ?", (target["into_fact_id"],)):
                    continue  # merged into this very fact, or into one that is gone: nothing to point at
                entry["merged_into"] = int(target["into_fact_id"])
            else:
                entry["until"] = r["valid_to"] if r["valid_to_exact"] else f"before {r['valid_to']}"
            out[r["fact_id"]] = entry
        return sorted(out.values(), key=lambda e: e["word_overlap"], reverse=True)[:limit]

    def review(self, limit: int = 20, stale_days: int = 60, min_trust: float = 0.3) -> list[dict]:
        """Clean-up candidates with a reason each: low trust; never recalled and older than *stale_days*; a
        near-duplicate of a more trusted fact. Advisory: nothing is removed.

        Low trust is below *min_trust*, the floor recall uses (`trust_score >= min_trust`): the provider passes its
        min_trust_threshold, so at that floor the low-trust list is exactly what recall skips (#159; a literal 0.3 left
        a raised threshold's evictions unlisted). A caller's own *min_trust* moves the line for that call only. The reason
        names the unhelpful votes counted on the fact ("3 unhelpful votes", 0.37.0) and no more: a fact can be stored
        low, a merge adds its copies' votes, and votes before the count existed were never recorded."""
        out, seen = [], set()
        def add(fact, reason):
            if fact["fact_id"] not in seen:
                seen.add(fact["fact_id"])
                out.append({"fact_id": fact["fact_id"], "content": fact["content"], "trust_score": fact["trust_score"],
                            "retrieval_count": fact["retrieval_count"], "reason": reason})
        # A reader of a file an older release wrote, never migrated (a subagent, the memory map), has no vote count
        counted = "unhelpful_count" in {r[1] for r in self.store.read("PRAGMA table_info(facts)")}
        for fact in self.store.read(f"SELECT {_FACT_COLUMNS}{', unhelpful_count' if counted else ''} FROM facts "
                                    "WHERE trust_score < ? ORDER BY trust_score LIMIT ?", (min_trust, limit)):
            votes = int(fact["unhelpful_count"] or 0) if counted else 0
            add(dict(fact), f"low trust (below the recall floor; {votes} unhelpful vote{'' if votes == 1 else 's'})"
                if votes else "low trust (below the recall floor)")
        for fact in self.store.read(
                f"SELECT {_FACT_COLUMNS} FROM facts WHERE retrieval_count = 0 AND julianday('now') - julianday(created_at) > ? "
                "ORDER BY created_at LIMIT ?", (stale_days, limit)):
            add(dict(fact), f"never recalled in {stale_days}+ days")
        # the agent's own conclusions that nobody confirmed in that time (0.15.0): confirm, correct or forget
        # (the age of the version that made it an inference, not of the fact; selected in SQL, at most *limit*)
        stale = self.store.stale_inferences(stale_days, limit)
        rows = {r["fact_id"]: dict(r) for r in self._rows(stale, None, 0.0)} if stale else {}
        for fact_id in stale:
            if fact_id in rows:
                add(rows[fact_id], f"an inference nobody confirmed in {stale_days}+ days")
        if len(out) >= limit:
            return out[:limit]
        # near-duplicates among the most recent 200 facts (bounded pair scan), the more trusted one kept
        facts = sorted((dict(r) for r in self.store.read(f"SELECT {_FACT_COLUMNS} FROM facts ORDER BY fact_id DESC LIMIT 200")),
                       key=lambda f: f["trust_score"], reverse=True)
        keyed = [(f, content_stems(f["content"])) for f in facts]
        for i, (better, a) in enumerate(keyed):
            for worse, b in keyed[i + 1:]:
                if self._jaccard_similarity(a, b) >= 0.8:
                    add(worse, f"near-duplicate of #{better['fact_id']}")
        return out[:limit]

    @staticmethod
    def _jaccard_similarity(set_a: set, set_b: set) -> float:
        """Jaccard similarity coefficient: |A ∩ B| / |A ∪ B|."""
        return len(set_a & set_b) / len(set_a | set_b) if set_a and set_b else 0.0

    def decays(self, facts: list[dict], now: datetime | None = None) -> list[float]:
        """The temporal decay search multiplies each fact's score by (1.0 each with decay off), at *now* (the present
        by default; the memory map passes its snapshot's moment). *facts*: rows of `facts` (fact_id, created_at,
        updated_at) or of a search as_of (with version_id).

        Decay counts from when the version was recorded, not from updated_at: feedback stamped that until 0.22.2,
        so an old fact marked unhelpful came out "younger" (F1 research, 2026-10-29). A version of as_of carries
        its own recorded_at as created_at; a store without history falls back to the last change."""
        if self.half_life <= 0:
            return [1.0] * len(facts)
        recorded = self.store.recorded_times([f["fact_id"] for f in facts if "version_id" not in f])
        return [self._temporal_decay(f.get("created_at") if "version_id" in f else (
            recorded.get(f["fact_id"]) or f.get("updated_at") or f.get("created_at")), now) for f in facts]

    def _temporal_decay(self, timestamp_str: str | None, now: datetime | None = None) -> float:
        """0.5^(age_days / half_life) at *now* (the present by default); 1.0 if disabled, missing, unparseable, or in
        the future."""
        if not self.half_life or not timestamp_str:
            return 1.0
        try:
            ts = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00")) if isinstance(timestamp_str, str) else timestamp_str
            age_days = ((now or datetime.now(timezone.utc)) -(ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc))).total_seconds() / 86400
            return 1.0 if age_days < 0 else math.pow(0.5, age_days / self.half_life)
        except (ValueError, TypeError):
            return 1.0

"""The store's part of the fact bridge `bridge/1` (docs/bridge.md, revision 3). Phase F1: the store's identity and the
first contact (`identify`, 3.1), the tables the bridge adds (3.4), the read-only `lookup` (8.2), and `apply` (8.3) for
`begin_run` (10.2), `add` and `link`, each with its receipt (8.4) and its repeat (8.5); the bridge source of a write
(T-APL-08); fingerprints, digests and op_ids (4.2, 4.3, 8.5). Phase F2: the receiving store's role (8.8), the
read-only `export` (7), the kinds `change`, `correct`, `end`, `resume`, `revert` and `forget` (8.3, 8.6, 12.2), facts an
older release left unsettled (8.8), and the rows of approval, rules and batches (5) a dream will write. The endpoint
that reads requests from stdin is bridge_wire (6.1) behind the launcher bridge_endpoint (6.2).

Nothing here holds fact text: receipts, approvals, batches and rules carry ids, codes and keyed hashes only (14). A
store the bridge never wrote has none of the tables and no identity, and the read paths (`check`, `lookup`, `export`)
open it read-only without DDL (2.7); an older release ignores the tables (2.6)."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from collections import Counter
from pathlib import Path

from .entity_names import entity_key
from .history import ChangedSince, DateRefused, EndedSince, normalize, parse_day
from .screen import _secret_in
from .text import _KW_MARK

PROTOCOL, SIDE = "bridge/1", "hermes"
STORE_ID = "bridge_store_id"  # meta key: 32 lowercase hex characters from a CSPRNG, written once by `identify` (3.1)
DIRECTION = "hermes->holomem"  # the rules a store of this side applies as a source (5.4)

# 3.4: created by `identify`, one statement at a time inside its transaction (executescript would commit)
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS bridge_receipts (
    op_id                 TEXT PRIMARY KEY,
    pair                  TEXT NOT NULL,
    generation            INTEGER NOT NULL,
    kind                  TEXT NOT NULL,
    src_side              TEXT NOT NULL,   -- from the request header
    src_base              TEXT NOT NULL,
    src_fact_id           INTEGER,
    src_version_id        INTEGER,
    dst_base              TEXT NOT NULL,
    target_fact_id        INTEGER,
    target_version_before INTEGER,
    target_version_after  INTEGER,
    target_fp_after       TEXT,            -- this store's fingerprint of the target after the operation
    target_status_after   TEXT,
    target_digest_after   TEXT,            -- this store's digest of the target's text after the operation
    target_group_after    TEXT,            -- JSON list of fact ids merged into the target
    peer                  TEXT,            -- promote: the other copy's address
    result                TEXT NOT NULL,   -- a code of 8.7
    flags                 TEXT NOT NULL DEFAULT '',  -- comma list: target_forgotten, moved
    at                    TEXT NOT NULL
)""",
    "CREATE INDEX IF NOT EXISTS idx_bridge_receipts_target ON bridge_receipts(dst_base, target_fact_id)",
    """CREATE TABLE IF NOT EXISTS bridge_batches (
    batch_id  TEXT PRIMARY KEY,          -- random hex
    pair      TEXT NOT NULL,
    purpose   TEXT NOT NULL,             -- send / move
    items     TEXT NOT NULL,             -- JSON [[ordinal, "base_id:fact_id", "f1:…"], …], fixed at showing
    shown_at  TEXT NOT NULL,
    state     TEXT NOT NULL DEFAULT 'open'   -- open / resolved / expired
)""",
    """CREATE TABLE IF NOT EXISTS bridge_approvals (
    pair        TEXT NOT NULL,
    fact_id     INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,           -- the approved revision
    batch_id    TEXT,
    decision    TEXT NOT NULL,           -- send / exclude / move
    decided_at  TEXT NOT NULL,
    decided_by  TEXT NOT NULL,           -- the owner id that answered (Hermes user id, or 'local')
    PRIMARY KEY (pair, fact_id, fingerprint, decision)
)""",
    """CREATE TABLE IF NOT EXISTS bridge_rules (
    pair      TEXT NOT NULL,
    direction TEXT NOT NULL,             -- 'hermes->holomem' / 'holomem->hermes'
    kind      TEXT NOT NULL,             -- exclude_entity / exclude_category
    value_key TEXT NOT NULL,             -- entity name key / category, compared exactly
    added_at  TEXT NOT NULL,
    from_batch TEXT,                     -- the answer "never such" it came from
    PRIMARY KEY (pair, direction, kind, value_key)
)""",
) + tuple(
    # A forget, by this release or by any older one that knows nothing of the bridge, writes a tombstone (INSERT, or an
    # UPDATE of the row when an id that had one is forgotten): in that transaction the fact's approvals go (T-FGT-09)
    # and this store's receipts naming it are marked target_forgotten once (8.4, T-RCP-02). The trigger names are
    # holographic-memory's.
    f"""CREATE TRIGGER IF NOT EXISTS bridge_forgotten_{name} AFTER {event} ON forgotten BEGIN
    DELETE FROM bridge_approvals WHERE fact_id = new.fact_id;
    UPDATE bridge_receipts SET flags = CASE WHEN flags = '' THEN 'target_forgotten' ELSE flags || ',target_forgotten' END
     WHERE target_fact_id = new.fact_id AND dst_base = (SELECT value FROM meta WHERE key = 'bridge_store_id')
       AND ',' || flags || ',' NOT LIKE '%,target_forgotten,%';
END""" for name, event in (("ai", "INSERT"), ("au", "UPDATE")))
_RECEIPT_COLUMNS = ("op_id", "pair", "generation", "kind", "src_side", "src_base", "src_fact_id", "src_version_id",
                    "dst_base", "target_fact_id", "target_version_before", "target_version_after", "target_fp_after",
                    "target_status_after", "target_digest_after", "target_group_after", "peer", "result", "flags", "at")
_SRC = re.compile(r"([0-9a-f]{32}):([0-9]+)@([0-9]+)")  # base_id:fact_id@version_id (3.2)
_PAST = ("changed", "ended", "corrected")  # closed versions an add must not bring back (8.3)
KINDS = ("begin_run", "add", "link", "change", "correct", "end", "resume", "revert", "forget")  # what this side applies
_TO_A_SOURCE = ("begin_run", "forget")  # all a store without the receiver role takes (8.8: a forget carried back)


class _Rejected(Exception):
    """A value the store refuses inside one operation (8.8): a date in its future, an end before the start, a start
    not after the current version's. The operation is rolled back, receipt included, and answered `bad_request`."""


class Refusal(Exception):
    """A request refused as a whole (8.7: `bad_request`, `not_a_source`, `wrong_store`): nothing was written. Carries
    the code only, never a part of the request."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# -- hashes (4.2, 4.3, 8.5) ---------------------------------------------------------------------------------------------

def ser(value) -> bytes:
    """The bytes every hash of the specification is taken over (4.2)."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _keyed(key: bytes, data: bytes) -> str:
    return hmac.new(key, data, hashlib.sha256).hexdigest()


def _fp_key(key: bytes) -> bytes:
    return hmac.new(key, b"bridge-fingerprint/1", hashlib.sha256).digest()


def _sorted_keywords(revision: dict) -> list[str]:
    return sorted(revision.get("keywords") or [], key=lambda s: (s.casefold(), s))


def fingerprint(key: bytes, revision: dict, entity_keys) -> str:
    """The keyed hash of a whole revision in the store whose tombstone key is *key* (4.2); *entity_keys*: that store's
    name keys of the fact's entities."""
    return "f1:" + _keyed(_fp_key(key), ser([
        "rev/1", revision["content"], revision["category"], revision["tags"], _sorted_keywords(revision),
        sorted(entity_keys), revision.get("origin"), revision.get("valid_from"), revision.get("valid_to"),
        bool(revision.get("valid_to_exact", True)), revision["status"]]))


def core_fingerprint(key: bytes, revision: dict) -> str:
    """The keyed hash of a revision's text, category, tags and keywords only: what an `end` keeps (4.2, 5.2)."""
    return "c1:" + _keyed(_fp_key(key), ser(["core/1", revision["content"], revision["category"], revision["tags"],
                                             _sorted_keywords(revision)]))


def digest(key: bytes, text: str) -> str:
    """The tombstone hash of *text* (4.3), as history.digest writes it."""
    return _keyed(key, normalize(text).encode("utf-8"))


def op_id(pair_key: bytes, items: list) -> str:
    """op1:… of the items of 8.5 (the orchestrator makes them; this store only keeps and compares them)."""
    return "op1:" + _keyed(pair_key, ser(items))


# -- the tags column as stored (4.1, T-REV-04) ------------------------------------------------------------------------
# The user's tags and the keywords share one column, the keywords after the line "keywords: " (text._split_tags). The
# bridge reads and writes both byte for byte: text._keywords would trim them and drop one of `room` / `Room`.

def split_tags(stored: str | None) -> tuple[str, list[str]]:
    """(tags, keywords) of a stored tags value, as stored."""
    text = stored or ""
    if text.startswith(_KW_MARK):
        head, tail = "", text[len(_KW_MARK):]
    else:
        head, mark, tail = text.rpartition("\n" + _KW_MARK)
        if not mark:
            return text, []
    return head, tail.split(", ") if tail else []


def join_tags(tags: str, keywords: list[str]) -> str:
    """The stored tags value of *tags* and *keywords*, as split_tags reads it back."""
    if not keywords:
        return tags
    return (tags + "\n" if tags else "") + _KW_MARK + ", ".join(keywords)


# -- reading a store: the same SQL on the store's connection and on a read-only one ------------------------------------

def _has_table(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _meta(conn, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone() if _has_table(conn, "meta") else None
    return row[0] if row else None


def _counter(conn, name: str, pair: str) -> int:
    return int(_meta(conn, f"bridge_{name}:{pair}") or 0)  # never set: 0 (3.1)


def _header(conn, pair: str) -> dict:
    """base_id, epoch, generation and last_op (the newest receipt of the pair here, or null) of a store (3.1, 8.2)."""
    last = conn.execute("SELECT op_id FROM bridge_receipts WHERE pair = ? ORDER BY rowid DESC LIMIT 1",
                        (pair,)).fetchone() if _has_table(conn, "bridge_receipts") else None
    return {"protocol": PROTOCOL, "side": SIDE, "base_id": _meta(conn, STORE_ID), "epoch": _counter(conn, "epoch", pair),
            "generation": _counter(conn, "generation", pair), "last_op": last[0] if last else None}


def _receipt(conn, op: str):
    if not _has_table(conn, "bridge_receipts"):
        return None
    return conn.execute("SELECT * FROM bridge_receipts WHERE op_id = ?", (op,)).fetchone()


def _key(conn) -> bytes | None:
    value = _meta(conn, "tombstone_key")
    return bytes.fromhex(value) if value else None


def _names(conn, fact_id: int) -> list[str]:
    """The names linked to the fact (4.1); an ended fact has none left (its end removed the links), as on holomem."""
    return [r[0] for r in conn.execute(
        "SELECT e.name FROM entities e JOIN fact_entities fe ON fe.entity_id = e.entity_id WHERE fe.fact_id = ?",
        (fact_id,))]


def _keys(names) -> list[str]:
    return sorted({entity_key(n) for n in names} - {""})


def _revision(row, names) -> dict:
    """The transferred fields of a version row (4.1), as stored; *names*: the fact's names that go with it."""
    tags, keywords = split_tags(row["tags"])
    return {"content": row["content"], "category": row["category"] or "general", "tags": tags, "keywords": keywords,
            "entities": list(names), "origin": row["src_origin"] if "src_origin" in row.keys() else None,
            "valid_from": row["valid_from"], "valid_to": row["valid_to"],
            "valid_to_exact": bool(row["valid_to_exact"]), "status": row["status"]}


def _fact_state(conn, fact_id: int, digests: bool = False) -> tuple[dict, dict | None, list[str]]:
    """(state without hashes, the head version's revision or None, its entity keys) of *fact_id* here; *digests*: a
    forgotten fact's tombstone digests too (what `lookup` of a target gives). A fact the history does not hold yet —
    a `facts` row an older release wrote without its version, or with a text other than its head version's, or a
    current version without its row — is `unsettled` (8.8): a read path cannot settle it (2.7)."""
    head = None
    if _has_table(conn, "fact_versions"):  # the newest version that is not a correction (history._head_version)
        head = conn.execute("SELECT * FROM fact_versions WHERE fact_id = ? AND status != 'corrected' ORDER BY seq DESC "
                            "LIMIT 1", (fact_id,)).fetchone()
    row = conn.execute("SELECT content FROM facts WHERE fact_id = ?", (fact_id,)).fetchone() \
        if _has_table(conn, "facts") else None
    current = head is not None and head["status"] == "current"
    if (row is not None and (not current or head["content"] != row["content"])) or (row is None and current):
        return {"fact_id": fact_id, "status": "unsettled"}, None, []
    merges = _has_table(conn, "fact_merges")
    if head is None or head["status"] not in ("current", "ended"):
        if head is not None and head["status"] == "merged" and merges:
            into = conn.execute("SELECT into_fact_id FROM fact_merges WHERE from_fact_id = ?", (fact_id,)).fetchone()
            return {"fact_id": fact_id, "status": "merged",  # into: an address (3.2)
                    **({"into": f"{_meta(conn, STORE_ID)}:{int(into[0])}"} if into else {})}, None, []
        gone = conn.execute("SELECT digests FROM forgotten WHERE fact_id = ?", (fact_id,)).fetchone() \
            if _has_table(conn, "forgotten") else None
        if gone is not None:
            found = {"fact_id": fact_id, "status": "forgotten"}
            return {**found, "digests": json.loads(gone[0] or "[]")} if digests else found, None, []
        return {"fact_id": fact_id, "status": "unknown"}, None, []
    names = _names(conn, fact_id)
    group = [r[0] for r in conn.execute("SELECT from_fact_id FROM fact_merges WHERE into_fact_id = ? ORDER BY "
                                        "from_fact_id", (fact_id,))] if merges else []
    return ({"fact_id": fact_id, "version_id": int(head["version_id"]), "status": head["status"], "group": group},
            _revision(head, names), _keys(names))


def _state(conn, fact_id: int, digests: bool = False) -> dict:
    """A fact's state for an answer (8.2, 8.8): status, version id, fingerprint, digest and merge group of its head;
    `merged` with `into`, `forgotten` (with its tombstone digests when asked), `unknown` or `unsettled`."""
    state, revision, keys = _fact_state(conn, fact_id, digests)
    key = _key(conn)
    if revision is None or key is None:
        return state
    return {"fact_id": fact_id, "version_id": state["version_id"], "fingerprint": fingerprint(key, revision, keys),
            "status": state["status"], "digest": digest(key, revision["content"]), "group": state["group"]}


def _snapshot(row) -> dict | None:
    """The target of a receipt as the operation left it (8.4: what the orchestrator adopts after a lost answer)."""
    if row["target_fact_id"] is None:
        return None
    group = row["target_group_after"]
    snap = {"fact_id": row["target_fact_id"], "version_id": row["target_version_after"],
            "fingerprint": row["target_fp_after"], "status": row["target_status_after"],
            "digest": row["target_digest_after"], "group": json.loads(group) if group is not None else None}
    return {k: v for k, v in snap.items() if v is not None}  # every *_after column that holds a value


def _repeat(conn, row) -> dict:
    """The answer to an op_id applied before (8.5): its stored result, the target then and now; for a begin_run,
    the store's epoch and generation now (8.8)."""
    then = {"result": row["result"]}
    snap = _snapshot(row)
    if snap is not None:
        then["target"] = snap
    answer = {"op_id": row["op_id"], "result": "repeat", "then": then}
    if snap is not None:
        answer["target"] = _state(conn, int(row["target_fact_id"]))
    elif row["kind"] == "begin_run":  # what that run set, apart from where the store stands now
        then["generation"] = row["generation"]
        answer["now"] = {"epoch": _counter(conn, "epoch", row["pair"]),
                         "generation": _counter(conn, "generation", row["pair"])}
    return answer


def open_read_only(path) -> sqlite3.Connection:
    """A connection that can neither run DDL nor write the store (2.7), with SQLite's locks, so that a writer in another
    process cannot change what one read transaction sees (immutable=1 would drop the locks: review of F1). On a WAL
    store that nobody holds open, SQLite leaves an empty -wal and a -shm beside the file: the store itself is not
    touched. A missing file raises sqlite3.OperationalError."""
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def check(path) -> list[str]:
    """What `check` says of a store (T-ID-01): its identity, read without writing."""
    conn = open_read_only(path)
    try:
        base = _meta(conn, STORE_ID)
    finally:
        conn.close()
    return [f"store_id: {base}" if base else "store_id: none (not used by the bridge yet)"]


def lookup(path, request: dict) -> dict:
    """`lookup` (8.2), read-only: items `{"op_id"}` (the receipt and the target now), `{"target"}` (its state) and
    `{"target", "compare": revision}` (`same`, `same_core` or `different`, judged by this store's own keys). A request
    that names another store — `null` included once this one has an identity — is `wrong_store` (8.8, T-ID-07)."""
    conn = open_read_only(path)
    try:
        conn.execute("BEGIN")  # one snapshot for the whole answer
        head = _header(conn, request["pair"])
        if request.get("store") != head["base_id"]:  # null only before the first identify (8.1)
            return {"protocol": PROTOCOL, "error": {"code": "wrong_store"}}
        items = []
        for item in request["items"]:
            if "op_id" in item:
                row = _receipt(conn, item["op_id"])
                out = {"op_id": item["op_id"], "receipt": None}
                if row is not None:
                    out["receipt"] = {"kind": row["kind"], "result": row["result"]}
                    if row["target_fact_id"] is not None:
                        out["receipt"]["target"] = _snapshot(row)
                        out["target_now"] = _state(conn, int(row["target_fact_id"]))
            else:
                target = int(item["target"])
                out = {"target": target, "state": _state(conn, target, digests=True)}
                if "compare" in item:
                    out["compare"] = _compare(conn, target, item["compare"], out["state"])
            items.append(out)
        return {**head, "items": items}
    finally:
        conn.close()


def _compare(conn, target: int, revision: dict, state: dict) -> str:
    """Is *revision* (another store's) what the target says (8.2)? With the target's own names: names are this store's.
    A target without a revision (forgotten, merged, unknown, unsettled) is `different` (8.8)."""
    _, own, keys = _fact_state(conn, target)
    key = _key(conn)
    if own is None or key is None:
        return "different"
    if fingerprint(key, revision, keys) == state["fingerprint"]:
        return "same"
    return "same_core" if core_fingerprint(key, revision) == core_fingerprint(key, own) else "different"


# -- export (7) --------------------------------------------------------------------------------------------------------

_AGREED_NOW = {"current": "current", "changed": "changed", "corrected": "corrected", "ended": "ended",
               "merged": "merged"}


def _approvals(conn, pair: str) -> dict[int, dict[str, set[str]]]:
    """{fact_id: {decision: {fingerprint}}} of the pair (5.2)."""
    out: dict[int, dict[str, set[str]]] = {}
    if _has_table(conn, "bridge_approvals"):
        for r in conn.execute("SELECT fact_id, fingerprint, decision FROM bridge_approvals WHERE pair = ?", (pair,)):
            out.setdefault(int(r[0]), {}).setdefault(r[2], set()).add(r[1])
    return out


def _rules(conn, pair: str) -> set[tuple[str, str]]:
    """{(kind, value_key)} of the pair for what this store sends (5.4)."""
    if not _has_table(conn, "bridge_rules"):
        return set()
    return {(r[0], r[1]) for r in conn.execute("SELECT kind, value_key FROM bridge_rules WHERE pair = ? AND "
                                               "direction = ?", (pair, DIRECTION))}


def _version_fingerprint(conn, key: bytes, row, live_keys: list[str]) -> str:
    """The fingerprint of one version of a fact's history (7.2, `history_since_agreed`): the current one with the
    fact's names; an ended one with none (4.1); a closed one with the names declared while it was current
    (version_names), as the revision it was then."""
    if row["status"] == "current":
        keys, status = live_keys, "current"
    elif row["status"] == "ended":
        keys, status = [], "ended"
    else:
        names = [r[0] for r in conn.execute("SELECT name FROM version_names WHERE version_id = ? AND name_key != ''",
                                            (row["version_id"],))] if _has_table(conn, "version_names") else []
        keys, status = _keys(names), "current"
    return fingerprint(key, {**_revision(row, []), "status": status}, keys)


def _holds_a_secret(revision: dict) -> bool:
    """Whether a text field of the revision holds a password, a key or a token by the screen of today (the origin too:
    the tools take three words there, another writer of the file may have put anything)."""
    return any(_secret_in(text) for text in (revision["content"], revision["tags"] or "", revision["category"],
                                             revision["origin"] or "",
                                             *revision["keywords"], *revision["entities"]))


def _export_fact(conn, key: bytes | None, fact_id: int, approvals: dict, rules: set, agreed: dict | None) -> dict:
    """One entry of `export` (7.2): the fact with its revision when it may be sent, or a status without text."""
    state, revision, keys = _fact_state(conn, fact_id, digests=True)
    status = state["status"]
    if status == "forgotten":
        return {"fact_id": fact_id, "status": "forgotten", "digests": state["digests"]}
    if status == "merged":
        return {"fact_id": fact_id, "status": "merged_into", **({"into": state["into"]} if "into" in state else {})}
    if revision is None or key is None:  # unknown, or unsettled (8.8)
        return {"fact_id": fact_id, "status": status if revision is None else "unsettled"}
    fp, core = fingerprint(key, revision, keys), core_fingerprint(key, revision)
    decided = approvals.get(fact_id, {})
    # the owner said no to the fact, not to one wording: any exclude decision of the pair (8.8)
    if decided.get("exclude") or ("exclude_category", revision["category"]) in rules \
            or any(("exclude_entity", k) in rules for k in keys):
        return {"fact_id": fact_id, "status": "excluded"}
    # The text leaves only when its own fingerprint is approved. An end of the agreed revision needs no approval of
    # its own (5.2) but travels without text: the orchestrator's word for the agreed core is no proof that the text
    # ever left, so the entry carries the dates instead (7.2, revision 3; review of F2, T-APR-12)
    approved = fp in decided.get("send", ())
    an_end = agreed is not None and revision["status"] == "ended" and core == agreed["agreed_core_fingerprint"]
    if not approved and not an_end and agreed is None:
        return {"fact_id": fact_id, "status": "changed_since_approval", "version_id": state["version_id"]}
    if not approved and not an_end and fp != agreed["agreed_fingerprint"]:
        return {"fact_id": fact_id, "status": "newer_unapproved", "version_id": state["version_id"]}
    entry = {"fact_id": fact_id, "status": revision["status"], "version_id": state["version_id"], "fingerprint": fp,
             "core_fingerprint": core, "digest": digest(key, revision["content"])}
    if approved and _holds_a_secret(revision):  # stored before the screen knew it, or by another writer: approving a batch
        # does not hand it over, and the receiver's screen would read it too late (7.2)
        entry = {"fact_id": fact_id, "status": "screened", "version_id": state["version_id"]}
    elif approved:
        entry["revision"] = revision
    elif an_end:
        entry |= {"valid_to": revision["valid_to"], "valid_to_exact": revision["valid_to_exact"]}
    if agreed is not None:
        then = conn.execute("SELECT status FROM fact_versions WHERE version_id = ? AND fact_id = ?",
                            (agreed["agreed_version"], fact_id)).fetchone()
        entry["agreed_now"] = _AGREED_NOW.get(then[0], "gone") if then is not None else "gone"
        entry["history_since_agreed"] = [
            {"version_id": int(r["version_id"]), "status": r["status"],
             "fingerprint": _version_fingerprint(conn, key, r, keys)}
            for r in conn.execute("SELECT * FROM fact_versions WHERE fact_id = ? AND version_id > ? ORDER BY "
                                  "version_id", (fact_id, agreed["agreed_version"]))]
    return entry


def export(path, request: dict) -> dict:
    """`export` (7), read-only: in ONE read transaction the facts asked for (`linked`, with their agreed state) and, with
    `candidates`, the facts approved for sending and not linked yet, with the approvals and rules of the same snapshot;
    a fact's text only when all three let it go (T-EXP-01). A receiving store is no source (`not_a_source`, 3.3,
    8.8); `purpose: promote` is holomem's inbox only (13). Raises Refusal for a request refused as a whole."""
    conn = open_read_only(path)
    try:
        conn.execute("BEGIN")  # one snapshot: facts, approvals, rules and tombstones (7.2)
        pair = request["pair"]
        head = _header(conn, pair)
        if request.get("store") != head["base_id"]:
            raise Refusal("wrong_store")
        if request.get("purpose") is not None or _meta(conn, f"bridge_role:{pair}") == "receiver":
            raise Refusal("not_a_source")
        key, approvals, rules = _key(conn), _approvals(conn, pair), _rules(conn, pair)
        facts, seen = [], set()
        for item in request["linked"]:
            fact_id = int(item["fact_id"])
            seen.add(fact_id)
            facts.append(_export_fact(conn, key, fact_id, approvals, rules, item))
        if request.get("candidates"):
            for fact_id in sorted(f for f, d in approvals.items() if d.get("send") and f not in seen):
                facts.append(_export_fact(conn, key, fact_id, approvals, rules, None))
        return {**head, "facts": facts}
    finally:
        conn.close()


# -- candidates and batches (5.1, phase F5) ------------------------------------------------------------------------------

BATCH_SIZE = 10  # facts of one topic in a queued batch (5.1): the dream counts them
REVIEW_SIZE = 50  # facts the owner's agent is shown at once to pick from (5.1, revision 4)
ANSWERS = ("all", "all_but", "none", "never")  # "all", "all but 3", "none", "never such" (5.1)


def candidate_batches(conn, pair: str) -> tuple[int, list[dict]]:
    """(how many facts wait, their batches) of a source store, read on *conn* in one snapshot: its current facts whose
    revision has no `send` approval of the pair, that no `exclude` decision and no rule of the pair covers (5.2, 5.4).
    Each batch holds at most BATCH_SIZE facts of one topic: the name most of the waiting facts share (when at least two
    share it), else the category. A batch is {"topic": (kind, value), "items": [[ordinal, address, fingerprint], …]}.
    The topic's value is the store's own (a name key, a category): for this side's tool, never for an answer that
    leaves the process (candidates). A store the bridge never identified has no addresses yet: no batches, the count
    only. The Hermes side keeps no link: a fact sent and changed since waits again, as its new revision needs its own
    approval (5.2, `newer_unapproved`)."""
    if _meta(conn, f"bridge_role:{pair}") == "receiver":
        raise Refusal("not_a_source")
    key = _key(conn)
    if key is None or not _has_table(conn, "facts"):
        return 0, []
    approvals, rules, waiting = _approvals(conn, pair), _rules(conn, pair), []
    for (fact_id,) in conn.execute("SELECT fact_id FROM facts ORDER BY fact_id").fetchall():
        state, revision, keys = _fact_state(conn, int(fact_id))
        if revision is None or state["status"] != "current":  # unsettled (8.8): nothing to approve yet
            continue
        decided, fp = approvals.get(int(fact_id), {}), fingerprint(key, revision, keys)
        if decided.get("exclude") or fp in decided.get("send", ()) \
                or ("exclude_category", revision["category"]) in rules \
                or any(("exclude_entity", k) in rules for k in keys):
            continue
        waiting.append((int(fact_id), fp, revision["category"], keys))
    base = _meta(conn, STORE_ID)
    if base is None:
        return len(waiting), []
    shared = Counter(k for _, _, _, keys in waiting for k in keys)
    groups: dict[tuple[str, str], list] = {}
    for fact_id, fp, category, keys in waiting:
        name = min(keys, key=lambda k: (-shared[k], k)) if keys else None
        topic = ("entity", name) if name is not None and shared[name] > 1 else ("category", category)
        groups.setdefault(topic, []).append((fact_id, fp))
    batches = []
    for topic, members in sorted(groups.items(), key=lambda g: (-len(g[1]), g[0])):
        for start in range(0, len(members), BATCH_SIZE):
            chunk = members[start:start + BATCH_SIZE]
            batches.append({"topic": topic, "items": [[n, f"{base}:{fact_id}", fp]
                                                      for n, (fact_id, fp) in enumerate(chunk, 1)]})
    return len(waiting), batches


def candidates(path, pair: str) -> dict:
    """`candidates` of a source store, read-only (2.7): the header, how many facts wait (`pending`) and their batches
    as addresses and fingerprints — what the dream queues (5.1, T-APR-09). No text, no name, no category: a batch says
    only whether its topic is a name or a category."""
    conn = open_read_only(path)
    try:
        conn.execute("BEGIN")  # one snapshot: facts, approvals and rules
        head = _header(conn, pair)
        pending, batches = candidate_batches(conn, pair)
        return {**head, "pair": pair, "pending": pending,
                "batches": [{"topic": b["topic"][0], "items": b["items"]} for b in batches]}
    finally:
        conn.close()


def _address(item, base: str) -> int | None:
    """The fact id of a stored batch item [ordinal, "base_id:fact_id", fingerprint] of this store, else None."""
    found = re.fullmatch(r"([0-9a-f]{32}):([0-9]+)", str(item[1]))
    return int(found.group(2)) if found and found.group(1) == base else None


# -- writing: the store's own write handlers, one transaction per operation ---------------------------------------------

class BridgeMixin:
    """The bridge half of MemoryStore. Expects the store's _conn, _tx, _lock, _one, _write, _meta, _set_meta, _now,
    require_history, settle_history, expecting and the history handlers (change_fact, correct_fact, revert_fact,
    forget_fact, _end) and reads (forgotten_match, past_version, merged_match)."""

    def bridge_store_id(self) -> str | None:
        """This store's base_id, or None while no `identify` reached it."""
        return self._meta(STORE_ID)

    def _bridge_tables(self) -> None:
        for sql in _SCHEMA:
            self._conn.execute(sql)
        if "purpose" not in {r[1] for r in self._conn.execute("PRAGMA table_info(bridge_batches)")}:
            # 0.48.0 made bridge_batches without the column of 5.1: added, its batches were all for sending
            self._conn.execute("ALTER TABLE bridge_batches ADD COLUMN purpose TEXT NOT NULL DEFAULT 'send'")

    def bridge_upgrade(self) -> None:
        """An identified store's bridge tables brought to this release. Only `identify` ran _bridge_tables, and the tool
        identified a store only while it had no identity: a store 0.48.0 identified kept `bridge_batches` without the
        `purpose` column of 5.1 until the PC's next sync, and every show and answer failed meanwhile (review of #216).
        A store the bridge never identified is left as it is."""
        if self._meta(STORE_ID) is None:
            return
        if "purpose" in {r[1] for r in self._conn.execute("PRAGMA table_info(bridge_batches)")}:
            return
        with self._tx():
            self._bridge_tables()

    def bridge_identify(self, pair: str, *, create: bool = False) -> dict:
        """`identify` (3.1): the tables, the triggers and the identity in one transaction (INSERT OR IGNORE: a repeat,
        or two first contacts at once, give the same base_id); no op_id, no receipt. *create*: the store receives for
        *pair* (meta `bridge_role:<pair>` = receiver, 8.8), only while it holds no fact (a store that holds approvals
        of the pair is its source, one with facts is an agent's own store): else Refusal bad_request, nothing written
        (T-ID-08; the endpoint also checks the path). Answers the header."""
        self.require_history()  # the triggers of forget sit on its tombstones
        with self._tx():
            self._bridge_tables()
            self._write("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (STORE_ID, secrets.token_hex(16)))
            if create and self._meta(f"bridge_role:{pair}") != "receiver":
                # 8.8: only a store that holds no fact yet becomes a receiver — never a source of the pair, never a
                # store the agent already keeps facts in (it would stop opening as one, T-ID-08)
                if self._one("SELECT 1 FROM bridge_approvals WHERE pair = ? LIMIT 1", (pair,)) \
                        or self._one("SELECT 1 FROM facts LIMIT 1") or self._one("SELECT 1 FROM fact_versions LIMIT 1"):
                    raise Refusal("bad_request")
                self._write("INSERT OR IGNORE INTO meta (key, value) VALUES (?, 'receiver')", (f"bridge_role:{pair}",))
            return _header(self._conn, pair)  # read in the same transaction: one state of the store

    # -- rows of approval (5): written by the dream of this side (phase F5); no tool or command yet ------------------

    def _bridge_source(self, pair: str) -> None:
        if self._meta(STORE_ID) is None:
            raise ValueError("the bridge has not identified this store yet")
        if self._meta(f"bridge_role:{pair}") == "receiver":
            raise ValueError("this store receives for the pair: it sends nothing (3.3)")

    def bridge_batch(self, pair: str, items, *, purpose: str = "send") -> str:
        """Record a batch as it is shown (5.1): *items* [[ordinal, "base_id:fact_id", "f1:…"], …]; its batch_id."""
        if purpose != "send":  # move is the holomem inbox's (13)
            raise ValueError("a batch of this side is for sending")
        batch = secrets.token_hex(16)
        with self._tx():
            self._bridge_source(pair)
            self._write("INSERT INTO bridge_batches (batch_id, pair, purpose, items, shown_at) VALUES (?, ?, ?, ?, ?)",
                        (batch, pair, purpose, json.dumps([list(i) for i in items]), self._now()))
        return batch

    def bridge_decide(self, pair: str, fact_id: int, fingerprint: str, *, decided_by: str, decision: str = "send",
                      batch_id: str | None = None) -> None:
        """The owner's answer on one revision (5.2): `send` lets it leave the store, `exclude` keeps it here. Never a
        confirmation of truth (2.5)."""
        if decision not in ("send", "exclude"):  # move is the holomem inbox's (13)
            raise ValueError("decision is send or exclude")
        with self._tx():
            self._bridge_source(pair)
            self._write("INSERT OR IGNORE INTO bridge_approvals (pair, fact_id, fingerprint, batch_id, decision, "
                        "decided_at, decided_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (pair, int(fact_id), fingerprint, batch_id, decision, self._now(), str(decided_by)))

    def bridge_rule(self, pair: str, kind: str, value: str, *, from_batch: str | None = None) -> str:
        """A rule of the pair for what this store sends (5.4): `exclude_entity` keeps the name's key, `exclude_category`
        the category, compared exactly. Returns the key stored."""
        if kind not in ("exclude_entity", "exclude_category"):
            raise ValueError("kind is exclude_entity or exclude_category")
        value_key = entity_key(value) if kind == "exclude_entity" else value
        if not value_key:
            raise ValueError("an empty rule excludes nothing")
        with self._tx():
            self._bridge_source(pair)
            self._write("INSERT OR IGNORE INTO bridge_rules (pair, direction, kind, value_key, added_at, from_batch) "
                        "VALUES (?, ?, ?, ?, ?, ?)", (pair, DIRECTION, kind, value_key, self._now(), from_batch))
        return value_key

    def bridge_show(self, pair: str, items) -> dict:
        """Show a queued batch (5.1): in one transaction each item [ordinal, "base_id:fact_id", "f1:…"] is read again,
        and only a fact that is still current with the queued fingerprint is shown — a fact forgotten, merged or ended
        while the batch waited drops out, and one changed since waits for a batch of its own (T-APR-09). The text is
        loaded here and nowhere before. What is shown is numbered 1… and recorded as the batch, items fixed; a batch of
        the pair shown before and still unanswered expires (one open question at a time, 5.1: open / resolved /
        expired), so its facts are what the next show offers again. Answers
        {"batch_id" (None when nothing is left to show), "first" (no batch of the pair was shown before: the owner is
        told where the text goes, 5.1), "items": [{"n", "address", "fingerprint", "content", "category", "entities"}],
        "dropped": how many queued items were not shown}."""
        with self._tx():
            self._bridge_source(pair)
            base, key = self._meta(STORE_ID), _key(self._conn)
            first = self._one("SELECT 1 FROM bridge_batches WHERE pair = ? LIMIT 1", (pair,)) is None
            shown, queued = [], list(items)
            for item in queued:
                fact_id = _address(item, base)
                if fact_id is None or key is None:
                    continue
                state, revision, keys = _fact_state(self._conn, fact_id)
                if revision is None or state["status"] != "current" or fingerprint(key, revision, keys) != item[2]:
                    continue
                shown.append({"n": len(shown) + 1, "address": f"{base}:{fact_id}", "fingerprint": item[2],
                              "content": revision["content"], "category": revision["category"],
                              "entities": revision["entities"]})
            if not shown:
                return {"batch_id": None, "first": first, "items": [], "dropped": len(queued)}
            batch = secrets.token_hex(16)
            # one question open at a time: a batch shown before and not answered expires, its facts wait again
            self._write("UPDATE bridge_batches SET state = 'expired' WHERE pair = ? AND purpose = 'send' AND "
                        "state = 'open'", (pair,))
            self._write("INSERT INTO bridge_batches (batch_id, pair, purpose, items, shown_at) VALUES (?, ?, 'send', ?, "
                        "?)", (batch, pair, json.dumps([[s["n"], s["address"], s["fingerprint"]] for s in shown]),
                               self._now()))
        return {"batch_id": batch, "first": first, "items": shown, "dropped": len(queued) - len(shown)}

    def bridge_resolve(self, pair: str, batch_id: str, answer: str, *, decided_by: str, but=(),
                       never: str | None = None, name: str | None = None) -> dict:
        """The owner's answer to a shown batch (5.1), resolved against its `items` as stored at showing, never against a
        batch built again (T-APR-02), in one transaction. *answer*: `all` (send every item), `all_but` (send all but the
        ordinals in *but*, which are excluded), `none` (exclude every item), `never` (a rule of the pair: *never* =
        `entity` or `category`, the topic every item still shown shares; *name* picks one when the items share several
        names). An item whose fingerprint now differs from the stored one is decided neither way: it is
        `changed_since_approval` and comes back as a new question (T-APR-03); a fact gone since (forgotten, merged,
        ended) is `gone`. Each decision names *decided_by*, the owner who answered; nothing here confirms a fact or
        touches its origin (2.5, T-APR-01). Raises Refusal(`bad_request`) for an answer the batch cannot take, and
        Refusal(`unknown_batch`) / `resolved` / `expired` for a batch that is not open. Answers ordinals and codes, and the
        rule's kind and key when one was added (the name the owner excluded, 14)."""
        if answer not in ANSWERS:
            raise Refusal("bad_request")
        with self._tx():
            self._bridge_source(pair)
            row = self._one("SELECT items, state FROM bridge_batches WHERE batch_id = ? AND pair = ? AND purpose = 'send'",
                            (str(batch_id), pair))
            if row is None:
                raise Refusal("unknown_batch")
            if row["state"] != "open":
                raise Refusal("expired" if row["state"] == "expired" else "resolved")
            items, base, key = json.loads(row["items"]), self._meta(STORE_ID), _key(self._conn)
            but = {int(n) for n in but}
            if (answer == "all_but") != bool(but) or not but <= {int(i[0]) for i in items}:
                raise Refusal("bad_request")  # "all but" without numbers, or numbers the batch does not have
            done = {"approved": [], "excluded": [], "changed_since_approval": [], "gone": [], "already_decided": []}
            decided = {(int(r["fact_id"]), r["fingerprint"]) for r in self._conn.execute(
                "SELECT fact_id, fingerprint FROM bridge_approvals WHERE pair = ? AND batch_id = ?",
                (pair, str(batch_id))).fetchall()}
            live = []  # (ordinal, fact_id, fingerprint, revision, keys) of the items as they were shown
            for ordinal, address, fp in items:
                fact_id = _address((ordinal, address, fp), base)
                state, revision, keys = _fact_state(self._conn, fact_id) if fact_id is not None else ({}, None, [])
                if (fact_id, fp) in decided:  # the agent kept it back while showing (5.1): the answer leaves it so
                    done["already_decided"].append(ordinal)
                elif revision is None or state["status"] != "current" or key is None:
                    done["gone"].append(ordinal)
                elif fingerprint(key, revision, keys) != fp:
                    done["changed_since_approval"].append(ordinal)
                else:
                    live.append((ordinal, fact_id, fp, revision, keys))
            rule = None
            if answer == "never":
                if never == "category":
                    values = {r["category"] for _, _, _, r, _ in live}
                    if name:  # a batch of several topics: the one the owner named, if a fact of it was shown
                        values = {name} & values
                elif never == "entity":
                    shared = set.intersection(*(set(k) for *_, k in live)) if live else set()
                    if name:
                        values = {entity_key(name)} & {k for *_, keys in live for k in keys}
                    else:
                        values = shared
                else:
                    raise Refusal("bad_request")
                if len(values) != 1:  # the items share no such topic, or several names and none was picked
                    raise Refusal("bad_request")
                rule = {"kind": f"exclude_{never}", "value": values.pop()}
                self._write("INSERT OR IGNORE INTO bridge_rules (pair, direction, kind, value_key, added_at, "
                            "from_batch) VALUES (?, ?, ?, ?, ?, ?)",
                            (pair, DIRECTION, rule["kind"], rule["value"], self._now(), str(batch_id)))
            else:
                for ordinal, fact_id, fp, _, _ in live:
                    decision = "send" if answer == "all" or (answer == "all_but" and ordinal not in but) else "exclude"
                    self._write("INSERT OR IGNORE INTO bridge_approvals (pair, fact_id, fingerprint, batch_id, "
                                "decision, decided_at, decided_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (pair, fact_id, fp, str(batch_id), decision, self._now(), str(decided_by)))
                    done["approved" if decision == "send" else "excluded"].append(ordinal)
            self._write("UPDATE bridge_batches SET state = 'resolved' WHERE batch_id = ?", (str(batch_id),))
        return {**done, **({"rule": rule} if rule else {})}

    def bridge_exclude(self, pair: str, batch_id: str, numbers, *, decided_by: str) -> dict:
        """The owner's agent keeps facts of a shown batch back on its own (5.1, revision 4): technical or unimportant
        ones are never put to the owner. Only `exclude` — nothing is ever sent this way — and in the same turn that
        showed the batch, which stays open for the owner's answer about the rest. An item changed or gone since showing
        is left undecided. Raises Refusal(`bad_request`) for no numbers or numbers the batch does not have, and
        `unknown_batch` / `resolved` / `expired` for a batch that is not open. Answers ordinals: `excluded`, the
        `left` the owner still decides, `changed_since_approval`, `gone`, and `already_sent` — a fact the pair already
        sent (a `send` approval of an earlier revision): an exclusion is of the whole fact and would freeze the PC's
        copy at its old revision without the owner's word, so it stays the owner's (5.1, T-APR-12d)."""
        numbers = {int(n) for n in numbers}
        with self._tx():
            self._bridge_source(pair)
            row = self._one("SELECT items, state FROM bridge_batches WHERE batch_id = ? AND pair = ? AND purpose = 'send'",
                            (str(batch_id), pair))
            if row is None:
                raise Refusal("unknown_batch")
            if row["state"] != "open":
                raise Refusal("expired" if row["state"] == "expired" else "resolved")
            items, base, key = json.loads(row["items"]), self._meta(STORE_ID), _key(self._conn)
            if not numbers or not numbers <= {int(i[0]) for i in items}:
                raise Refusal("bad_request")
            done = {"excluded": [], "changed_since_approval": [], "gone": [], "already_sent": []}
            sent = {int(r["fact_id"]) for r in self._conn.execute(
                "SELECT DISTINCT fact_id FROM bridge_approvals WHERE pair = ? AND decision = 'send'", (pair,)).fetchall()}
            for ordinal, address, fp in items:
                if int(ordinal) not in numbers:
                    continue
                fact_id = _address((ordinal, address, fp), base)
                state, revision, keys = _fact_state(self._conn, fact_id) if fact_id is not None else ({}, None, [])
                if fact_id in sent:
                    done["already_sent"].append(ordinal)
                elif revision is None or state["status"] != "current" or key is None:
                    done["gone"].append(ordinal)
                elif fingerprint(key, revision, keys) != fp:
                    done["changed_since_approval"].append(ordinal)
                else:
                    self._write("INSERT OR IGNORE INTO bridge_approvals (pair, fact_id, fingerprint, batch_id, "
                                "decision, decided_at, decided_by) VALUES (?, ?, ?, ?, 'exclude', ?, ?)",
                                (pair, fact_id, fp, str(batch_id), self._now(), str(decided_by)))
                    done["excluded"].append(ordinal)
            decided = {(int(r["fact_id"]), r["fingerprint"]) for r in self._conn.execute(
                "SELECT fact_id, fingerprint FROM bridge_approvals WHERE pair = ? AND batch_id = ?",
                (pair, str(batch_id))).fetchall()}
            done["left"] = [o for o, address, fp in items if (_address((o, address, fp), base), fp) not in decided]
        return done

    def bridge_undo(self, pair: str, batch_id: str, numbers=()) -> dict:
        """The owner takes back what an answer kept here (5.2: a decision may be withdrawn): with *numbers*, the
        `exclude` decisions of those items only; without, all of the batch's and the rule its "never such" added, in
        one transaction, so its facts wait again and are asked anew. Its `send` approvals stay (withdrawing one stops
        new revisions only, T-APR-05; not this action's). Raises Refusal(`unknown_batch`) for a batch of another pair
        or none, `bad_request` for numbers the batch does not have. Answers counts."""
        numbers = {int(n) for n in numbers}
        with self._tx():
            self._bridge_source(pair)
            row = self._one("SELECT items FROM bridge_batches WHERE batch_id = ? AND pair = ? AND purpose = 'send'",
                            (str(batch_id), pair))
            if row is None:
                raise Refusal("unknown_batch")
            if not numbers:
                kept = self._write("DELETE FROM bridge_approvals WHERE pair = ? AND batch_id = ? AND decision = "
                                   "'exclude'", (pair, str(batch_id))).rowcount
                rules = self._write("DELETE FROM bridge_rules WHERE pair = ? AND direction = ? AND from_batch = ?",
                                    (pair, DIRECTION, str(batch_id))).rowcount
                return {"excluded_lifted": kept, "rules_lifted": rules}
            items, base = json.loads(row["items"]), self._meta(STORE_ID)
            if not numbers <= {int(i[0]) for i in items}:
                raise Refusal("bad_request")
            kept = 0
            for ordinal, address, fp in items:
                fact_id = _address((ordinal, address, fp), base)
                if int(ordinal) in numbers and fact_id is not None:
                    kept += self._write("DELETE FROM bridge_approvals WHERE pair = ? AND batch_id = ? AND decision = "
                                        "'exclude' AND fact_id = ? AND fingerprint = ?",
                                        (pair, str(batch_id), fact_id, fp)).rowcount
        return {"excluded_lifted": kept, "rules_lifted": 0}

    # -- apply (8.3) -----------------------------------------------------------------------------------------------

    def bridge_apply(self, request: dict) -> dict:
        """`apply` (8.3): each operation in its own write transaction, its receipt (refusals too) in the same one.
        Answers codes, ids and hashes, never text. A forget's file rewrite runs once its transaction is committed."""
        pair = request["pair"]
        if self._meta(STORE_ID) == request["dst_base"] and self._meta(f"bridge_role:{pair}") != "receiver" \
                and any(op["kind"] not in _TO_A_SOURCE for op in request["ops"]):
            raise Refusal("not_a_receiver")  # 8.8: facts land only in the store meant for them (T-ID-08)
        results = []
        for op in request["ops"]:
            try:
                result = self._bridge_op(op, request)
            except _Rejected:  # rolled back with its transaction: no receipt; the next operations still run
                result = {"op_id": op["op_id"], "result": "bad_request"}
            if result["result"] == "forgotten":
                result["scrub"] = "done" if self.scrub() else "pending"
            results.append(result)
        with self._lock:  # the header in one read transaction: another process may write between its queries
            self._conn.execute("BEGIN")
            try:
                head = _header(self._conn, request["pair"])
            finally:
                self._conn.execute("COMMIT")
        return {k: head[k] for k in ("protocol", "side", "base_id", "epoch", "generation")} | {"results": results}

    def _bridge_op(self, op: dict, request: dict) -> dict:
        pair, kind, oid = request["pair"], op["kind"], op["op_id"]
        if kind not in KINDS:
            raise ValueError(f"bridge operation {kind!r} is not supported by this release")
        self.require_history()
        with self._tx():
            # 8.3, in this order: the store, a repeat, the generation, the epoch (begin_run: 10.2)
            base = self._meta(STORE_ID)
            if base is None or base != request["dst_base"]:
                return {"op_id": oid, "result": "wrong_store"}
            then = _receipt(self._conn, oid)
            if then is not None:
                return _repeat(self._conn, then)
            generation, epoch = _counter(self._conn, "generation", pair), _counter(self._conn, "epoch", pair)
            if kind == "begin_run":
                return self._bridge_begin_run(op, request, base, generation, epoch)
            if int(request["generation"]) != generation:
                return {"op_id": oid, "result": "wrong_generation"}
            if int(request["epoch"]) != epoch:
                return {"op_id": oid, "result": "epoch_mismatch", "epoch": epoch}
            # Only now, allowed to write, in the operation's own transaction: what every write does first (a fact
            # another program changed in place gets its version). Another store, a repeat or a refused run are not
            # written to at all (3.1, 8.3, 8.5; review of PR #212).
            self.settle_history()
            src = _SRC.fullmatch(str(op.get("src") or ""))
            if src is None:
                raise ValueError("src must be base_id:fact_id@version_id")
            extra: dict = {}
            try:
                if kind == "add":
                    result, target, before = self._bridge_add(op["revision"], oid, request["src_side"])
                elif kind == "link":
                    result, target, before = self._bridge_link(op)
                elif kind == "end":
                    result, target, before = self._bridge_end(op)
                elif kind == "revert":
                    result, target, before = self._bridge_revert(op)
                elif kind == "forget":
                    result, target, before, extra = self._bridge_forget(op)
                else:
                    result, target, before = self._bridge_change(op, oid, request["src_side"])
            except DateRefused:  # the store refused a date (8.8: future, an end before the start, a start not
                raise _Rejected() from None  # after the version it follows); any other ValueError is a fault
            state = _state(self._conn, target) if target is not None else None
            # the target as the operation left it, a refusal's too (8.4, 8.8); a receipt whose target is gone says so
            flags = "target_forgotten" if state is not None and state["status"] == "forgotten" else ""
            self._bridge_receipt(oid, request, kind, base, src.group(1), int(src.group(2)), int(src.group(3)),
                                 target, before, state, result, flags)
            return {"op_id": oid, "result": result, **({"target": state} if state is not None else {}), **extra}

    def _bridge_begin_run(self, op: dict, request: dict, base: str, generation: int, epoch: int) -> dict:
        """10.2 after the repeat: generation, last operation, epoch; then the epoch goes up by one."""
        oid, pair, asked = op["op_id"], request["pair"], int(request["generation"])
        if asked < generation:
            return {"op_id": oid, "result": "wrong_generation"}
        last = _receipt(self._conn, op["last_op"]) if op.get("last_op") is not None else None
        if op.get("last_op") is not None and (last is None or last["pair"] != pair):  # this pair's, in this store
            return {"op_id": oid, "result": "rolled_back"}
        if int(op["expect_epoch"]) != epoch:
            return {"op_id": oid, "result": "epoch_mismatch", "epoch": epoch}
        self._set_meta(f"bridge_epoch:{pair}", str(epoch + 1))
        self._set_meta(f"bridge_generation:{pair}", str(asked))
        self._bridge_receipt(oid, request, "begin_run", base, base, None, None, None, None, None, "epoch")
        return {"op_id": oid, "result": "epoch", "epoch": epoch + 1, "generation": asked}

    def _bridge_receipt(self, oid, request, kind, base, src_base, src_fact, src_version, target, before, after,
                        result, flags: str = "") -> None:
        row = {"op_id": oid, "pair": request["pair"], "generation": int(request["generation"]), "kind": kind,
               "src_side": request["src_side"], "src_base": src_base, "src_fact_id": src_fact,
               "src_version_id": src_version, "dst_base": base, "target_fact_id": target,
               "target_version_before": before, "target_version_after": (after or {}).get("version_id"),
               "target_fp_after": (after or {}).get("fingerprint"), "target_status_after": (after or {}).get("status"),
               "target_digest_after": (after or {}).get("digest"),
               "target_group_after": json.dumps(after["group"]) if after and "group" in after else None,
               "peer": None, "result": result, "flags": flags, "at": self._now()}
        self._write(f"INSERT INTO bridge_receipts ({', '.join(_RECEIPT_COLUMNS)}) VALUES "
                    f"({', '.join('?' * len(_RECEIPT_COLUMNS))})", [row[c] for c in _RECEIPT_COLUMNS])

    # -- the guards of the operations, inside their transaction ------------------------------------------------------

    @staticmethod
    def _bridge_screen(content: str | None, revision: dict | None) -> bool:
        """Does the agent's own write screen refuse the text or its labels? The reason is never given (2.3)."""
        from . import HolographicMemoryProvider, _write_problem  # loaded with the package
        if content is not None and _write_problem(content, (revision or {}).get("origin") in ("said", "confirmed")):
            return True
        if revision is None:
            return False
        return bool(HolographicMemoryProvider._label_problem(
            {"category": revision.get("category"), "tags": revision.get("tags"), "keywords": revision.get("keywords")}))

    def _bridge_expected(self, target: int, expect: dict, *, bring_back: bool = False, resume: bool = False) -> bool:
        """Is the target as `expect` says (8.6)? Its fact, its version id through the plugin's own expecting (with
        *resume*), and its fingerprint and status beside it (the fingerprint covers the dates)."""
        state = _state(self._conn, target)
        if int(expect["fact_id"]) != target or any(state.get(k) != expect.get(k) for k in ("version_id", "fingerprint",
                                                                                            "status")):
            return False
        try:
            with self.expecting({target: expect["version_id"]}, bring_back=target if bring_back else None,
                                resume=resume):
                pass
        except (ChangedSince, EndedSince):
            return False
        return True

    def _bridge_text_refusal(self, content: str, target: int | None, restore_of: int | None) -> str | None:
        """What refuses *content* as the target's new text (8.3), in the order of the table: a tombstone, a closed
        version of another fact (and a `restore_of` that is not a version of the target with this text), another
        current fact that says it, a merged copy's text."""
        if self.forgotten_match(content) is not None:
            return "forgotten_here"
        if restore_of is not None and not self._one("SELECT 1 FROM fact_versions WHERE version_id = ? AND fact_id = ? "
                                                    "AND content = ?", (restore_of, target, content)):
            return "past_version_here"  # T-APL-03
        marks = ",".join("?" * len(_PAST))
        if self._one(f"SELECT 1 FROM fact_versions WHERE content = ? AND status IN ({marks}) AND fact_id != ?",
                     (content, *_PAST, target)):
            return "past_version_here"
        if self._one("SELECT 1 FROM facts WHERE content = ? AND fact_id != ?", (content, target)):
            return "exists"  # the plugin's own change would end the target instead
        merged = self.merged_match(content)
        if merged is not None and merged["fact_id"] != target:
            return "merged_here"
        return None

    def _bridge_add(self, revision: dict, oid: str, src_side: str) -> tuple[str, int | None, int | None]:
        """`add` inside the operation's transaction (8.3): (code, target, its version before). The guards of the
        agent's own add refuse rather than hint, in the order of the table; nothing is confirmed (2.5) and no name is
        added to a fact already here."""
        status = revision.get("status", "current")
        if status not in ("current", "ended"):
            raise _Rejected()  # a revision is current or ended
        if status == "ended":  # it arrives ended, with its end: a request without a usable one writes nothing
            start = parse_day(revision.get("valid_from"), field="valid_from", today=self._today())
            end = parse_day(revision.get("valid_to"), field="valid_to", today=self._today())
            if end is None or (start is not None and end < start):  # ended on the day it began: accepted (8.8)
                raise DateRefused("an ended revision needs a valid_to not before its valid_from")
        content = (revision["content"] or "").strip()
        origin = revision.get("origin") or None
        held = self._one("SELECT fact_id FROM facts WHERE content = ?", (content,))
        if held is not None:  # with its state, so the orchestrator knows what to link
            fact_id = int(held["fact_id"])
            return "exists", fact_id, _state(self._conn, fact_id).get("version_id")
        if self.forgotten_match(content) is not None:
            return "forgotten_here", None, None
        if self.past_version(content, statuses=_PAST) is not None:
            return "past_version_here", None, None
        if self.merged_match(content) is not None:
            return "merged_here", None, None
        if self._bridge_screen(content, revision):
            return "screened", None, None  # the screen's reason may quote the text: never in an answer (2.3)
        source = {"via": "bridge", "platform": src_side, "session_id": oid, "origin": origin}
        fact_id, _ = self.add_fact_status(
            content, category=revision.get("category") or "general",
            tags=join_tags(revision.get("tags") or "", list(revision.get("keywords") or [])),
            trust=self.start_trust(origin), entities=revision.get("entities") or (),
            valid_from=revision.get("valid_from"), source=source)
        if status == "ended":
            self._bridge_close(fact_id, revision)
        return "added", fact_id, None

    def _bridge_close(self, fact_id: int, revision: dict) -> None:
        """End *fact_id* as the revision ended (`add` or a change of an ended revision, 8.8)."""
        end = parse_day(revision.get("valid_to"), field="valid_to", today=self._today())
        cur = self._current_version(fact_id)
        if cur["valid_from"] and end < cur["valid_from"]:  # the start kept here when the revision's is unknown
            raise DateRefused("valid_to is before the target's start")
        self._end(self._one("SELECT * FROM facts WHERE fact_id = ?", (fact_id,)), cur, end,
                  bool(revision.get("valid_to_exact", True)))

    def _bridge_link(self, op: dict) -> tuple[str, int, int | None]:
        """`link` (8.3): names `target`, a fact here, as the copy; writes nothing but the receipt. The target must be
        as `expect` says (version id, fingerprint, status: 8.6), then say exactly the revision's text."""
        target, expect = int(op["target"]), op["expect"]
        state = _state(self._conn, target)
        before = state.get("version_id")
        # the whole expect first (8.6): a forgotten or merged target is not in it either
        if int(expect["fact_id"]) != target or any(state.get(k) != expect.get(k) for k in ("version_id", "fingerprint",
                                                                                            "status")):
            return "changed_since", target, before
        _, own, _ = _fact_state(self._conn, target)
        if own["content"] != op["revision"]["content"]:  # exactly, as stored (4.2)
            return "not_same_text", target, before
        return "linked", target, before

    def _bridge_change(self, op: dict, oid: str, src_side: str) -> tuple[str, int, int | None]:
        """`change`, `correct` and `resume` (8.3) through the plugin's own change_fact / correct_fact: a new version of
        the target (closing the old one as changed or corrected), or of an ended target (resume). A revision with the
        target's own text changes its category, tags, keywords and names in place (4.1: they change without a new
        version). A revision that arrives ended is ended with its own end, as `add` does (8.8)."""
        kind, target, revision = op["kind"], int(op["target"]), op["revision"]
        before = _state(self._conn, target).get("version_id")
        if not self._bridge_expected(target, op["expect"], bring_back=kind != "correct", resume=kind == "resume"):
            return "changed_since", target, before
        content = revision["content"].strip()
        _, own, _ = _fact_state(self._conn, target)
        same = own["content"] == content
        refused = None if same else self._bridge_text_refusal(content, target, op.get("restore_of"))
        if refused is None and self._bridge_screen(None if same else content, revision):
            refused = "screened"
        if refused is not None:
            return refused, target, before
        tags = join_tags(revision["tags"], list(revision["keywords"]))
        names = list(revision.get("entities") or ())
        source = {"via": "bridge", "platform": src_side, "session_id": oid, "origin": revision.get("origin") or None}
        if same and kind != "resume":  # nothing to version: the labels change in place (update_fact)
            # the same text from another start: the plugin's own way is a correction of the date (change_fact refuses
            # its own text); a change too, or it answered `changed` and the copies differed by the date (review of F2)
            if (revision.get("valid_from") or None) != own["valid_from"]:
                self.correct_fact(target, None, valid_from=revision.get("valid_from"), entities=names, source=source,
                                  tags=tags)
            self.update_fact(target, tags=tags, category=revision["category"], entities=names)
        elif kind == "correct":
            self.correct_fact(target, content, valid_from=revision.get("valid_from"), entities=names, source=source,
                              tags=tags)
            if revision["category"] != own["category"]:
                self.update_fact(target, category=revision["category"], touch=False)
        else:  # change, and resume (change_fact of an ended fact resumes it)
            self.change_fact(target, content, valid_from=revision.get("valid_from"), category=revision["category"],
                             tags=tags, entities=names, source=source)
        if revision["status"] == "ended":
            self._bridge_close(target, revision)
        return {"change": "changed", "correct": "corrected", "resume": "resumed"}[kind], target, before

    def _bridge_end(self, op: dict) -> tuple[str, int, int | None]:
        """`end` (8.3): close the target as ended with the source's end. The target already ended at the version the
        link agreed (`end` keeps the head's id) is `already`; otherwise it must be as `expect` says."""
        target, expect = int(op["target"]), op["expect"]
        state = _state(self._conn, target)
        before = state.get("version_id")
        if state["status"] == "ended" and state.get("version_id") == expect["version_id"]:
            return "already", target, before
        if not self._bridge_expected(target, expect):
            return "changed_since", target, before
        end = parse_day(op["valid_to"], field="valid_to", today=self._today())
        cur = self._current_version(target)
        if cur["valid_from"] and end < cur["valid_from"]:
            raise DateRefused("valid_to is before the target's start")
        self._end(self._one("SELECT * FROM facts WHERE fact_id = ?", (target,)), cur, end, bool(op["valid_to_exact"]))
        return "ended", target, before

    def _bridge_revert(self, op: dict) -> tuple[str, int, int | None]:
        """`revert` (8.3): the target's own revert_fact, when the version it would make current is `restore_of`."""
        target, expect = int(op["target"]), op["expect"]
        before = _state(self._conn, target).get("version_id")
        if not self._bridge_expected(target, expect, bring_back=True, resume=expect["status"] == "ended"):
            return "changed_since", target, before
        if self._one("SELECT 1 FROM facts WHERE fact_id = ?", (target,)) is None:  # undo an end: the head again
            back = self._head_version(target)
        else:
            back = self._version(self._current_version(target)["supersedes"])
        if back is None or int(back["version_id"]) != int(op["restore_of"]):
            return "changed_since", target, before
        if back["status"] != "ended" or self._one("SELECT 1 FROM facts WHERE fact_id = ?", (target,)) is None:
            text = back["content"]  # what becomes current again (undoing a resume ends the fact: no text comes back)
            if self.forgotten_match(text) is not None:  # said again here as another fact, and forgotten
                return "forgotten_here", target, before
            if self._one("SELECT 1 FROM facts WHERE content = ? AND fact_id != ?", (text, target)) \
                    or self._merged_head(text, target):
                return "exists", target, before
            if self._bridge_screen(text, {"origin": back["src_origin"]}):  # the person's own words as when they came
                return "screened", target, before
        from . import _write_problem
        self.revert_fact(target, screen=_write_problem)
        return "reverted", target, before

    def _bridge_forget(self, op: dict) -> tuple[str, int, int | None, dict]:
        """`forget` (12.2) through the plugin's own forget_fact. The target must be the fact the link carried (a version
        with `identity.version_id` whose text has `identity.digest`), not a merged copy, with exactly `expect_group`
        merged into it. Its current version is not checked: a forget wins over an edit (T-FGT-10). A keep takes its
        copies with it (`merged_copies`). A target gone already: `already` when its tombstone knows the digest."""
        target, identity = int(op["target"]), op["identity"]
        state = _state(self._conn, target, digests=True)
        before = state.get("version_id")
        if state["status"] in ("forgotten", "unknown"):
            if identity["digest"] in state.get("digests", ()):
                return "already", target, before, {}
            return "not_same_fact", target, before, {}  # neither its versions nor its tombstone: not the fact (8.8)
        held = self._one("SELECT content FROM fact_versions WHERE version_id = ? AND fact_id = ?",
                         (identity["version_id"], target))
        if held is None or self.digest(held["content"]) != identity["digest"]:
            return "not_same_fact", target, before, {}
        if state["status"] == "merged":
            return "target_merged", target, before, {}
        if sorted(int(i) for i in op["expect_group"]) != state["group"]:
            return "group_changed", target, before, {}
        gone = self.forget_fact(target)
        return "forgotten", target, before, {"merged_copies": gone.get("merged_copies", [])}

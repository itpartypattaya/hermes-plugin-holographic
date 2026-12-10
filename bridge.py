"""The store's part of the fact bridge `bridge/1` (docs/bridge.md, revision 2), phase F1: the store's identity and the
first contact (`identify`, 3.1), the tables the bridge adds (3.4), the read-only `lookup` (8.2), and `apply` (8.3) for
`begin_run` (10.2), `add` and `link`, each with its receipt (8.4) and its repeat (8.5); the bridge source of a write
(T-APL-08); fingerprints, digests and op_ids (4.2, 4.3, 8.5). The endpoint that reads requests from stdin (6) and the
other kinds come with phase F2.

Nothing here holds fact text: receipts, approvals, batches and rules carry ids, codes and keyed hashes only (14). A
store the bridge never wrote has none of the tables and no identity, and the read paths (`check`, `lookup`) open it
read-only without DDL (2.7); an older release ignores the tables (2.6)."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from pathlib import Path

from .entity_names import entity_key
from .history import normalize, parse_day
from .text import _join_tags, _keywords, _split_tags

PROTOCOL, SIDE = "bridge/1", "hermes"
STORE_ID = "bridge_store_id"  # meta key: 32 lowercase hex characters from a CSPRNG, written once by `identify` (3.1)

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


def _fact_state(conn, fact_id: int, digests: bool = False) -> tuple[dict, dict | None, list[str]]:
    """(state without hashes, the head version's revision or None, its entity keys) of *fact_id* here; *digests*: a
    forgotten fact's tombstone digests too (what `lookup` of a target gives)."""
    head = None
    if _has_table(conn, "fact_versions"):  # the newest version that is not a correction (history._head_version)
        head = conn.execute("SELECT * FROM fact_versions WHERE fact_id = ? AND status != 'corrected' ORDER BY seq DESC "
                            "LIMIT 1", (fact_id,)).fetchone()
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
    # the names linked to the fact (4.1); an ended fact has none left (its end removed the links), as on holomem
    names = [r[0] for r in conn.execute(
        "SELECT e.name FROM entities e JOIN fact_entities fe ON fe.entity_id = e.entity_id WHERE fe.fact_id = ?",
        (fact_id,))]
    tags, keywords = _split_tags(head["tags"])
    revision = {"content": head["content"], "category": head["category"] or "general", "tags": tags,
                "keywords": keywords, "entities": names,
                "origin": head["src_origin"] if "src_origin" in head.keys() else None,
                "valid_from": head["valid_from"], "valid_to": head["valid_to"],
                "valid_to_exact": bool(head["valid_to_exact"]), "status": head["status"]}
    group = [r[0] for r in conn.execute("SELECT from_fact_id FROM fact_merges WHERE into_fact_id = ? ORDER BY "
                                        "from_fact_id", (fact_id,))] if merges else []
    return ({"fact_id": fact_id, "version_id": int(head["version_id"]), "status": head["status"], "group": group},
            revision, sorted({entity_key(n) for n in names} - {""}))


def _state(conn, fact_id: int, digests: bool = False) -> dict:
    """A fact's state for an answer (8.2): status, version id, fingerprint, digest and merge group of its head;
    `merged` with `into`, `forgotten` (with its tombstone digests when asked), or `unknown`."""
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
    the store's epoch and generation now."""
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
    `{"target", "compare": revision}` (`same`, `same_core` or `different`, judged by this store's own keys)."""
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
    """Is *revision* (another store's) what the target says (8.2)? With the target's own names: names are this store's."""
    _, own, keys = _fact_state(conn, target)
    key = _key(conn)
    if own is None or key is None:
        return "different"
    if fingerprint(key, revision, keys) == state["fingerprint"]:
        return "same"
    return "same_core" if core_fingerprint(key, revision) == core_fingerprint(key, own) else "different"


# -- writing: the store's own write handlers, one transaction per operation ---------------------------------------------

class BridgeMixin:
    """The bridge half of MemoryStore. Expects the store's _conn, _tx, _lock, _one, _write, _meta, _set_meta, _now,
    require_history, _reconcile_history and the history reads (forgotten_match, past_version, merged_match)."""

    def bridge_store_id(self) -> str | None:
        """This store's base_id, or None while no `identify` reached it."""
        return self._meta(STORE_ID)

    def bridge_identify(self, pair: str) -> dict:
        """`identify` (3.1): the tables, the triggers and the identity in one transaction (INSERT OR IGNORE: a repeat,
        or two first contacts at once, give the same base_id); no op_id, no receipt. Answers the header."""
        self.require_history()  # the triggers of forget sit on its tombstones
        with self._tx():
            for sql in _SCHEMA:
                self._conn.execute(sql)
            self._write("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (STORE_ID, secrets.token_hex(16)))
            return _header(self._conn, pair)  # read in the same transaction: one state of the store

    def bridge_apply(self, request: dict) -> dict:
        """`apply` (8.3) for the kinds of F1 (`begin_run`, `add`, `link`): each operation in its own write transaction,
        its receipt (refusals too) in the same one. Answers codes, ids and hashes, never text."""
        results = [self._bridge_op(op, request) for op in request["ops"]]
        with self._lock:  # the header in one read transaction: another process may write between its queries
            self._conn.execute("BEGIN")
            try:
                head = _header(self._conn, request["pair"])
            finally:
                self._conn.execute("COMMIT")
        return {k: head[k] for k in ("protocol", "side", "base_id", "epoch", "generation")} | {"results": results}

    def _bridge_op(self, op: dict, request: dict) -> dict:
        pair, kind, oid = request["pair"], op["kind"], op["op_id"]
        if kind not in ("begin_run", "add", "link"):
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
            if kind == "add":
                result, target, before = self._bridge_add(op["revision"], oid, request["src_side"])
            else:
                result, target, before = self._bridge_link(op)
            state = _state(self._conn, target) if target is not None else None
            after = state  # the target as the operation left it, a refusal's too (8.4)
            self._bridge_receipt(oid, request, kind, base, src.group(1), int(src.group(2)), int(src.group(3)),
                                 target, before, after, result)
            return {"op_id": oid, "result": result, **({"target": state} if state is not None else {})}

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
                        result) -> None:
        row = {"op_id": oid, "pair": request["pair"], "generation": int(request["generation"]), "kind": kind,
               "src_side": request["src_side"], "src_base": src_base, "src_fact_id": src_fact,
               "src_version_id": src_version, "dst_base": base, "target_fact_id": target,
               "target_version_before": before, "target_version_after": (after or {}).get("version_id"),
               "target_fp_after": (after or {}).get("fingerprint"), "target_status_after": (after or {}).get("status"),
               "target_digest_after": (after or {}).get("digest"),
               "target_group_after": json.dumps(after["group"]) if after and "group" in after else None,
               "peer": None, "result": result, "flags": "", "at": self._now()}
        self._write(f"INSERT INTO bridge_receipts ({', '.join(_RECEIPT_COLUMNS)}) VALUES "
                    f"({', '.join('?' * len(_RECEIPT_COLUMNS))})", [row[c] for c in _RECEIPT_COLUMNS])

    def _bridge_add(self, revision: dict, oid: str, src_side: str) -> tuple[str, int | None, int | None]:
        """`add` inside the operation's transaction (8.3): (code, target, its version before). The guards of the
        agent's own add refuse rather than hint, in the order of the table; nothing is confirmed (2.5) and no name is
        added to a fact already here."""
        status = revision.get("status", "current")
        if status not in ("current", "ended"):
            raise ValueError("a revision is current or ended")
        if status == "ended":  # it arrives ended, with its end: a request without a usable one writes nothing
            start = parse_day(revision.get("valid_from"), field="valid_from", today=self._today())
            end = parse_day(revision.get("valid_to"), field="valid_to", today=self._today())
            exact = bool(revision.get("valid_to_exact", True))
            if end is None or (start is not None and (end < start or (end == start and exact))):  # as end_fact allows
                raise ValueError("an ended revision needs a valid_to after its valid_from")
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
        from . import HolographicMemoryProvider, _write_problem  # the agent's own add screens; loaded with the package
        labels = {k: revision.get(k) for k in ("category", "tags", "keywords")}
        if _write_problem(content, origin in ("said", "confirmed")) or HolographicMemoryProvider._label_problem(labels):
            return "screened", None, None  # the screen's reason may quote the text: never in an answer (2.3)
        source = {"via": "bridge", "platform": src_side, "session_id": oid, "origin": origin}
        fact_id, _ = self.add_fact_status(
            content, category=revision.get("category") or "general",
            tags=_join_tags(revision.get("tags") or "", _keywords(revision.get("keywords") or [])),
            trust=self.start_trust(origin), entities=revision.get("entities") or (),
            valid_from=revision.get("valid_from"), source=source)
        if status == "ended":
            fact = self._one("SELECT * FROM facts WHERE fact_id = ?", (fact_id,))
            self._end(fact, self._current_version(fact_id), end, bool(revision.get("valid_to_exact", True)))
        return "added", fact_id, None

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

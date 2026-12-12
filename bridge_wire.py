"""The endpoint of the fact bridge `bridge/1` (docs/bridge.md 6.1, 6.2): one request as bytes in, one answer as bytes out,
and the exit code. The launcher (bridge_endpoint) reads stdin and writes stdout; this module never touches either, so
the same code answers in a test.

The request is checked in the order of the table of 6.1 — bytes and JSON, `protocol`, unknown keys at every level,
unknown `op` or `kind`, missing or wrong fields — and the first failure is the answer, with nothing written and no part
of the input echoed. Then the store is checked before it is opened for writing (Hermes runs DDL on open): a missing file
is `no_store` (only `identify` with `create: true` creates one), a history newer than this release knows is
`store_too_new` (T-WIRE-04). An exception inside is `internal_error`: the code only, never its message."""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path

from . import bridge
from .history import HISTORY_SCHEMA_VERSION, HistoryTooNew

MAX_REQUEST = 8 * 1024 * 1024  # bytes (6.1)
OK, REFUSED, UNUSABLE = 0, 2, 3  # exit codes (6.1)

_HEX32, _HEX64 = re.compile(r"[0-9a-f]{32}"), re.compile(r"[0-9a-f]{64}")
_PAIR = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")  # 8.8
_KEYWORD = re.compile(r"[^,\r\n\s](?:[^,\r\n]*[^,\r\n\s])?")  # non-empty, no comma, line break or edge space
_OP_ID, _FP, _CORE = re.compile(r"op1:[0-9a-f]{64}"), re.compile(r"f1:[0-9a-f]{64}"), re.compile(r"c1:[0-9a-f]{64}")

_HEADERS = {
    "identify": ({"protocol", "op", "pair"}, {"create"}),
    "lookup": ({"protocol", "op", "pair", "store", "items"}, {"generation"}),
    "export": ({"protocol", "op", "pair", "store", "linked"}, {"generation", "candidates", "purpose"}),
    "apply": ({"protocol", "op", "pair", "generation", "epoch", "src_side", "dst_base", "ops"}, set()),
}
_WRITE = {"op_id", "kind", "src", "src_fingerprint"}
_OPS = {  # kind: (required, optional) fields (8.3)
    "begin_run": ({"op_id", "kind", "expect_epoch", "last_op"}, set()),
    "add": (_WRITE | {"revision"}, set()),
    "link": (_WRITE | {"revision", "target", "expect"}, set()),
    "change": (_WRITE | {"revision", "target", "expect"}, {"restore_of"}),
    "correct": (_WRITE | {"revision", "target", "expect"}, {"restore_of"}),
    "resume": (_WRITE | {"revision", "target", "expect"}, {"restore_of"}),
    "end": (_WRITE | {"target", "expect", "valid_to", "valid_to_exact"}, set()),
    "revert": (_WRITE | {"target", "expect", "restore_of"}, set()),
    "forget": (_WRITE | {"target", "identity", "expect_group"}, set()),
}
_PROMOTE = {"promote_add": {"revision"}, "promote_bind": {"target", "expect", "main", "main_op"},
            "promote_clear": {"target", "expect", "bind_op"}}  # holomem's (13): this side refuses them, unknown_op
_ANY_OP = set().union(*(r | o for r, o in _OPS.values()), *_PROMOTE.values(), _WRITE)
_ANY_HEADER = set().union(*(r | o for r, o in _HEADERS.values()))
_REVISION = {"content", "category", "tags", "keywords", "entities", "origin", "valid_from", "valid_to",
             "valid_to_exact", "status"}
_EXPECT = {"fact_id", "version_id", "fingerprint", "status"}
_IDENTITY = {"version_id", "digest"}
_LINKED = {"fact_id", "agreed_version", "agreed_fingerprint", "agreed_core_fingerprint"}
_ITEM = {"op_id", "target", "compare"}


class _Bad(Exception):
    def __init__(self, code: str, exit_code: int = REFUSED):
        super().__init__(code)
        self.code, self.exit_code = code, exit_code


def error(code: str) -> dict:
    return {"protocol": bridge.PROTOCOL, "error": {"code": code}}


def encode(answer: dict) -> bytes:
    return json.dumps(answer, ensure_ascii=False).encode("utf-8")


# -- step 1: bytes, JSON, one object ----------------------------------------------------------------------------------

def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise _Bad("bad_request")
        out[k] = v
    return out


def _no_constant(_name):  # NaN, Infinity, -Infinity
    raise _Bad("bad_request")


def _surrogates(value) -> bool:
    if isinstance(value, str):
        return any("\ud800" <= c <= "\udfff" for c in value)
    if isinstance(value, dict):
        return any(_surrogates(k) or _surrogates(v) for k, v in value.items())
    if isinstance(value, list):
        return any(_surrogates(v) for v in value)
    return False


def parse(data: bytes) -> dict:
    """Step 1 of 6.1: strict UTF-8 without a BOM, one JSON document, an object, no key twice, no NaN or Infinity, no
    lone surrogate. _Bad(bad_request) otherwise."""
    if len(data) > MAX_REQUEST or data.startswith(b"\xef\xbb\xbf"):
        raise _Bad("bad_request")
    try:
        text = data.decode("utf-8")  # strict: invalid bytes, UTF-16 and encoded surrogates fail here
        value = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _Bad("bad_request") from None
    if not isinstance(value, dict) or _surrogates(value):
        raise _Bad("bad_request")
    return value


# -- step 3: unknown keys at every level --------------------------------------------------------------------------------

def _known(obj, allowed) -> None:
    if isinstance(obj, dict) and set(obj) - set(allowed):
        raise _Bad("unknown_field")


def _name(value) -> str | None:
    return value if isinstance(value, str) else None


def _unknown_fields(request: dict) -> None:
    required, optional = _HEADERS.get(_name(request.get("op")), (_ANY_HEADER, set()))
    _known(request, required | optional)
    for item in request.get("ops") if isinstance(request.get("ops"), list) else ():
        if not isinstance(item, dict):
            continue
        kind = _name(item.get("kind"))
        allowed = _OPS[kind][0] | _OPS[kind][1] if kind in _OPS else _ANY_OP
        _known(item, allowed)
        _known(item.get("revision"), _REVISION)
        _known(item.get("expect"), _EXPECT)
        _known(item.get("identity"), _IDENTITY)
    for item in request.get("items") if isinstance(request.get("items"), list) else ():
        _known(item, _ITEM)
        if isinstance(item, dict):
            _known(item.get("compare"), _REVISION)
    for item in request.get("linked") if isinstance(request.get("linked"), list) else ():
        _known(item, _LINKED)


# -- step 5: fields present, of their type, in range ------------------------------------------------------------------

def _need(cond) -> None:
    if not cond:
        raise _Bad("bad_request")


def _int(value, minimum: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _str(value, pattern=None) -> bool:
    return isinstance(value, str) and (pattern is None or pattern.fullmatch(value) is not None)


def _day(value) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _fields(obj: dict, required: set, optional: set = frozenset()) -> None:
    _need(isinstance(obj, dict) and required <= set(obj) and set(obj) <= required | optional)


def _check_revision(rev) -> None:
    _fields(rev, _REVISION)
    # stored stripped by both plugins: another text could not round-trip byte for byte (8.8)
    _need(_str(rev["content"]) and rev["content"] != "" and rev["content"] == rev["content"].strip())
    _need(_str(rev["category"]) and rev["category"] != "" and _str(rev["tags"]))
    for field in ("keywords", "entities"):
        _need(isinstance(rev[field], list) and all(_str(v) for v in rev[field]))
    _need(all(_KEYWORD.fullmatch(k) for k in rev["keywords"]))  # the stored separator is ", " (4.1, 8.8)
    _need(rev["origin"] is None or rev["origin"] in ("said", "confirmed", "inferred"))
    _need(all(rev[f] is None or _day(rev[f]) for f in ("valid_from", "valid_to")))
    _need(isinstance(rev["valid_to_exact"], bool) and rev["status"] in ("current", "ended"))
    if rev["status"] == "ended":  # an ended revision carries its end, not before its start (8.8)
        _need(rev["valid_to"] is not None and (rev["valid_from"] is None or rev["valid_to"] >= rev["valid_from"]))


def _check_expect(expect, status: tuple, target) -> None:
    _fields(expect, _EXPECT)
    _need(_int(expect["fact_id"]) and _int(expect["version_id"]) and _str(expect["fingerprint"], _FP)
          and expect["status"] in status and expect["fact_id"] == target)


def _check_op(op) -> None:
    _need(isinstance(op, dict))
    kind = op.get("kind")
    _need(kind in _OPS)  # missing: an unknown one was answered by step 4
    _fields(op, *_OPS[kind])
    _need(_str(op["op_id"], _OP_ID))
    if kind == "begin_run":
        _need(_int(op["expect_epoch"]) and (op["last_op"] is None or _str(op["last_op"], _OP_ID)))
        return
    _need(_str(op["src"], bridge._SRC) and _str(op["src_fingerprint"], _FP))
    if "revision" in op:
        _check_revision(op["revision"])
    if "target" in op:
        _need(_int(op["target"]))
    if "restore_of" in op:
        _need(_int(op["restore_of"]))
    if kind in ("link", "change", "correct", "end"):
        _check_expect(op["expect"], ("current",), op["target"])
    elif kind == "resume":
        _check_expect(op["expect"], ("ended",), op["target"])  # the ended head (8.3)
    elif kind == "revert":
        _check_expect(op["expect"], ("current", "ended"), op["target"])
    if kind == "end":
        _need(_day(op["valid_to"]) and isinstance(op["valid_to_exact"], bool))
    if kind == "forget":
        _fields(op["identity"], _IDENTITY)
        _need(_int(op["identity"]["version_id"]) and _str(op["identity"]["digest"], _HEX64))
        _need(isinstance(op["expect_group"], list) and all(_int(i) for i in op["expect_group"]))


def _check(request: dict) -> None:
    op = request["op"]
    _fields(request, *_HEADERS[op])
    _need(_str(request["pair"], _PAIR))
    if "generation" in request:
        _need(_int(request["generation"]))
    if op == "identify":
        _need(isinstance(request.get("create", False), bool))
    elif op == "lookup":
        _need(request["store"] is None or _str(request["store"], _HEX32))
        _need(isinstance(request["items"], list))
        for item in request["items"]:
            _need(isinstance(item, dict) and len({"op_id", "target"} & set(item)) == 1)
            if "op_id" in item:
                _need(set(item) == {"op_id"} and _str(item["op_id"], _OP_ID))
            else:
                _need(_int(item["target"]))
                if "compare" in item:
                    _check_revision(item["compare"])
    elif op == "export":
        _need(request["store"] is None or _str(request["store"], _HEX32))
        _need(isinstance(request.get("candidates", False), bool) and request.get("purpose", "promote") == "promote")
        _need(isinstance(request["linked"], list))
        for item in request["linked"]:
            _fields(item, _LINKED)
            _need(_int(item["fact_id"]) and _int(item["agreed_version"]) and _str(item["agreed_fingerprint"], _FP)
                  and _str(item["agreed_core_fingerprint"], _CORE))
    else:
        _need(_int(request["epoch"]) and request["src_side"] in ("holomem", "hermes")
              and _str(request["dst_base"], _HEX32) and isinstance(request["ops"], list) and request["ops"])
        for item in request["ops"]:
            _check_op(item)


def validate(data: bytes) -> dict:
    """The request of *data*, checked by steps 1–5 of 6.1 in their order; _Bad with the first failure's code."""
    request = parse(data)
    if request.get("protocol") != bridge.PROTOCOL:
        raise _Bad("protocol_mismatch")
    _unknown_fields(request)
    if _name(request.get("op")) not in _HEADERS:
        raise _Bad("bad_request" if "op" not in request else "unknown_op")
    if request["op"] == "apply" and isinstance(request.get("ops"), list):
        for item in request["ops"]:
            if isinstance(item, dict) and "kind" in item and _name(item["kind"]) not in _OPS:
                raise _Bad("unknown_op")  # promote_* included: holomem's (13)
    _check(request)
    return request


# -- the store ---------------------------------------------------------------------------------------------------------

def _usable(db: Path) -> None:
    """The store, read before anything may write it (6.2): its history schema is one this release knows."""
    conn = bridge.open_read_only(db)
    try:
        found = bridge._meta(conn, "history_schema")
    finally:
        conn.close()
    if found is not None and found.strip().isdigit() and int(found) > HISTORY_SCHEMA_VERSION:
        raise _Bad("store_too_new", UNUSABLE)


def open_store(db: Path):
    """The store at *db* for writing, as the provider opens it: the HRR dimension it was written with (a different one
    would re-encode every vector), Hermes's timezone, the plugin's default trust."""
    from . import _hermes_timezone, _load_plugin_config
    from .store import MemoryStore
    config = _load_plugin_config() or {}
    hrr_dim = None
    if db.exists():
        conn = bridge.open_read_only(db)
        try:
            hrr_dim = bridge._meta(conn, "hrr_dim")
        finally:
            conn.close()
    try:
        hrr_dim = int(hrr_dim or config.get("hrr_dim") or 1024)
        trust = float(config.get("default_trust", 0.5))
    except (TypeError, ValueError):
        hrr_dim, trust = 1024, 0.5
    return MemoryStore(db_path=str(db), default_trust=trust, hrr_dim=hrr_dim, tz=_hermes_timezone())


def _receiving_path(home, pair: str) -> Path | None:
    """Where this side keeps the pair's receiving store: $HERMES_HOME/holographic-bridge/<pair>.db (3.3)."""
    from .received import RECEIVED_DIR
    return (Path(home) / RECEIVED_DIR / f"{pair}.db").resolve() if home else None


def _dispatch(request: dict, db: Path, opener, home=None) -> tuple[dict, int]:
    op = request["op"]
    create = op == "identify" and request.get("create") is True
    if not db.is_file() and not create:
        raise _Bad("no_store", UNUSABLE)
    if db.is_file():
        _usable(db)
    if create and db.resolve() != _receiving_path(home, request["pair"]):
        raise _Bad("bad_request")  # 8.8: a receiving store only where this side keeps it, never a shared one (T-ID-08)
    try:
        if op == "lookup":
            answer = bridge.lookup(db, request)
            return answer, REFUSED if "error" in answer else OK
        if op == "export":
            return bridge.export(db, request), OK
        store = opener(db)
    except HistoryTooNew:
        raise _Bad("store_too_new", UNUSABLE) from None
    except bridge.Refusal as refused:
        raise _Bad(refused.code) from None
    try:
        if op == "identify":
            return store.bridge_identify(request["pair"], create=create), OK
        answer = store.bridge_apply(request)
        if any(r["result"] == "wrong_store" for r in answer["results"]):
            raise _Bad("wrong_store")  # 8.3: the whole request; the first operation saw it, nothing was written
        return answer, OK
    except bridge.Refusal as refused:
        raise _Bad(refused.code) from None
    finally:
        store.close()


def serve(data: bytes, db, *, opener=open_store, home=None) -> tuple[bytes, int, str | None]:
    """(answer bytes, exit code, the code for stderr or None) of one request (6.1). *opener*: how the store is opened
    for writing (open_store; a test passes its own). *home*: the profile's HERMES_HOME (the launcher's --hermes-home;
    by default the environment's), where the pair's receiving store may be created."""
    try:
        request = validate(data)
        answer, code = _dispatch(request, Path(db), opener, home or os.environ.get("HERMES_HOME"))
        return encode(answer), code, None if code == OK else answer["error"]["code"]
    except _Bad as bad:
        return encode(error(bad.code)), bad.exit_code, bad.code
    except Exception:  # noqa: BLE001 - the code only: an exception's message may quote a fact (6.1, 14); a store
        # that is unreadable, no database or locked beyond the timeout is answered so too
        return encode(error("internal_error")), UNUSABLE, "internal_error"


# -- candidates: what the dream of this side asks (5.1, phase F5) ------------------------------------------------------

def candidates(hermes_home) -> tuple[bytes, int, str | None]:
    """(answer bytes, exit code, the code for stderr or None) of `candidates`: for each pair that sends from this side
    (bridge_received.<pair>.send_from in config.yaml, received.py), how many facts of its source store wait for the
    owner's decision and their batches as addresses and fingerprints (bridge.candidates). No text, no name: this goes
    to the dream's queue (5.1, 14). No sending pair: `pairs` is empty, and the dream says nothing."""
    from . import _DEFAULT_DB_PATH, _UnreadConfig, _load_plugin_config, received
    try:
        config = _load_plugin_config()
        if isinstance(config, _UnreadConfig):  # config.yaml unread: not "no pair", which would hide the failure
            return encode(error("internal_error")), UNUSABLE, "internal_error"
        pairs, _ = received.pairs_from(config)
        db = config.get("db_path", _DEFAULT_DB_PATH)
        # ~ expanded as the store does when the provider opens it: else `~/memory_store.db` was "0 waiting" (#216)
        db = Path(db.replace("$HERMES_HOME", str(hermes_home)).replace("${HERMES_HOME}", str(hermes_home))).expanduser() \
            if isinstance(db, str) and db != ":memory:" else None
        found = []
        for pair in (p for p in pairs if p.send_from):
            if db is None or not db.is_file():
                found.append({"pair": pair.name, "base_id": None, "pending": 0, "batches": []})
                continue
            _usable(db)
            try:
                answer = bridge.candidates(db, pair.name)
            except bridge.Refusal as refused:
                found.append({"pair": pair.name, "error": {"code": refused.code}})
                continue
            found.append({k: answer[k] for k in ("pair", "base_id", "pending", "batches")})
        return encode({"protocol": bridge.PROTOCOL, "side": bridge.SIDE, "pairs": found}), OK, None
    except _Bad as bad:
        return encode(error(bad.code)), bad.exit_code, bad.code
    except Exception:  # noqa: BLE001 - the code only (6.1, 14)
        return encode(error("internal_error")), UNUSABLE, "internal_error"

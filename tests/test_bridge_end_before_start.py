"""Review 2026-12-22, finding 35: the bridge does not write a fact that ended before it began.

Requirement (docs/bridge.md 8.8): a revision whose end is before the start of the fact it is written to is refused with
`bad_request`, nothing of the operation stays, there is no receipt, and the next operation of the run is applied."""

from __future__ import annotations

import pytest

pytest.importorskip("numpy")

from test_bridge_f1 import OTHER, PAIR, TEXT, _begin
from test_bridge_f2 import THIRD, _add, _apply, _oid, _op, _open, _revision, _state, _versions

from hermes_plugin_holographic.store import MemoryStore


@pytest.fixture
def ready(tmp_path):
    store = _open(tmp_path / "memory_store.db")
    store.bridge_identify(PAIR, create=True)
    assert _begin(store)["result"] == "epoch"
    yield store
    store.close()
    MemoryStore._shared.clear()


@pytest.mark.parametrize("exact", [True, False], ids=["exact end", "end known as a bound"])
@pytest.mark.parametrize("content", [TEXT, OTHER], ids=["the same text", "another text"])
def test_a_correction_that_ends_before_the_stored_start_is_refused(ready, content, exact):
    target = _add(ready, 1, valid_from="2025-01-01")
    fact, before = target["fact_id"], _versions(ready, target["fact_id"])
    bad = _op("correct", 2, fact, target, revision=_revision(content, status="ended", valid_from=None,
                                                             valid_to="2024-01-01", valid_to_exact=exact))
    good = {"op_id": _oid(3), "kind": "add", "src": bad["src"], "src_fingerprint": bad["src_fingerprint"],
            "revision": _revision(THIRD)}
    refused, added = _apply(ready, bad, good)
    assert refused == {"op_id": _oid(2), "result": "bad_request"}
    assert added["result"] == "added"
    assert _state(ready, fact) == target and _versions(ready, fact) == before
    assert not ready.read("SELECT 1 FROM bridge_receipts WHERE op_id = ?", (_oid(2),))


@pytest.mark.parametrize("end", ["2025-01-01", "2025-06-01"], ids=["the day it began", "later"])
def test_an_end_on_or_after_the_start_is_written(ready, end):
    target = _add(ready, 1, valid_from="2025-01-01")
    (done,) = _apply(ready, _op("correct", 2, target["fact_id"], target, revision=_revision(
        OTHER, status="ended", valid_to=end)))
    assert (done["result"], done["target"]["status"]) == ("corrected", "ended")
    assert tuple(ready.read("SELECT valid_from, valid_to FROM fact_versions WHERE version_id = ?",
                            (done["target"]["version_id"],))[0]) == ("2025-01-01", end)

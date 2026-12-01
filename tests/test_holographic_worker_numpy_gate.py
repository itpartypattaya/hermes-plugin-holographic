"""Windows managed-worker gate: numpy is never imported in `agent.managed_worker` (hermes-agent#145156).

Importing numpy there happens under the plugin loader's lock while the worker's reader thread is
starting and hangs the worker. The gate in holographic._numpy() keeps numpy out of that one process
on Windows only; recall goes on by words and the next normal process backfills the vectors
(store._check_vectors on open). The gateway's session_managed_worker is a different module and is
not gated. Checked in fresh subprocesses with a simulated __main__."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

# The package shell is registered without executing __init__.py (it needs Hermes core); the plugin's
# modules are then imported as siblings of it, exactly as the loader imports them.
_HARNESS = f"""
import importlib, importlib.util, json, logging, os, sys, types
from pathlib import Path

root = Path({str(REPO_ROOT)!r})
# As tests/conftest.py: the store imports hermes_state_wal from the hermes-agent checkout.
_hermes = Path(os.environ.get("HERMES_AGENT_REPO") or Path.home() / ".hermes" / "hermes-agent").expanduser()
if str(_hermes) not in sys.path:
    sys.path.insert(0, str(_hermes))
spec = importlib.util.spec_from_file_location("worker_gate_probe", root / "__init__.py",
                                              submodule_search_locations=[str(root)])
sys.modules["worker_gate_probe"] = importlib.util.module_from_spec(spec)
hrr = importlib.import_module("worker_gate_probe.holographic")
REAL_PLATFORM = sys.platform  # what a scenario puts back after the gate decided under a fake

records = []
class _Capture(logging.Handler):
    def emit(self, record):
        records.append(record.getMessage())

_logger = logging.getLogger("worker_gate_probe.holographic")
_logger.addHandler(_Capture())
_logger.setLevel(logging.DEBUG)
"""

def _fake_main(name: str, file: str) -> str:
    return (f'main_mod = types.ModuleType("__main__")\n'
            f'main_mod.__spec__ = types.SimpleNamespace(name={name!r})\n'
            f'main_mod.__file__ = {file!r}\n'
            f'sys.modules["__main__"] = main_mod\n')


def _run(scenario: str) -> dict:
    code = _HARNESS + scenario + '\nprint(json.dumps({"out": out}))\n'
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["out"]


def test_managed_worker_on_windows_never_imports_numpy_and_says_why():
    """The gate: a simulated __main__ with the worker's spec, on Windows, gets no numpy, no numpy
    anywhere in sys.modules, and one log line saying recall runs by words."""
    scenario = (
        _fake_main("agent.managed_worker", "C:/hermes/agent/managed_worker.py")
        + """
if sys.platform != "win32":
    sys.platform = "win32"
out = {"has_numpy": hrr.has_numpy(), "numpy_in_modules": "numpy" in sys.modules,
       "logs": records, "gate_reason": hrr.worker_gate_reason()}
"""
    )
    state = _run(scenario)
    assert state["has_numpy"] is False
    assert state["numpy_in_modules"] is False, "the worker still imported numpy"
    worker_logs = [line for line in state["logs"] if "managed worker" in line]
    assert len(worker_logs) == 1, state["logs"]
    assert "by words" in worker_logs[0] and "structural recall" in worker_logs[0]
    assert "hermes-agent#145156" in state["gate_reason"]


def test_worker_gate_fires_through_the_module_file_even_without_the_spec():
    """The second arm of the gate: __main__.__file__ ending in agent/managed_worker.py is enough."""
    scenario = (
        _fake_main("worker_entry", "C:/hermes/agent/managed_worker.py")
        + """
if sys.platform != "win32":
    sys.platform = "win32"
out = {"has_numpy": hrr.has_numpy(), "numpy_in_modules": "numpy" in sys.modules}
"""
    )
    state = _run(scenario)
    assert state["has_numpy"] is False and state["numpy_in_modules"] is False


def test_normal_process_still_loads_numpy():
    """Everything else, on Windows too, loads numpy as before and logs nothing about the gate."""
    scenario = (
        _fake_main("pytest", "C:/x/venv/Scripts/pytest-script.py")
        + """
if sys.platform != "win32":
    sys.platform = "win32"
out = {"has_numpy": hrr.has_numpy(), "numpy_in_modules": "numpy" in sys.modules,
       "logs": records, "gate_reason": hrr.worker_gate_reason()}
"""
    )
    state = _run(scenario)
    if not importlib.util.find_spec("numpy"):  # pragma: no cover - CI images install numpy
        pytest.skip("numpy is not installed here")
    assert state["has_numpy"] is True
    assert state["numpy_in_modules"] is True
    assert state["logs"] == [], state["logs"]
    assert state["gate_reason"] == ""


def test_gateway_session_managed_worker_is_not_gated():
    """Matching the module exactly: the gateway's session_managed_worker keeps the full numpy path."""
    scenario = (
        _fake_main("gateway.session_managed_worker", "C:/hermes/gateway/session_managed_worker.py")
        + """
if sys.platform != "win32":
    sys.platform = "win32"
out = {"has_numpy": hrr.has_numpy(), "numpy_in_modules": "numpy" in sys.modules, "logs": records}
"""
    )
    state = _run(scenario)
    if not importlib.util.find_spec("numpy"):  # pragma: no cover - CI images install numpy
        pytest.skip("numpy is not installed here")
    assert state["has_numpy"] is True and state["numpy_in_modules"] is True
    assert state["logs"] == []


def test_facts_written_in_a_worker_get_vectors_in_the_next_normal_process(tmp_path):
    """A fact stored while the gate holds has no vector; reopening the store in a normal process
    backfills it (store._check_vectors on open)."""
    db = tmp_path / "worker_facts.db"
    worker_scenario = (
        _fake_main("agent.managed_worker", "C:/hermes/agent/managed_worker.py")
        + _WORKER_OPEN.replace("DB", repr(str(db))) + f"""
fact_id = store.add_fact("The pin for the depot door is 4417", category="general")
store.close()
conn = __import__("sqlite3").connect({str(db)!r})
row = conn.execute("SELECT hrr_vector FROM facts WHERE fact_id = ?", (fact_id,)).fetchone()
conn.close()
out.update({{"fact_id": fact_id, "vector": row[0], "logs": records}})
"""
    )
    worker = _run(worker_scenario)
    assert worker["platform_after_restore"] == sys.platform, "platform was not restored before MemoryStore()"
    assert worker["has_numpy"] is False, "the worker got numpy"
    assert worker["vector"] is None, "the worker computed a vector without numpy"
    assert any("managed worker" in line for line in worker["logs"])

    normal_scenario = (
        _fake_main("pytest", "C:/x/venv/Scripts/pytest-script.py")
        + _NORMAL_OPEN.replace("DB", repr(str(db))) + f"""
store.close()
conn = __import__("sqlite3").connect({str(db)!r})
rows = conn.execute("SELECT fact_id, LENGTH(hrr_vector) FROM facts").fetchall()
conn.close()
out["rows"] = rows
"""
    )
    normal = _run(normal_scenario)
    if not importlib.util.find_spec("numpy"):  # pragma: no cover - CI images install numpy
        pytest.skip("numpy is not installed here")
    assert normal["platform_after_restore"] == sys.platform, "platform was not restored before MemoryStore()"
    assert normal["has_numpy"] is True, "numpy did not load in a normal process, so nothing was backfilled"
    assert normal["rows"], "the fact written by the worker was lost"
    assert all(row[1] is not None for row in normal["rows"]), normal["rows"]


# A worker process: the gate decides under a fake win32 (and latches _TRIED/_WORKER_GATED), then the real
# platform is back before anything else is imported, so every later lazy import in the store or the core
# (asyncio picking windows_events on ubuntu) sees the host OS.
_WORKER_OPEN = """
if sys.platform != "win32":
    sys.platform = "win32"
out = {"has_numpy": hrr.has_numpy()}
sys.platform = REAL_PLATFORM
store_module = importlib.import_module("worker_gate_probe.store")
out["platform_after_restore"] = sys.platform
store = store_module.MemoryStore(DB)
"""
# A normal process: no fake at all. With the real platform and a pytest __main__ the predicate is False,
# has_numpy() loads numpy, and the open that follows backfills.
_NORMAL_OPEN = """
out = {"has_numpy": hrr.has_numpy()}
store_module = importlib.import_module("worker_gate_probe.store")
out["platform_after_restore"] = sys.platform
store = store_module.MemoryStore(DB)
"""


def test_a_fact_edited_in_a_worker_gets_its_new_vector_in_the_next_normal_process(tmp_path):
    """A fact with a vector, edited while the gate holds: the worker cannot compute the new vector, and it must
    not keep the old one either (it was made from a text the fact no longer has): the vector is emptied, and the
    next normal process backfills it with the encoding of the new text."""
    db = str(tmp_path / "worker_edit.db")
    add = _fake_main("agent.managed_worker", "C:/hermes/agent/managed_worker.py") + _WORKER_OPEN.replace("DB", repr(db)) + """
fact_id = store.add_fact("The pin for the depot door is 4417", category="general")
store.close()
out["fact_id"] = fact_id
"""
    added = _run(add)
    fact_id = added["fact_id"]
    assert added["platform_after_restore"] == sys.platform, "platform was not restored before MemoryStore()"
    assert added["has_numpy"] is False, "the worker got numpy"

    def open_normal() -> dict:
        return _run(_fake_main("pytest", "C:/x/venv/Scripts/pytest-script.py") + _NORMAL_OPEN.replace("DB", repr(db))
                    + f"""
store.close()
conn = __import__("sqlite3").connect({db!r})
blob = conn.execute("SELECT hrr_vector FROM facts WHERE fact_id = ?", ({fact_id},)).fetchone()[0]
conn.close()
out["vector_len"] = None if blob is None else len(blob)
""")

    first = open_normal()  # gives the fact its vector: the edit below has an old blob to keep or to drop
    if not importlib.util.find_spec("numpy"):  # pragma: no cover - CI images install numpy
        pytest.skip("numpy is not installed here")
    assert first["platform_after_restore"] == sys.platform, "platform was not restored before MemoryStore()"
    assert first["vector_len"], "the first normal open did not backfill the fact's vector"

    edit = _fake_main("agent.managed_worker", "C:/hermes/agent/managed_worker.py") + _WORKER_OPEN.replace("DB", repr(db)) + f"""
assert store.update_fact({fact_id}, "The pin for the depot door is 7302")
store.close()
conn = __import__("sqlite3").connect({db!r})
after_edit = conn.execute("SELECT hrr_vector FROM facts WHERE fact_id = ?", ({fact_id},)).fetchone()[0]
conn.close()
out["after_edit"] = None if after_edit is None else len(after_edit)
"""
    worker = _run(edit)
    assert worker["platform_after_restore"] == sys.platform, "platform was not restored before MemoryStore()"
    assert worker["has_numpy"] is False, "the worker got numpy"
    open_normal()

    check = _fake_main("pytest", "C:/x/venv/Scripts/pytest-script.py") + _NORMAL_OPEN.replace("DB", repr(db)) + f"""
conn = __import__("sqlite3").connect({db!r})
blob = conn.execute("SELECT hrr_vector FROM facts WHERE fact_id = ?", ({fact_id},)).fetchone()[0]
conn.close()
entities = [row["name"] for row in store.read(store_module._ENTITY_NAMES_SQL, ({fact_id},))]
store.close()
out.update({{"blob_len": None if blob is None else len(blob),
             "same": blob == hrr.phases_to_bytes(hrr.encode_fact("The pin for the depot door is 7302", entities, 1024))}})
"""
    assert worker["after_edit"] is None, f"the worker kept the vector of the old text ({worker['after_edit']} bytes)"
    normal = _run(check)
    assert normal["platform_after_restore"] == sys.platform, "platform was not restored before MemoryStore()"
    assert normal["has_numpy"] is True, "numpy did not load in a normal process, so nothing was backfilled"
    assert normal["same"], "the reopened store did not backfill the new text's vector"


@pytest.mark.parametrize("gate_fired", [True, False], ids=["gate_fired", "gate_not_fired_yet"])
def test_the_prompt_of_a_gated_worker_says_why_recall_is_by_words(tmp_path, monkeypatch, gate_fired):
    """In the Windows managed worker the system prompt says recall runs by words and why. Whether the gate has
    already fired (numpy asked for, kept out) or the prompt is built before the first ask: "numpy is not installed"
    would be untrue there, and silence leaves the agent expecting structural 'related'."""
    import types

    from hermes_plugin_holographic import HolographicMemoryProvider
    from hermes_plugin_holographic import holographic as hrr_inprocess

    monkeypatch.setattr(hrr_inprocess, "_WORKER_GATED", gate_fired)
    monkeypatch.setattr(hrr_inprocess, "_TRIED", gate_fired)
    monkeypatch.setattr(hrr_inprocess, "np", None)
    monkeypatch.setattr(sys, "platform", "win32")
    main = sys.modules["__main__"]
    monkeypatch.setattr(main, "__spec__", types.SimpleNamespace(name="agent.managed_worker"), raising=False)
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64})
    provider.initialize(session_id="s1")
    try:
        block = provider.system_prompt_block()
    finally:
        provider.shutdown()
    assert "numpy is not installed" not in block, block
    assert "managed worker" in block, block


def test_the_prompt_of_a_normal_process_says_nothing_about_the_worker_gate(tmp_path, monkeypatch):
    """The other side of the gated-worker prompt: in a normal process (a pytest __main__, numpy not asked
    for yet) worker_gate_reason() is "" and the system prompt names neither the managed worker nor the issue."""
    import types

    from hermes_plugin_holographic import HolographicMemoryProvider
    from hermes_plugin_holographic import holographic as hrr_inprocess

    monkeypatch.setattr(hrr_inprocess, "_WORKER_GATED", False)
    monkeypatch.setattr(hrr_inprocess, "_TRIED", False)
    monkeypatch.setattr(sys, "platform", "win32")  # test the __main__ check on every OS, not the platform one
    main = sys.modules["__main__"]
    monkeypatch.setattr(main, "__spec__", types.SimpleNamespace(name="pytest"), raising=False)
    monkeypatch.setattr(main, "__file__", "C:/x/venv/Lib/site-packages/pytest/__main__.py", raising=False)
    assert hrr_inprocess.worker_gate_reason() == ""
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64})
    provider.initialize(session_id="s1")
    try:
        block = provider.system_prompt_block()
    finally:
        provider.shutdown()
    assert "managed worker" not in block, block
    assert "hermes-agent#145156" not in block, block
    if hrr_inprocess.has_numpy():
        assert "numpy is not installed" not in block, block


def test_stats_of_a_gated_worker_say_structural_recall_is_off_and_why(tmp_path, monkeypatch):
    """fact_store stats in a gated worker: structural_recall starts with "off", like its other "no" values,
    and then says why (the gate), so a reader or a script can tell on from off by the first word."""
    import types

    from hermes_plugin_holographic import HolographicMemoryProvider
    from hermes_plugin_holographic import holographic as hrr_inprocess

    monkeypatch.setattr(sys, "platform", "win32")
    main = sys.modules["__main__"]
    monkeypatch.setattr(main, "__spec__", types.SimpleNamespace(name="agent.managed_worker"), raising=False)
    monkeypatch.setattr(hrr_inprocess, "_WORKER_GATED", True)
    monkeypatch.setattr(hrr_inprocess, "_TRIED", True)
    monkeypatch.setattr(hrr_inprocess, "np", None)
    assert hrr_inprocess.worker_gate_reason(), "the gate is not in force in this test process"
    provider = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64})
    provider.initialize(session_id="s1")
    try:
        stats = json.loads(provider._stats({}))
    finally:
        provider.shutdown()
    assert stats["structural_recall"].startswith("off (numpy import skipped: Windows managed worker"), stats["structural_recall"]

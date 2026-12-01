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
        + f"""
store_module = importlib.import_module("worker_gate_probe.store")  # its stdlib imports branch by platform: before the fake
if sys.platform != "win32":
    sys.platform = "win32"
store = store_module.MemoryStore({str(db)!r})
fact_id = store.add_fact("The pin for the depot door is 4417", category="general")
store.close()
conn = __import__("sqlite3").connect({str(db)!r})
row = conn.execute("SELECT hrr_vector FROM facts WHERE fact_id = ?", (fact_id,)).fetchone()
conn.close()
out = {{"fact_id": fact_id, "vector": row[0], "logs": records}}
"""
    )
    worker = _run(worker_scenario)
    assert worker["vector"] is None, "the worker computed a vector without numpy"
    assert any("managed worker" in line for line in worker["logs"])

    normal_scenario = (
        _fake_main("pytest", "C:/x/venv/Scripts/pytest-script.py")
        + f"""
store_module = importlib.import_module("worker_gate_probe.store")  # before the platform fake, as in the worker
if sys.platform != "win32":
    sys.platform = "win32"
store = store_module.MemoryStore({str(db)!r})
store.close()
conn = __import__("sqlite3").connect({str(db)!r})
rows = conn.execute("SELECT fact_id, LENGTH(hrr_vector) FROM facts").fetchall()
conn.close()
out = {{"rows": rows}}
"""
    )
    normal = _run(normal_scenario)
    if not importlib.util.find_spec("numpy"):  # pragma: no cover - CI images install numpy
        pytest.skip("numpy is not installed here")
    assert normal["rows"], "the fact written by the worker was lost"
    assert all(row[1] is not None for row in normal["rows"]), normal["rows"]

"""Launcher of the fact bridge endpoint (docs/bridge.md 6.2), run by the orchestrator with the Python Hermes runs on:

    python -m bridge_endpoint endpoint --hermes-home <HERMES_HOME> --db <store path>

in the plugin's directory (`$HERMES_HOME/plugins/holographic`), or as `python <plugin dir>/bridge_endpoint.py endpoint
…`. The profile and the store are the arguments, never guessed.

    python -m bridge_endpoint candidates --hermes-home <HERMES_HOME>

is what the dream of this side runs (docs/bridge.md 5.1): for each pair that sends from this profile, how many facts
wait for the owner's decision and their batches, as addresses and fingerprints only. It reads no stdin. Hermes core is what that Python imports; a checkout
named by HERMES_AGENT_REPO is put first (as the tests do). The plugin is loaded as a package from this file's directory,
and that directory leaves sys.path first: its files would shadow modules of the core (`tools`).

One request is read from stdin as bytes, at most 8 MiB, before anything else (6.4); the answer goes to stdout as UTF-8
bytes whatever the console's code page; stderr gets at most the line `bridge: <code>` (6.1). Logging and warnings are
off and whatever the plugin or the core would print is swallowed: nothing but the answer leaves the process."""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import io
import logging
import os
import sys
import warnings
from pathlib import Path

PACKAGE = "hermes_plugin_holographic"
HERE = Path(__file__).resolve().parent
_LIMIT = 8 * 1024 * 1024  # bridge_wire.MAX_REQUEST, read here before the package loads
_REFUSED = b'{"protocol": "bridge/1", "error": {"code": "bad_request"}}'
_FAILED = b'{"protocol": "bridge/1", "error": {"code": "internal_error"}}'


def _arguments(argv: list[str]) -> tuple[str, str] | None:
    """(hermes_home, db) of `endpoint --hermes-home <dir> --db <path>`, or None."""
    if not argv or argv[0] != "endpoint" or len(argv) != 5:
        return None
    found = {}
    for flag, value in zip(argv[1::2], argv[2::2]):
        if flag not in ("--hermes-home", "--db") or flag in found or not value:
            return None
        found[flag] = value
    return found["--hermes-home"], found["--db"]


def _package():
    """The plugin as a package: the one this module belongs to, or loaded from this file's directory."""
    if __package__:
        return importlib.import_module(__package__)
    here = str(HERE).casefold()
    sys.path[:] = [p for p in sys.path if str(Path(p or os.getcwd()).resolve()).casefold() != here]
    repo = os.environ.get("HERMES_AGENT_REPO")
    if repo and repo not in sys.path:
        sys.path.insert(0, repo)
    if PACKAGE not in sys.modules:
        spec = importlib.util.spec_from_file_location(PACKAGE, HERE / "__init__.py",
                                                      submodule_search_locations=[str(HERE)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[PACKAGE] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(PACKAGE, None)
            raise
    return sys.modules[PACKAGE]


def _serve(hermes_home: str, call) -> tuple[bytes, int, str | None]:
    """*call*(bridge_wire) with the profile set, logging and warnings off and whatever is printed swallowed."""
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")
    os.environ["HERMES_HOME"] = hermes_home
    swallowed = io.StringIO()
    try:
        with contextlib.redirect_stdout(swallowed), contextlib.redirect_stderr(swallowed):
            return call(importlib.import_module(_package().__name__ + ".bridge_wire"))
    except Exception:  # noqa: BLE001 - the code only (6.1): loading the core or the plugin failed
        return _FAILED, 3, "internal_error"


def main(argv: list[str] | None = None) -> int:
    out, err = sys.stdout.buffer, sys.stderr.buffer
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["candidates"]:  # the dream's question: no request on stdin
        if len(argv) == 3 and argv[1] == "--hermes-home" and argv[2]:
            answer, code, said = _serve(argv[2], lambda wire: wire.candidates(argv[2]))
        else:
            answer, code, said = _REFUSED, 2, "bad_request"
        return _write(out, err, answer, said, code)
    data = sys.stdin.buffer.read(_LIMIT + 1)  # the request first, whatever follows (6.4)
    args = _arguments(argv)
    if args is None:
        answer, code, said = _REFUSED, 2, "bad_request"
    else:
        answer, code, said = _serve(args[0], lambda wire: wire.serve(data, args[1], home=args[0]))
    return _write(out, err, answer, said, code)


def _write(out, err, answer: bytes, said: str | None, code: int) -> int:
    out.write(answer)
    out.flush()
    if said:
        err.write(f"bridge: {said}\n".encode("ascii"))
        err.flush()
    return code


if __name__ == "__main__":
    sys.exit(main())

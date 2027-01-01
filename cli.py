"""`hermes holographic map` and `hermes holographic stats`: the memory map (memory_map.py), and two numbers of it, from
Hermes's own command line, for a caller that runs `hermes` and never a plugin's file. The core reads this file for the
active memory provider (`memory.provider: holographic`; plugins/memory/__init__.py, discover_plugin_cli_commands) without
running the provider's module, on any `hermes` command it does not know: so nothing of the plugin is imported before the
command itself runs."""

from __future__ import annotations

import sys

# `stats` has nothing to count. Not 2, which `map` answers then: Hermes answers 2 for a command it does not know, and a
# caller drops the last numbers it was given on this one only.
NO_NUMBERS = 3


def register_cli(subparser) -> None:
    commands = subparser.add_subparsers(dest="holographic_action", metavar="{map,stats}", required=True)
    parser = commands.add_parser("map", help="print the memory map of the profile's store as JSON (read-only)",
                                 description="Read-only memory map of the profile's store, as JSON on stdout. "
                                             "Exit code 2: there is no map to give, stderr says why.")
    parser.add_argument("--json", action="store_true", help="print JSON (the only output format so far)")
    parser.add_argument("--tz", help="zone of the dates: an IANA name or +HH:MM; one west of UTC as --tz=-HH:MM "
                                     "(default: the machine's own)")
    parser.add_argument("--max-facts", type=int, help="at most this many facts in the map (default 1000; 0: no limit)")
    parser = commands.add_parser("stats", help="print how many facts the profile's store holds, as JSON (read-only)",
                                 description="How many current facts the profile's store holds and how many of them are "
                                             "new in seven days, as one line of JSON on stdout: numbers only, no text. "
                                             f"Exit code {NO_NUMBERS}: there is nothing to count, stderr says why.")
    parser.add_argument("--json", action="store_true", help="print JSON (the only output format so far)")
    parser.add_argument("--home", help="refuse to answer for another Hermes home than this one")


def _say(what: str) -> None:
    print(f"holographic: {what}", file=sys.stderr)


def holographic_command(args) -> int:
    """The exit code: 0 and the answer on stdout, or not 0 and one line on stderr without any stored text. What Hermes says
    of a broken config.yaml, before this runs and while the settings are read, comes above that line."""
    return _stats(args) if args.holographic_action == "stats" else _map(args)


def _why_no_store(config) -> str | None:
    """Why these settings (_load_plugin_config) name no one store of the profile, or None when they do."""
    from .settings import _UnreadConfig
    if isinstance(config, _UnreadConfig):
        return "config.yaml could not be read, so the store and its scope are unknown"
    scope = config.get("scope")
    if scope is not None and str(scope).strip().lower() not in ("", "profile"):
        # the value is not repeated: a ${VAR} put in the wrong key would be a secret
        return "plugins.hermes-memory-store.scope is not profile, so there is no one store to show"
    return None


def _map(args) -> int:
    from hermes_constants import get_hermes_home
    from . import memory_map
    from .settings import _load_plugin_config, _store_path
    config = _load_plugin_config()
    why = _why_no_store(config)
    if why:
        _say(f"no map: {why}")
        return 2
    home = get_hermes_home()
    argv = [f"--store={_store_path(config, str(home))}", f"--hermes-home={home}", f"--config={home / 'config.yaml'}"]
    if args.tz:
        argv.append(f"--tz={args.tz}")
    if args.max_facts is not None:
        argv.append(f"--max-facts={args.max_facts}")
    # no settings of this plugin: the file itself says whether there is one (SNAP.ranking.source)
    return memory_map.main(argv, config=config or None)


def _stats(args) -> int:
    import json
    from pathlib import Path

    from hermes_constants import get_hermes_home
    from .history import error_kind
    from .memory_map import _same_file, count_facts
    from .settings import _load_plugin_config, _store_path
    home = Path(get_hermes_home())
    if args.home and not _same_file(args.home, home):
        _say("no numbers: Hermes runs for another home than --home names")
        return NO_NUMBERS
    config = _load_plugin_config()
    why = _why_no_store(config)
    if why:
        _say(f"no numbers: {why}")
        return NO_NUMBERS
    store = Path(str(_store_path(config, str(home)))).expanduser()
    try:
        # A db_path written out in full goes along when a profile is copied (settings.py): the numbers would be of the
        # profile it was copied from, and whoever reads them could not tell.
        if not store.resolve().is_relative_to(home.resolve()):
            _say("no numbers: the store of plugins.hermes-memory-store.db_path lies outside this profile's home")
            return NO_NUMBERS
        numbers = count_facts(store)
    except FileNotFoundError:
        _say("no numbers: there is no store yet")
        return NO_NUMBERS
    except Exception as exc:  # noqa: BLE001 - the kind only: SQLite and Python may quote a stored value in a message
        _say(f"the store could not be read ({error_kind(exc)})")
        return 1
    print(json.dumps(numbers))
    return 0

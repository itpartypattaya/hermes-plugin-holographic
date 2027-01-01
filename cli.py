"""`hermes holographic map`: the memory map (memory_map.py) from Hermes's own command line, for a caller that runs
`hermes` and never a plugin's file. The core reads this file for the active memory provider (`memory.provider:
holographic`; plugins/memory/__init__.py, discover_plugin_cli_commands) without running the provider's module, on any
`hermes` command it does not know: so nothing of the plugin is imported before the command itself runs."""

from __future__ import annotations

import sys


def register_cli(subparser) -> None:
    commands = subparser.add_subparsers(dest="holographic_action", metavar="map", required=True)
    parser = commands.add_parser("map", help="print the memory map of the profile's store as JSON (read-only)",
                                 description="Read-only memory map of the profile's store, as JSON on stdout. "
                                             "Exit code 2: there is no map to give, stderr says why.")
    parser.add_argument("--json", action="store_true", help="print JSON (the only output format so far)")
    parser.add_argument("--tz", help="zone of the dates: an IANA name or +HH:MM; one west of UTC as --tz=-HH:MM "
                                     "(default: the machine's own)")
    parser.add_argument("--max-facts", type=int, help="at most this many facts in the map (default 1000; 0: no limit)")


def _no_map(why: str) -> int:
    print(f"holographic: no map: {why}", file=sys.stderr)
    return 2


def holographic_command(args) -> int:
    """The exit code: 0 and the map on stdout, or not 0 and one line on stderr without any stored text. What Hermes says of a
    broken config.yaml, before this runs and while the settings are read, comes above that line."""
    from hermes_constants import get_hermes_home
    from . import memory_map
    from .settings import _load_plugin_config, _store_path, _UnreadConfig
    config = _load_plugin_config()
    if isinstance(config, _UnreadConfig):
        return _no_map("config.yaml could not be read, so the store and its scope are unknown")
    scope = config.get("scope")
    if scope is not None and str(scope).strip().lower() not in ("", "profile"):
        # the value is not repeated: a ${VAR} put in the wrong key would be a secret
        return _no_map("plugins.hermes-memory-store.scope is not profile, so there is no one store to show")
    home = get_hermes_home()
    argv = [f"--store={_store_path(config, str(home))}", f"--hermes-home={home}", f"--config={home / 'config.yaml'}"]
    if args.tz:
        argv.append(f"--tz={args.tz}")
    if args.max_facts is not None:
        argv.append(f"--max-facts={args.max_facts}")
    # no settings of this plugin: the file itself says whether there is one (SNAP.ranking.source)
    return memory_map.main(argv, config=config or None)

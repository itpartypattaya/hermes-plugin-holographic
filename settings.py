"""The plugin's section of config.yaml (plugins.hermes-memory-store) and where it puts the store: one reading for the
provider (__init__.py) and for the command line (cli.py), which Hermes runs without the provider's module."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# Expanded against the profile that opens it. A concrete path is copied by a profile clone
# and outlives a rename, so it keeps naming the old profile's DB.
_DEFAULT_DB_PATH = "$HERMES_HOME/memory_store.db"


class _UnreadConfig(dict):
    """config.yaml could not be read and no copy of it says what this plugin's settings are: nothing tells whether
    scope was user or chat, so memory stays off rather than putting everyone in one store (0.17.8)."""


def _load_plugin_config() -> dict:
    try:
        from hermes_cli.config import cfg_get, load_config_readonly  # canonical: managed-scope overlay + ${VAR} expansion
        config = load_config_readonly()
    except Exception as exc:  # noqa: BLE001 - any failure of the core's reader turns memory off; the type only: a YAML error quotes the line it stopped at, which may hold a key
        logger.warning("holographic: could not read plugins.hermes-memory-store from config.yaml (%s); memory is "
                       "off until it reads", type(exc).__name__)
        return _UnreadConfig()
    section = cfg_get(config, "plugins", "hermes-memory-store", default=None)
    # Core 0.22 raises nothing for a file it cannot read: it serves FailedConfigRead, its last good copy or, without
    # one, its defaults, and says so in its own log
    failed = getattr(config, "read_error", None)
    if failed is not None:
        if not isinstance(section, dict):  # the defaults: they say nothing of this plugin, scope included
            logger.warning("holographic: could not read plugins.hermes-memory-store from config.yaml (%s); memory "
                           "is off until it reads", type(failed).__name__)
            return _UnreadConfig()
        logger.warning("holographic: config.yaml could not be read (%s); using its last good copy of "
                       "plugins.hermes-memory-store", type(failed).__name__)
    return section or {}


def _store_path(config: dict, hermes_home: str):
    """Where *config* (the section) puts the profile's store: `db_path` with $HERMES_HOME of the profile that opens it."""
    db_path = config.get("db_path")
    if db_path is None:  # unset, or an empty `db_path:` line
        db_path = _DEFAULT_DB_PATH
    if isinstance(db_path, str):
        db_path = db_path.replace("$HERMES_HOME", hermes_home).replace("${HERMES_HOME}", hermes_home)
    return db_path

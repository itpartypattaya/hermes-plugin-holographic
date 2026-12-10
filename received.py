"""The received store of the fact bridge on Hermes (docs/bridge.md 1, 3.3, 14; phase F4): its configuration and the
check of who may read it.

A received store `$HERMES_HOME/holographic-bridge/<pair>.db` holds the facts that came from the owner's PC. It stays
apart for good (invariant v1, 3.3: nothing moves from it to a store of wider audience) and is read only for the owner of
the pair, only in the owner's private chats: the DM with the agent, and the private chats the owner listed in
`inbox_chats` (empty by default). Groups, supergroups, channels and topics never: such an id is refused when the
configuration is read, naming the id, and every read checks the chat type the gateway gives (14, T-PRIV-01, T-PRIV-08).

Configuration, under plugins.hermes-memory-store in config.yaml, off while absent:

    bridge_received:
      <pair>:                      # the pair's name: the file holographic-bridge/<pair>.db
        owner_platform: telegram   # the platform the owner talks to the agent on
        owner_user_id: "123456"    # the owner's user id there, as the gateway names the author
        owner_profile: default     # optional: the Hermes profile the pair belongs to
        dm_chat_id: "123456"       # optional: the chat id of the DM with the agent (default: owner_user_id)
        inbox_chats: []            # optional: other private chats of the owner on that platform
        send_from: [profile]       # optional: the stores this side may send from to the PC (phase F5); absent: none

`send_from` turns the other direction on: the profile store's facts wait for the owner's decision, batch by batch, in
the owner's DM with the agent (the tool fact_bridge, docs/bridge.md 5). Only `profile` in v1: stores set apart per
user or chat are never sent (3.3). Without it nothing of the sending side appears: no tool, no question.

Nothing here holds or logs fact text: problems name the pair, the key and the id only."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

RECEIVED_DIR = "holographic-bridge"  # under $HERMES_HOME: not where stores are listed (holographic-users / -chats, 3.3)
CONFIG_KEY = "bridge_received"
_PAIR_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
# A private chat's id: one plain token. A leading minus is a group, supergroup or channel on Telegram; a separator
# (`:`, `/`, `#`, a space) names a topic or thread of a chat, or a room of a server: never a place for received facts.
_PRIVATE_ID = re.compile(r"[A-Za-z0-9_.@+=]{1,128}")
_KEYS = frozenset({"owner_platform", "owner_user_id", "owner_profile", "dm_chat_id", "inbox_chats", "send_from"})
SOURCES = ("profile",)  # the stores a pair may send from in v1 (3.3: the profile store; scoped stores never)
PRIVATE_CHAT_TYPES = frozenset({"dm"})  # the gateway's chat type of a private chat (Telegram "private" -> "dm")


@dataclass(frozen=True)
class Pair:
    name: str
    platform: str
    user_id: str
    profile: str
    dm_chat_id: str
    inbox_chats: frozenset
    send_from: tuple = ()  # the stores this side sends from (SOURCES); empty: the pair only receives

    @property
    def label(self) -> str:
        """How results and recall name this store: the value of fact_store's `store` argument."""
        return f"received:{self.name}"

    def path(self, hermes_home: str) -> Path:
        return Path(hermes_home) / RECEIVED_DIR / f"{self.name}.db"


def _plain(value) -> str | None:
    """A configured id as text, or None: a bool, a float, a list is no id (YAML reads `yes` as true)."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    text = str(value).strip()
    return text or None


def _chat_problem(pair: str, key: str, value) -> str | None:
    chat = _plain(value)
    if chat is None:
        return f"{CONFIG_KEY}.{pair}.{key}: {value!r} is not a chat id"
    if chat.startswith("-") or not _PRIVATE_ID.fullmatch(chat):
        return (f"{CONFIG_KEY}.{pair}.{key}: {chat} is not a private chat (a group, supergroup, channel or topic "
                "never sees received facts)")
    return None


def pairs_from(config: dict) -> tuple[list[Pair], list[str]]:
    """(the pairs whose received store may be read, the problems): a pair with any problem is refused whole, so a
    mistake in its configuration leaves its facts unread rather than shown somewhere the owner did not mean."""
    section = config.get(CONFIG_KEY) if isinstance(config, dict) else None
    if section in (None, "", {}):
        return [], []
    if not isinstance(section, dict):
        return [], [f"{CONFIG_KEY} must map pair names to their settings; no received store is read"]
    pairs, problems = [], []
    for name, settings in section.items():
        said = []
        if not isinstance(name, str) or not _PAIR_NAME.fullmatch(name):
            problems.append(f"{CONFIG_KEY}: {name!r} is not a pair name (letters, digits, _ . -); refused")
            continue
        if not isinstance(settings, dict):
            problems.append(f"{CONFIG_KEY}.{name} must be a mapping; refused")
            continue
        said += [f"{CONFIG_KEY}.{name}.{key} is not a setting" for key in settings if key not in _KEYS]
        platform = (_plain(settings.get("owner_platform")) or "").lower()
        user_id = _plain(settings.get("owner_user_id"))
        if not platform:
            said.append(f"{CONFIG_KEY}.{name}.owner_platform is required")
        if not user_id:
            said.append(f"{CONFIG_KEY}.{name}.owner_user_id is required")
        profile = settings.get("owner_profile")
        if profile is not None and _plain(profile) is None:
            said.append(f"{CONFIG_KEY}.{name}.owner_profile must be a profile name")
        dm = settings.get("dm_chat_id", user_id)
        if dm is not None:
            problem = _chat_problem(name, "dm_chat_id", dm)
            if problem:
                said.append(problem)
        chats = settings.get("inbox_chats") or []
        if not isinstance(chats, (list, tuple)):
            said.append(f"{CONFIG_KEY}.{name}.inbox_chats must be a list of private chat ids")
            chats = []
        said += [p for p in (_chat_problem(name, "inbox_chats", chat) for chat in chats) if p]
        sources = settings.get("send_from") or []
        sources = [sources] if isinstance(sources, str) else sources
        if not isinstance(sources, (list, tuple)) or any(s not in SOURCES for s in sources):
            said.append(f"{CONFIG_KEY}.{name}.send_from names the stores to send from: only {', '.join(SOURCES)}")
            sources = []
        if said:
            problems += [f"{line}; the pair is refused" for line in said]
            continue
        pairs.append(Pair(name=name, platform=platform, user_id=user_id, profile=_plain(profile) or "",
                          dm_chat_id=_plain(dm), inbox_chats=frozenset(_plain(c) for c in chats),
                          send_from=tuple(dict.fromkeys(sources))))
    return pairs, problems


def readers(pairs: list[Pair], *, context: str, platform: str, profile: str, chat_type: str, chat_id: str,
            author_id: str) -> list[Pair]:
    """The pairs whose received store this read may attach (14): a primary agent (no cron, subagent or flush), the
    author named by the gateway's trusted context is the pair's owner (platform and user id; the profile when the pair
    names one; a bot is never the owner, the caller says), and the chat is a private chat of the owner — the gateway
    says `dm` and the id is the DM with the agent or one listed in inbox_chats. Anything missing denies."""
    if context not in ("", "primary") or not author_id or (chat_type or "").lower() \
            not in PRIVATE_CHAT_TYPES or not chat_id:
        return []
    return [p for p in pairs if p.platform == (platform or "").lower() and p.user_id == author_id
            and (not p.profile or p.profile == profile) and (chat_id == p.dm_chat_id or chat_id in p.inbox_chats)]


def owners(pairs: list[Pair], **turn) -> list[Pair]:
    """The sending pairs whose owner may see and answer the bridge's questions in this turn (docs/bridge.md 5.3): the
    check of `readers` (a primary agent, the author the gateway named is the owner, a private chat), and the chat is
    the owner's DM with the agent itself — not another private chat of inbox_chats."""
    return [p for p in readers(pairs, **turn) if p.send_from and turn.get("chat_id") == p.dm_chat_id]

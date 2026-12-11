"""0.50.2: the embedding keys are read from the profile's own secrets (NousResearch/hermes-agent#166806).

The requirement: one Hermes gateway may serve several profiles from one process. Each profile keeps its keys in its
own .env, and Hermes hands them to the current turn through its secret scope (agent.secret_scope.get_secret), never by
copying them into os.environ. Search by meaning has three keys — the first endpoint's (embedding_key_env), the spare
endpoint's (embedding_fallback_key_env, 0.46.0) and the reserve model's (embedding_reserve_key_env, 0.47.0) — and each
request must carry the key of the profile whose memory it serves. A key the profile does not have is missing for that
profile: the launch profile's key in os.environ is never sent instead. Registering the plugin happens before any
profile is bound, so it must not read a key at all. A single-profile Hermes, and a core without agent.secret_scope,
keep reading os.environ."""
from __future__ import annotations

import sys

import pytest

pytest.importorskip("numpy")
secret_scope = pytest.importorskip("agent.secret_scope")

from hermes_plugin_holographic import HolographicMemoryProvider, embeddings  # noqa: E402
from test_holographic_embedding_reserve import RESERVE, WITH_RESERVE, ThreeServers  # noqa: E402
from test_holographic_embedding_spare import FIRST, SPARE  # noqa: E402

LAUNCH = {"FIRST_KEY": "sk-launch-first", "SPARE_KEY": "sk-launch-spare", "RESERVE_KEY": "sk-launch-reserve"}
PROFILE = {"FIRST_KEY": "sk-profile-first", "SPARE_KEY": "sk-profile-spare", "RESERVE_KEY": "sk-profile-reserve"}


@pytest.fixture
def servers(monkeypatch):
    fake = ThreeServers()
    monkeypatch.setattr(embeddings, "_OPENER", fake)
    for name, value in LAUNCH.items():  # the process environment: the profile the gateway was launched with
        monkeypatch.setenv(name, value)
    return fake


@pytest.fixture
def multiplex():
    """A gateway serving several profiles (gateway.multiplex_profiles: true)."""
    was = secret_scope.is_multiplex_active()
    secret_scope.set_multiplex_active(True)
    try:
        yield
    finally:
        secret_scope.set_multiplex_active(was)


class _Scope:
    """The profile's secrets bound to the current turn, as the gateway binds them."""

    def __init__(self, secrets: dict, home):
        self.secrets, self.home = secrets, str(home)

    def __enter__(self):
        self.token = secret_scope.set_secret_scope(self.secrets, profile_home=self.home)

    def __exit__(self, *exc):
        secret_scope.reset_secret_scope(self.token)


def _home(tmp_path, name: str):
    home = tmp_path / name
    home.mkdir()
    return home


def _provider(home):
    return HolographicMemoryProvider(config={"db_path": str(home / "memory_store.db"), "hrr_dim": 64,
                                             **WITH_RESERVE})


def _keys_sent(servers) -> dict:
    return {host: auth for host, _model, auth, _inputs in servers.requests}


def _ask_each_endpoint(p) -> None:
    """One request to each of the three endpoints: the first, its spare, the reserve model."""
    assert isinstance(p._embedder, embeddings.WithSpare) and p._reserve is not None
    assert p._embedder.first.query("which machine copies our data at night") is not None
    assert p._embedder.spare.query("which machine archives our data at night") is not None
    assert p._reserve.query("which machine stores our data at night") is not None


def test_every_embedding_key_comes_from_the_served_profile(tmp_path, servers, multiplex):
    home = _home(tmp_path, "profile-a")
    p = _provider(home)  # registration: no profile bound yet
    with _Scope(PROFILE, home):
        p.initialize(session_id="s1", hermes_home=str(home))
        assert p._embedder.unavailable() == "" and p._embedder.spare_unavailable() == ""
        assert p._reserve.unavailable() == ""
        _ask_each_endpoint(p)
        p.shutdown()
    assert _keys_sent(servers) == {FIRST: "Bearer sk-profile-first", SPARE: "Bearer sk-profile-spare",
                                   RESERVE: "Bearer sk-profile-reserve"}


def test_a_profile_without_the_keys_never_sends_the_launch_profiles(tmp_path, servers, multiplex):
    home = _home(tmp_path, "profile-b")
    p = _provider(home)
    with _Scope({}, home):  # this profile's .env holds none of the three
        p.initialize(session_id="s1", hermes_home=str(home))
        assert p._embedder.first.unavailable() == "FIRST_KEY is not set"
        assert p._embedder.spare_unavailable() == "SPARE_KEY is not set"
        assert p._reserve.unavailable() == "RESERVE_KEY is not set"
        # asked directly, none of the three sends a request: the launch profile's key is not borrowed
        assert p._embedder.first.query("which machine copies our data at night") is None
        assert p._embedder.spare.query("which machine copies our data at night") is None
        assert p._reserve.query("which machine copies our data at night") is None
        p.shutdown()
    assert servers.requests == []


def test_memory_still_opens_when_the_key_check_cannot_run(tmp_path, servers, multiplex):
    """If Hermes ever initializes the provider with no profile bound in a multiplexing gateway, reading a key fails
    closed. That must cost the start-up log line only: the store is open and keeps words-only recall and writes."""
    home = _home(tmp_path, "profile-d")
    p = _provider(home)
    with pytest.raises(secret_scope.UnscopedSecretError):
        p.initialize(session_id="s1", hermes_home=str(home))
    assert p._store is not None
    fact = p._store.add_fact("The nightly backup runs from the OES box at 2 am.")
    assert fact and servers.requests == []
    p.shutdown()


def test_registration_reads_no_key(tmp_path, servers, multiplex):
    """Hermes builds the provider in register(), outside any profile's scope: reading a key there would fail closed
    (UnscopedSecretError) and take the whole plugin down."""
    p = _provider(_home(tmp_path, "profile-c"))
    assert p._embedder is not None and p._reserve is not None
    assert servers.requests == []


def test_single_profile_hermes_reads_os_environ(tmp_path, servers):
    home = _home(tmp_path, "single")
    p = _provider(home)
    p.initialize(session_id="s1", hermes_home=str(home))
    _ask_each_endpoint(p)
    p.shutdown()
    assert _keys_sent(servers) == {FIRST: "Bearer sk-launch-first", SPARE: "Bearer sk-launch-spare",
                                   RESERVE: "Bearer sk-launch-reserve"}


def test_a_core_without_secret_scope_reads_os_environ(tmp_path, servers, monkeypatch):
    monkeypatch.setitem(sys.modules, "agent.secret_scope", None)  # `import agent.secret_scope` raises ImportError
    home = _home(tmp_path, "old-core")
    p = _provider(home)
    p.initialize(session_id="s1", hermes_home=str(home))
    _ask_each_endpoint(p)
    p.shutdown()
    assert _keys_sent(servers) == {FIRST: "Bearer sk-launch-first", SPARE: "Bearer sk-launch-spare",
                                   RESERVE: "Bearer sk-launch-reserve"}


def test_an_injected_environ_is_used_as_given(servers, multiplex):
    """Tests and tools hand an Embedder its own mapping; it is read as given, with no profile scope involved."""
    e = embeddings.Embedder(embeddings.Settings(WITH_RESERVE), environ={"FIRST_KEY": "sk-injected"})
    assert e.unavailable() == ""
    assert e.query("which machine copies our data at night") is not None
    assert _keys_sent(servers) == {FIRST: "Bearer sk-injected"}

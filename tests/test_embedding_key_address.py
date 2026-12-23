"""The OpenAI key goes to OpenAI only, unless the person names it for another address.

Requirements:
- a config that sets only an address sends no key it was not told to send: OPENAI_API_KEY is taken by itself only for
  https://api.openai.com (its default port, or 443 written out); the first, the spare and the reserve endpoint alike;
- a local server needs nothing more: it is asked without a key;
- any other https address needs its variable named, and the plugin says so by the option's own name, never showing a value;
- a variable the person did name is sent where they said, a local http server too, OPENAI_API_KEY included;
- a spare endpoint goes on using the first endpoint's variable when it names none, but never OpenAI's key elsewhere;
- Enter on every question of `hermes memory setup`, and the Desktop form, write no OPENAI_API_KEY for another address;
- an address with a user name or a password in it is refused and never shown; a query (a deployment) stays allowed.

A real HTTP server on 127.0.0.1 stands in for a local model; every key here is made up.
"""
from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

np = pytest.importorskip("numpy")

from hermes_cli import memory_setup  # noqa: E402
from hermes_plugin_holographic import HolographicMemoryProvider, embeddings  # noqa: E402

from test_holographic_v0140_embeddings import BACKUP, FILLERS, fake_vector  # noqa: E402

FAKE, OTHER = "fake-openai-key-0001", "fake-other-key-0002"
OPENAI = "https://api.openai.com/v1"
ELSEWHERE = "https://embeddings.example.com/v1"
ENV = {"OPENAI_API_KEY": FAKE, "OTHER_KEY": OTHER}


@pytest.fixture
def local():
    """(address, the Authorization header of every request) of a server that answers with vectors."""
    seen: list = []

    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(self.headers.get("Authorization"))
            out = json.dumps({"data": [{"index": i, "embedding": fake_vector(t)}
                                       for i, t in enumerate(body["input"])]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", seen
    finally:
        server.shutdown()
        server.server_close()


def _turn(tmp_path, monkeypatch, **config) -> dict:
    """A session with *config*, facts and a turn that makes their vectors; returns stats' search_by_meaning."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE)
    p = HolographicMemoryProvider(config={"db_path": str(tmp_path / "memory_store.db"), "hrr_dim": 64, "embeddings": "on",
                                          "embedding_model": "small", "embedding_timeout": 5, **config})
    p.initialize(session_id="s1")
    for word in FILLERS:
        p._store.add_fact(f"The {word} note is kept on the {word} shelf")
    p._store.add_fact(BACKUP)
    p.sync_turn("hello there", "hello", session_id="s1")
    stats = json.loads(p.handle_tool_call("fact_store", {"action": "stats"}))["search_by_meaning"]
    p.shutdown()
    return stats


def _embedder(**config) -> embeddings.Embedder:
    return embeddings.Embedder(embeddings.Settings(config), environ=ENV)


# -- a local server ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("named", [{}, {"embedding_key_env": ""}, {"embedding_key_env": None}])
def test_only_an_address_sends_no_openai_key_to_it(tmp_path, monkeypatch, local, named):
    url, seen = local
    _turn(tmp_path, monkeypatch, embedding_url=url, **named)
    assert seen and set(seen) == {None}


def test_a_key_named_for_a_local_server_is_sent_to_it(tmp_path, monkeypatch, local):
    url, seen = local
    _turn(tmp_path, monkeypatch, embedding_url=url, embedding_key_env="OPENAI_API_KEY")
    assert seen and set(seen) == {f"Bearer {FAKE}"}


# -- which address the OpenAI key belongs to --------------------------------------------------------------------------

@pytest.mark.parametrize("url", [OPENAI, "https://api.openai.com:443/v1", "https://API.OpenAI.com/v1", "https://api.openai.com",
                                 "", None])
def test_openai_itself_needs_no_name(url):
    embedder = _embedder(embedding_url=url)
    assert embedder._key() == FAKE and embedder.unavailable() == ""


OTHERS = [ELSEWHERE, "https://api.openai.com:8443/v1", "https://api.openai.com.example.net/v1", "https://notapi.openai.com/v1",
          "https://example.com/api.openai.com/v1", "https://example.com/v1?host=api.openai.com"]


@pytest.mark.parametrize("url", OTHERS)
def test_another_address_needs_a_name(url):
    embedder = _embedder(embedding_url=url)
    assert embedder._key() == ""
    why = embedder.unavailable()
    assert "embedding_key_env" in why and FAKE not in why
    assert embedder.embed(["the office plant"]) is None and embedder.calls == 0  # nothing left the machine


def test_another_address_gets_the_key_named_for_it():
    embedder = _embedder(embedding_url=ELSEWHERE, embedding_key_env="OTHER_KEY")
    assert embedder._key() == OTHER and embedder.unavailable() == ""


def test_the_log_and_stats_say_what_to_set(tmp_path, monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        stats = _turn(tmp_path, monkeypatch, embedding_url=ELSEWHERE)
    assert "embedding_key_env" in caplog.text and "embedding_key_env" in stats["status"]
    assert FAKE not in caplog.text + json.dumps(stats)


# -- the spare and the reserve endpoint ---------------------------------------------------------------------------------

def _spare(**config):
    first = embeddings.Settings(config)
    return embeddings.Embedder(embeddings.spare_settings_from(config, first), environ=ENV)


@pytest.mark.parametrize("first", [{}, {"embedding_url": OPENAI, "embedding_key_env": "OPENAI_API_KEY"},
                                   {"embedding_url": OPENAI, "embedding_key_env": "OTHER_KEY"},  # OpenAI's by its address
                                   {"embedding_url": ELSEWHERE, "embedding_key_env": "OPENAI_API_KEY"}])  # by its name
def test_openais_key_does_not_follow_to_the_spare(first):
    spare = _spare(**first, embedding_fallback_url="https://spare.example.org/v1")
    assert spare._key() == ""
    assert "embedding_fallback_key_env" in spare.unavailable()  # the option to set, not the first endpoint's


def test_openais_key_does_not_follow_under_its_name_in_lower_case():
    """Windows reads an environment variable by its name in any case."""
    config = {"embedding_url": ELSEWHERE, "embedding_key_env": "openai_api_key", "embedding_fallback_url": "http://127.0.0.1:8080/v1"}
    assert embeddings.spare_settings_from(config, embeddings.Settings(config)).key_env == ""


def test_a_local_spare_of_openai_is_asked_without_the_key(tmp_path, monkeypatch, local):
    url, seen = local
    monkeypatch.setattr(embeddings, "_endpoint", _no_openai(embeddings._endpoint))
    _turn(tmp_path, monkeypatch, embedding_url=OPENAI, embedding_fallback_url=url, embedding_fallback_model="small")
    assert seen and set(seen) == {None}


def _no_openai(endpoint):
    """api.openai.com cannot be reached from a test: its address is refused, as one that is down would fail."""
    return lambda url: (None, False, "out of reach") if "api.openai.com" in url else endpoint(url)


def test_the_spare_keeps_the_first_endpoints_own_variable():
    spare = _spare(embedding_url=ELSEWHERE, embedding_key_env="OTHER_KEY", embedding_fallback_url="https://spare.example.org/v1")
    assert spare._key() == OTHER


def test_openai_as_the_spare_of_a_local_server_takes_its_own_key():
    assert _spare(embedding_url="http://127.0.0.1:8080/v1", embedding_fallback_url=OPENAI)._key() == FAKE


def test_a_spare_gets_the_key_named_for_it():
    assert _spare(embedding_fallback_url=ELSEWHERE, embedding_fallback_key_env="OPENAI_API_KEY")._key() == FAKE


def test_the_reserve_takes_the_openai_key_only_for_openai():
    first = embeddings.Settings({"embedding_url": ELSEWHERE, "embedding_key_env": "OTHER_KEY"})

    def reserve(url, **more):
        config = {"embedding_reserve_url": url, "embedding_reserve_model": "m2", **more}
        return embeddings.Embedder(embeddings.reserve_settings_from(config, first), environ=ENV)

    assert reserve(OPENAI)._key() == FAKE
    local = reserve("http://127.0.0.1:8080/v1")
    assert local._key() == "" and local.unavailable() == ""
    other = reserve("https://reserve.example.org/v1")
    assert other._key() == "" and "embedding_reserve_key_env" in other.unavailable()
    assert reserve("https://reserve.example.org/v1", embedding_reserve_key_env="OTHER_KEY")._key() == OTHER


# -- where the settings are made -----------------------------------------------------------------------------------------

def _wizard(monkeypatch, provider, answers: dict) -> dict:
    """`hermes memory setup` of Hermes itself: *answers* typed, Enter on every other question."""
    asked = {field["description"]: field["key"] for field in provider.get_config_schema()}
    monkeypatch.setattr(memory_setup, "_curses_select", lambda title, items, default=0, **kw: default)
    monkeypatch.setattr(memory_setup, "_prompt", lambda label, default=None, secret=False:
                        answers.get(asked[label], default or ""))
    saved: dict = {}
    assert memory_setup._prompt_schema_fields("holographic", provider.get_config_schema(), saved, {})
    return saved


@pytest.mark.parametrize("url, key", [("http://127.0.0.1:11434/v1", ""), (ELSEWHERE, ""), (OPENAI, FAKE)])
def test_the_wizard_names_no_openai_key_for_another_address(tmp_path, monkeypatch, url, key):
    provider = HolographicMemoryProvider({"db_path": str(tmp_path / "w.db")})
    saved = _wizard(monkeypatch, provider, {"embedding_url": url})
    assert embeddings.Embedder(embeddings.Settings(saved), environ=ENV)._key() == key


def test_the_wizard_keeps_a_variable_named_before(tmp_path, monkeypatch):
    provider = HolographicMemoryProvider({"db_path": str(tmp_path / "w.db"), "embedding_key_env": "OTHER_KEY"})
    assert _wizard(monkeypatch, provider, {})["embedding_key_env"] == "OTHER_KEY"


def test_the_desktop_form_submitted_as_shown_names_no_openai_key(_isolated_hermes_home):
    from hermes_plugin_holographic.config_schema import CONFIG_SCHEMA
    shown = {field.key: field.default for field in CONFIG_SCHEMA.fields if field.default}
    HolographicMemoryProvider().write_config_fields({**shown, "embeddings": "on", "embedding_url": "http://127.0.0.1:11434/v1"},
                                                    str(_isolated_hermes_home))
    saved = HolographicMemoryProvider().read_config_fields(str(_isolated_hermes_home))["values"]
    assert embeddings.Embedder(embeddings.Settings(saved), environ=ENV)._key() == ""


# -- a key or a login where neither belongs --------------------------------------------------------------------------------

@pytest.mark.parametrize("key", ["hf_" + "aBcDeFgHiJ" * 3 + "aBcD", "npm_" + "aBcDeFgHiJ" * 3 + "123456"])
def test_a_key_pasted_where_its_name_goes_is_refused_and_not_shown(key):
    assert not embeddings.valid_key_env_name(key)
    assert _embedder(embedding_url=ELSEWHERE, embedding_key_env=key).unavailable() == embeddings.KEY_ENV_NAME_ERROR


@pytest.mark.parametrize("url", ["https://someone:hunter2pw@embeddings.example.com/v1", "https://someone@embeddings.example.com/v1",
                                 "http://someone:hunter2pw@127.0.0.1:8080/v1", "https://:hunter2pw@api.openai.com/v1"])
def test_an_address_with_a_login_is_refused_and_not_shown(tmp_path, monkeypatch, caplog, url):
    embedder = _embedder(embedding_url=url, embedding_key_env="OTHER_KEY")
    why = embedder.unavailable()
    assert "embedding_url" in why and "password" in why
    assert embedder.embed(["the office plant"]) is None and embedder.calls == 0
    with caplog.at_level(logging.DEBUG):
        shown = json.dumps(_turn(tmp_path, monkeypatch, embedding_url=url)) + caplog.text
    assert "someone" not in shown and "hunter2pw" not in shown


def test_a_query_in_the_address_stays():
    embedder = _embedder(embedding_url="https://embeddings.example.com/v1?deployment=d1&mail=a@b.example",
                         embedding_key_env="OTHER_KEY")
    assert embedder.unavailable() == ""
    assert embedder._url == "https://embeddings.example.com/v1/embeddings?deployment=d1&mail=a@b.example"


def test_an_unreadable_port_is_refused_not_a_crash():
    embedder = _embedder(embedding_url="https://api.openai.com:abc/v1")
    assert embedder.unavailable() and embedder._key() == ""

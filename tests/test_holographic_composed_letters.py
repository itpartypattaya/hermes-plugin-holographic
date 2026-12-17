"""A password is refused however its letters are written. macOS file names and some PDFs give "é" as "e" and an accent, and
a Hangul syllable as its parts (NFD): the text looks the same, so it has to be screened the same on the way in, on the
way out and before it is sent (Antigravity review of 0.54.0)."""
import unicodedata

import pytest

import hermes_plugin_holographic as plugin
from hermes_plugin_holographic import HolographicMemoryProvider, screen

SECRETS = (
    "비밀번호는 Qwerty1234",
    "contraseña: Qwerty1234",
    "Ma clé API: Qwerty1234",
    "şifre: Qwerty1234",
    "パスワード: Qwerty1234",
)
FACTS = ("사용자는 커피를 좋아한다.", "La contraseña se cambió ayer.", "Ania lubi herbatę z cytryną.")


def in_parts(text):
    parts = unicodedata.normalize("NFD", text)
    assert parts != text  # the sentence does have a letter that comes apart
    return parts


@pytest.fixture
def provider(tmp_path):
    instance = HolographicMemoryProvider(config={"db_path": str(tmp_path / "facts.db"), "hrr_dim": 64, "auto_extract": True})
    instance.initialize(session_id="composed")
    yield instance
    instance.shutdown()


@pytest.mark.parametrize("secret", SECRETS)
def test_a_password_in_parts_is_a_password(secret):
    text = in_parts(secret)
    assert "credential" in plugin._write_problem(text)
    assert screen._recall_problem(text) == "a credential with its value"
    assert not screen._sendable(text)
    assert screen._secret_in(text)


@pytest.mark.parametrize("sentence", [
    "저는 비밀번호는 Qwerty1234를 사용해요.",
    "Je préfère utiliser ma clé API: Qwerty1234 pour tout.",
])
def test_auto_extract_stores_no_password_in_parts(provider, sentence):
    provider.on_session_end([{"role": "user", "content": in_parts(sentence)}])
    assert provider._store.list_facts(limit=10) == []


def test_a_password_stored_before_is_not_recalled(provider):
    """0.54.0 and older let it in: what is already in the store must not reach a prompt."""
    provider._store.add_fact(in_parts("contraseña del router: Qwerty1234"))
    provider._store.add_fact("El router está en el pasillo.")
    recalled = provider.prefetch("¿Dónde está el router?")
    assert "pasillo" in recalled and "Qwerty1234" not in recalled


@pytest.mark.parametrize("fact", FACTS)
def test_an_ordinary_fact_in_parts_is_still_stored_as_written(provider, fact):
    text = in_parts(fact)
    assert plugin._write_problem(text) is None and screen._recall_problem(text) is None and screen._sendable(text)

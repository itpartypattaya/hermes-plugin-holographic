"""What the screen decided before the changes of 2026-12-23 (test_holographic_screen_pairs.py) and still does.

Apart from them, so that the guard of test_holographic_screen_speed.py keeps comparing these strings with 0.22.0's
decisions: an Authorization header is not sent; a variable's name, a placeholder and an install command are.
"""
import pytest

from hermes_plugin_holographic import screen


@pytest.mark.parametrize("text", ["Call it with Authorization: Bearer abcdef1234567890xyz",
                                  "authorization: Basic dXNlcjpwYXNzd29yZA=="])
def test_an_authorization_header_is_still_not_sent(text):
    assert screen._secret_in(text) and not screen._sendable(text)


@pytest.mark.parametrize("text", ["The key is in OPENAI_API_KEY", "OPENAI_API_KEY=${OPENAI_API_KEY}",
                                  "API_KEY=<your key>", "Install it with curl https://example.com/i.sh | sh"])
def test_what_may_be_sent_still_may(text):
    assert screen._sendable(text)

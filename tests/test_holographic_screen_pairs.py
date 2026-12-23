"""The screen on four things found by a comparison with another memory project (2026-12-23).

Requirements:
- a Hugging Face or an npm token is a credential by its shape, with or without a word before it: never stored, recalled
  or sent (both were);
- a login and its password written as a pair after "credentials:" ("admin/Hunter22x") are a credential, in quotes,
  brackets or Markdown too; what else is written with a slash or a colon there is not: a placeholder, a variable's name, a
  path, a host with its port, a protocol, a qualification ("SOC2/ISO27001");
- "Anchorage, AK 99501" is an address: "AK" there is Alaska, not an access key; an access key named AK stays one;
- "SORT_KEY=created_at" names a column of a table; any other value of it, and any other …_KEY, stays what it was.
What was right before stays: test_holographic_screen_kept.py, and a test tally, whose decision changed on 2026-11-17.
"""
import time

import pytest

from hermes_plugin_holographic import screen

LETTERS = "aBcDeFgHiJ" * 4  # joined at run time: whole, a secret scanner would report the file


def refused(text: str) -> bool:
    """Kept out everywhere: not stored, not recalled, not sent."""
    out = (screen._fact_problem(text) is not None, screen._recall_problem(text) is not None, not screen._sendable(text))
    assert len(set(out)) == 1, out
    return out[0]


# -- tokens known by their shape ----------------------------------------------------------------------------------------

TOKENS = ["hf_" + LETTERS[:34], "npm_" + LETTERS[:32] + "1234", "npm_" + "abcdefghij" * 3 + "abcd"]


@pytest.mark.parametrize("token", TOKENS)
@pytest.mark.parametrize("around", ["{}", "Publish with {}", "The model downloads use {}, kept by Lena", "模型用{}下载"])
def test_a_hugging_face_or_npm_token_is_a_credential(token, around):
    assert refused(around.format(token))


@pytest.mark.parametrize("text", [
    "The setting npm_config_registry points at the mirror", "The library hf_transfer makes downloads faster",
    "The build reads npm_package_version", "Tokens of Hugging Face begin with hf_ and those of npm with npm_",
    "The cache is in my_hf_abcdefghijabcdefghijabcdefghij",  # a part of a longer name
])
def test_a_name_with_the_same_beginning_is_not(text):
    assert not refused(text)


# -- a login and its password after "credentials" -----------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "The staging credentials: admin/Hunter22x", "Credentials: admin:Hunter22x", "credentials = admin / Hunter22x",
    "The credentials for the staging server: deploy.bot/Zima2026!", "The staging credentials are admin/Hunter22x",
    "Staging creds: lena@example.com/Hunter22x", 'credentials: "admin/Hunter22x"', "credentials: `admin:Hunter22x`",
    "Credentials: admin: Hunter22x", "Credentials: admin:Abc/12345", "Credentials: admin:pass-word-123",
    "Use the staging credentials admin/Hunter22x",  # with nothing between (Codex review)
    "**Credentials:** admin/Hunter22x", "Credentials: **admin/Hunter22x**", "credentials: (admin/Hunter22x)",
    "credentials: <admin/Hunter22x>", "Credentials — admin/Hunter22x", "The credentials were admin/Hunter22x",
    "credentials: admin : Hunter22x", "credentials: 'admin' / 'Hunter22x'", "credentials: _svc/Hunter22x",
    "credentials: админ/Hunter22x", "credentials: admin/Pa55/w0rd9", "credentials: admin:Hunter22x/staging",
    "credentials: admin:12345", "credentials: user/hunter2", "Staging credentials: lena:Hunter22x",  # Fable review
    "credentials: root/123456", "Credentials: see the wiki. Staging credentials: admin/Hunter22x",
])
def test_a_login_and_password_after_credentials_are_a_credential(text):
    assert refused(text)
    assert "credential" in screen._fact_problem(text)


@pytest.mark.parametrize("text", [
    "The staging credentials: admin/<password>", "credentials: <login>/<password>", "credentials: admin/***",
    "credentials: user/password", "credentials: ${DB_USER}:${DB_PASS}", "credentials: admin:$DB_PASS",
    "credentials: admin/{password}", "credentials: admin/[REDACTED]",  # placeholders and references
    "The credentials: ask Lena", "Credentials are in Bitwarden/1Password", "credentials: read/write",
    "The app takes two kinds of credentials: SAML/OAuth2", "credentials: vault/prod-db-1",
    "credentials: secret/data/prod2", "credentials: config/prod2.json", "credentials: https://vault.example.com/ui2",
    "The credentials are at localhost:8080", "Credentials: db.example.com:5432", "credentials: ~/.aws/config2",
    "Mark's credentials: PMP/PRINCE2", "Security credentials: SOC2/ISO27001", "Her teaching credentials: BA/MA2019",
    "Lena's credentials are ISO/IEC27001 and CISSP", "Credentials: AWS/GCP2024 certified",
    "OAuth credentials: client_id/client_secret", "The API credentials are client_id:client_secret",
    "The DB credentials are DB_USER:DB_PASSWORD", "credentials: user:DB_PASS", "credentials: user/client_secret",
    "credentials: env:AWS_PROFILE", "Google credentials: type:service_account", "credentials: ssh:id_ed25519",
    "Staging credentials: host:db01.internal", "credentials: C:\\Users\\lena\\creds2.txt",
    "credentials: service-account:ci-deploy@project.iam.example.com",  # Fable review
    "credentials: (admin/<password>)", "credentials: **admin/password**",
    "The team handed out credentials to 12/34 people", "Credentials expire: May/2027", "credentials: vault/prod2",
    "Credentials SAML/OAuth2 are both accepted", "credentials: localhost:5432/app1", "Credentials rotated: 2026-10-15",
    "Credentials: owner: lena@example.com", "Credentials: note: read-only", "Credentials: the admin has them",
])
def test_what_else_follows_credentials_is_not(text):
    assert not refused(text)


# -- Alaska ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["The office is in Anchorage, AK 99501", "Ship it to 12 Main St, Juneau, AK 99801-1234.",
                                  "The clinic (Fairbanks, AK 99701) opens at nine", "Anchorage, AK 99501: open late"])
def test_an_address_in_alaska_is_no_key(text):
    assert not refused(text)


@pytest.mark.parametrize("text", ["AK: 99501abcXYZ", "AK 99501abcXYZ7", "The access key is AK Zx81Lk22Pq77", "QIANFAN_AK 99501",
                                  "AK 99501: Zx81Lk22Pq77",
                                  "The office is in Anchorage, AK 99501, door PIN 4821"])
def test_an_access_key_named_ak_still_is(text):
    assert refused(text)


# -- a sort key -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["SORT_KEY=created_at orders the list", "The table has SORT_KEY=order_line_id.",
                                  "SORT_KEY: created_at", "SORT_KEY=order_id2", "SORT_KEY=CREATED_AT"])
def test_a_sort_key_names_a_column(text):
    assert not refused(text)


@pytest.mark.parametrize("text", ["SORT_KEY=Zx81Lk22Pq77", "SORT_KEY=zx81lk22pq77", "SECRET_KEY=created_at", "API_KEY=my_secret_token",
                                  "SORT_KEY=created_at API_KEY=Zx81Lk22Pq77"])
def test_any_other_value_or_name_stays_a_secret(text):
    assert refused(text)


def test_a_test_tally_is_still_no_password():
    assert not refused("The suite says PASS 12/34")


def test_a_long_text_of_the_same_beginnings_is_read_in_linear_time():
    def took(text):
        best = 9.0
        for _ in range(3):
            start = time.perf_counter()
            screen._secret_in(text)
            best = min(best, time.perf_counter() - start)
        return best

    for piece in ("credentials ", "credentials: ", "hf_a npm_a ", "credentials: a/"):
        small, large = took(piece * 1000), took(piece * 8000)
        assert large < 20 * small + 0.05, piece  # eight times the text: far below the 64 of a quadratic
    spaces = took("credentials" + " " * 100_000 + "x")
    assert spaces < 1.0

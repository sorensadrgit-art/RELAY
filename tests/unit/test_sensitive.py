"""Credentials and identity records never enter a task (spec M04). Detection is
pattern-based and the rejection never echoes the value."""

import pytest
from fastapi.testclient import TestClient

from relay_api.main import create_app
from relay_api.sensitive import detect
from relay_api.settings import Settings
from tests.conftest import MintToken

SSN = "my ssn is 123-45-6789 please"
CARD = "card 4111 1111 1111 1111 exp 12/29"
CARD_DASHES = "4111-1111-1111-1111"


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        (SSN, ["ssn"]),
        (CARD, ["card"]),
        (CARD_DASHES, ["card"]),
        ("AKIAIOSFODNN7EXAMPLE is the key", ["secret"]),
        ("token sk-abcdefghijklmnopqrstuvwxyz0123", ["secret"]),
        ("ghp_" + "a" * 36, ["secret"]),
        ("xoxb-1234-abcd", ["secret"]),
        ("-----BEGIN RSA PRIVATE KEY-----", ["secret"]),
        ("password: hunter22", ["secret"]),
        ("Password = hunter22", ["secret"]),
        ("wifi_password=hunter22", ["secret"]),
        (f"{SSN} and {CARD}", ["card", "ssn"]),
    ],
)
def test_detects_each_kind(text: str, kinds: list[str]) -> None:
    assert detect(text) == kinds


@pytest.mark.parametrize(
    "text",
    [
        "Registration opens March 1, 2026 and closes April 15, 2026",
        "call (215) 555-0100 or 215-555-0100",
        "Philadelphia PA 19131-1234",
        "order 1234567890",
        "fee $1,234.56 per season",
        "4111 1111 1111 1112",  # fails Luhn
        "https://example.org/programs?id=98765",
        "my password is strong",  # no separator, no value
    ],
)
def test_everyday_numbers_are_not_flagged(text: str) -> None:
    assert detect(text) == []


def _client(settings: Settings) -> TestClient:
    # An engine that is never connected: body validation rejects before any query runs.
    unreachable = "postgresql+asyncpg://relay:relay@127.0.0.1:1/relay"
    return TestClient(create_app(settings.model_copy(update={"api_database_url": unreachable})))


def test_task_with_ssn_is_rejected_without_echo(settings: Settings, mint_token: MintToken) -> None:
    r = _client(settings).post(
        "/v1/tasks",
        json={"objective": SSN},
        headers={"Authorization": f"Bearer {mint_token()}", "Idempotency-Key": "abcdefgh"},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "SENSITIVE_CONTENT"
    assert r.json()["details"] == {"kinds": ["ssn"]}
    assert "123-45-6789" not in r.text


def test_answer_with_card_is_rejected(settings: Settings, mint_token: MintToken) -> None:
    r = _client(settings).post(
        "/v1/tasks/00000000-0000-4000-8000-000000000001/inputs",
        json={"answer": CARD},
        headers={"Authorization": f"Bearer {mint_token()}"},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "SENSITIVE_CONTENT"
    assert "4111" not in r.text


def test_context_url_with_token_is_rejected(settings: Settings, mint_token: MintToken) -> None:
    r = _client(settings).post(
        "/v1/tasks",
        json={
            "objective": "find hours",
            "context_url": "https://x.example/?key=AKIAIOSFODNN7EXAMPLE",
        },
        headers={"Authorization": f"Bearer {mint_token()}", "Idempotency-Key": "abcdefgh"},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "SENSITIVE_CONTENT"


def test_plain_validation_errors_keep_their_code(settings: Settings, mint_token: MintToken) -> None:
    r = _client(settings).post(
        "/v1/tasks",
        json={"objective": ""},
        headers={"Authorization": f"Bearer {mint_token()}", "Idempotency-Key": "abcdefgh"},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "VALIDATION_ERROR"


def test_context_url_with_userinfo_is_rejected(settings: Settings, mint_token: MintToken) -> None:
    r = _client(settings).post(
        "/v1/tasks",
        json={"objective": "find hours", "context_url": "https://me:s3cret@portal.example/"},
        headers={"Authorization": f"Bearer {mint_token()}", "Idempotency-Key": "abcdefgi"},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "SENSITIVE_CONTENT"
    assert "s3cret" not in r.text


@pytest.mark.parametrize(
    "text", ["https://example.org/forgot-password=1", "the password:is", "password: short"]
)
def test_password_pattern_needs_a_secret_shaped_value(text: str) -> None:
    assert detect(text) == []

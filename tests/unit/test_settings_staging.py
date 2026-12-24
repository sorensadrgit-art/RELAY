"""Staging must be a real environment: the compose file sets it, so Settings must accept
it, and the api container must receive the JWT settings it needs to verify anyone."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from relay_api.settings import Settings

COMPOSE = Path(__file__).resolve().parents[2] / "deploy" / "staging" / "compose.yml"


def test_staging_is_a_valid_environment_with_a_dev_key() -> None:
    s = Settings(environment="staging", jwt_dev_public_key_pem="-----BEGIN PUBLIC KEY-----")
    assert s.environment == "staging"


def test_staging_without_any_key_is_refused() -> None:
    with pytest.raises(ValidationError, match="JWKS"):
        Settings(environment="staging")


def test_prod_still_refuses_a_dev_key() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="prod", jwt_jwks_url="https://x/jwks", jwt_dev_public_key_pem="k")


def test_empty_env_value_reads_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    # compose passes ${RELAY_JWT_JWKS_URL:-} through; "" must not become a JWKS client at "".
    monkeypatch.setenv("RELAY_JWT_JWKS_URL", "")
    monkeypatch.setenv("RELAY_JWT_DEV_PUBLIC_KEY_PEM", "")
    assert Settings().jwt_jwks_url is None
    assert Settings().jwt_dev_public_key_pem is None


def test_compose_forwards_jwt_settings_to_the_api() -> None:
    text = COMPOSE.read_text(encoding="utf-8")
    api = text.split("\n  api:\n", 1)[1].split("\n  worker:\n", 1)[0]
    expected = ("JWT_ISSUER", "JWT_AUDIENCE", "JWT_JWKS_URL", "JWT_DEV_PUBLIC_KEY_PEM")
    for var in (f"RELAY_{name}" for name in expected):
        assert f"{var}: ${{{var}" in api, var

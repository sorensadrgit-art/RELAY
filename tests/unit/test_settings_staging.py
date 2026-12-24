"""Staging must be a real environment: the compose file sets it, so Settings must accept
it, and the api container must receive the JWT settings it needs to verify anyone."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from relay_api.auth import TokenVerifier
from relay_api.settings import Settings

COMPOSE = Path(__file__).resolve().parents[2] / "deploy" / "staging" / "compose.yml"


def test_staging_is_a_valid_environment_with_a_dev_key() -> None:
    s = Settings(environment="staging", jwt_dev_public_key_pem="-----BEGIN PUBLIC KEY-----")
    assert s.environment == "staging"


def test_worker_settings_in_staging_or_prod_need_no_jwt_key() -> None:
    # The worker shares Settings and never verifies tokens; only the API needs a key.
    assert Settings(environment="staging").jwt_jwks_url is None
    assert Settings(environment="prod").jwt_jwks_url is None


@pytest.mark.parametrize("env", ["staging", "prod"])
def test_the_api_verifier_refuses_to_start_without_any_key(env: str) -> None:
    with pytest.raises(RuntimeError, match="JWKS"):
        TokenVerifier(Settings(environment=env))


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


def test_compose_forwards_the_role_claim_to_the_api_and_provider_settings_to_the_worker() -> None:
    text = COMPOSE.read_text(encoding="utf-8")
    api = text.split("\n  api:\n", 1)[1].split("\n  worker:\n", 1)[0]
    worker = text.split("\n  worker:\n", 1)[1]
    assert "RELAY_JWT_ROLE_CLAIM: ${RELAY_JWT_ROLE_CLAIM:-role}" in api
    for var in (
        "MODEL_PROVIDER",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "MODEL_COST_CENTS",
        "SEARCH_PROVIDER",
        "TAVILY_API_KEY",
    ):
        assert f"RELAY_{var}: ${{RELAY_{var}" in worker, var
    example = (COMPOSE.parent / ".env.example").read_text(encoding="utf-8")
    for var in ("RELAY_JWT_ROLE_CLAIM", "RELAY_MODEL_PROVIDER", "RELAY_SEARCH_PROVIDER"):
        assert f"{var}=" in example, var

"""Empty environment values (compose `${VAR:-}`) must read as unset, not as ""."""

import pytest

from relay_api.settings import Settings


def test_empty_env_value_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RELAY_OTEL_ENDPOINT", "")
    monkeypatch.setenv("RELAY_JWT_DEV_PUBLIC_KEY_PEM", "")
    s = Settings()
    assert s.otel_endpoint is None
    assert s.jwt_dev_public_key_pem is None


def test_default_gemini_model_is_a_current_free_tier_model() -> None:
    """Google limits the 2.5 models to accounts that already used them; a new key gets a 404."""
    assert Settings().gemini_model == "gemini-3.5-flash-lite"

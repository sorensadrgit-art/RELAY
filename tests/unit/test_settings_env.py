"""Empty environment values (compose `${VAR:-}`) must read as unset, not as ""."""

from pathlib import Path

import pytest
from pydantic import ValidationError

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


def test_the_daily_limits_have_no_number_until_the_owner_sets_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = ("RELAY_DAILY_TASKS_PER_PERSON", "RELAY_DAILY_TASKS_TOTAL")
    for name in names:
        monkeypatch.setenv(name, "")
    unset = Settings()
    assert (unset.daily_tasks_per_person, unset.daily_tasks_total) == (None, None)
    for name in names:
        for wrong in ("0", "-1", "many"):  # to stop all tasks there is the tasks.accept switch
            monkeypatch.setenv(name, wrong)
            with pytest.raises(ValidationError):
                Settings()
        monkeypatch.setenv(name, "")


def test_staging_passes_the_daily_limits_on() -> None:
    staging = Path(__file__).resolve().parents[2] / "deploy" / "staging"
    for name in ("RELAY_DAILY_TASKS_PER_PERSON", "RELAY_DAILY_TASKS_TOTAL"):
        assert f"{name}: ${{{name}:-}}" in (staging / "compose.yml").read_text(encoding="utf-8")
        assert f"\n{name}=\n" in (staging / ".env.example").read_text(encoding="utf-8")

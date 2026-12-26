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


LIMITS = {  # the owner's numbers, 2026-12-25
    "daily_tasks_per_person": 5,
    "daily_tasks_total": 25,
    "gemini_requests_per_day": 400,
    "tavily_credits_per_month": 900,
}


def _limits(s: Settings) -> dict[str, int | None]:
    return {name: getattr(s, name) for name in LIMITS}


@pytest.mark.parametrize("environment", ["staging", "prod"])
def test_the_owners_limits_apply_wherever_other_people_use_it(
    monkeypatch: pytest.MonkeyPatch, environment: str
) -> None:
    for name in LIMITS:
        monkeypatch.setenv(f"RELAY_{name.upper()}", "")  # as compose passes an unset variable
    monkeypatch.setenv("RELAY_ENVIRONMENT", environment)
    assert _limits(Settings()) == LIMITS
    monkeypatch.setenv("RELAY_DAILY_TASKS_TOTAL", "7")
    assert _limits(Settings()) == LIMITS | {"daily_tasks_total": 7}


@pytest.mark.parametrize("environment", ["dev", "test"])
def test_no_limit_on_a_developers_machine(environment: str) -> None:
    assert _limits(Settings(environment=environment)) == dict.fromkeys(LIMITS)  # type: ignore[arg-type]


@pytest.mark.parametrize("name", LIMITS)
@pytest.mark.parametrize("wrong", ["0", "-1", "many"])  # to stop all tasks: tasks.accept
def test_a_limit_is_a_whole_number_of_one_or_more(
    monkeypatch: pytest.MonkeyPatch, name: str, wrong: str
) -> None:
    monkeypatch.setenv(f"RELAY_{name.upper()}", wrong)
    with pytest.raises(ValidationError):
        Settings()


def test_staging_passes_the_limits_on() -> None:
    staging = Path(__file__).resolve().parents[2] / "deploy" / "staging"
    compose = (staging / "compose.yml").read_text(encoding="utf-8")
    api, worker = compose.split("\n  api:\n")[1].split("\n  worker:\n")
    for name, number in LIMITS.items():
        variable = f"RELAY_{name.upper()}"
        assert f"{variable}: ${{{variable}:-}}" in (api if "daily" in name else worker)
        assert f"\n{variable}={number}\n" in (staging / ".env.example").read_text(encoding="utf-8")

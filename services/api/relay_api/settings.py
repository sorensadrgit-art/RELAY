"""All RELAY_* runtime flags. Defaults are the offline, mock-only posture."""

from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Chosen by the owner on 2026-12-25; the environment can set other numbers.
OWNER_LIMITS = {
    "daily_tasks_per_person": 5,
    "daily_tasks_total": 25,
    "gemini_requests_per_day": 400,
    "tavily_credits_per_month": 900,
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RELAY_", extra="ignore", env_ignore_empty=True)

    environment: Literal["dev", "test", "staging", "prod"] = "dev"
    # Admin (migrations). The API never connects with this.
    database_url: str = "postgresql+asyncpg://relay:relay@127.0.0.1:5432/relay"
    # relay_api role (RLS enforced). Unset => the API fails closed with 503.
    api_database_url: str | None = None
    worker_database_url: str | None = (
        None  # relay_worker role; the worker refuses to start without it
    )
    fixture_dir: str = "tests/fixtures"  # mock model / fixture search inputs (P0 offline providers)
    # e2e only: serve tests/fixtures/web for every host instead of the network (test env only)
    fixture_web: bool = False
    web_origins: list[str] = ["http://localhost:3000"]  # browsers allowed to call the API
    jwt_issuer: str = "https://dev.relay.invalid"
    jwt_audience: str = "relay"
    jwt_jwks_url: str | None = None
    jwt_dev_public_key_pem: str | None = None
    # Dotted claim path holding RELAY's role (user|admin); absent means user. Hosted issuers
    # use `role` for their own value (Supabase: "authenticated"), so point this elsewhere,
    # e.g. app_metadata.relay_role.
    jwt_role_claim: str = "role"
    # Providers: mock/fixture are the offline defaults. gemini and tavily are free-tier live
    # adapters; their keys are SecretStr read from env and never printed.
    model_provider: Literal["mock", "gemini"] = "mock"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    # flat reserve charged once per task after intent, against cost_cap_cents
    model_cost_cents: int = 1
    # page text plus links sent per model call; the rest of a longer page is not read
    model_max_page_chars: int = Field(default=60_000, ge=1_000)
    search_provider: Literal["fixture", "tavily"] = "fixture"
    tavily_api_key: SecretStr | None = None
    browser_enabled: bool = False
    browser_time_s: int = 60  # spec default: browser time per visit
    browser_min_text_chars: int = 200  # fetch text shorter than this tries the browser
    browser_executable: str | None = None  # local Chromium; unset uses Playwright's install
    otel_exporter: Literal["none", "console", "otlp"] = "none"
    otel_endpoint: str | None = None  # OTLP/HTTP traces URL, e.g. http://collector:4318/v1/traces
    log_level: str = "INFO"
    max_tool_actions: int = 15
    task_deadline_s: int = 90
    cost_cap_cents: int = 10
    # New tasks per UTC day, Gemini requests per Pacific day, Tavily credits per month. Unset means
    # OWNER_LIMITS in staging and prod, and no limit in dev and test.
    daily_tasks_per_person: int | None = Field(default=None, ge=1)
    daily_tasks_total: int | None = Field(default=None, ge=1)
    gemini_requests_per_day: int | None = Field(default=None, ge=1)
    tavily_credits_per_month: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _limits_wherever_other_people_use_it(self) -> "Settings":
        if self.environment in ("staging", "prod"):
            for name, number in OWNER_LIMITS.items():
                if getattr(self, name) is None:
                    setattr(self, name, number)
        return self

    @model_validator(mode="after")
    def _dev_issuer_never_in_prod(self) -> "Settings":
        if self.environment == "prod" and self.jwt_dev_public_key_pem is not None:
            raise ValueError("RELAY_JWT_DEV_PUBLIC_KEY_PEM must not be set in prod")
        # Key presence is checked by the API's TokenVerifier, not here: the worker shares
        # these settings and never verifies a token.
        return self

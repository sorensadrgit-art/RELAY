"""Model provider boundary. P0 ships only the offline mock (RELAY_MODEL_PROVIDER=mock):
intents come from JSON fixtures, chosen by objective keywords with a deterministic
hash fallback, so tests and demos never call a live model."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_type: Literal["FIND", "NAVIGATE", "COMPARE", "EXTRACT"]
    success_predicate: list[str] = Field(min_length=1)
    constraints: dict[str, str] = Field(default_factory=dict)
    allowed_origins: list[str] = Field(default_factory=list)
    searches: list[str] = Field(default_factory=list)  # COMPARE: one web search for each side
    clarification: str | None = None


def origin_host(origin: str) -> str | None:
    """The host of a site the model named, without "www."; None when it is not a site."""
    try:
        host = urlsplit(origin if "://" in origin else f"//{origin}").hostname or ""
    except ValueError:  # the model made it up: "http://[your-site]"
        return None
    host = host.rstrip(".").removeprefix("www.")
    return host if "." in host else None


MAX_EXCERPT_CHARS = 500


class ClaimDraft(BaseModel):
    """A claim the model proposes from page text; the verifier decides if it holds."""

    model_config = ConfigDict(extra="forbid")

    field: str
    value: str
    excerpt: str = Field(max_length=MAX_EXCERPT_CHARS)


@dataclass(frozen=True)
class MalformedOutput:
    raw: str  # kept for diagnostics only; never written to events or logs
    code: str = "MODEL_OUTPUT_INVALID"  # this and the message are what the person sees
    message: str = "The model returned an unusable plan"


class ProviderLimit(Exception):
    """RELAY's own limit for a provider is reached (relay_worker/quota.py): nothing was sent."""


Take = Callable[[], Awaitable[bool]]  # counts one request; False means the limit is reached


class ModelProvider(Protocol):
    async def propose_intent(
        self, objective: str, context: dict[str, Any], answers: dict[str, str]
    ) -> Intent | MalformedOutput: ...

    async def extract_claims(
        self, objective: str, intent: Intent, text: str
    ) -> list[ClaimDraft]: ...

    def estimate_cost_cents(self, objective: str) -> int: ...


class MockModelProvider:
    def __init__(self, fixture_dir: Path) -> None:
        self._fixtures: list[dict[str, Any]] = [
            json.loads(p.read_text(encoding="utf-8")) for p in sorted(fixture_dir.glob("*.json"))
        ]
        self._fallback: list[dict[str, Any]] = [f for f in self._fixtures if not f.get("match")]
        if not self._fallback:
            raise ValueError(f"{fixture_dir}: need at least one fixture without 'match'")

    def _pick(self, objective: str) -> dict[str, Any]:
        lowered = objective.lower()
        for f in self._fixtures:
            if any(m.lower() in lowered for m in f.get("match", [])):
                return f
        digest = hashlib.sha256(objective.encode()).digest()
        return self._fallback[int.from_bytes(digest[:4], "big") % len(self._fallback)]

    async def propose_intent(
        self, objective: str, context: dict[str, Any], answers: dict[str, str]
    ) -> Intent | MalformedOutput:
        fixture = self._pick(objective)
        if fixture.get("malformed"):
            return MalformedOutput(raw=str(fixture.get("raw", "")))
        try:
            intent = Intent.model_validate(fixture["intent"])
        except (KeyError, ValidationError) as exc:
            return MalformedOutput(raw=str(exc))
        if answers:
            # An answered clarification is resolved; the answers become constraints.
            intent = intent.model_copy(
                update={
                    "clarification": None,
                    "constraints": {
                        **intent.constraints,
                        **{f"answer_{k}": v for k, v in answers.items()},
                    },
                }
            )
        return intent

    def estimate_cost_cents(self, objective: str) -> int:
        # Mock calls are free unless the fixture declares a cost (budget tests).
        return int(self._pick(objective).get("cost_cents", 0))

    async def extract_claims(self, objective: str, intent: Intent, text: str) -> list[ClaimDraft]:
        drafts = [ClaimDraft.model_validate(c) for c in self._pick(objective).get("claims", [])]
        # Grounded like a real extractor: only claims whose excerpt is on this page.
        return [d for d in drafts if d.field in intent.success_predicate and d.excerpt in text]

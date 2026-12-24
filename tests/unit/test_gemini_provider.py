"""Gemini adapter over httpx: request shape, parsing, failure modes, grounding."""

import json
from typing import Any

import httpx
import pytest

from relay_worker.providers.gemini import GeminiModelProvider
from relay_worker.providers.model import Intent, MalformedOutput

PAGE = "Summer Soccer Skills Camp runs July 7-18 at Fairmount Park, Field 3. Fee $120."


def _gemini(text: str, status: int = 200) -> tuple[list[httpx.Request], httpx.MockTransport]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = {"candidates": [{"content": {"parts": [{"text": text}], "role": "model"}}]}
        return httpx.Response(status, json=body if status == 200 else {"error": {"code": status}})

    return seen, httpx.MockTransport(handler)


def _provider(transport: httpx.MockTransport, **kw: Any) -> GeminiModelProvider:
    return GeminiModelProvider("test-key", "gemini-2.5-flash-lite", transport=transport, **kw)


INTENT_JSON = json.dumps(
    {
        "task_type": "FIND",
        "success_predicate": ["program_name", "location"],
        "constraints": [{"key": "city", "value": "Philadelphia"}],
        "allowed_origins": [],
        "clarification": None,
    }
)


@pytest.mark.asyncio
async def test_propose_intent_sends_the_key_in_a_header_and_a_schema_in_the_body() -> None:
    seen, transport = _gemini(INTENT_JSON)
    await _provider(transport).propose_intent("find soccer", {}, {})
    req = seen[0]
    assert req.headers["x-goog-api-key"] == "test-key"
    assert "test-key" not in str(req.url)
    assert str(req.url).endswith("/v1beta/models/gemini-2.5-flash-lite:generateContent")
    body = json.loads(req.content)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseSchema"]["type"] == "OBJECT"
    assert "find soccer" in json.dumps(body["contents"])


@pytest.mark.asyncio
async def test_propose_intent_parses_the_response_and_folds_constraints() -> None:
    _, transport = _gemini(INTENT_JSON)
    intent = await _provider(transport).propose_intent("find soccer", {}, {})
    assert isinstance(intent, Intent)
    assert intent.task_type == "FIND" and intent.constraints == {"city": "Philadelphia"}


@pytest.mark.asyncio
async def test_answers_are_folded_into_constraints_and_clear_the_clarification() -> None:
    _, transport = _gemini(json.dumps({**json.loads(INTENT_JSON), "clarification": "Which city?"}))
    intent = await _provider(transport).propose_intent("find", {}, {"q1": "Philly"})
    assert isinstance(intent, Intent)
    assert intent.clarification is None and intent.constraints["answer_q1"] == "Philly"


@pytest.mark.asyncio
async def test_constraint_pair_without_a_value_is_dropped_not_an_exception() -> None:
    data = json.loads(INTENT_JSON)
    data["constraints"] = [{"key": "city"}, {"key": "state", "value": "PA"}]
    _, transport = _gemini(json.dumps(data))
    intent = await _provider(transport).propose_intent("find", {}, {})
    assert isinstance(intent, Intent)
    assert intent.constraints == {"state": "PA"}


@pytest.mark.asyncio
async def test_non_json_text_is_malformed_output() -> None:
    _, transport = _gemini("Sure! Here is the intent: FIND soccer")
    out = await _provider(transport).propose_intent("find", {}, {})
    assert isinstance(out, MalformedOutput)


@pytest.mark.asyncio
async def test_http_429_is_malformed_output_not_an_exception() -> None:
    _, transport = _gemini("", status=429)
    out = await _provider(transport).propose_intent("find", {}, {})
    assert isinstance(out, MalformedOutput) and "429" in out.raw


@pytest.mark.asyncio
async def test_http_error_reason_names_the_google_status_not_the_message() -> None:
    """A retired model or a restricted key must be diagnosable from the status alone."""
    body = {"error": {"code": 404, "message": "models/x is not found", "status": "NOT_FOUND"}}
    transport = httpx.MockTransport(lambda _req: httpx.Response(404, json=body))
    out = await _provider(transport).propose_intent("find", {}, {})
    assert isinstance(out, MalformedOutput)
    assert out.raw == "http 404 NOT_FOUND"


@pytest.mark.asyncio
async def test_extract_claims_keeps_only_grounded_claims_for_wanted_fields() -> None:
    claims = {
        "claims": [
            {
                "field": "program_name",
                "value": "Summer Soccer Skills Camp",
                "excerpt": "Summer Soccer Skills Camp",
            },
            {"field": "location", "value": "Fairmount Park", "excerpt": "Fairmount Park, Field 9"},
            {"field": "fee", "value": "$120", "excerpt": "Fee $120."},
        ]
    }
    seen, transport = _gemini(json.dumps(claims))
    intent = Intent(task_type="FIND", success_predicate=["program_name", "location"])
    drafts = await _provider(transport).extract_claims("find soccer", intent, PAGE)
    assert [d.field for d in drafts] == ["program_name"]
    assert PAGE in json.loads(seen[0].content)["contents"][0]["parts"][0]["text"]
    assert "Fairmount" not in str(seen[0].url)


@pytest.mark.asyncio
async def test_extract_claims_http_500_is_an_empty_list() -> None:
    _, transport = _gemini("", status=500)
    intent = Intent(task_type="FIND", success_predicate=["program_name"])
    assert await _provider(transport).extract_claims("find", intent, PAGE) == []


def test_estimate_cost_is_the_configured_reserve() -> None:
    _, transport = _gemini(INTENT_JSON)
    assert _provider(transport, cost_cents=3).estimate_cost_cents("anything") == 3

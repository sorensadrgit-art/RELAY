"""Gemini adapter over httpx: request shape, parsing, failure modes, grounding."""

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from relay_worker.providers import gemini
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
    kw.setdefault("retry_delays", (0.0, 0.0))  # the real waits are pinned by their own test
    return GeminiModelProvider("test-key", "gemini-2.5-flash-lite", transport=transport, **kw)


def _replies(*replies: tuple[int, str]) -> tuple[list[httpx.Request], httpx.MockTransport]:
    """One (status, text) per request, in order; the last one repeats."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        status, text = replies[min(len(seen), len(replies) - 1)]
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"code": status, "status": text}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    return seen, httpx.MockTransport(handler)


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


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [429, 503])
async def test_a_transient_status_is_retried_and_the_reply_used(status: int) -> None:
    seen, transport = _replies((status, "BUSY"), (200, INTENT_JSON))
    out = await _provider(transport).propose_intent("find", {}, {})
    assert isinstance(out, Intent) and len(seen) == 2


@pytest.mark.asyncio
async def test_retries_are_bounded() -> None:
    seen, transport = _replies((429, "RESOURCE_EXHAUSTED"))
    out = await _provider(transport).propose_intent("find", {}, {})
    assert isinstance(out, MalformedOutput) and len(seen) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 402, 403, 404])
async def test_a_permanent_status_is_never_retried(status: int) -> None:
    """402 is a depleted prepay balance: Google says not to retry it."""
    seen, transport = _replies((status, "NO"), (200, INTENT_JSON))
    out = await _provider(transport).propose_intent("find", {}, {})
    assert isinstance(out, MalformedOutput) and len(seen) == 1


@pytest.mark.asyncio
async def test_default_backoff_grows_and_stays_far_below_the_job_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waits: list[float] = []

    async def fake_sleep(delay: float) -> None:
        waits.append(delay)

    monkeypatch.setattr("relay_worker.providers.gemini.asyncio.sleep", fake_sleep)
    _, transport = _replies((429, "RESOURCE_EXHAUSTED"))
    await GeminiModelProvider("k", "m", transport=transport).propose_intent("find", {}, {})
    assert len(waits) == 2 and 1.0 <= waits[0] < waits[1]
    assert sum(waits) <= 5.0, "intent runs without a heartbeat under a 30 s lease"


@pytest.mark.asyncio
async def test_calls_and_final_failures_are_counted_even_when_extraction_returns_nothing() -> None:
    """A rate-limited extraction looks like a page without facts; the counter tells them apart."""
    _, transport = _replies((200, INTENT_JSON), (429, "RESOURCE_EXHAUSTED"))
    provider = _provider(transport)
    intent = await provider.propose_intent("find", {}, {})
    assert isinstance(intent, Intent) and not provider.failures
    assert await provider.extract_claims("find", intent, PAGE) == []
    assert provider.calls == 4  # one intent, one extraction with two retries
    assert dict(provider.failures) == {"http 429 RESOURCE_EXHAUSTED": 1}


def _slow(status: int, each_s: float) -> httpx.MockTransport:
    async def handler(_req: httpx.Request) -> httpx.Response:
        await asyncio.sleep(each_s)
        return httpx.Response(status, json={"error": {"code": status, "status": "UNAVAILABLE"}})

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_slow_transient_replies_cannot_stretch_the_intent_past_its_budget() -> None:
    """Three slow 503s each finish inside the request timeout; together they would outlive
    the job lease, which nothing renews while the intent call holds the task row."""
    provider = _provider(_slow(503, 0.2), budget_s=0.3)
    t0 = time.perf_counter()
    out = await provider.propose_intent("find", {}, {})
    assert time.perf_counter() - t0 < 0.5
    assert isinstance(out, MalformedOutput) and out.raw == "timeout after 0.3 s"
    assert dict(provider.failures) == {"timeout after 0.3 s": 1}


@pytest.mark.asyncio
async def test_extraction_is_cut_off_by_the_same_budget() -> None:
    provider = _provider(_slow(503, 0.2), budget_s=0.3)
    intent = Intent(task_type="FIND", success_predicate=["program_name"])
    t0 = time.perf_counter()
    assert await provider.extract_claims("find", intent, PAGE) == []
    assert time.perf_counter() - t0 < 0.5


def test_the_default_budget_leaves_room_inside_the_30_s_job_lease() -> None:
    assert gemini.CALL_BUDGET_S <= 20


def _reply_with_usage(tokens: int | None) -> httpx.Response:
    body: dict[str, Any] = {"candidates": [{"content": {"parts": [{"text": INTENT_JSON}]}}]}
    if tokens is not None:
        body["usageMetadata"] = {"promptTokenCount": tokens, "totalTokenCount": tokens + 50}
    return httpx.Response(200, json=body)


@pytest.mark.asyncio
async def test_input_tokens_are_the_prompt_tokens_gemini_reports() -> None:
    """Google's tokens-per-minute limit counts input tokens, not the reply."""
    provider = _provider(httpx.MockTransport(lambda _req: _reply_with_usage(1234)))
    await provider.propose_intent("find", {}, {})
    await provider.propose_intent("find", {}, {})
    assert provider.input_tokens == 2468


@pytest.mark.asyncio
async def test_input_tokens_are_estimated_when_the_reply_has_no_count() -> None:
    provider = _provider(httpx.MockTransport(lambda _req: _reply_with_usage(None)))
    await provider.propose_intent("x" * 3000, {}, {})
    assert 1000 <= provider.input_tokens <= 1500


@pytest.mark.asyncio
async def test_a_rejected_attempt_and_its_retries_count_as_sent_tokens() -> None:
    """Pacing has to slow down exactly when a 429 says too much was sent."""
    _, transport = _replies((429, "RESOURCE_EXHAUSTED"))
    provider = _provider(transport)
    await provider.propose_intent("x" * 3000, {}, {})
    assert provider.calls == 3 and provider.input_tokens >= 3000


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "usage", ["many", {"promptTokenCount": "many"}, {"promptTokenCount": None}]
)
async def test_an_odd_usage_block_does_not_break_the_reply(usage: Any) -> None:
    body = {"candidates": [{"content": {"parts": [{"text": INTENT_JSON}]}}], "usageMetadata": usage}
    provider = _provider(httpx.MockTransport(lambda _req: httpx.Response(200, json=body)))
    assert isinstance(await provider.propose_intent("find", {}, {}), Intent)
    assert provider.input_tokens > 0


@pytest.mark.asyncio
async def test_both_prompts_name_the_destination_field_the_receipt_opens() -> None:
    """The model names its own fields; a destination under another name is never matched."""
    seen, transport = _replies((200, INTENT_JSON), (200, '{"claims": []}'))
    provider = _provider(transport)
    intent = await provider.propose_intent("where do I register", {}, {})
    assert isinstance(intent, Intent)
    await provider.extract_claims("where do I register", intent, PAGE)
    for request in seen:
        instruction = json.loads(request.content)["systemInstruction"]["parts"][0]["text"]
        assert "destination_url" in instruction
    # Two pages each naming themselves is a conflict, and neither is confirmed.
    assert "never its own address" in instruction


def _quota_429(*quota_ids: str, retry: str | None = None) -> dict[str, Any]:
    details: list[dict[str, Any]] = [
        {
            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
            "violations": [{"quotaId": q} for q in quota_ids],
        }
    ]
    if retry:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry})
    return {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": details}}


def _always(status: int, body: Any) -> httpx.MockTransport:
    return httpx.MockTransport(lambda _r: httpx.Response(status, json=body))


@pytest.mark.parametrize(
    ("ids", "said"),
    [
        (["GenerateRequestsPerDayPerProjectPerModel-FreeTier"], " per day"),
        (["GenerateContentInputTokensPerModelPerMinute-FreeTier"], " per minute"),
        (["GenerateRequestsPerMinutePerProject", "GenerateRequestsPerDayPerProject"], " per day"),
        (["SomethingElse"], ""),
        ([], ""),
    ],
)
async def test_a_429_says_which_quota_ran_out_when_google_does(ids: list[str], said: str) -> None:
    provider = _provider(_always(429, _quota_429(*ids)))
    await provider.propose_intent("find", {}, {})
    assert dict(provider.failures) == {f"http 429 RESOURCE_EXHAUSTED{said}": 1}


async def test_an_exhausted_daily_quota_is_not_retried() -> None:
    provider = _provider(_always(429, _quota_429("GenerateRequestsPerDayPerProject")))
    await provider.propose_intent("find", {}, {})
    assert provider.calls == 1


async def test_no_retry_when_google_asks_for_a_longer_wait_than_the_call_has() -> None:
    body = _quota_429("GenerateRequestsPerMinutePerProject", retry="37.5s")
    provider = _provider(_always(429, body))
    await provider.propose_intent("find", {}, {})
    assert provider.calls == 1


async def test_a_short_wait_google_asks_for_is_respected(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    async def sleep(s: float) -> None:
        waits.append(s)

    monkeypatch.setattr(gemini.asyncio, "sleep", sleep)
    provider = _provider(_always(429, _quota_429(retry="4s")))
    await provider.propose_intent("find", {}, {})
    assert waits == [4.0, 4.0] and provider.calls == 3


@pytest.mark.parametrize(
    "error",
    [None, [], "x", {"details": "x"}, {"details": [None, {"violations": [None, {"quotaId": 3}]}]}]
    + [{"details": [{"retryDelay": d}]} for d in (3, "soon", "-1s", "nan s")],
)
async def test_an_odd_error_body_is_a_failure_not_an_exception(error: Any) -> None:
    provider = _provider(_always(429, {"error": error}))
    assert isinstance(await provider.propose_intent("find", {}, {}), MalformedOutput)
    assert dict(provider.failures) == {"http 429": 1}


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ({"candidates": [{"finishReason": "RECITATION"}]}, "finish RECITATION"),
        (
            {
                "candidates": [
                    {"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": '{"claims": ['}]}}
                ]
            },
            "finish MAX_TOKENS",
        ),
        ({"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}}, "blocked PROHIBITED_CONTENT"),
        ({"candidates": [{"finishReason": "STOP"}]}, "unparseable reply"),
        ({"candidates": [{"finishReason": "page text, not a code"}]}, "unparseable reply"),
        ({"promptFeedback": None, "candidates": None}, "unparseable reply"),
        ([], "unparseable reply"),
    ],
)
async def test_a_reply_without_an_answer_says_why(body: Any, said: str) -> None:
    provider = _provider(_always(200, body))
    await provider.propose_intent("find", {}, {})
    assert dict(provider.failures) == {said: 1}


async def test_the_answer_is_read_across_parts_and_without_the_thoughts() -> None:
    half = len(INTENT_JSON) // 2
    parts = [
        {"text": "Let me think.", "thought": True},
        {"text": INTENT_JSON[:half], "thoughtSignature": "c2ln"},
        {"text": INTENT_JSON[half:]},
    ]
    provider = _provider(_always(200, {"candidates": [{"content": {"parts": parts}}]}))
    assert isinstance(await provider.propose_intent("find", {}, {}), Intent)


async def test_no_deprecated_sampling_parameter_is_sent() -> None:
    """Google: remove temperature, top_p and top_k from all requests to this model."""
    seen, transport = _gemini(INTENT_JSON)
    await _provider(transport).propose_intent("find", {}, {})
    config = json.loads(seen[0].content)["generationConfig"]
    assert set(config) == {"responseMimeType", "responseSchema"}


async def test_a_wait_that_no_longer_fits_keeps_the_429_instead_of_becoming_a_timeout() -> None:
    """Each wait fits the whole budget, both together do not; the 429 is what cools the run down."""
    body = _quota_429("GenerateRequestsPerMinutePerProject", retry="0.6s")
    provider = _provider(_always(429, body), budget_s=1.0)
    await provider.propose_intent("find", {}, {})
    assert dict(provider.failures) == {"http 429 RESOURCE_EXHAUSTED per minute": 1}
    assert provider.calls == 2


TYPESET = "\n".join(
    ["Hours and admission", "Adults", "$29.00", "Open 9 a.m.\u20135 p.m."]
    + ["The museum\u2019s main\u00a0entrance"]
)


async def _quoted(excerpt: str, page: str = TYPESET) -> tuple[list[str], dict[str, int]]:
    claims = {"claims": [{"field": "fact", "value": "x", "excerpt": excerpt}]}
    _, transport = _gemini(json.dumps(claims))
    provider = _provider(transport)
    intent = Intent(task_type="FIND", success_predicate=["fact"])
    drafts = await provider.extract_claims("find", intent, page)
    return [d.excerpt for d in drafts], dict(provider.failures)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("excerpt", "on_page"),
    [
        ("Adults\n$29.00", "Adults\n$29.00"),
        ("Adults $29.00", "Adults\n$29.00"),
        (" Adults  $29.00\n", "Adults\n$29.00"),
        ("Open 9 a.m.-5 p.m.", "Open 9 a.m.\u20135 p.m."),
        ("The museum's main entrance", "The museum\u2019s main\u00a0entrance"),
    ],
)
async def test_a_quote_retyped_with_other_spacing_or_punctuation_becomes_the_pages_own_text(
    excerpt: str, on_page: str
) -> None:
    assert await _quoted(excerpt) == ([on_page], {})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "excerpt", ["Adults $39.00", "Hours Adults", "adults $29.00", "Adults$29.00", "", "  "]
)
async def test_a_quote_with_other_words_is_dropped_and_counted(excerpt: str) -> None:
    assert await _quoted(excerpt) == ([], {"quote not on the page": 1})


@pytest.mark.asyncio
async def test_a_quote_whose_page_text_is_too_long_to_store_is_dropped() -> None:
    assert (await _quoted("a b", "a" + " " * 600 + "b"))[0] == []


async def _claimed(
    item: object, wanted: tuple[str, ...] = ("adult_fee",)
) -> tuple[list[str], dict[str, int]]:
    _, transport = _gemini(json.dumps({"claims": [item]}))
    provider = _provider(transport)
    intent = Intent(task_type="FIND", success_predicate=list(wanted))
    drafts = await provider.extract_claims("find", intent, TYPESET)
    return [d.field for d in drafts], dict(provider.failures)


CLAIM = {"field": "adult_fee", "value": "$29.00", "excerpt": "Adults $29.00"}


@pytest.mark.asyncio
@pytest.mark.parametrize("written", ["Adult_Fee", "adult fee", "adult-fee", " adult_fee "])
async def test_a_field_name_written_differently_is_still_the_field_asked_for(written: str) -> None:
    assert await _claimed({**CLAIM, "field": written}) == (["adult_fee"], {})
    # and it comes back under the name the plan used
    assert await _claimed({**CLAIM, "field": written}, ("Adult fee",)) == (["Adult fee"], {})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("item", "reason"),
    [
        ({**CLAIM, "excerpt": "Adults $29.00 " * 40}, "claim too long or incomplete"),
        ({"field": "adult_fee", "value": "$29.00"}, "claim too long or incomplete"),
        ("adult_fee", "claim too long or incomplete"),
        ({**CLAIM, "field": "parking"}, "claim for another field"),
        ({**CLAIM, "field": "fee"}, "claim for another field"),
    ],
)
async def test_a_claim_that_cannot_be_used_is_counted(item: object, reason: str) -> None:
    assert await _claimed(item) == ([], {reason: 1})


@pytest.mark.asyncio
async def test_the_model_is_told_how_long_a_quote_may_be() -> None:
    seen, transport = _gemini(json.dumps({"claims": []}))
    intent = Intent(task_type="FIND", success_predicate=["adult_fee"])
    await _provider(transport).extract_claims("find", intent, PAGE)
    said = json.loads(seen[0].content)["systemInstruction"]["parts"][0]["text"]
    assert "at most 300 characters" in said


def test_a_null_character_in_an_answer_is_dropped() -> None:
    """Postgres stores none, so one would crash the job."""
    text = '{"a": "x\\u0000y", "b": "\\\\u0000"}'
    reply = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    assert gemini._answer(reply) == {"a": "xy", "b": "\\u0000"}


@pytest.mark.parametrize(
    ("page", "said", "quote"),
    [
        ("| Adults | $30 |\n| Seniors | $20 |", "Adults $30", "Adults | $30"),
        ("| Adults | $30 |", "| Adults | $30 |", "| Adults | $30 |"),
        ("Call [215-555-0100](https://x.example/call) today", "Call 215-555-0100 today", None),
        ("Buy [tickets](https://x.example/t) at $30", "tickets at $30", None),
        ("**Adults:** $30", "Adults: $30", "Adults:** $30"),
    ],
)
def test_a_quote_may_leave_out_the_marks_of_tables_and_links(
    page: str, said: str, quote: str | None
) -> None:
    found = gemini.page_quote(said, page)
    assert found is not None and found in page
    assert quote is None or found == quote


@pytest.mark.parametrize("said", ["Adults $20", "Adults Seniors", "$30 Adults", "|", "* *"])
def test_leaving_out_marks_does_not_make_up_a_quote(said: str) -> None:
    assert gemini.page_quote(said, "| Adults | $30 |\n| Seniors | $20 |") is None


def test_a_page_of_marks_is_searched_quickly() -> None:
    for page in ("[" * 60_000, "](" * 30_000, "[a](b" * 12_000, "| * " * 15_000):
        start = time.perf_counter()
        assert gemini.page_quote("Adults pay $30 at the door", page) is None
        assert time.perf_counter() - start < 1


@pytest.mark.parametrize(
    ("field", "said", "value"),
    [
        ("is_free", "Yes", "free"),
        ("free_admission", "true", "free"),
        ("entrance_fee", "No", "free"),
        ("admission_charge", "none", "free"),
        ("is_free", "No", "No"),
        ("open_on_mondays", "Yes", "Yes"),
        ("adult_fee", "$30", "$30"),
        ("adult_fee", "Yes", "Yes"),
    ],
)
async def test_yes_and_no_to_a_question_about_a_charge_are_read_as_free(
    field: str, said: str, value: str
) -> None:
    page = "Admission is free. Adults $30."
    _, transport = _gemini(
        json.dumps({"claims": [{"field": field, "value": said, "excerpt": "Admission is free."}]})
    )
    intent = Intent(task_type="FIND", success_predicate=[field])
    [draft] = await _provider(transport).extract_claims("q", intent, page)
    assert draft.value == value


async def test_the_plan_names_the_official_sites_and_a_search_for_each_side() -> None:
    plan = {
        "task_type": "COMPARE",
        "success_predicate": ["a_fee", "b_fee"],
        "allowed_origins": ["https://a.example", "https://b.example"],
        "searches": ["a fee", "b fee"],
    }
    seen, transport = _gemini(json.dumps(plan))
    intent = await _provider(transport).propose_intent("compare a and b", {}, {})
    assert isinstance(intent, Intent) and intent.searches == ["a fee", "b fee"]
    body = json.loads(seen[0].content)
    assert "searches" in body["generationConfig"]["responseSchema"]["properties"]
    told = body["systemInstruction"]["parts"][0]["text"]
    assert "allowed_origins" in told and "searches" in told


def test_the_instructions_name_nothing_from_the_heldout_set() -> None:
    """An example taken from the benchmark would teach the model its answers."""
    cases = json.loads((Path(__file__).parents[2] / "benchmark" / "heldout.json").read_text())
    told = (gemini.INTENT_INSTRUCTION + gemini.CLAIMS_INSTRUCTION).lower()
    values = {v.lower() for c in cases for v in c["expect"]["confirmed"].values()} - {"free"}
    hosts = {httpx.URL(u).host.removeprefix("www.") for c in cases for u in c["sources"]}
    compared = {f for c in cases if c["task_type"] == "COMPARE" for f in c["expect"]["confirmed"]}
    assert len(values) > 50 and len(hosts) > 40 and len(compared) > 30
    assert [x for x in values | hosts | compared if x in told] == []


@pytest.mark.parametrize(
    "objective,said,task,fields",
    [
        (
            "Where do I find the zoo's hours?",
            "NAVIGATE",
            "NAVIGATE",
            ["destination_url", "zoo_hours"],
        ),
        ("Where do I find the zoo's hours?", "FIND", "NAVIGATE", ["destination_url", "zoo_hours"]),
        (
            "Where does the park service list ticket prices?",
            "FIND",
            "NAVIGATE",
            ["destination_url", "ticket_prices"],
        ),
        (
            "Where do I check the museum's hours and ticket prices?",
            "NAVIGATE",
            "NAVIGATE",
            ["destination_url", "museum_hours", "ticket_prices"],
        ),
        ("Take me to the ticket page", "NAVIGATE", "NAVIGATE", ["destination_url"]),
        ("Where does the parade start?", "FIND", "FIND", ["zoo_hours", "zoo_phone"]),
        ("What are the zoo's hours?", "FIND", "FIND", ["zoo_hours", "zoo_phone"]),
    ],
)
async def test_where_do_i_asks_for_a_page_and_the_facts_it_names(
    objective: str, said: str, task: str, fields: list[str]
) -> None:
    """In the second live run ten of these looked for the fact on the page, not for the page.
    Since the third run one is the only false VERIFIED left: a "where do I" question that also
    asks for facts must require both the page and those facts. "Where do I find the zoo's
    hours?" needs destination_url AND zoo_hours; the model's own field names are kept, not
    overwritten, so a page that proves only the destination can no longer score VERIFIED
    (heldout navigate-2, the owner's ruling of 2026-12-26: a partial answer does not count)."""
    plan = {
        "task_type": said,
        "success_predicate": [f for f in fields if f != "destination_url"] or ["destination_url"],
    }
    _, transport = _gemini(json.dumps(plan))
    intent = await _provider(transport).propose_intent(objective, {}, {})
    assert isinstance(intent, Intent)
    assert (intent.task_type, intent.success_predicate) == (task, fields)


# --- REV-MC F2: a malformed success_predicate must be MalformedOutput, never an exception ---


@pytest.mark.parametrize(
    "predicate",
    [123, "hours", None, {"hours": True}, 3.5],
)
async def test_a_malformed_predicate_is_never_an_exception(predicate: object) -> None:
    plan = {"task_type": "NAVIGATE", "success_predicate": predicate, "clarification": None}
    _, transport = _gemini(json.dumps(plan))
    out = await _provider(transport).propose_intent("Where do I find the zoo's hours?", {}, {})
    # The module promises "never an exception": unusable plans become MalformedOutput.
    assert isinstance(out, MalformedOutput), f"predicate {predicate!r} must not crash or pass"


async def test_a_string_predicate_is_not_split_into_characters() -> None:
    plan = {"task_type": "FIND", "success_predicate": "hours", "clarification": None}
    _, transport = _gemini(json.dumps(plan))
    out = await _provider(transport).propose_intent("What are the zoo's hours?", {}, {})
    assert isinstance(out, MalformedOutput)


# --- REV-MC F1 closed: the objective's own fact words must appear in the predicate ---


@pytest.mark.parametrize(
    ("objective", "must_cover"),
    [
        (
            "Where do I check the Please Touch Museum's hours and ticket prices?",
            ("hours", "ticket_prices"),
        ),
        ("Where do I find the zoo's hours?", ("hours",)),
        (
            "Where do I find admission prices and hours for the Walker Art Center?",
            ("admission_prices", "hours"),
        ),
        ("Where do I find the IRS phone numbers for telephone assistance?", ("phone_number",)),
        ("Where do I find visiting hours and directions for the cemetery?", ("hours", "address")),
    ],
)
async def test_a_destination_only_reply_still_requires_the_named_facts(
    objective: str, must_cover: tuple[str, ...]
) -> None:
    """The model was taught by an older prompt to reply destination_url alone; whatever
    it replies, the predicate must require every fact the objective names, or a page
    proving only the destination could still score VERIFIED (heldout navigate-2)."""
    plan = {
        "task_type": "NAVIGATE",
        "success_predicate": ["destination_url"],
        "clarification": None,
    }
    _, transport = _gemini(json.dumps(plan))
    intent = await _provider(transport).propose_intent(objective, {}, {})
    assert isinstance(intent, Intent)
    assert intent.task_type == "NAVIGATE"
    assert intent.success_predicate[0] == "destination_url"
    for fact in must_cover:
        assert any(gemini._covers(fact, f) or fact in f for f in intent.success_predicate[1:]), (
            f"{objective!r} must require a {fact} field, got {intent.success_predicate}"
        )


async def test_a_model_that_lists_the_facts_adds_no_duplicates() -> None:
    """When the model already listed matching fields, the guard adds nothing."""
    plan = {
        "task_type": "NAVIGATE",
        "success_predicate": ["destination_url", "museum_hours", "ticket_prices"],
        "clarification": None,
    }
    _, transport = _gemini(json.dumps(plan))
    intent = await _provider(transport).propose_intent(
        "Where do I check the Please Touch Museum's hours and ticket prices?", {}, {}
    )
    assert isinstance(intent, Intent)
    assert intent.success_predicate == [
        "destination_url",
        "museum_hours",
        "ticket_prices",
    ]


async def test_a_pure_navigation_objective_adds_no_facts() -> None:
    """ "Take me to the ticket page" names a page, not facts to check there."""
    plan = {
        "task_type": "NAVIGATE",
        "success_predicate": ["destination_url"],
        "clarification": None,
    }
    _, transport = _gemini(json.dumps(plan))
    intent = await _provider(transport).propose_intent("Take me to the ticket page", {}, {})
    assert isinstance(intent, Intent)
    assert intent.success_predicate == ["destination_url"]


SMOKE_OBJECTIVE = (
    "Find the opening hours of the Free Library of Philadelphia Parkway Central branch"
)


@pytest.mark.asyncio
async def test_a_find_the_facts_objective_is_find_whatever_the_model_says() -> None:
    """Live Run #4: the smoke objective asks for the hours themselves, not a page. The
    model read the leading "Find" as "where to find" and replied NAVIGATE with
    destination_url first; the smoke requires FIND, so a fact-seeking "Find ..." that
    names no page must come back FIND (the NAVIGATE mirror of the where-do-I guard)."""
    plan = {
        "task_type": "NAVIGATE",
        "success_predicate": ["destination_url", "parkway_central_branch_hours"],
        "clarification": None,
    }
    _, transport = _gemini(json.dumps(plan))
    intent = await _provider(transport).propose_intent(SMOKE_OBJECTIVE, {}, {})
    assert isinstance(intent, Intent)
    assert intent.task_type == "FIND"
    assert intent.success_predicate == ["parkway_central_branch_hours"]


@pytest.mark.asyncio
async def test_a_find_the_page_objective_stays_navigate() -> None:
    """ "Find the ticket prices page" seeks the page itself, not the facts on it: the
    model's NAVIGATE is kept, bounding the fact-seeking coercion above."""
    plan = {
        "task_type": "NAVIGATE",
        "success_predicate": ["destination_url"],
        "clarification": None,
    }
    _, transport = _gemini(json.dumps(plan))
    intent = await _provider(transport).propose_intent("Find the ticket prices page", {}, {})
    assert isinstance(intent, Intent)
    assert (intent.task_type, intent.success_predicate) == ("NAVIGATE", ["destination_url"])

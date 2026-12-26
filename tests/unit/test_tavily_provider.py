"""Tavily search adapter over httpx: request shape, URL filtering, failure modes."""

import json
from typing import Any

import httpx

from relay_worker.providers.model import Intent
from relay_worker.providers.tavily import TavilySearchProvider


def _tavily(
    results: list[dict[str, Any]], status: int = 200
) -> tuple[list[httpx.Request], httpx.MockTransport]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = {"query": "q", "results": results, "response_time": 0.5}
        return httpx.Response(status, json=body if status == 200 else {"detail": "boom"})

    return seen, httpx.MockTransport(handler)


INTENT = Intent(task_type="FIND", success_predicate=["program_name"])


async def test_candidates_posts_the_query_with_a_bearer_key_and_returns_urls_in_order() -> None:
    seen, transport = _tavily(
        [
            {"title": "a", "url": "https://phila.gov/soccer", "content": "...", "score": 0.9},
            {
                "title": "b",
                "url": "https://fairmountpark.org/camps",
                "content": "...",
                "score": 0.8,
            },
        ]
    )
    urls = await TavilySearchProvider("tvly-key", transport=transport).candidates(
        "summer soccer program Philadelphia", INTENT
    )
    assert urls == ["https://phila.gov/soccer", "https://fairmountpark.org/camps"]
    req = seen[0]
    assert str(req.url) == "https://api.tavily.com/search"
    assert req.headers["authorization"] == "Bearer tvly-key"
    body = json.loads(req.content)
    assert body["query"] == "summer soccer program Philadelphia" and body["max_results"] == 10
    assert "include_domains" not in body


async def test_allowed_origins_become_include_domains_and_non_http_urls_are_dropped() -> None:
    seen, transport = _tavily(
        [
            {"url": "https://camp-a.example/", "title": "", "content": "", "score": 1},
            {"url": "ftp://camp-b.example/", "title": "", "content": "", "score": 1},
            {"url": "https://camp-a.example/", "title": "", "content": "", "score": 1},
            {"url": "javascript:alert(1)", "title": "", "content": "", "score": 1},
        ]
    )
    intent = Intent(
        task_type="COMPARE",
        success_predicate=["price"],
        allowed_origins=["https://camp-a.example", "https://camp-b.example"],
    )
    urls = await TavilySearchProvider("k", max_results=3, transport=transport).candidates(
        "compare camps", intent
    )
    assert urls == ["https://camp-a.example/"]
    body = json.loads(seen[0].content)
    assert body["include_domains"] == ["camp-a.example", "camp-b.example"]
    assert body["max_results"] == 3


async def test_http_error_yields_no_candidates() -> None:
    _, transport = _tavily([], status=500)
    assert await TavilySearchProvider("k", transport=transport).candidates("x", INTENT) == []


async def test_malformed_body_yields_no_candidates() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not json")

    provider = TavilySearchProvider("k", transport=httpx.MockTransport(handler))
    assert await provider.candidates("x", INTENT) == []


async def test_a_failed_search_is_counted_and_an_empty_one_is_not() -> None:
    """432 is Tavily's "plan limit used up": it must not look like a web without answers."""
    for status, failures in ((432, {"search http 432": 1}), (200, {})):
        _, transport = _tavily([], status=status)
        search = TavilySearchProvider("k", transport=transport)
        assert await search.candidates("x", INTENT) == []
        assert dict(search.failures) == failures


async def test_a_search_that_breaks_or_answers_nonsense_is_counted() -> None:
    def broken(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    for handler, said in (
        (broken, "search transport ReadTimeout"),
        (lambda _r: httpx.Response(200, text="<html>"), "search unparseable reply"),
        (lambda _r: httpx.Response(200, json={"results": "none"}), "search unparseable reply"),
    ):
        search = TavilySearchProvider("k", transport=httpx.MockTransport(handler))
        assert await search.candidates("x", INTENT) == []
        assert dict(search.failures) == {said: 1}


async def test_a_malformed_origin_does_not_break_the_search() -> None:
    seen: list[dict[str, Any]] = []

    def reply(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"results": [{"url": "https://a.example/"}]})

    provider = TavilySearchProvider("k", transport=httpx.MockTransport(reply))
    intent = Intent(
        task_type="FIND",
        success_predicate=["fee"],
        allowed_origins=["http://[your-site]/", "https://a.example"],
    )
    assert await provider.candidates("q", intent) == ["https://a.example/"]
    assert seen[0]["include_domains"] == ["a.example"]


def _by_query(answers: dict[str, list[str]]) -> tuple[list[dict[str, Any]], TavilySearchProvider]:
    seen: list[dict[str, Any]] = []

    def reply(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        key = body["query"] + (" @" if "include_domains" in body else "")
        return httpx.Response(200, json={"results": [{"url": u} for u in answers.get(key, [])]})

    return seen, TavilySearchProvider("k", transport=httpx.MockTransport(reply))


async def test_a_comparison_searches_for_each_side_and_takes_turns() -> None:
    a, b = (
        [f"https://a.example/{n}" for n in range(3)],
        [f"https://b.example/{n}" for n in range(3)],
    )
    seen, search = _by_query({"camp a fee": a, "camp b fee": b})
    intent = Intent(
        task_type="COMPARE", success_predicate=["x"], searches=["camp a fee", "camp b fee", "third"]
    )
    assert (await search.candidates("compare", intent))[:4] == [a[0], b[0], a[1], b[1]]
    assert len(seen) == 2  # each search costs a credit


async def test_only_a_comparison_uses_the_planned_searches() -> None:
    seen, search = _by_query({"the question": ["https://a.example/"]})
    intent = Intent(task_type="FIND", success_predicate=["x"], searches=["p", "q"])
    assert await search.candidates("the question", intent) == ["https://a.example/"]
    assert [b["query"] for b in seen] == ["the question"]


async def test_a_wrong_site_guess_falls_back_to_the_whole_web_once() -> None:
    seen, search = _by_query({"q": ["https://right.example/"]})
    intent = Intent(
        task_type="FIND", success_predicate=["x"], allowed_origins=["www.wrong.example"]
    )
    assert await search.candidates("q", intent) == ["https://right.example/"]
    assert seen[0]["include_domains"] == ["wrong.example"] and len(seen) == 2


async def test_a_failed_search_is_not_repeated_without_the_sites() -> None:
    seen, transport = _tavily([], status=500)
    search = TavilySearchProvider("k", transport=transport)
    intent = Intent(
        task_type="FIND", success_predicate=["x"], allowed_origins=["https://a.example"]
    )
    assert await search.candidates("q", intent) == [] and len(seen) == 1


async def test_a_limit_reached_at_the_second_search_keeps_the_first_result() -> None:
    left = iter([True, False])

    async def take() -> bool:
        return next(left)

    transport = httpx.MockTransport(
        lambda _r: httpx.Response(200, json={"results": [{"url": "https://a.example/"}]})
    )
    search = TavilySearchProvider("k", transport=transport, take=take)
    intent = Intent(task_type="COMPARE", success_predicate=["x"], searches=["a", "b"])
    assert await search.candidates("q", intent) == ["https://a.example/"]


async def test_an_earlier_failure_does_not_switch_off_the_fallback() -> None:
    """One provider serves every task of a worker."""
    seen, search = _by_query({"q": ["https://right.example/"]})
    search.failures["search http 500"] = 1
    intent = Intent(task_type="FIND", success_predicate=["x"], allowed_origins=["wrong.example"])
    assert await search.candidates("q", intent) == ["https://right.example/"]

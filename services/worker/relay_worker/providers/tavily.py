"""Tavily search provider (RELAY_SEARCH_PROVIDER=tavily) over plain httpx.

Returns candidate URLs only; the fetch path still runs every one through UrlPolicy, so
a result on a private or disallowed host is denied there, not here. Any HTTP error or
malformed body yields no candidates; `failures` counts why, so an outage or a used-up plan
(432) is not taken for a web without answers. The key travels as a bearer header; nothing is
logged. Free tier: 1,000 credits a month, one credit per basic search."""

from collections import Counter
from itertools import zip_longest

import httpx

from relay_worker.providers.model import Intent, ProviderLimit, Take, origin_host

ENDPOINT = "https://api.tavily.com/search"
MAX_SEARCHES = 2  # credits a comparison may spend
MAX_QUERY_CHARS = 200


class TavilySearchProvider:
    def __init__(
        self,
        api_key: str,
        *,
        max_results: int = 10,  # one credit, however many
        transport: httpx.AsyncBaseTransport | None = None,
        take: Take | None = None,
    ) -> None:
        self._headers = {"authorization": f"Bearer {api_key}", "content-type": "application/json"}
        self._max = max_results
        self._transport = transport
        self._take = take
        self.failures: Counter[str] = Counter()

    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        """One search, or one for each side of a comparison, taking turns: a single search for
        two institutions often returns pages of only one. When the official sites have nothing,
        the model may have guessed them wrong, so the whole web is asked once."""
        sides = [s.strip()[:MAX_QUERY_CHARS] for s in intent.searches if s.strip()][:MAX_SEARCHES]
        queries = sides if intent.task_type == "COMPARE" and len(sides) > 1 else [objective]
        domains = [d for o in intent.allowed_origins if (d := origin_host(o))]
        found: list[list[str]] = []
        failed = self.failures.total()
        try:
            for query in queries:
                found.append(await self._search(query, domains))
            if domains and not any(found) and self.failures.total() == failed:
                found.append(await self._search(objective, []))
        except ProviderLimit:
            if not any(found):
                raise
        turns = (url for turn in zip_longest(*found) for url in turn if url)
        return list(dict.fromkeys(turns))[: self._max]

    async def _search(self, query: str, domains: list[str]) -> list[str]:
        body: dict[str, object] = {"query": query, "max_results": self._max}
        if domains:
            body["include_domains"] = domains
        if self._take is not None and not await self._take():
            raise ProviderLimit("tavily")
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=20) as client:
                r = await client.post(ENDPOINT, headers=self._headers, json=body)
            if r.status_code != 200:
                return self._failed(f"http {r.status_code}")
            results = r.json()["results"]
        except httpx.HTTPError as exc:
            return self._failed(f"transport {type(exc).__name__}")
        except (ValueError, KeyError, TypeError):
            return self._failed("unparseable reply")
        if not isinstance(results, list):
            return self._failed("unparseable reply")
        urls: list[str] = []
        for item in results:
            url = item.get("url") if isinstance(item, dict) else None
            if isinstance(url, str) and url.startswith(("http://", "https://")) and url not in urls:
                urls.append(url)
        return urls[: self._max]

    def _failed(self, why: str) -> list[str]:
        self.failures[f"search {why}"] += 1
        return []

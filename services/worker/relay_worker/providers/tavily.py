"""Tavily search provider (RELAY_SEARCH_PROVIDER=tavily) over plain httpx.

Returns candidate URLs only; the fetch path still runs every one through UrlPolicy, so
a result on a private or disallowed host is denied there, not here. Any HTTP error or
malformed body yields no candidates; `failures` counts why, so an outage or a used-up plan
(432) is not taken for a web without answers. The key travels as a bearer header; nothing is
logged. Free tier: 1,000 credits a month, one credit per basic search."""

from collections import Counter
from urllib.parse import urlsplit

import httpx

from relay_worker.providers.model import Intent, ProviderLimit, Take

ENDPOINT = "https://api.tavily.com/search"


def _domain(origin: str) -> str | None:
    try:
        return urlsplit(origin).hostname or origin
    except ValueError:  # the model made it up: "http://[your-site]"
        return None


class TavilySearchProvider:
    def __init__(
        self,
        api_key: str,
        *,
        max_results: int = 5,
        transport: httpx.AsyncBaseTransport | None = None,
        take: Take | None = None,
    ) -> None:
        self._headers = {"authorization": f"Bearer {api_key}", "content-type": "application/json"}
        self._max = max_results
        self._transport = transport
        self._take = take
        self.failures: Counter[str] = Counter()

    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        body: dict[str, object] = {"query": objective, "max_results": self._max}
        domains = [d for o in intent.allowed_origins if (d := _domain(o))]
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

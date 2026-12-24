"""Tavily search provider (RELAY_SEARCH_PROVIDER=tavily) over plain httpx.

Returns candidate URLs only; the fetch path still runs every one through UrlPolicy, so
a result on a private or disallowed host is denied there, not here. Any HTTP error or
malformed body yields no candidates. The key travels as a bearer header; nothing is
logged. Free tier: 1,000 credits a month, one credit per basic search."""

from urllib.parse import urlsplit

import httpx

from relay_worker.providers.model import Intent

ENDPOINT = "https://api.tavily.com/search"


class TavilySearchProvider:
    def __init__(
        self,
        api_key: str,
        *,
        max_results: int = 5,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._headers = {"authorization": f"Bearer {api_key}", "content-type": "application/json"}
        self._max = max_results
        self._transport = transport

    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        body: dict[str, object] = {"query": objective, "max_results": self._max}
        domains = [urlsplit(o).hostname or o for o in intent.allowed_origins]
        if domains:
            body["include_domains"] = domains
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=20) as client:
                r = await client.post(ENDPOINT, headers=self._headers, json=body)
            if r.status_code != 200:
                return []
            results = r.json()["results"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return []
        urls: list[str] = []
        for item in results if isinstance(results, list) else []:
            url = item.get("url") if isinstance(item, dict) else None
            if isinstance(url, str) and url.startswith(("http://", "https://")) and url not in urls:
                urls.append(url)
        return urls[: self._max]

"""Search provider boundary. P0 ships only the fixture provider
(RELAY_SEARCH_PROVIDER=fixture): candidate URLs come from a JSON list of
{"match": [keywords], "urls": [...]} entries, never from a live search API."""

import json
from pathlib import Path
from typing import Protocol

from relay_worker.providers.model import Intent


class SearchProvider(Protocol):
    async def candidates(self, objective: str, intent: Intent) -> list[str]: ...


class FixtureSearchProvider:
    def __init__(self, path: Path) -> None:
        self._entries: list[dict[str, list[str]]] = json.loads(path.read_text(encoding="utf-8"))

    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        lowered = objective.lower()
        for entry in self._entries:
            if any(m.lower() in lowered for m in entry.get("match", [])):
                return list(entry.get("urls", []))
        return []

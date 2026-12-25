"""Live smoke for the free-tier providers (the `Live benchmark` workflow, started by hand).

Env: RELAY_GEMINI_API_KEY, RELAY_TAVILY_API_KEY (and optionally RELAY_GEMINI_MODEL).
One intent, one grounded extraction on a small inline text, one search. Prints shapes
and field names only: never keys, never model text beyond the parsed fields."""

import asyncio
import os
import sys

from relay_worker.providers.gemini import GeminiModelProvider
from relay_worker.providers.model import Intent, MalformedOutput
from relay_worker.providers.tavily import TavilySearchProvider

OBJECTIVE = "Find the opening hours of the Free Library of Philadelphia Parkway Central branch"
PAGE = (
    "Parkway Central Library. Hours: Monday to Thursday 9 a.m. to 8 p.m., Friday and "
    "Saturday 9 a.m. to 5 p.m., Sunday closed. Address: 1901 Vine Street, Philadelphia."
)


FAILED: list[str] = []


def _check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILED.append(what)


async def main() -> int:
    gkey, tkey = os.environ.get("RELAY_GEMINI_API_KEY"), os.environ.get("RELAY_TAVILY_API_KEY")
    if not gkey or not tkey:
        print("RELAY_GEMINI_API_KEY and RELAY_TAVILY_API_KEY are required", file=sys.stderr)
        return 2
    model = GeminiModelProvider(gkey, os.environ.get("RELAY_GEMINI_MODEL", "gemini-3.5-flash-lite"))
    intent = await model.propose_intent(OBJECTIVE, {}, {})
    _check(not isinstance(intent, MalformedOutput), "intent parsed under the response schema")
    if isinstance(intent, MalformedOutput):  # http/transport/unparseable, or the first line
        print(f"info reason={intent.raw.splitlines()[0][:80]}")  # of a pydantic error: no text
    else:
        print(f"info task_type={intent.task_type} fields={intent.success_predicate}")
        _check(intent.task_type == "FIND", "objective classified as FIND")
    wanted = Intent(task_type="FIND", success_predicate=["hours", "address"])
    drafts = await model.extract_claims(OBJECTIVE, wanted, PAGE)
    print(f"info claims={[d.field for d in drafts]}")
    _check(
        len(drafts) >= 1 and all(d.excerpt in PAGE for d in drafts), "claims grounded on the page"
    )
    search = TavilySearchProvider(tkey)
    urls = await search.candidates(OBJECTIVE, wanted)
    print(f"info search_results={len(urls)} hosts={sorted({u.split('/')[2] for u in urls})}")
    _check(
        len(urls) >= 1 and all(u.startswith(("http://", "https://")) for u in urls),
        "search returned http(s) urls",
    )
    for why in [*model.failures, *search.failures]:  # status words only
        print(f"info failure={why}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

"""Can a perfect model pass the held-out set? Every case runs through the real worker, the
Gemini adapter and the scorer, with synthetic pages that state the expected facts and a fake
Gemini that answers only from the text it was sent. A case that fails here fails for a reason
of ours, and a live score would blame the model for it."""

import dataclasses
import html
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from relay_api.settings import Settings
from relay_worker.benchmark import Outcome, _fact_kind, score
from relay_worker.main import build_deps, run_once
from relay_worker.policy import UrlPolicy
from relay_worker.providers.gemini import GeminiModelProvider
from relay_worker.providers.model import Intent
from tests.integration.test_orchestrator import _one

REPO = Path(__file__).resolve().parents[2]
CASES = json.loads((REPO / "benchmark" / "heldout.json").read_text(encoding="utf-8"))
UNRELATED = "https://unrelated.example/"


async def _public(host: str) -> list[str]:
    return ["93.184.216.34"]


# One host serves every national park, so its page titles say which park a page is about. The
# wording follows the service's usual form; it was not read from the live pages.
PARKS = {
    "inde": "Independence National Historical Park",
    "vafo": "Valley Forge National Historical Park",
    "gett": "Gettysburg National Military Park",
    "hofu": "Hopewell Furnace National Historic Site",
    "edal": "Edgar Allan Poe National Historic Site",
}


def _title(url: str) -> str:
    park = PARKS.get(urlsplit(url).path.split("/")[1])
    return f"Fees & Passes - {park} (U.S. National Park Service)" if park else "Visit"


def _facts_of(case: dict[str, Any], url: str) -> dict[str, str]:
    """What the page at `url` can answer. "Admission is free" on one museum's site says nothing
    about the other's, so a free admission named after one institution is only on its own."""

    def on(field: str, page: str) -> bool:
        named = f"{urlsplit(page).hostname} {_title(page)}".lower()
        generic = {"admission", "fee", "art", "museum", "museums", "national", "center"}
        return any(len(w) > 2 and w in named for w in set(field.split("_")) - generic)

    return {
        f: v
        for f, v in case["expect"]["confirmed"].items()
        if v != "free" or on(f, url) or not any(on(f, u) for u in case["sources"])
    }


def _oracle(case: dict[str, Any]) -> httpx.MockTransport:
    facts: dict[str, str] = case["expect"]["confirmed"]

    def reply(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        answer: dict[str, Any] = {"task_type": case["task_type"], "success_predicate": [*facts]}
        if "<<<PAGE\n" in sent:
            page = sent.split("<<<PAGE\n")[1].split("\nPAGE>>>")[0]
            address = page.split("Page address: ")[1].split()[0]
            here = _facts_of(case, address)
            found = {
                f: next((line for line in page.splitlines() if v in line), None)
                for f, v in here.items()
            }
            answer = {
                "claims": [
                    {"field": f, "value": facts[f], "excerpt": line}
                    for f, line in found.items()
                    if line
                ]
            }
        part = {"text": json.dumps(answer)}
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [part]}}]})

    return httpx.MockTransport(reply)


def _site(case: dict[str, Any]) -> httpx.MockTransport:
    """The sources state every fact except their own address, as a real page need not link to
    itself; anything else is a page about something different."""
    says = {
        "children_admission": "Admission is free for children.",
        "adult_fee": "Adults: {}",
        "senior_fee": "Seniors: {}",
    }
    filler = "<p>Welcome. Plan ahead, bring the family and enjoy the day with us.</p>" * 5
    hosts = {urlsplit(u).hostname for u in case["sources"]}

    def serve(request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        url = f"https://{host}{request.url.path}"
        lines = [
            says.get(f, "Admission is free." if v == "free" else "Visitor information: {}").format(
                v
            )
            for f, v in _facts_of(case, url).items()
            if f != "destination_url"
        ]
        body = "".join(f"<p>{line}</p>" for line in lines) if host in hosts else ""
        head = f"<head><title>{html.escape(_title(url))}</title></head>"
        page = f"<html>{head}<body><main><h1>Visit</h1>{filler}{body}</main></body></html>"
        return httpx.Response(200, headers={"content-type": "text/html"}, text=page)

    return httpx.MockTransport(serve)


class _Search:
    def __init__(self, case: dict[str, Any]) -> None:
        self._urls = [*case["sources"], UNRELATED]

    async def candidates(self, objective: str, intent: Intent) -> list[str]:
        return self._urls


async def _run_case(
    admin: AsyncEngine,
    worker: AsyncEngine,
    case: dict[str, Any],
    answered: dict[str, Any] | None = None,
) -> Outcome:
    from scripts.benchmark import seed

    async with admin.begin() as conn:
        tid = await seed(conn, case)
    deps = dataclasses.replace(
        build_deps(Settings(environment="test"), worker),
        model=GeminiModelProvider("k", "m", transport=_oracle(answered or case)),
        search=_Search(case),
        url_policy=UrlPolicy(resolver=_public),
        transport=_site(case),
    )
    assert await run_once(worker, deps, f"ceiling:{case['id']}")
    receipt = await _one(admin, "SELECT status, confirmed FROM receipts WHERE task_id = :t", tid)
    confirmed = {c["field"]: c["value"] for c in receipt.confirmed}
    return score(case, receipt.status, confirmed, None)


async def test_a_perfect_model_scores_every_heldout_case(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    assert len(CASES) == 100
    async with admin_engine.begin() as conn:
        await conn.execute(text("DELETE FROM jobs"))
    outcomes = {c["id"]: await _run_case(admin_engine, worker_engine, c) for c in CASES}
    failed = {k: o.reason for k, o in outcomes.items() if not o.correct}
    assert failed == {}
    assert not any(o.false_verified for o in outcomes.values())


async def test_a_free_admission_scores_when_the_model_names_it_like_a_price(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """The model picks the field name before it has read that admission is free."""
    failed, ran = {}, 0
    for case in CASES:
        facts = case["expect"]["confirmed"]
        if "free" not in facts.values():
            continue
        ran += 1
        named = {f"{f}_fee" if v == "free" else f: v for f, v in facts.items()}
        answered = {**case, "expect": {**case["expect"], "confirmed": named}}
        outcome = await _run_case(admin_engine, worker_engine, case, answered)
        if not outcome.correct:
            failed[case["id"]] = outcome.reason
    assert ran == 17 and failed == {}


class _Noisy(_Search):
    """What a real search returns: a guide with other answers first, an old press release of the
    institution, the sources twice, a PDF, and for a destination one more page of the site."""

    def __init__(self, case: dict[str, Any]) -> None:
        self._urls = [GUIDE, *case["sources"][:2]]
        if case["task_type"] == "NAVIGATE":
            source = urlsplit(case["sources"][0])
            self._urls = [GUIDE, case["sources"][0], f"https://{source.hostname}/other-page"]
        first = self._urls[1]
        old = f"https://{urlsplit(first).hostname}{OLD_PATH}"
        self._urls = [GUIDE, old, f"{first}#hours", f"{first}?utm_source=x", *self._urls[2:]]
        self._urls.insert(0, "https://guide.example/map.pdf")


GUIDE = "https://guide.example/"
OLD_PATH = "/press/2019/new-prices"
OTHER = {"money": "$987", "phone": "(999) 555-0199", "url": GUIDE, "text": "9 Wrong Road"}


def _noisy(case: dict[str, Any]) -> tuple[httpx.MockTransport, httpx.MockTransport]:
    """The perfect model and the sources, plus the guide: it states a wrong value for every fact
    and the model reads it out faithfully. Every page of a site calls itself the destination."""
    model, site = _oracle(case), _site(case)
    facts: dict[str, str] = case["expect"]["confirmed"]
    said = {f: OTHER[_fact_kind(f, v)] for f, v in facts.items()}

    def answer(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        if "<<<PAGE\n" not in sent:
            plan = {
                "task_type": case["task_type"],
                "success_predicate": [*facts],
                "allowed_origins": [f"https://{urlsplit(u).hostname}" for u in case["sources"]],
            }
            return _reply(plan)
        address = sent.split("Page address: ")[1].split()[0]
        if address == GUIDE or address.endswith(OLD_PATH):
            lines = {f: f"Page address: {GUIDE}" if v == GUIDE else v for f, v in said.items()}
            if address != GUIDE:
                lines = {f: q for f, q in lines.items() if said[f] != GUIDE}
            return _reply(
                {"claims": [{"field": f, "value": said[f], "excerpt": q} for f, q in lines.items()]}
            )
        if "destination_url" in facts:
            quote = f"Page address: {address}"
            return _reply(
                {"claims": [{"field": "destination_url", "value": address, "excerpt": quote}]}
            )
        return model.handler(request)  # type: ignore[return-value]

    def serve(request: httpx.Request) -> httpx.Response:
        old = request.url.path == OLD_PATH
        if request.headers["host"] != "guide.example" and not old:
            return site.handler(request)  # type: ignore[return-value]
        body = "".join(f"<p>{v}</p>" for v in said.values())
        filler = "<p>Everything about days out, collected by our readers for you.</p>" * 5
        page = f"<html><body><main><h1>Guide</h1>{filler}{body}</main></body></html>"
        return httpx.Response(200, headers={"content-type": "text/html"}, text=page)

    return httpx.MockTransport(answer), httpx.MockTransport(serve)


def _reply(answer: dict[str, Any]) -> httpx.Response:
    part = {"text": json.dumps(answer)}
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [part]}}]})


async def test_a_guide_with_other_answers_does_not_hide_the_right_ones(
    admin_engine: AsyncEngine, worker_engine: AsyncEngine
) -> None:
    """The first live run lost most facts here: any disagreement left a field unconfirmed."""
    from scripts.benchmark import seed

    failed: dict[str, str] = {}
    for case in CASES:
        async with admin_engine.begin() as conn:
            tid = await seed(conn, case)
        model, site = _noisy(case)
        deps = dataclasses.replace(
            build_deps(Settings(environment="test"), worker_engine),
            model=GeminiModelProvider("k", "m", transport=model),
            search=_Noisy(case),
            url_policy=UrlPolicy(resolver=_public),
            transport=site,
        )
        assert await run_once(worker_engine, deps, f"noisy:{case['id']}")
        receipt = await _one(
            admin_engine, "SELECT status, confirmed FROM receipts WHERE task_id = :t", tid
        )
        outcome = score(
            case, receipt.status, {c["field"]: c["value"] for c in receipt.confirmed}, None
        )
        if not outcome.correct or outcome.false_verified:
            failed[case["id"]] = outcome.reason
    print(f"noisy web: {len(CASES) - len(failed)} of {len(CASES)} right")
    assert failed == {}

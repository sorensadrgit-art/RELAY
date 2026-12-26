"""FIND vertical slice. One job run: QUEUED -> RUNNING -> intent -> up to three
candidate pages, each a ToolAction gated by the policy controller -> evidence ->
VERIFYING -> receipt -> terminal state.

Replay safety: ToolActions have a deterministic seq per candidate; a re-run after
a crash skips COMPLETED actions and rebuilds the receipt from their stored
verification results, so no page is fetched twice and no evidence is duplicated.
Page text lives only in memory for the run: events and tool_actions.result hold
user-facing text, codes and <=500-char excerpts."""

import asyncio
import json
from collections.abc import Callable, Coroutine
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from relay_api.domain.events import append_event
from relay_api.domain.states import TaskState
from relay_api.domain.tasks import mark_cancelled, set_state
from relay_api.settings import Settings
from relay_api.telemetry import annotate, span
from relay_worker.adapters.extract import extract_text, model_document, own_words
from relay_worker.adapters.fetch import FetchError, FetchResult, safe_public_fetch
from relay_worker.adapters.site_rules import SiteRules
from relay_worker.browser import BrowserAdapter, BrowserDenied, BrowserResult, BrowserStop
from relay_worker.intent import apply_plan, context_and_answers
from relay_worker.pages import worth_reading
from relay_worker.policy import (
    TOOL_RESERVE_CENTS,
    PolicyController,
    PolicyDenied,
    ToolRequest,
    UrlPolicy,
    Usage,
)
from relay_worker.providers.model import Intent, MalformedOutput, ModelProvider, ProviderLimit
from relay_worker.providers.search import SearchProvider
from relay_worker.queue import Job, heartbeat
from relay_worker.usage import UsageLedger, UsageTotals
from relay_worker.verification.verifier import (
    Claim,
    EvidenceRecord,
    Receipt,
    VerifiedClaim,
    build_receipt,
    classify_source,
    kind_for,
    normalize,
    verify_claims,
)

HEARTBEAT_S = 2.0
POLL_S = 0.5  # revocation check interval while a job runs
CANCEL_GRACE_S = 5.0  # bounded shutdown: an in-flight fetch gets this long, then is force-closed
MAX_PAGES = 3  # read for one task
MAX_CANDIDATES = 6  # tried for one task: a site may refuse, a page may be gone
BROWSER_SEQ_OFFSET = (
    1000  # tool_actions is UNIQUE (task_id, seq); browser visits sit above the fetches
)
STOP_CODES = frozenset(
    {
        "POLICY_DEADLINE",
        "POLICY_BUDGET",
        "POLICY_STEP_LIMIT",
        "NO_CANDIDATES",
        "POLICY_TOOL_DISABLED",
        "PROVIDER_LIMIT",
    }
)
BLOCKED_MESSAGE = (
    "RELAY could not read any page for this request. Try again with a public web page address."
)
STOP_MESSAGES = {
    "POLICY_DEADLINE": "RELAY ran out of time before it could read a page. Try a page address.",
    "POLICY_BUDGET": "The budget ran out before any page was read. Try a narrower request.",
    "POLICY_STEP_LIMIT": "RELAY hit its step limit before reading a page. Try a page address.",
    "POLICY_TOOL_DISABLED": "This capability is switched off right now. Try again later.",
    "PROVIDER_LIMIT": "RELAY has used up its requests for now. Try again later.",
    "BROWSER_LOGIN": "This page needs a sign-in. RELAY never signs in; open the page yourself.",
    "BROWSER_CAPTCHA": "This page asks for a human check (CAPTCHA). Open it yourself to continue.",
    "BROWSER_PAYMENT": "This page asks for payment details. RELAY never enters payment details.",
}
_NOT_READ = "Could not read a page"
_UNREAD = {
    "FETCH_ROBOTS": "Skipped a page: its site asks automated readers to stay out",
    "FETCH_BACKOFF": "Skipped a page: its site asked for a pause",
}
ledger = UsageLedger()
_TERMINAL_FOR = {
    "VERIFIED": TaskState.VERIFIED,
    "PARTIAL": TaskState.PARTIAL,
    "BLOCKED": TaskState.BLOCKED,
}


@dataclass
class Deps:
    settings: Settings
    model: ModelProvider
    search: SearchProvider
    policy: PolicyController
    url_policy: UrlPolicy
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    transport: httpx.AsyncBaseTransport | None = None  # tests only; None means the network
    rules: SiteRules | None = None  # robots.txt and pauses; build_deps always sets it
    browser: BrowserAdapter | None = None  # RELAY_BROWSER_ENABLED; None keeps the fetch-only flow


@dataclass
class _Run:
    task_id: UUID
    objective: str
    context_url: str | None
    deadline_at: datetime
    verified: list[VerifiedClaim] = field(default_factory=list)
    denied: list[str] = field(default_factory=list)
    stop_code: str | None = None
    completed: int = 0


async def run_job(engine: AsyncEngine, job: Job, deps: Deps, cancel: asyncio.Event) -> None:
    watch = asyncio.create_task(_watch(engine, job, cancel))
    try:
        with span("task.run", **{"task.id": str(job.task_id), "worker.id": job.leased_by}):
            await _run(engine, job, deps, cancel)
    finally:
        watch.cancel()
        with suppress(asyncio.CancelledError):
            await watch


async def _run(engine: AsyncEngine, job: Job, deps: Deps, cancel: asyncio.Event) -> None:
    await (
        deps.policy.refresh_flags()
    )  # respects its 5 s ttl; a flipped switch lands by the next job
    async with engine.begin() as conn:
        started = await _start(conn, job.task_id, deps)
        if started is None:
            return
        run, intent = started
        context, answers = await context_and_answers(conn, job.task_id)
    if intent is None:
        # No transaction is open while the model thinks (up to 20 s): Stop needs the task row.
        proposed: Intent | MalformedOutput | None
        try:
            proposed = await _unless_cancelled(
                deps.model.propose_intent(run.objective, context, answers), cancel
            )
        except ProviderLimit:
            proposed = MalformedOutput(
                raw="", code="PROVIDER_LIMIT", message=STOP_MESSAGES["PROVIDER_LIMIT"]
            )
        async with engine.begin() as conn:
            if await _revoked(conn, job.task_id, cancel) or proposed is None:
                return  # run_once ends a task that was asked to stop
            await heartbeat(conn, job.id, job.leased_by, lease_s=30)
            intent = await apply_plan(conn, job.task_id, proposed)
            if intent is None:  # NEEDS_INPUT or BLOCKED: apply_plan() wrote the state and event
                return
            cost = deps.model.estimate_cost_cents(run.objective)
            if cost:
                await ledger.record(conn, job.task_id, est_cost_cents=cost)
    annotate(**{"task.type": intent.task_type})

    candidates = await _candidates(run, intent, deps)
    if not candidates and run.stop_code is None:
        run.stop_code = "NO_CANDIDATES"
        async with engine.begin() as conn:
            await append_event(
                conn, run.task_id, "task.step", {"text": "No pages found for this request"}
            )
    for seq, url in enumerate(candidates, start=1):
        if cancel.is_set() or run.completed >= MAX_PAGES:
            break
        attrs = {
            "tool.name": "safe_public_fetch",
            "tool.seq": seq,
            "url.host": urlsplit(url).hostname,
        }
        with span("tool.action", **attrs):
            await _step(engine, job, run, intent, seq, url, deps, cancel)
        if run.stop_code is not None:
            break

    async with engine.begin() as conn:
        await _finish(conn, job, run, intent, deps)


async def _start(
    conn: AsyncConnection, task_id: UUID, deps: Deps
) -> tuple[_Run, Intent | None] | None:
    task = (
        await conn.execute(
            text("SELECT state, revision, objective, intent FROM tasks WHERE id = :t FOR UPDATE"),
            {"t": task_id},
        )
    ).one()
    state = TaskState(task.state)
    if state == TaskState.QUEUED:
        await set_state(conn, task_id, state, task.revision, TaskState.RUNNING)
        await append_event(conn, task_id, "task.running", {})
    elif state == TaskState.CANCEL_REQUESTED:  # cancelled before any worker picked it up
        await mark_cancelled(conn, task_id, task.revision)
        return None
    elif state != TaskState.RUNNING:  # replay of a job whose task already moved on
        return None
    rows = (
        await conn.execute(
            text(
                "SELECT type, at, payload FROM task_events WHERE task_id = :t "
                "AND type IN ('task.received', 'task.running') ORDER BY seq"
            ),
            {"t": task_id},
        )
    ).all()
    context_url = next(
        (r.payload.get("context_url") for r in rows if r.type == "task.received"), None
    )
    running_at = max(r.at for r in rows if r.type == "task.running")  # this run, not an earlier one
    run = _Run(
        task_id=task_id,
        objective=task.objective,
        context_url=context_url,
        deadline_at=running_at + timedelta(seconds=deps.settings.task_deadline_s),
    )
    intent = Intent.model_validate(task.intent) if task.intent else None
    return run, intent


async def _candidates(run: _Run, intent: Intent, deps: Deps) -> list[str]:
    if intent.task_type == "EXTRACT" and run.context_url:  # the user named the page
        return [run.context_url]
    urls = [run.context_url] if run.context_url else []
    found: list[str] = []
    if not deps.policy.tool_enabled("public_search"):  # M17 kill switch; a named page still reads
        if not urls:
            run.stop_code = "POLICY_TOOL_DISABLED"
        return urls
    try:
        found = await deps.search.candidates(run.objective, intent)
    except ProviderLimit:
        if not urls:  # a page the person named can still be read
            run.stop_code = "PROVIDER_LIMIT"
    # The person's own page stays first, whatever its address looks like.
    ranked = [*urls, *worth_reading(found, deps.clock().year)]
    return list(dict.fromkeys(ranked))[:MAX_CANDIDATES]


async def _step(
    engine: AsyncEngine,
    job: Job,
    run: _Run,
    intent: Intent,
    seq: int,
    url: str,
    deps: Deps,
    cancel: asyncio.Event,
) -> None:
    await deps.policy.refresh_flags()  # a switch flipped mid-job lands within its 5 s ttl
    try:
        url_code = await asyncio.wait_for(
            _url_denial(url, deps),
            timeout=max((run.deadline_at - deps.clock()).total_seconds(), 0),
        )
    except TimeoutError:
        url_code = "POLICY_DEADLINE"
    except PolicyDenied as exc:
        url_code = exc.code
    if cancel.is_set():
        url_code = "POLICY_DEADLINE"
    async with engine.begin() as conn:
        # The task row stays locked until this commits, so a cancel queues behind the
        # dispatch instead of landing between the check and the IN_FLIGHT write; the
        # lease touch fails the transaction if another worker owns the job now.
        if await _revoked(conn, run.task_id, cancel):
            return
        await heartbeat(conn, job.id, job.leased_by, lease_s=30)
        existing = (
            await conn.execute(
                text("SELECT id, state, result FROM tool_actions WHERE task_id = :t AND seq = :s"),
                {"t": run.task_id, "s": seq},
            )
        ).first()
        if (
            existing is not None and existing.state == "COMPLETED"
        ):  # replay: reuse stored verification
            if existing.result.get("stop_code"):  # this page stopped the task before the crash
                run.stop_code = existing.result["stop_code"]
                return
            run.verified.extend(
                VerifiedClaim.model_validate(v) for v in existing.result["verified"]
            )
            run.completed += 1
            return
        if existing is not None and existing.state == "DENIED":
            run.denied.append(existing.result["code"])
            return
        action_id = (
            existing.id if existing is not None else await _propose(conn, run.task_id, seq, url)
        )
        decision = deps.policy.check(
            ToolRequest(
                task_id=run.task_id, tool="safe_public_fetch", input={"url": url}, step=seq
            ),
            _usage(await ledger.read(conn, run.task_id), run),
            deps.clock(),
        )
        code = decision.code if not decision.allowed else url_code
        if code is not None:
            annotate(**{"policy.code": code})
            await _set_action(conn, action_id, "DENIED", {"code": code})
            if code in STOP_CODES:
                run.stop_code = code
            else:
                run.denied.append(code)
                await append_event(
                    conn,
                    run.task_id,
                    "task.step",
                    {
                        "seq": seq,
                        "text": "Skipped a page the policy does not allow",
                        "code": code,
                    },
                )
            return
        await _set_action(conn, action_id, "IN_FLIGHT", None)
        await ledger.record(conn, run.task_id, tool_actions=1)

    try:
        remaining = (run.deadline_at - deps.clock()).total_seconds()
        fetched = await _fetch_or_cancel(url, deps, cancel, remaining)
    except (PolicyDenied, FetchError) as exc:
        if exc.code == "FETCH_DEADLINE":
            run.stop_code = "POLICY_DEADLINE"
        async with engine.begin() as conn:
            await _set_action(conn, action_id, "FAILED", _fetch_failure(exc))
            run.denied.append(exc.code)
            await append_event(
                conn,
                run.task_id,
                "task.step",
                {"seq": seq, "text": _UNREAD.get(exc.code, _NOT_READ), "code": exc.code},
            )
        return

    if fetched is None:  # cancelled mid-flight
        async with engine.begin() as conn:
            await _set_action(conn, action_id, "CANCELLED", None)
        return

    extracted = extract_text(fetched)
    page: FetchResult | BrowserResult = fetched
    page_action_id, body, links = action_id, extracted.text, extracted.links
    if deps.browser is not None and len(body) < deps.settings.browser_min_text_chars:
        with span("tool.action", **{"tool.name": "browser_action", "tool.seq": seq}):
            browsed = await _browse(engine, job, run, seq, url, deps, cancel)
        if cancel.is_set():  # cancelled mid-visit: nothing more to extract from this page
            async with engine.begin() as conn:
                await _set_action(conn, action_id, "CANCELLED", None)
                if browsed is not None:  # the visit finished as the cancel landed
                    await _set_action(conn, browsed[0], "CANCELLED", None)
            return
        if run.stop_code is not None:  # the page needs a human: nothing more to verify here
            async with engine.begin() as conn:
                result = _page_result(fetched, []) | {"stop_code": run.stop_code}  # for a replay
                await _set_action(conn, action_id, "COMPLETED", result)
            return
        if browsed is not None:
            page_action_id, page = browsed
            body, links = page.text, page.links
    # Provenance document: body text, the page's address and title, and its links, so a
    # destination claim must point at this page or at a link it really carries. The answer to
    # "where do I ..." is often the page itself, which need not link to itself.
    body = own_words(body)
    title = own_words(page.title if isinstance(page, BrowserResult) else extracted.title or "")
    own_lines = [f"Page title: {' '.join(title.split())[:200]}"] if title.strip() else []
    links = [f"Page address: {page.url_final}", *own_lines, *links]
    document = "\n".join([body, *links])
    quality = classify_source(page.url_final, intent)
    sent = model_document(body, links, deps.settings.model_max_page_chars)
    try:
        drafts = await deps.model.extract_claims(run.objective, intent, sent)
    except ProviderLimit:
        run.stop_code = "PROVIDER_LIMIT"
        async with engine.begin() as conn:
            for unread in {action_id, page_action_id}:
                await _set_action(conn, unread, "FAILED", {"code": run.stop_code})
        return
    denied_urls = frozenset(
        {
            normalize(d.value, "url")
            for d in drafts
            if kind_for(d.field) == "url" and await _url_denial(d.value, deps) is not None
        }
    )
    async with engine.begin() as conn:
        # Task row before job row, like every other writer: the background heartbeat takes them
        # in that order, and the reverse deadlocks with it.
        await conn.execute(text("SELECT 1 FROM tasks WHERE id = :t FOR UPDATE"), {"t": run.task_id})
        await heartbeat(conn, job.id, job.leased_by, lease_s=30)  # fence: lease lost during fetch?
        claims: list[Claim] = []
        evidence: dict[UUID, EvidenceRecord] = {}
        for draft in drafts:
            ev_id = await conn.scalar(
                text(
                    "INSERT INTO evidence (task_id, tool_action_id, url, retrieved_at, excerpt, "
                    "doc_sha256, source_quality) VALUES (:t, :a, :u, :r, :e, :d, :q) RETURNING id"
                ),
                {
                    "t": run.task_id,
                    "a": page_action_id,
                    "u": page.url_final,
                    "r": page.retrieved_at,
                    "e": draft.excerpt,
                    "d": page.sha256,
                    "q": quality,
                },
            )
            assert isinstance(ev_id, UUID)  # noqa: S101 - RETURNING id
            evidence[ev_id] = EvidenceRecord(
                id=ev_id,
                url=page.url_final,
                retrieved_at=page.retrieved_at,
                excerpt=draft.excerpt,
                doc_sha256=page.sha256,
                source_quality=quality,
            )
            claims.append(Claim(field=draft.field, value=draft.value, evidence_id=ev_id))
        verified = verify_claims(
            claims,
            evidence,
            {page.sha256: document},
            now=deps.clock(),
            denied_urls=denied_urls,
            compared=[*intent.success_predicate, *(c.field for c in claims)]
            if intent.task_type == "COMPARE"
            else (),
        )
        run.verified.extend(verified)
        run.completed += 1
        result = _page_result(fetched, verified)
        if cut := len(document) - len(sent):  # a missed fact may be past the cut
            result["chars_cut"] = cut
        await _set_action(conn, action_id, "COMPLETED", result)
        if page_action_id != action_id:
            await _set_action(conn, page_action_id, "COMPLETED", _page_result(page, []))
        kind = "official" if quality == "OFFICIAL" else "source"
        await append_event(
            conn,
            run.task_id,
            "task.step",
            {"seq": seq, "text": f"Read {kind} page: {urlsplit(page.url_final).hostname}"},
        )


def _fetch_failure(exc: PolicyDenied | FetchError) -> dict[str, Any]:
    if isinstance(exc, FetchError) and exc.code == "FETCH_HTTP_STATUS":
        return {"code": exc.code, "http_status": int(exc.detail)}
    return {"code": exc.code}


def _page_result(
    page: FetchResult | BrowserResult, verified: list[VerifiedClaim]
) -> dict[str, Any]:
    return {
        "url_final": page.url_final,
        "sha256": page.sha256,
        "status": page.status,
        "verified": [v.model_dump(mode="json") for v in verified],
    }


async def _browse(
    engine: AsyncEngine,
    job: Job,
    run: _Run,
    seq: int,
    url: str,
    deps: Deps,
    cancel: asyncio.Event,
) -> tuple[UUID, BrowserResult] | None:
    """The fetch gave too little text: try the gated browser as its own tool action.
    A stop signal (login, CAPTCHA, payment) ends the task; any other failure keeps
    the fetch text and moves on."""
    assert deps.browser is not None  # noqa: S101 - caller checked
    async with engine.begin() as conn:
        if await _revoked(conn, run.task_id, cancel):
            return None
        await heartbeat(conn, job.id, job.leased_by, lease_s=30)
        action_id = await _propose(
            conn, run.task_id, seq + BROWSER_SEQ_OFFSET, url, tool="browser_action"
        )
        decision = deps.policy.check(
            ToolRequest(task_id=run.task_id, tool="browser_action", input={"url": url}, step=seq),
            _usage(await ledger.read(conn, run.task_id), run),
            deps.clock(),
        )
        if not decision.allowed:
            code = decision.code or "POLICY_DENIED"
            annotate(**{"policy.code": code})
            await _set_action(conn, action_id, "DENIED", {"code": code})
            if code in STOP_CODES and code != "POLICY_TOOL_DISABLED":
                run.stop_code = code  # out of time or money ends the task, as on the fetch path
            else:
                run.denied.append(code)  # M17: a disabled browser keeps the fetch-only flow
            return None
        await _set_action(conn, action_id, "IN_FLIGHT", None)
        await ledger.record(
            conn, run.task_id, tool_actions=1, est_cost_cents=TOOL_RESERVE_CENTS["browser_action"]
        )
    try:
        remaining = (run.deadline_at - deps.clock()).total_seconds()
        rendered = await deps.browser.visit(url, deadline_s=remaining, cancel=cancel)
    except BrowserStop as exc:
        run.stop_code = exc.code
        async with engine.begin() as conn:
            await _set_action(conn, action_id, "FAILED", {"code": exc.code})
        return None
    except (BrowserDenied, PolicyDenied) as exc:
        async with engine.begin() as conn:
            if exc.code == "BROWSER_CANCELLED":  # the user stopped the task mid-visit
                await _set_action(conn, action_id, "CANCELLED", None)
                return None
            await _set_action(conn, action_id, "FAILED", {"code": exc.code})
            run.denied.append(exc.code)
            await append_event(
                conn,
                run.task_id,
                "task.step",
                {"seq": seq, "text": "Could not render a page", "code": exc.code},
            )
        return None
    return action_id, rendered


def _usage(totals: UsageTotals, run: _Run) -> Usage:
    return Usage(
        tool_actions=totals.tool_actions,
        est_cost_cents=totals.est_cost_cents,
        deadline_at=run.deadline_at,
    )


async def _url_denial(url: str, deps: Deps) -> str | None:
    """The URL policy is part of the dispatch gate: a denied address never becomes
    IN_FLIGHT. The fetch re-checks every hop, including this one, before connecting."""
    try:
        await deps.url_policy.resolve_and_check(url)
    except PolicyDenied as exc:
        return exc.code
    return None


async def _finish(conn: AsyncConnection, job: Job, run: _Run, intent: Intent, deps: Deps) -> None:
    task = (
        await conn.execute(
            text("SELECT state, revision FROM tasks WHERE id = :t FOR UPDATE"), {"t": run.task_id}
        )
    ).one()
    await heartbeat(conn, job.id, job.leased_by, lease_s=30)  # fenced after the task lock
    state = TaskState(task.state)
    if state == TaskState.CANCEL_REQUESTED:
        await mark_cancelled(conn, run.task_id, task.revision)
        return
    if state != TaskState.RUNNING:
        return
    await set_state(conn, run.task_id, state, task.revision, TaskState.VERIFYING)
    await append_event(conn, run.task_id, "task.verifying", {})
    # Nothing was read: blocked with the reason, never a partial whose every field says
    # "Not published" about pages that were never seen.
    blocked_code = None
    if run.completed == 0:
        blocked_code = run.stop_code or (run.denied[0] if run.denied else None)
    receipt = build_receipt(intent, run.verified, blocked_code, named=run.context_url)
    await write_receipt(conn, run.task_id, receipt)
    target = _TERMINAL_FOR[receipt.status]
    await set_state(conn, run.task_id, TaskState.VERIFYING, task.revision + 1, target)
    # The stream carries the receipt so a client needs no second request to show it.
    payload: dict[str, Any] = {"status": receipt.status, "receipt": receipt.model_dump(mode="json")}
    if run.stop_code is not None:
        payload["stop_code"] = run.stop_code
    if blocked_code is not None:
        payload.update(code=blocked_code, message=STOP_MESSAGES.get(blocked_code, BLOCKED_MESSAGE))
    await append_event(conn, run.task_id, f"task.{receipt.status.lower()}", payload)


async def write_receipt(conn: AsyncConnection, task_id: UUID, receipt: Receipt) -> None:
    await conn.execute(
        text(
            "INSERT INTO receipts (task_id, status, confirmed, uncertain, missing, next_action) "
            "VALUES (:t, :s, CAST(:c AS jsonb), CAST(:u AS jsonb), CAST(:m AS jsonb), "
            "CAST(:n AS jsonb)) "
            "ON CONFLICT (task_id) DO NOTHING"
        ),
        {
            "t": task_id,
            "s": receipt.status,
            "c": json.dumps([c.model_dump(mode="json") for c in receipt.confirmed]),
            "u": json.dumps([c.model_dump(mode="json") for c in receipt.uncertain]),
            "m": json.dumps(receipt.missing),
            "n": json.dumps(receipt.next_action) if receipt.next_action is not None else None,
        },
    )


async def _propose(
    conn: AsyncConnection, task_id: UUID, seq: int, url: str, tool: str = "safe_public_fetch"
) -> UUID:
    # A replay after a crash meets its own earlier row: reuse it rather than fail.
    action_id = await conn.scalar(
        text(
            "INSERT INTO tool_actions (task_id, seq, tool, request, state) "
            "VALUES (:t, :s, :tool, CAST(:r AS jsonb), 'PROPOSED') "
            "ON CONFLICT (task_id, seq) DO UPDATE SET state = 'PROPOSED', result = NULL "
            "RETURNING id"
        ),
        {"t": task_id, "s": seq, "tool": tool, "r": json.dumps({"url": url})},
    )
    assert isinstance(action_id, UUID)  # noqa: S101 - RETURNING id
    return action_id


async def _set_action(
    conn: AsyncConnection, action_id: UUID, state: str, result: dict[str, Any] | None
) -> None:
    await conn.execute(
        text("UPDATE tool_actions SET state = :s, result = CAST(:r AS jsonb) WHERE id = :a"),
        {"s": state, "r": json.dumps(result) if result is not None else None, "a": action_id},
    )


async def _revoked(conn: AsyncConnection, task_id: UUID, cancel: asyncio.Event) -> bool:
    if not cancel.is_set():
        state = await conn.scalar(
            text("SELECT state FROM tasks WHERE id = :t FOR UPDATE"), {"t": task_id}
        )
        if state == TaskState.CANCEL_REQUESTED:
            cancel.set()
    return cancel.is_set()


async def _unless_cancelled[T](work: Coroutine[Any, Any, T], cancel: asyncio.Event) -> T | None:
    """The result of `work`, or None as soon as cancellation is requested."""
    call = asyncio.ensure_future(work)
    waiter = asyncio.ensure_future(cancel.wait())
    try:
        await asyncio.wait({call, waiter}, return_when=asyncio.FIRST_COMPLETED)
        return call.result() if call.done() else None
    finally:
        for pending in (call, waiter):
            pending.cancel()
        await asyncio.gather(call, waiter, return_exceptions=True)


async def _fetch_or_cancel(
    url: str, deps: Deps, cancel: asyncio.Event, deadline_s: float
) -> FetchResult | None:
    """Run the fetch until it ends, the task deadline passes, or cancellation is
    requested; after a request the fetch gets CANCEL_GRACE_S to finish, then is
    force-closed."""
    fetch = asyncio.ensure_future(
        safe_public_fetch(
            url, deps.url_policy, rules=deps.rules, cancel=cancel, transport=deps.transport
        )
    )
    waiter = asyncio.ensure_future(cancel.wait())
    try:
        await asyncio.wait(
            {fetch, waiter}, timeout=max(deadline_s, 0), return_when=asyncio.FIRST_COMPLETED
        )
        if not fetch.done() and not waiter.done():  # the task deadline passed mid-fetch
            fetch.cancel()
            with suppress(asyncio.CancelledError):
                await fetch
            raise FetchError("FETCH_DEADLINE", f"after {deadline_s:.0f}s")
        if not fetch.done():
            await asyncio.wait({fetch}, timeout=CANCEL_GRACE_S)
        if not fetch.done():
            fetch.cancel()
            with suppress(asyncio.CancelledError):
                await fetch
            return None
        try:
            result = fetch.result()
        except FetchError as exc:
            if exc.code == "FETCH_CANCELLED":
                return None
            raise
        return None if cancel.is_set() else result
    finally:
        waiter.cancel()


async def _watch(engine: AsyncEngine, job: Job, cancel: asyncio.Event) -> None:
    """Every POLL_S: revocation check; every HEARTBEAT_S: lease + task.heartbeat."""
    ticks_per_beat = max(1, int(HEARTBEAT_S / POLL_S))
    tick = 0
    while True:
        await asyncio.sleep(POLL_S)
        tick += 1
        async with engine.begin() as conn:
            await _revoked(conn, job.task_id, cancel)
            if tick % ticks_per_beat == 0:
                await heartbeat(conn, job.id, job.leased_by, lease_s=30)
                await append_event(conn, job.task_id, "task.heartbeat", {})

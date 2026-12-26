"""Benchmark harness (spec §10). Seeds every case, runs the worker once per case, scores
deterministically and writes a markdown summary.

Fixture mode (default): benchmark/cases.json against mock pages, mock model, fixture
search. Exit 1 on any false VERIFIED or scoring mismatch.
Live mode (--live): benchmark/heldout.json against real public pages with the providers
RELAY_MODEL_PROVIDER / RELAY_SEARCH_PROVIDER select (keys from the environment). Exit 1 on a false
VERIFIED, 3 when no gate can be read (cases not run, or destinations to check); correctness is
reported against the 90 % target with the set's denominator (100 cases at the target mix). --rpm
spreads model calls between cases to stay under a per-minute quota, --tpm does the same for their
input tokens; --max-minutes stops starting cases when the budget is spent, and so does a provider
that cannot recover (no credits, the day's quota gone, five failing cases in a row).
The report is rewritten after every case, so a killed run still leaves what it measured.

Env: RELAY_DATABASE_URL (admin). CI-only: needs Postgres.
  python scripts/benchmark.py --out benchmark.md
  python scripts/benchmark.py --live --out heldout.md --rpm 10 --max-minutes 60
  python scripts/benchmark.py --live --check --rpm 10   # inputs and keys present, nothing sent
  python scripts/benchmark.py --plan 15 250000 500      # limits: requests/min, tokens/min,
                                                        # requests left today -> start command
  python scripts/benchmark.py --adversarial   # inventory check only, no database"""

import argparse
import asyncio
import dataclasses
import json
import secrets
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from relay_api.migrate import upgrade_to_head
from relay_api.settings import Settings
from relay_worker.benchmark import (
    Outcome,
    Ran,
    check_inventory,
    drive,
    explain,
    live_plan,
    score,
    summarize,
)
from relay_worker.main import build_deps, run_once
from relay_worker.policy import UrlPolicy

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"
HTML = {"content-type": "text/html; charset=utf-8"}
TARGET = {"FIND": 30, "NAVIGATE": 25, "COMPARE": 25, "EXTRACT": 20}  # spec §10 held-out mix
LIVE_NOTE = (
    "Held-out public set, 100 cases at the target mix: live model and search against real pages; "
    "every expected fact was verified by fetching the case's sources on its as_of date. Gate: "
    "zero false VERIFIED. Correctness target 90 % applies to this complete set."
)


async def seed(conn: Any, case: dict[str, Any]) -> uuid.UUID:
    owner = uuid.uuid4()
    await conn.execute(
        text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"), {"o": owner}
    )
    tid = await conn.scalar(
        text(
            "INSERT INTO tasks (owner_id, state, objective, budget, revision) "
            "VALUES (:o, 'QUEUED', :obj, '{}'::jsonb, 1) RETURNING id"
        ),
        {"o": owner, "obj": case["objective"]},
    )
    payload = {
        "objective": case["objective"],
        "context_url": case.get("context_url"),
        "context_artifact_ids": [],
    }
    for seq, ty, p in ((1, "task.received", payload), (2, "task.queued", {})):
        await conn.execute(
            text(
                "INSERT INTO task_events (task_id, seq, type, payload) "
                "VALUES (:t, :s, :ty, CAST(:p AS jsonb))"
            ),
            {"t": tid, "s": seq, "ty": ty, "p": json.dumps(p)},
        )
    await conn.execute(text("INSERT INTO jobs (task_id, state) VALUES (:t, 'queued')"), {"t": tid})
    assert isinstance(tid, uuid.UUID)  # noqa: S101 - RETURNING id
    return tid


def deps_for(case: dict[str, Any], engine: AsyncEngine) -> Any:
    pages = {
        h: (FIXTURES / "web" / n / "index.html").read_bytes() for h, n in case["hosts"].items()
    }

    async def dns(host: str) -> list[str]:
        return ["93.184.216.34"]  # public, so the SSRF policy still runs for real

    def serve(request: httpx.Request) -> httpx.Response:
        body = pages.get(request.headers["host"])
        return httpx.Response(200 if body else 404, headers=HTML, content=body or b"")

    settings = Settings(environment="test")
    return dataclasses.replace(
        build_deps(settings, engine),
        url_policy=UrlPolicy(resolver=dns),
        transport=httpx.MockTransport(serve),
    )


def deps_for_live(engine: AsyncEngine | None) -> Any:
    settings = Settings()  # providers and keys from RELAY_* env; nothing mocked
    if settings.fixture_web:
        raise RuntimeError("live mode uses the network: unset RELAY_FIXTURE_WEB")
    return build_deps(settings, engine)


APP_TABLES = (
    "saved_receipts",
    "context_artifacts",
    "usage_ledger",
    "receipts",
    "evidence",
    "tool_actions",
    "jobs",
    "idempotency_records",
    "task_events",
    "tasks",
    "profiles",
    "audit_events",
    "feature_flags",
    "daily_task_counts",
    "daily_task_totals",
    "provider_usage",
)


async def run(
    cases: list[dict[str, Any]],
    admin_url: str,
    live: bool = False,
    out: Path | None = None,
    rpm: float | None = None,
    tpm: float | None = None,
    budget_s: float | None = None,
) -> tuple[str, dict[str, list[Outcome]]]:
    await upgrade_to_head(admin_url)
    admin = create_async_engine(admin_url, poolclass=NullPool)
    password = secrets.token_urlsafe(16)
    async with admin.begin() as conn:
        await conn.execute(text(f"ALTER ROLE relay_worker WITH LOGIN PASSWORD '{password}'"))
    worker_url = (
        make_url(admin_url).set(username="relay_worker", password=password).render_as_string(False)
    )
    async with admin.begin() as conn:  # leftovers from other suites would be leased first
        await conn.execute(text(f"TRUNCATE {', '.join(APP_TABLES)}"))
    worker = create_async_engine(worker_url, poolclass=NullPool)
    by_type: dict[str, list[Outcome]] = {}
    latencies: list[float] = []
    failures: Counter[str] = Counter()
    input_tokens: list[int] = []
    cut_pages: list[int] = []
    unread: Counter[str] = Counter()
    case_lines: list[str] = []
    cost = touched = unread_in = 0

    async def run_case(case: dict[str, Any]) -> Ran:
        nonlocal cost, touched, unread_in
        async with admin.begin() as conn:
            tid = await seed(conn, case)
        t0 = time.perf_counter()
        deps = deps_for_live(worker) if live else deps_for(case, worker)
        assert await run_once(worker, deps, f"bench:{case['id']}")  # noqa: S101
        latencies.append(time.perf_counter() - t0)
        async with admin.begin() as conn:
            # A crashed job is queued again. Left there, the next case would run it instead of its
            # own, and every case from here on would be scored while still QUEUED.
            crash = await conn.scalar(
                text(
                    "DELETE FROM jobs WHERE task_id = :t AND state <> 'done' RETURNING last_error"
                ),
                {"t": tid},
            )
        async with admin.connect() as conn:
            receipt = (
                await conn.execute(
                    text("SELECT status, confirmed, uncertain FROM receipts WHERE task_id = :t"),
                    {"t": tid},
                )
            ).one_or_none()
            last = await conn.scalar(
                text(
                    "SELECT payload FROM task_events WHERE task_id = :t ORDER BY seq DESC LIMIT 1"
                ),
                {"t": tid},
            )
            cost += (
                await conn.scalar(
                    text("SELECT est_cost_cents FROM usage_ledger WHERE task_id = :t"),
                    {"t": tid},
                )
                or 0
            )
            cut = await conn.scalar(
                text(
                    "SELECT count(*) FROM tool_actions WHERE task_id = :t "
                    "AND result ->> 'chars_cut' IS NOT NULL"
                ),
                {"t": tid},
            )
            not_read = Counter(
                f"http {r['http_status']}" if "http_status" in r else str(r.get("code"))
                for r in await conn.scalars(
                    text(
                        "SELECT result FROM tool_actions WHERE task_id = :t "
                        "AND state IN ('FAILED', 'DENIED') AND result IS NOT NULL"
                    ),
                    {"t": tid},
                )
            )
            asked = await conn.scalar(
                text("SELECT intent -> 'success_predicate' FROM tasks WHERE id = :t"), {"t": tid}
            )
            read = await conn.scalars(
                text(
                    "SELECT result ->> 'url_final' FROM tool_actions WHERE task_id = :t "
                    "AND state = 'COMPLETED' ORDER BY seq"
                ),
                {"t": tid},
            )
            pages = [str(url) for url in read]
            if receipt is None:  # BLOCKED / NEEDS_INPUT write no receipt: read the task
                state = await conn.scalar(text("SELECT state FROM tasks WHERE id = :t"), {"t": tid})
        status = receipt.status if receipt else "CRASHED" if crash else str(state)
        confirmed = {c["field"]: c["value"] for c in (receipt.confirmed if receipt else [])}
        outcome = score(case, status, confirmed, last.get("stop_code") or last.get("code"))
        by_type.setdefault(case["task_type"], []).append(outcome)
        failed: Counter[str] = Counter()
        for provider in (deps.model, deps.search):
            failed.update(getattr(provider, "failures", {}))
        if crash:  # the type only: the message can hold page text
            failed[f"worker {str(crash).split(':')[0]}"] += 1
        failures.update(failed)
        unread.update(not_read)
        unread_in += bool(not_read)
        touched += bool(failed)
        input_tokens.append(int(getattr(deps.model, "input_tokens", 0)))
        cut_pages.append(int(cut or 0))
        why = outcome.reason + (f"; provider {', '.join(failed)}" if failed else "")
        why += f"; {cut} page(s) cut to fit the model" if cut else ""
        why += f"; not read: {', '.join(not_read)}" if not_read else ""
        case_lines.append(f"{case['id']}: {'ok' if outcome.correct else 'FAIL'} ({why})")
        if live and receipt and not outcome.correct:
            async with admin.connect() as conn:
                rows = await conn.execute(
                    text("SELECT id, excerpt FROM evidence WHERE task_id = :t"), {"t": tid}
                )
                quotes = {str(r.id): r.excerpt for r in rows}
            found = explain(asked or [], receipt.confirmed, receipt.uncertain, pages, quotes)
            case_lines[-1] += f" | {found}"
        # flushed per case: a killed run must not take its log lines with it
        print(case_lines[-1], flush=True)
        return Ran(int(getattr(deps.model, "calls", 0)), input_tokens[-1], tuple(failed))

    def report(not_run: int, stopped: str | None) -> str:
        if not live:
            return summarize(by_type, latencies, cost, not_run=not_run)
        settings = Settings()
        return summarize(
            by_type,
            latencies,
            cost,
            providers=f"{settings.model_provider} model, {settings.search_provider} search",
            target=TARGET,
            note=LIVE_NOTE,
            not_run=not_run,
            failures=failures,
            touched=touched,
            input_tokens=input_tokens,
            cut_pages=cut_pages,
            stopped=stopped,
            unread=unread,
            unread_in=unread_in,
            case_lines=case_lines,
        )

    def write(not_run: int, stopped: str | None) -> None:
        if out:
            out.write_text(report(not_run, stopped), encoding="utf-8")

    try:
        not_run, stopped = await drive(cases, run_case, write, rpm=rpm, tpm=tpm, budget_s=budget_s)
    finally:
        await worker.dispose()
        await admin.dispose()
    return report(not_run, stopped), by_type


def positive(value: str) -> float:
    """--rpm 0 would otherwise mean "not paced"."""
    number = float(value)
    if not 0 < number < float("inf"):
        raise argparse.ArgumentTypeError(f"{value} is not above 0")
    return number


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--adversarial", action="store_true")
    ap.add_argument("--live", action="store_true", help="held-out set, live providers")
    ap.add_argument("--check", action="store_true", help="with --live: check inputs, send nothing")
    ap.add_argument(
        "--plan", type=int, nargs=3, metavar=("RPM", "TPM", "RPD_LEFT"), help="limits to inputs"
    )
    ap.add_argument("--rpm", type=positive, help="most model calls a minute, averaged per case")
    ap.add_argument("--tpm", type=positive, help="most input tokens a minute, averaged per case")
    ap.add_argument("--max-minutes", type=positive, help="start no case after this many minutes")
    ap.add_argument("--database-url", default=Settings().database_url)
    args = ap.parse_args()
    if args.plan:
        plan = live_plan(*args.plan)
        for warning in plan.warnings:
            print(("warning: " if plan.command else "no run: ") + warning)
        if plan.command:
            print(plan.command)
        return 0 if plan.command else 1
    if args.live and args.check:
        deps_for_live(None)  # raises on a missing key or a bad RELAY_* value
        print(f"inputs ok: rpm {args.rpm}, tpm {args.tpm}, max {args.max_minutes} minutes")
        return 0
    if args.adversarial:
        entries = json.loads((REPO / "benchmark" / "adversarial.json").read_text(encoding="utf-8"))
        missing = check_inventory(entries, REPO)
        print(f"adversarial inventory: {len(entries)} entries, {len(missing)} missing")
        for m in missing:
            print("  missing:", m)
        return 1 if missing or len(entries) < 20 else 0
    name = "heldout.json" if args.live else "cases.json"
    cases = json.loads((REPO / "benchmark" / name).read_text(encoding="utf-8"))
    md, by_type = asyncio.run(
        run(
            cases,
            args.database_url,
            live=args.live,
            out=args.out,
            rpm=args.rpm,
            tpm=args.tpm,
            budget_s=args.max_minutes * 60 if args.max_minutes else None,
        )
    )
    print(md)
    outs = [o for group in by_type.values() for o in group]
    false_verified = any(o.false_verified for o in outs)
    if args.live:
        ok = sum(o.correct for o in outs)
        if md.startswith("INCOMPLETE"):
            print(f"correct {ok} of the {len(outs)} cases that ran: not a score")
            return 1 if false_verified else 3
        print(f"correct {ok}/{len(cases)} ({100 * ok / len(cases):.0f} %, target 90 %)")
        if false_verified:
            return 1
        return 3 if any(o.to_check for o in outs) else 0
    return 1 if false_verified or any(not o.correct for o in outs) else 0


if __name__ == "__main__":
    raise SystemExit(main())

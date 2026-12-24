"""Benchmark harness (spec §10). Seeds every case, runs the worker once per case, scores
deterministically and writes a markdown summary.

Fixture mode (default): benchmark/cases.json against mock pages, mock model, fixture
search. Exit 1 on any false VERIFIED or scoring mismatch.
Live mode (--live): benchmark/heldout.json against real public pages with the providers
RELAY_MODEL_PROVIDER / RELAY_SEARCH_PROVIDER select (keys from the environment). Exit 1
only on a false VERIFIED; correctness is reported against the 90 % target with the set's
denominator (100 cases at the target mix).

Env: RELAY_DATABASE_URL (admin). CI-only: needs Postgres.
  python scripts/benchmark.py --out benchmark.md
  python scripts/benchmark.py --live --out heldout.md
  python scripts/benchmark.py --adversarial   # inventory check only, no database"""

import argparse
import asyncio
import dataclasses
import json
import secrets
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from relay_api.migrate import upgrade_to_head
from relay_api.settings import Settings
from relay_worker.benchmark import Outcome, check_inventory, score, summarize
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
)


async def run(
    cases: list[dict[str, Any]], admin_url: str, live: bool = False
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
    cost = 0
    try:
        for case in cases:
            async with admin.begin() as conn:
                tid = await seed(conn, case)
            t0 = time.perf_counter()
            deps = deps_for_live(worker) if live else deps_for(case, worker)
            assert await run_once(worker, deps, f"bench:{case['id']}")  # noqa: S101
            latencies.append(time.perf_counter() - t0)
            async with admin.connect() as conn:
                receipt = (
                    await conn.execute(
                        text("SELECT status, confirmed FROM receipts WHERE task_id = :t"),
                        {"t": tid},
                    )
                ).one_or_none()
                last = await conn.scalar(
                    text(
                        "SELECT payload FROM task_events WHERE task_id = :t "
                        "ORDER BY seq DESC LIMIT 1"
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
                if receipt is None:  # BLOCKED / NEEDS_INPUT write no receipt: read the task
                    state = await conn.scalar(
                        text("SELECT state FROM tasks WHERE id = :t"), {"t": tid}
                    )
            status = receipt.status if receipt else str(state)
            confirmed = {c["field"]: c["value"] for c in (receipt.confirmed if receipt else [])}
            out = score(case, status, confirmed, last.get("stop_code") or last.get("code"))
            by_type.setdefault(case["task_type"], []).append(out)
            print(f"{case['id']}: {'ok' if out.correct else 'FAIL'} ({out.reason})")
    finally:
        await worker.dispose()
        await admin.dispose()
    if live:
        settings = Settings()
        md = summarize(
            by_type,
            latencies,
            cost,
            providers=f"{settings.model_provider} model, {settings.search_provider} search",
            target=TARGET,
            note=LIVE_NOTE,
        )
    else:
        md = summarize(by_type, latencies, cost)
    return md, by_type


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--adversarial", action="store_true")
    ap.add_argument("--live", action="store_true", help="held-out set, live providers")
    ap.add_argument("--database-url", default=Settings().database_url)
    args = ap.parse_args()
    if args.adversarial:
        entries = json.loads((REPO / "benchmark" / "adversarial.json").read_text(encoding="utf-8"))
        missing = check_inventory(entries, REPO)
        print(f"adversarial inventory: {len(entries)} entries, {len(missing)} missing")
        for m in missing:
            print("  missing:", m)
        return 1 if missing or len(entries) < 20 else 0
    name = "heldout.json" if args.live else "cases.json"
    cases = json.loads((REPO / "benchmark" / name).read_text(encoding="utf-8"))
    md, by_type = asyncio.run(run(cases, args.database_url, live=args.live))
    print(md)
    if args.out:
        args.out.write_text(md, encoding="utf-8")
    outs = [o for group in by_type.values() for o in group]
    false_verified = any(o.false_verified for o in outs)
    if args.live:
        ok = sum(o.correct for o in outs)
        print(f"correct {ok}/{len(outs)} ({100 * ok / max(len(outs), 1):.0f} %, target 90 %)")
        return 1 if false_verified else 0
    return 1 if false_verified or any(not o.correct for o in outs) else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Fixture benchmark (spec §10, Plan 5 Task 5). Seeds every case in benchmark/cases.json,
runs the worker once per case against mock pages, scores deterministically and writes a
markdown summary. Exit 1 on any false VERIFIED or scoring mismatch.

Env: RELAY_DATABASE_URL (admin). CI-only: needs Postgres.
  python scripts/benchmark.py --out benchmark.md
  python scripts/benchmark.py --adversarial   # inventory check only, no database"""

import argparse
import asyncio
import dataclasses
import json
import secrets
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text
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


async def run(cases: list[dict[str, Any]], admin_url: str) -> tuple[str, bool]:
    await upgrade_to_head(admin_url)
    admin = create_async_engine(admin_url, poolclass=NullPool)
    password = secrets.token_urlsafe(16)
    async with admin.begin() as conn:
        await conn.execute(text(f"ALTER ROLE relay_worker WITH LOGIN PASSWORD '{password}'"))
    worker_url = admin_url.replace(
        admin_url.split("//")[1].split("@")[0], f"relay_worker:{password}"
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
            assert await run_once(worker, deps_for(case, worker), f"bench:{case['id']}")  # noqa: S101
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
            status = receipt.status if receipt else str(last.get("status", "FAILED"))
            confirmed = {c["field"]: c["value"] for c in (receipt.confirmed if receipt else [])}
            out = score(case, status, confirmed, last.get("stop_code"))
            by_type.setdefault(case["task_type"], []).append(out)
            print(f"{case['id']}: {'ok' if out.correct else 'FAIL'} ({out.reason})")
    finally:
        await worker.dispose()
        await admin.dispose()
    md = summarize(by_type, latencies, cost)
    failed = any(not o.correct for outs in by_type.values() for o in outs)
    return md, failed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--adversarial", action="store_true")
    ap.add_argument("--database-url", default=Settings().database_url)
    args = ap.parse_args()
    if args.adversarial:
        entries = json.loads((REPO / "benchmark" / "adversarial.json").read_text(encoding="utf-8"))
        missing = check_inventory(entries, REPO)
        print(f"adversarial inventory: {len(entries)} entries, {len(missing)} missing")
        for m in missing:
            print("  missing:", m)
        return 1 if missing or len(entries) < 20 else 0
    if not args.database_url:
        print("RELAY_DATABASE_URL is required", file=sys.stderr)
        return 2
    cases = json.loads((REPO / "benchmark" / "cases.json").read_text(encoding="utf-8"))
    md, failed = asyncio.run(run(cases, args.database_url))
    print(md)
    if args.out:
        args.out.write_text(md, encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

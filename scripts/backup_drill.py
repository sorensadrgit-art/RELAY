"""Backup/restore drill (Plan 5 Task 6). `seed` writes one known owner's rows; after
pg_dump/pg_restore into a second database, `compare` checks per-table counts and the
receipt digest match. Exit 1 on any difference or when nothing was drilled.

  python scripts/backup_drill.py seed --url postgresql+asyncpg://...
  python scripts/backup_drill.py compare --source URL --restore URL"""

import argparse
import asyncio
import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

NS = uuid.UUID("8f1c7f2e-3b7a-4a7e-9a0b-0d7111000001")
OWNER, TASK = uuid.uuid5(NS, "owner"), uuid.uuid5(NS, "task")
TABLES = (  # every app table (scripts/benchmark.py APP_TABLES); a unit test keeps them equal
    "profiles",
    "tasks",
    "task_events",
    "receipts",
    "tool_actions",
    "evidence",
    "usage_ledger",
    "feature_flags",
    "audit_events",
    "jobs",
    "idempotency_records",
    "context_artifacts",
    "saved_receipts",
    "daily_task_counts",
    "daily_task_totals",
    "provider_usage",
)
RECEIPT = {
    "status": "PARTIAL",
    "confirmed": [{"field": "program_name", "value": "Drill Camp", "kind": "text"}],
    "uncertain": [],
    "missing": [{"field": "fee", "value": "Not published"}],
}


def compare_counts(src: dict[str, int], dst: dict[str, int]) -> list[str]:
    return [f"{t}: {n} != {dst.get(t, 0)}" for t, n in src.items() if n != dst.get(t, 0)]


def verdict(
    src: dict[str, int], dst: dict[str, int], src_digest: str, dst_digest: str
) -> list[str]:
    if not src.get("tasks"):
        return ["source has no tasks: nothing was drilled"]
    problems = compare_counts(src, dst)
    if src_digest != dst_digest:
        problems.append(f"receipt digest {src_digest} != {dst_digest}")
    return problems


async def seed(url: str) -> str:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("INSERT INTO profiles (owner_id) VALUES (:o) ON CONFLICT DO NOTHING"),
                {"o": OWNER},
            )
            await conn.execute(
                text(
                    "INSERT INTO tasks (id, owner_id, state, objective, budget, revision) "
                    "VALUES (:t, :o, 'PARTIAL', 'drill', '{}'::jsonb, 1) ON CONFLICT DO NOTHING"
                ),
                {"t": TASK, "o": OWNER},
            )
            for seq, ty in ((1, "task.received"), (2, "task.partial")):
                await conn.execute(
                    text(
                        "INSERT INTO task_events (task_id, seq, type, payload) "
                        "VALUES (:t, :s, :ty, '{}'::jsonb) ON CONFLICT DO NOTHING"
                    ),
                    {"t": TASK, "s": seq, "ty": ty},
                )
            await conn.execute(
                text(
                    "INSERT INTO receipts (task_id, status, confirmed, uncertain, missing) VALUES "
                    "(:t, :st, CAST(:c AS jsonb), CAST(:u AS jsonb), CAST(:m AS jsonb)) "
                    "ON CONFLICT DO NOTHING"
                ),
                {
                    "t": TASK,
                    "st": RECEIPT["status"],
                    "c": json.dumps(RECEIPT["confirmed"]),
                    "u": json.dumps(RECEIPT["uncertain"]),
                    "m": json.dumps(RECEIPT["missing"]),
                },
            )
        return await digest(url)
    finally:
        await engine.dispose()


async def counts(url: str) -> dict[str, int]:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            return {
                t: int(await conn.scalar(text(f"SELECT count(*) FROM {t}")) or 0)  # noqa: S608
                for t in TABLES
            }
    finally:
        await engine.dispose()


async def digest(url: str) -> str:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            row: Any = (
                await conn.execute(
                    text(
                        "SELECT status, confirmed, uncertain, missing FROM receipts "
                        "WHERE task_id = :t"
                    ),
                    {"t": TASK},
                )
            ).one_or_none()
    finally:
        await engine.dispose()
    if row is None:
        return "missing"
    canon = json.dumps(list(row), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canon.encode()).hexdigest()[:16]


async def compare(source: str, restore: str) -> int:
    src, dst = await counts(source), await counts(restore)
    sd, dd = await digest(source), await digest(restore)
    print("| table | source | restore |", "|---|---|---|", sep="\n")
    for t in TABLES:
        print(f"| {t} | {src[t]} | {dst[t]} |")
    print(f"\nreceipt digest: source {sd}, restore {dd}")
    problems = verdict(src, dst, sd, dd)
    for p in problems:
        print("DRILL FAILED:", p)
    print("drill: " + ("FAILED" if problems else "PASSED"))
    return 1 if problems else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--url", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--source", required=True)
    c.add_argument("--restore", required=True)
    args = ap.parse_args()
    if args.cmd == "seed":
        print("seeded; receipt digest", asyncio.run(seed(args.url)))
        return 0
    return asyncio.run(compare(args.source, args.restore))


if __name__ == "__main__":
    raise SystemExit(main())

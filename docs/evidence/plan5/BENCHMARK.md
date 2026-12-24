# Fixture benchmark result

Copied from the `benchmark` artifact of CI run 51541412670 (`scripts/benchmark.py --out benchmark.md`).

| type | n | correct | incorrect | false VERIFIED |
|---|---|---|---|---|
| COMPARE | 3 | 3 | 0 | 0 |
| EXTRACT | 3 | 3 | 0 | 0 |
| FIND | 4 | 4 | 0 | 0 |
| NAVIGATE | 3 | 3 | 0 | 0 |
| total | 13 | 13 | 0 | 0 |

false VERIFIED: 0 (gate: 0)
latency p50 0.07 s, p95 0.10 s over 13 runs
cost reserved: 10 cents (mock model, fixture search)

Fixture benchmark; the held-out public set (30/25/25/20) needs a live model and public pages, not authorized.

## Backup/restore drill (same run, `backup-drill` artifact)

| table | source | restore |
|---|---|---|
| profiles | 14 | 14 |
| tasks | 14 | 14 |
| task_events | 82 | 82 |
| receipts | 14 | 14 |
| tool_actions | 16 | 16 |
| evidence | 30 | 30 |
| usage_ledger | 13 | 13 |
| feature_flags | 0 | 0 |
| audit_events | 0 | 0 |

receipt digest: source 11e97e4ffa4a1745, restore 11e97e4ffa4a1745
drill: PASSED

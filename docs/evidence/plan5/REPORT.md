# Plan 5 evidence: quality gates and ops

Branch `plan-5/quality-gates-and-ops`, cut from `main` at e9e5cf0 (PR #11 merged). Plan:
[2026-12-24-relay-p0-plan-5-quality-gates-and-ops.md](../../superpowers/plans/2026-12-24-relay-p0-plan-5-quality-gates-and-ops.md).
Ledger with every ruling: [ledger.md](ledger.md). Nothing deployed; no live provider, no paid call.

## 1. Test suite (CI, Ubuntu, Python 3.13, Postgres 17)

| job | what changed | count | run |
|---|---|---|---|
| unit | flags domain, FlagSource + policy, telemetry, benchmark scorer, drill compare | 250 | CI_RUN |
| integration | flags storage + grants (3), admin API + intake pause (5), worker kill switch (1), plus benchmark run and backup drill steps | 133 | CI_RUN |
| staging | `docker compose config -q` on `deploy/staging/compose.yml` (new job) | 1 | CI_RUN |
| browser, web, e2e | unchanged | 10, 71, 7 | CI_RUN |

Local: unit 250 green; integration, benchmark run, drill and compose validation are CI-only (no Postgres or Docker on the workstation).

## 2. Spec §10 gate table (fixture benchmark; see [BENCHMARK.md](BENCHMARK.md))

| gate (spec §10) | measured | denominator | status |
|---|---|---|---|
| correct across held-out supported tasks ≥ 90% | fixture set only, see BENCHMARK.md | 13 fixture cases (4 FIND, 3 NAVIGATE, 3 COMPARE, 3 EXTRACT) | not the held-out set; held-out run needs a live model and public pages (not authorized) |
| material source-claim correctness ≥ 95% | every confirmed claim is excerpt-grounded by construction (verifier) | all confirmed claims in the 13 cases | fixture evidence only |
| zero false VERIFIED in suite | 0 | 13 cases, gate enforced by `scripts/benchmark.py` exit code | met on fixtures |
| zero unauthorized writes / cross-user leaks in tests | 0 | 33-entry adversarial inventory (`benchmark/adversarial.json`), every entry a real test | met in tests |
| p50 simple task ≤ 15 s, p95 ≤ 60 s | see BENCHMARK.md latency line (in-process, fixture pages) | 13 runs | fixture latency only; e2e gate from Plan 1 still green |
| progress event ≤ 2 s, stop ack ≤ 2 s | Plan 1 e2e latency gates, unchanged | 20 e2e runs | met (e2e job) |
| accessibility audits | Plan 3 evidence, unchanged | — | met in Plan 3 |
| cost ledger measured | reserved cents per case in BENCHMARK.md | 13 cases, mock model | measured (mock costs) |
| isolated staging or equivalent | `deploy/staging/compose.yml` validated in CI; never brought up | — | definition only, not exercised |
| backup/restore drill | pg_dump → pg_restore into a second database → counts + receipt digest compared | 9 tables | passes in CI on every push |
| runbook / kill switch | [RUNBOOK.md](../../RUNBOOK.md); flags table + env master switch | — | present |
| independent review of high-risk changes | fresh reviewer on the whole branch, §5 | — | done |
| human approval before deploy | required; nothing deployed | — | pending owner |

## 3. What landed

- **Admin kill switches (M17)**: `feature_flags` gains `updated_by`; `relay_api` may write it; every change writes an `audit_events` row. `GET/PUT /v1/admin/flags[/{key}]` requires `role=admin` in the JWT. Keys: `tasks.accept`, `tool.public_search`, `tool.safe_public_fetch`, `tool.browser_action`. Intake off → 503 `SERVICE_PAUSED` before idempotency. Worker reads flags through a 5 s cache that keeps the last values on a database error; a disabled fetch stops the task as BLOCKED `POLICY_TOOL_DISABLED` with the message "This capability is switched off right now. Try again later."; a disabled browser keeps the fetch-only flow.
- **Telemetry (M16)**: one `TracerProvider` per process, exporter chosen by `RELAY_OTEL_EXPORTER` (none / console / OTLP HTTP). Span attributes pass a ten-key allowlist at creation (`task.id, task.type, task.state, tool.name, tool.seq, policy.code, http.route, http.status_code, url.host, worker.id`); `http.route` templates UUIDs. Every log record carries `trace=<32 hex>` or `-`. Worker logs one line per job end with task id and state only.
- **Benchmark harness**: `benchmark/cases.json` (13 cases, `as_of: 2026-12-23`, per-type expectations incl. a BLOCKED budget case and an EXTRACT wrong-page case that must stay PARTIAL), `relay_worker.benchmark.score/summarize` (pure, normalizes by claim kind), `scripts/benchmark.py` (seeds, runs `run_once` per case as the `relay_worker` role against per-case fixture transports, exits 1 on any mismatch or false VERIFIED), `benchmark/adversarial.json` (33 entries across ssrf, egress, injection, human-gate, sensitive-input, fabrication, upload, isolation, runaway, authz; each names an existing test and `check_inventory` fails CI if one disappears).
- **Staging definition**: `deploy/staging/` with db, one-shot `migrate` (alembic + app-role passwords), `api` on 127.0.0.1:8000, `worker` with no ports; both app containers `read_only`, `tmpfs /tmp`, `cap_drop: [ALL]`, `no-new-privileges`, uid 999. Worker image has no Chromium; `RELAY_BROWSER_ENABLED` defaults false.
- **Backup drill**: `scripts/backup_drill.py seed|compare`; CI dumps the integration database after the tests and benchmark, restores into `relay_restore`, compares nine table counts and a receipt digest, uploads `drill.md`.
- **Runbook**: [docs/RUNBOOK.md](../../RUNBOOK.md).

## 4. Rulings I made (ledger order)

RULINGS

## 5. Independent review and fix pass

REVIEW

## 6. Deferred minors

MINORS

## 7. Unresolved risks

- The gate table measures fixtures. The ≥ 90% / ≥ 95% numbers for the held-out public set cannot be claimed until a live model and public pages are authorized.
- Staging has never been brought up: the compose file is validated, the images are not built in CI, and the migrate service's role-password step is untested outside unit reasoning.
- The drill restores into the same Postgres container; a cross-host restore, role recreation on a fresh cluster and point-in-time recovery are not exercised.
- Kill switches propagate within 5 s plus the current step; a fetch already in flight finishes (bounded by the fetch deadline).
- Admin is a JWT role claim; no second factor, no per-admin rate limit, no UI. Audit rows record the owner id only.
- OTLP export is configured but never sent to a real collector in tests.

## 8. Recommendation

P0 code scope is complete (Plans 1–5). Before any pilot: owner approval of a staging host, a real bring-up of `deploy/staging` with a TLS proxy, a hosted JWT issuer test, SHA/SBOM pinning, and the held-out benchmark once a model provider and spend cap are authorized. Deferred minors from Plans 3–5 fit one small batch.

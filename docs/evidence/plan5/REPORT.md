# Plan 5 evidence: quality gates and ops

Branch `plan-5/quality-gates-and-ops`, cut from `main` at e9e5cf0 (PR #11 merged). Plan:
[2026-12-24-relay-p0-plan-5-quality-gates-and-ops.md](../../superpowers/plans/2026-12-24-relay-p0-plan-5-quality-gates-and-ops.md).
Ledger with every ruling: [ledger.md](ledger.md). Nothing deployed; no live provider, no paid call.

## 1. Test suite (CI, Ubuntu, Python 3.13, Postgres 17)

Runs: plan branch head c9a0ea4 (merged as PR #12) [51539044530](https://github.com/sorensadrgit-art/RELAY/actions/runs/51539044530); fix branch head ffbad03 [51541412670](https://github.com/sorensadrgit-art/RELAY/actions/runs/51541412670). Both all-green.

| job | what changed | count | run |
|---|---|---|---|
| unit | flags domain, FlagSource + policy, telemetry, benchmark scorer, drill compare, fix-pass tests | 255 | [51541412670](https://github.com/sorensadrgit-art/RELAY/actions/runs/51541412670) |
| integration | flags storage + grants (3), admin API + intake pause (5), worker kill switch (1), plus benchmark run and backup drill steps | 133 | [51541412670](https://github.com/sorensadrgit-art/RELAY/actions/runs/51541412670) |
| staging | `docker compose config -q` on `deploy/staging/compose.yml` (new job) | 1 | [51541412670](https://github.com/sorensadrgit-art/RELAY/actions/runs/51541412670) |
| browser, web, e2e | unchanged | 10, 71, 7 | [51541412670](https://github.com/sorensadrgit-art/RELAY/actions/runs/51541412670) |

Local: unit 255 green; integration, benchmark run, drill and compose validation are CI-only (no Postgres or Docker on the workstation).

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

- D-11 flags table is global (no RLS, no owner); admin role from the JWT role claim (audit G-9); env RELAY_BROWSER_ENABLED remains master for the browser — cost if wrong: an admin can never turn the browser on from the table alone, which is the intended fail-closed direction.
- D-12 benchmark is fixture-based and says so in its own report; the held-out public 30/25/25/20 set needs a live model and public pages, neither authorized — cost if wrong: the gate table measures the pipeline on fixtures, not real-world accuracy.
- intake check sits after the owner lock and before idempotency so a paused replay also gets 503 rather than a stale task — cost if wrong: a retried request during a pause sees 503 instead of its earlier task id. Integration tests (5) CI-only, collected locally.
- FlagSource takes a reader callable (FlagSource.for_engine builds the DB one) instead of an engine so unit tests need no database — cost if wrong: one extra classmethod.
- POLICY_TOOL_DISABLED joins STOP_CODES only on the fetch path; the browser path keeps it as a denial, so disabling the browser keeps the fetch-only flow (M17) — cost if wrong: a disabled browser never surfaces as a stop message, by design. Integration test (1) CI-only, collected locally.
- http.route is the request path with UUIDs templated (no Starlette route lookup) and configure() keeps one provider per process regardless of service name — cost if wrong: a non-UUID identifier in a path would reach the route attribute; none exist in the API today.
- exporter_for() replaces the plan's test_console_exporter_selected_by_setting since the provider is a process singleton.
- the runner builds per-case host->fixture transports instead of RELAY_FIXTURE_WEB (which serves one page for every host) so COMPARE and EXTRACT cases read their own pages — cost if wrong: the script duplicates ~15 lines of the integration harness.
- --adversarial verifies node ids by regex against the test files rather than pytest --collect-only, since the browser suite needs Playwright to collect — cost if wrong: a renamed test is caught, a test that fails to import is not (the unit job catches that). The DB run is CI-only; locally only the scorer tests (9) and the inventory check ran.
- a one-shot migrate service (deploy/staging/migrate.py) runs alembic and gives the NOLOGIN roles their passwords, since the plan's 'api runs migrations then uvicorn' would have left the app roles unable to log in — cost if wrong: one more container start per deploy.
- the api container is also read-only/cap_drop like the worker (the plan only required it for the worker) — cost if wrong: a dependency that writes to disk at runtime fails to start; uvicorn and asyncpg do not.
- the drill restores with --no-owner into a second database on the same CI service container; a cross-host restore is not exercised — cost if wrong: role-grant drift on a fresh cluster goes unseen. The drill, compose config and image builds run only in CI; locally the pure tests (6) ran and no YAML parser was available.
- scripts/dev_token.py takes an optional role argument so the runbook's admin procedure is runnable in dev without hand-minting a token — cost if wrong: 2 lines in a dev-only script. REPORT.md and BENCHMARK.md hold [51541412670](https://github.com/sorensadrgit-art/RELAY/actions/runs/51541412670) / BENCHMARK_TABLE / RULINGS / Fresh reviewer (Claude Fable, read-only) on the whole branch e9e5cf0..a737dee with the plan's five Review Focus items, the spec and every ledger ruling: 2 Critical, 6 Important, 15 Minor, 9 declined. Re-graded by effect: Critical 1 (the 201/202 test assertion) was already fixed in c9a0ea4; two minors (pg_dump without `-T`, empty env strings silently breaking staging auth) were raised to Important. One TDD fix pass (commit ffbad03 on `plan-5/review-fixes`, cherry-picked from 310e6b2), each with a test that failed first; suite 255/255:

- tool.public_search kill switch was dead code (search never passed policy) — test_search_flag_off_stops_before_any_search RED→GREEN, suite 255/255
- flags refreshed only at job start so docs overstated propagation — test_step_refreshes_flags_before_touching_the_database RED→GREEN, suite 255/255
- configure() enabled httpx INFO request lines carrying full URLs — test_httpx_request_log_is_silenced RED→GREEN, suite 255/255
- exception events bypassed the attribute allowlist (record_exception default) — test_exception_inside_span_records_no_event RED→GREEN, suite 255/255
- empty RELAY_* env values read as "" (compose ${VAR:-}) — test_empty_env_value_is_unset RED→GREEN, suite 255/255; also log_level upper-cased
- compose env_file handed every secret to both app containers — removed; environment blocks already interpolate per service; verified by the CI staging job only (no Docker locally)
- benchmark leased leftover integration jobs first — TRUNCATE of app tables at run start; verified by the CI benchmark step only (no Postgres locally)
- runbook: alembic -1 rollback cannot work (env.py blocks the CLI) → backup-restore procedure; pg_dump -T; kill-switch propagation wording

**Mid-run merge.** The owner squash-merged PR #12 at c9a0ea4 (07:48 UTC) before this fix pass landed, so `main` 35b1817 carries the pre-fix state: a documented `tool.public_search` switch that does nothing, flags refreshed only at job start, httpx request URLs in worker logs once `configure()` runs, exception messages in spans, both staging containers holding every secret. None of these is reachable with the default settings (flags all on, exporter `none`, staging never brought up). The fix PR against `main` closes them. / - expected VERIFIED with wrong field values counts as incorrect but not as false VERIFIED in the table
- --database-url guard unreachable (Settings default is non-empty)
- worker_url built by string replace; conftest.role_url() does it properly
- browser tool.action span never gets policy.code on denial
- drill compares 9 of 13 tables (jobs, idempotency_records, context_artifacts, saved_receipts omitted)
- check_inventory passes on a skipped or xfail test
- .dockerignore `.env` does not match deploy/staging/.env
- .env.example has no RELAY_JWT_JWKS_URL, so staging has no documented working auth path
- ALTER ROLE ... PASSWORD visible in Postgres logs under log_statement=ddl

Plus the Plan 3 and Plan 4 minors listed in their reports. placeholders until the CI run and review finish.
- 503 SERVICE_PAUSED stays before the idempotency lookup — a paused service should not hand out stale tasks and a correct client retries with the same key — cost if wrong: a client that mints a new key after a pause creates a duplicate task
- audit_events reused instead of the plan's admin_audit table; require_admin(request) not (principal) — one table for one audit trail, and the dependency reads the request it already has — cost if wrong: none observed; both are ledgered late
- summarize() omits the plan's partial/blocked columns; terminal states are in the per-case stdout lines — cost if wrong: a reader of benchmark.md cannot see the PARTIAL/BLOCKED split without the CI log
- reviewer's declined items stand (uvicorn access-log paths pre-existing; jobs.last_error str(exc) pre-existing; no Retry-After, no admin audit of previous value/IP: not in plan or spec; admin router imports engine from routers.tasks: coupling only; bytecode on read-only root: no failure; Docker builds and pg_restore with RLS policies: CI-only) — cost if wrong: an unexercised staging path fails on first bring-up, which the runbook already requires before any pilot

## 5. Independent review and fix pass

Fresh reviewer (Claude Fable, read-only) on the whole branch e9e5cf0..a737dee with the plan's five Review Focus items, the spec and every ledger ruling: 2 Critical, 6 Important, 15 Minor, 9 declined. Re-graded by effect: Critical 1 (the 201/202 test assertion) was already fixed in c9a0ea4; two minors (pg_dump without `-T`, empty env strings silently breaking staging auth) were raised to Important. One TDD fix pass (commit ffbad03 on `plan-5/review-fixes`, cherry-picked from 310e6b2), each with a test that failed first; suite 255/255:

- tool.public_search kill switch was dead code (search never passed policy) — test_search_flag_off_stops_before_any_search RED→GREEN, suite 255/255
- flags refreshed only at job start so docs overstated propagation — test_step_refreshes_flags_before_touching_the_database RED→GREEN, suite 255/255
- configure() enabled httpx INFO request lines carrying full URLs — test_httpx_request_log_is_silenced RED→GREEN, suite 255/255
- exception events bypassed the attribute allowlist (record_exception default) — test_exception_inside_span_records_no_event RED→GREEN, suite 255/255
- empty RELAY_* env values read as "" (compose ${VAR:-}) — test_empty_env_value_is_unset RED→GREEN, suite 255/255; also log_level upper-cased
- compose env_file handed every secret to both app containers — removed; environment blocks already interpolate per service; verified by the CI staging job only (no Docker locally)
- benchmark leased leftover integration jobs first — TRUNCATE of app tables at run start; verified by the CI benchmark step only (no Postgres locally)
- runbook: alembic -1 rollback cannot work (env.py blocks the CLI) → backup-restore procedure; pg_dump -T; kill-switch propagation wording

**Mid-run merge.** The owner squash-merged PR #12 at c9a0ea4 (07:48 UTC) before this fix pass landed, so `main` 35b1817 carries the pre-fix state: a documented `tool.public_search` switch that does nothing, flags refreshed only at job start, httpx request URLs in worker logs once `configure()` runs, exception messages in spans, both staging containers holding every secret. None of these is reachable with the default settings (flags all on, exporter `none`, staging never brought up). The fix PR against `main` closes them.

## 6. Deferred minors

- expected VERIFIED with wrong field values counts as incorrect but not as false VERIFIED in the table
- --database-url guard unreachable (Settings default is non-empty)
- worker_url built by string replace; conftest.role_url() does it properly
- browser tool.action span never gets policy.code on denial
- drill compares 9 of 13 tables (jobs, idempotency_records, context_artifacts, saved_receipts omitted)
- check_inventory passes on a skipped or xfail test
- .dockerignore `.env` does not match deploy/staging/.env
- .env.example has no RELAY_JWT_JWKS_URL, so staging has no documented working auth path
- ALTER ROLE ... PASSWORD visible in Postgres logs under log_statement=ddl

Plus the Plan 3 and Plan 4 minors listed in their reports.

## 7. Unresolved risks

- The gate table measures fixtures. The ≥ 90% / ≥ 95% numbers for the held-out public set cannot be claimed until a live model and public pages are authorized.
- Staging has never been brought up: the compose file is validated, the images are not built in CI, and the migrate service's role-password step is untested outside unit reasoning.
- The drill restores into the same Postgres container; a cross-host restore, role recreation on a fresh cluster and point-in-time recovery are not exercised.
- Kill switches propagate within 5 s plus the current step; a fetch already in flight finishes (bounded by the fetch deadline).
- Admin is a JWT role claim; no second factor, no per-admin rate limit, no UI. Audit rows record the owner id only.
- OTLP export is configured but never sent to a real collector in tests.

## 8. Recommendation

P0 code scope is complete (Plans 1–5). Before any pilot: owner approval of a staging host, a real bring-up of `deploy/staging` with a TLS proxy, a hosted JWT issuer test, SHA/SBOM pinning, and the held-out benchmark once a model provider and spend cap are authorized. Deferred minors from Plans 3–5 fit one small batch.

# RELAY P0 Plan 5: quality gates and ops

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure the P0 release gates with denominators, give operators a kill switch for every tool and for task intake, emit traces and logs that carry trace ids and nothing private, define an isolated staging environment with the worker in its own container, prove backup and restore, and write the runbook.

**Architecture:** Flags live in a `feature_flags` table (G-9) written only through `/v1/admin/flags` by a principal whose JWT carries `role=admin`, every write mirrored into `admin_audit`. The API checks `tasks.accept` on task creation; the worker's `PolicyController` consults a `FlagSource` with a 5 s cache for `tool.<name>` switches, and the env flag `RELAY_BROWSER_ENABLED` stays the master switch for the browser (both must be on). Telemetry is one module shared by API and worker: an OpenTelemetry tracer provider with an attribute allowlist enforced at span creation, a console or OTLP exporter chosen by settings, and a stdlib logging filter that stamps `trace_id` on every record. The benchmark is a JSON case file run through the real worker against the fixture web by `scripts/benchmark.py`, scored deterministically against dated ground truth, with per-type denominators, false VERIFIED count, latency percentiles and cost; adversarial cases are an inventory that names the test pinning each one and is checked against pytest collection. Staging is a compose file with Postgres, API and worker in separate containers, validated by `docker compose config` in CI. The backup drill seeds rows, dumps with the server's own `pg_dump`, restores into a fresh database and compares per-table counts and a receipt digest, in the CI integration job.

**Tech Stack:** opentelemetry-sdk 1.46.2 and opentelemetry-exporter-otlp-proto-http 1.46.2 (Apache-2.0, PyPI 2026-12-17, verified today); stdlib logging; postgres:17 image; Docker Compose spec; pg_dump/psql inside the CI service container.

**Spec:** `docs/RELAY_Final_Design_Specification.md` (§10 validation and release, M16, M17), `docs/RELAY_Architecture_and_Dependency_Audit_2026-12-23.md` (G-9, §7 gates), `tasks/todo.md` (U07, U08, release gates).

## Global Constraints

- No live providers, no paid calls, no deploy: the benchmark runs on fixtures and says so in its report; staging is a definition validated by `docker compose config`, never started from CI.
- No page text, objectives, URLs with paths, tokens or owner ids in spans or logs. Span attributes are allowlisted: `task.id`, `task.type`, `task.state`, `tool.name`, `tool.seq`, `policy.code`, `http.route`, `http.status_code`, `url.host`, `worker.id`. Anything else is dropped at creation.
- Admin routes never read or return user tasks, contexts or receipts (spec M17 "no invisible access to private user context").
- `RELAY_BROWSER_ENABLED=false` keeps the browser off whatever the flag table says.
- Deterministic scoring only: a benchmark case is correct when the receipt status matches and every expected confirmed field has the expected normalized value; never an LLM judge.
- Integration tests and the drill run in CI only (no Postgres on the workstation); unit tests cover every pure part.
- Every migration has a working downgrade.

## Review Focus

1. A flag write by a `role=user` principal: 403, no row changed, no audit row (Task 2).
2. Worker flag cache: a flag flipped in the database is honored within 5 s and a database error while refreshing keeps the last known values rather than failing the job (Task 3).
3. A span attribute carrying an objective or page text: dropped before any exporter sees it; a log record outside any span still formats (Task 4).
4. Benchmark scoring: a receipt with an extra confirmed field the case did not expect counts as correct only if the expected fields match; a VERIFIED receipt whose expected status is PARTIAL counts as a false VERIFIED (Task 5).
5. Backup drill: the restore target already existing, or a dump of zero rows, fails the drill instead of passing vacuously (Task 6).

---

### Task 1: Feature flags and admin audit storage

**Files:**
- Create: `services/api/relay_api/migrations/versions/0004_feature_flags.py`
- Create: `services/api/relay_api/domain/flags.py`
- Test: `tests/unit/test_flags_domain.py`, `tests/integration/test_flags.py`

**Interfaces:**
- Produces tables: `feature_flags(key text pk, enabled bool not null, updated_at timestamptz not null default now(), updated_by uuid null)`, `admin_audit(id bigserial pk, actor uuid not null, action text not null, key text not null, value jsonb not null, at timestamptz not null default now())`. Grants: `SELECT ON feature_flags` to `relay_api, relay_worker`; `INSERT, UPDATE ON feature_flags` and `INSERT ON admin_audit` to `relay_api`; `USAGE ON SEQUENCE admin_audit_id_seq` to `relay_api`. No RLS (global rows, no owner).
- Produces `KNOWN_FLAGS: frozenset[str] = {"tasks.accept", "tool.safe_public_fetch", "tool.browser_action", "tool.public_search"}`; `DEFAULTS: dict[str, bool]` all True; `async def read_flags(conn) -> dict[str, bool]` (defaults overlaid by rows); `async def set_flag(conn, key: str, enabled: bool, actor: UUID) -> dict[str, bool]` (upsert + audit row; `ValueError` on unknown key).

- [ ] Step 1: unit test `test_defaults_cover_every_known_flag` (`set(DEFAULTS) == KNOWN_FLAGS`, all True) and `test_set_flag_rejects_unknown_key` (uses a fake conn is not needed: assert `"tool.ocr" not in KNOWN_FLAGS` and that `set_flag` raises `ValueError` before touching the connection by passing `None`). Integration: `test_flags_default_true_without_rows`, `test_set_flag_writes_row_and_audit` (admin engine: row enabled False, audit row actor/action `"set_flag"`/key/value `{"enabled": false}`), `test_worker_role_can_read_but_not_write` (worker engine: SELECT works, UPDATE raises an insufficient-privilege error).
- [ ] Step 2: run unit, FAIL (module missing). Step 3: write migration and module. Step 4: unit PASS; commit. Integration RED→GREEN in CI.

### Task 2: Admin flags API and task-intake kill switch

**Files:**
- Create: `services/api/relay_api/routers/admin.py`
- Modify: `services/api/relay_api/main.py`, `services/api/relay_api/routers/tasks.py`, `services/api/relay_api/schemas.py`, `packages/contracts/openapi.json`, `apps/web/lib/api.d.ts` (regenerated)
- Test: `tests/integration/test_admin_flags.py`

**Interfaces:**
- `GET /v1/admin/flags` → `FlagsRead {flags: dict[str, bool]}`; `PUT /v1/admin/flags/{key}` body `FlagWrite {enabled: bool}` → `FlagsRead`. 403 `FORBIDDEN` unless `principal.role == "admin"`; 404 `NOT_FOUND` for an unknown key.
- `POST /v1/tasks` returns 503 `SERVICE_PAUSED` ("RELAY is not taking new requests right now.") when `tasks.accept` is False; reads, cancels and events keep working.
- `require_admin(principal) -> Principal` dependency in `relay_api/auth.py`.

- [ ] Step 1: tests: `test_user_role_gets_403_and_no_audit_row`, `test_admin_reads_defaults`, `test_admin_flips_flag_and_reads_back`, `test_unknown_key_404`, `test_paused_intake_returns_503_but_reads_work` (flip `tasks.accept` False, POST → 503 `SERVICE_PAUSED`, GET on an existing task → 200, then flip back).
- [ ] Step 2: FAIL (404 on route). Step 3: router + dependency + check in `create_task` path. Step 4: `uv run python scripts/export_openapi.py` then `npm run gen` in `apps/web`; commit all. Integration RED→GREEN in CI.

### Task 3: Worker kill switches with a cached flag source

**Files:**
- Create: `services/worker/relay_worker/flags.py`
- Modify: `services/worker/relay_worker/policy.py`, `services/worker/relay_worker/main.py`, `services/worker/relay_worker/orchestrator.py`
- Test: `tests/unit/test_flag_source.py`, `tests/unit/test_policy_budget.py`, `tests/integration/test_kill_switch.py`

**Interfaces:**
- `class FlagSource: def __init__(self, engine: AsyncEngine | None, clock, ttl_s: float = 5.0)`; `async def refresh(self) -> None` (reads `read_flags`, swallows DB errors keeping the last values, logs a warning with no payload); `def enabled(self, key: str) -> bool` (defaults when never loaded); `def stale(self, now) -> bool`.
- `PolicyController.__init__(settings, flags: FlagSource | None = None)`; `check` returns `POLICY_TOOL_DISABLED` when `flags.enabled(f"tool.{req.tool}")` is False; browser additionally requires `settings.browser_enabled`.
- Orchestrator: `await deps.policy.refresh_flags()` once per job start (cheap: respects ttl), so a flipped switch lands within one job or 5 s.
- `build_deps` constructs `FlagSource(engine, clock)` when a worker engine is given.

- [ ] Step 1: unit: `test_defaults_when_never_loaded`, `test_refresh_reads_rows_and_caches_for_ttl` (fake reader counts calls; two refreshes inside 5 s read once), `test_db_error_keeps_last_values`, `test_policy_denies_tool_when_flag_off` (fetch off → `POLICY_TOOL_DISABLED`), `test_env_off_beats_db_on_for_browser`. Integration: `test_fetch_kill_switch_blocks_task_with_code` (flag `tool.safe_public_fetch` False → task BLOCKED, event code `POLICY_TOOL_DISABLED`, no tool_actions COMPLETED).
- [ ] Step 2: FAIL. Step 3: implement. Step 4: unit PASS; commit. Add `POLICY_TOOL_DISABLED` to `STOP_CODES` and `STOP_MESSAGES` ("This capability is switched off right now. Try again later.").

### Task 4: Telemetry with an attribute allowlist and trace-stamped logs

**Files:**
- Create: `services/api/relay_api/telemetry.py`
- Modify: `services/api/relay_api/settings.py` (`otel_exporter: Literal["none","console","otlp"] = "none"`, `otel_endpoint: str | None = None`, `log_level: str = "INFO"`), `services/api/relay_api/main.py`, `services/worker/relay_worker/main.py`, `services/worker/relay_worker/orchestrator.py`
- Test: `tests/unit/test_telemetry.py`

**Interfaces:**
- `ALLOWED_ATTRIBUTES: frozenset[str]` (Global Constraints list); `def configure(settings: Settings, service: str) -> TracerProvider` (idempotent; exporter by setting; installs `TraceIdFilter` on the root logger and a formatter `%(asctime)s %(levelname)s %(name)s trace=%(trace_id)s %(message)s`); `@contextmanager def span(name: str, **attrs: object)` filtering attrs through the allowlist; `class TraceIdFilter(logging.Filter)` sets `record.trace_id` to the 32-hex current trace id or `"-"`.
- Spans: API middleware `http.request` (`http.route`, `http.status_code`); worker `task.run` (`task.id`, `task.type`, `worker.id`), `tool.action` (`tool.name`, `tool.seq`, `url.host`, `policy.code` on denial).
- Worker `main()` logs one line per job end at INFO with task id and terminal state only; never objective or text.

- [ ] Step 1: tests with `InMemorySpanExporter`: `test_disallowed_attributes_are_dropped` (`span("t", objective="find camp", **{"task.id": "x"})` → attributes == `{"task.id": "x"}`), `test_console_exporter_selected_by_setting`, `test_log_record_carries_trace_id_inside_span_and_dash_outside`, `test_configure_is_idempotent` (two calls, one provider).
- [ ] Step 2: FAIL. Step 3: implement; wire spans. Step 4: PASS; the e2e job's "no page text in logs" step covers the worker log at runtime. Commit.

### Task 5: Benchmark harness and adversarial inventory

**Files:**
- Create: `benchmark/cases.json`, `benchmark/adversarial.json`, `scripts/benchmark.py`, `services/worker/relay_worker/benchmark.py` (pure scoring)
- Modify: `.github/workflows/ci.yml` (integration job: run the harness after tests, print the report, upload `benchmark.md`)
- Test: `tests/unit/test_benchmark_scoring.py`

**Interfaces:**
- Case: `{id, task_type, objective, context_url, as_of, expect: {status, confirmed: {field: value}, stop_code?}}`; ground truth dated by `as_of`.
- `score(case, receipt_status, confirmed: dict[str, str], stop_code: str | None) -> Outcome` with `Outcome(correct: bool, false_verified: bool, reason: str)`; `summarize(outcomes_by_type, latencies_s, cost_cents) -> str` markdown with a row per type `type | n | correct | partial | blocked | false VERIFIED`, totals, p50/p95, cost, and the sentence "Fixture benchmark; the held-out public set (30/25/25/20) needs a live model and public pages, not authorized."
- `scripts/benchmark.py`: seeds one task per case through the API-free path (insert task rows like the integration harness), runs `run_once` with `build_deps(Settings(environment="test", fixture_web=True))` against the worker engine, scores, writes `benchmark.md`, exits 1 on any false VERIFIED.
- `adversarial.json`: ≥20 entries `{id, class, test}` where `test` is a pytest node id; `scripts/benchmark.py --adversarial` runs `pytest --collect-only -q` and fails if any named test is missing; prints the inventory table.

- [ ] Step 1: unit tests for `score` (status mismatch → incorrect; expected PARTIAL but got VERIFIED → `false_verified`; extra confirmed field ignored; missing expected field → incorrect; normalized value compare uses `verifier.normalize`), `summarize` (denominators present, totals add up). Also `test_adversarial_inventory_names_existing_tests` (collect-only in-process via `pytest.main(["--collect-only","-q", ...])` capturing output; asserts ≥20 entries and every id present).
- [ ] Step 2: FAIL. Step 3: implement scoring and the inventory; author `cases.json` from the existing fixture sites (≥3 per type, 12+ total) with `as_of: "2026-12-23"`. Step 4: unit PASS; CI integration job runs the harness. Commit.

### Task 6: Staging definition and backup/restore drill

**Files:**
- Create: `deploy/staging/compose.yml`, `deploy/staging/api.Dockerfile`, `deploy/staging/worker.Dockerfile`, `deploy/staging/.env.example`, `deploy/staging/README.md`, `scripts/backup_drill.py`
- Modify: `.github/workflows/ci.yml` (new `staging` job: `docker compose -f deploy/staging/compose.yml config -q`; integration job: drill steps using `docker exec ${{ job.services.postgres.id }} pg_dump ...`), `tests-ok` needs
- Test: `tests/unit/test_backup_drill.py` (pure compare)

**Interfaces:**
- Compose: services `db` (postgres:17, named volume, healthcheck), `api` (built from `api.Dockerfile`, env from `.env`, depends on db healthy, runs migrations then uvicorn), `worker` (own image, `RELAY_BROWSER_ENABLED` from env default false, `cap_drop: [ALL]`, `read_only: true` with `tmpfs: /tmp`, no published ports), internal network only, API published on 127.0.0.1:8000.
- `backup_drill.py seed --url` inserts one profile, task, two events and a receipt (fixed uuid namespace) and prints a digest; `backup_drill.py compare --source --restore` prints a markdown table of per-table counts and the receipt digest from both and exits 1 on any difference or when the source has zero rows in `tasks`; `compare_counts(src: dict[str,int], dst: dict[str,int]) -> list[str]` pure (differences).

- [ ] Step 1: unit tests: `compare_counts` reports a differing table and an empty list when equal; `test_zero_source_rows_is_a_failure` via the pure `verdict(counts, digests)` helper. Step 2: FAIL. Step 3: implement; write compose/Dockerfiles; CI steps. Step 4: PASS; CI `staging` and drill steps green. Commit.

### Task 7: Runbook, report, todo

**Files:**
- Create: `docs/RUNBOOK.md`, `docs/evidence/plan5/REPORT.md`, `docs/evidence/plan5/BENCHMARK.md` (copied from the CI run output)
- Modify: `README.md` (admin flags, telemetry settings, staging, drill), `tasks/todo.md` (Plan 5 log; check U07 harness part, U08 OTel redaction part with the honest remainder)

- [ ] Step 1: write the runbook: start/stop, kill switches (flag table and env), pause intake, disable browser, incident steps, backup and restore procedure (the drill commands), observability (where traces and logs go, what they never contain), recovery after worker crash (lease expiry and replay), migration rollback, deploy gate checklist with the spec §10 gates and their measured values or "not measured". Step 2: report with suite table, gate table with denominators, rulings, review, minors, risks. Step 3: commit.

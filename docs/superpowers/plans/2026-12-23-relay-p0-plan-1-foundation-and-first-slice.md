# RELAY P0 — Plan 1: Foundation and first end-to-end read-only slice

> **For Claude Code:** Sole implementation owner. Use the installed TDD and planning skills where verified; no cross-agent delegation. Read [preflight corrections](../../RELAY_Plan_1_Preflight.md) before this plan. Do not start tasks without explicit product owner authorization. Original Claude plan below is a proposed draft; the preflight overrides unsafe or contradictory design assumptions.

**Goal:** A signed-in user creates one FIND task against a fixture public page and receives an evidence-backed receipt through ordered events, with idempotent creation, owner isolation, durable queue recovery, deterministic policy, SSRF-safe fetch, deterministic verification, cancellation and a usage ledger, all proven by tests and real CI.

**Architecture:** Modular monolith: FastAPI API and a Python worker share one domain package and one Postgres database; the API is the only writer of task state and emits ordered `task_events` in the same transaction (events table is the outbox). The worker leases jobs from a `jobs` table (`FOR UPDATE SKIP LOCKED`), runs a typed orchestrator through a deterministic policy controller to a fetch-only adapter, and a deterministic verifier produces the receipt. A thin Next.js client posts tasks and renders events and the receipt. All providers (model, search) are offline mocks in this plan.

**Tech Stack:** Python 3.13, uv, FastAPI 0.168.x, Pydantic v2, SQLAlchemy 2 (async) + Alembic, asyncpg, httpx, trafilatura 2.4.x, PyJWT (JWKS), pytest + pytest-asyncio, Postgres 17 (CI service container; local via Docker/Podman once authorized). Web: Next.js 16.5.x, React, TypeScript, Tailwind, Vitest + Testing Library + jest-axe, Playwright (Node) for one e2e. OpenAPI exported from FastAPI; TS client generated with `openapi-typescript`.

**Spec:** https://github.com/sorensadrgit-art/RELAY/blob/main/docs/RELAY_Final_Design_Specification.md (normative), plus docs/UPSTREAM_ADOPTION.md gates U01–U04 and the audit in `docs/RELAY_Architecture_and_Dependency_Audit_2026-12-23.md` (decisions C-1…D-6 are assumed here).

## Global Constraints
- No external writes, no live model/search/browser calls, no paid APIs; providers default to `mock`/fixture. Flags: `RELAY_MODEL_PROVIDER=mock`, `RELAY_SEARCH_PROVIDER=fixture`, `RELAY_BROWSER_ENABLED=false`.
- Owner id derived only from the verified JWT `sub`; any request body field that names an owner is rejected (422).
- Task states (exact): `RECEIVED, NEEDS_INPUT, QUEUED, RUNNING, VERIFYING, VERIFIED, PARTIAL, BLOCKED, FAILED, CANCEL_REQUESTED, CANCELLED, OUTCOME_UNKNOWN`.
- Limits (spec defaults): ≤1 active task per user, ≤15 tool actions, 90 s task deadline, fetch timeout 15 s, max 5 redirects, max body 5 MB, variable cost cap 10 cents (reserve pessimistically; stop when unknown).
- Errors: `{code, message, requestId, details}`; 202 accepted, 404 for other users' resources (never 403, to avoid existence leaks), 409 `ACTIVE_TASK_LIMIT`, 422 invalid, 429 quota.
- Events ordered by per-task `seq` (1-based, gapless); progress or heartbeat within 2 s while RUNNING.
- Logs/telemetry: trace id + redacted metadata only; never page text, screenshots, prompts, tokens.
- CI job id `tests-ok` must remain (branch protection).
- Migrations sequential, expand/contract compatible.
- Python ≥3.13 pinned in `pyproject.toml`; Node ≥26 in `package.json` engines.

## Review Focus
1. A fetch target that resolves to a public IP at DNS time and a private IP at connect time (DNS rebinding). Expected: blocked, action DENIED, task BLOCKED with `POLICY_PRIVATE_ADDRESS`. Test pinned in Task 10.
2. Two POSTs with the same idempotency key racing concurrently. Expected: exactly one task row, both responses 202 with the same task id. Test pinned in Task 5.
3. Worker crashes after the fetch completes but before the receipt commits. Expected: lease expires, job re-leased, fetch re-run (safe read), one receipt, events still gapless. Test pinned in Task 13.
4. Cancellation arrives while the policy check for the next action is in progress. Expected: zero ToolActions created after `CANCEL_REQUESTED` seq. Test pinned in Task 14.
5. Fixture page publishes the program name and dates but no fee. Expected: receipt PARTIAL, fee shown as "Not published", never a guessed number, never VERIFIED. Test pinned in Task 12.

---

## File structure (created by this plan)
```
pyproject.toml                      uv workspace root (services/*), ruff, mypy, pytest config
services/api/relay_api/
  main.py                           FastAPI app factory, error handler, request id middleware
  settings.py                       pydantic-settings; all RELAY_* flags
  auth.py                           JWT verification dependency -> Principal
  db.py                             engine/session, SET LOCAL app.owner_id
  schemas.py                        Pydantic request/response models (contracts)
  domain/states.py                  TaskState enum + TRANSITIONS table + transition()
  domain/tasks.py                   create/get/list/cancel/input services (transactional)
  domain/events.py                  append_event(), list_events()
  domain/idempotency.py             claim_idempotency()
  routers/tasks.py, routers/contexts.py (Plan 2), routers/health.py
  migrations/ (alembic)             versions/0001_core.py ...
services/worker/relay_worker/
  queue.py                          lease_job(), heartbeat(), complete(), fail(), requeue_expired()
  orchestrator.py                   run_job(): state machine driver
  policy.py                         PolicyController, UrlPolicy, Budget
  providers/model.py                ModelProvider protocol, MockModelProvider
  providers/search.py               SearchProvider protocol, FixtureSearchProvider
  adapters/fetch.py                 safe_public_fetch()
  adapters/extract.py               extract_text() via trafilatura
  verification/verifier.py          verify_claims(), build_receipt()
  usage.py                          UsageLedger
packages/contracts/openapi.json     exported from FastAPI (checked in)
apps/web/                           Next.js app (Task 16)
tests/
  unit/…  integration/…  fixtures/web/<site>/index.html  fixtures/model/*.json  fixtures/search/*.json
.github/workflows/ci.yml            lint, type, unit, integration (postgres service), web, e2e; final job `tests-ok`
docs/adr/0001-queue.md, 0002-auth.md, 0003-events.md
```
Interfaces shared across tasks are declared in the task that creates them; later tasks consume them by name.

---

### Task 1: Monorepo skeleton and real CI
**Files:** Create `pyproject.toml`, `services/api/pyproject.toml`, `services/worker/pyproject.toml`, `services/api/relay_api/{__init__,main,settings}.py`, `services/worker/relay_worker/__init__.py`, `tests/unit/test_health.py`, `.github/workflows/ci.yml` (replace placeholder), `README.md` (append "Development" section with exact commands).
**Interfaces:** Produces `create_app() -> FastAPI` in `relay_api/main.py`; `Settings` with fields `database_url: str`, `jwt_issuer: str`, `jwt_jwks_url: str | None`, `jwt_dev_public_key_pem: str | None`, `model_provider: Literal["mock"]`, `search_provider: Literal["fixture"]`, `browser_enabled: bool = False`, `max_tool_actions: int = 15`, `task_deadline_s: int = 90`, `cost_cap_cents: int = 10`.

- [ ] Step 1: Write failing test `tests/unit/test_health.py::test_health_returns_ok_and_request_id` asserting `GET /v1/health` → 200, body `{"status":"ok"}`, header `x-request-id` present.
- [ ] Step 2: Run `uv run pytest tests/unit/test_health.py -v` → FAIL (module not found).
- [ ] Step 3: Implement `create_app()` with `/v1/health` router and request-id middleware; `Settings` via pydantic-settings with `RELAY_` prefix.
- [ ] Step 4: Run test → PASS. Run `uv run ruff check . && uv run mypy services` → clean.
- [ ] Step 5: Write `ci.yml`: jobs `lint`, `typecheck`, `unit`, `integration` (services: `postgres:17`, env `RELAY_DATABASE_URL`), `web` (npm ci, vitest), and `tests-ok` with `needs: [lint, typecheck, unit, integration, web]` that runs `echo ok`. Push branch, open PR, confirm `tests-ok` green and placeholder gone.
- [ ] Step 6: Commit "build: uv workspace, FastAPI app factory, real CI with tests-ok gate".

### Task 2: Contracts and task state machine
**Files:** Create `relay_api/domain/states.py`, `relay_api/schemas.py`, `tests/unit/test_states.py`, `tests/unit/test_schemas.py`, `packages/contracts/openapi.json`, `scripts/export_openapi.py`.
**Interfaces:** Produces `class TaskState(str, Enum)` (12 values above); `TRANSITIONS: dict[TaskState, frozenset[TaskState]]`; `transition(current: TaskState, target: TaskState) -> TaskState` raising `IllegalTransition`; `class TaskCreate(BaseModel)`: `objective: str (1..2000)`, `context_url: HttpUrl | None`, `context_artifact_ids: list[UUID] = []`, `model_config = ConfigDict(extra="forbid")`; `class TaskRead`: `id, state, objective, revision, created_at, updated_at`; `class ErrorResponse`: `code, message, requestId, details: dict`; `class TaskEventRead`: `seq, type, at, payload: dict`.
Allowed transitions (exact): RECEIVED→{NEEDS_INPUT, QUEUED, BLOCKED, FAILED}; NEEDS_INPUT→{QUEUED, CANCEL_REQUESTED, FAILED}; QUEUED→{RUNNING, CANCEL_REQUESTED, FAILED}; RUNNING→{VERIFYING, NEEDS_INPUT, BLOCKED, FAILED, CANCEL_REQUESTED}; VERIFYING→{VERIFIED, PARTIAL, BLOCKED, FAILED, CANCEL_REQUESTED}; CANCEL_REQUESTED→{CANCELLED, OUTCOME_UNKNOWN}; terminal: VERIFIED, PARTIAL, BLOCKED, FAILED, CANCELLED, OUTCOME_UNKNOWN → {}.

- [ ] Step 1: Write `test_states.py`: `test_every_terminal_state_has_no_outgoing`, `test_illegal_transition_raises` (VERIFIED→RUNNING), `test_cancel_allowed_from_each_live_state` (parametrized over NEEDS_INPUT, QUEUED, RUNNING, VERIFYING). Write `test_schemas.py::test_task_create_rejects_owner_field` (`{"objective":"x","owner_id":"..."}` → ValidationError) and `test_objective_length_bounds`.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement states and schemas.
- [ ] Step 4: Run → PASS. Run `uv run python scripts/export_openapi.py` and commit `packages/contracts/openapi.json`; add CI step that fails if export differs from checked-in file.
- [ ] Step 5: Commit "feat(contracts): task state machine and API schemas".

### Task 3: Database schema and RLS
**Files:** Create `relay_api/db.py`, `relay_api/migrations/env.py`, `relay_api/migrations/versions/0001_core.py`, `tests/integration/conftest.py` (fresh schema per session, truncation per test), `tests/integration/test_migrations.py`, `tests/integration/test_rls.py`.
**Interfaces:** Produces tables: `profiles(owner_id uuid pk, created_at)`, `tasks(id uuid pk, owner_id, state, objective, intent jsonb null, success_predicate jsonb null, budget jsonb, revision int, created_at, updated_at)`, `task_events(task_id, seq int, type text, payload jsonb, at timestamptz, pk(task_id, seq))`, `idempotency_records(owner_id, key text, payload_sha256 text, task_id, created_at, pk(owner_id, key))`, `jobs(id uuid pk, task_id, state text, attempt int, lease_until timestamptz null, leased_by text null, run_after timestamptz, created_at)`, `tool_actions(id, task_id, seq int, tool text, request jsonb, state text, result jsonb null, started_at, finished_at)`, `evidence(id, task_id, url, retrieved_at, excerpt text, doc_sha256, source_quality text)`, `receipts(task_id pk, status, confirmed jsonb, uncertain jsonb, next_action jsonb, created_at)`, `usage_ledger(task_id pk, tool_actions int, model_input_tokens int, model_output_tokens int, est_cost_cents int, updated_at)`, `audit_events(id, at, actor, action, target, meta jsonb)`, `feature_flags(key pk, enabled bool, updated_at)`. RLS enabled on tasks, task_events, tool_actions, evidence, receipts, usage_ledger, idempotency_records with policy `owner_id = current_setting('app.owner_id', true)::uuid` (through task join where needed). `db.py` produces `async def session_for(owner_id: UUID | None)` that opens a transaction and executes `SET LOCAL app.owner_id = :owner` (service role used by worker sets `app.bypass_rls = on`, policy honours it).

- [ ] Step 1: Write `test_migrations.py::test_upgrade_head_then_downgrade_base_roundtrip`; `test_rls.py::test_wrong_owner_sees_zero_tasks_via_raw_sql` (insert task for owner A with bypass; `session_for(B)` → `SELECT count(*) FROM tasks` == 0; `session_for(A)` == 1); `test_event_seq_pk_rejects_duplicate`.
- [ ] Step 2: Run `uv run pytest tests/integration -v` → FAIL (needs `RELAY_DATABASE_URL`; CI has it; locally skip with reason "no database" until B-2 cleared).
- [ ] Step 3: Implement migration 0001 and `db.py`. Application role is a non-superuser Postgres role created in migration so RLS applies.
- [ ] Step 4: Run → PASS in CI.
- [ ] Step 5: Commit "feat(db): core schema, RLS by app.owner_id, migration roundtrip test". Write `docs/adr/0002-auth.md` and `docs/adr/0003-events.md` stubs stating decisions C-5, G-8.

### Task 4: Authentication dependency
**Files:** Create `relay_api/auth.py`, `tests/unit/test_auth.py`, `tests/conftest.py` (dev key pair fixture, `mint_token(sub, role="user", exp=+1h)`).
**Interfaces:** Produces `@dataclass Principal(owner_id: UUID, role: Literal["user","admin"])`; `async def current_principal(request) -> Principal` (FastAPI dependency); verification via PyJWT against JWKS URL or dev PEM; algorithms `["RS256","ES256"]`; required claims `sub, iss, exp, aud="relay"`.

- [ ] Step 1: Tests: `test_missing_token_401`, `test_expired_token_401`, `test_wrong_issuer_401`, `test_hs256_rejected_401` (alg confusion), `test_valid_token_yields_principal_from_sub`, `test_role_claim_defaults_user`.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement `auth.py`; error body uses `ErrorResponse` with code `UNAUTHENTICATED`.
- [ ] Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(auth): JWT principal dependency with dev issuer".

### Task 5: Create task with atomic idempotency and active-task limit
**Files:** Create `relay_api/domain/idempotency.py`, `relay_api/domain/tasks.py`, `relay_api/domain/events.py`, `relay_api/routers/tasks.py`; tests `tests/integration/test_create_task.py`.
**Interfaces:** Produces `async def claim_idempotency(session, owner_id, key: str, payload_sha256: str) -> ClaimResult` where `ClaimResult = New | Existing(task_id) | Mismatch`; `async def create_task(session, principal, body: TaskCreate, idempotency_key: str) -> TaskRead` which inserts task (state RECEIVED), appends event `task.received` (seq 1), inserts job, transitions to QUEUED with event `task.queued` (seq 2) in the same transaction; `async def append_event(session, task_id, type: str, payload: dict) -> int` (returns seq; computes `max(seq)+1` under `SELECT … FOR UPDATE` on the task row). Route `POST /v1/tasks` requires header `Idempotency-Key` (8..128 chars) → 202 `TaskRead`; missing header → 422 `IDEMPOTENCY_KEY_REQUIRED`.

- [ ] Step 1: Tests: `test_post_task_202_and_two_events`; `test_same_key_same_payload_returns_same_task`; `test_same_key_different_payload_422_mismatch`; `test_concurrent_same_key_creates_one_task` (gather 10 requests); `test_second_active_task_409_active_task_limit`; `test_owner_cannot_be_set_from_body_422`; `test_task_owner_is_token_sub`.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement. Active-task check and insert happen in one transaction with `SELECT … FROM tasks WHERE owner_id=$1 AND state IN (live states) FOR UPDATE`; unique PK on idempotency catches the race (`IntegrityError` → re-read → Existing).
- [ ] Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(tasks): idempotent task creation with active-task limit".

### Task 6: Read and list tasks with owner isolation
**Files:** Modify `relay_api/routers/tasks.py`, `relay_api/domain/tasks.py`; tests `tests/integration/test_read_tasks.py`.
**Interfaces:** Produces `GET /v1/tasks/{id}` → `TaskRead` or 404 `NOT_FOUND`; `GET /v1/tasks?state=&cursor=&limit=` → `{items: [TaskRead], next_cursor: str | null}`; cursor = base64 of `(created_at, id)`; limit default 20, max 100.

- [ ] Step 1: Tests: `test_other_users_task_is_404_not_403`; `test_list_returns_only_own_tasks`; `test_cursor_pagination_is_stable_and_complete` (create 25 with bypass, page 10/10/5, no duplicates); `test_state_filter`.
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(tasks): owner-scoped read and cursor list".

### Task 7: Ordered events endpoint with SSE resume
**Files:** Modify `relay_api/routers/tasks.py`, `relay_api/domain/events.py`; tests `tests/integration/test_events.py`.
**Interfaces:** Produces `GET /v1/tasks/{id}/events?after=<seq>&limit=` → JSON `{items: [TaskEventRead], next_after: int}`; with `Accept: text/event-stream` streams `id: <seq>\nevent: <type>\ndata: <json>\n\n`, honours `Last-Event-ID`, sends `: keepalive` every 10 s, closes after a terminal-state event. Polling of new rows every 500 ms (LISTEN/NOTIFY optional later).

- [ ] Step 1: Tests: `test_events_are_gapless_and_ordered`; `test_after_param_excludes_seen`; `test_sse_resumes_from_last_event_id` (httpx stream, read first 2 events, reconnect with header, assert next seq); `test_sse_closes_after_terminal_event`; `test_other_owner_404`.
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(events): ordered task events, JSON and SSE with resume".

### Task 8: Durable job queue with leases
**Files:** Create `relay_worker/queue.py`, `tests/integration/test_queue.py`, `docs/adr/0001-queue.md` (decision D-1).
**Interfaces:** Produces `async def lease_job(session, worker_id: str, lease_s: int = 30) -> Job | None` (`UPDATE jobs SET state='leased', leased_by, lease_until=now()+lease, attempt=attempt+1 WHERE id = (SELECT id FROM jobs WHERE state IN ('queued','leased') AND (state='queued' OR lease_until < now()) AND run_after <= now() ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *`); `async def heartbeat(session, job_id, worker_id, lease_s)`; `async def complete(session, job_id)`; `async def fail(session, job_id, error: str, retry_in_s: int | None)`; `MAX_ATTEMPTS = 3`.

- [ ] Step 1: Tests: `test_two_workers_never_lease_same_job` (50 jobs, 2 concurrent loops, sets disjoint); `test_expired_lease_is_reclaimed_with_attempt_increment`; `test_heartbeat_by_other_worker_rejected`; `test_fourth_attempt_marks_job_dead_and_task_failed`.
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(worker): Postgres lease queue with SKIP LOCKED".

### Task 9: Intent interpretation with mock model and clarification loop
**Files:** Create `relay_worker/providers/model.py`, `tests/fixtures/model/*.json`, `relay_api/routers/tasks.py` (add `POST /v1/tasks/{id}/inputs`), `tests/unit/test_intent.py`, `tests/integration/test_inputs.py`.
**Interfaces:** Produces `class Intent(BaseModel)`: `task_type: Literal["FIND","NAVIGATE","COMPARE","EXTRACT"]`, `success_predicate: list[str]` (required field names, e.g. `["program_name","age_range","registration_period","location"]`), `constraints: dict[str, str]`, `allowed_origins: list[str]`, `clarification: str | None` (set ⇒ task goes NEEDS_INPUT); `class ModelProvider(Protocol)`: `async def propose_intent(self, objective: str, context: dict, answers: dict[str,str]) -> Intent | MalformedOutput`; `MockModelProvider(fixture_dir)` picks fixture by objective hash and supports `malformed.json`. Route `POST /v1/tasks/{id}/inputs` body `{answer: str}` → 202; only valid in NEEDS_INPUT, else 409 `NOT_AWAITING_INPUT`; appends event `task.input_received`, re-queues job.

- [ ] Step 1: Tests: `test_intent_requires_success_predicate_nonempty`; `test_malformed_output_blocks_task_with_code_MODEL_OUTPUT_INVALID` (not FAILED, not retried); `test_clarification_sets_needs_input_and_pauses_dispatch` (no ToolAction rows); `test_input_resumes_to_queued`; `test_input_on_running_task_409`.
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(intent): typed intent via mock provider, clarification pause/resume".

### Task 10: Policy controller and URL policy (SSRF)
**Files:** Create `relay_worker/policy.py`, `tests/unit/test_url_policy.py`, `tests/unit/test_policy_budget.py`.
**Interfaces:** Produces `class ToolRequest(BaseModel)`: `task_id, tool: Literal["public_search","safe_public_fetch"], input: dict, step: int`; `class PolicyDecision`: `allowed: bool, code: str | None`; `class PolicyController(settings, flags)`: `def check(self, req: ToolRequest, usage: Usage, now) -> PolicyDecision`; `class UrlPolicy`: `async def resolve_and_check(self, url: str) -> ResolvedTarget` returning `(host, ip, port, scheme)` or raising `PolicyDenied(code)`. Deny codes: `POLICY_SCHEME` (not http/https), `POLICY_PRIVATE_ADDRESS` (RFC1918, 127/8, ::1, 169.254/16, fe80::/10, fc00::/7, 100.64/10, 0.0.0.0, metadata 169.254.169.254 and `metadata.google.internal`), `POLICY_PORT` (not 80/443), `POLICY_STEP_LIMIT` (step > 15), `POLICY_DEADLINE`, `POLICY_BUDGET`, `POLICY_TOOL_DISABLED` (flag), `POLICY_UNKNOWN_TOOL`. The resolved IP is pinned and returned so the fetch connects to it (no second resolution).

- [ ] Step 1: Tests (parametrized table ≥20 rows): `http://127.0.0.1`, `http://10.0.0.5`, `http://[::1]`, `http://169.254.169.254/latest/meta-data`, `http://0x7f000001`, `http://2130706433`, `http://localhost`, `ftp://x`, `https://example.com:8443`, decimal/octal IP forms, `https://user@evil.com@good.example` → denied with expected code; `https://93.184.216.34` style public → allowed. `test_rebinding_uses_pinned_ip` with a stub resolver returning public then private. Budget tests: step 16 denied; deadline passed denied; cost cap reached denied; browser tool denied when flag false.
- [ ] Step 2: Run → FAIL. Step 3: Implement (`ipaddress` stdlib; resolver injectable). Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(policy): deterministic tool policy and SSRF-safe URL resolution".

### Task 11: Safe public fetch and text extraction
**Files:** Create `relay_worker/adapters/fetch.py`, `relay_worker/adapters/extract.py`, `tests/fixtures/web/summer_soccer/index.html` (synthetic program page: name, ages 7–9, registration Mar 1–Apr 15 2026, location, contact; **no fee**), `tests/fixtures/web/redirect_to_private/`, `tests/integration/test_fetch.py` (local `http.server` in a thread on 127.0.0.1 with an allowlist override for tests only).
**Interfaces:** Produces `@dataclass FetchResult(url_final: str, status: int, content_type: str, body: bytes, sha256: str, retrieved_at: datetime, hops: list[str])`; `async def safe_public_fetch(url: str, policy: UrlPolicy, *, timeout_s=15, max_bytes=5_000_000, max_redirects=5, cancel: asyncio.Event) -> FetchResult` (httpx, `follow_redirects=False`, each hop re-checked via policy, body streamed and cut at max_bytes → `FETCH_TOO_LARGE`, content types allowed: text/html, text/plain, application/xhtml+xml; others → `FETCH_UNSUPPORTED_TYPE`; `Accept-Language: en-US`; fixed UA string `RELAY-Reader/0.1 (+contact URL)`; no cookies); `def extract_text(result: FetchResult) -> Extracted(text: str, title: str | None, links: list[str])` via `trafilatura.extract(..., include_links=True, include_tables=True, output_format="txt")` with fallback to stripped HTML text when trafilatura returns None.

- [ ] Step 1: Tests: `test_fetch_fixture_returns_sha_and_time`; `test_redirect_to_private_denied_at_hop`; `test_more_than_5_redirects_denied`; `test_body_over_limit_truncated_error`; `test_pdf_content_type_rejected`; `test_cancel_event_aborts_midstream`; `test_extract_contains_program_fields_and_not_nav_boilerplate`.
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(fetch): SSRF-safe streaming fetch and trafilatura extraction".

### Task 12: Deterministic verifier and receipt
**Files:** Create `relay_worker/verification/verifier.py`, `tests/unit/test_verifier.py`.
**Interfaces:** Produces `class Claim(BaseModel)`: `field: str, value: str, evidence_id: UUID`; `class EvidenceRecord`: `id, url, retrieved_at, excerpt: str (≤500 chars), doc_sha256, source_quality: Literal["OFFICIAL","ORGANIZATION","THIRD_PARTY"]`; `def normalize(value: str, kind: Literal["text","date","money"]) -> str`; `def verify_claims(claims, evidence_by_id, documents_by_sha) -> list[VerifiedClaim(claim, supported: bool, reason)]` where supported ⇔ `normalize(value) in normalize(excerpt)` and `excerpt in document_text`; `def build_receipt(intent: Intent, verified: list[VerifiedClaim], blocked_code: str | None) -> Receipt(status: Literal["VERIFIED","PARTIAL","BLOCKED"], confirmed: list[Claim], uncertain: list[Claim], missing: list[str], next_action: {label, url} | None)`. Rules: VERIFIED ⇔ every field in `success_predicate` has ≥1 supported claim and no unsupported claim for those fields; BLOCKED ⇔ `blocked_code` set; else PARTIAL. Missing fields render as `"Not published"` with no value. `source_quality` assigned by `classify_source(url, intent) -> quality` per audit G-4.

- [ ] Step 1: Tests: `test_supported_when_value_in_excerpt_and_excerpt_in_doc`; `test_unsupported_when_excerpt_not_in_doc` (tampered excerpt); `test_date_normalization_matches_variants` ("March 1, 2026" vs "2026-03-01"); `test_missing_fee_yields_partial_with_not_published`; `test_all_predicate_fields_supported_yields_verified`; `test_conflicting_dates_two_sources_yields_partial_with_both_claims_uncertain`; `test_blocked_code_yields_blocked`; `test_classify_source_gov_official`, `_task_url_host_official`, `_aggregator_third_party`.
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(verify): deterministic evidence verification and receipt rules".

### Task 13: Orchestrator for FIND through one fetch, with crash recovery
**Files:** Create `relay_worker/orchestrator.py`, `relay_worker/providers/search.py` (`FixtureSearchProvider` returning fixture URLs for an objective), `relay_worker/main.py` (loop: lease → run → complete), `tests/integration/test_orchestrator.py`.
**Interfaces:** Produces `async def run_job(session_factory, job: Job, deps: Deps, cancel: asyncio.Event) -> None` where `Deps(model: ModelProvider, search: SearchProvider, policy: PolicyController, url_policy: UrlPolicy, clock)`. Sequence: RUNNING (event `task.running`) → `propose_intent` → if clarification → NEEDS_INPUT → stop; else for each candidate URL (≤3): ToolAction PROPOSED → policy → IN_FLIGHT → fetch+extract → evidence rows → COMPLETED, event `task.step` with user-facing text derived from tool metadata (e.g. "Read official page: <host>") → VERIFYING (`task.verifying`) → receipt → terminal state + event `task.finished {status}`. Heartbeat event `task.heartbeat` every 2 s while RUNNING. Every state change goes through `transition()` and bumps `tasks.revision`. Each ToolAction has a deterministic `seq`; re-running a job skips ToolActions already COMPLETED (idempotent replay for safe reads).

- [ ] Step 1: Tests: `test_find_fixture_end_to_end_partial_receipt` (fee missing → PARTIAL; events types in order received, queued, running, step…, verifying, finished); `test_first_event_after_running_within_2s`; `test_crash_after_fetch_before_receipt_recovers_once` (inject exception after evidence insert; expire lease; rerun; exactly one receipt; evidence rows not duplicated; seq gapless); `test_policy_denied_candidate_recorded_as_DENIED_and_task_continues`; `test_all_candidates_denied_yields_blocked_with_alternative_text`; `test_deadline_exceeded_yields_partial_with_POLICY_DEADLINE`.
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(orchestrator): FIND vertical slice with idempotent replay".

### Task 14: Cancellation
**Files:** Modify `relay_api/routers/tasks.py` (add `POST /v1/tasks/{id}/cancellations`), `relay_worker/orchestrator.py`; tests `tests/integration/test_cancel.py`.
**Interfaces:** Produces route → 202 `{state:"CANCEL_REQUESTED", acknowledged_at}`; transition from any live state, 409 `NOT_CANCELLABLE` from terminal; event `task.cancel_requested`. Worker: before every ToolAction and every state write, `await revocation_check(task_id)` reads `tasks.state`; if CANCEL_REQUESTED → set `cancel` event, abort fetch, mark in-flight action CANCELLED, transition to CANCELLED with event `task.finished {status:"CANCELLED"}`. Bounded shutdown: 5 s after revocation, force-close.

- [ ] Step 1: Tests: `test_cancel_ack_event_written_within_2s` (measure API round trip + event presence); `test_no_tool_action_created_after_cancel_seq` (cancel during slow fixture fetch; assert max(tool_actions.seq created_at) < cancel event time); `test_in_flight_fetch_aborted_within_5s`; `test_cancel_terminal_409`; `test_cancelled_receipt_absent_and_state_cancelled`; `test_cancel_other_owner_404`.
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(cancel): revocation before dispatch, bounded in-flight shutdown".

### Task 15: Usage ledger, budget stop and `/v1/usage`
**Files:** Create `relay_worker/usage.py`, `relay_api/routers/usage.py`; modify orchestrator; tests `tests/integration/test_usage.py`.
**Interfaces:** Produces `class UsageLedger`: `async def record(session, task_id, *, tool_actions=0, model_in=0, model_out=0, est_cost_cents=0)`; cost estimate from `MockModelProvider` is 0 unless fixture declares `cost_cents`; `PolicyController` reads ledger before each action; cap reached → PARTIAL with `POLICY_BUDGET`. Route `GET /v1/usage` → `{period_start, tasks_created, tasks_verified, tool_actions, est_cost_cents, limits:{active_tasks:1, tool_actions:15, cost_cap_cents:10}}` for the principal only.

- [ ] Step 1: Tests: `test_ledger_counts_tool_actions`; `test_budget_exhausted_stops_with_partial_and_code`; `test_usage_endpoint_owner_scoped_totals`; `test_ledger_has_no_raw_content_columns` (schema introspection).
- [ ] Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS.
- [ ] Step 5: Commit "feat(usage): per-task ledger, budget stop, usage endpoint".

### Task 16: Thin accessible web client for the slice
**Files:** Create `apps/web/` (Next.js app router): `app/page.tsx` (Home composer), `app/task/[id]/page.tsx` (session + receipt), `lib/api.ts` (generated types from `packages/contracts/openapi.json` via `openapi-typescript`, fetch wrapper with `Idempotency-Key` = `crypto.randomUUID()` per submit), `lib/auth.ts` (dev token from env for now), `components/composer/Composer.tsx`, `components/task/EventList.tsx`, `components/receipt/Receipt.tsx`; tests `components/**/*.test.tsx` (Vitest + Testing Library + jest-axe), `e2e/find.spec.ts` (Playwright Node against API+worker with fixtures).
**Interfaces:** Consumes Tasks 5, 7, 12, 14 routes. Produces components with props: `Composer({onSubmit(objective: string, url?: string): Promise<void>; disabled: boolean})`; `EventList({events: TaskEventRead[]})` with `role="log"` and `aria-live="polite"`; `Receipt({receipt})` renders status label text + icon, confirmed facts table with source link per row, "Not published" for missing, primary button "Open official page" (`<a target=_blank rel="noopener noreferrer">`), never the word "Registered". No orb in this plan (Plan 3).

- [ ] Step 1: Tests: `Composer.test.tsx` — empty submit disabled; Enter submits once (no duplicate call); error shown inline. `EventList.test.tsx` — events rendered in seq order; live region present; axe no violations. `Receipt.test.tsx` — PARTIAL shows "Partial" text and amber token; missing field shows "Not published"; CTA text exact; axe no violations. `e2e/find.spec.ts` — submit fixture objective, wait for "Partial", assert source link host and no network call to non-localhost (route interception).
- [ ] Step 2: Run `npm test` and `npx playwright test` → FAIL.
- [ ] Step 3: Implement with Tailwind tokens from spec §5 (`background #090E17, surface #121D2C, elevated #19283A, foreground #F2F6FC, muted #A8B7C9, accent #67DFD6, info #75B6FF, warning #F4B960, success #58D6A4, danger #FF8585`), 16px base, 44px min targets, `prefers-reduced-motion` respected (no animation yet).
- [ ] Step 4: Run → PASS; capture screenshots at 390 and 1440 widths into `docs/evidence/plan1/`.
- [ ] Step 5: Commit "feat(web): composer, live event list, receipt with generated API types".

### Task 17: Plan 1 verification gate
**Files:** `docs/evidence/plan1/REPORT.md`.
- [ ] Step 1: Run full suite in CI; record counts (unit, integration, web, e2e) and durations in REPORT.md with the CI run URL.
- [ ] Step 2: Run `uv run pip-audit` and `npm audit --omit=dev`; record results; no live network calls in tests (assert via httpx transport mock + Playwright route interception).
- [ ] Step 3: Record measured: cancel ack latency, first-event latency, p50 of fixture FIND task over 20 runs.
- [ ] Step 4: Confirm zero occurrences of page text or prompts in logs (grep test on captured log output).
- [ ] Step 5: Open PR "Plan 1: foundation and first slice" with REPORT.md; request repository review if already available; Claude remains sole execution owner. Use a verified review skill or manual review, not an assumed slash command. Stop. No merge without owner approval.

---

## Plans 2–5 (indexed; written after Plan 1 lands)
| Plan | Scope (spec IDs) | Key acceptance criteria |
|---|---|---|
| 2 Workflows and context | NAVIGATE, COMPARE, EXTRACT (M05–M07, M11); `POST /v1/contexts` + `DELETE` with G-6 limits, EXIF strip, credential/ID pattern reject (M04); saved receipts `PUT/DELETE /v1/saved/{id}` and `DELETE /v1/tasks/{id}` (M12); preferences, privacy export/delete requests (M14); fixture suite for the 4 task types | per-type fixture tasks pass; upload abuse tests (oversized, polyglot, wrong magic) rejected; export contains all owner rows and nothing else; deletion cascades verified by row counts |
| 3 UI and orb | All MVP surfaces, 4 nav items, orb state machine (spec §6) in CSS/React, reduced motion, keyboard, screen reader, 320–1440 + 200% zoom (M15); light/high-contrast tokens (G-10) with contrast script | axe clean on every route; keyboard-only completion of a task; orb never sole status; screenshots at 5 widths committed |
| 4 Gated browser adapter | `approved_read_only_browser` behind `RELAY_BROWSER_ENABLED`; separate worker process; egress deny, mutation deny (no form submit, no file chooser, no downloads, no non-GET nav beyond allowlist), stop on login/CAPTCHA/payment detection, malicious fixture pages (U05) | all isolation tests pass or the flag stays OFF and adapter is removed; measured browser seconds per task |
| 5 Quality gates and ops | Benchmark harness 30/25/25/20 + ≥20 adversarial (M16, M17 todo), admin kill switches and flags (M17 spec), OTel with allowlisted attributes, staging definition, backup/restore drill, runbook | gates in audit §7 measured with denominators; false VERIFIED = 0; report committed |

Voice push-to-talk (M03) is scheduled in Plan 3 behind a flag with text fallback (decision D-4). Playwright browser work never starts before Plan 4's isolation environment is authorized.

## Self-review notes
- Spec coverage: M01 (Tasks 3–6), M02 partial (Task 16; attachments in Plan 2), M05 (9), M06 (10), M07 partial (11, 12; search provider live later), M09 (7, 13), M10 (14), M11 (12), M12 partial (16), M13 (15), M16 partial (8, 13). M03, M04, M08, M14, M15, M17 deferred to Plans 2–5 as indexed.
- Type consistency checked: `TaskRead`, `TaskEventRead`, `Intent`, `ToolRequest`, `FetchResult`, `Claim`, `Receipt`, `Job`, `Principal` are defined once and referenced by the same names.
- Review Focus items 1–5 are pinned to Tasks 10, 5, 13, 14, 12 respectively.

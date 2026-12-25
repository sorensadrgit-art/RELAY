# RELAY

Context-aware personal digital task concierge for parents and families. Hybrid web-first platform, intelligent orb, controlled autonomy. **Plan 1 implementation in progress on branch `plan-1/foundation-first-slice`; nothing deployed.**

## Execution ownership
**Claude Code is the sole implementation owner.** Hermes is not assigned and is not a prerequisite. The optional Hermes review prompt is retained for later owner-requested read-only review.

## Engineering handoff (read in order)
1. [Final design specification](docs/RELAY_Final_Design_Specification.md)
2. [Open-source research and dependency decisions](docs/OPEN_SOURCE_RESEARCH.md)
3. [Upstream adoption gates](docs/UPSTREAM_ADOPTION.md)
4. [Master product and architecture plan](tasks/plan.md)
5. [Ordered engineering backlog](tasks/todo.md)
6. [Master product engineering prompt](docs/RELAY_Master_Engineering_Prompt.md)
7. [Claude Code master execution directive](docs/RELAY_Claude_Code_Master_Prompt.md)
8. [Agent capability verification](docs/RELAY_Agent_Capabilities.md)
9. [Architecture and dependency audit](docs/RELAY_Architecture_and_Dependency_Audit_2026-12-23.md)
10. [Required Plan 1 preflight corrections and decisions](docs/RELAY_Plan_1_Preflight.md)
11. [Plan 1 — foundation and first slice](docs/superpowers/plans/2026-12-23-relay-p0-plan-1-foundation-and-first-slice.md)

Optional inactive reference: [Hermes read-only review prompt](docs/RELAY_Hermes_Master_Prompt.md).

P0: public read-only FIND, NAVIGATE, COMPARE and EXTRACT, verified receipts, explicit context sharing and cancellation. No external writes, unrestricted device control, private account automation, or paid execution.

Dependency strategy: narrow upstream libraries and vetted adapters, not a whole-app fork. No package versions or actual forks approved yet. Research notes and scores are not live benchmarks. Placeholder CI is not evidence of working application tests.

**Agent gate:** read the documents, inspect repository and available tools read-only, prepare the implementation-ready plan, stop. Separate explicit owner authorization required before writing code, installing dependencies, purchasing, deploying or consuming paid APIs.

## Development

Requirements: [uv](https://docs.astral.sh/uv/) 0.14+, Node 26+ (web app, from Task 16). Postgres 17 is only needed for integration tests; CI provides it as a service container. No Docker is required for unit tests.

```bash
uv sync --all-groups                 # install the workspace (services/api, services/worker) and dev tools
uv run pytest tests/unit -q          # unit tests
uv run ruff check . && uv run ruff format --check .
uv run mypy
RELAY_DATABASE_URL=postgresql+asyncpg://user:pw@localhost:5432/relay_test uv run pytest tests/integration -q  # needs Postgres 17
uv run uvicorn relay_api.main:create_app --factory --reload   # local API on :8000
```

Integration tests **skip** when `RELAY_DATABASE_URL` is unset. A skipped integration suite is not a pass; the CI job `integration` fails on any skip. The required status check is the `tests-ok` job, which aggregates every job explicitly.

All runtime flags are `RELAY_*` environment variables (see `services/api/relay_api/settings.py`). Defaults are offline: mock model, fixture search, browser disabled, no live providers, no paid calls. Live free-tier providers exist behind `RELAY_MODEL_PROVIDER=gemini` (+ `RELAY_GEMINI_API_KEY`) and `RELAY_SEARCH_PROVIDER=tavily` (+ `RELAY_TAVILY_API_KEY`); the worker refuses to start with a live provider and no key.

### Operations (Plan 5)

- **Kill switches**: `GET/PUT /v1/admin/flags` (JWT `role=admin`) toggles `tasks.accept` (new tasks get 503 `SERVICE_PAUSED`), `tool.safe_public_fetch`, `tool.public_search` and `tool.browser_action` (a disabled tool stops the task as BLOCKED `POLICY_TOOL_DISABLED`). The worker re-reads flags every 5 s and keeps the last values if the database is unreachable. `RELAY_BROWSER_ENABLED` remains the master switch for the browser; a flag can only turn it off.
- **Telemetry**: `RELAY_OTEL_EXPORTER=none|console|otlp` (+ `RELAY_OTEL_ENDPOINT`), `RELAY_LOG_LEVEL`. Spans `http.request`, `task.run`, `tool.action` carry only allowlisted attributes (ids, types, states, codes, hosts); every log line carries `trace=<id>`. No objective, page text or URL path is ever exported.
- **Benchmark**: `uv run python scripts/benchmark.py --out benchmark.md` (needs Postgres) runs `benchmark/cases.json` through the worker and fails on any false VERIFIED; `--adversarial` checks `benchmark/adversarial.json` names real tests. CI uploads `benchmark.md`.
- **Staging and backups**: `deploy/staging/` (compose, hardened api and worker containers). CI builds both images, brings the stack up, runs `scripts/staging_smoke.py` (health, task round trip, events, receipt, cancel, 401, no objective or page text in container logs) and tears it down on every push; `scripts/backup_drill.py` runs a pg_dump/pg_restore drill, and `deploy/staging/recover.sh` rebuilds a lost database server from a dump (rehearsed in the `staging` job). `scripts/sbom.sh` writes the SBOM. See [docs/RUNBOOK.md](docs/RUNBOOK.md).
- **Hosted auth and live providers (Plan 6)**: `RELAY_JWT_ROLE_CLAIM` (dotted path, e.g. `app_metadata.relay_role` for Supabase) selects RELAY's role claim; `scripts/hosted_auth_check.py` runs in CI when the owner has set the Supabase secrets. `scripts/provider_smoke.py` and `scripts/benchmark.py --live` run only in the `Live benchmark` workflow, which a person starts by hand. State and blockers: [docs/HANDOFF.md](docs/HANDOFF.md).

### Browser path (off by default)

`RELAY_BROWSER_ENABLED=true` lets the worker render a page in Chromium when the fetch adapter gets fewer than `RELAY_BROWSER_MIN_TEXT_CHARS` (200) characters of text. The visit runs in a child process with a scrubbed environment; Chromium can resolve only the policy-checked host, the context-wide request guard aborts anything that is not a GET to that host and port (popups are closed, WebSockets refused), rendered text is capped at 5 MB, and a visible login, CAPTCHA or payment form on an otherwise empty page stops the task as BLOCKED. Each visit gets `RELAY_BROWSER_TIME_S` (60) seconds. Browser tests need a Chromium: `uv run playwright install chromium`, or point `RELAY_BROWSER_EXECUTABLE` at one, then `uv run pytest tests/browser -q`; they skip without either outside CI.

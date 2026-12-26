# RELAY

Context-aware personal digital task concierge for parents and families. Hybrid web-first platform, intelligent orb, controlled autonomy. **Plans 1-6 are merged to `main`. Nothing is deployed.**

## Project status

Work is paused as of 2026-12-26. In its last live test RELAY got 64 of 100 questions right (target 90), with one wrong answer marked as verified (target 0). [PROJECT-STATUS.md](PROJECT-STATUS.md) explains in plain language what RELAY is for, what was built and why, the results, what remains, and the recommended next steps.

## Execution ownership
**Claude Code is the sole implementation owner.** Hermes is not assigned and is not a prerequisite. The optional Hermes review prompt is retained for later owner-requested read-only review.

## Engineering handoff

Start with [docs/HANDOFF.md](docs/HANDOFF.md) (current state, gates, what is blocked) and [docs/RUNBOOK.md](docs/RUNBOOK.md). [docs/PUBLIC_RELEASE.md](docs/PUBLIC_RELEASE.md) lists what is missing before other people use it, and [SECURITY.md](SECURITY.md) says how to report a problem. The documents below are the original specification and planning record, in reading order; where they differ from HANDOFF, HANDOFF is right.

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

Dependency strategy: narrow upstream libraries and vetted adapters, not a whole-app fork. Versions are locked; see docs/DEPENDENCIES.md. Research notes and scores are not live benchmarks.

**Owner gates:** a live benchmark run, deploying or hosting, spending or billing, paid APIs, credentials, legal choices such as the project licence, and closing the private alpha each need the owner's explicit go. Offline code, tests and documents go through a pull request that passes CI and review; what may be merged without asking is the owner's call and is recorded in [docs/HANDOFF.md](docs/HANDOFF.md).

## Development

Requirements: [uv](https://docs.astral.sh/uv/) 0.14+, Node 26+ (web app, from Task 16). Postgres 17 is only needed for integration tests; CI provides it as a service container. No Docker is required for unit tests.

```bash
uv sync --all-groups                 # install the workspace (services/api, services/worker) and dev tools
uv run pytest tests/unit -q          # unit tests
uv run ruff check . && uv run ruff format --check .
uv run mypy
RELAY_DATABASE_URL=postgresql+asyncpg://user:pw@localhost:5432/relay_test uv run pytest tests/integration -q  # needs Postgres 17
RELAY_DATABASE_URL=postgresql+asyncpg://user:pw@localhost:5432/relay_dev scripts/dev.sh   # the whole app on :3000, with test pages
```

Integration tests **skip** when `RELAY_DATABASE_URL` is unset. A skipped integration suite is not a pass; the CI job `integration` fails on any skip. The required status check is the `tests-ok` job, which aggregates every job explicitly.

All runtime flags are `RELAY_*` environment variables (see `services/api/relay_api/settings.py`). In `staging` and `prod` the owner's limits apply (5 tasks a day per person, 25 for everyone, 400 Gemini requests a day, 900 Tavily credits a month; [docs/RUNBOOK.md](docs/RUNBOOK.md), "Limits"). RELAY reads pages as `RELAYBot` and follows `robots.txt` ([docs/BOT.md](docs/BOT.md)); what happens to people's data is in [docs/PRIVACY.md](docs/PRIVACY.md). Defaults are offline: mock model, fixture search, browser disabled, no live providers, no paid calls. Live free-tier providers exist behind `RELAY_MODEL_PROVIDER=gemini` (+ `RELAY_GEMINI_API_KEY`) and `RELAY_SEARCH_PROVIDER=tavily` (+ `RELAY_TAVILY_API_KEY`); the worker refuses to start with a live provider and no key.

### Operations (Plan 5)

- **Kill switches**: `GET/PUT /v1/admin/flags` (JWT `role=admin`) toggles `tasks.accept` (new tasks get 503 `SERVICE_PAUSED`), `tool.safe_public_fetch`, `tool.public_search` and `tool.browser_action` (a disabled tool stops the task as BLOCKED `POLICY_TOOL_DISABLED`). The worker re-reads flags every 5 s and keeps the last values if the database is unreachable. `RELAY_BROWSER_ENABLED` remains the master switch for the browser; a flag can only turn it off.
- **Telemetry**: `RELAY_OTEL_EXPORTER=none|console|otlp` (+ `RELAY_OTEL_ENDPOINT`), `RELAY_LOG_LEVEL`. Spans `http.request`, `task.run`, `tool.action` carry only allowlisted attributes (ids, types, states, codes, hosts); every log line carries `trace=<id>`. No objective, page text or URL path is ever exported.
- **Benchmark**: `uv run python scripts/benchmark.py --out benchmark.md` (needs Postgres) runs `benchmark/cases.json` through the worker and fails on any false VERIFIED; `--adversarial` checks `benchmark/adversarial.json` names real tests. CI uploads `benchmark.md`.
- **Staging and backups**: `deploy/staging/` (compose, hardened api and worker containers). CI builds both images, brings the stack up, runs `scripts/staging_smoke.py` (health, task round trip, events, receipt, cancel, 401, no objective or page text in container logs) and tears it down on every push; `scripts/backup_drill.py` runs a pg_dump/pg_restore drill, and `deploy/staging/recover.sh` rebuilds a lost database server from a dump (rehearsed in the `staging` job). `scripts/sbom.sh` writes the SBOM. See [docs/RUNBOOK.md](docs/RUNBOOK.md).
- **Hosted auth and live providers (Plan 6)**: `RELAY_JWT_ROLE_CLAIM` (dotted path, e.g. `app_metadata.relay_role` for Supabase) selects RELAY's role claim; `scripts/hosted_auth_check.py` runs in CI when the owner has set the Supabase secrets. `scripts/provider_smoke.py` and `scripts/benchmark.py --live` run only in the `Live benchmark` workflow, which a person starts by hand. State and blockers: [docs/HANDOFF.md](docs/HANDOFF.md).

### Browser path (off by default)

`RELAY_BROWSER_ENABLED=true` lets the worker render a page in Chromium when the fetch adapter gets fewer than `RELAY_BROWSER_MIN_TEXT_CHARS` (200) characters of text. The visit runs in a child process with a scrubbed environment; Chromium can resolve only the policy-checked host, the context-wide request guard aborts anything that is not a GET to that host and port (popups are closed, WebSockets refused), rendered text is capped at 5 MB, and a visible login, CAPTCHA or payment form on an otherwise empty page stops the task as BLOCKED. Each visit gets `RELAY_BROWSER_TIME_S` (60) seconds. Browser tests need a Chromium: `uv run playwright install chromium`, or point `RELAY_BROWSER_EXECUTABLE` at one, then `uv run pytest tests/browser -q`; they skip without either outside CI.

## Licence

RELAY is licensed under the [Apache License 2.0](LICENSE); see [NOTICE](NOTICE). The packages it
builds on keep their own licences: [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) has the
texts, [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) the overview.

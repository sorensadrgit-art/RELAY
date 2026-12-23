# Plan 1 verification report — foundation and first slice

Branch `plan-1/foundation-first-slice`, head `ae60e8e`, 2026-12-23.
Green CI run: https://github.com/sorensadrgit-art/RELAY/actions/runs/51367547367

## 1. Test suite (CI, Ubuntu, Python 3.13, Node 26, Postgres 17)

| job | what | result | duration |
|---|---|---|---|
| lint | ruff check + format --check | pass | 7 s |
| typecheck | mypy strict, 36 files | pass | 18 s |
| audit | pip-audit --strict on the exported lock | pass | 15 s |
| unit | pytest tests/unit: 129 passed | pass | 10 s |
| integration | pytest tests/integration against Postgres 17: 63 passed, skips forbidden | pass | 40 s |
| web | npm audit (prod), generated-type drift check, eslint, tsc, Vitest 10 passed, next build | pass | 41 s |
| e2e | real API + worker (fixture web mode) + Postgres, Playwright 3 passed, latency gates, log grep | pass | 91 s |
| tests-ok | required check; fails on any failed, cancelled or unexpectedly skipped job | pass | 5 s |

Local (Windows, Python 3.14, no Postgres): `uv run pytest -q` → 129 passed, 63 skipped (integration needs RELAY_DATABASE_URL); `npm test` → 10 passed.

TDD evidence: every task was committed tests-first; integration RED runs were observed in CI, e.g. 51358695975 (orchestrator), 51360575960 (cancel), 51361317770 (usage), each followed by a GREEN run. The per-task test logs are in the plan ledger (`task-N-tests.log`).

## 2. Dependency audits

- `pip-audit --strict --no-deps` on `uv export --all-groups`: **No known vulnerabilities found** (CI audit job and local run, 2026-12-23).
- `npm audit --omit=dev --audit-level=high` in apps/web: **0 vulnerabilities** (also 0 with dev dependencies).
- No live network in tests: worker fetch tests use `httpx.MockTransport`; the e2e worker runs `RELAY_FIXTURE_WEB=1` (test env only, refused elsewhere) and Playwright aborts and records any request to a non-localhost host (`e2e/find.spec.ts`: recorded list must be empty). Live providers, paid APIs and browser automation stay off (`RELAY_MODEL_PROVIDER=mock`, `RELAY_SEARCH_PROVIDER=fixture`, `RELAY_BROWSER_ENABLED=false`).

## 3. Measured latencies (CI e2e job, `scripts/measure_plan1.py`, run 51367547367)

| measure (20 sequential fixture FIND runs, all PARTIAL) | seconds | gate | ok |
|---|---|---|---|
| first progress event, max over runs | 0.549 | ≤ 2 | yes |
| stop ack round trip, max over 5 | 0.008 | ≤ 2 | yes |
| fixture FIND task p50 | 0.519 | ≤ 15 | yes |
| fixture FIND task p95 | 0.549 | ≤ 60 | yes |

Caveat: the fixture page is served in-process; real pages add network time. The in-flight cancel path is covered by `tests/integration/test_cancel.py` (`CANCEL_GRACE_S` bounded shutdown, no tool action after the cancel seq).

## 4. Logs contain no page text

CI step "No page text or objectives in server logs" greps `api.log` and `worker.log` for the fixture facts and the objective text after the e2e and measurement runs; zero matches (step passes, run above). Raw model output and page text are never persisted: evidence rows hold a ≤500-char excerpt plus SHA-256 and URL only (`tests/unit/test_verifier.py`, `tests/integration/test_usage.py::test_ledger_has_no_raw_content_columns`).

## 5. Visual evidence

`docs/evidence/plan1/home-{390,1440}.png` and `task-partial-{390,1440}.png` — captured by `apps/web/e2e/screens.spec.ts` with a mocked API shaped like the real receipt (the real slice is exercised by `find.spec.ts` in CI; its screenshot is in the `e2e-evidence` artifact). Every spec color pair passes WCAG AA; 16 px base; 44 px targets; `prefers-reduced-motion` honored (no animation in Plan 1).

## 6. Not done / untested

- Integration tests run only in CI (no Postgres on the workstation).
- The real-backend e2e screenshot is a CI artifact, not committed.
- Hosted auth (JWKS) is wired but unexercised; Plan 1 uses the dev issuer only.
- No benchmark harness yet (Plan 5); the 20-run latency sample is one fixture task.

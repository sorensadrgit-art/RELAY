# Plan 1 verification report — foundation and first slice

Branch `plan-1/foundation-first-slice`, head `1222171`, 2026-12-23.
Green CI run (after the review fix pass): https://github.com/sorensadrgit-art/RELAY/actions/runs/51375817504
Pre-review green run: https://github.com/sorensadrgit-art/RELAY/actions/runs/51367547367

## 1. Test suite (CI, Ubuntu, Python 3.13, Node 26, Postgres 17)

| job | what | result | duration |
|---|---|---|---|
| lint | ruff check + format --check | pass | 8 s |
| typecheck | mypy strict, 36 files | pass | 13 s |
| audit | pip-audit --strict on the exported lock | pass | 21 s |
| unit | pytest tests/unit: 131 passed | pass | 10 s |
| integration | pytest tests/integration against Postgres 17: 69 passed, skips forbidden | pass | 44 s |
| web | npm audit (prod), generated-type drift check, eslint, tsc, Vitest 10 passed, next build | pass | 26 s |
| e2e | real API + worker (fixture web mode) + Postgres, Playwright 3 passed, latency gates, log grep | pass | 100 s |
| tests-ok | required check; fails on any failed, cancelled or unexpectedly skipped job | pass | 6 s |

Local (Windows, Python 3.14, no Postgres): `uv run pytest -q` → 131 passed, 69 skipped (integration needs RELAY_DATABASE_URL); `npm test` → 10 passed.

TDD evidence: every task was committed tests-first; integration RED runs were observed in CI, e.g. 51358695975 (orchestrator), 51360575960 (cancel), 51361317770 (usage), each followed by a GREEN run. The per-task test logs are in the plan ledger (`task-N-tests.log`).

## 2. Dependency audits

- `pip-audit --strict --no-deps` on `uv export --all-groups`: **No known vulnerabilities found** (CI audit job and local run, 2026-12-23).
- `npm audit --omit=dev --audit-level=high` in apps/web: **0 vulnerabilities** (also 0 with dev dependencies).
- No live network in tests: worker fetch tests use `httpx.MockTransport`; the e2e worker runs `RELAY_FIXTURE_WEB=1` (test env only, refused elsewhere) and Playwright aborts and records any request to a non-localhost host (`e2e/find.spec.ts`: recorded list must be empty). Live providers, paid APIs and browser automation stay off (`RELAY_MODEL_PROVIDER=mock`, `RELAY_SEARCH_PROVIDER=fixture`, `RELAY_BROWSER_ENABLED=false`).

## 3. Measured latencies (CI e2e job, `scripts/measure_plan1.py`, run 51375817504)

| measure (20 sequential fixture FIND runs, all PARTIAL) | seconds | gate | ok |
|---|---|---|---|
| first progress event, max over runs | 0.557 | ≤ 2 | yes |
| stop ack round trip, max over 5 | 0.007 | ≤ 2 | yes |
| fixture FIND task p50 | 0.506 | ≤ 15 | yes |
| fixture FIND task p95 | 0.561 | ≤ 60 | yes |

Caveat: the fixture page is served in-process; real pages add network time. The in-flight cancel path is covered by `tests/integration/test_cancel.py` (`CANCEL_GRACE_S` bounded shutdown, no tool action after the cancel seq).

## 4. Logs contain no page text

CI step "No page text or objectives in server logs" greps `api.log` and `worker.log` for the fixture facts and the objective text after the e2e and measurement runs; zero matches (step passes, run above). Raw model output and page text are never persisted: evidence rows hold a ≤500-char excerpt plus SHA-256 and URL only (`tests/unit/test_verifier.py`, `tests/integration/test_usage.py::test_ledger_has_no_raw_content_columns`).

## 5. Visual evidence

`docs/evidence/plan1/home-{390,1440}.png` and `task-partial-{390,1440}.png` — captured by `apps/web/e2e/screens.spec.ts` with a mocked API shaped like the real receipt (the real slice is exercised by `find.spec.ts` in CI; its screenshot is in the `e2e-evidence` artifact). Every spec color pair passes WCAG AA; 16 px base; 44 px targets; `prefers-reduced-motion` honored (no animation in Plan 1).

## 6. Independent review and fix pass

A fresh reviewer (most capable model, read-only, whole branch 5f1fbbf..ae60e8e) found 2 Critical, 6 Important, 9 Minor. All Critical and Important findings were fixed test-first: the eight new tests were pushed alone and failed in CI (run 51372254058: unit 2 failed, integration 8 failed), then the fixes made them pass (run 51375817504).

| # | finding | fix | test |
|---|---|---|---|
| 1 | deadline anchored on the first `task.running`, so a task resumed after a clarification was already expired | anchor on the latest run | `test_deadline_restarts_when_a_task_resumes_after_clarification` |
| 2 | httpx transport errors crashed the step: a dead link became FAILED after 3 retries | `FetchError(FETCH_TRANSPORT)`, page skipped | `test_transport_error_is_a_fetch_error_not_a_crash`, `test_unreachable_page_is_skipped_not_fatal` |
| 3 | dispatch not fenced against a cancel or a lost lease between the check and the commit | task row locked check→commit; lease re-checked in the same transaction; `_finish` fenced too | `test_cancel_during_dispatch_waits_for_the_dispatch_to_commit`, `test_lost_lease_during_dispatch_writes_nothing_and_worker_survives` |
| 4 | worker process exited on `LeaseLost` | attempt ends quietly | same as 3 |
| 5 | a stop with zero pages read gave PARTIAL with every field "Not published" | BLOCKED with the stop code and a reason | `test_deadline_before_any_page_is_read_yields_blocked_not_partial`, `test_budget_exhausted_before_any_fetch_is_blocked_with_code` |
| 6 | `.us` counted as OFFICIAL | only `<x>.<state>.us` is official | `test_classify_source_dot_us_is_not_official` |
| 7 | task deadline not enforced on an in-flight fetch | `FETCH_DEADLINE` fails the step, sets `POLICY_DEADLINE` | `test_fetch_past_the_task_deadline_fails_the_step_and_blocks` |
| 8 | `fail_task` raised `IllegalTransition` from CANCEL_REQUESTED | ends CANCELLED | `test_dead_job_on_cancel_requested_task_marks_it_cancelled` |

Deferred minors and every ruling are in `docs/evidence/plan1/ledger.md`.

## 7. Not done / untested

- Integration tests run only in CI (no Postgres on the workstation).
- The real-backend e2e screenshot is a CI artifact, not committed.
- Hosted auth (JWKS) is wired but unexercised; Plan 1 uses the dev issuer only.
- No benchmark harness yet (Plan 5); the 20-run latency sample is one fixture task.

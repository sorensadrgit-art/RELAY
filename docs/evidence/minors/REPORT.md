# Minors batch evidence: deferred minors from Plans 3, 4 and 5

Branch `minors/plans-3-5`, cut from `main` at 8cdc450 (PR #13 merged). No plan document: the
scope is the three "Deferred minors" lists in the Plan 3, 4 and 5 reports, triaged below.
Nothing deployed; no live provider, no paid call; `RELAY_BROWSER_ENABLED` still off by default.

## 1. Triage

27 deferred minors. 22 fixed test-first, 2 fixed by inspection (no test can reach them), 3
ruled out. Each fix's RED was observed locally for unit and web tests; integration and browser
tests were collected locally and run only in CI (no Postgres or Chromium on the workstation).

### Ruled out (code stands)

- **Progressive-JPEG APPn after SOS copied verbatim** (Plan 3). The stripper's output is stored,
  never served to a browser, and the segments carry no identifying metadata the stripper targets.
  Cost if wrong: an APPn segment with metadata survives in a stored screenshot nobody reads.
- **Event log and status line both announce** (Plan 3). They say different things: the status line
  gives the coarse state, the log the step narrative. The only overlap is the first and last
  event. Removing one live region would lose information for a screen reader user.
- **`proc.kill()` kills only the Python child** (Plan 4). Driver and Chromium exit on stdin EOF,
  which the tests cover. A POSIX process-group kill would not run on the Windows workstation
  and the deterministic path adds platform branches for a case the EOF path already handles.

### Fixed by inspection only

- **`ALTER ROLE ... PASSWORD` visible under `log_statement=ddl`** (Plan 5): `deploy/staging/migrate.py`
  now runs `SET LOCAL log_statement = 'none'` in the transaction that sets role passwords.
  `relay_admin` is the compose cluster's `POSTGRES_USER`, so the SET is permitted. No test runs
  the staging migrate one-shot; the `staging` CI job validates `docker compose config` only.
  `scripts/benchmark.py` keeps its ALTER ROLE unchanged: the CI admin role is not a superuser.
- **`.dockerignore` `.env` did not match `deploy/staging/.env`** (Plan 5): patterns are now
  `**/.env`, `**/.env.*`, `!**/.env.example`. Verified by reading; no image is built in CI.

## 2. Fixes, by commit

| commit | minors | what changed | tests (RED→GREEN) |
|---|---|---|---|
| 56729f0 | P4 4, 5, 6 | Browser adapter: budget that rounds to 0 ms raises `BROWSER_TIMEOUT` before any child spawns (Playwright reads 0 as "no timeout"); malformed child output or a missing result key is `BROWSER_FAILED`, not an unhandled KeyError; runner docstring says `python -m` imports the package `__init__`. | `tests/unit/test_browser_adapter.py`: `test_exhausted_budget_is_a_timeout_before_any_child_starts`, `test_malformed_child_result_is_a_browser_failure` |
| 7e7567d | P4 1, 2, 3, 10; P5 4 | Orchestrator browser path: a fetch row completed by a browser stop stores `stop_code`, and the replay branch blocks with it instead of counting the page as read; a `BROWSER_CANCELLED` mid-visit marks both actions CANCELLED with no extraction and no "Could not render a page" step; a `_browse` policy denial with a stop code stops the task (as the fetch path does) and the span gets `policy.code`; the browser action accrues its 2-cent reserve in the ledger. `test_flag_off_never_proposes_a_browser_action` renamed to `test_flag_off_denies_the_browser_action_without_spawning`. | `tests/integration/test_browser_fallback.py`: `test_replay_after_a_stop_keeps_the_stop_code`, `test_cancel_during_the_browser_visit_cancels_the_fetch_action`, `test_browser_budget_denial_stops_the_task`, plus a ledger assertion in `test_thin_fetch_falls_back_to_the_browser_text` (CI-only) |
| 1012904 | P4 8, 11 | `pytestmark = pytest.mark.browser` moved from `tests/browser/conftest.py` (where it marks nothing) to `tests/browser/test_runner.py`; `-m "not browser"` now deselects all 11. Runner counts password, CAPTCHA and card signals across every frame on the pinned host, so a login form inside a same-host iframe is a stop signal. | `CI=1 uv run pytest tests/browser --collect-only -q -m "not browser"` → 11 deselected (local); `test_login_form_inside_a_same_host_frame_is_a_signal` with fixture page `/login-in-frame` (CI-only) |
| 512408f | P5 1, 2, 3, 5, 6 | `score()` counts an expected-VERIFIED case with wrong field values as a false VERIFIED; `check_inventory` rejects a test function whose decorators include `mark.skip` or `mark.xfail`; drill `TABLES` lists all 13 app tables; benchmark worker URL built with `make_url`; unreachable `--database-url` guard removed. | `tests/unit/test_benchmark_scoring.py`: `test_expected_verified_with_wrong_values_is_a_false_verified`, `test_check_inventory_rejects_a_skipped_or_xfailed_test`; `tests/unit/test_backup_drill.py`: `test_drill_compares_every_app_table` (asserts `TABLES == APP_TABLES`) |
| 5ea5386 | P5 7, 8, 9 | `.dockerignore` nested patterns; `RELAY_JWT_JWKS_URL` documented in `deploy/staging/.env.example` as the hosted-issuer auth path; migrate one-shot keeps role passwords out of the Postgres log. | inspection only (see above) |
| 3b0b1ac | P3 2, 3, 4, 6 | Light token set reachable: when high contrast is off, `prefers-color-scheme: light` selects `data-theme="light"` in both `applyPreferences` and the pre-paint script. Nav returns null on `/signin`. Save/Saved and Start talking/Stop drop `aria-pressed` (their label already carries the state; the Activity filter keeps `aria-pressed` because its labels are constant). Export anchor is attached before the click, removed after, blob URL revoked on the next tick. Playwright config pins `colorScheme: "dark"` so evidence screenshots keep the spec's default look; jsdom 31 answers light, so the vitest setup stubs `matchMedia` dark. | `lib/prefs.test.ts` (2 new), `Nav.test.tsx` (1 new), `TaskActions.test.tsx` and `PushToTalk.test.tsx` (assertions inverted), `settings/page.test.tsx` (export test asserts attached-at-click and revoke-after-click) |
| ab7b3a4 | P3 7 | `scripts/contrast.py` checks the `background` token (button text) on the `accent` and `danger` fills and prints the row. Repo tokens: 14.54 and 10.41 on the dark set; every set passes. | `tests/unit/test_contrast.py`: `test_check_covers_button_text_on_the_accent_and_danger_fills` |

## 3. Local verification (Windows, Python 3.14, Node)

| check | result |
|---|---|
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 154 files left unchanged |
| `uv run mypy` | Success: no issues found in 55 source files |
| `uv run pytest tests/unit -q` | 260 passed |
| `uv run pytest tests/integration --collect-only -q` | collected (7 in test_browser_fallback) |
| `CI=1 uv run pytest tests/browser --collect-only -q -m "not browser"` | no tests collected (11 deselected) |
| `uv run python scripts/contrast.py` | all sets pass; button row printed |
| `npx vitest run` (apps/web) | 74 passed, 17 files |
| `npm run lint`, `npm run typecheck` (apps/web) | clean |

## 4. CI

Pull request [#14](https://github.com/sorensadrgit-art/RELAY/pull/14). Run on head ab7b3a4 (the branch name does not match the push trigger, so the PR event ran it): [51549798067](https://github.com/sorensadrgit-art/RELAY/actions/runs/51549798067), all eleven jobs green: lint, typecheck, audit, unit, integration, browser, e2e, web, staging, detect, tests-ok. Integration includes the four new browser-fallback tests and the benchmark and drill steps; browser includes the iframe signal test.

## 5. Review follow-up (PR #15)

PR #14 was squash-merged by the owner at ab7b3a4 (main dd3ee5a) before this report and the Codex
review findings landed. Both findings were real and are fixed on `minors/review-fixes`, tests first:

- **Disabled browser tool stopped the task.** `POLICY_TOOL_DISABLED` is in `STOP_CODES`, so the
  #14 change that lets a browser-action policy denial stop the task also stopped it when an admin
  disables `tool.browser_action` (or `RELAY_BROWSER_ENABLED` is off with an adapter configured),
  against M17's "disable browser without losing search-only flow". Only deadline, budget and
  step-limit denials of the browser action stop the task now. Test: the flag-off test asserts the
  task is not BLOCKED and the fetch action completed. Main carried this regression between the
  #14 merge and the #15 merge; it is reachable only with the browser flag on, which nothing sets.
- **Cancel landing as the visit succeeds left the browser action IN_FLIGHT.** The adapter accepts a
  finished child even with the cancel event set, so `_browse` can return a page after a cancel;
  the cancel branch in `_step` now finalizes that action as CANCELLED. Test:
  `test_cancel_that_lands_as_the_visit_succeeds_finalizes_both_actions`.

CI: test-only head 58ee350 [51556112079](https://github.com/sorensadrgit-art/RELAY/actions/runs/51556112079), integration 2 failed / 135 passed (`assert 'BLOCKED' != 'BLOCKED'`, browser action `IN_FLIGHT`); fix head 32c4963 [51556620136](https://github.com/sorensadrgit-art/RELAY/actions/runs/51556620136), all eleven jobs green.

## 6. Still deferred after this batch

None from the three lists. The three ruled-out items above stand as rulings, not as open work.

## 7. Unresolved risks (unchanged from Plan 5)

Integration, browser and e2e tests run only in CI. The staging stack has never been brought up,
so the migrate SET LOCAL and the `.dockerignore` change are verified by reading. Hosted auth has
never been exercised against a real issuer. The iframe detection counts signals on the pinned
host only: a login form in a cross-origin frame is still not a stop signal, by design (the
adapter never follows a third-party origin).

# Plan 4 evidence: gated browser adapter

Branch `plan-4/browser-adapter` over `main` e83fdbc. Flag `RELAY_BROWSER_ENABLED` stays **off** by default; nothing in this plan turns the browser on anywhere.

## 1. Test suite (CI, Ubuntu, Python 3.13, Playwright Chromium, Postgres 17)

| job | what | count | run |
|---|---|---|---|
| unit | policy flags, helpers, adapter with a fake child, build_deps | 221 | [51481240001](https://github.com/sorensadrgit-art/RELAY/actions/runs/51481240001) |
| browser | child runner against a hostile fixture host (new job) | 10 | [51481240001](https://github.com/sorensadrgit-art/RELAY/actions/runs/51481240001) |
| integration | orchestrator fallback, stop path, flag-off path (4 new) | 124 | [51481240001](https://github.com/sorensadrgit-art/RELAY/actions/runs/51481240001) |
| web, e2e | unchanged | 71, 7 | [51481240001](https://github.com/sorensadrgit-art/RELAY/actions/runs/51481240001) |

Local: unit 221 and browser 10 green on Chromium 1255 via `RELAY_BROWSER_EXECUTABLE`; integration CI-only (no Postgres on the workstation).

## 2. U05 evidence (spec M08, tool registry paragraph, todo U05)

| claim | mechanism | proof |
|---|---|---|
| Egress isolation | Chromium `--host-resolver-rules=MAP <host> <ip>, MAP * ~NOTFOUND`: only the policy-pinned host resolves | `test_offsite_redirect_is_egress_denied`: a 302 to another host fails with `BROWSER_EGRESS_DENIED`; the fixture host log shows one GET |
| Network deny (second layer) | `context.route("**/*")` guard aborts any request that is not a GET to the pinned host and port (http/https), including IP literals; popups are closed on open; `route_web_socket` closes every socket | `test_page_scripts_cannot_reach_private_hosts_or_post`: fetches to 169.254.169.254 and 127.0.0.1, a POST and a beacon are all aborted; `blocked >= 3`; the host log holds only the page GET |
| Mutation deny | GET-only guard on the context; the child has no click/fill/type/press/set_input_files call | same test plus `test_popup_cannot_post_to_the_pinned_host`, `test_websocket_to_the_pinned_host_is_closed`, `test_other_port_on_the_pinned_host_is_blocked`; `grep -n "click\|fill\|type(\|press\|set_input_files" runner.py` is empty |
| Prompt injection | page text is returned as data; the only consumers are the mock extractor and the verifier | `test_injected_instructions_come_back_as_text_only`; nothing in the worker turns page text into a request |
| No credentials | child env is `child_env(os.environ)`: PATH, SYSTEMROOT, TEMP, TMP, HOME, USERPROFILE, LANG, PLAYWRIGHT_BROWSERS_PATH only; fresh context, no storage state, `accept_downloads=False`, `service_workers="block"` | `test_child_env_keeps_only_runtime_basics`; `test_pins_the_policy_checked_address_and_scrubs_the_env` |
| Stop on login / CAPTCHA / payment | visible DOM signals counted in the child; `classify_signals` → `BrowserStop` when the rendered text is thin; orchestrator sets `stop_code` → BLOCKED with a message | `test_stop_signals_are_counted`, `test_stop_signal_raises_browser_stop`, `test_login_wall_blocks_the_task_with_its_code` |
| Stop / cleanup | per-visit budget `min(deadline, browser_time_s)`; parent kills the child at budget + 5 s; cancel mid-visit cancels the child | `test_slow_child_is_a_timeout`, `test_cancel_mid_visit_stops_the_child`; `browser.close()` in the child's `finally` |
| Kill switch (M17) | `browser_action` denied by `PolicyController` when the flag is off; no child spawned; fetch-only flow untouched | `test_browser_denied_when_flag_false`, `test_flag_off_denies_the_browser_action_without_spawning` (renamed in the minors batch), `test_no_adapter_means_fetch_only` |
| No page text in logs | child writes only its result JSON to stdout; `tool_actions.result` for the browser action holds url, sha256, status, no text | code review of `runner.py`, `_page_result` |

## 3. Orchestrator changes

- Fetch stays first. When the fetched text is under `browser_min_text_chars` (200) and `Deps.browser` is set, `_browse` proposes `tool_actions` row `(seq + 1000, browser_action)`, checks policy with `tool="browser_action"` (reserve 2 cents), records one tool action, and calls `visit`.
- Browser text replaces the document for extraction and verification; evidence rows point at the browser action; the fetch action keeps the verification result for replay.
- `BrowserStop` → `run.stop_code` (BLOCKED when nothing was read, PARTIAL with `stop_code` otherwise). `BrowserDenied`/`PolicyDenied` → denial event "Could not render a page" and the fetch text is used.
- `_propose` gained `tool` and `ON CONFLICT (task_id, seq) DO UPDATE` so a replay after a crash reuses its row.

## 4. Rulings I made (ledger order)

- D-7 child process + host-resolver-rules + route guard instead of a separate worker service — proven in a local smoke run on chromium-1255 — cost if wrong: process boundary weaker than a container; Plan 5 staging can add one.
- D-10 feature flag stays RELAY_BROWSER_ENABLED env, no feature_flags table — Plan 5 admin controls own that — cost if wrong: a restart to kill the browser path.
- offsite redirect is denied by the resolver rule, not the route guard (Chromium follows redirects before routing) — runner maps ERR_NAME_NOT_RESOLVED to BROWSER_EGRESS_DENIED — cost if wrong: a redirect failure on a flaky DNS would read as egress denial (same user outcome: fetch text kept).
- evidence rows point at the browser tool action when the browser text was used; the fetch action still records the verification for replay — cost if wrong: a replay after a crash mid-browser re-renders the page once.
- stop signals gated on thin rendered text — a reCAPTCHA v3 badge or header login form sits on many public pages; the spec's stop is for walls, and a wall has nothing else to show — cost if wrong: a content-rich page that also demands sign-in for its real content is read as public and yields a PARTIAL receipt from the visible text, never a false VERIFIED
- a login wall on candidate 2 of 3 stops the task rather than skipping the page (reviewer declined) — spec says stop on login; the receipt is PARTIAL with stop_code when candidate 1 was read — cost if wrong: a public candidate 3 is never read
- wait_until="load" kept (reviewer declined) — the deadline bounds a hanging subresource — cost if wrong: slow pages spend the whole browser budget
- CI playwright install --with-deps downloads Chromium unpinned (reviewer declined) — Plan 5 SBOM/pinning owns supply chain — cost if wrong: a CI-only browser build drift, never a production artifact

## 5. Independent review and fix pass

Independent read-only review of the whole branch (fable subagent) with two live probes against the real child: 1 Critical, 4 Important, 11 Minor, 5 declined. Re-graded by effect; all five fixed test-first in one pass:

- Critical popup escapes per-page guard (page.route → context.route + popups closed on open) — test_popup_cannot_post_to_the_pinned_host RED→GREEN
- Important WebSocket bypasses guard (context.route_web_socket closes every socket) — test_websocket_to_the_pinned_host_is_closed RED→GREEN
- Important hidden password field blocks public pages (visible-only field selectors; a stop signal is a wall only when rendered text is under browser_min_text_chars) — test_hidden_password_field_is_not_a_signal, test_signal_on_a_content_rich_page_is_a_widget_not_a_wall RED→GREEN
- Important no size cap on rendered text (MAX_TEXT 5_000_000 mirrors fetch max_bytes, MAX_LINKS 5_000) — test_rendered_text_is_capped RED→GREEN
- Important guard ignores port and scheme (request carries the policy port; guard allows http/https on the pinned port, 80/443 interchangeable) — test_other_port_on_the_pinned_host_is_blocked RED→GREEN; suite unit 221/221, browser 10/10 (three consecutive local runs; one earlier red run under parallel load not reproduced)

The reviewer's probes confirmed the resolver pin is airtight for cross-host egress (IP literals, popups and sockets to other hosts all fail with ERR_NAME_NOT_RESOLVED even with the guard removed) and that the worker and iframe POST paths were already intercepted.

## 6. Deferred minors

> Resolved in the minors batch (`minors/plans-3-5`, see [../minors/REPORT.md](../minors/REPORT.md)): every item below is fixed there except those it rules out.

- replay after a crash between a browser stop and _finish loses the stop code (fetch row COMPLETED with empty verified) → receipt says Not published instead of BLOCKED
- cancel mid-browser still runs extraction on the fetch text and marks the fetch action COMPLETED; event text "Could not render a page" misleading for a user cancel
- _browse policy denials (POLICY_DEADLINE/BUDGET/STEP_LIMIT) append to denied only, never set stop_code; same outcome one candidate later
- budget 0 → deadline_ms 0 → Playwright "no timeout"; only the 5 s grace kill ends it
- child stdout JSON parsing unguarded (ValueError/KeyError fails the job instead of BROWSER_FAILED)
- runner docstring says the child imports only playwright + stdlib; python -m runs the package __init__, which imports relay_api.settings (not instantiated; env scrubbed)
- proc.kill() kills the Python child only; driver and Chromium exit on stdin EOF; POSIX process-group kill would be deterministic
- pytestmark in conftest marks nothing; -m "not browser" cannot deselect the suite
- test_flag_off_never_proposes_a_browser_action asserts a DENIED row is proposed; name misleading (real flag-off path covered by test_no_adapter_means_fetch_only)
- browser_action reserves 2 cents but est_cost_cents never accrues
- same-host login forms inside iframes not detected (main frame only)

## 7. Unresolved risks

- The isolation boundary is a child process plus Chromium resolver rules, not a container or separate host. A Chromium sandbox escape would land in a process that holds no secrets but shares the worker's filesystem and network. Plan 5 staging should run the worker in its own container.
- Browser tests prove the hostile pages in `tests/browser/conftest.py`; a real site can be hostile in ways the fixtures are not (see Review Focus 2 in the plan).
- Stop detection is DOM-heuristic: a login wall without a password field (magic link, SSO button) renders as a thin page and yields a PARTIAL or BLOCKED receipt, never a false VERIFIED.
- Local Chromium is 1255 while Playwright 1.66 expects 1260; the tests pass on both, CI uses the matching build.

## 8. Plan 5 recommendation

Benchmark harness (30/25/25/20 plus ≥20 adversarial) measured fetch-only first, then with the browser flag on against the same fixtures; admin kill switches and a `feature_flags` table for M17; OTel with allowlisted attributes; the staging definition with the worker in its own container; backup/restore drill; runbook.

# SDD ledger — plan: docs/superpowers/plans/2026-12-24-relay-p0-plan-4-browser-adapter.md
Pre-flight: Task 3 produces the child JSON contract Task 4 consumes; Task 4 produces BrowserAdapter.visit that Task 5 consumes. Both written in the Interfaces blocks; no conflict.
Ruling: D-7 child process + host-resolver-rules + route guard instead of a separate worker service — proven in a local smoke run on chromium-1255 — cost if wrong: process boundary weaker than a container; Plan 5 staging can add one.
Ruling: D-10 feature flag stays RELAY_BROWSER_ENABLED env, no feature_flags table — Plan 5 admin controls own that — cost if wrong: a restart to kill the browser path.
Task 1: complete (commits 102a179..011864c, tests: uv run pytest tests/unit/test_policy_budget.py -q → exit 0 — 8 passed in 0.05s (log: task-1-tests.log))
Task 2: complete (commits 011864c..b0d6c7f, tests: uv run pytest tests/unit/test_browser_helpers.py -q → exit 0 — 3 passed in 0.02s (log: task-2-tests.log))
Task 3: complete (commits b0d6c7f..cb102bc, tests: uv run pytest tests/browser tests/unit -q → exit 0 — 217 passed, 1 warning in 11.32s (log: task-3-tests.log))
Task 3: Ruling: offsite redirect is denied by the resolver rule, not the route guard (Chromium follows redirects before routing) — runner maps ERR_NAME_NOT_RESOLVED to BROWSER_EGRESS_DENIED — cost if wrong: a redirect failure on a flaky DNS would read as egress denial (same user outcome: fetch text kept).
Task 4: complete (commits cb102bc..a3ecef4, tests: uv run pytest tests/unit -q → exit 0 — 219 passed, 1 warning in 2.56s (log: task-4-tests.log))
Task 5: complete (commits a3ecef4..b3715b6, tests: uv run pytest tests/unit -q → exit 0 — 220 passed, 1 warning in 2.65s (log: task-5-tests.log))
Task 5: integration tests (tests/integration/test_browser_fallback.py, 4 tests) run in CI only: no Postgres on the workstation.
Task 5: Ruling: evidence rows point at the browser tool action when the browser text was used; the fetch action still records the verification for replay — cost if wrong: a replay after a crash mid-browser re-renders the page once.
Final review: independent reviewer (fable subagent, read-only) on review-e83fdbc..9189e99.diff: 1 Critical, 4 Important, 11 Minor, 5 declined. Re-graded by effect: all five stand; minors stand as minors.
Final: fixed Critical popup escapes per-page guard (page.route → context.route + popups closed on open) — test_popup_cannot_post_to_the_pinned_host RED→GREEN
Final: fixed Important WebSocket bypasses guard (context.route_web_socket closes every socket) — test_websocket_to_the_pinned_host_is_closed RED→GREEN
Final: fixed Important hidden password field blocks public pages (visible-only field selectors; a stop signal is a wall only when rendered text is under browser_min_text_chars) — test_hidden_password_field_is_not_a_signal, test_signal_on_a_content_rich_page_is_a_widget_not_a_wall RED→GREEN
Final: fixed Important no size cap on rendered text (MAX_TEXT 5_000_000 mirrors fetch max_bytes, MAX_LINKS 5_000) — test_rendered_text_is_capped RED→GREEN
Final: fixed Important guard ignores port and scheme (request carries the policy port; guard allows http/https on the pinned port, 80/443 interchangeable) — test_other_port_on_the_pinned_host_is_blocked RED→GREEN; suite unit 221/221, browser 10/10 (three consecutive local runs; one earlier red run under parallel load not reproduced)
Final: Ruling: stop signals gated on thin rendered text — a reCAPTCHA v3 badge or header login form sits on many public pages; the spec's stop is for walls, and a wall has nothing else to show — cost if wrong: a content-rich page that also demands sign-in for its real content is read as public and yields a PARTIAL receipt from the visible text, never a false VERIFIED
Final: Ruling: a login wall on candidate 2 of 3 stops the task rather than skipping the page (reviewer declined) — spec says stop on login; the receipt is PARTIAL with stop_code when candidate 1 was read — cost if wrong: a public candidate 3 is never read
Final: Ruling: wait_until="load" kept (reviewer declined) — the deadline bounds a hanging subresource — cost if wrong: slow pages spend the whole browser budget
Final: Ruling: CI playwright install --with-deps downloads Chromium unpinned (reviewer declined) — Plan 5 SBOM/pinning owns supply chain — cost if wrong: a CI-only browser build drift, never a production artifact
Final: minor (deferred): replay after a crash between a browser stop and _finish loses the stop code (fetch row COMPLETED with empty verified) → receipt says Not published instead of BLOCKED
Final: minor (deferred): cancel mid-browser still runs extraction on the fetch text and marks the fetch action COMPLETED; event text "Could not render a page" misleading for a user cancel
Final: minor (deferred): _browse policy denials (POLICY_DEADLINE/BUDGET/STEP_LIMIT) append to denied only, never set stop_code; same outcome one candidate later
Final: minor (deferred): budget 0 → deadline_ms 0 → Playwright "no timeout"; only the 5 s grace kill ends it
Final: minor (deferred): child stdout JSON parsing unguarded (ValueError/KeyError fails the job instead of BROWSER_FAILED)
Final: minor (deferred): runner docstring says the child imports only playwright + stdlib; python -m runs the package __init__, which imports relay_api.settings (not instantiated; env scrubbed)
Final: minor (deferred): proc.kill() kills the Python child only; driver and Chromium exit on stdin EOF; POSIX process-group kill would be deterministic
Final: minor (deferred): pytestmark in conftest marks nothing; -m "not browser" cannot deselect the suite
Final: minor (deferred): test_flag_off_never_proposes_a_browser_action asserts a DENIED row is proposed; name misleading (real flag-off path covered by test_no_adapter_means_fetch_only)
Final: minor (deferred): browser_action reserves 2 cents but est_cost_cents never accrues
Final: minor (deferred): same-host login forms inside iframes not detected (main frame only)

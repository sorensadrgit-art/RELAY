# SDD ledger — plan: docs/superpowers/plans/2026-12-23-relay-p0-plan-3-ui-and-orb.md
Branch plan-3/ui-and-orb from origin/main a61407e (Plan 2 merged). Spec reachable: docs/RELAY_Final_Design_Specification.md.
Pre-flight (shared interfaces):
- T2 produces PANEL/BUTTON/INPUT/Alert/STATE_LABELS-consumers; T3/T4/T5/T6/T7 consume: names fixed in plan, no conflict.
- T3 produces STATE_LABELS + LIVE in lib/receipt.ts; T7 orb labels reuse STATE_LABELS and add IDLE/LISTENING: consistent.
- T4 changes TaskRead (saved) consumed by T3 list rendering (ignores it) and T4 TaskActions: T3 must not assume the field; fine.
- T2 Composer.onSubmit signature changes in T6 (artifactIds); T8 adds voice prop: both touch Composer; sequential, no overlap in lines.
- T7 task page status line and T4 TaskActions both edit task/[id]/page.tsx: sequential.
- T1 globals.css and T7 orb CSS both edit globals.css: sequential.
Ruling: extract class constants (lib/ui.ts) and an Alert component — pasted 3× already, Plan 3 adds ≥6 pastes — minimal shared layer, no component library. Cost if wrong: four tiny files to inline back.
Ruling: no @axe-core/playwright (new dev dep); "axe clean on every route" is met by jest-axe on every page component test. Cost if wrong: route-level axe would also catch layout-level issues (nav + page together) — Nav has its own axe test.
Ruling: hosted identity provider not provisioned (needs owner's project and terms); JWKS verification path is tested locally with a patched fetch. Cost if wrong: a real issuer's token shape (kid, alg) could still differ.
Task 1: Ruling: light accent #0e7c74 failed on elevated (4.33) — darkened to #0b6b64 (5.45 on elevated) — cost if wrong: none, script-verified.
Task 1: complete (commits d4c8257..c82e15b, tests: uv run pytest tests/unit/test_contrast.py -q → exit 0 — 4 passed in 0.03s (log: task-1-tests.log))
Task 2: Ruling: AuthGate reads the token via useSyncExternalStore (server snapshot false) instead of setState in an effect — lint rule react-hooks/set-state-in-effect — cost if wrong: none, same behaviour.
Task 2: complete (commits c82e15b..9538d3c, tests: npx vitest run → exit 0 —    Duration  2.62s (environment 62%, setup 22%, tests 13%, import 2%, transform 1%) (log: task-2-tests.log))
Task 3: Ruling: vitest include widened to app/**/*.test.tsx (page tests were silently excluded) — cost if wrong: none.
Task 3: complete (commits 9538d3c..fb7b4ef, tests: npx vitest run → exit 0 —    Duration  2.59s (environment 62%, setup 21%, tests 13%, import 3%, transform 1%) (log: task-3-tests.log))
Task 4: RED run 51463704864 integration: 1 failed (test_task_read_reports_saved_flag, KeyError: 'saved'), 117 passed.
Task 4: complete (commits fb7b4ef..b2f5972, tests: npx vitest run → exit 0 —    Duration  10.99s (environment 73%, setup 19%, tests 4%, import 4%, transform 1%) (log: task-4-tests.log))
Task 5: Ruling: JWKS test passed first run (verifier already honours kid; unknown kid and kid-less tokens 401) — recorded as a pinning test, no code change — cost if wrong: none.
Task 5: Ruling: Alert appends a Sign in link whenever its text is the shared EXPIRED_MESSAGE, so every route gets Review Focus 1 behaviour from one place — cost if wrong: a route that sets a different 401 message gets no link.
Task 5: complete (commits b2f5972..a92eeb8, tests: npx vitest run → exit 0 —    Duration  2.94s (environment 60%, setup 19%, tests 15%, import 5%, transform 1%) (log: task-5-tests.log))
Task 5: fix: CI run 51464360489 e2e failed (3 tests, sign-in redirect for signed-in users during hydration) — AuthGate reads getToken() in the effect; hydration test RED→GREEN, suite 46/46.
Task 6: Ruling: openapi-fetch client now resolves globalThis.fetch per call (it captured fetch at module load, so test stubs and any future interceptor missed it) — cost if wrong: none at runtime.
Task 6: Ruling: uploadContext uses raw fetch (openapi-fetch has no typed binary body); envelope errors go through the shared message() — cost if wrong: one untyped call.
Task 6: complete (commits a92eeb8..51b8d4a, tests: npx vitest run → exit 0 —    Duration  3.06s (environment 60%, setup 19%, tests 15%, import 5%, transform 1%) (log: task-6-tests.log))
Task 4/5: GREEN CI run 51465398189 (4576446): all jobs success incl. integration (saved flag) and e2e after the AuthGate fix.
Task 7: Ruling: task.step maps to RUNNING and task.input_received to QUEUED for the orb state (neither is a state event); EventList now reads labels from STATE_LABELS so one map drives log, status line and orb — cost if wrong: a mislabeled transient state for one poll interval.
Task 7: Ruling: task page test wraps render in act() because the page suspends on use(params) — test-only.
Task 7: complete (commits 51b8d4a..3a8f5ba, tests: npx vitest run → exit 0 —    Duration  3.26s (environment 59%, setup 20%, tests 15%, import 5%, transform 1%) (log: task-7-tests.log))
Task 8: Ruling: every recognition error (not only not-allowed) shows the microphone fallback alert — the user action is the same in all cases — cost if wrong: a network error reads as a mic problem.
Task 8: complete (commits 3a8f5ba..7df6503, tests: npx vitest run → exit 0 —    Duration  6.02s (environment 59%, setup 23%, tests 12%, import 6%) (log: task-8-tests.log))
Task 9: Ruling: worker ReceiptClaim gains `reason` (None when confirmed) — the plan assumed it already carried one; the receipt is event payload, not an OpenAPI schema, so no contract regen — cost if wrong: none (additive field).
Task 9: Ruling: AnswerForm locks after a successful submit (button reads "Sent", input read-only) instead of relying on unmount — cost if wrong: none; the form unmounts when the task leaves NEEDS_INPUT.
Task 9: Ruling: the early cap check is a second owner transaction before the body read; `store` keeps its own check under the profile lock — cost if wrong: one extra short transaction per upload.
Task 9: RED CI run 51467571906 (9f943b8): integration 2 failed, 118 passed (cap-before-body: "body was read before the cap check"; migration 0003 index missing). GREEN fix in 5226178.
Task 9: Final: minor (deferred): progressive-JPEG APPn segments after SOS are copied verbatim (bytes never served).
Task 10: Finding: task page overflowed at 320 px (receipt table min-content 347 > 320) — fixed with table-fixed + break-words; e2e overflow assertion RED→GREEN.
Task 10: Finding: Activity and Saved appended every page twice under the dev double-effect — dedupe by id, StrictMode tests RED→GREEN, suite 64/64.
Task 10: Ruling: screens spec runs locally with PW_CHROMIUM pointing at the installed chromium-1255 (Playwright 1.66 wants headless-shell 1260; no install) — test-only.
Task 9: complete (commits 7df6503..86fe326, tests: uv run pytest tests/unit -q → exit 0 — 204 passed, 1 warning in 3.41s (log: task-9-tests.log))
Task 10: complete (commits 5226178..86fe326, tests: npx playwright test e2e/screens.spec.ts → exit 0 —   5 passed (14.1s) (log: task-10-tests.log))
Final: fixed Settings period start rendered in local time (12/01 UTC showed as 11/30 in US zones) — settings test under TZ=America/New_York RED→GREEN, suite 64/64.
Final review (fresh reviewer, fable): 0 Critical, 4 Important, 9 Minor.
Final: fixed server preferences never applied on load and not cleared on sign out — Settings "applies and caches the server preferences on load, and drops them on sign out" + AuthGate "applies the account preferences once a token is present" RED→GREEN, suite 67/67.
Final: fixed task page lost its textual status for CANCELLED/FAILED/OUTCOME_UNKNOWN (condition on !receipt) — "keeps a textual status when the task ends without a receipt" RED→GREEN.
Final: fixed switch 24 px and Remove 36 px targets; e2e measures button/input/select/textarea/nav a at zoom 1 on every route and at 200 % on Settings — screens spec RED (Settings switch 24px) →GREEN 5/5. Remove button has no e2e pin (no chip in the mocked screens).
Final: fixed password pattern \b dropped wifi_password=/db_password: coverage — test_sensitive "wifi_password=hunter22" RED→GREEN, unit 205.
Final: Ruling: in-text links (receipt source links, list objectives) are exempt from the 44 px measurement as WCAG 2.5.8's inline exception; buttons, inputs and nav links are measured — cost if wrong: a small link in a table cell is hard to tap on a phone.
Final: minor (deferred): light token set unreachable (no prefers-color-scheme fallback, no appearance preference).
Final: minor (deferred): Nav renders on /signin; each link bounces back.
Final: minor (deferred): Save/Saved and Start talking/Stop change label and aria-pressed together.
Final: minor (deferred): event log and status line both announce state changes.
Final: minor (deferred): ContextUpload onChange uses the artifacts prop snapshot; removing a chip during an in-flight upload can resurrect it.
Final: minor (deferred): export download clicks a detached anchor and revokes the URL synchronously (may no-op in Firefox).
Final: minor (deferred): phone regex misses unformatted 11-digit excerpts with a leading 1.
Final: minor (deferred): contrast.py does not check button text (background on accent/danger); hand-computed ≥ 6.0 today.
Final: minor (deferred): two quick preference toggles can flicker until the second patch returns.
Final: Ruling: reviewer declined-to-judge items stand — next_action javascript: handling (Plan 2 code), no CSP for the pre-paint script (no CSP in project), zoom emulation fidelity (test-only), hosted IdP absence, Running filter over loaded pages, 24 h artifact cap, LISTENING as CSS pulse, disclosure wording, client-side 413 text — each out of this plan's scope; cost if wrong: one more small task in Plan 4.
Post-merge-gate: owner opened and squash-merged PR #7 from this branch at 4576446 (Task 5); "Update branch" on PR #8 merged that squash back and duplicated 16 lines → repaired in ec8a0ed (tree = 643590b). No force push.
Post-merge-gate: Codex bot threads (ruleset requires resolution): 2 outdated by ec8a0ed; 7 fixed test-first (upload busy gate, functional artifact updates, Delete for receipt-less ended tasks, per-key preference settle, cancel state from CancellationRead, phone country prefix + digit boundaries, bracket-aware URL trim). Unit 207, web 71.

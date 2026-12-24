# Plan 3 verification report — UI and orb

Branch `plan-3/ui-and-orb` (cut from `main` at a61407e after PR #6), head `e8f9ce6` (code; this docs commit follows), 2026-12-23.
Green CI run after Task 10: https://github.com/sorensadrgit-art/RELAY/actions/runs/51468940655
Green CI run after the review fix pass: https://github.com/sorensadrgit-art/RELAY/actions/runs/51471048136

## 1. Test suite (CI, Ubuntu, Python 3.13, Node 26, Postgres 17)

| job | what | result |
|---|---|---|
| lint | ruff check + format --check | pass |
| typecheck | mypy strict, 47 files | pass |
| audit | pip-audit --strict on the exported lock | pass |
| unit | pytest tests/unit: 204 passed (Plan 2: 184) | pass |
| integration | pytest tests/integration against Postgres 17: 120 passed, skips forbidden (Plan 2: 112) | pass |
| web | npm audit (prod), generated-type drift check, eslint, tsc, Vitest 17 files / 64 tests (Plan 2: 15), next build | pass |
| e2e | real API + worker + Postgres: FIND slice, keyboard-only FIND, screens at five widths with overflow and zoom checks: 7 passed | pass |
| tests-ok | required check | pass |

Local (Windows, Python 3.14, no Postgres): `uv run pytest tests/unit -q` → 204 passed; `npx vitest run` → 64 passed; `npm run typecheck`, `npm run lint`, `npm run build` pass; `npx playwright test e2e/screens.spec.ts` → 5 passed with `PW_CHROMIUM` pointed at the installed Chromium (Playwright 1.66 asks for a newer headless shell; nothing was installed).

TDD evidence: every task was committed tests-first and the failing run was observed before the implementation (ledger). Integration RED runs in CI: 51463704864 (saved flag, 1 failed / 117 passed), 51467571906 (cap-before-body and migration 0003, 2 failed / 118 passed). Unit and Vitest RED runs were observed locally for every other task (ledger lines per task). One e2e regression surfaced in CI after Task 4 (run 51464360489: signed-in users redirected to sign-in during hydration); it was reproduced with a `hydrateRoot` test, fixed in 4576446, green in 51465398189.

## 2. Surfaces (spec §5), all behind the auth gate except `/signin`

| route | what it does |
|---|---|
| `/signin` | development-token sign-in; accepts only a JWT-shaped token; stores it in this browser only |
| `/` | idle orb (listening while push-to-talk is active), composer: objective, optional page address, up to five screenshots, voice behind `NEXT_PUBLIC_RELAY_VOICE=1` |
| `/task/{id}` | orb keyed by the task state, textual status line until the receipt takes `role="status"`, event log, answer form while NEEDS_INPUT, Stop, receipt, Save/Unsave and Delete |
| `/activity` | own tasks newest first, All/Running/Finished filters, Stop on live tasks, Load more, empty states |
| `/saved` | saved receipts newest first, Remove, Load more, empty state |
| `/settings` | profile (account id, Sign out), accessibility toggles (reduced motion, high contrast, large text; optimistic with rollback), usage against limits, export download, two-step Delete everything (409 shown verbatim, token kept), support link |

Navigation: exactly four items (Home, Activity, Saved, Settings); bottom bar under `md`, left rail from `md`; `aria-current="page"`.
Errors: one `Alert` component; a 401 from any route reads "Sign-in token missing or expired." with a Sign in link.
Visual evidence: `docs/evidence/plan3/<route>-<width>.jpg` for home, task-partial, activity, saved, settings at 320, 390, 768, 1024, 1440 (JPEG q60, mocked API). `e2e/screens.spec.ts` asserts `scrollWidth <= innerWidth` on every one of the 25 and, on `/settings` at 1440 with `data-text="large"` and `zoom: 2`, no overflow and no interactive target under 44 CSS px.

## 3. Token sets (`scripts/contrast.py` over `apps/web/app/globals.css`; text token on background / surface / elevated)

| set | foreground | muted | accent | info | warning | success | danger | floor |
|---|---|---|---|---|---|---|---|---|
| dark (spec values) | 17.82 / 15.64 / 13.77 | 9.46 / 8.31 / 7.31 | 12.06 / 10.59 / 9.32 | 9.10 / 7.99 / 7.04 | 11.00 / 9.66 / 8.50 | 10.65 / 9.35 / 8.23 | 8.23 / 7.23 / 6.36 | 4.5 |
| light | 17.39 / 18.50 / 15.84 | 6.55 / 6.97 / 5.97 | 5.98 / 6.36 / 5.45 | 5.90 / 6.28 / 5.38 | 5.57 / 5.93 / 5.07 | 4.99 / 5.31 / 4.55 | 6.14 / 6.54 / 5.60 | 4.5 |
| contrast | 21.00 / 21.00 / 19.80 | 16.83 / 16.83 / 15.86 | 14.54 / 14.54 / 13.71 | 11.69 / 11.69 / 11.02 | 14.56 / 14.56 / 13.73 | 14.54 / 14.54 / 13.70 | 10.41 / 10.41 / 9.82 | 7.0 |

Lowest pair: light success on elevated, 4.55. The light accent was darkened from the first pick (#0e7c74, 4.33 on elevated) to #0b6b64. Preferences map to `<html data-motion="reduce" | data-theme="contrast" | data-text="large">`; a pre-paint inline script applies the cached preferences before first paint; OS `prefers-reduced-motion` always wins.

## 4. Orb (spec §6) and voice (spec §3, decision D-4)

The orb is three CSS layers under `role="img"` with an `aria-label` per state (`ORB_LABELS`); motion is keyframes keyed by `data-state` that the reduced-motion rules remove, leaving the static shape and colour. It is never the only status: the task page keeps a `<p role="status">` beside it until the receipt's own status replaces it, and the event log carries the same labels (`STATE_LABELS`, one map for log, status line and orb).
Push-to-talk renders nothing unless the flag is on and the browser exposes `SpeechRecognition`/`webkitSpeechRecognition`; it discloses that the browser's speech service does the transcription, needs an explicit Start and Stop, shows "Listening…", appends final transcripts to the editable objective and never submits; any recognition error shows "Microphone unavailable; type your request instead." Nothing is recorded in the background.

## 5. Backend changes

| change | tests |
|---|---|
| `TaskRead.saved` (EXISTS over `saved_receipts`), contract and `api.d.ts` regenerated in the same commit | integration `test_task_read_reports_saved_flag` |
| cap check (`contexts.check_limit`) before the request body is read; `store` keeps its own check under the profile lock | integration `test_sixth_upload_is_refused_before_the_body_is_read` (body generator raises if iterated) |
| migration 0003: `context_artifacts_task_id_idx` | integration `test_context_artifacts_have_a_task_id_index` |
| verifier: phone provenance needs a phone-shaped token in the excerpt; url tokens lose trailing `.,;:)]"'`; `ReceiptClaim.reason` carried on uncertain claims | unit (3 new) |
| sensitive: `\bpassword\s*[:=]\s*\S{6,}` | unit (3 new clean cases, flagged cases unchanged) |

## 6. Rulings I made (ledger order; cost if wrong in `ledger.md`)

1. Class constants (`lib/ui.ts`) and one `Alert` component instead of a component library.
2. No `@axe-core/playwright`: jest-axe on every page component test instead.
3. Hosted identity provider not provisioned; JWKS path tested with a patched fetch (pinning test: the verifier already honoured `kid`).
4. Light accent darkened to #0b6b64 after the contrast script rejected #0e7c74.
5. AuthGate reads the token through `useSyncExternalStore`; after the CI regression, the redirect decision reads storage inside the effect rather than the hydration snapshot.
6. Vitest include widened to `app/**/*.test.tsx` (page tests were silently excluded).
7. `Alert` appends a Sign in link whenever its text is the shared 401 message.
8. openapi-fetch resolves `globalThis.fetch` per call; `uploadContext` is a raw fetch because the client has no typed binary body.
9. `task.step` maps to RUNNING and `task.input_received` to QUEUED for the orb; `EventList` reads `STATE_LABELS`.
10. Every speech-recognition error shows the microphone fallback.
11. Worker `ReceiptClaim` gains `reason` (the plan assumed it existed); event payload only, no contract change.
12. AnswerForm locks after a successful submit ("Sent", read-only) and ignores Enter during IME composition.
13. The early upload cap check is a second short owner transaction.
14. Screens spec runs locally through `PW_CHROMIUM`; nothing installed.

## 7. Findings fixed during execution (not from the review)

- Task page overflowed at 320 px: receipt table min-content 347 px; `table-fixed` + `break-words`; the e2e overflow assertion went RED → GREEN.
- Activity and Saved appended every page twice under React's dev double-effect; dedupe by id, pinned with StrictMode tests.
- Signed-in users were redirected to sign-in during hydration (CI e2e); hydration test, fix in AuthGate.

## 8. Independent review and fix pass

Fresh reviewer (independent context, most capable model) over the whole branch diff a61407e..86fe326 with the plan, spec, Review Focus and ledger rulings. It ran the unit, web, lint and type suites itself (all green) and could not run integration or e2e (no Postgres, no headless shell). Verdict: 0 Critical, 4 Important, 9 Minor, "ready to merge with fixes". I re-graded every finding by effect on a person using the software and kept the reviewer's grades.

Fixed in one pass, each test-first (commit e8f9ce6):

| finding | fix | test |
|---|---|---|
| Server preferences were applied only by the Settings page's own patch, never on load; sign-out and deletion kept the previous person's cached attributes in a shared browser | Settings applies and caches on load; AuthGate fetches and applies once per session when a token is present; `clearToken` drops the cache and resets the attributes | `settings/page.test` "applies and caches … drops them on sign out"; `AuthGate.test` "applies the account preferences once a token is present" |
| Task page hid its textual status for CANCELLED / FAILED / OUTCOME_UNKNOWN (no receipt → no `role="status"`, orb was the only status) | status line conditioned on "no receipt" instead of "not terminal" | `task/[id]/page.test` "keeps a textual status when the task ends without a receipt" (exactly one `role="status"`, "Cancelled") |
| Switch input 24 px and Remove button 36 px; the e2e 44 px check ran only after 200 % zoom | switch gets a 44 px hit box around the 24 px track (`box-content py-2.5 bg-clip-content`); Remove uses the shared 44 px button; e2e measures `button, input, select, textarea, nav a` at zoom 1 on every route and at 200 % on Settings | `e2e/screens.spec.ts` RED (switch 24 px at every width) → GREEN 5/5 |
| Password pattern gained `\b`, which stopped flagging `wifi_password=…` and `db_password: …` | `\b` removed; `\S{6,}` alone clears the two intended non-secrets | `test_sensitive` "wifi_password=hunter22" must flag, RED → GREEN; unit 205 |

Rulings on the review: in-text links (receipt source links, list objectives) are exempt from the 44 px measurement as WCAG 2.5.8's inline exception; the reviewer's declined-to-judge list stands as out of scope (`next_action` `javascript:` handling is Plan 2 code; no CSP exists for the pre-paint script; zoom emulation fidelity is test-only; hosted identity provider absence; Running filter over loaded pages; 24 h artifact cap; LISTENING as a CSS pulse; disclosure wording; client-side 413 text).

### 8a. Codex review threads on the pull request (merge gate)

The repository ruleset requires every review thread resolved. The Codex review bot left nine P2 threads on PR #8. Two described the owner's branch-update merge commit (double append, double date), which the repair commit ec8a0ed had already removed. Seven were real and fixed test-first in one commit:

| finding | fix | test |
|---|---|---|
| Submit allowed while a screenshot upload is pending (task starts without it) | ContextUpload reports busy; Composer disables submit and Enter until the upload settles | Composer "keeps submit disabled until the upload resolves" |
| Removing a chip during an in-flight upload resurrected it (next task create 422) | ContextUpload updates through functional setters instead of the prop snapshot | ContextUpload "keeps a removal made while another upload is in flight" |
| Delete task hidden for cancelled/failed tasks (no receipt) | TaskActions renders for every ended task; Save only with a receipt | task page cancelled sequence asserts Delete present, Save absent |
| Older preference patch response could undo a newer toggle, persisted to the cache | each response settles only its own key | Settings "keeps a newer toggle when an older patch response arrives last" |
| Activity labelled every stop "Stopping" even when the API finalised it as CANCELLED at once | `cancelTask` returns the acknowledged `CancellationRead`; Activity shows its state | Activity "shows a queued task as cancelled when the stop is final at once" |
| Phone regex matched the first ten digits of `12155550100`, confirming a truncated number | optional country prefix and digit boundaries | verifier "matches the whole country-prefixed number" |
| URL trailing-punctuation strip broke links ending in `)` | strip a closing bracket only when the link did not open it | verifier "keeps a closing paren that belongs to the link" |

Three of these (upload snapshot, preference race, phone prefix) had been deferred as minors in section 9; the bot's reachability arguments (422 on task create, persisted mismatch, false support of a wrong number) raised them.

## 9. Deferred minors

> Resolved in the minors batch (`minors/plans-3-5`, see [../minors/REPORT.md](../minors/REPORT.md)): every item below is fixed there except those it rules out.

- Progressive-JPEG APPn segments after SOS are copied verbatim by the metadata stripper (bytes are never served).
- Light token set is unreachable: no `prefers-color-scheme: light` fallback and no appearance preference (Task 1 pins the tokens; nothing wires them).
- Nav renders on `/signin`; each link bounces back to sign-in.
- Save/Saved and Start talking/Stop change their label and `aria-pressed` together (screen readers say "Saved, pressed").
- The event log (`role="log"`) and the status line both announce each state change.
- Export download clicks a detached anchor and revokes the blob URL synchronously; may no-op in Firefox.
- `contrast.py` does not check button text (background on accent/danger); hand-computed ≥ 6.0 on every set today.

## 10. Unresolved risks

- Hosted auth is still unexercised against a real issuer (no provisioned project); the JWKS code path is covered with a patched fetch only.
- Integration and e2e tests run only in CI; the workstation has no Postgres.
- Voice is untested against a real browser speech engine (fake `SpeechRecognition` in Vitest; no e2e); the flag stays off by default.
- Screenshot evidence is against a mocked API; the real slice is covered by `find.spec.ts` (FIND only).
- The dev token lives in `localStorage` (Plan 1 ruling, unchanged); hosted sign-in replaces it.

## 11. Plan 4 recommendation

Plan 4 is the gated browser adapter per the plan index: `approved_read_only_browser` behind `RELAY_BROWSER_ENABLED` (default OFF), a separate worker process, egress and mutation denies (no form submit, file chooser, download or non-GET navigation beyond the allowlist), stop on login/CAPTCHA/payment detection, and malicious fixture pages. It needs the owner's explicit authorization for Playwright browser work and an isolation environment (the plan index says browser work never starts before that is authorized); nothing on the workstation today can run it, so its tests would be CI-only like the integration suite.

Before or alongside it, one small batch: the deferred minors above (the light-theme fallback, Nav on `/signin`, the two live regions, the ContextUpload snapshot and the Firefox download are each a few lines), plus hosted auth against a real issuer once a project exists. Keep the fixture-only posture until the Plan 5 benchmark.

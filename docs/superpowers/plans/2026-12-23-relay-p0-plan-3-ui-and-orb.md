# RELAY P0 — Plan 3: UI and orb

> **For Claude Code:** Sole implementation owner. REQUIRED SUB-SKILL: superpowers:executing-plans with superpowers:test-driven-development. Builds on Plans 1 and 2 (both merged to `main`). Owner authorized Plan 3 on 2026-12-23 ("Authorize Plan 3").

**Goal:** Every MVP surface the spec names exists and is reachable from a four-item navigation: sign-in, Home with the orb and composer (text, optional voice behind a flag, URL, screenshot), task session with live status, result with save/delete, Activity, Saved, Settings (profile, accessibility, usage, privacy, support). Dark, light and high-contrast token sets are verified by a script; every page is axe-clean, keyboard-operable, free of horizontal overflow at 320–1440 and at 200 % zoom; the orb reflects the task state and is never the only status.

**Architecture:** Same Next 16 app. One layout holds the nav (bottom bar under `md`, left rail from `md`) and an auth gate; pages are thin client components over `lib/api.ts`. Preferences come from `GET /v1/preferences`, are mirrored in `localStorage` for first paint, and are applied as `data-*` attributes on `<html>` that the CSS theme reads; OS `prefers-*` queries remain the fallback. The orb is a CSS-only component keyed by `data-state`. Voice uses the browser's Web Speech API behind `NEXT_PUBLIC_RELAY_VOICE` with a vendor disclosure (decision D-4). One API change: `TaskRead.saved`. One migration: `0003` index on `context_artifacts(task_id)`. The nine Plan 2 deferred minors land as one task.

**Tech Stack:** unchanged (Next 16.5, React 19, Tailwind 4, Vitest + Testing Library + jest-axe, Playwright 1.66; FastAPI, pytest). **No new runtime or dev dependencies.**

**Spec:** docs/RELAY_Final_Design_Specification.md §3 (voice fallback), §4 M03, M12, M13, M14, M15, §5 (screens, tokens, responsive), §6 (orb); docs/RELAY_Architecture_and_Dependency_Audit_2026-12-23.md A-1, D-4, G-10; docs/evidence/plan2/ledger.md (deferred minors).

## Global Constraints
- Plan 1 and 2 constraints hold (owner from JWT only, error envelope `{code,message,requestId,details}`, `tests-ok` job id, no page text or objectives in logs, no live providers, contracts regenerated in the same commit as any schema change).
- Exactly four primary nav items: Home `/`, Activity `/activity`, Saved `/saved`, Settings `/settings`. Sign-in is `/signin`, outside the nav.
- Colours only through the `--color-*` theme variables. Three token sets live in `apps/web/app/globals.css`: default (dark), `[data-theme="light"]`, `[data-theme="contrast"]`. `scripts/contrast.py` parses that file and fails below 4.5:1 for every text token on every surface token (7:1 for `contrast`). Dark values are the spec's; light and contrast values are pinned in Task 1 and may change only if the script rejects them (ledger the change).
- Preferences `reduced_motion`, `high_contrast`, `large_text` map to `<html data-motion="reduce" | data-theme="contrast" | data-text="large">`. `large_text` sets `html { font-size: 20px }`. OS `prefers-reduced-motion: reduce` always wins for motion.
- Interactive targets ≥ 44 CSS px (`min-h-11`), visible `:focus-visible`, labels never placeholder-only, status conveyed by text and icon as well as colour.
- Orb: pure CSS; `role="img"` with an `aria-label` that names the state; no animation under reduced motion; never the only status element on a page. No audio.
- Voice: off unless `NEXT_PUBLIC_RELAY_VOICE=1` **and** the browser exposes `SpeechRecognition`/`webkitSpeechRecognition`; explicit start and stop, visible "Listening" indicator, transcript lands in the editable objective field, never auto-submits; disclosure text names the browser vendor as the processor. No background recording.
- Screenshots: `docs/evidence/plan3/<route>-<width>.jpg` for home, task-partial, activity, saved, settings at 320, 390, 768, 1024, 1440 (JPEG q60), produced by `e2e/screens.spec.ts` against a mocked API; the same spec asserts `scrollWidth <= innerWidth` at every width and at 200 % zoom.
- Branch `plan-3/ui-and-orb` from `origin/main`; PR against `main`; no merge without the owner.

## Review Focus
1. No token in `localStorage`: every route renders the sign-in page and makes no API call; an expired token (401 from any route) shows "Sign-in token missing or expired." with a link to `/signin`. Test in Task 5.
2. Settings at 320 px with `large_text` on and 200 % zoom: no horizontal overflow, every control still ≥ 44 px. Test in Task 10.
3. Upload of a 12 MB PNG, and of a GIF renamed `.png`: the composer shows the server's message (413 / 415), no chip appears, the text submit still works. Test in Task 6.
4. Orb in RUNNING with `prefers-reduced-motion: reduce` or `reduced_motion` on: static shape, state label present, task page still shows the textual status. Test in Task 7.
5. "Delete everything" while a task is RUNNING: 409 message shown verbatim, nothing cleared, token kept; after the task ends, deletion succeeds and the app signs out. Test in Task 5.

## UI pattern checklist (ui-consistency, finding-patterns)
Reference: `app/task/[id]/page.tsx` (most recent page; nobody named one). Family: the two existing pages plus their components; spec §5 outranks both where they differ. Counts are over `apps/web/app` + `apps/web/components`.

| Position | Convention (count) | Decision |
|---|---|---|
| page wrapper | `<div className="flex flex-col gap-6 py-6">` (2/2) | keep |
| page title | `<h1 className="text-xl font-semibold">` on detail pages (1), `text-3xl … tracking-tight` on Home (1) | list/settings pages use the detail form |
| panel | `rounded-xl bg-surface p-4 sm:p-5` (2/2) | pasted twice already, Plan 3 adds ≥ 6 → extract class constant `PANEL` in `lib/ui.ts` (ruling, no new component) |
| primary button | `min-h-11 rounded-lg bg-accent px-5 font-semibold text-background disabled:…` (3/3) | `BUTTON` constant |
| secondary button | `min-h-11 rounded-lg border border-muted/40 px-4 font-medium` (1/1) | `BUTTON_SECONDARY` constant |
| text input | `min-h-11 rounded-lg bg-elevated px-3 text-base placeholder:text-muted` (3/3) | `INPUT` constant |
| error | `<p role="alert" className="rounded-lg border border-danger/40 px-3 py-2 text-danger">` (3/3) | `Alert` component in `components/ui/Alert.tsx` |
| error capture | `setError(e instanceof Error ? e.message : "…")` (3/3) | keep |
| list | `<ol className="flex flex-col gap-2">` + `li … rounded-lg bg-surface px-3 py-2` (1/1) | Activity and Saved follow it; `<ul>` where order is not meaningful |
| time | `<time dateTime>` + `toLocale*` (2/2) | keep |
| status | `<p role="status">` with `aria-hidden` icon + label (1/1) | orb label and task status follow it; one `role="status"` per page |
| links | `text-info underline` (1/1), `next/link` for internal | keep |
| toggles | none exist | native `<input type="checkbox" role="switch">` with visible label (spec: no custom controls) |
| nav | none exists (single header link) | `<nav aria-label="Main">` + `next/link`, `aria-current="page"` |

Cost: 14 project files read, 16 searches, finding-patterns SKILL.md only.

---

## File structure
```
apps/web/app/
  layout.tsx                       nav + auth gate + preference bootstrap
  signin/page.tsx                  paste dev token (dev issuer only), explains hosted sign-in is not wired
  activity/page.tsx                task list, filter, stop, load more
  saved/page.tsx                   saved receipts
  settings/page.tsx                profile, accessibility, usage, privacy, support
  task/[id]/page.tsx               + orb, status line, save/delete actions
  globals.css                      three token sets, preference attributes, orb keyframes
apps/web/components/
  nav/Nav.tsx                      four links, bottom bar / left rail
  auth/AuthGate.tsx                redirect to /signin when no token
  ui/Alert.tsx                     role=alert paragraph
  orb/Orb.tsx                      CSS orb, state -> label
  composer/ContextUpload.tsx       file input, chips, remove
  composer/PushToTalk.tsx          Web Speech API, flag-gated
  task/TaskActions.tsx             Save/Unsave, Delete task
  settings/Toggle.tsx              labelled switch
apps/web/lib/
  ui.ts                            class constants
  prefs.ts                         load/apply/persist preferences
  auth.ts                          + setToken, clearToken, ownerIdFromToken
  api.ts                           + listTasks, listSaved, save/unsave, deleteTask, preferences, usage, export, deletion, uploadContext, deleteContext
apps/web/e2e/screens.spec.ts       5 routes × 5 widths + overflow + zoom
apps/web/e2e/find.spec.ts          + keyboard-only completion
scripts/contrast.py                WCAG ratios from globals.css
tests/unit/test_contrast.py
services/api/relay_api/domain/tasks.py        TaskRead.saved
services/api/relay_api/migrations/versions/0003_context_task_index.py
docs/evidence/plan3/{REPORT.md,ledger.md,*.jpg}
```

---

### Task 1: Token sets and the contrast script

**Files:** Modify `apps/web/app/globals.css`; Create `scripts/contrast.py`, `tests/unit/test_contrast.py`.

**Interfaces:** Produces `contrast.py` CLI: `uv run python scripts/contrast.py [path]` → prints a table, exit 1 on any failing pair; importable `ratio(fg: str, bg: str) -> float`, `parse_themes(css: str) -> dict[str, dict[str, str]]` (theme name → token → hex), `check(themes) -> list[str]` (failures). Theme names: `dark`, `light`, `contrast`. Text tokens: foreground, muted, accent, info, warning, success, danger. Surface tokens: background, surface, elevated.

- [ ] Step 1: Write `test_contrast.py`: `ratio("#ffffff", "#000000") == pytest.approx(21.0)`; `parse_themes` on a 3-selector sample returns the three dicts; `check` on the repo's `globals.css` returns `[]`; `check` on a sample with muted `#777777` on `#ffffff` returns one failure naming the pair.
- [ ] Step 2: `uv run pytest tests/unit/test_contrast.py -q` → FAIL (module not found).
- [ ] Step 3: Pin the token sets in `globals.css`. Dark: unchanged. Light (`[data-theme="light"]`): background `#f6f8fb`, surface `#ffffff`, elevated `#e8eef5`, foreground `#0b1420`, muted `#4a5b6e`, accent `#0e7c74`, info `#1e5fb3`, warning `#8a5a00`, success `#1c7a52`, danger `#b3261e`; `color-scheme: light`. Contrast (`[data-theme="contrast"]`): background `#000000`, surface `#000000`, elevated `#0a0a0a`, foreground `#ffffff`, muted `#e6e6e6`, accent `#00f0e0`, info `#8ac7ff`, warning `#ffd166`, success `#5bf0b0`, danger `#ff9b9b`. Tailwind 4 reads the `@theme` variables; the selectors override the same `--color-*` names on `:root`-scoped elements, so utilities follow. Add `[data-motion="reduce"]` with the same rules as the media query, `[data-text="large"] { font-size: 20px }` on `html`. Write `contrast.py` (stdlib `re`, WCAG 2.x relative luminance; thresholds 4.5, and 7.0 when the theme is `contrast`).
- [ ] Step 4: `uv run pytest tests/unit/test_contrast.py -q` → PASS; `uv run python scripts/contrast.py` → table, exit 0. If any pinned pair fails, darken/lighten the failing text token only, re-run, and ledger the new value.
- [ ] Step 5: Commit `feat(web): light and high-contrast token sets verified by scripts/contrast.py`.

### Task 2: Shared UI constants, nav, auth gate, preference bootstrap

**Files:** Create `apps/web/lib/ui.ts`, `apps/web/lib/prefs.ts`, `apps/web/components/ui/Alert.tsx`, `apps/web/components/nav/Nav.tsx` (+ test), `apps/web/components/auth/AuthGate.tsx` (+ test), `apps/web/lib/prefs.test.ts`; Modify `apps/web/lib/auth.ts`, `apps/web/lib/api.ts`, `apps/web/app/layout.tsx`, and replace the pasted classes in `Composer.tsx`, `AnswerForm.tsx`, `Receipt.tsx`, `task/[id]/page.tsx` with the constants/Alert (behaviour unchanged, existing tests stay green).

**Interfaces:** Produces `PANEL`, `BUTTON`, `BUTTON_SECONDARY`, `INPUT` (strings); `Alert({children})`; `Nav()` (client; `usePathname`; links Home/Activity/Saved/Settings with `aria-current="page"` on the match; `<nav aria-label="Main">`; classes: fixed bottom bar with `pb-[env(safe-area-inset-bottom)]` below `md`, left rail `md:w-48` from `md`); `AuthGate({children})` (client; renders children when `getToken()` or pathname is `/signin`, else `router.replace("/signin")` and renders nothing); `setToken(t)`, `clearToken()`, `ownerIdFromToken(t): string | null` (base64url JSON `sub`, no verification); `Preferences = {reduced_motion, high_contrast, large_text}`; `applyPreferences(p, root = document.documentElement)` sets/removes `data-motion`, `data-theme`, `data-text`; `readCachedPreferences()` / `cachePreferences(p)` on `localStorage["relay.prefs"]`; `getPreferences()` / `patchPreferences(partial)` in `api.ts`. Layout renders an inline `<script>` that applies the cached preferences before paint (reads `relay.prefs`, sets the three attributes; no other logic).

- [ ] Step 1: Tests. `Nav.test.tsx`: four links in order with hrefs; the current one has `aria-current="page"` (mock `usePathname`); axe clean. `AuthGate.test.tsx`: no token → `router.replace` called with `/signin`, children absent; token → children present; on `/signin` without token → children present. `prefs.test.ts`: `applyPreferences({reduced_motion:true, high_contrast:true, large_text:true})` sets the three attributes; all false removes them; cache round-trips; `ownerIdFromToken` decodes a sample payload and returns null for garbage.
- [ ] Step 2: `npm test -- Nav AuthGate prefs` → FAIL (modules not found).
- [ ] Step 3: Implement. In `layout.tsx` the `<header>` keeps the wordmark; `<Nav/>` sits beside `<main>` in a `md:flex` row; `<main>` gets `pb-24 md:pb-8` so the bottom bar never covers content; body wraps in `<AuthGate>`. Replace pasted classes with the constants.
- [ ] Step 4: `npm test`, `npm run typecheck`, `npm run lint` → PASS (existing Composer/Receipt/AnswerForm tests unchanged and green).
- [ ] Step 5: Commit `feat(web): four-item navigation, auth gate, preference attributes and shared UI constants`.

### Task 3: Activity page

**Files:** Create `apps/web/app/activity/page.tsx`, `apps/web/app/activity/page.test.tsx`; Modify `apps/web/lib/api.ts`.

**Interfaces:** Produces `listTasks(opts: {state?: TaskState; cursor?: string}): Promise<TaskList>`; `LIVE = new Set(["RECEIVED","NEEDS_INPUT","QUEUED","RUNNING","VERIFYING","CANCEL_REQUESTED"])` in `lib/receipt.ts`; `STATE_LABELS: Record<TaskState,string>` in `lib/receipt.ts` (Received, Needs your input, Queued, Working, Checking sources, Verified, Partial, Blocked, Failed, Stopping, Cancelled, Outcome unknown) reused by `EventList` and the orb. Page: `<h1>Activity</h1>`; filter row of three `<button aria-pressed>` All / Running / Finished (Running = client-side `LIVE` filter on an unfiltered list page, since the API filters on one state only; Finished = the complement); `<ul>` of items: objective as `next/link` to `/task/{id}`, state label, `<time>` created; Stop button (`BUTTON_SECONDARY`) for `LIVE` items calling `cancelTask`; "Load more" when `next_cursor`; empty state text "No tasks yet. Start one from Home."; `Alert` on failure.

- [ ] Step 1: `page.test.tsx` with `vi.mock("@/lib/api")`: renders items with links and labels; Running filter hides finished items and marks the pressed button; Stop calls `cancelTask(id)`; empty list shows the empty text; rejected `listTasks` shows `role=alert` with its message; axe clean.
- [ ] Step 2: `npm test -- activity` → FAIL.
- [ ] Step 3: Implement page + `listTasks`.
- [ ] Step 4: `npm test`, typecheck, lint → PASS.
- [ ] Step 5: Commit `feat(web): Activity page with status filter and stop`.

### Task 4: Saved flag on tasks, Saved page, result actions

**Files:** Modify `services/api/relay_api/schemas.py` (`TaskRead.saved: bool = False`), `services/api/relay_api/domain/tasks.py` (`_COLUMNS` gains `EXISTS (SELECT 1 FROM saved_receipts s WHERE s.task_id = tasks.id) AS saved`, both `read_task` and `list_tasks`), `tests/integration/test_saved.py`, `packages/contracts/openapi.json`, `apps/web/lib/api.d.ts`, `apps/web/lib/api.ts`, `apps/web/app/task/[id]/page.tsx`; Create `apps/web/app/saved/page.tsx` (+ test), `apps/web/components/task/TaskActions.tsx` (+ test).

**Interfaces:** Produces `listSaved(cursor?)`, `saveTask(id)`, `unsaveTask(id)`, `deleteTask(id)`; `TaskActions({taskId, saved, onChange})`: "Save" / "Saved ✓ (remove)" toggle button with `aria-pressed`, and "Delete task" which becomes a two-step confirm ("Delete this task and its receipt?" + "Delete" / "Keep") then calls `deleteTask` and `router.replace("/activity")`. Task page shows `TaskActions` under the receipt once terminal. Saved page: `<h1>Saved</h1>`, `<ul>` items (objective link, status label, saved `<time>`), Remove button, empty state "Nothing saved yet. Save a result from its receipt."

- [ ] Step 1 (API, RED): in `test_saved.py` add `test_task_read_reports_saved_flag`: GET task → `saved is False`; PUT saved; GET task and GET list → `saved is True`; owner B's GET list never shows it. Run `uv run pytest tests/integration -q` locally (skips) and push the test commit; CI integration must fail on this test.
- [ ] Step 2: Implement `_COLUMNS` + schema; `uv run python scripts/export_openapi.py && (cd apps/web && npm run gen)`; unit suite green.
- [ ] Step 3 (web, RED): `TaskActions.test.tsx`: toggles call `saveTask`/`unsaveTask` and flip `aria-pressed`; Delete needs the confirm step, `deleteTask` called once, router replaced to `/activity`; Keep cancels; axe. `saved/page.test.tsx`: items, Remove calls `unsaveTask` and drops the row, empty state, alert on failure, axe. `npm test -- TaskActions saved` → FAIL.
- [ ] Step 4: Implement; `npm test`, typecheck, lint → PASS.
- [ ] Step 5: Commit `feat: saved flag on tasks, Saved page, save and delete actions on the result`; push; CI green incl. integration.

### Task 5: Sign-in, Settings (profile, accessibility, usage, privacy, support), JWKS path

**Files:** Create `apps/web/app/signin/page.tsx` (+ test), `apps/web/app/settings/page.tsx` (+ test), `apps/web/components/settings/Toggle.tsx`; Modify `apps/web/lib/api.ts` (`getUsage`, `exportData`, `requestDeletion`), `tests/unit/test_auth.py`.

**Interfaces:** `Toggle({id, label, checked, onChange, description?})` → `<input type="checkbox" role="switch">` + `<label>`. Sign-in page: explains that RELAY is in private development and accepts a development token only; `<textarea>` labelled "Development token", "Sign in" button → `setToken` → `router.replace("/")`; rejects an empty or non-JWT-shaped value inline. Settings: sections as `<section aria-labelledby>`: Profile (owner id from `ownerIdFromToken`, "Sign out" → `clearToken` → `/signin`); Accessibility (three toggles → `patchPreferences` → `applyPreferences` + `cachePreferences`, optimistic with rollback on error); Usage (`getUsage`: tasks created / verified, tool actions of limit, estimated cost in dollars from cents, period start); Privacy (Export → `exportData()` → `Blob` download `relay-export-<date>.json`; Delete everything → two-step confirm → `requestDeletion()`; on success `clearToken` + `/signin`; on 409 the envelope message in an `Alert`); Support (one paragraph: issues at the repository URL; no invented contact). Every API failure → `Alert` with the envelope message; a 401 message includes a `next/link` to `/signin`.

- [ ] Step 1 (web, RED): `signin/page.test.tsx`: empty → disabled; a three-segment token → `localStorage.relay.token` set and router replaced; axe. `settings/page.test.tsx` (mock api): renders owner id; toggling `Reduced motion` calls `patchPreferences({reduced_motion:true})` and sets `data-motion="reduce"` on `<html>`; usage numbers rendered; Export triggers a download (spy `URL.createObjectURL`); Delete requires confirm, 409 error shows the server message and keeps the token, success clears it; Sign out clears the token; axe. `npm test -- signin settings` → FAIL.
- [ ] Step 2: Implement; `npm test`, typecheck, lint → PASS.
- [ ] Step 3 (API, JWKS path, RED): in `test_auth.py` add `test_jwks_issuer_accepts_token_and_rejects_unknown_kid`: `Settings(jwt_jwks_url="https://issuer.invalid/jwks", jwt_dev_public_key_pem=None)`; monkeypatch `jwt.PyJWKClient.fetch_data` to return a JWKS built from the dev key with `kid="k1"`; a token signed with `kid="k1"` → 200; a token with `kid="k2"` → 401; no network. `uv run pytest tests/unit/test_auth.py -q` → FAIL if the client ignores `kid`/headers (expected to pass if already correct: then this is a pinning test — record which in the ledger).
- [ ] Step 4: Fix if needed; unit suite green.
- [ ] Step 5: Commit `feat(web): sign-in and Settings pages; test the JWKS verification path`.

### Task 6: Screenshot context in the composer

**Files:** Create `apps/web/components/composer/ContextUpload.tsx` (+ test); Modify `apps/web/components/composer/Composer.tsx`, `apps/web/components/composer/Composer.test.tsx`, `apps/web/lib/api.ts`, `apps/web/app/page.tsx`.

**Interfaces:** `uploadContext(file: File): Promise<ContextArtifactRead>` (plain `fetch(API_URL + "/v1/contexts", {method:"POST", headers:{"Content-Type": file.type, Authorization}, body: file})`; non-2xx → `Error(message(envelope, status))`); `deleteContext(id)`. `ContextUpload({artifacts, onChange, disabled})`: `<input type="file" accept="image/png,image/jpeg,image/webp">` labelled "Add a screenshot (optional)", client pre-check of type (415 text) and size > 10 485 760 (413 text) before upload, `<ul>` of chips "PNG · 1280×720 · 240 KB" with "Remove" (`deleteContext` then drop), max 5 (input disabled at 5 with helper text), busy text "Uploading…". `Composer.onSubmit(objective, url?, artifactIds: string[])`; `createTask(objective, contextUrl?, artifactIds = [])` sends `context_artifact_ids`.

- [ ] Step 1 (RED): `ContextUpload.test.tsx` (stub `fetch`): selecting a PNG posts with its Content-Type and renders a chip; Remove calls DELETE and removes it; a 12 MB file never calls fetch and shows the 413 message; a `.gif` shows the 415 message; a server 415 envelope message is shown; sixth file blocked; axe. `Composer.test.tsx`: submit passes the artifact ids.
- [ ] Step 2: `npm test -- ContextUpload Composer` → FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: `npm test`, typecheck, lint → PASS.
- [ ] Step 5: Commit `feat(web): attach up to five screenshots to a request`.

### Task 7: Orb and task status line

**Files:** Create `apps/web/components/orb/Orb.tsx` (+ test); Modify `apps/web/app/globals.css`, `apps/web/app/page.tsx`, `apps/web/app/task/[id]/page.tsx`, `apps/web/components/task/EventList.tsx` (use `STATE_LABELS`).

**Interfaces:** `OrbState = TaskState | "IDLE" | "LISTENING"`; `Orb({state, size?: "sm" | "lg"})` → `<div role="img" aria-label={ORB_LABELS[state]} data-state={state} className="orb …">` with three inner `<span aria-hidden>` layers. CSS in `globals.css`: `.orb` base, `[data-state="IDLE"]` breathe 4 s, `LISTENING` pulse 1 s, `RECEIVED`/`QUEUED` slow orbit 6 s, `NEEDS_INPUT` static halo (outline), `RUNNING` orbit 2 s, `VERIFYING` concentric settle 1.5 s, `VERIFIED` 350 ms spring once then static, `PARTIAL` static amber, `BLOCKED`/`FAILED`/`OUTCOME_UNKNOWN` contraction 300 ms once, `CANCELLED`/`CANCEL_REQUESTED` static dim; colours via tokens; `@media (prefers-reduced-motion: reduce)` and `[data-motion="reduce"]` → `animation: none`, shape by `data-state` only. Task page: `taskState` derived from the newest non-heartbeat event type (`task.<x>` → `<X>` uppercase; `task.step` keeps RUNNING; `task.input_received` → QUEUED) else `task.state`; show `<Orb state size="sm">` beside the title and, before the terminal event, `<p role="status">{STATE_LABELS[state]}</p>`; after terminal the receipt owns `role="status"`. Home shows `<Orb state="IDLE" size="lg">` above the heading.

- [ ] Step 1 (RED): `Orb.test.tsx`: every `OrbState` renders `role="img"` with its label and `data-state`; `size="lg"` adds the size class; axe. Task page test (new `app/task/[id]/page.test.tsx`, mock api with an events sequence): status line reads "Working" after `task.running`, disappears once the receipt renders; orb `data-state` follows; only one `role="status"` at any time.
- [ ] Step 2: `npm test -- Orb task` → FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: `npm test`, typecheck, lint → PASS.
- [ ] Step 5: Commit `feat(web): CSS orb bound to task state, textual status line`.

### Task 8: Push-to-talk behind a flag

**Files:** Create `apps/web/components/composer/PushToTalk.tsx` (+ test); Modify `apps/web/components/composer/Composer.tsx`, `apps/web/app/page.tsx`.

**Interfaces:** `PushToTalk({enabled, onTranscript, onListening})`: returns `null` when `!enabled` or no `SpeechRecognition`/`webkitSpeechRecognition` on `window`. Renders a disclosure `<p>` ("Voice is transcribed by your browser's speech service, not by RELAY. Review the text before sending.") and one toggle button "Start talking" / "Stop" (`aria-pressed`), a `<p role="status">Listening…</p>` while active, `onTranscript(text)` per final result (appends to the objective), `onListening(bool)` for the orb; `recognition.continuous = false`, `interimResults = false`, `lang = navigator.language`; `onerror`/`not-allowed` → inline `Alert` "Microphone unavailable; type your request instead." Composer prop `voice?: boolean` default `process.env.NEXT_PUBLIC_RELAY_VOICE === "1"`; Home passes listening state to the orb.

- [ ] Step 1 (RED): `PushToTalk.test.tsx` with a fake `SpeechRecognition` class installed on `window`: disabled → nothing; enabled → disclosure + button; Start calls `start()`, shows Listening, orb callback true; a `result` event appends the transcript and does not submit; Stop calls `stop()`; `not-allowed` error shows the alert; without the API → nothing; axe.
- [ ] Step 2: `npm test -- PushToTalk` → FAIL.
- [ ] Step 3: Implement; types via a local `declare global` for `webkitSpeechRecognition`.
- [ ] Step 4: `npm test`, typecheck, lint → PASS.
- [ ] Step 5: Commit `feat(web): push-to-talk behind NEXT_PUBLIC_RELAY_VOICE with vendor disclosure and text fallback`.

### Task 9: Plan 2 deferred minors

**Files:** Modify `services/worker/relay_worker/verification/verifier.py`, `tests/unit/test_verifier.py`, `services/api/relay_api/sensitive.py`, `tests/unit/test_sensitive.py`, `services/api/relay_api/routers/contexts.py`, `tests/integration/test_contexts.py`, `apps/web/components/task/AnswerForm.tsx` (+ test), `apps/web/components/receipt/Receipt.tsx` (+ test), `apps/web/lib/receipt.ts`; Create `services/api/relay_api/migrations/versions/0003_context_task_index.py`, `tests/integration/test_migration_0003.py`.

**Interfaces:** `ReceiptClaim.reason?: string` (the worker already carries `reason` on uncertain claims; mirror it in the TS type). Receipt renders "destination not public" instead of the address when `kind === "url"` and the reason says so. Migration 0003: `CREATE INDEX context_artifacts_task_id_idx ON context_artifacts (task_id)`.

- [ ] Step 1 (RED, unit): verifier: `"Rooms 215 and 5550100 are open"` no longer supports `(215) 555-0100`, while `"Call (215) 555-0100 today"` does (phone-shaped token regex `\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}`); `"Register at https://fixture.example/register."` supports the link (strip `.,;:)]"'` from url tokens). sensitive: `https://example.org/forgot-password=1` and `"the password:is"` are clean; `password: hunter22` still flagged (`\bpassword\s*[:=]\s*\S{6,}`). `uv run pytest tests/unit -q` → the new tests FAIL.
- [ ] Step 2: Fix; unit green.
- [ ] Step 3 (RED, web): AnswerForm stays disabled after a successful submit until unmounted (no 409 on a second Enter) and ignores Enter while `isComposing`; Receipt shows "destination not public" for such an uncertain url claim and never the private address. `npm test -- AnswerForm Receipt` → FAIL.
- [ ] Step 4: Fix; web green.
- [ ] Step 5 (RED, integration): `test_contexts.py`: at the cap, a sixth upload is refused 409 **before** the body is read (assert via a request whose body is a generator that raises if iterated); `test_migration_0003.py`: index exists after upgrade. Contexts router: open a short owner transaction to count unattached artifacts and sweep before `_read_capped`; `store` keeps its own check. Push tests-only commit; CI integration RED; fix; GREEN.
- [ ] Step 6: Commit `fix: Plan 2 deferred minors — phone and url provenance, password pattern, cap before body read, answer form, receipt wording, task_id index`. Ledger the one minor left: progressive-JPEG APPn after SOS (bytes never served).

### Task 10: Screens, overflow, zoom, keyboard-only e2e

**Files:** Modify `apps/web/e2e/screens.spec.ts`, `apps/web/e2e/find.spec.ts`; Create `docs/evidence/plan3/*.jpg` (committed, produced locally).

- [ ] Step 1: Rewrite `screens.spec.ts`: mocked routes for tasks, events, saved, preferences, usage; for each width in `[320, 390, 768, 1024, 1440]` visit `/`, `/task/<id>` (PARTIAL fixture), `/activity`, `/saved`, `/settings`; assert `await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)`; screenshot `docs/evidence/plan3/<route>-<width>.jpg` (`type: "jpeg", quality: 60`, viewport only); at 1440 also set `document.documentElement.style.zoom = "2"` and `data-text="large"` and re-assert no overflow on `/settings` (Review Focus 2). Add to `find.spec.ts` a `keyboard-only` test: `Tab` to the composer, type the objective, `Enter`, wait for the receipt, `Tab` to "Open source page" link and assert focus, all with `page.keyboard` only (no clicks).
- [ ] Step 2: Run locally `npx playwright test e2e/screens.spec.ts` (dev server) → PASS and 25 files written; `ls docs/evidence/plan3/*.jpg | wc -l` → 25. If an overflow assertion fails, fix the page (never the assertion) and re-run.
- [ ] Step 3: Commit `test(e2e): screens at five widths, overflow and zoom checks, keyboard-only task` with the images.

### Task 11: Verification gate and report

- [ ] Step 1: Push; CI green on all jobs; record run id and per-job counts.
- [ ] Step 2: `docs/evidence/plan3/REPORT.md` (suite table, routes/pages, token table from `contrast.py` output, rulings, deferred, risks), `tasks/todo.md` M03/M12/M13/M14/M15 marked, ledger copied to `docs/evidence/plan3/ledger.md`.
- [ ] Step 3: Independent whole-branch review (fresh reviewer), one fix pass under TDD, report updated.
- [ ] Step 4: Commit `docs(plan3): verification report`; open PR against `main`; no merge.

## Self-review notes
- Spec coverage: §5 surfaces — sign-in/profile (5), Home orb + composer (6, 7, 8), task session (7), result actions (4), Activity (3), Saved (4), Settings (5), empty/error states (3, 4, 5); 4 nav items (2); §6 orb (7); M03 (8, flag + fallback + disclosure); M12 save/delete (4); M13 usage (5); M14 export/delete/privacy (5); M15 keyboard, large text, high contrast, reduced motion, live regions, no overflow (1, 2, 7, 10); G-10 tokens + script (1); A-1 re-verified by the script (1). Not in Plan 3: hosted identity provider (needs an owner-provisioned project; the JWKS path is tested locally in 5), Rive/GSAP (CSS suffices), copy/share buttons (manual copy per spec), PDF, browser adapter (Plan 4), benchmark (Plan 5).
- Type consistency: `OrbState`, `STATE_LABELS`, `LIVE`, `Preferences`, `PANEL`/`BUTTON`/`INPUT`, `TaskActions`, `uploadContext`, `TaskRead.saved` each defined once and used by those names.
- Review Focus 1–5 pinned to Tasks 5, 10, 6, 7, 5.

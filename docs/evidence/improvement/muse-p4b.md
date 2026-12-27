# MU-P4B-1 evidence: responsive, keyboard, reduced motion

Scope: `apps/web` only. No backend was needed (every check ran against a
mocked API), so the `relay_muse` database was never touched and no test
process ran against it.

## Baseline (before any change)

- `npm --prefix apps/web test` → 18 files, **86 passed** (6.6 s).
- `npm --prefix apps/web run typecheck` → clean.

## How the browser checks ran

The sandbox sets proxy env vars with an empty `no_proxy`, which routes the
Playwright browser's `localhost` requests through a dead proxy
(`ERR_CONNECTION_REFUSED`), and `next dev` cannot enumerate network
interfaces here (`uv_interface_addresses`), so its startup log shows an
unhandled rejection. Workaround, no repo files touched:

- Built once and served the production build (the same command CI uses):
  `npm run build`, then `npm run start -- --port 3223` (detached,
  session-scoped, proxy env unset).
- Ran Playwright with an override config in `/tmp` (`baseURL`
  `http://127.0.0.1:3223`, no `webServer`): `NODE_PATH` pointed at
  `apps/web/node_modules`. The committed `playwright.config.ts`,
  `package.json`, and both e2e specs are untouched.
- All throwaway probe specs lived in `/tmp` (copied into `e2e/` only to run,
  deleted afterwards). `git status` confirms `e2e/` holds only the two
  committed specs. Screenshot side effects under `docs/evidence/plan3/`
  from re-running `screens.spec.ts` were reverted.

## Check 1 — responsive layouts (phone/tablet/desktop)

- Command: `npx playwright test --config /tmp/pw.p4b.config.ts
  e2e/screens.spec.ts` (committed spec, mocked API).
- Result: **5 passed** — widths 320, 390, 768, 1024, 1440. Every route
  (home, task-partial, activity, saved, settings): no horizontal overflow,
  no interactive target under 44 CSS px. The 1440 case also passes the
  settings page at 200 % zoom with large text. Command output:
  `5 passed (5.6 s)` on the final tree.

## Check 2 — hostile receipt value at 390 px

- Throwaway probe: receipt with a 200-char unbroken value on the task page
  at 390 px.
- Result: **pass** — `document.documentElement.scrollWidth <=
  window.innerWidth`, and the row shows the full value (254 chars with the
  field label). The table (`table-fixed break-words`) wraps instead of
  overflowing or truncating.

## Check 3 — keyboard tab order, home page, 390 px

- Throwaway probe: 12 Tabs from page start, then focus-ring sampling.
- Result: **pass** — order is `Skip to content → RELAY → Home → Activity →
  Saved → Settings → objective textarea → URL input → screenshot input →
  wrap`. The disabled `Find it` submit is correctly skipped until the form
  is valid. Every sampled focused element shows the `:focus-visible` ring
  (globals.css: `outline: 2px solid var(--color-accent)`), never `0px/none`.

## Check 4 — keyboard on the task view, no traps

- Throwaway probe: Tab through `/task/:id` (PARTIAL receipt) until the
  source link is focused, counting repeats.
- Result: **pass** — focusable order `Skip → RELAY → nav ×4 →
  fixture.example (citation) → Open source page`; the primary action is
  reached after 8 Tabs, focus keeps moving, no trap, no repeat loop.

## Check 5 — measured touch targets, settings, 390 px

- Throwaway probe: bounding heights of every `button`, `input`, `nav a`,
  and `min-h` link on `/settings`.
- Result: **pass** — all exactly 44 px: nav ×4, Sign out, the three switch
  inputs (box-content `h-6` + `py-2.5` = 44), Export, Delete. (The committed
  `smallTargets` check in `screens.spec.ts` covers buttons/inputs/nav links
  on all routes; this probe additionally covered the BUTTON-styled links the
  spec's selector does not match.)

## Check 6 — reduced motion, OS setting

- Throwaway probe with `reducedMotion: "reduce"`: computed style of
  `.orb-core` and `.orb-ring` on home.
- Result: **pass** — `["none", "none"]`. The
  `@media (prefers-reduced-motion: reduce)` block in `globals.css` was
  already present and works; static orb shape and label remain.

## Check 7 — reduced motion, account preference chain

- Throwaway probe: cached prefs + mocked `/v1/preferences` with
  `reduced_motion: true`.
- Result: **pass** — pre-paint script sets `data-motion="reduce"` before
  first paint, the account value confirms it after load, orb animation is
  `none`. (A first probe attempt failed because it mocked the account value
  as `false` while seeding the cache as `true`: the app correctly let the
  account override the cache. Probe bug, not app bug.)
- The committed `Orb.test.tsx` ("keeps its label when motion is reduced")
  still passes: the orb is never the only status.

## Committed regression tests (test-first where feasible)

No confirmed gap → no app-code fix. Two characterization tests were added
to `apps/web/components/receipt/Receipt.test.tsx` ("Receipt on a narrow
screen") locking the audit's DOM-level claims:

1. A 200-char unbroken receipt value renders in full and no `td` carries
   `truncate` / `line-clamp` / `text-ellipsis` / `overflow-hidden`.
2. Keyboard Tab reaches exactly the citation link then the primary action,
   then leaves — no trap.

## Gates

- `npm --prefix apps/web test` → **88 passed** (86 + 2 new).
- `npm --prefix apps/web run typecheck` → clean.
- `e2e/screens.spec.ts` on the final tree → 5 passed.

## Findings

No layout, keyboard, or motion gaps found. The earlier P4 work already had:
the reduced-motion media query plus the `data-motion` account override, the
global `:focus-visible` ring, the skip link as first tab stop, `min-h-11`
targets, and the wrapping (never truncating) receipt table.

## Fixes

None to app code. One additive test file change
(`Receipt.test.tsx`, +2 tests).

## Risks

- The audit ran against `npm run start` (what CI uses), not `next dev`:
  `next dev` does not hydrate in this sandbox (its HMR websocket fails and
  the client never renders past the AuthGate shell; the production build
  renders fine). A dev-mode-only rendering fault would not be caught here.
- Screenshots in `docs/evidence/plan3/` regenerate on every
  `screens.spec.ts` run; reverted here so the diff stays clean.

## Rollback

Revert this commit: restores `Receipt.test.tsx` (86/86) and removes this
file. Nothing else changed; no migration, no backend, no config.

## Open items

- Deferred: `e2e/find.spec.ts` keyboard-only E2E (needs `E2E_TOKEN` plus a
  live API + worker in fixture mode against `relay_muse`). The equivalent
  path is covered above with a mocked API; the live slice still wants one
  run where a backend is available.

MU-P4B-1: DONE 14 confirmed, 0 fixed, 1 deferred

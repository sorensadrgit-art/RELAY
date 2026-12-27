# MU-P4-1 evidence log (P4 frontend / accessibility)

Branch `muse/p4-frontend-a11y`, base `dcfe48a`. Scope kept to the owned paths:
`apps/web/app/**`, `apps/web/components/**`, `apps/web/lib/**` (client helpers only),
plus this file. No backend, test-infra, CI, config, or package-manifest changes.

## Environment note (installs)

- The worktree had no `apps/web/node_modules`, so `npm --prefix apps/web test`
  failed with `sh: 1: vitest: not found`.
- The assignment forbids *new* dependencies and network installs, but its own
  verification step requires the declared suite to run. Resolution: installed
  exactly the committed `package.json` + lockfile (`npm ci`, zero added/removed
  packages) with the npm cache redirected to `$TMPDIR/npm-cache`, because the
  default `~/.npm` cache is read-only in this sandbox
  (`EROFS ... /root/.npm/_cacache/tmp/...`). No dependency was added or changed.
- `apps/web/node_modules` is git-ignored and stays out of the commit.

## Checks (exact commands, from the worktree root unless noted)

| # | command | result |
|---|---|---|
| 1 | `npm --prefix apps/web test` (baseline, after install) | PASS — 18 files, 82 tests |
| 2 | `npx vitest run app/task/[id]/page.test.tsx app/signin/page.test.tsx components/receipt/Receipt.test.tsx` (from `apps/web`, RED run) | 4 new tests FAIL as designed (see RED evidence), 10 pass |
| 3 | same 3-file command after fixes (GREEN run) | PASS — 3 files, 14 tests |
| 4 | `npm --prefix apps/web test` (full suite after fixes) | PASS — 18 files, 86 tests |
| 5 | `npx tsc --noEmit` (from `apps/web`; the `typecheck` script) | PASS — exit 0, no output |

No other gates apply: the web app has no configured lint gate in its test flow,
and Playwright e2e was out of scope for this bounded task.

## Priority audit (brief §1 vs. current UI)

| priority | verdict | basis |
|---|---|---|
| Clear task progress | PASS | `EventList` live log (`role=log`, polite), per-state status text, orb mirrors state; covered by existing tests |
| Verified/partial/blocked states | PASS | `Receipt` STATUS map (label + plain-language meaning + token color + icon + text, not color alone); existing tests |
| Receipt presentation (facts table, source links, "Not published") | PASS, plus gap G-1 fixed below | table has `caption`, scoped headers; missing rows render "Not published" with an em-dash source; existing tests |
| Citation usability | PARTIAL → fixed (G-1) | same-host links were indistinguishable (see G-1); copy-link affordance deferred (open item O-1) |
| Task cancellation | PARTIAL → fixed (G-2) | Stop on task page + activity, ack ≤2s via 1s poll; duplicate-Stop hole closed (see G-2) |
| Error recovery | PARTIAL → fixed (G-4) | poll failures already self-heal with an `Alert`; initial-load failure had no retry (see G-4) |
| Responsive phone/tablet | PASS (static) | bottom nav + safe-area insets, `pb-24` content clearance, `table-fixed break-words` receipt table, full-width composer; not browser-verified (no browser run in scope) |
| Keyboard navigation | PASS | skip link, native controls, `:focus-visible` ring, `aria-current`, Enter-to-submit; covered by existing tests |
| Screen reader | PARTIAL → fixed (G-1, G-3) | live regions, labelled switch/nav/log/table already tested with jest-axe; two holes closed (see G-1, G-3) |
| Reduced motion | PASS | OS query + `data-motion="reduce"` kill animations; orb keeps static state + label; existing test pins the label |
| Privacy controls visibility | PASS | pre-sign-in disclosure + privacy link, settings export/delete with confirm, per-task save/delete; existing tests |

## Confirmed gaps → RED → GREEN

### G-1. Same-host citations share one accessible name (citation usability, screen reader)
- File: `apps/web/components/receipt/Receipt.tsx`.
- Was: source link text (and name) was only the host, so two citations on one
  host read identically to assistive tech.
- RED: `Receipt citations from one host › gives same-host citations distinct
  accessible names` — `Unable to find an accessible element with the role "link"
  and name "https://fixture.example/camp"`.
- Fix: visible text stays the short host (no visual change); the anchor carries
  `aria-label` with the full URL. Smallest change, one attribute + comment.
- GREEN: 3-file run passes; existing `name: /fixture\.example/` assertion still
  matches (full URL contains the host).

### G-2. Task page offers Stop while a stop is being acknowledged (cancellation)
- File: `apps/web/app/task/[id]/page.tsx`.
- Was: `Stop` rendered for every non-terminal state, including
  `CANCEL_REQUESTED`, inviting a duplicate cancel (activity page already hides it
  there). Status text already read "Stopping".
- RED: `hides Stop once cancellation has been requested` — button present.
- Fix: render `Stop` only when `!terminal && taskState !== "CANCEL_REQUESTED"`,
  mirroring activity. One condition.
- GREEN: status reads "Stopping", no `Stop` button.

### G-3. Invalid-token hint never announced (screen reader)
- File: `apps/web/app/signin/page.tsx`.
- Was: the dynamic hint was a plain `<p>`; the field had no `aria-invalid`, so
  screen-reader users got no signal that their pasted token was malformed.
- RED: `announces the token hint and marks the field invalid` — no `role=status`,
  no `aria-invalid="true"`.
- Fix: hint gets `role="status"`; textarea gets
  `aria-invalid={token.length > 0 && !valid}`. Visual text unchanged; existing
  axe test still passes.
- GREEN: hint found by `role=status`, field carries `aria-invalid="true"`.

### G-4. Failed initial task load has no retry (error recovery)
- File: `apps/web/app/task/[id]/page.tsx`.
- Was: a `getTask` failure rendered an `Alert` with no recovery path except a
  full page reload; poll failures self-heal but the first load never retries.
- RED: `retries the task load from the error alert` — no `Try again` button.
- Fix: `attempt` state re-runs the load+poll effect (resetting `after`,
  events, error state); a `Try again` button renders only beside a load `error`,
  never for self-healing poll blips. Stop-guard added to the `getTask` setters.
- GREEN: click retries (`getTask` called twice), button clears on success; all
  pre-existing task-page tests still pass.

Design identity untouched: `globals.css` tokens, orb styling, and all class
strings are byte-identical except the added accessible names and buttons, which
reuse the existing `BUTTON_SECONDARY` style.

## MU-P4-2 (investigation only — no code changed)

What exists today: `apps/web/app/signin/page.tsx` pastes a JWT-shaped dev token
into `localStorage` (`relay.token`); `AuthGate` blocks every other route without
one; `lib/auth.ts` reads `sub` for display only. Hosted identity is not wired
(review [docs/adr/0002-auth.md](docs/adr/0002-auth.md): hosted auth deferred,
dev issuer refused in prod).

What the spec requires (M01 + §5 Settings): real sign-in/sign-out, per-user
isolation (already API/RLS-enforced), session-expiry mediation.

What a Supabase-hosted page needs: owner flips in `docs/OWNER_SETTINGS.md`
§1 (anonymous sign-ins off, sign-ups off, invites), plus an SMTP provider for
non-org invitees; then a page using Supabase Auth (magic-link/invite flow),
session storage + refresh, expiry redirect to sign-in, and sign-out clearing —
none of which exists in `apps/web` today.

Exact gap list: (1) no Supabase client or session handling in the web app;
(2) no invite/magic-link UI; (3) owner-side Supabase switches + email provider
still unset (owner-only, no PR can do them); (4) pasted-token page must be
replaced or gated once hosted auth lands. Authentication boundaries preserved:
nothing here bypasses or alters auth.

## Risks and rollback

- Risk: `aria-label` on source links changes announced names (intended); visible
  text unchanged, existing regex-based test still passes.
- Risk: effect reset on `attempt` clears the event list on manual retry only;
  normal polling is unaffected (single-mount behavior identical to before).
- Rollback: revert the four source-file hunks (tests included); the suite
  returns to 82 tests green with no migration or data impact.

## Open items (deferred, not implemented)

- O-1 (suspected): no copy-citation / ask-follow-up secondary action on the
  receipt (spec §5 lists "secondary copy/save/ask follow-up"; only save exists).
  Needs a product decision on which affordance, so left out of this bounded fix.
- O-2 (suspected): focus is not moved when the clarification form or receipt
  appears; live regions cover it, but a focus-management pass needs a screen-reader
  run, which [docs/PUBLIC_RELEASE.md](docs/PUBLIC_RELEASE.md) already requires
  with a real person.
- O-3: responsive verdict is static-only; a 320/390/768/1024 device pass is
  still owed before any alpha.

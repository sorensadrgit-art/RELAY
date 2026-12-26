# RELAY — Delivery backlog and verification gates
Original planning backlog; the actual state is in the execution logs below and docs/HANDOFF.md. Paths are future candidates, not existing source. Each numbered item is a vertical work package to split into focused small tasks before coding if it spans >5 files. TDD for behavior and explicit acceptance tests. Do not implement until design and plan approved.

| ID | Small deliverable | Depends on | Acceptance / verification | Likely area |
|---|---|---|---|---|
| V01 | Define interview script | — | Questions avoid leading; target segment and consent included; review script | docs/research |
| V02 | Collect recurring real tasks | V01 | 20–30 opt-in adult interviews; anonymized tasks tagged by pain/frequency; review evidence | research |
| V03 | Manual concierge comparison | V02 | Same tasks tested against manual search/free AI; record completion/time/interventions; review results | tests/evals |
| V04 | Price and adoption test | V03 | Test proposed tiers; document nonbinding interest vs actual payment intent | research |
| G0 | Approve product assumptions | V04 | Evidence of recurring tasks, willingness to pay, and selected segment; approve or pivot | plan |
| S01 | Define intent/task/result contracts | G0 | Typed schemas, state transitions, success predicate and errors; schema tests | packages/contracts |
| S02 | Threat model and permission matrix | S01 | Assets, threats, scope, denies, retention; independent review | docs |
| S03 | Browser isolation spike | S02 | Public fixture, deny private network/mutation, cancel, leak test; record cost/time; no production | worker spike |
| S04 | Model structured-output spike | S01,S02 | Correct and malformed fixture responses, timeout, token/cost telemetry; compare routes | model adapter spike |
| G1 | Feasibility gate | S03,S04 | Demonstrate safe read-only task in throwaway test; revise estimate based on results | docs |
| M01 | Initialize minimal dev project | G1 | Reproducible setup, lint/type/build, isolated dev secrets, CI fixture pipeline | apps/web,services/api |
| M02 | Sign in and profile | M01 | User can sign in/out; session validated, forbidden cross-user access; integration/e2e | auth |
| M03 | Task creation/status/history shell | S01,M02 | Create task, atomic idempotency, own-task history only; API and UI tests | tasks |
| M04 | Context upload and retention | M02,M03 | Scoped URL/screenshot, size/type validation, redaction/preview, delete; abuse tests | context |
| M05 | Intent interpreter and clarification | M03,M04,S04 | Typed goal, unknown input prompts question, invalid output blocked; unit fixtures | intent |
| M06 | Consent scope and policy gate | M05,S02 | Deny unknown action, origin, stale consent and cross-user; unit/adversarial tests | policy |
| M07 | Durable queue/events | M03,M06 | Lease, status persistence, retry safe reads, event dedupe, crash/reconnect test | queue |
| M08 | Read-only search/fetch path | M06,M07 | Official source selected, SSRF/redirect protections, evidence record; fixture tests | retrieval |
| M09 | Read-only browser path | M08,S03 | Task-isolated browser visits permitted fixture, stops on write/login/captcha; egress/cleanup tests | browser |
| M10 | Verification and receipt | M08,M09 | Exact evidence values, partial/unknown state, no false success; regression tests | verifier |
| M11 | Cancellation and recovery | M07,M09 | Stop acknowledged, no new command, worker cleanup, unknown external effect not retried; fault tests | orchestration |
| G2 | First end-to-end slice | M10,M11 | Public task through both routes, evidence receipt, cancel, tenant isolation; tests/build pass | alpha |
| M12 | Companion and accessible task UI | M03,M10 | Mobile/desktop states, keyboard, screen reader, reduced motion; visual/manual QA | web UI |
| M13 | Push-to-talk | M05,M12 | Explicit mic permission, transcript review, no continuous recording; permission denial fallback | voice |
| M14 | Usage caps and cost tracking | M07,M09 | Hard task budget, per-user quota, metrics redacted; limit tests | metering |
| M15 | Preferences and privacy requests | M02,M04 | Profile info review/edit, export/delete flow, retention schedule; integration tests | privacy |
| M16 | Notification/result link | M10,M12 | Secure deep link, no sensitive push content by default; reconnect and notification test | notifications |
| M17 | Benchmark and evaluation harness | M10,M11,M14 | >=100 versioned supported tasks plus security corpus; accuracy, latency, cost report | evals |
| M18 | Ops staging and recovery | M11,M14,M15 | Separate keys/DB, monitoring, backup restore, kill switch tested, rollback runbook | infra |
| G3 | Private alpha release review | M12–M18 | Proposed quality gates, independent security/accessibility review, explicit user approval | release |
| B01 | Chrome active-tab context | G3 | Explicit invocation, least permission, revoked cross-origin/closed tab behavior; extension tests | extension |
| B02 | Guidance highlight | B01 | User-invoked target, stale element handling, no deceptive overlay; fixtures | extension UI |
| B03 | Android share target | G3 | Share URL/image, deny/close safely; physical device tests | android |
| B04 | Android screen-capture spike | B03 | Session consent, visible indicator, stop, sensitive capture blocked where supported; policy/device evidence | android |
| B05 | Optional companion overlay | B04 | Permission and store policy review, no obstruction, easy dismissal; real device matrix | android |
| B06 | Public task watch | M07,M08 | Time-limited watch, rate limits, material change receipt, stop and dedupe; clock tests | watches |
| B07 | Calendar/form draft | M10 | Preview fields, no automatic external writes; fixture tests | preparations |
| B08 | Personal billing sandbox | M14 | Entitlements, signed webhook, replay, cancel, clear limits; sandbox tests | billing |
| G4 | Paid beta decision | B01–B08 | Policy review; compare repeated usage and costs; security and billing evidence; user approves | release |
| F01 | Independent household profiles | G4,M15 | Invitation/roles; payer cannot inspect private tasks; isolation tests | household |
| F02 | Explicit result sharing | F01,M10 | Owner shares one result and revokes it; unauthorized read denied | sharing |
| F03 | Approval-bound connector | G4,M06 | Exact action digest, expires/revision changes, one action, unauthorized writes denied; sandbox | approvals |
| F04 | Calendar write/readback | F03,B07 | Confirm event fields, provider ID/readback, crash unknown outcome not duplicated; sandbox | connector |
| F05 | iOS share/intent workflow | G4 | Supported system invocation and handoff, no arbitrary external app control; physical device checks | ios |
| F06 | Family billing tier | F01,B08 | Plan limits and invitation permissions separated; billing sandbox | family |
| G5 | Family release readiness | F01–F06 | Privacy counsel/policy review, security regression, retention/deletion, customer support, release approval | release |
| X01 | Workflow version registry | G5 | Versioned verified recipes, rollback, stale source fallback, eval gate | workflow |
| X02 | Multilingual voice pilot | G5 | Language coverage and exact task facts tested with fluent reviewers | locale |
| X03 | Desktop companion discovery | G5 | OS permission review and controlled spike; no sensitive arbitrary control | desktop |
| X04 | Organization pilot discovery | G5 | Separate tenant requirements, security/compliance review, actual commercial intent | enterprise |
 
## Verification cadence
After every two or three small tasks: focused unit and integration tests, build checks, one real representative fixture, document evidence and blockers. No unchecked tests represented as passed. High-risk changes receive independent review before progressing. Keep database migrations sequential and backwards compatible. Use test doubles for consequential effects; no real external mutations without explicit permission. Exact test commands depend on the future repository and must be recorded at M01. Release readiness is separate from build completion.

## Proposed release gates
- Demand: repeat use and willingness to pay demonstrated; reconsider if dominant free alternatives work as well.
- Feasibility: browser isolation, read-only policy, cancel/reconnect, and real unit economics measured.
- Private alpha: 90% supported task accuracy, 95% citation correctness, zero false verified completions in suite, zero cross-tenant accesses, no unauthorized external writes, measured latency/cost, accessibility and backup tests.
- Paid beta: quota/billing sandbox, store/platform policy, privacy and security controls, incident response, support and rollback.
- Family: independent consent and authorization, no silent sharing, tested scoped writes, policy/legal review.
- Expansion: individual feature business case plus new threat model and load/operational evaluation.

## Decision record status
At planning time (before Plan 1): all tasks unchecked and unassigned. Initial release is a proposed read-only public-web concierge, not a universal device controller. Native and paid functionality gated on evidence. No code, dependencies, repo, cloud services, user accounts or external systems modified.


## New research-driven adoption gates (before M01 or relevant implementation slice)
- [x] U01 Confirm selected dependency version, source SHA, actual license/NOTICE, transitive/model/artifact terms, advisories, provenance and rollback. Document in dependency register. No dependencies authorized by research. — done 2026-12-25: docs/DEPENDENCIES.md, generated from the lockfiles and held current by a unit test (version, source, declared licence, advisories, rollback; hashes are in the lockfiles). For the owner, before a public release: the 16 packages it lists under other than permissive licences, the provider terms, and that this public repository has no licence of its own.
- [x] U02 Test one durable queue (PGMQ preferred if supported) against lease expiry, replay, cancel, duplicate input and tenant isolation. Replace alternatives rather than stacking them. — done in Plans 1 and 2: one Postgres queue (docs/adr/0001-queue.md, not PGMQ). Lease expiry, two workers, retries: tests/integration/test_queue.py; cancel and stale workers: test_cancel.py; duplicate input: test_create_task.py; tenant isolation: test_rls.py.
- [x] U03 Establish fixture-only public safe-fetch + Trafilatura baseline, source evidence/links/tables, cost and accuracy. No paid provider calls without approval. — Plan 6: fixture baseline stands; Tavily free-tier search adapter added behind a key, no paid calls.
- [x] U04 Prove model schema validation, bounded tools and independent authorization; direct SDK/Pydantic default, optional PydanticAI only if measured benefit. — Plan 6: Gemini adapter uses a response schema and Pydantic validation; claims kept only when excerpt-grounded and asked for; HTTP errors degrade, never raise.
- [x] U05 Prove browser worker isolation, network deny, mutation deny, prompt injection, no credentials, stop/cleanup with isolated fixtures; keep feature flag OFF unless all pass. Never use MCP as consumer runtime boundary. — done in Plan 4 (docs/evidence/plan4/REPORT.md, section 2) and tests/browser: network, mutation, popup, WebSocket and injection cases, scrubbed environment, stop. The flag stays off.
- [ ] U06 Evaluate optional self-hosted Tesseract.js/pypdf with labeled fixtures, resource limits and consent preview; reject if leaks/misses unacceptable; no unsupported document ingestion.
- [ ] U07 Run held-out benchmark (30 FIND,25 NAVIGATE,25 COMPARE,20 EXTRACT), >=20 dedicated adversarial cases, compare baseline to optional adapters, measure costs and document failures. Promptfoo only supplemental C — harness part done in Plan 5 (fixture benchmark, 13 cases, 33-entry adversarial inventory, false-VERIFIED gate in CI); the held-out public run needs a live model and public pages, not authorizedI tooling, no raw data, no paid run without approval. — Plan 6: held-out seed tranche 21/100 (`benchmark/heldout.json`), live harness mode; set complete at 100 since; the first real score waits for the three HELD items below.
- [ ] U08 Verify original accessible CSS orb, OTel redaction, signed/locked dependencies, recovery/rollback. Clear release only with measured evidence/user approval. — orb (Plan 3) and OTel attribute allowlist + backup/restore drill + migration downgrade (Plan 5) done; pins, SBOM and the staging recovery rehearsal done (pull request 31, 2026-12-25); what remains is the owner's release approval
- [ ] U09 P1+ separately: WXT activeTab, context preview, native policy/device verification, one QA tool. No unrestricted phone control or active full-screen recording.
See docs/OPEN_SOURCE_RESEARCH.md and docs/UPSTREAM_ADOPTION.md. U06 is optional and U09 comes after P0: neither blocks the private alpha.


## Plan 1 execution log (actual state, updated per task)
Branch `plan-1/foundation-first-slice`. Plan: docs/superpowers/plans/2026-12-23-relay-p0-plan-1-foundation-and-first-slice.md. Checked items have tests that ran and passed in this branch; CI links in docs/evidence/plan1/REPORT.md at the end.

- [x] Task 1: uv workspace, FastAPI app factory + request id, real CI with explicit `tests-ok` aggregation (unit: 3 tests; integration: 1 DB connectivity test, CI only)
- [x] Task 2: contracts (TaskCreate/TaskRead/TaskEventRead/ErrorResponse), 12-state machine with exact TRANSITIONS, OpenAPI export checked in with drift test (unit: 17 tests)
- [x] Task 3: migration 0001 (11 tables), NOLOGIN roles relay_api/relay_worker, RLS fail-closed via relay_owner_id(), owner_transaction(); ADR 0002/0003 (integration: 15 tests, CI only)
- [x] Task 4: JWT principal (RS256/ES256 only, iss/aud/exp/sub required, alg-confusion and alg=none rejected, sub must be UUID), uniform error envelope (unit: 12 tests)
- [x] Task 5: POST /v1/tasks 202 with Idempotency-Key keyed on owner + key + payload hash (replay returns the same task, mismatch 409), profile row as per-owner mutex, ACTIVE_TASK_LIMIT 409, job enqueued (integration, CI only; RED then GREEN)
- [x] Task 6: GET /v1/tasks/{id} and GET /v1/tasks with state filter + keyset cursor, 404 across owners via RLS (integration, CI only)
- [x] Task 7: task_events gapless seq per task, GET /events JSON page and text/event-stream resume from Last-Event-ID/?after, closes after terminal event (integration, CI only)
- [x] Task 8: jobs table lease with FOR UPDATE SKIP LOCKED, heartbeat, complete/fail fenced on leased_by (LeaseLost), expiry re-lease, retry_in_s (integration, CI only; D-1)
- [x] Task 9: interpret() with MockModelProvider (fixture keyword match + hash fallback), schema-validated Intent, NEEDS_INPUT clarification and answered input re-queue, raw model output never persisted (unit 4 + integration)
- [x] Task 10: PolicyController (unknown tool, browser flag OFF, step limit, deadline, pessimistic budget) and UrlPolicy (http/https, ports 80/443, no userinfo, literal/short-form IPs, DNS pinned, any private/mixed answer denied, rebinding test) (unit 41)
- [x] Task 11: safe_public_fetch to the pinned IP with Host + sni_hostname, manual re-checked redirects, type/size/timeout limits, cancel event; trafilatura extraction with typed lxml fallback, fixture page summer_soccer (unit 9 + extraction tests; CI run 51357136783)
- [x] Task 12: Claim/EvidenceRecord/VerifiedClaim/Receipt, normalize(text|date|money), verify_claims (excerpt-in-doc provenance, 24h staleness), build_receipt (VERIFIED/PARTIAL/BLOCKED, conflicts -> uncertain, Not published), classify_source via official_hosts.json registry (unit: 27 tests)
- [x] Task 13: run_job: QUEUED->RUNNING->steps (policy gate, denied/failed/completed tool_actions, evidence rows, verify_claims)->VERIFYING->receipt + terminal event; replay reuses stored verification, crash before receipt commit recovers with one receipt and gapless events, all-denied -> BLOCKED, deadline -> PARTIAL stop_code (integration 7, CI run 51360254210)
- [x] Task 14: POST /v1/tasks/{id}/cancellations (202 CancellationRead; idempotent; idle tasks finalised in-request; 409 NOT_CANCELLABLE; 404 other owner); worker: revocation check before every action and state write, 0.5 s watcher, grace-bounded fetch abort (CANCEL_GRACE_S=5), in-flight action CANCELLED, task.cancelled terminal event (integration: 7, CI only; RED commit 291df20)
- [x] Task 15: UsageLedger (counts/cents only, read before every action), model cost from fixture cost_cents, POLICY_BUDGET stop -> PARTIAL, GET /v1/usage owner-scoped month totals + limits, schema has no content columns (integration 4, CI run 51361645834)
- [x] Task 16: apps/web (Next 16 app router): Composer, EventList (live log), Receipt (status label + token, facts table with source links, Not published, exact CTA), generated OpenAPI types (drift-checked in CI), dev token in localStorage, 1 s event polling, Stop button; Vitest+Testing Library+jest-axe (10), Playwright find.spec (CI e2e job: real API+worker+Postgres, fixture web mode) and screens.spec (mocked API) -> docs/evidence/plan1/*.png at 390 and 1440
- [x] Task 17: verification gate and REPORT.md (CI run 51367547367: unit 129, integration 63, web 10, e2e 3; pip-audit and npm audit clean; latency gates measured in CI: first event 0.55 s, stop ack 8 ms, p50 0.52 s; log grep clean; independent review: 2 Critical + 6 Important fixed test-first, GREEN run 51375817504; PR open, no merge)

## Plan 2 execution log (actual state, updated per task)
Branch `plan-2/workflows-and-context` (cut from `plan-1/foundation-first-slice`; PR targets that branch until PR #4 merges). Plan: docs/superpowers/plans/2026-12-23-relay-p0-plan-2-workflows-and-context.md. Checked items have tests that ran and passed in this branch; CI links in docs/evidence/plan2/REPORT.md. Milestones advanced: M04 (context upload, retention, delete), M05 (clarification answered from the UI), M07/M11 (NAVIGATE, COMPARE, EXTRACT through the fixture pipeline), M12 (receipt/saved API), M14 (export counts only), M15 (preferences, export, deletion).

- [x] Task 1: web clarification loop: AnswerForm posts to /v1/tasks/{id}/inputs, event log shows the question text (Vitest 15)
- [x] Task 2: migration 0002: context_artifacts (bytea, media_type/size/side checks, 24 h expiry), saved_receipts, profiles.preferences jsonb; RLS owner policies, worker read/delete on artifacts only, DELETE grants (integration: migrations + RLS isolation, CI run 51420017655)
- [x] Task 3: images.py: magic-byte sniff (PNG/JPEG/WebP), dimension read without decoding, metadata chunk/segment stripping incl. EXIF/XMP/text (unit 14)
- [x] Task 4: sensitive.py: SSN, Luhn-valid card numbers, API keys/tokens/private keys/passwords rejected with 422 SENSITIVE_CONTENT on objective, answer and context_url; value never echoed (unit 171 total)
- [x] Task 5: POST/GET/DELETE /v1/contexts: raw image body, 411/413/415/422, ≤5 unattached per owner (409 CONTEXT_LIMIT), attach on task create with 422 CONTEXT_NOT_FOUND for foreign/expired ids, stored bytes are the stripped bytes (integration, RED run 51421294803 → GREEN 51422297694)
- [x] Task 6: artifacts purged at every terminal state via set_state (finished, cancelled idle, dead job); pending artifacts survive (integration, GREEN run 51422763867)
- [x] Task 7: GET /v1/tasks/{id}/receipt (404 RECEIPT_NOT_READY), GET /v1/saved keyset list, PUT/DELETE /v1/saved/{task_id} (integration, RED run 51423265399)
- [x] Task 8: DELETE /v1/tasks/{id}: 409 TASK_ACTIVE while live, cascades through all nine child tables (integration, RED run 51424198376)
- [x] Task 9: GET/PATCH /v1/preferences: jsonb merge, unknown keys rejected (integration, RED run 51428565557)
- [x] Task 10: POST /v1/privacy/exports (profile, tasks with events/tool actions/evidence/receipt/usage/saved/artifact metadata; never bytes; audit privacy.export) and POST /v1/privacy/deletion-requests (409 TASK_ACTIVE while any task is live; else every owner row removed, other owner untouched, audit privacy.delete) (integration 6, RED run 51429055005)
- [x] Task 11: verifier kinds url and phone, normalize/match rules, denied_urls → "destination not public", NAVIGATE next_action "Open destination" (unit 184 total, RED 11 failed → GREEN locally)
- [x] Task 12: orchestrator: provenance document = text + links, destination claims checked against the URL policy, EXTRACT reads only context_url, grounded mock extractor; fixtures navigate_rec/camp_a/camp_b/camp_b_late/extract_notice (integration 5, RED run 51429541148 → GREEN 51431837544)
- [x] Task 13: contracts regenerated in Task 10's commit (idempotent re-run: no diff); npm test 15, typecheck, build pass
- [x] Task 14: verification gate and REPORT.md (CI run 51431837544: unit 184, integration 112, web 15, e2e 3; independent review: 0 Critical + 6 Important fixed test-first, 9 minors deferred; GREEN run 51434591736; PR against plan-1/foundation-first-slice, no merge)

## Plan 3 execution log (actual state, updated per task)
Branch `plan-3/ui-and-orb` (cut from `main` after PR #6 merged). Plan: docs/superpowers/plans/2026-12-23-relay-p0-plan-3-ui-and-orb.md. Checked items have tests that ran and passed in this branch; CI links in docs/evidence/plan3/REPORT.md. Milestones advanced: M03 (task shell reachable end to end from a four-item nav), M12 (companion UI: orb, status, Activity, Saved, keyboard, reduced motion, overflow-free 320–1440 and 200 % zoom), M13 (push-to-talk behind a flag with disclosure and denial fallback), M14 (usage shown in Settings), M15 (preferences, export, deletion from the UI).

- [x] Task 1: three token sets (dark, light, contrast) in globals.css; scripts/contrast.py fails any text/surface pair below 4.5:1 (7:1 contrast); light accent darkened to pass (unit 4)
- [x] Task 2: four-item Nav (bottom bar / left rail), AuthGate (storage-backed, hydration-safe), preference attributes with pre-paint script, PANEL/BUTTON/INPUT constants, Alert component (Vitest)
- [x] Task 3: Activity: list, filters, Stop, Load more, empty states (Vitest 5)
- [x] Task 4: TaskRead.saved (contract regenerated), Saved page, Save/Unsave and Delete on the result (integration RED run 51463704864 → GREEN 51465398189)
- [x] Task 5: Sign-in page (JWT-shaped dev token), Settings: profile/sign out, accessibility toggles with rollback, usage, export download, two-step deletion with 409 kept-token path, support; JWKS verification path pinned (unit 13); 401 Alert links to /signin
- [x] Task 6: ContextUpload: client-side type/size checks, raw-body upload with Content-Type, chips, remove, cap of 5; composer passes artifact ids (Vitest 51)
- [x] Task 7: CSS-only orb keyed by data-state with a label per state; task page status line beside it until the receipt takes role=status; Home idle orb (Vitest 55)
- [x] Task 8: PushToTalk behind NEXT_PUBLIC_RELAY_VOICE: disclosure, explicit start/stop, Listening status, transcript appended never submitted, microphone fallback alert (Vitest 60)
- [x] Task 9: deferred minors: phone-token and url-punctuation provenance, password pattern needs a secret-shaped value, cap check before the body is read, AnswerForm lock + IME Enter, receipt "destination not public", migration 0003 index (unit 204; integration RED run 51467571906 → GREEN 51468940655)
- [x] Task 10: screens at 320/390/768/1024/1440 for five routes with overflow and 200 % zoom checks (25 JPEGs in docs/evidence/plan3), keyboard-only task e2e; two findings fixed (receipt table overflow at 320, duplicated list items under the dev double-effect)
- [x] Task 11: verification gate and REPORT.md (CI run 51468940655: unit 204, integration 120, web 64, e2e 7; independent review: 0 Critical + 4 Important fixed test-first, 9 minors deferred; fix commit e8f9ce6, run 51471048136; PR against main, no merge)

## Plan 4 execution log (actual state, updated per task)
Branch `plan-4/browser-adapter` (cut from `main` after PR #8 merged). Plan: docs/superpowers/plans/2026-12-24-relay-p0-plan-4-browser-adapter.md. Flag `RELAY_BROWSER_ENABLED` stays off by default.

- [x] Task 1: browser settings (time 60 s, min text 200, executable) and `browser_action` policy gate on the flag (unit 8)
- [x] Task 2: pure helpers: child env scrub, resolver rules, stop-signal classifier (unit 3)
- [x] Task 3: child runner (pinned resolver, GET-only guard, stop signals) and the hostile fixture host; offsite redirect ruled BROWSER_EGRESS_DENIED via ERR_NAME_NOT_RESOLVED (browser 5)
- [x] Task 4: BrowserAdapter: policy-checked pin, scrubbed env, time budget, cancel, stop/denied split (unit 7)
- [x] Task 5: orchestrator fallback for thin fetch text as tool action seq+1000; stop codes block, other failures keep the fetch text; replay-safe _propose (integration 4, CI-only)
- [x] Task 6: CI `browser` job in tests-ok, README flag note, REPORT.md
- [x] Review fix pass: context-wide guard (popup POST), WebSocket close, visible-only signals gated on thin text, 5 MB text cap, port/scheme check (browser 10, unit 221)


## Plan 5 execution log (actual state, updated per task)
Branch `plan-5/quality-gates-and-ops` (cut from `main` after PR #11 merged). Plan: docs/superpowers/plans/2026-12-24-relay-p0-plan-5-quality-gates-and-ops.md.

- [x] Task 1: migration 0004 (`feature_flags.updated_by`, write grant to relay_api), flags domain with audit rows (unit 2, integration 3)
- [x] Task 2: `/v1/admin/flags` behind `role=admin`; `tasks.accept` intake kill switch → 503 `SERVICE_PAUSED` (integration 5)
- [x] Task 3: worker `FlagSource` (5 s cache, keeps last values on DB error); per-tool kill switch → `POLICY_TOOL_DISABLED` stops the task (unit 6, integration 1)
- [x] Task 4: OpenTelemetry provider with attribute allowlist, trace-stamped logs, `http.request` / `task.run` / `tool.action` spans (unit 6)
- [x] Task 5: fixture benchmark (13 cases, 4 types), deterministic scorer with false-VERIFIED gate, 33-entry adversarial inventory, CI step (unit 9)
- [x] Task 6: staging compose (worker in its own hardened container, one-shot migrate service), backup/restore drill in CI, `staging` config job in tests-ok (unit 6)
- [x] Task 7: RUNBOOK.md, evidence report, README, this log
- [x] Review fix pass (PR after #12): `tool.public_search` switch wired into candidate search, flags re-read per step, httpx request log silenced, no exception events in spans, empty env values ignored, compose secrets scoped per container, benchmark truncates app tables, runbook rollback text (unit 255)

## Minors batch (deferred minors from Plans 3–5)
Branch `minors/plans-3-5` (cut from `main` at 8cdc450). Evidence: docs/evidence/minors/REPORT.md.

- [x] Triage: 27 minors → 22 fixed test-first, 2 by inspection (staging migrate log_statement, .dockerignore), 3 ruled out (JPEG APPn, double live region, process-group kill)
- [x] Browser adapter guards (zero deadline, malformed child output), orchestrator stop-code/cancel/budget/ledger fixes, browser marker + iframe signals
- [x] Benchmark scorer and inventory, drill table list, staging env/dockerignore/migrate
- [x] Web: light-scheme fallback, no nav on /signin, label-only toggles, Firefox-safe export; contrast button check
- [x] CI green on head ab7b3a4 (run 51549798067); owner merged PR #14 at that head (main dd3ee5a) before the docs and the Codex findings
- [x] Follow-up PR #15 (`minors/review-fixes`): evidence docs, Codex fixes test-first (RED run 51556112079, GREEN run 51556620136); merged

## Plan 6 execution log (actual state, updated per task)
Branch `plan-6/private-alpha-readiness` (cut from `main` 698612a after PR #15). Plan: docs/superpowers/plans/2026-12-24-relay-p0-plan-6-private-alpha-readiness.md. Durable state: docs/HANDOFF.md.

- [x] Task 1: `environment=staging` literal; compose forwards JWT settings to the api (unit 5)
- [x] Task 2: CI `staging` job builds both images, brings the stack up, runs `scripts/staging_smoke.py`, log-leak check, tear down (unit 1; first live run exposed the Task 1 validator exiting the worker at boot, fixed in Task 6)
- [x] Task 3: `RELAY_JWT_ROLE_CLAIM` dotted claim path (Supabase `role=authenticated` no longer 401s); `scripts/hosted_auth_check.py`; secret-gated `hosted-auth` job (unit 1)
- [x] Task 4: `GeminiModelProvider` over httpx, response schema, grounding, degradation (unit 8)
- [x] Task 5: `TavilySearchProvider` over httpx, URLs only (unit 4)
- [x] Task 6: provider selection in Settings (`SecretStr` keys), `build_deps` wiring, key-presence check moved to the API `TokenVerifier`, `scripts/provider_smoke.py`, secret-gated `providers-live` job (unit 5)
- [x] Task 7: `benchmark/heldout.json` 21 cases verified by fetch on 2026-12-24, `scripts/benchmark.py --live`, statuses + denominator in the summary, gated live step in `integration` (unit 5)
- [x] Task 8: HANDOFF.md, evidence report, fresh review (4 Important fixed test-first in 32a360a, 4 minors deferred), CI green (51578126286), PR opened for approval
- [x] Owner: Supabase project + 4 repository secrets; hosted auth and Tavily verified live
- [ ] Owner: persistent staging host (decision after the first real score)

## Live benchmark readiness (status: HELD for the owner, 2026-12-24)
PR #27 merged as `b4d5cde`. Checklist detail and readout plan: docs/HANDOFF.md.

- [x] Gemini retries (429/5xx), 20 s limit per call, call and failure counters
- [x] Harness: pacing, time budget, report after every case, `INCOMPLETE` marker, provider failures, claim correctness
- [x] Scoring: a contradicting claim fails its case (owner decision)
- [x] CI step: nested time limits, artifact always uploaded, false-VERIFIED annotation prints
- [x] Page text capped before it goes to the model (`RELAY_MODEL_MAX_PAGE_CHARS`), cuts counted in the report
- [x] Token-aware pacing: `--tpm`, from the prompt size Gemini reports
- [x] Worker deadlock between a page result and the heartbeat, found in the rehearsal
- [x] Best-possible-score test over all 100 held-out cases: 75 before, 100 after giving the model the page's own address
- [x] Owner decision (2026-12-25): "free" counts as a price of 0 only when the page ties it to that same fee; free shipping, trial, cancellation, parking and wifi never count (negative tests; 17 held-out cases depended on it)
- [x] Scorer false alarm: a missing phone or price was reported as a false VERIFIED when another kind of fact was confirmed
- [x] One page under two addresses no longer counts as two destinations; third-party guides are not offered as the destination
- [x] Pre-flight 2026-12-25: every offline CI job run in a cloud session before the PR (web, browser, e2e, latency, backup drill, audit); not possible there: staging, hosted-auth, providers-live
- [x] Live runs start by hand only (`live.yml`); pushes, pull requests and merges no longer spend provider quota
- [x] "Free" rule rewritten as an allowlist after Codex and independent review broke the first version; scorer judges a claim by its value when the name does not say
- [x] Scorer: one institution's answer no longer stands in for another's (13 of 25 COMPARE cases could pass with a fact missing); a price must be an amount, not any number
- [x] Browser path (off by default): popups disabled, closing a race that let a page send a POST
- [x] U08 supply chain and recovery, pull request 31, merged as `7893ed7` on the owner's go (2026-12-25), `main` CI 12 of 12 (run 51778674826): actions pinned to the commits CI already ran, images to digests, `uv` and `pip-audit` to versions, guarded by a unit test; SBOM of what ships as a CI artifact, checked against the lockfiles; recovery rehearsal in the `staging` job
- [x] Found by the rehearsal: restoring a backup into a new database server lost all 19 access policies (a dump holds no roles) and staging could not start. `deploy/staging/recover.sh` fixes it
- [x] Decided 2026-12-25, reversible, and still so after the owner asked for Dependabot (conflict in docs/OWNER_SETTINGS.md 3): no Dependabot updates. Something turns on auto-merge for pull requests in this repository, so automatic upgrades could reach `main` unread. Pins are renewed by hand (docs/RUNBOOK.md)
- [x] `staging` and integration on Postgres 17 green on `c1ce94a` (run 51758955984); that run's live job scored 0/100, all Gemini 402
- [x] Combined version: local merge of `48408be` (merge commit `c033e0c`), both open Codex P1s on pull request 28 fixed
- [x] Pull request 29 (`646df6f`) merged to `main` as `7db91fc` on 2026-12-25 by auto-merge, without a prior owner go; the owner then kept it
- [x] Both Codex P1s on pull request 29 (extras hiding a price, "open to cardholders") fixed test-first, in pull request 28
- [x] Approval 1: owner go to push the combined version to pull request 28 (2026-12-25)
- [x] Approval 2: owner go to merge pull request 28 (2026-12-25); merged as `8f15162`
- [x] Pull request 30 (follow-up to 28): an email address below "free" no longer withdraws it, and two lines below the quote are read instead of one, which closes "Admission is free / Plan your visit / Adults $25" (open on `main` until then)
- [x] Decided 2026-12-25, reversible: several parking rates in one sentence and newsletter text below "free" still withdraw it. Codex broke both exceptions three times ("Parking $15 per car, $25 per ticket"); a missed "free" costs one answer, a wrong one is a false VERIFIED
- [x] Pull request 30 merged as `949f91d` (2026-12-25); `main` CI 12 of 12 (run 51772414979); live benchmark runs started so far: 0
- [x] Offline readiness, second pass (2026-12-25): the run stops itself when a key, credit or daily quota is gone (it used to score the outage as wrong answers); search failures are visible; why the model gave no answer is named; `temperature` removed as Google asks; inputs and keys checked before anything is sent; time budget 60 minutes instead of 35, so a worst-case run fits; `--plan` turns the owner's limits into the start command; rehearsed end to end with fake Gemini and Tavily servers
- [x] Procedure for the one run, abort criteria and readout: docs/HANDOFF.md, "Live run: how to start and read it"

- [x] Offline readiness, third pass (2026-12-25): a value cut out of a longer one ("$29" from "$29.50") was confirmed, a false VERIFIED; a quote with other spacing or punctuation lost its fact. Both fixed test-first. Pull requests 33 (`16a3b68`) and 34 (`50572c8`) merged, `main` CI 12 of 12; live benchmark runs started so far: 0
- [x] Offline readiness, fourth pass (2026-12-25): a claim lost to a field name written differently is kept, every other dropped claim is counted in the report. Pull request 35 (third pass) merged as `822204c`, `main` CI 12 of 12 (run 51817912288)
- [x] Offline readiness, fifth pass (2026-12-25): the scorer compared addresses and opening hours letter by letter and could report a right answer as a false VERIFIED; now by street line and by days and times. Pull request 36 (fourth pass) merged as `210cc1d`, `main` CI 12 of 12 (run 51820714275)
- [x] Offline readiness, sixth pass (2026-12-25): "Adults 18-64: $29" was read as $18 and a phone number with an extension or hours was dropped, both by the worker; the scorer accepted "$29-34" and "from $29" as $29 and called "no entrance fee" a false VERIFIED. Pull request 37 (fifth pass) merged as `7c51951`, `main` CI 12 of 12 (run 51827979436)
- [x] Offline readiness, seventh pass (2026-12-25): "there is no entrance fee" counts as "free", with the same limits (owner decision). Pull request 38 (sixth pass) merged as `74ea68b`, `main` CI 12 of 12 (run 51837798547). Pull request 39 (seventh pass) merged as `afba366`, `main` CI 12 of 12 (run 51838525234)
- [x] Five parallel audits (2026-12-25: CI, documents, live-run rehearsal, verifier and scorer, facts that age): text values found inside other words, date ranges with a wrong start, "closed Tuesday" as an open day and a fact under the wrong institution were confirmed; two schedules scored as one. All fixed test-first. A failed sign-in check and skipped web jobs now fail CI. One page with a malformed link would have crashed its case and left almost every later case scored while still queued: a crash now stays in its case and is named, and the report lists every case and the pages that could not be read
- [x] Release preparation (2026-12-25), four parallel audits (licences, public exposure, readiness against the specification, defects). Pull request 40 (previous pass) merged as `c94e868`, `main` CI 12 of 12 (run 51843208255)
  - Fixed test-first: pressing Stop while the model was about to ask a question left the task unfinished for ever and locked the account (one live task per person); Stop waited up to 20 s for the model; a request body of any size was read into memory before the token was checked; an unreachable sign-in issuer blocked every request and answered 401; pages not in UTF-8 were garbled; XHTML pages lost their links; NAT64 and two other IPv6 ranges led to private addresses; a job that kills its worker was retried for ever; an event stream resumed at the end never closed; null characters and huge event numbers gave a 500; an export could mix two moments; sending again after a lost answer could make a second task
  - Added: `/v1/ready`, security headers, no API docs in prod, `scripts/dev.sh` (the whole app locally with one command), licences carried inside packages in the register, SECURITY.md, docs/PUBLIC_RELEASE.md
  - No secret or credential found in the history, the pull requests or the CI logs searched
  - Pull request 41 merged as `054bb89`, `main` CI 12 of 12 (run 51855797460)
- [x] Daily limits per person and for everyone together (2026-12-26): built, tested and **off**. Counted apart from the tasks, so deleting does not give them back; 429 with `Retry-After`; no number chosen
  - Pull request 42 merged as `efdce44` on 2026-12-26, `main` CI 12 of 12 (run 51872703372). Marked ready and merged from the owner's account against "keep it a draft", by something not identified; the owner kept it
- [x] Owner's eight decisions (2026-12-25), code and documents: limits 5 / 25 / 400 / 900 in staging and prod; provider requests counted before they are sent; `robots.txt` (RFC 9309, with `protego`: what the standard library matches depends on the Python patch version) and pauses after 429 or 503, as `RELAYBot`; guest tokens rejected, and the `hosted-auth` job passes with anonymous sign-ins on or off (it would have blocked every merge once they are off); audit rows removed after 90 days; docs/PRIVACY.md, docs/BOT.md, docs/OWNER_SETTINGS.md
  - Pull request 43 merged as `e61ddf2`; Codex found seven gaps in how pauses and `robots.txt` were applied, all fixed test-first before the merge
- [x] Licence Apache-2.0 (owner's decision): LICENSE, NOTICE, THIRD_PARTY_NOTICES.txt with the texts of all shipped packages, declared in every project file
- [ ] Owner: the switches in docs/OWNER_SETTINGS.md (Supabase, Tavily, GitHub, commit email)
- [ ] Code, before the first tester: a real sign-in page for invited people; then backups and alerts once there is a host

  - Pull request 44 merged as `6c07f00` (2026-12-26), `main` CI 12 of 12 (run 51886976674)
- [x] Owner: Gemini key replaced (2026-12-25) and go for exactly one live run (2026-12-26, used)
- [x] First real held-out score (run 51904142853): **34/100, 5 false VERIFIED**, claims 74/80, p50 5.08 s, p95 10.52 s. Both quality gates missed
- [x] What it showed, fixed offline and test-first: one disagreeing page undid every other; a guide alone was enough; own pages cancelled out; "yes" to "is it free?"; quotes from tables and links; one search for two sides; two scorer gaps; a report that did not say why. Details in docs/HANDOFF.md, "First live score"

Next, in this order:

- [x] Pull request 45 merged as `db66f28`, `main` CI 12 of 12 (run 51911739867)
- [x] Owner: go for exactly one more live run (2026-12-26): run 51914081811 on `db66f28`
- [x] Read out run 51914081811: **43/100, 10 false VERIFIED**, claims 76/88, p50 5.84 s, p95 18.81 s. Both quality gates missed
- [x] Pull request 46 (the NAVIGATE rule) merged as `c943723`, `main` CI 12 of 12 (run 51915267932)
- [x] What the second run showed, fixed offline and test-first: plain wordings of "free", "where do I" asking for the fact, old and group pages, pages read twice, a wrongly guessed site, phone numbers in letters, four right answers the scorer rejected. Details in docs/HANDOFF.md, "Second live score"
- [x] Pull request 47 merged as `972dac4`, `main` CI 12 of 12 (run 51920601030)
- [x] Owner: go for a third live run (2026-12-26): run 51931304217 on `972dac4`: **64/100, 1 false VERIFIED**, claims 101/103
- [x] The three pages that waited for a check read on the owner's go: all answer, so 67/100 by the owner's rule
- [x] The "free" rule knows more plain wordings and reads every price on the page; checked on 430 pages written blind by an agent, no limited "free" confirmed
- [x] Owner (2026-12-26): word rules only for "free", no second model call. The rule still misses most unusual wordings
- [ ] Follow-up option for the owner, not planned: a second model call to judge "free". It would cost extra requests on every task that claims it
- [x] Owner (2026-12-26): `navigate-2` stays wrong; a partial answer does not count
- [ ] Owner: go for a fourth live run, after these fixes are merged
- [x] Owner (2026-12-26): another page of the right site is right if it answers. In the scorer: open until a person has read it
- [x] The five NAVIGATE pages of the second run read on the owner's go (2026-12-26): `navigate-23` and `-24` answer, `-2`, `-4` and `-13` do not. By the owner's rule that run reads 45/100 and 8 false VERIFIED
- [ ] New held-out cases nobody has tuned on, before the gate is closed (reading real pages needs the owner's go)
- [ ] Owner decisions: hard 90 % gate, claim-correctness definition, closure


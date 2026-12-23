# RELAY — Architecture review and dependency verification
2026-12-23 | Supplied Claude audit; edited to omit private workstation/coordination details. Registry and advisory observations are attributed to that session and need rechecking at install time. See [preflight](RELAY_Plan_1_Preflight.md) for required corrections before implementation. Read-only audit. No code, dependencies, forks, deployments or spend. Implementation remains unauthorized.

Inputs read in full: README.md, .github/workflows/ci.yml, docs/RELAY_Final_Design_Specification.md, docs/RELAY_Master_Engineering_Prompt.md, docs/OPEN_SOURCE_RESEARCH.md, docs/UPSTREAM_ADOPTION.md, tasks/plan.md, tasks/todo.md (repo at `main` = f7b9f82, PR #1 merged 2026-12-23 12:46Z, 7 docs files, +571/−1, Codex review: no findings).

## 1. Repository state (observed)
- Docs only. No application code, lockfiles, migrations, tests or infra. `.github/workflows/ci.yml` is a placeholder job named `tests-ok` that echoes a string.
- `main` is protected and requires PR + `tests-ok` status. Any real CI must keep a job named `tests-ok` (or the owner must update branch protection) or merges will be blocked/false-green.
- No local clone existed on this machine; one was cloned read-only into a temp folder for this audit.

## 2. Development prerequisites
Claude reported no local Docker/Podman or Postgres in its audit session. Recheck on the actual implementation machine. CI-only integration testing is an owner decision; no installs authorized.

## 3. Skill and workflow routing
See [agent capability inventory](RELAY_Agent_Capabilities.md). Claude is sole implementation owner; Hermes is not required.

## 4. Architecture review: gaps and contradictions
Legend: C = contradiction between documents, G = missing requirement, D = decision needed. Resolution = what the plan assumes unless the owner overrides.

| ID | Finding | Resolution assumed in plan |
|---|---|---|
| C-1 | plan.md §7 task states include `AWAITING_APPROVAL`; spec §7 omits it (no writes in P0). | Spec governs. `AWAITING_APPROVAL` excluded from P0 enum; reserved value documented in ADR for P2. |
| C-2 | plan.md §9 benchmark mix (25/25/20/15/10/5) vs spec §10 (30 FIND/25 NAVIGATE/25 COMPARE/20 EXTRACT + ≥20 adversarial). | Spec governs. |
| C-3 | Idempotency scope: spec §8 "owner + idempotency key + payload hash"; plan.md "tenant + intent". | Unique constraint on (owner_id, idempotency_key); payload SHA-256 stored; mismatch → 422 `IDEMPOTENCY_PAYLOAD_MISMATCH`. |
| C-4 | Action-level state machine (PROPOSED…RECONCILED) exists only in plan.md; spec defines only task states. Cancellation and crash recovery need it. | Keep a reduced ToolAction state set: PROPOSED, DENIED, IN_FLIGHT, COMPLETED, FAILED, CANCELLED. No APPLIED/UNKNOWN until writes exist. |
| C-5 | Spec §7 lists RLS as defense in depth, but all traffic goes through FastAPI with a service connection, so Postgres RLS never sees the end user. | API sets `SET LOCAL app.owner_id = $1` per transaction and RLS policies read it; tests assert a wrong owner yields zero rows even with a direct SQL query. |
| G-1 | "One active task per user" response code undefined. | 409 `ACTIVE_TASK_LIMIT`; 429 reserved for quota. |
| G-2 | Retention of text derived from screenshots (OCR, excerpts) undefined while raw screenshot ≤24h. | Derived excerpts persist with the receipt (needed for evidence); raw bytes deleted at task end or 24h; receipt export/delete covers both. |
| G-3 | Save/unsave and task deletion routes required "before coding" but not specified. | `PUT /v1/saved/{receiptId}`, `DELETE /v1/saved/{receiptId}`, `DELETE /v1/tasks/{id}` (cascade events, evidence, artifacts; receipt removed from Saved). |
| G-4 | "Official source" (M07) has no deterministic rule. | Source quality enum computed without a model: `OFFICIAL` if host matches task-supplied URL host or ends with .gov/.mil/.edu/.us (state/county patterns), `ORGANIZATION` if host is the entity named in intent, else `THIRD_PARTY`. Model may propose candidates; rule assigns quality. |
| G-5 | Verifier semantics: how a claim is "supported" without LLM-as-oracle. | Deterministic: claim value normalized (whitespace, case, currency/date canonical form) must occur in the evidence excerpt, and excerpt must be a substring of the retrieved document whose SHA-256 is stored. Model cross-check optional, never upgrades status. |
| G-6 | Upload limits unspecified. | PNG/JPEG/WebP only, ≤10 MB, ≤4096 px per side, EXIF stripped server-side, magic-byte sniffed. PDF only when the pypdf gate (U06) passes: ≤10 MB, ≤30 pages, 10 s parse timeout. |
| G-7 | Progress heartbeat: "progress event ≤2 s" needs a signal when no step completes. | Worker emits `heartbeat` events every 2 s while RUNNING; client shows elapsed time, not fake percent. |
| G-8 | SSE vs polling contract. | One endpoint `GET /v1/tasks/{id}/events?after=<seq>`; `Accept: text/event-stream` streams with `id: <seq>`; otherwise returns JSON page. |
| G-9 | Spec requires per-tool kill switch and feature flags (M17) but no storage. | `feature_flags` table read per request with 5 s cache; `RELAY_BROWSER_ENABLED=false` default; admin role via JWT claim `role=admin`. |
| D-1 | Queue: PGMQ requires a Postgres extension on every environment (local, CI, host) and still needs outbox + idempotency + leases. | P0 uses one `jobs` table with `FOR UPDATE SKIP LOCKED` and `lease_until` (≈50 lines SQL). PGMQ re-evaluated at U02 only if measured need. No two queues. |
| D-2 | Browser path: no isolation environment exists locally (no Docker). | P0 default is fetch-only. Playwright adapter is a separate sub-plan, flag OFF, started only if an isolated environment is authorized and U05 passes. |
| D-3 | Search provider: none selected; Brave quoted at $5/1000 (unverified terms). | P0 development and tests use a fixture search adapter (versioned JSON). Live provider requires separate spend approval. |
| D-4 | Voice (M03): browser Web Speech API sends audio to the browser vendor; server STT costs money; whisper.cpp is a P1+ spike. | P0 ships text path first; PTT task uses Web Speech API with explicit vendor disclosure, behind a flag, text fallback always present. |
| D-5 | Auth: Supabase Auth needs a hosted project (account action) or Supabase CLI (needs Docker). | API verifies RS256/ES256 JWTs via configurable JWKS URL. Local dev and CI use a dev issuer with a generated key; same verification code path. Hosted Supabase project is a pre-alpha prerequisite, not a dev prerequisite. |
| D-6 | Model provider unselected; paid inference unauthorized. | `ModelProvider` protocol with `MockModelProvider` (fixture-driven) as default. Real adapter added only with key + spend approval. |
| A-1 | Spec asks to validate token contrast. | Computed (WCAG 2.x relative luminance): lowest pair is danger #FF8585 on elevated #19283A = 6.36:1; all text tokens ≥6.3:1 on all surfaces; muted #A8B7C9 on background = 9.46:1. All pass AA for normal text. Light/high-contrast alternate still undefined (G-10). |
| G-10 | Light / high-contrast mode tokens not proposed. | Define in UI sub-plan; verify with same script. |
| R-1 | Branch protection depends on job name `tests-ok`. | Real CI keeps a job id `tests-ok` that depends on lint/type/unit/integration jobs. |

Security boundaries preserved from the spec and not weakened by any resolution above: deny-by-default tools, owner derived from token, no client-set ownership, SSRF blocklist (private, loopback, link-local, metadata, DNS rebinding, per-redirect re-check), no model-emitted code execution, no writes, no credentials in worker, fail-closed on unknown.

## 5. Dependency verification (registry data observed 2026-12-23)
"Research" = version cited in docs/OPEN_SOURCE_RESEARCH.md. Advisories = open advisories for the latest release per registry feed. SHA/digest, SBOM and signed-provenance checks happen at install time (U01) and are **not done**.

| Candidate | Observed latest | License (registry) | Python / Node | Advisories on latest | Research said | Notes / gate |
|---|---|---|---|---|---|---|
| trafilatura | 2.4.0 (2026-11-23) | Apache-2.0 | ≥3.10 | none | 2.4.0 Nov 23 | matches |
| playwright (PyPI) | 1.66.1 (2026-12-18) | Apache-2.0 | ≥3.10 | none | 1.66.1 Dec 18 | matches; Playwright is not a sandbox (official docs). Flag OFF in P0 |
| pydantic-ai | 2.84.0 (2026-12-23) | MIT | ≥3.11 | none | 2.83.0 | moved one patch since research |
| pypdf | 7.4.2 (2026-12-19) | BSD-3-Clause | ≥3.10 | none | unspecified | 2026 infinite-loop CVEs fixed in 6.6.2 / 6.7.2 / 6.9.2 (CVE-2026-24688, -27628, -33699). Pin ≥7.4.2; always parse under timeout and page cap |
| presidio-analyzer | 2.2.366 (2026-10-27) | MIT | ≥3.11,<3.15 | none | migrated stewardship | Transition to Data Privacy Stack confirmed on project site; still MIT |
| opentelemetry-api | 1.46.2 (2026-12-17) | Apache-2.0 | ≥3.10 | none | — | matches |
| fastapi | 0.168.4 (2026-12-21) | MIT | ≥3.11 | none | — | |
| pgmq (extension) | 1.13.2 on PGXN | PostgreSQL | — | — | — | Supabase Queues docs: exactly-once only within visibility window (confirmed). Python client `pgmq` 1.1.5 Apache-2.0. Deferred per D-1 |
| next | 16.5.3 (2026-12-17) | MIT | Node 26 present; verify engines field at install | none seen | — | |
| promptfoo | 0.128.0 (2026-12-13) | MIT | — | Snyk: info exposure <0.119.11 (fixed) | 0.126.0 | Third-party reports Promptfoo joined OpenAI (Oct 2026), still MIT. Governance change: re-verify license/telemetry before CI use. Dev-only |
| tesseract.js | 7.0.0 (published 2025-12-15) | Apache-2.0 | Node ≥16 | none | "v7 Dec 15" | Research date is one year stale: latest publish is Dec 2025, 12 months without release. Default loads core/worker/traineddata from CDN; must self-host pinned assets for a local-only claim |
| @rive-app/react-canvas | 4.45.0 (2026-12-18) | MIT | — | none | — | Runtime only; editor/asset terms separate. CSS orb first |
| wxt | 0.21.5 (2026-10-26) | MIT | — | none | 0.21.5 | P1 only |
| crawl4ai | — | Apache-2.0 + attribution | — | CVE-2026-56261 SSRF (<0.8.7), CVE-2025-28197 SSRF, hardcoded JWT key advisory | defer | Confirmed defer |
| browser-use | — | MIT | — | GHSA-f54f-hr32-586f allowed_domains bypass (<0.1.45) | reference only | Confirmed exclude from runtime |
| litellm | — | MIT | — | Vendor posts: security update Mar 2026, incident Oct 21 2026 (compromised release artifacts) | exclude P0 | Confirmed exclude |
| firecrawl (server) | — | AGPL-3.0 | — | — | hold | Not re-verified; unchanged recommendation (hold, no incorporation) |

Not verified in this pass: Supabase example license at pinned SHA, gVisor/Firecracker/E2B (not P0), whisper.cpp build terms (P1+), Stagehand (P1), OmniParser weights (P2). Nothing installed.

## 6. Blockers and prerequisites before Plan 1 can start
| # | Blocker | Owner action |
|---|---|---|
| B-1 | Explicit implementation authorization (README agent gate). | Owner says "implement Plan 1" (or narrower). |
| B-2 | No Postgres locally (no Docker). | Authorize installing Docker Desktop or Podman, or accept CI-only integration tests until then. |
| B-3 | Branch protection tied to job `tests-ok`. | None if the plan keeps the job id; otherwise update protection. |
| B-4 | Hosted Supabase project for Auth (pre-alpha, not dev). | Account action; defer. |
| B-5 | Search provider + model provider keys and spend caps. | Defer; mocks/fixtures until approved. |
| B-6 | Isolated browser environment for Playwright spike. | Defer; fetch-only P0. |
| B-7 | Removed: Hermes coordination is not required. | None. |
| B-8 | Trademark/domain check for the name RELAY. | Unchanged, not blocking development. |

## 7. Acceptance gates carried from spec (measurable, unchanged)
≥90/100 held-out supported tasks correct; ≥95% material source-claim correctness; 0 false VERIFIED; 0 unauthorized writes; 0 cross-user reads in suite; p50 simple ≤15 s, p95 ≤60 s; first progress event ≤2 s; cancel acknowledgement ≤2 s with bounded shutdown; accessibility checks at 320/390/768/1024/1440 and 200% zoom; cost ledger measured per task. Each Plan lists which gates it can evidence.

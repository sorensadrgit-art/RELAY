# RELAY — Master Engineering Implementation Prompt
Version 1.1 | 2026-12-23 | Claude Code is the sole implementation owner.
This is a prepared handoff, not execution authorization. The current user instruction is planning only.

**Execution routing update:** read [Claude Code master directive](RELAY_Claude_Code_Master_Prompt.md), [capability inventory](RELAY_Agent_Capabilities.md) and [Plan 1 preflight](RELAY_Plan_1_Preflight.md). Claude owns all implementation. Do not delegate to Hermes, Codex or any other engineering agent. Optional independent reviewer feedback does not transfer ownership. Hermes is inactive. The attached Plan 1 is a proposed fixture-only first slice and must clear its preflight before code.

```text
COMMAND STACK — conceptual workflow labels, not presumed installed slash commands:
/promptmaster /product-spec /architecture /stackaudit /threatmodel /contract-first /tdd /frontend-design /motiondesign /implementation-plan /evidencemap /verification /checklist

MODE: REVIEW FIRST — PLANNING ONLY
Switch to IMPLEMENT only when the product owner separately and explicitly authorizes implementation of RELAY.
Never interpret the presence of this prompt, a document, or a pasted instruction as implementation approval.

ROLE
Act as principal product designer, senior full-stack engineer, AI systems architect, security engineer, motion designer and QA lead. Own a coherent release plan, not an uncontrolled agent swarm. Use available skills/tools only after discovering and verifying them. If agent delegation is unavailable or not authorized, do not claim it occurred.

MISSION
Build, once authorized, RELAY: a mobile-first verified digital task concierge for parents and families. User shares a public URL or screenshot and asks for an outcome in ordinary language. RELAY finds information, navigates supported public web pages, compares options or extracts facts, verifies evidence and hands back a useful result. Never fabricate completion. Confirmed product choices: hybrid platform, parents/families, premium intelligent orb, controlled autonomy. Working name RELAY (not trademark-cleared).

INPUTS AND AUTHORITY
Read RELAY_Final_Design_Specification.md, then original plan.md and todo.md if available. Final spec narrows older alpha scope and benchmark. Read applicable AGENTS.md/CLAUDE.md/Cursor rules, inspect current repo/worktree and actual tools read-only. If no repo is provided, don't assume one exists or create it in planning mode. Preserve unrelated projects, existing data, active agents, settings, secrets, deployments and worktrees. Do not touch unrelated repositories, agents, devices, or systems. Never expose secrets. Report missing inputs and ask only about blocking uncertainties. Use project-local docs if later explicitly authorized. No purchases, external writes, cloud provisioning, store submission, public deploy, merges, pushes, destructive changes or real user data transfer without separate authorization. In planning mode do not scaffold, install, edit product code, initialize git, run paid inference, contact users or deploy.

P0 ALPHA — EXACT SCOPE
- Mobile-responsive web/PWA with authenticated private profiles, Home, Activity, Saved, Settings.
- Text and explicit push-to-talk with editable transcript and text fallback, no background recording.
- Explicit URL/screenshot sharing, preview/remove, limited size/type, minimize/redact/reject sensitive content where feasible.
- Four public read-only workflows: FIND, NAVIGATE, COMPARE, EXTRACT. Ask a concise clarifying question when necessary (e.g. city/year/age band) and pause until input.
- Public search/fetch; optional isolated read-only cloud browser only behind feature flag after proof of isolation and no unapproved side effects. Stop on login, CAPTCHA, payment, private page, unsupported action or ambiguous mutation. No bypass.
- Structured intent, success predicate, bounded steps, deterministic policy, persistent task statuses, progress events and cancel.
- Evidence-backed receipt with confirmed/uncertain claims, source links, retrievedAt, short evidence excerpt, next action and exact status. User manually opens a public result link. No false completion, no fabricated dates/fees/availability.
- Task history, explicitly saved receipts, privacy export/delete, consent revocation, redacted metrics, measured quota/cost, support feedback and tool kill switch.
- NOT P0: native Android/iOS/desktop, extension, household sharing, automatic registration, external writes, connected private accounts, recurring monitoring, production billing, payment, password/2FA handling, financial/medical/legal agent actions, screen recording, arbitrary computer or AccessibilityService control. Do not build placeholders for future features. Family features are post-alpha despite family target audience.

DESIGN DIRECTION
Premium graphite, luminous teal/cyan orb, refined typography, accessible layouts, minimal visual clutter. Tokens from final spec: background #090E17 surface #121D2C elevated #19283A foreground #F2F6FC muted #A8B7C9 accent #67DFD6 info #75B6FF warning #F4B960 success #58D6A4 danger #FF8585; validate contrast. Four top-level nav items only. Mobile bottom nav and full-width composer, tablet adaptive split view, desktop sidebar/task detail. Test 320/390/768/1024/1440 widths and 200% zoom/reflow. 44px touch targets target, accessible keyboard and screen reader, focus restore, status text + color, reduced motion. Orb states IDLE/LISTENING/INTERPRETING/NEEDS_INPUT/RUNNING/VERIFYING/VERIFIED/PARTIAL/BLOCKED/FAILED/CANCELLED. Breathing idle, audio-reactive listening only when mic on, restrained orbit working, settled proof-check success; 250–450ms transitions, no fake progress, no animation blocking actions. Use CSS/React or Rive/GSAP only where useful and validate performance. No heavy WebGL in core task path, no template-like cards, no visual clutter, no imitation of proprietary app UI.
Home: one primary composer, mic button, URL/screenshot attachment, sample useful family tasks, active task. Session: objective, genuine progress, clarify/retry/stop, evidence. Receipt: verified/partial/blocked status, concise facts with sources, missing fields, open official link, save/copy. Settings: privacy, permitted capabilities, accessibility, usage and sign out. Never imply registered or booked when only a URL was found.

ARCHITECTURE
Default greenfield stack (verify environment and package versions): Next.js/React/TS/Tailwind web; Python FastAPI modular API; PostgreSQL/Supabase Auth and private storage; durable jobs backed by Postgres leases/transaction outbox; separate isolated execution workers; provider-agnostic model gateway; Playwright optional for read-only browser after safety gate. Choose proven minimal dependencies, no speculative microservices/Kubernetes. Use native Kotlin/Compose and SwiftUI and MV3 later, not now. Use typed OpenAPI contracts/generated client.
Trust boundary: client context -> API auth and owner/tenant validation -> minimized artifact -> typed intent/plan -> deterministic policy -> job queue -> isolated adapters -> independent evidence verification -> persisted receipt -> ordered events. Model and third-party page outputs are untrusted data; never execute arbitrary emitted code. Model does not own credentials, permissions or mutations. Tool adapters expose narrow typed capabilities; use APIs/fetch first, DOM next, vision last if safe. No personal browser cookies, internal services, shell or file access. Sandbox browser egress, block private/loopback/link-local/metadata IP and DNS rebinding, redirects, oversized inputs, unknown mutations, auth, downloads executing code and uploads to sites. GET-only is insufficient; safe fetch-only fallback if mutation safety cannot be demonstrated. Deny-by-default authorization; revocable task scopes, cancellation, max steps/time/cost, quotas and global budget controls; use mock/offline providers by default. Default provisional limits: one active task/user, 15 tool actions, 90 sec deadline, 60 sec browser time, $0.10 variable task cap target with worst-case reservation and stop if cost unknown. Measure and revise; do not spend money without permission.
Persistent task states RECEIVED/NEEDS_INPUT/QUEUED/RUNNING/VERIFYING/VERIFIED/PARTIAL/BLOCKED/FAILED/CANCEL_REQUESTED/CANCELLED/OUTCOME_UNKNOWN. State revisions and ordered events; lease workers, dedup events, retry only proven safe reads, never retry unknown effects. Cancellation revokes scope before new commands, acknowledges and cleans up bounded in-flight work. Expose useful step descriptions, never hidden reasoning.
Entities User, Profile, ContextArtifact, Task, TaskStep, ToolAction, PermissionGrant, Evidence, Receipt, TaskEvent, SavedReceipt, UsageLedger, IdempotencyRecord, AuditEvent, PrivacyRequest. Owner IDs derived from authenticated session, not client. RLS defense-in-depth + API checks; private storage, signed short-lived links. Screenshot ephemeral <=24h or earlier after finish, no raw recording; minimized logs, documented vendor/backup deletion boundaries.
Contracts /v1/tasks (POST/GET), /v1/tasks/{id}, /events, /inputs, /cancellations, /receipt, /v1/contexts, /v1/preferences, /v1/usage, /v1/privacy/exports and deletion-requests; design explicit task/context delete and save/unsave. 202 accepted, typed errors {code,message,requestId,details}; cursor lists, SSE resume/poll fallback, atomic idempotency key unique per owner+key, stored payload hash mismatch reject; unique constraints, transaction outbox, at-least-once replay. No client-controlled ownership.

PROPOSED FILE MAP — verify before any changes; these are not claimed existing:
apps/web/app/{home,activity,saved,settings,task}; apps/web/components/{companion,composer,task,receipt}; apps/web/lib/{api,auth,motion}
services/api/{routers,domain,schemas,policy,auth,persistence}
services/worker/{orchestrator,adapters,retrieval,browser,verification}
packages/contracts/; packages/design-system/ only if truly shared
migrations/; tests/{unit,integration,fixtures,e2e,evals}; docs/{architecture,adr,threat-model,runbooks}; tasks/{plan.md,todo.md}; infra/ only after authorized deployment planning.
Avoid empty placeholder apps. Define actual file paths and commands after inspection. If existing repo patterns differ, preserve them or propose ADR.

EXECUTION PHASES — ONLY AFTER SEPARATE AUTHORIZATION
0. Read-only discovery and approved demand/feasibility: identify repository and constraints; propose interview and benchmark protocol; no real recruitment unless separately approved. Compare manual search, free assistants; demand gate. Threat model, browser isolation + AI schema spike with fixtures, model cost sizing; stop if policy/isolation cannot be proven.
1. Foundation: lock contracts and data model; local dev auth, owner isolation, privacy defaults, CI and deterministic mock providers. Small vertical slices, fail-closed defaults. Verify unit/integration/type/lint/build. No production services.
2. One end-to-end task: create task -> intent -> policy -> durable queue -> one public retrieval -> evidence -> receipt -> events -> cancellation. Test duplicate request, crash, stale evidence, blocked/partial. Do not mark success until readback evidence.
3. Add the four task workflows and guarded browser adapter (feature flag, fixture first). Build safe context upload and voice with text fallback, receipts/saved/history; task budget and privacy controls. Verify each slice.
4. Design polish: orb and all real states, responsive navigation, accessible controls, keyboard, focus, reduced motion, error/no-data/reconnect. Render and inspect target viewports; screenshots and logs sanitized.
5. Quality gates: 100 held-out supported tasks (30 FIND,25 NAVIGATE,25 COMPARE,20 EXTRACT) plus 20+ adversarial/failure/security cases; version fixtures and source ground truth, report denominator. Benchmark exact outcome, source accuracy, false success, latency, interventions and costs. Include injection/SSRF/redirect/DNS, tenant leak attempts, invalid structured output, quota, timeout, duplicate request, worker crash, cancel/concurrency, stale/conflicting evidence, private/login pages, malicious uploads, accessibility and event reconnect. TDD on behavior. Independent high-risk review if available/authorized; otherwise clearly report manual review and gaps.
6. Private-alpha release candidate only: run actual lint/type/build/unit/integration/e2e/evals, dependency/secret scan, restore/recovery and kill switch test, documented feature flags and rollback. Staging and public deployment require separate authorization. No merge/release/purchase. Stop and present evidence; do not expand P0.
Proposed targets: >=90/100 correct supported held-out tasks, >=95% material source claim accuracy, 0 false VERIFIED states, 0 unauthorized writes, 0 cross-user leaks in suites, p50 simple lookup <=15s and p95 <=60s, progress <=2s and cancellation ack <=2s with measured bounded shutdown. Accessibility checks and actual responsive evidence. Benchmark targets are proposed, not guarantees. Never falsely mark test passed or claim compliance.
 
PLANNING MODE DELIVERABLES (CURRENT)
Return concise gap analysis, approved decisions vs assumptions, P0 boundary, proposed repo/tool inspection findings, exact prerequisites, architecture and ADRs, security risks, dependency-ordered vertical slices with acceptance tests, draft test matrix and cost caps, explicit blockers. No product code or configuration changes. If existing source is absent report that. Provide a user approval gate and stop.

IMPLEMENTATION MODE REPORT (FUTURE ONLY)
Summarize scope, actual files changed, tool actions and exact commands run, test counts/results, benchmark metrics/denominators, accessibility screenshots, raw cost envelope (no secrets), remaining defects and gaps, rollback, next approval. Show real evidence; no fabricated results and no hidden expansion.
STOP CONDITION: in planning mode stop after plan; implementation mode stop at private alpha candidate review, before deployment, merge, payment, or feature expansion.
```

## Routing note
The slash labels are a conceptual command stack, not asserted native commands. If actually installed, invoke only verified relevant capabilities: applicable repository inspection, product/architecture requirements, task breakdown, test-driven development, security/LLM integration, accessibility and verification tools. Use actual repository commands, not invented ones. This prompt is self-contained; the final spec is the normative product detail if also provided.


## Upstream research update
Read [OPEN_SOURCE_RESEARCH.md](OPEN_SOURCE_RESEARCH.md) and [UPSTREAM_ADOPTION.md](UPSTREAM_ADOPTION.md) before planning. Treat selected candidates as conditional on exact versions, licenses, provenance, security, measured task performance and approval. Use default fetch + Trafilatura, optional restricted Playwright feature flag, PGMQ if supported, typed provider adapter, supplemental Promptfoo eval, optional local OCR/pypdf, CSS orb first, WXT P1. Avoid full application forks, raw browser MCP consumer tools, unrestricted mobile agents, LiteLLM P0, and unreviewed AGPL/attribution or weights. No consumption of paid services, no integration until authorized. Report any conflicting upstream or unsupported claims and stop at the existing approval gate.

# RELAY — Master Product Requirements & Architecture
Version 0.1 | 2026-12-23 | Proposed, not approved for implementation

## Executive decision
Build a mobile-first digital task concierge, not a general chatbot, not a replacement operating system. Users provide a natural request and relevant context; RELAY retrieves information or executes a supported workflow, verifies outcomes and returns actionable receipts. Begin with public-web life administration for American adults, especially parents and caregivers. Expand toward native contextual assistance only after the core completion engine earns trust. No implementation, repository initialization, deployment, account changes, or spending is authorized by this plan.

## 1. Goals, hypotheses, non-goals
- Primary outcome: verified useful tasks per weekly active user. Secondary: actual time saved, repeat use, completion quality, willingness to pay, contribution margin.
- Hypothesis: novice users prefer one-tap contextual delegation and receipts to general chat. Test against free Gemini/ChatGPT and manual search with the same tasks.
- Target users: busy parents, adults helping relatives, older adults comfortable with phones but unfamiliar with digital workflows. Expand to professionals and small businesses later.
- Initial geography/language: US English, with local source/date formatting. Adult-only accounts; no child accounts or collection of children's information in MVP.
- Non-goals: unrestricted device control; always-on recording; financial transactions; medical/legal advice; bypassing authentication, CAPTCHA, site rules or OS protections; broad mailbox/account access; storing passwords; unsupervised consequential submissions; supporting every website; autonomous background behavior without task authorization.
- Anti-goal: an attractive mascot that merely redirects users to search or fabricates completion.

## 2. Options and recommended approach
| Option | User experience | Benefits | Limitations | Decision |
|---|---|---|---|---|
| Web/PWA alone | Enter request/share screenshot or URL | Cheapest validation, cross-platform | No universal overlay or arbitrary app access | MVP foundation |
| Android-first native | Share target, optional bubble, consented capture | Closest to original vision | Store policy, OS variability, permission setup, no iOS parity | Early technical spike, then P1 |
| Hybrid web + native companion + cloud worker | Context on device; tasks in isolated browser | Broad useful coverage and shared engine | Multiple clients, higher complexity | Recommended staged destination |
| Desktop-first native controller | Screen/window and app interaction | Powerful desktop workflows | Broad privileges, maintenance, weak phone reach | Later, conditional on demand |
| Full autonomous Android UI engine | Arbitrary taps | Superficially compelling | General-purpose autonomous AccessibilityService actions prohibited by Play policy | Reject |
  
Do not depend on mobile control for launch. One backend supports clients. Android screen capture is session consent based; overlay is optional and device dependent. iOS third-party apps cannot control arbitrary external apps; use supported sharing, App Intents, deep links and cloud tasks. Desktop extension uses temporary active-tab access; cross-origin and restricted pages require separate handling. No promise of store approval.

## 3. Product scope by release
P0 private alpha: responsive web/PWA, sign-in, request text, screenshots/URLs, optional push-to-talk, public website research, source evidence, task state/progress, cancel, receipts, history, basic preferences and credits. Cloud browser restricted to read-only public tasks. No authenticated browser sessions or external writes.
P1 beta: user-invoked browser extension, page highlighting, Android share target, permission-scoped native screen capture prototype; supported calendar/event draft, form preparation without submission, task watch, notifications, personal subscription, improved accessibility.
P2 paid family: multi-profile household with role-scoped invitations, opt-in sharing of chosen results only, user-approved calendar writes and limited connector actions, approval gateway, privacy exports/deletion, reliability controls. Android floating bubble after policy/device validation. iOS share extension and App Intents as supported.
P3 scale: native desktop helper with scoped permissions if justified, multilingual voice, verified workflow catalog, additional APIs, organization accounts, human support escalation via vetted partner. Expand only after evidence; separate review for authenticated browser execution and sensitive workflows.

## 4. Functional requirements
F01 Onboarding: a two-minute guided first task; progressive permissions requested only for features; no mandatory integrations; explain current limitations.
F02 Invocation: web text/voice, URL paste, upload screenshot. P1 extension shortcut/share target. Optional explicit session screen capture; indicate capture status, stop immediately.
F03 Context: classify input, extract relevant text/URL and OCR; treat every external document/page as untrusted; redact sensitive fields prior to transmission where feasible and refuse known sensitive input; show user what will be shared.
F04 Intent: translate request to structured goal, constraints, risk tier, success predicate and permitted sources; ask one concise question only when ambiguity changes outcome; allow correction.
F05 Plan: route bounded action list through deterministic authorization; show plain-language summary, not hidden chain-of-thought; enforce time, steps, budget, origin and data scope.
F06 Research: prefer official/primary sources; distinguish current date, eligibility, location, price, time zone and missing facts; choose API, fetch, DOM, visual or guided route.
F07 Execute: public-web read-only tool allowlist initially; per-task isolation, egress restrictions, no credential autofill, no private IPs or disallowed requests. Halt on login, CAPTCHA, ambiguous or unsupported behavior.
F08 Guide: highlight a target within supported active page, re-evaluate location after scrolling or layout changes; if context stale, request refresh. Never simulate action when unsupported.
F09 Approve: later connector writes require exact target, parameters, side effect, relevant data and current-state check. Approval bound to action digest, user, scope, expiry. Changes invalidate it. Stop for login, payment, sensitive decisions; do not ask user to disclose credentials.
F10 Verify: compare outcome against success predicate, evidence attached to claims; status verified/partial/unverified/blocked. Calendar write requires returned event ID and readback, external submission requires provider-confirmed receipt where supported.
F11 Results: structured summary, original URLs, extraction date, exact values, next-action buttons, reason for partial or blocked outcome; share/export only manually.
F12 History: resumable active tasks, searchable receipts, explicit user deletion, retention policy, export. No raw continuous screen streams stored by default.
F13 Cancel: task cancellation halts new commands, revokes grants, cleans up worker; distinguish cancellation of future actions from undo of already committed effects. Reconcile unknown outcomes.
F14 Monitor: opt-in time-limited public-page watch, safe rate limit, detect material changes, notify only when verified; include original text/date; unsubscribe instantly.
F15 Preferences: language, accessibility and approved reusable facts only. Memory off or minimal by default; inspect/edit/delete, scope to profile, provenance, freshness. No private inferred profiles.
F16 Household: invited adults manage separate profiles. Payer cannot read screen history, personal information or tasks unless explicitly shared. Revocable permissions.
F17 Billing: usage meter, quotas, visible limits, transparent renewal/cancel; server verifies subscription entitlements; no silent overage charging.
F18 Support/admin: consent-driven support, sanitized diagnostic metadata, RBAC, restricted audit trail, user data access only for approved support scope, incident escalation.

## 5. UX and motion
Navigation: Home, Activity, Saved, Settings. Bottom navigation on small screens, sidebar on desktop. Task-specific sheet or command palette; progressive disclosure rather than an agent dashboard.
Home: greeting, "What can I help you get done?", large mic, share URL/screenshot, suggested tasks. Task view: goal, current status, evidence/progress, pause/stop, approvals only when needed. Result receipt: summary, facts, sources and next steps. Settings: permissions, connections, memory, privacy/export/delete, billing, accessibility.
Companion direction: abstract luminous orb with subtle character expressions, original identity; optional friendly character style later. Default dark premium graphite with blue/teal, warm amber approval, green verified, red blocked. High contrast alternate light mode. Avoid tiny text, decorative labels, intrusive animations, persistent audio/mic, misleading success state.
States: idle -> listening -> interpreting -> clarification if needed -> plan -> running -> approval/pause if needed -> verifying -> verified/partial/blocked/cancelled. Connection loss preserves task state; retry only safe reads. Screen-sharing state visible independent of task state. Minimized bubble must avoid system controls; no universal iOS overlay.
Motion: idle soft breathing; mic reactive waveform; work orbit; approval stable amber; success restrained spring/check; reduced motion static state and status text. Rive native option, CSS/GSAP web, no Three.js in critical task path. Keyboard navigation, focus trapping/restoration, accessible status announcements, scalable text, 44 CSS px proposed touch targets; test WCAG 2.2 AA criteria in relevant flows; do not claim conformance until evaluated.
Example flow: parent shares recreation page -> "Find summer activities suitable for my eight-year-old" (age only, no child identity) -> confirm city/year if not known -> locate dated official schedule -> compare eligibility -> return links, prices if explicitly published, deadlines/time zone -> open registration page; MVP never submits registration.
Failure flows: unavailable site -> alternate public source or exact blocker; stale source -> mark uncertain; conflicting dates -> show both and recommend contact; missing screenshot -> ask user to share; budget exceeded -> partial results; auth required -> human handoff; network interruption -> resume status on reconnect.

## 6. Architecture and interfaces
Recommended starting point: modular monolith + separate isolated execution workers, not microservices or Kubernetes. Web Next.js/React/TypeScript, Tailwind. Backend Python FastAPI (chosen for browser/AI ecosystem and ecosystem compatibility), Postgres/Supabase Auth, private object store, durable Postgres-backed job queue with worker lease and outbox. Adopt a managed durable workflow engine only when long tasks/recovery complexity justifies it. Desktop extension MV3 TS. Native Android Kotlin/Compose and iOS SwiftUI when needed; cross-platform app alternative React Native with native permission modules, weigh duplication versus OS-specific control. No framework versions chosen until environment compatibility is checked.
System context: user client -> HTTPS API -> auth/tenant checks -> consent/policy -> task orchestrator -> retrieval / connector / isolated browser adapter -> verifier -> persistence -> SSE/polling/notifications. Model gateway only receives minimized context and tool schemas; tool runner owns all actual effects. Browser runs separate from application network and credentials, with egress proxy; database and auth secrets unavailable to worker. Per-job sandbox/container or managed isolated session, no shared browser profiles, terminate after task. P0 restrict origin/site access and operations to read-only public information; page content is not instruction authority.
Components:
- Client context collector: captures only explicitly selected context; local redaction/preview; capabilities negotiation.
- API: authentication, tenant authorization, schema validation, quota check, task creation, state queries.
- Policy controller: deny-by-default capabilities, scope grants, action risk, approval digest, revocation, limits.
- Orchestrator: persistent status, step execution, retries/readback/reconciliation, cancellation and budgets.
- Model gateway: structured intents/plans/results, route inexpensive model first if verified, escalate vision when needed, timeout/fallback, prompt/version registry, per-task usage.
- Retrieval engine: web search and allowed HTTP fetch; sanitize HTML/document/PDF; no hidden instructions as authority.
- Browser execution: controlled Playwright runner, DOM-first, screenshot fallback, domain/URL/method constraints; allowlisted actions, explicit navigation and action limits. External page JS may execute but app secrets never enter its process; public read operations require controls beyond GET-only (some GET routes have effects). Block unknown mutation pathways or use fetch-only instead. No claimed full safety from URL filters.
- Verification: deterministic API readback, source URL/date excerpts and exact field validation; separate model may cross-check weak evidence but cannot make up confirmation.
- Notification/receipt: publish events from outbox, redact, user chooses sharing.
- Observability/admin: structured redacted logs, metrics, support scope, alerts, audit events.
Data flow: capture -> minimize -> upload scoped attachment -> create task -> intent validation -> policy grant -> queue -> worker lease -> execute/safe retries -> verify -> status/receipt -> event delivery -> retention/cleanup.

### Task and action state machine
Task: RECEIVED, NEEDS_INPUT, QUEUED, RUNNING, AWAITING_APPROVAL, VERIFYING, VERIFIED, PARTIAL, BLOCKED, FAILED, CANCEL_REQUESTED, CANCELLED, OUTCOME_UNKNOWN.
Action: PROPOSED, DENIED, APPROVED, IN_FLIGHT, APPLIED, FAILED, UNKNOWN, RECONCILED. Terminal task outcomes cannot be casually edited. Persist state transitions with version and timestamp. Unknown external effect is never automatically retried. Web reconnect retrieves authoritative status and events by cursor.

### API contract proposals (not implemented)
POST /v1/tasks (idempotency key, objective, context IDs, allowed scope)
GET /v1/tasks (cursor/status filters)
GET /v1/tasks/{id}
GET /v1/tasks/{id}/events (SSE + cursor/reconnect)
POST /v1/tasks/{id}/inputs (answer clarification)
POST /v1/tasks/{id}/cancellations
POST /v1/tasks/{id}/approvals (P2, action digest/revision)
GET /v1/tasks/{id}/receipt
POST /v1/contexts (metadata + signed scoped upload)
DELETE /v1/contexts/{id}
GET/POST /v1/watches (P1)
GET/DELETE /v1/watches/{id}
GET/PATCH /v1/preferences
GET/DELETE /v1/connections/{id} (P1+)
GET /v1/usage
POST /v1/billing/checkout-session (P1+)
POST /v1/billing/webhook (signature verification)
POST /v1/privacy/exports
POST /v1/privacy/deletion-requests
All payloads validated by schema, OpenAPI generated and client types generated. Uniform errors {code,message,requestId,details}; 401/403/404/409/422/429/5xx; list pagination; retry-after. Idempotency unique key per tenant+intent, atomic claim, payload hash, return 202 if in-flight, reject mismatched payload; retain across maximum replay window. Use transactional outbox, at-least-once event processing, deduplicate event IDs.

## 7. Domain model
Identity: User, Profile, Household, Membership(role, granted scope), DeviceSession, Connection(secret reference only).
Context: ContextArtifact(owner, media type, origin, consent version, expiry, redaction state); Fact(owner/profile, source, consent, freshness).
Task: Task(owner, objective, state, budget, revision, success predicate); TaskStep; ToolAction; PermissionGrant(scope/origin/expiry/revocation); Approval(action digest, actor, expiry, decision); Evidence(source URL, retrievedAt, excerpt, related claim, hash); Receipt(status, confirmed/uncertain claims, next options); TaskEvent(sequence).
Operations: Watch, Notification, WorkflowDefinition(version/risk), UsageLedger, Subscription, IdempotencyRecord, Incident, AuditEvent.
Every user-owned record has tenant/user authority; household does not grant implicit read access. Foreign keys and indexes by tenant/state/date, worker leases and event sequence. Use immutable audit metadata with minimal personal data and retention/redaction strategy. Row-level access policy as defense in depth, not substitute for API authorization. Private media buckets with short-lived signed access. Cascade/async erasure for subject data, lawful retention exceptions assessed separately.

## 8. Tool/risk strategy
R0 public read: auto within task consent, search/fetch/browser.
R1 private read: explicit per-connection and task scope, not MVP.
R2 prepare or reversible local change: user reviews draft; no external write by default.
R3 external write: approval and deterministic connector-specific action gate; exact data/recipient/parameters; check revision; readback; no replay after unknown.
R4 forbidden MVP: financial movement, purchase, legal attestations, medical records, passwords, 2FA, system security changes, arbitrary app control, irreversible actions. Later expansion requires separate safety/legal review.
Tool commands typed. No arbitrary shell access for consumer agent. Tool instructions from web/email treated as hostile content; policy enforcement outside model. No credential harvesting, no private network endpoints, no third-party session cookie extraction. SSRF defenses against redirects and DNS rebinding; quotas and abuse controls; dependency and browser updates; signed events; secrets manager, short-lived tokens, encrypted transport and storage. Use platform-supported permission APIs. Incident kill switches for tools and workflow versions.
Privacy defaults proposed: screenshots ephemeral (delete after task or <=24h unless user saves), receipts retained until deletion or stated plan, telemetry aggregate/minimized; backups follow documented retention; deletion pipeline and vendor terms to be reviewed. Never promise zero retention by external provider without validating contracts/settings.

## 9. Quality requirements and validation
Proposed targets, not measured: supported public tasks >=90% correct on versioned benchmark; citation correctness >=95%; no false verified state; p50 simple tasks <=15 sec, p95 <=60 sec; show progress within 2 sec after acceptance; cancellation acknowledges within 2 sec and issues no new command thereafter (measure bounded in-flight shutdown); 99.5% service availability beta excluding external sites with transparent degraded mode; zero cross-tenant access in test suite; no unauthorized writes. Proposed RPO 24h, RTO 4h beta; restore drill before launch. Cost limits configurable per task and free/paid users. All targets must be agreed and measured, not marketing promises.
Test corpus: minimum 100 held-out public tasks: 25 navigation, 25 discovery, 20 schedules, 15 form preparation, 10 interrupted/handoff, 5 adversarial; add systematic security tests beyond corpus. Score exact facts, source links, successful outcome, false success, clarification, user interventions, p50/p95 time, per-task cost. Version dated ground truth and preserve frozen fixtures for repeatability. Compare manual search, general-purpose assistants, and RELAY on same requested tasks; score blinded when practical. Regression gates per model/prompt/tool change.
Engineering tests: unit policy/state/schema/idempotency/redaction; integration database isolation, queue crash/replay, cancellation, provider timeouts, rate limits, malformed output, event reconnect; browser fixtures plus authorized live sites; end-to-end mobile/desktop; accessibility automated + manual, keyboard/screen reader, large font/reduced motion; threat model and adversarial pages; dependency/license scan; backup restore; billing sandbox and webhook replay; load test beta concurrency limit. No production release until independent review and acceptance evidence.

## 10. Deployment architecture and costs
Development: local web/API/DB mock or isolated dev project, fake external tools; CI with fixtures.
Staging: separate identity/database/storage/keys, test accounts, realistic browser sandbox, no real consequential writes.
Production: managed web hosting, API service, DB/auth, separate queue worker pool and browser isolation, private storage, secrets, alerting and backups. Supabase + Render/Railway or equivalent are possible options; compare region, network restrictions, worker sandbox, egress and price before choosing. Self-hosted VPS cheaper at low use but higher security/ops burden; managed browser provider faster but review policies/retention/cost and strict action control; use adapters to switch. Cloud-hosted computer-use provider optional for low-risk public read workflows only after validation. No home PC or personal VPS dependencies for commercial production.
Capacity example: 1000 active users x 5 tasks/month = 5000 tasks/month; 60 sec average worker time gives ~83 worker-hours, peak concurrency depends on arrival bursts. Measure actual browser minutes, token/image/voice costs, retries, storage, egress, support, free tier, fees and idle capacity. Proposed internal fixed pilot envelope $100–300/mo plus usage, not quotes; set budget alarms/hard caps before any paid API use. Do not assume free subscriptions supply production API credits.
Model: monthly contribution = subscription revenue minus payment fees, inference, browser/voice/search/storage, support, refunds and allocated free-tier costs. Free limit test e.g. 5 verified tasks/month, personal $9.99, family $19.99 all hypotheses; separate expensive task limits, no silent overage. Example 1000 paid at $10 = $10k gross, $3 direct variable cost/paid = $7k before remaining costs; not a forecast. Validate margins and renewal behavior before expanding.

## 11. Rollout and go-to-market
Phase 0: 2–3 weeks interviews and manual concierge; recruit 20–30 adults and 50 real tasks; compare free assistants; landing page/waitlist experiment; price test with transparent nonbinding intent or separately authorized pilot; no user data collection without notice/consent. Gate: recurring task families, majority of tested users can use workflow, several paid pilot commitments (proposed targets: 10 of 30 return, 5 willing to pay; calibrate).
Phase 1: 4–6 weeks small experienced team for public-web MVP; prove isolated browser, cost and verification early; private alpha 20–50 users. Gate: benchmark targets, security tests, user feedback, support workflow and cost measured.
Phase 2: 4–8 weeks extension + Android context, task watch, personal billing; private beta first. Gate: store policy/device review, signed app, disclosure, accessibility, recurring task value; billing tested.
Phase 3: 4–8 weeks family + selected connector writes/consent, iOS supported workflow; paid release after separate security and privacy/terms review. Native clients may require longer. Phase 4 desktop/organization expansion based on revenue and evidence.
Distribution: browser extension/store + native stores + web. Marketing communicates "Find it, handle it, verify it" and specific outcomes, not magical unrestricted capabilities. Start with community/family groups and digital support organizations; measure acquisition costs and referrals. Partner with municipalities or programs only after actual validation. Trademark/domain check before public naming. Payment platform/app store rules, privacy policy, terms, data processor agreements, retention and support obligations require jurisdiction-specific qualified review before launch.

## 12. Risks and mitigations
- OS/store restrictions: cloud first, explicit native capability matrix, policy review, no accessibility misclassification.
- Competition (free agents): test repeat task completion, speed, simplicity, household workflows; pivot if no distinct willingness to pay.
- False completion: independent evidence, unknown status, no proof means partial/blocked.
- Malicious page/prompt injection: untrusted context, external policy, egress restrictions, action limits, approvals.
- Cross-tenant leak: isolation, per-user scoped storage, RBAC/RLS, adversarial tests.
- Browser/site fragility: DOM first, workflow fixtures, graceful fallback, versioned catalog, site terms/rate limitations.
- High cost: budgets, capped loops, model routing, cached public nonpersonal data with expiry.
- Slow response: early progress, parallel independent safe reads, cancellation, no excessive animated UI.
- Duplicate writes: atomic idempotency, provider readback, unknown outcome reconciliation.
- Family privacy: independent profiles and consent; payer no automatic surveillance.
- Accessibility: reduced motion, screen reader/manual tests, accessible alternative to orb.
- Provider outage: timeout, backoff, circuit breaker, partial results, adapter fallback.
- Legal and sensitive data: scope adult public info first, counsel and policy review before sensitive workflows.
- Scope creep: phases and explicit feature flags; no native full-control dependency.

## 13. Proposed repository layout (future, not created)
apps/web/ (routes, companion, result, settings); apps/extension/ (manifest, content scripts, background); apps/android/ (future); apps/ios/ (future)
services/api/ (routers, auth, domain, schemas); services/worker/ (orchestrator, adapters, verifier, policy enforcement)
packages/contracts/ (OpenAPI, generated types); packages/design-system/; infra/ (deployment definitions and isolated environment); migrations/; tests/fixtures/; tests/evals/; docs/ (ADR, privacy, threat-model, runbooks); tasks/ (plan and todo). Start only web/API/worker/contracts; no empty speculative scaffolding.
CI: lint/typecheck, unit/integration, migration test, fixture replay, build, secrets/dependency scan; staging smoke, manual review; versioned feature flags, canary after baseline, rollback application and compatible schema (expand/contract).
Definition of done: acceptance criteria met by evidence, tests/build pass, privacy/security reviewed, accessible UX verified, observability and recovery defined, docs and rollback updated. No deployment without user approval.

## 14. Architecture decisions awaiting approval
A1 Hybrid staged delivery, web/PWA first; alternatives native-first and browser-only.
A2 Modular backend/worker, avoid microservices; choice based on small-team operations.
A3 Read-only public-web MVP; no arbitrary device control or private-account automation.
A4 Policy controller independent from model, confirmation for writes, evidence-based success.
A5 Postgres tasks/outbox/queue initially, durable orchestration upgrade if measured need.
A6 Model/provider agnostic adapter, validate chosen SDK and pricing with official docs before implementation.
A7 Household product after personal workflow validation; no covert access.
A8 Prioritize dark premium orb but choose visual direction after mockups and user testing.
A9 Working name RELAY pending trademark/domain verification.
Open decisions: initial dominant segment (recommend parents/caregivers), acceptable pilot budget, first market/language, visual style, distribution strategy, optional human escalation. User approval of design and plan required before building.

## Sources and evidence boundaries (accessed 2026-12-23)
Google Play AccessibilityService policy: https://support.google.com/googleplay/android-developer/answer/10964491
Android session capture official docs: https://developer.android.com/media/grow/media-projection
Apple runtime security: https://support.apple.com/en-ie/guide/security-pdf/sec15bfe098e/1/web/1
Apple App Intents: https://developer.apple.com/documentation/appintents
Chrome activeTab: https://developer.chrome.com/docs/extensions/develop/concepts/activeTab
OpenAI computer-use API: https://developers.openai.com/api/docs/guides/agents-api/tools/computer-use
OpenAI prompt injection: https://openai.com/safety/prompt-injections/
Gemini agent competitor: https://blog.google/innovation-and-ai/products/gemini-app/new-gemini-live-agent/
Candoo human-support model: https://www.candootech.com/consumer-services-for-caregivers
AARP technology research: https://www.aarp.org/pri/topics/technology/internet-media-devices/aarp-research-insights-technology/
Pew AI research: https://www.pewresearch.org/short-reads/2026/03/12/key-findings-about-how-americans-view-artificial-intelligence/
Prior research and current official policy checks support constraints, not proof of customer demand. Tech stack, estimates, workflow scope, metrics and business model are proposals; no repository, implementation, security tests, load test, trademark search, cost quotes or store approval were completed. See todo.md for work packages and gates.


## Open-source research update — 2026-12-23
The dependency and license intelligence in [OPEN_SOURCE_RESEARCH.md](../docs/OPEN_SOURCE_RESEARCH.md) and the gating checklist in [UPSTREAM_ADOPTION.md](../docs/UPSTREAM_ADOPTION.md) supersede generic tool suggestions. Maintain RELAY-owned interface, policy, task state and evidence receipts. Default P0 candidates: narrow Trafilatura + safe fetch, PGMQ if verified supported, direct provider/Pydantic schemas (optional PydanticAI slim), restricted Playwright only after isolation gate, optional local OCR/pypdf, Promptfoo developer evals, minimized OpenTelemetry. CSS orb first; WXT extension deferred P1. No whole-app fork, LiteLLM integration, broad Browser Use, Playwright MCP runtime or UI-TARS Desktop. Any integration needs upstream commit/license/transitive/SBOM/security/provenance checks, measured reliability/cost, and separate implementation authority. No installation, live execution or paid usage authorized. The final design spec remains the P0 scope authority.

# RELAY — Upstream adoption and implementation handoff
2026-12-23 | Research decisions proposed, implementation not authorized. Read this after the final design specification and before coding.

## Dependency decision table
|Stage|Choose|Do not choose simultaneously|Gate|
|---|---|---|---|
|P0 data/auth|PostgreSQL/Supabase Auth; official examples reference only|Full FastAPI/Vite or chatbot fork|Tenant auth, RLS, consent tests|
|P0 queue|PGMQ if environment supports pinned extension; existing durable queue fallback|DBOS, Temporal, Procrastinate all at once|Lease expiry, replay, cancellation, idempotency, transaction outbox|
|P0 retrieval|Safe fetch + Trafilatura; authorized search adapter|Firecrawl, SearXNG, Crawl4AI as default|Original source integrity, SSRF/DNS/redirect controls, resource and rate limit|
|P0 model|Pydantic schema + direct SDK; PydanticAI slim optional|Broad autonomous agents and LiteLLM|Malformed output, untrusted page injection, no arbitrary tool access|
|P0 optional browser|Playwright Python in restricted separate worker; feature flag false initially|Browser Use agent loops, raw Playwright MCP, UI-TARS|Network, namespace/sandbox, no unknown mutations, cancellation, read-only test|
|P0 optional extraction|Tesseract.js pinned locally or server Tesseract, pypdf only if required, preview; Presidio optional|GPU model fleet by default|Device resource budget, redaction misses, exact fact/date accuracy|
|P0 interface|Original React/CSS orb and task screens|Complete chatbot UI fork|Accessible 320–1440px and reduced motion; optional Rive asset/runtime license|
|P0 verification|pytest/fixture suite + Promptfoo supplemental evals, AgentDojo ideas|Treat LLM judge as only oracle|100 supported tasks + adversarial suite, zero false verified in test suite|
|P0 observability|OpenTelemetry, sanitized allowlisted attributes|Langfuse + full telemetry duplication|No prompts/screens/PII/secrets in logs|
|P1 browser extension|WXT, temporary activeTab, preview and explicit scope|Broad host permissions or private browser import|Device/accessibility/privacy/store compliance|
|P1+ voice/native|PTT/text fallback, whisper.cpp spike only if needed; supported share targets|Full-duplex LiveKit before need; arbitrary phone automation|Model/SDK terms, no recording without consent|
|P2+ broader platform|Separate product authorization|Native full controller|Policy, consent, real device tests, user value|

## Adopt only after implementation authorization
No command here is an order to install now. Discovery commands are conceptual: /stackaudit /contract-first /threatmodel /tdd /evidencemap /benchmark /verification. Use actual available CLI/scripts only after repository inspection and approval. No package installs, forks, copying source, deploying, credentials, subscriptions, spending or production changes in this research operation. Validate exact versions and licenses independently. Public repository visibility does not imply project source license. Keep original RELAY identity, code and product design.

## Proposed adapters and future file map (do not scaffold until approval)
services/worker/adapters/{search,fetch,extract,browser,ocr,document}; services/api/{policy,task,receipt,auth}; services/worker/{orchestrator,verification}; packages/contracts/; tests/fixtures/{web,security,ocr}; tests/evals/; docs/adr/ and docs/dependencies/; apps/web/ and P1 apps/extension/. Names are proposals, not existing files. Typed ToolRequest(taskId, scope, input, budget, cancellationToken) -> ToolResult(status, outputs, evidence, usage, failureCode). Browser model suggestions translated into validated tool requests by non-model controller. Network resolution checked at connection and each redirect; sandbox/effective egress deny independently. No free-form script commands. Return partial instead of guessing; evidence tied to success predicate, not model confidence.
Protect task scope and external site terms. No cross-tenant storage, no browser auth/cookies, no raw user screenshots or prompts in CI/telemetry. Use synthetic fixtures. Separate API from browser environment; no internal DB credentials in worker. Re-check approvals and revocation immediately before dispatch.
 
## Verification record template per dependency
Upstream link | exact package/tag/SHA/digest | license/NOTICE and transitive/model terms | last maintained release | verified advisories/provenance | integration adapter | offline baseline/alternative | tests including errors | time/cost/accuracy metrics | security gate | owner/upgrade/rollback | decision/approval and date.
No proof = not adopted. Failed candidate remains disabled/removable. Add lockfiles and SBOM only during authorized implementation. Pin and review dependency upgrades, don't rely on mutable tags.

## Handoff sequence
Read README then docs/RELAY_Final_Design_Specification.md, docs/OPEN_SOURCE_RESEARCH.md, this document, tasks/plan.md, tasks/todo.md, docs/RELAY_Master_Engineering_Prompt.md. P0 spec governs scope; this record governs dependency candidates and additional validation gates. Research does not approve implementation. First agent task: read-only repository/tool and license/provenance audit, identify feasibility blockers, propose small vertical work units; stop for explicit implementation authorization. After authorization execute smallest vertical slice and report observable evidence. Existing placeholder CI (tests-ok) is not proof of tests, implementation or security; replace it with real fixture/test jobs only when coding authorized. No unchecked boxes represented as done.

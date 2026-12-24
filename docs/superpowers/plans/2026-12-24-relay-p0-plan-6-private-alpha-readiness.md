# RELAY Plan 6: private alpha readiness

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans, test-driven (RED then GREEN), one isolated branch `plan-6/private-alpha-readiness`.

**Goal:** Take the merged P0 stack from "all fixtures" to a stack that can run in a real environment: staging brought up and smoke-tested in CI, hosted JWT verification against a real issuer, real model and search providers behind flags using free tiers, and a held-out benchmark that can run live once keys exist.

**Architecture:** No new dependencies. Providers are thin httpx adapters implementing the existing `ModelProvider` / `SearchProvider` protocols, selected by Settings, defaulting to mock/fixture. Secrets are `SecretStr` read from env only; nothing live runs in CI unless the matching GitHub secret exists. Staging is the existing compose file, brought up for real in a CI job.

**Spec:** docs/RELAY_Final_Design_Specification.md §10 (acceptance gate: isolated staging, live benchmark 30/25/25/20, ≥90 % / ≥95 % / zero false VERIFIED), tasks/todo.md U03, U04, U07, U08.

## Global Constraints
- `RELAY_BROWSER_ENABLED` stays off; browser image unchanged.
- No paid calls: Gemini free tier and Tavily free tier only, keys supplied by the owner as GitHub secrets. CI jobs that need a secret are skipped, not failed, when it is absent.
- No page text, objectives, prompts, model responses or tokens in logs. `MalformedOutput.raw` stays out of events.
- Keep `STOP_CODES`, state machine, API contracts and RLS unchanged.
- Python line length 100, ruff + mypy strict clean, unit suite green locally; integration/staging/e2e green in CI.

## Audit findings this plan fixes
- A1 compose sets `RELAY_ENVIRONMENT=staging`; Settings allows only dev/test/prod → every staging container exits at boot.
- A2 compose forwards no JWT settings to `api` → no token verifies in staging.
- A3 Supabase access tokens carry `role: "authenticated"` and `aud: "authenticated"`; RELAY rejects unknown roles → every hosted login would be 401.
- A4 `build_deps` hard-fails on any provider other than mock/fixture; no live path exists.
- A5 held-out benchmark has no live mode and no public case set.

## Review Focus
1. An empty `RELAY_JWT_JWKS_URL=` in a .env must read as unset, not as a JWKS client pointed at "".
2. A Gemini response whose JSON validates but whose claim excerpts are not on the page must yield no claims (verifier grounding), never a VERIFIED receipt.
3. A Tavily result on a private or disallowed host must still pass through `UrlPolicy` (the search adapter returns URLs only; the fetch path denies).
4. Provider HTTP errors (429, 5xx, timeout) must degrade to MalformedOutput / empty candidates, never raise out of the orchestrator step.
5. The live benchmark must report its denominator and PARTIAL/BLOCKED counts, never drop cases.

---

### Task 1: Staging settings and compose (A1, A2)
**Files:** Modify `services/api/relay_api/settings.py`, `deploy/staging/compose.yml`, `deploy/staging/.env.example`; Test `tests/unit/test_settings_staging.py`.
**Produces:** `Settings.environment: Literal["dev","test","staging","prod"]`; `env_ignore_empty=True`; validator: staging and prod need a JWKS URL or (staging only) a dev PEM.
- [ ] RED: `test_staging_is_a_valid_environment_with_a_dev_key`, `test_staging_without_any_key_is_refused`, `test_empty_env_value_reads_as_unset`, `test_compose_forwards_jwt_settings_to_the_api` (text assert on compose.yml api block).
- [ ] GREEN, ruff, mypy, unit suite, commit.

### Task 2: Staging bring-up in CI
**Files:** Modify `.github/workflows/ci.yml` (`staging` job), Create `scripts/staging_smoke.py`.
**Produces:** job builds both images, `docker compose up -d --wait`, exports a dev PEM via `scripts/dev_token.py`, runs `staging_smoke.py` (health, create task, poll to a terminal state, events ≥ 1, cancel path, logs contain no objective text), `down -v`. Unit test for the smoke script's log-leak check.
- [ ] Push job first (RED expected on A1 until Task 1 lands in the same push; the job proves the fix). Commit.

### Task 3: Hosted issuer (A3)
**Files:** Modify `services/api/relay_api/auth.py`, `settings.py`; Create `scripts/hosted_auth_check.py`; Test `tests/unit/test_auth.py`.
**Produces:** `Settings.jwt_role_claim: str = "role"` (dotted path); `_claim_path(claims, path) -> Any`; missing claim → "user"; unknown value → 401 InvalidRole (unchanged). Script: anonymous sign-in against `$SUPABASE_URL/auth/v1/signup` with the publishable key, verify with `TokenVerifier` through JWKS, assert role user, assert a tampered token and an HS256 token fail. CI job `hosted-auth` runs only when `secrets.RELAY_SUPABASE_URL` is set.
- [ ] RED: `test_supabase_shaped_token_is_accepted_with_a_role_claim_path` (aud authenticated, role authenticated, app_metadata.relay_role absent → user; set to admin → admin).
- [ ] GREEN, commit.

### Task 4: Gemini model provider (A4)
**Files:** Create `services/worker/relay_worker/providers/gemini.py`; Test `tests/unit/test_gemini_provider.py`.
**Produces:** `class GeminiModelProvider: __init__(self, api_key: str, model: str, *, cost_cents: int = 1, transport: httpx.AsyncBaseTransport | None = None)`; implements `propose_intent`, `extract_claims`, `estimate_cost_cents`. POST `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`, header `x-goog-api-key`, `generationConfig.responseMimeType=application/json` + `responseSchema` derived from `Intent` / `list[ClaimDraft]` (OBJECT/STRING/ARRAY subset). Page text goes in a fenced data block after an instruction to extract only. Any HTTP error, bad JSON or validation error → `MalformedOutput` / `[]`.
- [ ] RED (MockTransport): request carries key header and schema, never the key in the URL; intent parsed; malformed → MalformedOutput; 429 → MalformedOutput; extract_claims drops claims whose excerpt is not in the text; 500 → [].
- [ ] GREEN, commit.

### Task 5: Tavily search provider (A4)
**Files:** Create `services/worker/relay_worker/providers/tavily.py`; Test `tests/unit/test_tavily_provider.py`.
**Produces:** `class TavilySearchProvider: __init__(self, api_key: str, *, max_results: int = 5, transport=None)`; `candidates(objective, intent) -> list[str]`: POST `https://api.tavily.com/search` Bearer key, body `{query, max_results, include_domains?}`; returns http(s) URLs in order, deduplicated; errors → [].
- [ ] RED: body shape and bearer header; include_domains from `intent.allowed_origins`; dedupe; non-http dropped; 500 → [].
- [ ] GREEN, commit.

### Task 6: Provider selection and live smoke
**Files:** Modify `settings.py`, `services/worker/relay_worker/main.py`; Create `scripts/provider_smoke.py`; Modify `.github/workflows/ci.yml` (`providers-live` job, secret-gated); Test `tests/unit/test_build_deps.py`.
**Produces:** `model_provider: Literal["mock","gemini"]`, `search_provider: Literal["fixture","tavily"]`, `gemini_api_key: SecretStr | None`, `gemini_model: str = "gemini-2.5-flash-lite"`, `tavily_api_key: SecretStr | None`, `model_cost_cents: int = 1`. `build_deps` wires them; a live provider without its key raises at startup.
- [ ] RED: build_deps picks Gemini/Tavily; missing key raises; defaults unchanged.
- [ ] GREEN, commit.

### Task 7: Held-out benchmark live mode (A5)
**Files:** Modify `scripts/benchmark.py`, `services/worker/relay_worker/benchmark.py`; Create `benchmark/heldout.json`, `benchmark/README.md`; Test `tests/unit/test_benchmark_scoring.py`.
**Produces:** `--live` flag: no fixture host map, real fetch and the configured providers; case fields `objective`, `task_type`, `context_url?`, `as_of`, `expect`; summary adds denominator and per-status counts. `heldout.json` seed tranche authored against public pages whose facts were read today, with `as_of`, documented mix target 30/25/25/20 and remaining count.
- [ ] RED: summary includes `denominator` and PARTIAL/BLOCKED counts; live mode refuses fixture hosts.
- [ ] GREEN, commit.

### Task 8: Handoff, evidence, review
**Files:** Create `docs/HANDOFF.md`, `docs/evidence/plan6/REPORT.md`; Modify `tasks/todo.md`, `README.md`, `docs/RUNBOOK.md`.
- [ ] Final whole-branch review (fresh reviewer), fix pass, CI green, PR for owner approval.

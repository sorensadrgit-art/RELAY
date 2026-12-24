# RELAY handoff and state

Durable state for whoever picks RELAY up next: what exists, what is proven, what is blocked
and on whom. Updated at the end of every plan. Evidence reports per plan live in
`docs/evidence/plan*/REPORT.md`; the roadmap and release gates in `tasks/todo.md`; the
operator's view in `docs/RUNBOOK.md`.

## Ownership and rules

- Single engineering owner: the Claude Code session acting for the repository owner. No
  other implementation agent (Hermes, Factory) touches the code.
- Every change lands through a `plan-*/...` branch, test-first (RED then GREEN), with an
  independent whole-branch review before the PR. Merges to `main` need the owner's explicit
  approval; the `main` ruleset also requires the `tests-ok` check and every review thread
  resolved (the Codex bot comments on every PR).
- Off by default and unchanged: `RELAY_BROWSER_ENABLED` (browser path), live providers
  (mock model, fixture search), paid calls (none), telemetry export (`none`).
- Never in logs, spans or prompts: secrets, objectives, page text, URL paths, claim values.

## State of `main`

`main` carries Plans 1–5 and the deferred-minors batch (PRs #4, #6, #7+#8, #9+#11,
#12+#13, #14+#15). P0 code scope is complete: public read-only concierge (FIND, NAVIGATE,
COMPARE, EXTRACT) with receipts, clarifications, idempotent intake, RLS, kill switches,
OTel with an attribute allowlist, fixture benchmark, backup drill, hardened staging compose.

## Plan 6: private alpha readiness (branch `plan-6/private-alpha-readiness`)

| milestone | state | evidence |
|---|---|---|
| Staging brought up in CI (both images built, migrate, api, worker) and smoke-tested: health, task to a terminal state, events, receipt, cancel, 401, no objective or page text in container logs | done, runs on every push | `staging` job; `scripts/staging_smoke.py` |
| Hosted JWT issuer verification (Supabase): role from a configurable claim path, anonymous sign-in token verified through the JWKS, tamper and HS256 rejected | code and script done; live check **waits for secrets** | `hosted-auth` job (skips until `RELAY_SUPABASE_URL`, `RELAY_SUPABASE_PUBLISHABLE_KEY` exist); `scripts/hosted_auth_check.py` |
| Free-tier live providers: Gemini (schema-constrained, grounded claims) and Tavily (URLs only, UrlPolicy still applies) behind `RELAY_MODEL_PROVIDER` / `RELAY_SEARCH_PROVIDER`, keys as `SecretStr` | adapters done, unit-tested against mock transports; live smoke **waits for keys** | `providers-live` job (skips until `RELAY_GEMINI_API_KEY`, `RELAY_TAVILY_API_KEY` exist); `scripts/provider_smoke.py` |
| Held-out public benchmark: complete at 100 cases, the 30/25/25/20 mix (FIND 30, NAVIGATE 25, COMPARE 25, EXTRACT 20) with facts read from public pages on 2026-12-24 using the worker's own fetcher and extractor; `--live` harness mode reporting statuses and the full 100-case denominator | set and harness done; live run **waits for keys** | `benchmark/heldout.json`, `benchmark/README.md`; live step in the `providers-live` job, `heldout` artifact |

## Blocked on the owner (nothing here costs money on the free tiers)

1. **Supabase project for RELAY auth.** Create one (free plan allows a second project; the
   existing `ironvane` project is another product) with anonymous sign-ins enabled and
   asymmetric JWT signing keys (ES256/RS256; RELAY rejects HS256). Then add repository
   secrets `RELAY_SUPABASE_URL` (`https://<ref>.supabase.co`) and
   `RELAY_SUPABASE_PUBLISHABLE_KEY`. The `hosted-auth` job runs on the next push. For staging,
   set `RELAY_JWT_ISSUER=https://<ref>.supabase.co/auth/v1`, `RELAY_JWT_AUDIENCE=authenticated`,
   `RELAY_JWT_JWKS_URL=<issuer>/.well-known/jwks.json`, `RELAY_JWT_ROLE_CLAIM=app_metadata.relay_role`.
   Grant admin by setting `app_metadata.relay_role = "admin"` on a user; absent means `user`.
2. **Provider keys.** A Gemini key (Google AI Studio free tier) and a Tavily key (free plan,
   1,000 credits a month) as repository secrets `RELAY_GEMINI_API_KEY`, `RELAY_TAVILY_API_KEY`.
   The Gemini key must come from an AI Studio project with **no billing account linked**: a key
   under a Paid Tier (prepay) account with a zero balance fails every call with
   `402 RESOURCE_EXHAUSTED` (seen on the 2026-12-24 live runs), and nothing on the free tier is
   reachable through it. The smoke prints that status word when it happens.
   The `providers-live` smoke and the held-out live benchmark run on the next push. Both
   adapters are rate-limit tolerant (a 429 degrades to MalformedOutput or no candidates).
   Live steps never block a merge (continue-on-error); read their logs and the `heldout`
   artifact. Each run spends about 21 Tavily credits and 60 to 90 Gemini free-tier calls.
3. **A persistent staging host** if staging should outlive a CI run (the compose stack binds
   the API to 127.0.0.1; a TLS reverse proxy is the host's job). Not needed for CI evidence.
4. **Spend.** Nothing paid is wired. A paid tier for either provider is a separate decision.

## Private alpha acceptance (spec §10) at a glance

| gate | now |
|---|---|
| unit / integration / browser / web / e2e / staging green | `tests-ok` required check, green on every push |
| zero false VERIFIED | fixture set 0/13, hard gate; held-out live run pending keys (a live false VERIFIED fails its step with an error annotation, non-blocking; the set is complete, so promoting the step to a hard gate is an owner decision after the first live run) |
| ≥ 90 % correct held-out, ≥ 95 % claim correctness | set complete at 100 cases at the target mix; measurement pending keys; reported with denominator |
| latency p50 ≤ 15 s, p95 ≤ 60 s | fixture and e2e gates green; live latency pending keys |
| progress event ≤ 2 s, stop ack ≤ 2 s | e2e gates green |
| isolated staging | brought up and smoked in CI every push; persistent host pending owner |
| backup/restore drill | green every push |
| runbook, kill switches | present; kill switches tested |
| hosted auth against a real issuer | script and job ready; pending Supabase secrets |
| independent review of high-risk changes | per plan, recorded in each evidence report |
| human approval before deploy | required; nothing deployed |

## Working on this repository

- Workstation has no Docker, Postgres or psql: integration, staging, browser, e2e, benchmark
  runs and the backup drill are CI-only. Unit tests, ruff, mypy and web vitest run locally.
- Commands: `uv run pytest tests/unit -q`, `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy`; web: `npm --prefix apps/web test`.
- CI triggers on pushes to `main` and `plan-*/**` branches and on pull requests. Poll a run:
  `curl -s "https://api.github.com/repos/sorensadrgit-art/RELAY/actions/runs?branch=<branch>&per_page=1"`.
- Lesson from Plans 3–5: a pushed plan branch tends to get squash-merged mid-run. Recover by
  cutting a new branch from `main` and cherry-picking; never force-push.
- Per-plan execution ledger (rulings, deferred minors) is git-ignored under
  `.superpowers/sdd/<plan>/progress.md`; the evidence report copies every ruling.

## Next after Plan 6 merges

1. Owner adds the four repository secrets above (GitHub: Settings, Secrets and variables,
   Actions, New repository secret; names exactly `RELAY_SUPABASE_URL`,
   `RELAY_SUPABASE_PUBLISHABLE_KEY`, `RELAY_GEMINI_API_KEY`, `RELAY_TAVILY_API_KEY`). Adding a
   secret starts nothing: open Actions, the latest `main` run, Re-run all jobs (or push). Then
   read the `hosted-auth` and `providers-live` job logs and download the `heldout` artifact
   (`heldout.md`). The session fixes what the live run shows.
2. `benchmark/heldout.json` is complete at 100 cases (PRs #19 to #22); the four Plan 6 deferred
   minors are fixed (PR #23).
3. Only then consider the 90 % gate binding and a persistent staging host with TLS.

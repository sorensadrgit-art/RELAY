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

`main` is `fd2c292` (2026-12-24) and carries Plans 1–6 plus the deferred-minors batches (PRs
#4, #6, #7+#8, #9+#11, #12+#13, #14+#15, #16+#18, #19 to #26); CI run 51639883330 is green.
P0 code scope is complete: public read-only concierge (FIND, NAVIGATE, COMPARE, EXTRACT) with
receipts, clarifications, idempotent intake, RLS, kill switches, OTel with an attribute
allowlist, fixture benchmark, backup drill, hardened staging compose.

## Plan 6: private alpha readiness (merged)

| milestone | state | evidence |
|---|---|---|
| Staging brought up in CI (both images built, migrate, api, worker) and smoke-tested: health, task to a terminal state, events, receipt, cancel, 401, no objective or page text in container logs | done, runs on every push | `staging` job; `scripts/staging_smoke.py` |
| Hosted JWT issuer verification (Supabase): role from a configurable claim path, anonymous sign-in token verified through the JWKS, tamper and HS256 rejected | **verified live** against the RELAY Supabase project (ES256; run 51639883330, every check `ok` in the log) | `hosted-auth` job; `scripts/hosted_auth_check.py` |
| Free-tier live providers: Gemini (schema-constrained, grounded claims) and Tavily (URLs only, UrlPolicy still applies) behind `RELAY_MODEL_PROVIDER` / `RELAY_SEARCH_PROVIDER`, keys as `SecretStr` | Tavily **verified live** (5 results); Gemini **blocked**: all six live runs on `gemini-3.5-flash-lite` (latest: 51683707300, 2026-12-24, with the retry and pacing code) got `402 RESOURCE_EXHAUSTED`, so that model has never answered with our schema | `providers-live` job; `scripts/provider_smoke.py` |
| Held-out public benchmark: complete at 100 cases, the 30/25/25/20 mix (FIND 30, NAVIGATE 25, COMPARE 25, EXTRACT 20) with facts read from public pages on 2026-12-24 using the worker's own fetcher and extractor; `--live` harness mode reporting statuses and the full 100-case denominator | set and harness done; all seven live runs scored **0/100**: the first on a retired model, the other six BLOCKED 100 by the Gemini 402. That measures the key, not quality | `benchmark/heldout.json`, `benchmark/README.md`; live step in the `providers-live` job, `heldout` artifact |

## Blocked on the owner (nothing here costs money on the free tiers)

1. **A Gemini key that is not under a billing account.** The current one sits under a prepay
   account with a zero balance, which fails every call with `402 RESOURCE_EXHAUSTED`. Either
   create a key in an AI Studio project with **no billing account linked** and update the
   `RELAY_GEMINI_API_KEY` secret, or unlink billing from the current project (Google's billing
   page says that returns it to the free tier; it affects everything else in that project).
   On the free tier Google may use prompts to improve its products.
2. **The free-tier limits of that project**, read from <https://aistudio.google.com/rate-limit>
   for `gemini-3.5-flash-lite` (the public docs we could read give no numbers): requests per
   minute, tokens per minute and requests per day. Set `--rpm` in the `providers-live` step
   below the per-minute limit; the `10` there is an assumption. A daily limit under the
   per-run estimate below cannot finish a run.
3. **A persistent staging host** if staging should outlive a CI run (the compose stack binds
   the API to 127.0.0.1; a TLS reverse proxy is the host's job). Not needed for CI evidence.
4. **Spend.** Nothing paid is wired. A paid tier for either provider is a separate decision.

Already set up: the Supabase project (free plan, anonymous sign-ins on, ES256) and all four
repository secrets. For staging, set `RELAY_JWT_ISSUER=https://<ref>.supabase.co/auth/v1`,
`RELAY_JWT_AUDIENCE=authenticated`, `RELAY_JWT_JWKS_URL=<issuer>/.well-known/jwks.json`,
`RELAY_JWT_ROLE_CLAIM=app_metadata.relay_role`. Grant admin by setting
`app_metadata.relay_role = "admin"` on a user; absent means `user`.

## What one live run costs (estimates, not measurements)

No run has got past the first model call yet, so these are derived from the code and the set.
The older "21 Tavily credits, 60 to 90 Gemini calls" was for the first 21-case tranche.

| provider | estimate per run | assumptions |
|---|---|---|
| Tavily | ~81 credits | one basic search (1 credit) for each of the 80 cases without a `context_url`, plus one in the smoke. Up to 101 if the model classifies every EXTRACT case as another type. About 12 runs in the 1,000 monthly credits |
| Gemini | ~100 to 360 requests | one intent call per case is the floor (100). Ceiling: 80 searched cases x (1 intent + 3 pages) + 20 EXTRACT x (1 + 1) = 360, if every page is fetched (400 if EXTRACT cases are misclassified). Excludes 2 smoke calls and retries (a 429 or 5xx adds up to 2 requests to a call) |

Every pull request event, and every push to `main` or `plan-*/**`, is a live run when the
secrets are set; a `plan-*/**` branch with an open PR runs twice per push.

## How a live run behaves

- **Rate limits.** `--rpm` waits between cases so model calls average at most that rate; the
  wait is outside the task, so it does not count as latency. Inside a task a 429 or 5xx is
  retried twice (about 1 s, then 2 s), and that wait does count. One call, retries included,
  is cut off after 20 s so it stays inside the 30 s job lease. 402 and other 4xx are not
  retried. Requests are paced, tokens per minute are not.
- **A failed provider call is named.** The per-case line and the `provider failures:` line of
  the report give the status and how many cases it touched. If that line is present, the score
  includes provider trouble and is not a clean quality measurement.
- **Time.** The report used to be written only at the end, so hitting the 40-minute job limit
  lost everything. It is now rewritten after every case; no case starts after 35 minutes, the
  step stops at 37, and the artifact is uploaded in any case. An unfinished report starts with
  `INCOMPLETE` and cannot satisfy a gate. At 10 requests a minute the 360-request ceiling
  needs 36 minutes, so a worst-case run would end incomplete: raise `--rpm` if the key allows
  it, or raise all three limits together.
- **A contradicting claim fails its case** (owner decision, 2026-12-24), even when the right
  value is confirmed too; on a VERIFIED receipt it is a false VERIFIED. A claim contradicts a
  known fact when its name points at exactly that fact and the value differs. For prices,
  dates, phones and links a more or less specific name counts (`adult_ticket_price` against
  `adult_fee`); free text needs the same words. A price for something narrower can therefore be
  flagged wrongly, so read the case's line before acting on a false VERIFIED.
- **Claim correctness (the 95 % gate)** was never measured before; the report now has a
  `claim correctness: x/y judged claims` line, judged by the same rule. Claims that match no
  single known fact are only counted. Whether that is what spec §10 means by "material source
  claim correctness" is an owner decision.
- **`responseSchema` is deprecated** in Google's `generateContent` reference in favour of
  `generationConfig.responseFormat.text` (`mimeType: APPLICATION_JSON` plus JSON Schema, so
  lowercase types and no `nullable`). Read 2026-12-24: no removal date found, the old form is
  still documented, and the model page lists structured output as supported. Not switched:
  whether this model accepts either form can only be shown by a live call. If the smoke
  prints `http 400 INVALID_ARGUMENT` with a working key, switch then.

## Private alpha acceptance (spec §10) at a glance

| gate | now |
|---|---|
| unit / integration / browser / web / e2e / staging green | `tests-ok` required check, green on every push |
| zero false VERIFIED | fixture set 0/13, hard gate; held-out: 0 on live runs where no case got past the first model call, which proves nothing. Needs a working Gemini key (a live false VERIFIED fails its step with an error annotation, non-blocking; promoting it to a hard gate is an owner decision after the first real score) |
| ≥ 90 % correct held-out, ≥ 95 % claim correctness | **neither is measured yet.** Set complete at 100 cases; both are reported with denominators once Gemini answers (see "How a live run behaves" for what the claim figure covers) |
| latency p50 ≤ 15 s, p95 ≤ 60 s | fixture and e2e gates green; live latency not measured (the 0.14 s p50 in the last report is the 402 coming back) |
| progress event ≤ 2 s, stop ack ≤ 2 s | e2e gates green |
| isolated staging | brought up and smoked in CI every push; persistent host pending owner |
| backup/restore drill | green every push |
| runbook, kill switches | present; kill switches tested |
| hosted auth against a real issuer | verified live, run 51639883330 |
| independent review of high-risk changes | per plan, recorded in each evidence report |
| human approval before deploy | required; nothing deployed |

## Working on this repository

- Workstation has no Docker, Postgres or psql: integration, staging, browser, e2e, benchmark
  runs and the backup drill are CI-only. Unit tests, ruff, mypy and web vitest run locally.
- Commands: `uv run pytest tests/unit -q`, `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy`; web: `npm --prefix apps/web test`.
- CI triggers on pushes to `main` and `plan-*/**` branches and on pull requests, whatever the
  branch name. Poll a run:
  `curl -s "https://api.github.com/repos/sorensadrgit-art/RELAY/actions/runs?branch=<branch>&per_page=1"`.
- Lesson from Plans 3–5: a pushed plan branch tends to get squash-merged mid-run. Recover by
  cutting a new branch from `main` and cherry-picking; never force-push.
- Per-plan execution ledger (rulings, deferred minors) is git-ignored under
  `.superpowers/sdd/<plan>/progress.md`; the evidence report copies every ruling.

## Next

1. Owner: the Gemini key and its limits (items 1 and 2 above). Changing a secret starts
   nothing.
2. With the owner's go, one live run: merging or opening a PR starts one, or re-run a `main`
   run (a re-run uses that run's own commit, so run 51639883330 would not have the pacing
   fix). Read the `providers-live` log and the `heldout` artifact, not the green check: the
   live steps are continue-on-error.
3. Fix what it shows, test-first. Only then decide on the hard 90 % gate and a persistent
   staging host with TLS.

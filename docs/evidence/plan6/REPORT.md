# Plan 6 evidence: private alpha readiness

Branch `plan-6/private-alpha-readiness`, cut from `main` 698612a. Plan: [2026-12-24-relay-p0-plan-6-private-alpha-readiness.md](../../superpowers/plans/2026-12-24-relay-p0-plan-6-private-alpha-readiness.md). Durable state and owner blockers: [HANDOFF.md](../../HANDOFF.md).

## 1. Test suite (CI, Ubuntu, Python 3.13, Postgres 17, Docker)

Task 7 head c32d2b1: run [51576782809](https://github.com/sorensadrgit-art/RELAY/actions/runs/51576782809) (unit 290). Review fix pass head 32a360a: run [51578126286](https://github.com/sorensadrgit-art/RELAY/actions/runs/51578126286) (unit 294, every other count unchanged). Counts below are from the fix-pass run.

| job | what changed | count | result |
|---|---|---|---|
| unit | staging settings, smoke leak check, role claim path, Gemini (8) and Tavily (4) adapters, build_deps wiring (3), scoring + held-out set (5) | 294 | green |
| integration | unchanged tests; fixture benchmark, adversarial inventory, backup drill; live held-out step skipped (no provider secrets) | 137 | green |
| staging | **new**: builds api, worker and migrate images, `docker compose up -d --build`, health, `scripts/staging_smoke.py http` (task to a terminal state, events, receipt, cancel 202, 401), `logs` leak check, `down -v` | 1 stack; smoke task ended BLOCKED (mock model, no fixture web inside the container, so public fetches find no grounded claims) | green |
| hosted-auth | **new**, skipped with a notice: `RELAY_SUPABASE_URL` secret absent | 0 | green (skip) |
| providers-live | **new**, skipped with a notice: provider key secrets absent | 0 | green (skip) |
| browser, web, e2e, lint, typecheck, audit | unchanged | 11, 74, 7 | green |

Local: unit 294 green, ruff and mypy clean. Integration, staging, browser and e2e are CI-only (no Postgres or Docker on the workstation).

## 2. Milestones against the private-alpha directive

| milestone | delivered | verified by | still open |
|---|---|---|---|
| Staging with Docker | compose stack brought up in CI on every push and smoke-tested end to end | `staging` job green (first run exposed the worker exiting at boot; fixed, see §4) | persistent host and TLS proxy (owner) |
| Real hosted JWT issuer test | `RELAY_JWT_ROLE_CLAIM` dotted path; Supabase-shaped token accepted with role user, admin via `app_metadata.relay_role`, unknown role 401; `scripts/hosted_auth_check.py` (anonymous sign-in, JWKS verify, tamper + HS256 rejected) | unit test; script exercised only against the unit-level verifier, **not against a live issuer** | Supabase project + 2 secrets (owner) |
| Free-tier AI and search providers | `GeminiModelProvider` (response schema, delimited untrusted page text, grounding, 429/5xx/bad JSON → MalformedOutput or no claims, key in header), `TavilySearchProvider` (https URLs only, include_domains from allowed origins, errors → no candidates); selected by settings, keys `SecretStr`, refuse to start without a key | 12 adapter unit tests on `httpx.MockTransport`, 3 wiring tests; **no live call made** | 2 key secrets (owner); then `providers-live` runs |
| Held-out benchmark | `benchmark/heldout.json`: 21 cases (FIND 8, NAVIGATE 5, COMPARE 3, EXTRACT 5), every fact read from a public page fetched 2026-12-24 with sources recorded; `--live` harness mode; statuses and 21/100 denominator in the summary | shape test, harness tests; fixture benchmark unchanged and green | live run needs the same 2 secrets; set is 21 of 100 |

## 3. What landed (commits in order)

7c1b0e0 Task 1 staging settings + compose JWT env · db40c13 Task 2 staging bring-up and smoke · e5646b4 Task 3 role claim path + live issuer check · f4615a2 Task 4 Gemini · 53ea63a Task 5 Tavily · 96a2a15 Task 6 provider selection, live smoke, staging fix · 5b2afd9 Task 7 held-out set and live mode · c32d2b1 workflow indentation fix · 32a360a review fix pass (four Important findings)

## 4. Rulings I made (ledger order)

1. Absent role claim defaults to `user`, unknown value still 401. Hosted issuers set the claim only for admins. Cost if wrong: a misconfigured claim path yields user, never admin.
2. Staging CI run 51574052857 failed: the worker exited at boot because the Task 1 validator required a JWT key in the shared `Settings`. Moved the check into the API's `TokenVerifier`; the worker never verifies tokens. Cost if wrong: a prod worker starts without a JWKS URL it never needed.
3. Live benchmark cases accept VERIFIED or PARTIAL when the facts match: the model picks the success predicate, so status alone is not a correctness signal; a wrong fact under VERIFIED is still a false VERIFIED. Cost if wrong: a PARTIAL that should have been VERIFIED goes unnoticed.
4. The live run fails CI only on a false VERIFIED until the set reaches the 30/25/25/20 mix; a 21-case tranche cannot carry a 90 % gate honestly. Cost if wrong: a correctness regression is reported, not blocking, until the set is complete.
5. Gemini cost reserve is a flat `RELAY_MODEL_COST_CENTS` (default 1) per call so the budget gate keeps working on a free tier. Cost if wrong: the ledger over- or under-counts until a paid tier makes token-based costing worth building.
6. Secret-gated jobs skip their steps with a notice instead of failing when the owner has not set the secrets, so `tests-ok` still aggregates a success. Cost if wrong: a green check while the live evidence is absent; the handoff names the gap.
7. Live steps (`hosted-auth`, provider smoke, live benchmark) are `continue-on-error`: a Gemini 429, a Tavily outage or Supabase downtime must not turn a merge red for reasons unrelated to the diff. A live false VERIFIED still fails its step and raises an error annotation. Cost if wrong: a live regression is loud but not blocking until the held-out set reaches the target mix and the gate is made hard.
8. False VERIFIED on the live set means a confirmed fact that contradicts the expected one (by name, or by normalized value under another name). A fact the model never confirmed is incorrect, not false. Cost if wrong: a VERIFIED receipt that answers a different question than asked scores incorrect rather than false VERIFIED.
9. Reviewer's declined-to-judge items, ruled: objective and page text go to Gemini and Tavily by design (spec allows capped public search; `MalformedOutput.raw` is never persisted or logged) — stands. Cost reserve is charged once per task after intent, extraction calls unreserved — stands as pre-existing budget design; the "per call" wording in the settings comment is a deferred minor. Gemini per-minute free-tier limits on ~60–90 calls per live run — stands; degraded calls yield PARTIAL/BLOCKED noise, visible in the artifact, not a red build. Tavily credits (~21 per live run, 1,000 a month) — stands for the alpha; HANDOFF names the spend per run. Staging failure-path step prints a 40-line log tail into public annotations only after the leak check has already run — stands (pre-existing pattern, leak check runs first). heldout.json facts not re-verified by the reviewer — stands; `as_of` and `sources` are recorded per case for anyone to re-check.

## 5. Independent review and fix pass

Fresh reviewer (most capable model) on `698612a..c32d2b1` with the plan's Review Focus and the ledger rulings. All five Review Focus items hold (empty JWKS env reads unset; off-page excerpts yield no claims and page text cannot change `task_type`; Tavily URLs still pass `UrlPolicy`; provider errors degrade without raising, one `KeyError` edge noted as a minor; live summary reports denominator and statuses). Ledger rulings judged sound except Task 7's status ruling, graded incomplete because field naming and text phrasing are also model-chosen; fixed below.

| # | finding (reviewer grade, my grade) | fix | proof |
|---|---|---|---|
| 1 | Live scoring flagged a correct VERIFIED receipt as false VERIFIED when the model named the field differently or phrased free text differently; the only hard gate would fire on correct answers (Important, Important) | match by normalized value under any field name when the expected name is missing; free text matches on containment; only a contradicting fact under VERIFIED is false | 3 scoring tests RED→GREEN, suite 294/294 |
| 2 | Live benchmark inside the 10-minute `integration` job; 21 cases × 90 s deadline can exceed it (Important, Important) | moved to `providers-live` with its own Postgres service and a 40-minute budget; `heldout` artifact | workflow parses; run 51578126286 green with the moved job skipping on absent secrets |
| 3 | Secret-gated live jobs are in `tests-ok.needs`, so a provider outage or 429 turns a merge red (Important, Important) | `continue-on-error` on the three live steps; live false VERIFIED raises an error annotation | ruling 7 |
| 4 | Staging compose forwards neither `RELAY_JWT_ROLE_CLAIM` nor any provider setting, so a Supabase-backed staging 401s every login and `RELAY_MODEL_PROVIDER=gemini` silently runs the mock (Important, Important) | compose forwards the role claim to the api and six provider vars to the worker with safe defaults; `.env.example` lists them | compose test RED→GREEN |

Codex review threads on the PR (three, all on the live scorer after fix 1), fixed test-first in one commit: renamed-field matching keeps fact identity (a confirmed field must share an identity word with the expected one, so swapped adult/child prices are a false VERIFIED, not a match); every expected fact is checked before scoring, so a contradiction after a missing fact still counts; single-word free text must match exactly and multi-word phrases are rejected inside negated text. Held-out COMPARE and phone fields renamed to carry identity words (`franklin_institute_adult_fee`, `phone`). Three tests RED→GREEN, suite 297/297.

Fixture benchmark output now carries a `statuses:` line too (every outcome records its status); exit code and gate unchanged, so a diff in the `benchmark` artifact is expected, not a regression.

## 6. Deferred minors

All four resolved after merge in `minors/plan-6` (2026-12-24): a non-string role claim now fails as 401 `InvalidRole` (test `test_non_string_role_claim_is_401_not_500`); a Gemini constraint pair without `value` is dropped like a non-dict pair (test `test_constraint_pair_without_a_value_is_dropped_not_an_exception`); the runbook notes the one anonymous user per hosted-auth run; the `model_cost_cents` comment says once per task.

Original list:
- A non-string role claim (list or dict at the claim path) raises `TypeError` in the API and returns 500 instead of 401; needs an issuer-signed token, so not forgeable. Fix when touched: `isinstance(role, str)` check plus a test.
- `GeminiModelProvider.propose_intent` indexes `p["value"]` after checking only `"key" in p`; a constraint pair without `value` raises `KeyError` out of `interpret()` and fails the job instead of yielding `MalformedOutput`. The response schema marks both required, so unlikely.
- `scripts/hosted_auth_check.py` creates one anonymous Supabase user per run; add a cleanup note to the runbook once the project exists.
- The settings comment on `model_cost_cents` says "per live model call"; the reserve is charged once per task after intent. Wording only.

## 7. Unresolved risks

- Nothing live has run: no Gemini or Tavily call, no real-issuer token. All live paths are proven against mock transports and a unit-level verifier only.
- The held-out set is 21 of 100 target cases; its expected facts are public-page snapshots as of 2026-12-24 (prices and hours drift; `as_of` is recorded per case).
- Staging in CI uses the dev public key, not a hosted issuer, and runs on the CI runner's Docker; no TLS, no persistence.
- Pages that blocked a plain fetch (freelibrary.org, travel.state.gov, several phila.gov pages) are outside the held-out set, so the benchmark under-represents sites that need the browser path.

## 8. Recommendation

Merge after approval, then the owner supplies the four secrets named in HANDOFF.md. The next push runs the hosted issuer check, the provider smoke and the live held-out benchmark; read those three results before growing the set or touching the 90 % gate.

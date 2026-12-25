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

`main` is `b4d5cde` (2026-12-24) and carries Plans 1–6, the deferred-minors batches and the
live-benchmark fixes (PRs #4, #6, #7+#8, #9+#11, #12+#13, #14+#15, #16+#18, #19 to #27); CI
run 51690036711 is green. **Status: held for the owner**, see "Unblock checklist".
Local and unpushed on `claude/serene-clarke-wfz62l`: these docs, the page-size cap, token
pacing, a worker deadlock fix, the NAVIGATE destination fixes and "free" as a price.
P0 code scope is complete: public read-only concierge (FIND, NAVIGATE, COMPARE, EXTRACT) with
receipts, clarifications, idempotent intake, RLS, kill switches, OTel with an attribute
allowlist, fixture benchmark, backup drill, hardened staging compose.

## Plan 6: private alpha readiness (merged)

| milestone | state | evidence |
|---|---|---|
| Staging brought up in CI (both images built, migrate, api, worker) and smoke-tested: health, task to a terminal state, events, receipt, cancel, 401, no objective or page text in container logs | done, runs on every push | `staging` job; `scripts/staging_smoke.py` |
| Hosted JWT issuer verification (Supabase): role from a configurable claim path, anonymous sign-in token verified through the JWKS, tamper and HS256 rejected | **verified live** against the RELAY Supabase project (ES256; run 51639883330, every check `ok` in the log) | `hosted-auth` job; `scripts/hosted_auth_check.py` |
| Free-tier live providers: Gemini (schema-constrained, grounded claims) and Tavily (URLs only, UrlPolicy still applies) behind `RELAY_MODEL_PROVIDER` / `RELAY_SEARCH_PROVIDER`, keys as `SecretStr` | Tavily **verified live** (5 results); Gemini **blocked** by `402 RESOURCE_EXHAUSTED` in all eight live runs on `gemini-3.5-flash-lite` (latest: 51690036711). One intent call did succeed there (`heldout-find-5`), so the model accepts our intent `responseSchema`; the three extraction calls after it got 402, so extraction has never answered live | `providers-live` job; `scripts/provider_smoke.py` |
| Held-out public benchmark: complete at 100 cases, the 30/25/25/20 mix (FIND 30, NAVIGATE 25, COMPARE 25, EXTRACT 20) with facts read from public pages on 2026-12-24 using the worker's own fetcher and extractor; `--live` harness mode reporting statuses and the full 100-case denominator | set and harness done; all nine live runs scored **0/100**: the first on a retired model, the other eight stopped by the Gemini 402 (100 BLOCKED each, except 99 BLOCKED and 1 PARTIAL in the latest). That measures the key, not quality | `benchmark/heldout.json`, `benchmark/README.md`; live step in the `providers-live` job, `heldout` artifact |

## Blocked on the owner (nothing here costs money on the free tiers)

1. **A Gemini key that is not under a billing account.** The current one sits under a prepay
   account with a depleted balance: nearly every call fails with `402 RESOURCE_EXHAUSTED` (one benchmark
   call of 103 in run 51690036711 got through; why is unknown). Either
   create a key in an AI Studio project with **no billing account linked** and update the
   `RELAY_GEMINI_API_KEY` secret, or unlink billing from the current project (Google's billing
   page says that returns it to the free tier; it affects everything else in that project).
   On the free tier Google may use prompts to improve its products.
2. **The free-tier limits of that project**, read from <https://aistudio.google.com/rate-limit>
   for `gemini-3.5-flash-lite` (the public docs we could read give no numbers): requests per
   minute, tokens per minute and requests per day. They set `--rpm`, `--tpm` and the page cap
   (see the readout plan); the `--rpm 10` in the `providers-live` step is an assumption. A daily limit under the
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

Only one case has ever got past the first model call, so these are derived from the code and
the set.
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
  retried.
- **Page size and tokens.** Google counts input tokens per minute, per project. A page (body
  plus links) is cut to `RELAY_MODEL_MAX_PAGE_CHARS` (60,000) before it goes to the model, on
  whole words and whole links, with up to a quarter kept for links. The default is a judgment:
  real page sizes have not been measured. The report counts cut pages, because a fact past the
  cut looks like a model miss, and a conflicting value there goes unseen. `--tpm` spreads
  input tokens over the minute like `--rpm` does calls, using the prompt size each reply
  reports. It is not set in CI yet: it needs the project's limit.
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
- **The best possible score is tested.** `tests/integration/test_heldout_ceiling.py` runs all
  100 cases with a fake Gemini that answers perfectly from only the text it was sent, on
  synthetic pages. It scored 75: in all 25 NAVIGATE cases the answer is the page's own address,
  which the model was never given. The document now carries a `Page address:` line and both
  prompts name `destination_url`; the ceiling is 100. It proves our side can score a right
  answer, not that Gemini gives one or that real pages extract as well.
- **"Free" confirms a price of 0 only when it is tied to that fee** (owner decision,
  2026-12-25; `verification/free.py`). 17 of the 100 cases have the answer "free", and all 17
  were lost when the model named the field like a price. "Admission: Free" or "tickets are
  free" count; free shipping, trial, cancellation, parking and wifi never do, not even for a
  field about them. Free for members or on Sundays does not make the general price free, and
  the quote is re-read with the rest of its line on the page, so it cannot leave out "for
  members". It accepts known sentence shapes only: a true "free" in another wording stays
  uncertain. The same check covers `*admission*` fields whose name has no price word.
- **Known risk: several destinations.** If two pages each claim to be the `destination_url`,
  the receipt treats that as a conflict and confirms neither. Two things reduce it: the prompt
  tells the model never to offer a guide's or directory's own address, and one page under two
  addresses (http or https, with or without `www.`, a `utm_*` or click tag) is one answer, in
  the receipt and in the scorer. A redirect to a different path still looks like two pages. No
  tie-break by source was added: it would confirm a page on weaker evidence, and how often
  this happens is unknown until the first real score.
- **Claim correctness (the 95 % gate)** was never measured before; the report now has a
  `claim correctness: x/y judged claims` line, judged by the same rule. Claims that match no
  single known fact are only counted. Whether that is what spec §10 means by "material source
  claim correctness" is an owner decision.
- **`responseSchema` is deprecated** in Google's `generateContent` reference in favour of
  `generationConfig.responseFormat.text` (`mimeType: APPLICATION_JSON` plus JSON Schema, so
  lowercase types and no `nullable`). Read 2026-12-24: no removal date found, the old form is
  still documented, and the model page lists structured output as supported. Not switched: the
  model accepted the intent schema once (run 51690036711). The claims schema is unproven. If
  the smoke prints `http 400 INVALID_ARGUMENT` with a working key, switch then.

## Private alpha acceptance (spec §10) at a glance

| gate | now |
|---|---|
| unit / integration / browser / web / e2e / staging green | `tests-ok` required check, green on every push |
| zero false VERIFIED | fixture set 0/13, hard gate; held-out: 0 on live runs where no case confirmed a single claim, which proves nothing. Needs a working Gemini key (a live false VERIFIED fails its step with an error annotation, non-blocking; promoting it to a hard gate is an owner decision after the first real score) |
| ≥ 90 % correct held-out, ≥ 95 % claim correctness | **neither is measured yet.** Set complete at 100 cases; both are reported with denominators once Gemini answers (see "How a live run behaves" for what the claim figure covers) |
| latency p50 ≤ 15 s, p95 ≤ 60 s | fixture and e2e gates green; live latency not measured (the 0.11 s p50 in the last report is the 402 coming back) |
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
  A cloud session with Postgres and Chromium can run all of them except staging (no Docker
  daemon); on Postgres 16 only `test_postgres_17_reachable` fails.
- Commands: `uv run pytest tests/unit -q`, `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy`; web: `npm --prefix apps/web test`.
- CI triggers on pushes to `main` and `plan-*/**` branches and on pull requests, whatever the
  branch name. Poll a run:
  `curl -s "https://api.github.com/repos/sorensadrgit-art/RELAY/actions/runs?branch=<branch>&per_page=1"`.
- Lesson from Plans 3–5: a pushed plan branch tends to get squash-merged mid-run. Recover by
  cutting a new branch from `main` and cherry-picking; never force-push.
- Per-plan execution ledger (rulings, deferred minors) is git-ignored under
  `.superpowers/sdd/<plan>/progress.md`; the evidence report copies every ruling.

## Unblock checklist (held since 2026-12-24)

Until all three are confirmed by the owner: no live run, and no push to `main` or
`plan-*/**`, pull request or merge, because each of those starts one.

- [ ] **Key.** `RELAY_GEMINI_API_KEY` (repository Actions secret) replaced with a key from an
      AI Studio project that has no billing account linked. The value goes only into GitHub.
      Changing a secret starts nothing.
- [ ] **Limits** for `gemini-3.5-flash-lite` in that project, from
      <https://aistudio.google.com/rate-limit>: requests per minute, tokens per minute,
      requests per day, and how much of today's quota is already used.
- [ ] **Go** for one live run, given after the first two.

## First real score: readout plan

**1. Before the run: do the limits fit?** Pacing averages over a case, so one case can still
send 4 requests within seconds. A case reads up to 3 pages; at a cautious 3 characters a token
it needs about as many tokens as the page cap has characters.

| limit | fits as is | otherwise |
|---|---|---|
| requests per minute | 15 or more (the step uses 10) | lower `--rpm`; about `rpm x 35` requests fit in the time budget, so below 10 a full run probably ends `INCOMPLETE` unless `--max-minutes`, the step limit and the job limit rise together |
| requests per day | 400 or more left | the run can die part-way with 429; wait for the reset (midnight Pacific) or accept a partial, non-gating report |
| tokens per minute (L) | 240,000 or more, with `--tpm` set to L / 2 | set the cap to L / 4 and `--tpm` to L / 2: a minute can hold the paced half plus two cases. A cap under about 20,000 starts to cost facts, and a low `--tpm` can end the run `INCOMPLETE` |

**2. Start exactly one run.** Push this branch and open a pull request, with `--tpm` (and the
cap, if it changes) set in the `providers-live` step: that is the one live run. Merging is a
second one, so ask for that go separately. Do not re-run 51690036711: its commit sends pages
uncapped and can deadlock with its own heartbeat, which the benchmark scores as a wrong
answer.

**3. Read the `providers-live` log and the `heldout` artifact in this order.** Stop at the
first line that disqualifies the run. The green check means nothing here.

| look at | good | if not |
|---|---|---|
| smoke, intent and claims | both `ok` | 402: the key is still billed. 400: move to `responseFormat`. 403: key restrictions. 404: model name. 429: quota. Report that, not a score |
| first line of the report | no `INCOMPLETE` | no gate can be read; report how many cases ran |
| `provider failures:` | absent | the score includes provider trouble: name the cases, do not claim a gate |
| false VERIFIED | 0 | open every such case: compare its values with the live page (facts are as of 2026-12-24 and prices change) and decide product bug, stale fact, or scorer flagging a narrower price |
| correct | 90 or more of 100 | bucket the failures by reason and by task type; first look for `missing: destination_url` (conflicting pages), which is ours, not the model's |
| `pages cut` | absent or few | check whether a missing fact was past the cut before blaming the model; raise the cap if the token limit allows |
| `model input tokens` | well under the limit | use the real figures to set the cap and `--tpm` for the next run |
| claim correctness | 95 % or more | give x/y and the unjudged count; a small y is weak evidence |
| latency | p50 at most 15 s, p95 at most 60 s | includes in-task retries; compare with the failures line |

**4. Report** the run id, commit, `--rpm`, the numbers above with denominators, per-type
correct counts, the largest failure buckets, and what was not measured. One run of 100 is a
sample: 90/100 is compatible with a true rate of roughly 83 to 94 %, and 0 false VERIFIED in
100 only rules out rates above about 3 %.

**5. Then.** Failures: fix test-first on fixtures, batch the fixes, and ask for one more run.
Gates met: the owner has the result verified independently, then decides on the hard 90 % gate,
the claim-correctness definition, a persistent staging host with TLS, and closure.

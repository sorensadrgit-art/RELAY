# RELAY handoff and state

Durable state for whoever picks RELAY up next: what exists, what is proven, what is blocked
and on whom. Updated at the end of every plan. Evidence reports per plan live in
`docs/evidence/plan*/REPORT.md`; the roadmap and release gates in `tasks/todo.md`; the
operator's view in `docs/RUNBOOK.md`.

## Ownership and rules

- Single engineering owner: the Claude Code session acting for the repository owner. No
  other implementation agent (Hermes, Factory) touches the code.
- Every change lands through a branch and pull request, test-first (RED then GREEN), with an
  independent whole-branch review before the PR. Merges to `main` need the owner's go: by name,
  or as a standing one (since 2026-12-25: offline changes, once CI is green, Codex is clean and
  every thread is resolved; a newer hold wins). The `main` ruleset also requires the `tests-ok` check and every review thread
  resolved (the Codex bot comments on every PR).
- Off by default and unchanged: `RELAY_BROWSER_ENABLED` (browser path), live providers
  (mock model, fixture search), paid calls (none), telemetry export (`none`).
- Never in logs, spans or prompts: secrets, objectives, page text, URL paths, claim values.

## State of `main`

`main` carries Plans 1–6, the deferred-minors batches, the live-benchmark fixes and pull requests
28 to 33 (2026-12-25): the page-size cap, token pacing, a worker deadlock fix, the NAVIGATE
destination fixes, "free" as a price, the scorer fixes, live runs that only a person can
start, pinned CI downloads, an SBOM and a rehearsed staging recovery. **Status: first live score
in, both quality gates missed**, see "First live score and what it showed". Pushes and merges no longer call Gemini or Tavily. Pull request 29 merged by auto-merge before the owner had approved it; the owner
kept it, and approved merging 28, which fixes the two P1s Codex found in 29, then 30 and 31; the owner's monitor merged 32 and 33. Pull requests 34 to 39 (dependency register, whole-value
quotes, field names, how prices, phones, addresses and hours are read and scored, and "there is no
entrance fee" as free) are merged too; the owner approved 38 and 39 by name. So is 40 (`c94e868`), the
fixes from five parallel audits. A release-preparation pass (41, `054bb89`)
followed: the defects it fixed are in tasks/todo.md, what is missing before an alpha or a public release and what
the owner has to decide in docs/PUBLIC_RELEASE.md. Daily task limits (42, `efdce44`) were merged from the
owner's account by something not yet identified, against "keep it a draft"; the owner then kept it.
The owner decided the eight open questions on 2026-12-25 (docs/PUBLIC_RELEASE.md). What they changed
(43, `e61ddf2`; the Apache-2.0 licence has its own pull request):
limits with numbers and hard stops for both providers, `robots.txt` and pauses, guests turned away,
audit rows removed after 90 days, a privacy notice. Settings only the owner can switch:
docs/OWNER_SETTINGS.md.
Reviews of the "free" rule kept finding new wordings, so check each confirmed "free" in the first
live report.
**First real score: 34 of 100, 5 false VERIFIED** (live run 51904142853 on `6c07f00`,
2026-12-26); **second: 43 of 100, 10 false VERIFIED** (run 51914081811 on `db66f28`, same day);
**third: 64 of 100, 1 false VERIFIED** (run 51931304217 on `972dac4`, same day).
Both quality gates are still missed. See "Third live score and what it showed".
P0 code scope is complete: public read-only concierge (FIND, NAVIGATE, COMPARE, EXTRACT) with
receipts, clarifications, idempotent intake, RLS, kill switches, OTel with an attribute
allowlist, fixture benchmark, backup drill, hardened staging compose.

## Plan 6: private alpha readiness (merged)

| milestone | state | evidence |
|---|---|---|
| Staging brought up in CI (both images built, migrate, api, worker) and smoke-tested: health, task to a terminal state, events, receipt, cancel, 401, no objective or page text in container logs | done, runs on every push | `staging` job; `scripts/staging_smoke.py` |
| Hosted JWT issuer verification (Supabase): role from a configurable claim path, a guest token verified through the JWKS and then turned away (since 2026-12-26), forged and changed tokens rejected | **verified live** against the RELAY Supabase project (ES256; run 51639883330, every check `ok` in the log) | `hosted-auth` job; `scripts/hosted_auth_check.py` |
| Free-tier live providers: Gemini (schema-constrained, grounded claims) and Tavily (URLs only, UrlPolicy still applies) behind `RELAY_MODEL_PROVIDER` / `RELAY_SEARCH_PROVIDER`, keys as `SecretStr` | Tavily **verified live** (5 results); Gemini **verified live** on `gemini-3.5-flash-lite` (run 51904142853: intent and extraction, no 402 or 429 in 100 cases) with the key the owner replaced on 2026-12-25; the ten runs before it met 402 | `Live benchmark` workflow; `scripts/provider_smoke.py` |
| Held-out public benchmark: complete at 100 cases, the 30/25/25/20 mix (FIND 30, NAVIGATE 25, COMPARE 25, EXTRACT 20) with facts read from public pages on 2026-12-24 using the worker's own fetcher and extractor; `--live` harness mode reporting statuses and the full 100-case denominator | set and harness done; real scores **34/100** (run 51904142853), **43/100** (run 51914081811) and **64/100** (run 51931304217). The eleven runs before it scored 0/100 because of the model or the key, not quality | `benchmark/heldout.json`, `benchmark/README.md`; `Live benchmark` workflow, `heldout` artifact |

## Blocked on the owner (nothing here costs money on the free tiers)

1. **A go for each further live run.** The owner replaced the Gemini key on 2026-12-25 and it
   works. Whether its project has no billing account linked was not confirmed to this session.
   On the free tier Google may use prompts to improve its products.
2. **The free-tier limits of that project**, read from <https://aistudio.google.com/rate-limit>
   for `gemini-3.5-flash-lite` (the public docs we could read give no numbers): requests per
   minute, tokens per minute and requests per day. They set `--rpm`, `--tpm` and the page cap
   (see the readout plan); the default of 10 requests a minute is an assumption. A daily limit
   under the per-run estimate below cannot finish a run.
3. **A persistent staging host** if staging should outlive a CI run (the compose stack binds
   the API to 127.0.0.1; a TLS reverse proxy is the host's job). Not needed for CI evidence.
4. **Spend.** Nothing paid is wired. A paid tier for either provider is a separate decision.

Already set up: the Supabase project (free plan, ES256; anonymous sign-ins still on, to be switched off by the owner) and all four
repository secrets. For staging, set `RELAY_JWT_ISSUER=https://<ref>.supabase.co/auth/v1`,
`RELAY_JWT_AUDIENCE=authenticated`, `RELAY_JWT_JWKS_URL=<issuer>/.well-known/jwks.json`,
`RELAY_JWT_ROLE_CLAIM=app_metadata.relay_role`. Grant admin by setting
`app_metadata.relay_role = "admin"` on a user; absent means `user`.

## What one live run costs (estimates, not measurements)

Derived from the code and the set. Measured in run 51904142853: 1,180,133 input tokens, at most
40,153 in one case, 34 minutes at 10 requests a minute; it did not count its requests or credits.

| provider | estimate per run | assumptions |
|---|---|---|
| Tavily | ~106 credits | one basic search (1 credit) for each of the 55 FIND and NAVIGATE cases, two for each of the 25 COMPARE cases, one in the smoke. At most 226: a search limited to the official sites that finds nothing is repeated once without the limit, and the model could classify every EXTRACT case as another type. About 9 runs in the 1,000 monthly credits; prod stops itself at 900 |
| Gemini | ~100 to 360 requests | one intent call per case is the floor (100). Ceiling: 80 searched cases x (1 intent + 3 pages) + 20 EXTRACT x (1 + 1) = 360, if every page is fetched (400 if EXTRACT cases are misclassified). Excludes 2 smoke calls and retries (a 429 or 5xx adds up to 2 requests to a call) |

Only a person starts a live run: the `Live benchmark` workflow (`live.yml`) has no other
trigger, and `ci.yml` no longer uses the provider keys. `ci.yml` keeps `hosted-auth`, which signs
in to the free Supabase project once per run; since 2026-12-25 a failed check there fails CI, and
only an unreachable Supabase is excused.

## How a live run behaves

- **Rate limits.** `--rpm` waits between cases so model calls average at most that rate; the
  wait is outside the task, so it does not count as latency. Inside a task a 408, 429, 500, 502, 503 or
  504 is retried twice (about 1 s, then 2 s), and that wait does count. One call, retries included,
  is cut off after 20 s so it stays inside the 30 s job lease. 402 and the remaining 4xx are not
  retried, nor is a used-up daily quota, nor a 429 that asks for a longer wait than the call
  has. After a case that met a per-minute limit the harness waits a full minute.
- **The run stops itself** when going on cannot help: at once on 401, 402, 403, 404, a used-up
  daily quota, or Tavily's 432/433 (plan or pay-as-you-go limit), and after five cases in a row
  with provider trouble. The report then starts with `INCOMPLETE` and `stopped early: <why>`,
  and the run is red (exit 3). Before, a dead quota let every remaining case fail, and the score
  blamed the model. Google's error page does not promise the detail that names the daily quota;
  without it, the five-case rule applies.
- **`robots.txt` counts now** (since 2026-12-26). A page whose site keeps RELAYBot out is not read, and
  its case shows `FETCH_ROBOTS`. How many of the 61 pages that affects is not known: they were not
  opened to find out. Such a case cannot be right, so report those cases beside the score.
- **Search failures are visible.** A Tavily error used to look like a search without results;
  it is now in the case's line and in `provider failures:` as `search http <status>`.
- **Why the model gave no answer is named**: `finish RECITATION`, `finish MAX_TOKENS`,
  `blocked SAFETY`. Those are results of the model, so they count in the score and never stop
  the run. `RECITATION` is worth watching: we ask for verbatim excerpts.
- **No sampling parameters.** Google deprecates `temperature` for this model and says to remove
  it (an in-range value is ignored today, later models may reject it), so it is no longer sent.
  The model's default thinking level is `minimal`, which Google recommends for extraction.
  Read 2026-12-25 through a documentation index, because this environment cannot open Google's
  pages directly.
- **Page size and tokens.** Google counts input tokens per minute, per project. A page (body
  plus links) is cut to `RELAY_MODEL_MAX_PAGE_CHARS` (60,000) before it goes to the model, on
  whole words and whole links, with up to a quarter kept for links. The default is a judgment:
  real page sizes have not been measured. The report counts cut pages, because a fact past the
  cut looks like a model miss, and a conflicting value there goes unseen. `--tpm` spreads
  input tokens over the minute like `--rpm` does calls, using the prompt size each reply
  reports. It is an input of the workflow, empty by default: it needs the project's limit.
- **A value must be whole on the page.** "$29" quoted out of "$29.50", "9" out of "9:30" or a
  link cut short used to be confirmed. The verifier now completes the words at both ends of a
  quote and the value must hold there too.
- **A retyped quote is matched to the page.** Other spacing, curly quotes or dashes no longer
  lose a fact; the receipt shows the page's own text. Any other difference drops the claim,
  counted as `quote not on the page`: many of those with missing facts means the model
  misquotes, not that the pages lack the answer.
- **No claim is dropped in silence.** "Adult Fee" counts as `adult_fee`. A claim with a quote
  over 500 characters is `claim too long or incomplete`, one for a field nobody asked for
  `claim for another field` (harmless unless facts are missing: then compare the names).
- **The scorer no longer calls a right answer false over its spelling.** "440 N. Broad Street"
  without city and ZIP, or "9:30 am - 5 pm" for "9:30 a.m. to 5 p.m.", used to score as a false
  VERIFIED (10 cases expect an address, hours or days). Addresses are compared by street line, hours by
  days and times. The rule was never tried on real answers and unusual wording can fool it both
  ways: read all 10 cases by hand, the correct ones too. `heldout-find-6` expects ZIP 19014, which looks like a typo for 19104: check
  the page by hand; the score does not depend on it.
- **A price given with any other number (an age, hours), or a phone number with an extension,
  must be quoted word for word.**
  "Ages 13-17 $29" is not confirmed by "Ages 13-17 $19. Ages 18-64 $29". Sources that give
  different extensions disagree.
- **"There is no entrance fee" counts as "free"** (owner decision, 2026-12-25), with the same limits: "on Sundays" or "for
  members" withdraws it. So do "no admission fee", "no entry charge" and "no charge for
  admission". Not covered, so still unconfirmed: "does not charge an entrance fee", "no fee to
  enter". Read every "free" fact in the first score by hand.
- **A text value must stand on its own.** "open" is not confirmed by "reopen", nor "Tuesday" for
  `days_open` by "closed Tuesday"; a "not", "no" or "closed" further away is not seen. A date
  range whose start has no year must be quoted word for word.
- **In a comparison a page answers only for its own institution**, when its address or title
  names the other one and nothing on it names the claimed one. A page that mentions both is not
  caught.
- **Known to cost right answers, not false ones:** hours or a street written two ways by two
  sources ("10 am - 5 pm", "10:00 am – 5:00 pm") count as a conflict; "15 March 2027" and dates
  without a year are never confirmed; days and hours given in two fields miss `heldout-find-6`.
- **A crash stays in its case.** A crashed job used to go back in the queue, and the next case ran
  it instead of its own: one malformed link in a page left 8 of 12 rehearsed cases scored while
  still `QUEUED`. The harness now drops the leftover job, the case reads `CRASHED`, and such links
  are skipped. The report also lists every case and the pages that could not be read.
- **A failed provider call is named.** The per-case line and the `provider failures:` line of
  the report give the status and how many cases it touched. If that line has anything but
  `finish`, `blocked`, `unparseable`, `quote not on the page` or `claim ...`, the score includes provider trouble and is not a clean
  quality measurement.
- **Time.** The report used to be written only at the end, so hitting the 40-minute job limit
  lost everything. It is now rewritten after every case; no case starts after 60 minutes, the
  step stops at 63 and the job at 70, and the artifact is uploaded in any case. An unfinished
  report starts with `INCOMPLETE` and cannot satisfy a gate. The old limit of 35 minutes was too
  short for a worst-case run at 10 requests a minute (402 requests, about 40 minutes).
- **A contradicting claim fails its case** (owner decision, 2026-12-24), even when the right
  value is confirmed too; on a VERIFIED receipt it is a false VERIFIED. A claim contradicts a
  known fact when its name points at exactly that fact and the value differs. For prices,
  dates, phones and links a more or less specific name counts (`adult_ticket_price` against
  `adult_fee`); free text needs the same words. A price for something narrower can therefore be
  flagged wrongly, so read the case's line before acting on a false VERIFIED. When a name does
  not say what kind of fact it is, its value does, so `admission: $25` contradicts "free". A
  name that says it is something else (a TTY line, a member price, a tour) is not judged.
- **One institution's answer cannot stand in for another's.** Until 2026-12-25 the scorer let
  it: in 13 of the 25 COMPARE cases either fact could be absent and the case still counted as
  correct, which would have inflated the 90 % figure. A test now removes each fact of every
  multi-fact case in turn and expects a miss, never a pass or a false VERIFIED.
- **A price is an amount, not any number.** `$30` used to be confirmed by "Last entry 4:30
  p.m."; times, dates and ages no longer count, and marked amounts win over bare ones.
- **The best possible score is tested.** `tests/integration/test_heldout_ceiling.py` runs all
  100 cases with a fake Gemini that answers perfectly from only the text it was sent, on
  synthetic pages. It scored 75: in all 25 NAVIGATE cases the answer is the page's own address,
  which the model was never given. The document now carries a `Page address:` line and both
  prompts name `destination_url`; the ceiling is 100. It proves our side can score a right
  answer, not that Gemini gives one or that real pages extract as well.
- **"Free" confirms a price of 0 only when it is tied to that fee** (owner decision,
  2026-12-25; `verification/free.py`). 17 of the 100 cases have the answer "free". "Admission:
  Free" or "tickets are free" count; free shipping, trial, cancellation, parking and wifi never
  do, not even for a field about them. The rule is an allowlist: a statement counts only when
  every word in it is known to be harmless, and the sentences, line and heading around the
  quote must not limit it ("Members only.", "On Sundays", another price). An earlier version
  looked for restrictions instead and let through any it did not know; Codex and three rounds
  of independent review broke it. The cost is that a true "free" in unusual wording stays
  uncertain. A field that names an institution (`walters_admission`) needs the page's host or
  title to name it too. The rule covers every price-like field, also those without a price word.
  Known gaps: a page about one event whose title does not say so ("Jazz in the Garden"), and a
  limit more than two lines above or below the quote. In a live report, open the
  page behind every "free" on a VERIFIED receipt.
- **The browser path (off by default) cannot open windows.** A popup's first request could
  leave before the read-only guard attached, so a page could sometimes send a POST to its own
  host. `window.open` and forms that post or target a new window are now disabled before the
  page's scripts run.
- **Known risk: several destinations.** If two pages each claim to be the `destination_url`,
  the receipt treats that as a conflict and confirms neither. Two things reduce it: the prompt
  tells the model never to offer a guide's or directory's own address, and one page under two
  addresses (http or https, with or without `www.`, a `utm_*` or click tag) is one answer, in
  the receipt and in the scorer. A redirect to a different path still looks like two pages. No
  tie-break by source was added: it would confirm a page on weaker evidence, and how often
  this happens is unknown until the first real score.
- **Known risk: one stray claim blocks a field.** If the model makes a claim no page supports
  (say, one park's fee read off another park's page), the receipt confirms nothing for that
  field, even when another page proves it. That is deliberate and safe, and it costs score. The
  exception: in a comparison, a claim read off the other institution's page is ignored.
- **Known risk: a third party naming itself.** A page can say it is the destination, and only
  the prompt argues against it. It cannot imitate the worker's own `Page address:` and
  `Page title:` lines, and `source_quality` on the receipt shows it is not official.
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
| zero false VERIFIED | fixture set 0/13, hard gate; held-out: **5 in the first real run, gate missed** (a live false VERIFIED fails the `Live benchmark` run; making it a condition for merging is an owner decision) |
| ≥ 90 % correct held-out, ≥ 95 % claim correctness | **both missed in both real runs:** 43/100 correct, 76/88 judged claims (86 %) in the second; 34/100 correct, 74/80 judged claims (92 %), 17 claims not judged (see "How a live run behaves" for what the claim figure covers) |
| latency p50 ≤ 15 s, p95 ≤ 60 s | fixture and e2e gates green; live p50 5.08 s, p95 10.52 s (run 51904142853) |
| progress event ≤ 2 s, stop ack ≤ 2 s | e2e gates green |
| isolated staging | brought up and smoked in CI every push; persistent host pending owner |
| backup/restore drill | green every push, into the same server; recovery into a new server is rehearsed in `staging` (`deploy/staging/recover.sh`) |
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

## First live score and what it showed

Run 51904142853 (`6c07f00`, `rpm=10`, `tpm=125000`, page cap 60,000), started once by hand on the
owner's go of 2026-12-26. That go is used up.

| | |
|---|---|
| correct | 34/100: EXTRACT 14/20, FIND 9/30, NAVIGATE 7/25, COMPARE 4/25 |
| false VERIFIED | 5: NAVIGATE 3 (`navigate-8`, `-9`, `-20`), COMPARE 1 (`compare-1` or `compare-5`), EXTRACT 1 (`extract-13`) |
| claims | 74/80 judged right, 17 not judged |
| latency | p50 5.08 s, p95 10.52 s |
| pages not read | 25, in 21 cases: http 403 13, `robots.txt` 5, unsupported type 5, DNS policy 1, 404 1 |

The report did not name the claims behind a miss, so the causes below were found by reproducing
them on the code, not read off the run. How many cases each one cost is not known.

1. **One page that disagreed undid every other.** Up to three pages are read per task, and a guide
   with another price left the museum's own price unconfirmed. With a perfect model and one such
   guide in the results the held-out set scores **20/100: every searched case is lost, every
   EXTRACT case is right** (`test_a_guide_with_other_answers_does_not_hide_the_right_ones`), the
   shape of the live result. Now the organization's own site, which the plan names in
   `allowed_origins`, comes first; on that test the score is 100/100. Own pages that disagree still
   confirm nothing.
2. **A guide alone was enough for VERIFIED.** A fact found only on other sites is now unconfirmed
   when the organization's own site is known.
3. **Two own pages that both answer "where do I ..." cancelled out.** The first one that was read
   is now given, with the other listed, as PARTIAL and never VERIFIED.
4. **"Is it free?" answered "Yes" was dropped** (cases with a "free" fact: 0 of 17). Yes and no are
   now read as free where the field asks that; the page must still say so under the same rule.
5. **Quotes from tables and links did not match**, because the page text carries `|` and
   `[..](..)`. They may now be left out; the words and their order may not.
6. **A comparison was one search**, often with pages of one side only. Now one per side, in turns.
7. **The scorer** did not know "1220 Fifth Avenue @ 103rd St." and missed a right phone number
   under a name such as `toll_free_number`. By the corrected rule `extract-13` is right, so this run
   would read 35/100 and 4 false VERIFIED; the phone cases cannot be re-scored. The reported score
   stays 34 and 5.

**Not fixed, or not known:**

- `navigate-8`, `-9` and `-20` named other pages of the right body (`/tickets` for the museum's
  prices, the ordering portal for a certificate). The official-page ranking may change them, and a
  lone wrong page is still VERIFIED. **Owner's rule (2026-12-26): another page of the right site is
  right if it answers the question.** The scorer now counts such a page as neither correct nor false
  until someone has read it (`checked` in the case, see benchmark/README.md). These three have not
  been read yet; the reported score of this run stays.
- Sites that refuse the runner (403) or `RELAYBot` (`robots.txt`) stay unread: a ceiling under 100.
- **The set is no longer unseen.** These fixes were made after looking at its failures. None names a
  case, a site or a value from it (a test checks the prompts), but a second score on it is weaker
  evidence than a first. Before closing the gate, score cases nobody has tuned on.
- The next report names, for every failed case, the fields asked, the claims confirmed and
  unconfirmed with host and reason, and the pages read.

## Second live score and what it showed

Run 51914081811 (`db66f28`, the same inputs), on the owner's second go of 2026-12-26, also used up.
All 100 cases ran; no 402 or 429. The scorer of that commit did not know the NAVIGATE rule yet.

| | first run | second run |
|---|---|---|
| correct | 34 | **43**: EXTRACT 16/20, FIND 11/30, COMPARE 9/25, NAVIGATE 7/25 (20 gained, 11 lost) |
| false VERIFIED | 5 | **10**: NAVIGATE 5, COMPARE 5 |
| claims | 74/80 | 76/88 judged right (86 %), 23 not judged |
| latency | p50 5.08 s, p95 10.52 s | p50 5.84 s, p95 18.81 s |
| pages not read | 25, in 21 cases | 44, in 29 cases: unsupported type 17, http 403 12, transport 9, 404 4, `robots.txt` 2 |

This report names the claims, so most causes are read off it. What was fixed, test-first:

1. **"Free" stayed 0 of 17**: 15 cases had the value and lost it as "value not in excerpt". The
   report did not show the quotes, so they are not known; of 44 plain wordings tried on the rule,
   29 were rejected, for a word of the institution's own name ("memorial", "building", "park"), a
   verb ("does not charge an entrance fee"), "no fee to enter" or an age in words. These now
   count under the same limits (87,750 generated pages: nothing newly confirmed carries one). The
   next report quotes every rejected claim.
2. **NAVIGATE looked for the fact, not the page**, in 10 cases, probably since the prompt change
   of pull request 45. "Where do I ..." now always asks for `destination_url` only.
3. **Old and special pages**: press releases, news, archives, past years, pages for groups. They
   come last, never overrule a current page, and do not confirm a price or hours alone. A page the
   person named is exempt.
4. **Pages wasted**: one page read twice, PDFs, no replacement for a page that refused. Ten results
   instead of five (the same one credit), each page once, up to six tried for three read.
5. **The model guessed the site wrong**: a site named after the institution (woodmeremuseum.org)
   counts as its own when nothing on the guessed one answers, if it carries every distinctive word. Known limit: a lookalike domain made
   only of the institution's words would pass.
6. Phone numbers in letters (1-855-411-CFPB) and addresses with an added comma.
7. **The scorer** rejected right answers: `compare-11`, `compare-18` ("museum" made a price the other
   museum's), `find-4` (hours that name the days) and `extract-6` (its fact is now named after the
   self-guided tour the question asks for; the value is unchanged). The reported scores stay.

**The five NAVIGATE pages were read** on 2026-12-26 on the owner's go, and recorded under `checked`:

| case | page given | answers? | why |
|---|---|---|---|
| `navigate-2` | pleasetouchmuseum.org/pricing-tickets | no | prices, but hours only for today, in the banner; the question asks for both. Confirmed by the owner on 2026-12-26: a partial answer does not count |
| `navigate-4` | nps.gov/vafo | no | the park's front page: no hours |
| `navigate-13` | archives.gov/dc-metro/washington, now archives.gov/dc | no | the research room's hours; for the museum it points to the museum's site |
| `navigate-23` | cdph.ca.gov/chsi/vital-records-... | **yes** | form, payment ($31.00) and postal address |
| `navigate-24` | supremecourt.gov/visiting/hoursanddirections.aspx | **yes** | "Monday - Friday 9 a.m. - 3 p.m." |

By the owner's rule the second run therefore reads **45/100 and 8 false VERIFIED**; as reported by
its own scorer it stays 43 and 10.

**Open:**
Own current pages that disagree still confirm nothing (a guess from the log: up to 15 cases had
this, some now settled by 3). Sites that refuse stay unread. The set has now been looked at twice.

## Third live score and what it showed

Run 51931304217 (`972dac4`, the same inputs), on the owner's third go of 2026-12-26, also used up.
All 100 cases ran; no 402 or 429. 37 minutes.

| | second run | third run |
|---|---|---|
| correct | 43 (45 by the owner's NAVIGATE rule) | **64**: EXTRACT 18/20, FIND 17/30, NAVIGATE 16/25, COMPARE 13/25 (23 gained, 2 lost) |
| false VERIFIED | 10 (8) | **1**: `navigate-2` (the owner, 2026-12-26: stays wrong, a partial answer does not count) |
| claims | 76/88 | **101/103** judged right (98 %, target 95 %), 23 not judged |
| latency | p50 5.84 s, p95 18.81 s | p50 4.96 s, p95 18.97 s |

Of the 36 failures: 14 lost a "free" the page stated, 3 waited for a check, 4 had nothing readable or
found, 3 had sources that disagree, 12 other (mostly a fact missing from the pages read).

**Three pages were read** on 2026-12-26 on the owner's go, and recorded under `checked`. All three
answer, so by the owner's rule this run reads **67/100 and 1 false VERIFIED**; reported it stays 64:

| case | page given | answers? | why |
|---|---|---|---|
| `navigate-5` | tools.usps.com/rcas.htm | **yes** | the appointment form for a new passport, and the application to fill in first. A judgement call: it books, it does not explain the steps |
| `navigate-8` | irs.gov/help/let-us-help-you | **yes** | "Individuals 800-829-1040 7 a.m. to 7 p.m. local time", and the other lines |
| `navigate-11` | libertymuseum.org/visit/hours-admission | **yes** | "Open daily: 10 am - 5pm", "Adults: $15" |

**"Free", reworked.** The report now quotes what was rejected. Of the 27 quotes, 21 failed on their
wording and 6 passed alone. To see why, an agent that knew neither the rule nor the set wrote 280
realistic pages: the old rule confirmed none of the 120 places that are free, mostly because any
price or cue word near the statement stopped it. What changed:

- More plain wordings of "free" count, and a side remark in the same sentence only if it is one of
  a few whole phrases (being open, how many come, timed tickets that help with crowds).
- **Beside the statement the rule is as strict as before**, except for a few whole
  sentences: "backpacks must be left in the lockers", large groups booking ahead, "become a member
  today", "no pass is needed", buying souvenirs or booking a tour. A first version was looser there, and that is where most of the false ones came from.
- **New: a price of getting in, or one nobody explains, blocks "free" anywhere on the page.** It is
  then for some people or days. Farther away, parking, tours and films do not. A tour of the place
  itself ("mansion tours: $18") is the way in, and so is a place seen only on a tour.
- A statement that does not name the place is about what its page is about: an event nearby, a
  heading for one part, or a title such as "Film Series" blocks it.
- "Has no entrance fees", "at no charge", initials that are the site's own name (BMA on
  artbma.org), "children (12 and under)".

| invented pages | old rule | new rule |
|---|---|---|
| free places, 62 looked at while fixing | 0 | 1 |
| free places, 58 never looked at | 0 | 0 |
| limited "free", 160 pages | 0 wrong | 0 wrong (1 on the way, fixed) |
| limited "free" without an admission price, 150 more | 0 wrong | 0 wrong (2 on the way, fixed) |

The free counts take a title that names the place, as real ones mostly do (none without). The
labels are the agent's own. Twenty-three reviews then found twenty-four ways past the rule ("mandatory
donation", "after sunset", "you must buy a tour while the mansion is open"). So a grid of limits in
every position is now a test, and the rule was compared with the one before on every line of those
pages: placed beside the statement, 16 of 4,374 are treated more loosely, none of them a limit.
Of the 14 live cases, 9 would have every quote accepted; the rest of
those pages is not known. **Most unusual wordings are still missed**, and more word rules will not
change that. The owner decided on 2026-12-26 to keep it that way: no second model call to judge
"free". A missed "free" is an unconfirmed answer, not a wrong one. Still not accepted: "most park sites", "included with your ticket", an entrance
pass that is not required, Spanish.

## Before the next live run

- [x] **Go** from the owner for one more run on `db66f28` (2026-12-26): used, run 51914081811.
- [x] **Go** from the owner for a third run on `972dac4` (2026-12-26): used, run 51931304217.
- [ ] **Go** from the owner for a fourth run. All three earlier ones are used up.
- [ ] **Quota left that day**: 402 Gemini requests and about 106 Tavily credits (226 at most).
- [ ] After 1 January: "Facts that age" below first.

## Live run: how to start and read it

**1. Before the run: do the limits fit?** Let the script decide; it prints the start command or
says why these limits cannot finish a run (example: 15 requests and 250,000 tokens a minute, 500
requests left today):

```bash
uv run python scripts/benchmark.py --plan 15 250000 500
```

The rules behind it: pacing averages over a case, so one case can still
send 4 requests within seconds. A case reads up to 3 pages; at a cautious 3 characters a token
it needs about as many tokens as the page cap has characters.

| limit | fits as is | otherwise |
|---|---|---|
| requests per minute | 15 or more (the default is 10) | `rpm` is two thirds of the limit; about `rpm x 60` requests fit in the time budget, so below an `rpm` of 7 a worst-case run ends `INCOMPLETE` |
| requests per day | 402 or more left | the run can stop part-way; under 102 it cannot finish at all. Wait for the reset (midnight Pacific, 3 a.m. Eastern) |
| tokens per minute (L) | 240,000 or more, with `--tpm` set to L / 2 | set the cap to L / 4 and `--tpm` to L / 2: a minute can hold the paced half plus two cases. A cap under about 20,000 starts to cost facts, and a low `--tpm` can end the run `INCOMPLETE` |

**2. Start exactly one run** on `main`, with the command from step 1. Just before: `main`'s
latest CI is green, `gh run list --workflow live.yml` shows no run queued or in progress, and
Tavily has about 226 credits left this month (106 expected, 226 at most; both estimates). The
expected facts were read on 2026-12-24; for a run after 1 January, first do "Facts that age" below.

Do not re-run an older CI run instead: its commit lacks the page cap and the fixes above. The
first step checks the inputs and that both keys are set, without sending anything; the second
makes two model calls and one search, and a failure there ends the run.

**Facts that age.** 63 of the 100 cases (48 pages) hold a price, fee, "free" or hours; the other 37
hold only addresses, phone numbers and links. For a run after 1 January, re-read the pages by hand
shortly before it, most likely to have changed first:

1. Philadelphia Zoo hours (`find-4`, its question says "right now"); national park passes
   (`find-15`); PA birth and death certificates (`find-8`, `extract-5`, `extract-7`, `compare-9`,
   `compare-25`); CA birth record (`find-27`, `compare-25`); Liberty ferry (`find-10`, `compare-6`).
2. The other price and hours pages, those used by several cases first.
3. The pages that hold only "free".

A changed page: correct the expectation **before** the run, from the page alone, in its own pull
request with the quote and a new `as_of`. Never change an expectation for a run that has
happened. For a mismatch found afterwards, open the page: it still shows the expected value, so
the error is ours; it shows the model's value, so record "stale fact" with quote and date; it
shows neither, so it counts as wrong. Check the "correct" answers on changed pages too: matching
an outdated price is an error. Report the raw score first and the stale cases beside it. A false
VERIFIED caused by a stale fact still fails the gate until the owner accepts it.

**Abort criteria.** The run stops itself on the conditions under "The run stops itself". A
person cancels it (`gh run cancel <run id>`) only when:

- a second `Live benchmark` run is queued or in progress, or it runs on another commit than
  intended;
- the AI Studio or Tavily page shows any charge, or a project other than the free one in use;
- a log line shows a key, an objective, or page text beyond the short values a `FAIL` line compares
  (`'$25' != '$29'`); those are expected.

A false VERIFIED is not a reason to cancel: the gate is lost, but the full list of failures is
what the fixes need.

After an abort: keep the `heldout` artifact, do not start another run, report what happened. A new
run needs a new go.

**3. Read the log and the `heldout` artifact in this order.** Stop at the first line that
disqualifies the run. A failed smoke stops the run before the benchmark spends anything. A
green run means only that there was no false VERIFIED, not that a gate is met.

| look at | good | if not |
|---|---|---|
| smoke, intent and claims | both `ok` | 402: the key is still billed. 400: an invalid key can give it too, so check the key first, then move to `responseFormat`. 403: key restrictions. 404: model name. 429: quota. Report that, not a score |
| first lines of the report | no `INCOMPLETE` | no gate can be read; report how many cases ran and the `stopped early:` reason |
| `provider failures:` | absent, or only `finish`, `blocked`, `unparseable`, `quote not on the page`, `claim ...` | the score includes provider trouble: name the cases, do not claim a gate |
| `pages not read:` | absent or few | sites refused the runner or were down: a fact missing in such a case is not the model's miss. Name the cases |
| `statuses:` | no `CRASHED` | a bug of ours, named as `worker ...` under `provider failures:`; the other cases are not affected |
| false VERIFIED | 0 | open every such case: compare its values with the live page (facts are as of 2026-12-24 and prices change) and decide product bug, stale fact, or scorer flagging a narrower price |
| correct | 90 or more of 100 | bucket the failures by reason and by task type; each failed line ends with what was asked, confirmed, left unconfirmed and read |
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

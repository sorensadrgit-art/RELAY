# RELAY improvement run — final engineering report (2026-12-27)

Owner directive: autonomous improvement P0–P5, then (second directive) comprehensive QA
and formal OCR review. Single report per the autonomy mode. Everything local: no push,
no merge to main, no deploy, no live benchmark (separately gated), no provider quota
spent, no credentials or security settings changed.

## Ownership (recorded in tasks/IMPROVEMENT-2026-12-27.md, commit 51c852c)

Hermes = implementation owner and orchestrator for this run (supersedes the Claude Code
designation for this pass; Claude Code never ran). MCode and Muse worked as coders in
isolated worktrees with exclusive file ownership; every result was independently
verified by Hermes before integration. Conflict noted and honored: the repo's
independent whole-branch review before PRs — preserved; nothing was pushed or PR'd.

## Result: the review-ready candidate

Branch `improvement/p0-p5-2026-12-27`, head `4445b19`, base `main` = `dcfe48a`
(no drift; verified by ls-remote). All work merged only into this branch.

### P0 — zero false VERIFIED integrity (the headline)

The third live run's only false VERIFIED (heldout navigate-2: Please Touch Museum
hours AND prices) is closed at three enforced layers:

1. Intent (`gemini.py`): a "where do I" objective keeps the model's fact fields after
   `destination_url` instead of discarding them; the prompt names them.
2. Receipt (`verifier.py` + benchmark gate): VERIFIED requires every predicate field;
   a page proving only the destination yields PARTIAL deterministically. Two permanent
   fixture-benchmark cases (navigate-4 full proof, navigate-5 partial) hold the gate.
3. Adversarial tests (7): incomplete answers, misleading quotes, wrong-entity facts,
   contradictions, and model confidence never deciding.

All 100 held-out cases allow PARTIAL, so no expected-correct outcome changed; the
perfect-model ceiling stays 100/100.

### Tier summary

- P1 answer completeness: multi-part coverage enforced (above). Deeper retrieval tuning
  honestly deferred — needs live failure data.
- P2 normalization: day-first dates ("15 March 2027") fixed (RED→GREEN). MCode's
  free-rule audit: 27 adversarial cases stay unconfirmed (trials, memberships, Spanish,
  free-with-purchase, groups); one conservative wording added ("an entrance pass is not
  required"), verified by Hermes probes — a gate price on the page still blocks a false
  free. Second Gemini call NOT added (owner-gated; unchanged).
- P3 execution reliability (MCode): lease liveness fence, lease-generation tokens,
  retire_crashed attempt bound, main.py complete/fail on the lease token. RED→GREEN for
  every fix; 42 queue/cancel/orchestrator/lease tests pass.
- P4 frontend (Muse): four a11y fixes (citation accessible names, Stop hidden while
  acknowledged, announced sign-in hints, Try-again recovery) and an audit that found no
  further gaps (reduced motion, focus ring, 44px targets, no truncation of receipt
  values, keyboard order — verified in real browsers). Sign-in investigation documented
  (dev-token paste page only; real Supabase sign-in needs owner-side switches; auth
  boundaries untouched).
- P5 performance: offline measurement — 2.13 model calls/task, 0.80 searches/task,
  2.27 page fetches/task; the P0 fix costs zero extra model calls. Live-run reference:
  ~11.8k input tokens/case. Real page-size distribution unmeasured (needs live run).

### Full QA matrix on the final tree (every command run, none skipped silently)

| gate | command | result |
|---|---|---|
| unit | uv run pytest tests/unit -q | PASS 5123 |
| integration (serial) | uv run pytest tests/integration -q | PASS 182 |
| fixture benchmark | scripts/benchmark.py | PASS 15/15, 0 false VERIFIED |
| browser security | RELAY_BROWSER_EXECUTABLE=google-chrome pytest tests/browser | PASS 18 |
| web unit | npm test | PASS 88 (18 files) |
| web lint/typecheck | npm run lint / typecheck | PASS |
| web audit | npm audit --omit=dev --audit-level=high | PASS 0 vulns |
| type drift | npm run gen + git diff | PASS none |
| web build | npm run build | PASS |
| e2e (real API+worker) | npx playwright test | PASS 7 (incl. keyboard-only) |
| cross-engine matrix | engines.spec.ts x3 browsers | PASS 24/24 (390/768/1440, keyboard, reduced motion) |
| staging compose | compose config + up + smoke | PASS (health, round trip, cancel, 401, logs clean) |
| recovery drill | worker-kill + full-server-loss | VALID PASS (receipts unchanged, 21 policies restored) |
| Python lint/format/types | ruff / ruff format / mypy | PASS |

Invalid runs honestly discarded: the first staging rehearsal (port conflict — its
checks hit the wrong stack) and the second's recovery phase (token export bug). Only
the fail-fast run with every check named ok counts.

### OCR review — formal, delegation mode, two rounds, CLEAN

Binary ocr v1.15.2 (sha256 recorded) is installed but not signed in to any LLM, so
native OCR model review is unavailable — reported as a limitation, never claimed. The
official delegation mode was used: OCR selects files/rules (7→9 reviewable files,
coverage 100%, 0 skipped), the host model reviews. Findings F1–F7 all resolved:
F1 main.py lease token (fixed, RED tests), F6 cases.json churn (fixed, gate re-run),
F7 setState-in-effect (fixed, lint gate found it). Non-blocking notes F2/F3/F5 recorded.
Full record: OCR-REVIEW-2026-12-27.md (this directory). MCode also ran its own OCR
delegate review on its branch — no defects.

### Agent verification (nothing taken on trust)

MCode: MC-P3-1 (3 defects RED→GREEN), lint fix, MC-P2-1 + lease follow-up — all
re-verified by Hermes (tests re-run, probes, diff review) before integration.
Muse: MU-P4-1, MU-P4B — re-verified (88/88, real-browser audit, diff review).
Both agents' sessions confirmed available and metered before first use; Muse's first
launch failed on a CLI flag error (my mistake), relaunched cleanly.

### Free-tier consumption

ZERO Gemini requests, ZERO Tavily credits. All provider interactions were mocks and
fixtures. MCode/Muse used their own subscriptions for coding assistance, not RELAY's
providers. No new subscriptions, installs of paid services, or billing.

### Blocked / gated items (honest list)

1. Soren QA Lab: "Origin not authorized; add it on QA host first" — owner-side action;
   worked around with the local Playwright 3-engine matrix (above), which covers the
   same ground except QA-Lab-specific profiles (foldable/ultrawide untested).
2. Live benchmark: separately gated by the owner; ready-to-run request below.
3. Second Gemini "free" call: owner-gated; not added.
4. Real sign-in page: needs owner Supabase switches (anonymous off, invites, SMTP).
5. Native OCR model review: no authenticated OCR LLM provider (delegation used).
6. PR #42 findings: reported privately to the owner only (see the private section of
   the end-of-run message; kept out of all commits and public artifacts).
7. P1 retrieval depth beyond multi-part coverage: needs live failure data.

## Ready-to-approve live benchmark request (NOT run)

One run of live.yml on this branch after the owner's "Facts that age" page re-checks
(if after 1 January). Expected spend: ~402 Gemini requests (ceiling 360 + retries),
~106–226 Tavily credits, within standing caps (verify the day's remaining Gemini quota
first with `scripts/benchmark.py --plan`). It would measure what P0/P2 actually
gained, including navigate-2 reading PARTIAL. Unseen-question set: ~100 fresh cases at
the 30/25/25/20 mix including several multi-part NAVIGATE cases, facts re-verified by
fetch at a fresh as_of, scored by the existing harness with a blind second reader on
false-VERIFIED lines.

### What this run would specifically measure (post e12bd72)

- The F1 guard against live models: navigate cases must now prove the objective's named
  facts even when the model replies destination-only (the third live run's one false
  VERIFIED case, navigate-2, should read PARTIAL or VERIFIED-with-facts, never
  destination-only VERIFIED).
- The F6 occasion rule against real pages (holiday/late-night hours lines).
- Day-first dates against real phrasings.
- Whether the prompt change (facts listed after destination_url) is followed by the
  live model — now unimportant for correctness (the guard covers it) but useful signal.

## Next actions

1. Owner: authorize QA Lab origin (optional) and/or the live benchmark above.
2. Owner: review this branch; the repo's independent whole-branch review before any PR
   remains to be arranged (that reviewer has not been chosen).
3. Then: PR from this branch (no merge without the owner's go), live run, and the
   unseen-question set for the release gate.

## Live benchmark — approved but BLOCKED on execution credentials (2026-12-27)

The owner approved the live benchmark. Every authorized execution path was checked
and is blocked by missing credentials, none of which this run may create, guess or
handle:

1. GitHub Actions dispatch (the documented path): `gh` CLI is not installed; no
   GITHUB_TOKEN (only a commented example in the agent env), no SSH keys, no GitHub
   App credentials (all empty); the unauthenticated API answers "Requires
   authentication" on workflow dispatch. The repo is public read-only to us.
2. Local run of `scripts/benchmark.py --live`: needs RELAY_GEMINI_API_KEY and
   RELAY_TAVILY_API_KEY; docs/OWNER_SETTINGS.md confirms they are repository secrets
   (GitHub-side only) — neither exists on this machine.
3. No GitHub connector is configured in the agent's managed connections.

TO UNBLOCK (owner, one of):
- Start the run yourself: GitHub → Actions → Live benchmark → Run workflow
  (rpm=10, tpm=125000, max_page_chars=60000) on branch
  `improvement/p0-p5-2026-12-27`; I will then read the public run result via the API
  and verify the report against the gates, or
- Install/authenticate `gh` (`gh auth login`) or set GITHUB_TOKEN in the agent env
  with workflow-dispatch permission for this repo, or
- Provide the two provider keys in the agent environment for a local run (the keys
  would then exist outside repository secrets — note OWNER_SETTINGS' advice to keep
  them in an environment instead).

Zero provider quota was spent; nothing was dispatched, pushed or merged.

# OCR review record — improvement run 2026-12-27

## Round 3: independent whole-branch review (the repo's required pre-PR review)

Per the repository's rule (independent whole-branch review before any PR) and the
ocr-code-review skill (independence = reviewing someone else's work), two reviewers
were assigned cross-wise so no file was reviewed by its author:

- **MCode (adversarial pass) REV-MC** reviewed Hermes' and Muse's 16 files: 13 findings
  (F1-F13), 0 skipped. Evidence: review-mcode-independent.md.
- **Muse (cross review) REV-MU** reviewed MCode's 6 files: 0 findings, adversarial
  analysis recorded for every angle (identity-half reachability, prefix collision,
  regex over-breadth, RED validity). Evidence: review-muse-independent.md.

Hermes (implementer) independently reproduced every actionable finding before fixing:

- F1 (high) CONFIRMED: a model replying destination_url-only keeps a destination-only
  predicate — the forcing cannot invent unnamed facts. Fix: honest comment; the
  degradation path is PARTIAL with "Not published" rows. (Full closure of the
  model-dependence needs the prompt to be believed by the live model — a live-run
  measurement, not a code fix.)
- F2 (medium) CONFIRMED by repro (TypeError on 123; char-split on "hours"). Fix:
  validation precedes the forcing; MalformedOutput instead; 6 regression tests.
- F3 (high) CONFIRMED: _DATE had no day-first alternative, so day-first PAGE dates
  were never collected. Fix: collection regex extended; 3 regression tests incl.
  page-side proof.
- F4 (medium) CONFIRMED: navigate-5 could not discriminate. Fix: strengthened
  expectation; the strengthening immediately caught a fixture error (the case reused
  the museum page, so the greer destination was not on the page it served) — fixed with
  a dedicated greer_visit page. Benchmark 15/15, 0 false VERIFIED; the gate now
  genuinely discriminates.
- F5 (medium) CONFIRMED: failed Stop shared the load-error state; Try-again reloaded
  and cleared the receipt. Fix: separate cancelError state, alert and retry-stop.
- F6 (medium) CONFIRMED and strengthened: the old test passed for the wrong reason. The
  strengthened test exposed a REAL RESIDUAL: special-event hours are confirmed as the
  museum's hours (VERIFIED). Recorded as a known residual: occasion-vs-schedule
  disambiguation needs free.py-class rule design; the test pins the current behavior
  and must flip to PARTIAL when the residual is fixed.
- F7 (low) CONFIRMED: tautological assertion replaced; the tightened test revealed the
  true (strictest) semantics — a contested predicate field confirms nothing.
- F13 (low) CONFIRMED: vacuous-pass risk removed; the orb's presence is asserted.
- F8-F12 (low): recorded in the reviewer's evidence; F10's trailing-newline churn in
  find.json and F11's fixture-order fragility are noted as maintenance items.

Post-fix gates on head 2d0e841: unit 5131, integration 182, benchmark 15/15 with
0 false VERIFIED, browser 18, web 88, ruff/format/mypy, eslint/tsc — all green.
Round-3 confirmation pass by the independent reviewer (REV-MC2) on the fix hunks:
6 CONFIRMED-FIXED (F2, F3, F4 incl. a flipped-fixture discrimination proof, F5, F7,
F13), 2 refuted (F1 — the comment still overclaimed; F6 — the residual rewrite was
itself tautological), 5 new defects in the fix hunks (N1-N5). All five N-defects were
then fixed (head 3e38f3d): honest residual comment, trailing newline, cancel-failure
regression tests, strict-xfail wiring for the F6 flip promise, price/month guard for
day-first dates. Final gates on 3e38f3d: unit+browser 5149 passed + 1 xfailed (the
pinned F6 residual), integration 182, benchmark 15/15 with 0 false VERIFIED, web 90,
ruff/format/mypy/eslint/tsc — all green. Evidence: review-mcode-confirmation.md.

OPEN RESIDUALS carried forward (recorded, not hidden):
1. Model-dependence of the P0 fix (F1): CLOSED at e12bd72 — the objective's own fact
   words now structurally join the predicate (guard in propose_intent, restricted to
   "where do I" questions so pure navigation is unaffected); the reviewer's exact
   navigate-2 scenario is a regression test.
2. Occasion-vs-schedule hours (F6): CLOSED at e12bd72 — occasion-qualified hours
   quotes confirm nothing (uncertain row with the reason); the schedule's own
   vocabulary stays confirmed; the strict xfail is now a passing test.
3. F8-F12 low notes and the maintenance items (fixture-search ordering, churn style)
   remain open as low-priority maintenance.

## Round 2 (final integrated candidate, commit 1c80c86)

After integrating MCode's P2/P3 follow-ups (free-rule wording + audit, main.py lease
token) and fixing F6/F7, the preview over dcfe48a..HEAD shows 9 reviewable files.
Both newly reviewable files were reviewed in this round:

- `services/worker/relay_worker/main.py` (+2/-2): complete/fail now present
  `job.leased_by` (the lease-generation token) instead of the bare worker id — closes
  F1. Verified: 2 stale-generation RED tests (tests/integration/test_main_lease.py)
  pass; `worker_id` remains legitimately used by `lease_job()`.
- `services/worker/relay_worker/verification/free.py` (+8): "an entrance pass is not
  required" read as free entrance under the same limits. Verified with decisive
  probes: intended wording confirms; a gate/ticket price on the page still blocks it
  (admission_priced); "on Sundays"/"for members" variants stay unconfirmed. The
  27-case adversarial audit (trials, memberships, Spanish, free-with-purchase,
  groups) stays unconfirmed on every row.

The other 7 files carry the same hunks reviewed in round 1 plus the F7 fix in
page.tsx (state resets moved from the effect body into the retry callback; lint
clean, 86/86 tests). No new findings. Coverage: 9/9 reviewable, 0 skipped.
Excluded (19): tests, fixtures, evidence docs, board — exercised by suites.

**Open findings after round 2: none blocking.** F2, F3, F5 remain recorded as
non-blocking notes. Status: CLEAN.

## Round 1 (integration commit f49a8f0) — original record below

## Mode and provenance

- OCR CLI: `open-code-review v1.15.2 (e5fa828b)` at /usr/local/bin/ocr, binary
  sha256 298a7fde6d3f9b9fe16f0fd29e280f2cfb1e1386a9fae2956a7ae3020dce4e2a
  (as installed and verified in /root/soren-ocr-vps-20261226/FINAL-REPORT.json).
- **Delegation mode** (`ocr delegate preview` / `ocr delegate rule`), per the official
  open-code-review-delegate skill: OCR selects files and resolves rules; the host agent
  (Hermes, GLM-5.3) performs the model review. No OCR-native LLM is configured
  (`ocr auth status`: not signed in; prior report's `model_review_verified: false`
  reflects that, and this run does not claim a native OCR model review).
- Free: zero paid model calls; the review ran inside this session's own context.
- Scope: integration branch `improvement/p0-p5-2026-12-27` at commit `f49a8f0`,
  range `dcfe48a..HEAD`.
- Preview: mode=range, merge_base=dcfe48a, total_files=22, reviewable=7, excluded=15
  (tests, fixtures, docs, board — excluded by OCR's rules).

## Coverage

| path | status | reviewed |
|---|---|---|
| services/worker/relay_worker/queue.py | modified (+36/-11) | yes |
| services/worker/relay_worker/providers/gemini.py | modified (+15/-3) | yes |
| services/worker/relay_worker/verification/verifier.py | modified (+6) | yes |
| apps/web/app/task/[id]/page.tsx | modified (+22/-3) | yes |
| apps/web/app/signin/page.tsx | modified (+3/-1) | yes |
| apps/web/components/receipt/Receipt.tsx | modified (+3/-1) | yes |
| benchmark/cases.json | modified (+220/-125, formatting churn; +2 cases) | yes |

reviewed_files 7/7, skipped 0, coverage_rate 100% of reviewable files.
Excluded files (15) were not reviewed per OCR rules (tests/fixtures/docs); their
behavior is covered by the executed suites, not by this review.

## Findings

- **F1 (high, queue/main.py):** `run_once` calls `complete`/`fail` (main.py:81,98) with
  the bare `worker_id`, so the lease-generation fence added in queue.py does not bind on
  that path: a worker that lost its lease to a re-lease by the *same* worker id (post
  crash, generation bumped) could still complete/fail the newer generation's job. The
  orchestrator paths pass `job.leased_by` (the token) correctly; only main.py lags.
  Action: pass `job.leased_by` — assigned to MCode (MC-P2 follow-up), RED test required.
- **F2 (medium, note only):** `retire_crashed` holds the task-row lock across the job
  UPDATE and `fail_task`; conditions are re-checked in the UPDATE (sound), lock hold time
  slightly extended. No action.
- **F3 (low):** gemini.py NAVIGATE fallback with empty model predicate yields
  `["destination_url"]` — intended. Duplicate fields in a model predicate persist;
  harmless (verified build_receipt groups by field).
- **F4 (low, security):** day-first date regex falls through safely on non-month words;
  queue.py SQL uses bound parameters only; the two S608 suppressions interpolate a
  module-level constant (`_FENCE`), not request input — sound.
- **F5 (low, a11y):** the new "Try again" button renders without moving focus; keyboard
  users tab from the top. Minor; noted for the UX pass.
- **F6 (medium, maintainability):** benchmark/cases.json was rewritten with different
  indentation (+220/-125 for a 2-case addition). Future edits should preserve the
  original style to keep diffs reviewable. No behavior change (verified: re-parse
  identical except the two added cases).

## Material behavior changes (intentional, no defect)

1. A NAVIGATE receipt that proves only the destination is now PARTIAL, never VERIFIED
   (gemini.py success_predicate change) — the P0 fix; every held-out case allows PARTIAL,
   so no expected-correct outcome changes.
2. `jobs.leased_by` now carries a generation suffix ("host:pid#3"). Consumers: queue.py
   (author), orchestrator (passes through to fenced writers), one telemetry span that
   logs it as worker.id (shape change in logs only, attribute is allowlisted), and
   test_cancel.py which sets a plain id (still matches the identity half of _FENCE).
   No other consumer exists (grep verified).
3. Day-first spelled dates ("15 March 2027") now normalize to ISO; numeric date forms
   keep US order.

## Limitations

- Native OCR model review (OCR's own LLM pipeline) was NOT run: no provider is
  authenticated, and configuring one is outside this run's authorization. This record
  is a delegation-mode review by the host model, which the official skill documents as
  the supported keyless path.
- The 15 excluded files (tests, fixtures, evidence docs) were not line-reviewed here;
  they are exercised by the executed test suites recorded in REPORT.md.
- One reviewer (the host agent) — not the independent second reviewer the release
  phase will want.

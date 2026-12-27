# OCR review record — improvement run 2026-12-27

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

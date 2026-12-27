# RELAY improvement task board — 2026-12-27 run

Owner of the board: Hermes (implementation owner for this run, per
tasks/IMPROVEMENT-2026-12-27.md). Updated after every task state change so progress
survives context loss. Status: BACKLOG → READY → ASSIGNED → IMPLEMENTING → TESTING →
VERIFIED.

| ID | tier | task | engineer | files owned | status | evidence |
|---|---|---|---|---|---|---|
| T-P0-1 | P0 | Multi-part NAVIGATE false VERIFIED: RED + fix in gemini.py (fact fields stay in the predicate) | Hermes | providers/gemini.py, test_gemini_provider.py, test_workflows.py | VERIFIED | commit 15a3b46; 5085 unit, 180 integration, ceiling 100/100 |
| T-P0-2 | P0 | Adversarial tests: incomplete, misleading, wrong-entity, contradictory, model-confidence | Hermes | test_verifier.py | VERIFIED | 7 tests in 15a3b46 |
| T-P0-3 | P0 | Claim-coverage audit (predicate completeness at receipt level) | Hermes | verifier.py (read; rule already sound) | VERIFIED | coverage pinned by navigate-4/5 benchmark gate cases (0 false VERIFIED) |
| T-P1-1 | P1 | Answer completeness: multi-part coverage enforced at 3 layers; permanent fixture gate cases | Hermes | benchmark/cases.json, fixtures | VERIFIED | 15/15 benchmark, 0 false VERIFIED |
| T-P2-1 | P2 | Day-first date normalization (Hermes, done); free-rule safety audit (MCode, in flight) | Hermes + MCode | verifier.py (Hermes, 31ed583); free.py + test_free_rule_audit.py (MCode) | PARTIAL | day-first dates VERIFIED; MCode audit running |
| T-P3-1 | P3 | Queue lease fencing, generation tokens, retire_crashed (MCode) + main.py token follow-up (in flight) | MCode | queue.py, test_queue.py, main.py (2 lines) | VERIFIED (first 3) | 28 tests RED→GREEN; commits 2b31d0f/350d6c9/0fee7e4; integrated f9943ef |
| T-P4-1 | P4 | Receipt/cancel/recovery accessibility (Muse) | Muse | apps/web pages/components | VERIFIED | 86/86 tests, tsc clean; commit 6713e58; integrated f49a8f0 |
| T-P4-2 | P4 | Sign-in investigation (no code) | Muse | evidence doc | VERIFIED | docs/evidence/improvement/muse-p4.md §MU-P4-2 |
| T-P4-3 | P4 | Responsive/keyboard/reduced-motion audit (Muse, second dispatch) | Muse | apps/web app/** | ASSIGNED | in flight (muse-p4b.md) |
| T-P5-1 | P5 | Offline per-task cost measurement | Hermes | measurement scripts (scratch) | VERIFIED | 2.13 model calls/task, 0.80 searches/task, 2.27 fetches/task |
| QA-1 | QA | Full offline QA matrix on integrated branch | Hermes | — | TESTING | unit/integration/benchmark/browser/web/e2e PASS; staging rerun in flight |
| OCR-1 | QA | OCR review (delegation mode) of integrated branch | Hermes | docs/evidence/improvement/OCR-REVIEW-2026-12-27.md | VERIFIED | 7/7 reviewable files, findings F1–F6, coverage 100% |
| OCR-2 | QA | Fix actionable OCR/QA findings | Hermes/MCode | F6 cases.json style (done, gate re-run 15/15); F7 setState-in-effect (done, lint clean); F1 main.py lease token (MCode, in flight) | TESTING | F6, F7 VERIFIED; F1 assigned |

File-ownership rule: no two agents touch the same file. Where tests overlap
(tests/unit/test_verifier.py), T-P2-1 owns a NEW test file
(tests/unit/test_free_rule_audit.py) to keep ownership disjoint.

## Integration order

P0 (Hermes) → P1 (Hermes) → P2+P3 (MCode, parallel) → P4 (Muse) → P5 (Hermes).
Integration branch: `improvement/p0-p5-2026-12-27` (this repo's checked-out branch).
Tier checkpoints recorded in docs/evidence/improvement/REPORT.md.

## Database isolation (owner's QA directive)

relay_hermes (Hermes suites), relay_mcode (MCode), relay_muse (Muse), relay_e2e
(local e2e stack), relay_test (shared, serial single-suite runs only). KNOWN LIMIT:
Postgres roles are cluster-global, so a suite's conftest `ALTER ROLE` can break
another suite's worker password mid-run; re-set the role password before starting a
stack that needs it.

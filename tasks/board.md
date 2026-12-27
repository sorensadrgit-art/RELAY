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
| T-P1-1 | P1 | Answer completeness: multi-part coverage at 3 layers; permanent gate cases | Hermes | benchmark/cases.json, fixtures | VERIFIED | 15/15, 0 false VERIFIED; deeper retrieval deferred (needs live data) |
| T-P2-1 | P2 | Day-first dates (Hermes) + free-rule safety audit (MCode) | Hermes + MCode | verifier.py 31ed583; free.py + test_free_rule_audit.py | VERIFIED | 27 adversarial cases unconfirmed; 1 wording added, Hermes-verified |
| T-P3-1 | P3 | Queue lease fencing, generation tokens, retire_crashed + main.py token | MCode | queue.py, test_queue.py, main.py | VERIFIED | all 4 fixes RED→GREEN incl. main.py lease token (3e9bf96); 42 tests |
| T-P4-1 | P4 | Receipt/cancel/recovery accessibility (Muse) | Muse | apps/web pages/components | VERIFIED | 86/86 tests, tsc clean; commit 6713e58; integrated f49a8f0 |
| T-P4-2 | P4 | Sign-in investigation (no code) | Muse | evidence doc | VERIFIED | docs/evidence/improvement/muse-p4.md §MU-P4-2 |
| T-P4-3 | P4 | Responsive/keyboard/reduced-motion audit (Muse) | Muse | apps/web app/** | VERIFIED | no gaps found in real-browser audit; 2 regression tests (88/88); integrated ff53587 |
| T-P5-1 | P5 | Offline per-task cost measurement | Hermes | measurement scripts (scratch) | VERIFIED | 2.13 model calls/task, 0.80 searches/task, 2.27 fetches/task |
| QA-1 | QA | Full offline QA matrix + cross-engine matrix on final tree 4445b19 | Hermes | — | VERIFIED | all gates PASS; see docs/evidence/improvement/REPORT.md; QA Lab blocked on origin auth, local 3-engine matrix used |
| OCR-1 | QA | OCR review (delegation mode) of integrated branch | Hermes | docs/evidence/improvement/OCR-REVIEW-2026-12-27.md | VERIFIED | 7/7 reviewable files, findings F1–F6, coverage 100% |
| OCR-2 | QA | Fix actionable OCR/QA findings | Hermes/MCode | F1 (MCode, done: 3e9bf96), F6 (done), F7 (done) | VERIFIED | OCR round 2 CLEAN at c61c70b |

File-ownership rule: no two agents touch the same file. Where tests overlap
(tests/unit/test_verifier.py), T-P2-1 owns a NEW test file
(tests/unit/test_free_rule_audit.py) to keep ownership disjoint.

## Integration order

P0 (Hermes) → P1 (Hermes) → P2+P3 (MCode, parallel) → P4 (Muse) → P5 (Hermes).
Integration branch: `improvement/p0-p5-2026-12-27` (this repo's checked-out branch).
Tier checkpoints recorded in docs/evidence/improvement/REPORT.md.

## Final state (2026-12-27, head 7c00593)

Both review residuals CLOSED and independently re-reviewed:
- F1 objective-word guard: CLOSED (e12bd72), confirmed closed-clean by the independent
  reviewer (REV-MU2); boundary verified against all 100 held-out cases (guard fires on
  25/25 NAVIGATE, 0/30 FIND).
- F6 occasion hours: CLOSED (e12bd72) + the reviewer's festival-clause hole fixed
  (7c00593).
Review rounds: OCR delegation x2 (CLEAN) + independent whole-branch (cross-assigned,
13 findings, all resolved) + confirmation pass (6 fixed/2 refuted/5 new, all resolved)
+ residual re-review (closed, one minor hole fixed). Reviewer auth note: MCode's
session expired before REV-MC3 (reported, not retried with credentials); Muse took the
final review with equal independence (the hunks are Hermes' work).
Final gates: unit 5151, integration 182, benchmark 15/15 (0 false VERIFIED), browser
18, web 90, e2e 15/15, ruff/format/mypy/eslint/tsc green.
Remaining, owner-gated: live benchmark (request in REPORT.md), fresh-question set,
QA Lab origin, PR from this branch.

## Database isolation (owner's QA directive)

relay_hermes (Hermes suites), relay_mcode (MCode), relay_muse (Muse), relay_e2e
(local e2e stack), relay_test (shared, serial single-suite runs only). KNOWN LIMIT:
Postgres roles are cluster-global, so a suite's conftest `ALTER ROLE` can break
another suite's worker password mid-run; re-set the role password before starting a
stack that needs it.

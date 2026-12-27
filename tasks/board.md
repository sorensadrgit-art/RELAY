# RELAY improvement task board — 2026-12-27 run

Owner of the board: Hermes (implementation owner for this run, per
tasks/IMPROVEMENT-2026-12-27.md). Updated after every task state change so progress
survives context loss.

| ID | tier | task | engineer | files owned | status | evidence |
|---|---|---|---|---|---|---|
| T-P0-1 | P0 | Multi-part NAVIGATE false VERIFIED: RED test + fix in `gemini.py::propose_intent` (keep requested fact fields in the predicate alongside `destination_url`), prompt update | Hermes | services/worker/relay_worker/providers/gemini.py, tests/unit/test_gemini_provider.py, tests/integration/test_workflows.py | BACKLOG | — |
| T-P0-2 | P0 | Adversarial tests: incomplete answers, misleading quotes, wrong-entity facts on multi-part requests | Hermes | tests/unit/test_verifier.py | BACKLOG | — |
| T-P0-3 | P0 | Claim-coverage audit: receipt must not be VERIFIED while any requested fact is unproven (predicate completeness) | Hermes | services/worker/relay_worker/verification/verifier.py | BACKLOG | — |
| T-P1-1 | P1 | Retrieval/answer completeness improvements from the third live run's failure buckets (12 "other" cases) | Hermes | worker retrieval paths | BACKLOG | — |
| T-P2-1 | P2 | Normalization: equivalent hours/address/date/price representations; "free" misclassification audit | MCode | verification/free.py, tests/unit/test_verifier.py (new file only) | BACKLOG | — |
| T-P3-1 | P3 | Execution reliability audit: queue lease/retry/cancel/duplicate/idempotency/worker-crash contamination | MCode | services/worker/relay_worker/queue.py, tests/integration/test_queue.py | BACKLOG | — |
| T-P4-1 | P4 | Frontend: verified/partial/blocked states, receipt presentation, keyboard/screen-reader, reduced motion, responsive layouts | Muse | apps/web/** (UI components only) | BACKLOG | — |
| T-P4-2 | P4 | Sign-in experience investigation (documented, no auth boundary changes) | Muse | apps/web sign-in components | BACKLOG | — |
| T-P5-1 | P5 | Performance/cost measurement: search+model requests per task, token use, latency (offline fixtures only) | Hermes | benchmark harness | BACKLOG | — |

File-ownership rule: no two agents touch the same file. Where tests overlap
(tests/unit/test_verifier.py), T-P2-1 owns a NEW test file
(tests/unit/test_free_rule_audit.py) to keep ownership disjoint.

## Integration order

P0 (Hermes) → P1 (Hermes) → P2+P3 (MCode, parallel) → P4 (Muse) → P5 (Hermes).
Integration branch: `improvement/p0-p5-2026-12-27` (this repo's checked-out branch).
Tier checkpoints recorded in docs/evidence/improvement/REPORT.md after each tier.

# REV-MU: independent cross review of MCode's work (read-only, no fixes)

Reviewer: Muse (independent, adversarial). Author of reviewed code: MCode.
No source files were modified; this evidence file is the only write.

## Provenance

- Worktree: `/root/relay-improvement/wt-rev-muse`, branch `review/muse-cross`, pinned at
  `0ce206cbb24784eae0ba977c2d3071c0f9547ae5`; base `dcfe48a26f69f36e6e12d52d15cd94369276f57c`.
- Mode: `range` (from `dcfe48a26f69f36e6e12d52d15cd94369276f57c` to
  `0ce206cbb24784eae0ba977c2d3071c0f9547ae5`).
- OCR tool: `open-code-review v1.15.2 (e5fa828b) linux/amd64` (`ocr --version`).
- Offline proof:
  - `unshare --net ocr delegate preview ...` was attempted first and refused by the
    sandbox: `unshare: unshare failed: Operation not permitted`. No network namespace
    could be created, so namespace isolation was unavailable, not skipped by choice.
  - Fallback (still fully local, no model calls): `OCR_NO_UPDATE=1 ocr delegate preview
    --repo . --format json --from dcfe48a26f69f36e6e12d52d15cd94369276f57c
    --to 0ce206cbb24784eae0ba977c2d3071c0f9547ae5` → `reviewable_count: 9`,
    `excluded_count: 22`; all three batch source paths are in `reviewable_files`
    (`queue.py`, `main.py`, `verification/free.py`), and all three batch test paths are
    listed under `excluded_files` with `exclude_reason: default_path` (tests are OCR-excluded
    by default, hence the direct review below).
  - `OCR_NO_UPDATE=1 ocr delegate rule ... <three batch source paths>` → one group
    (`group_id: 1`, `source: system`) covering exactly the three batch source files.
  - No live model calls, no provider config, no `ocr delegate review` run. Selection and
    rule outputs above are local-only proof.
- Diff source of truth: `git --no-pager diff --no-ext-diff --no-textconv --no-color
  dcfe48a26f69f36e6e12d52d15cd94369276f57c..0ce206cbb24784eae0ba977c2d3071c0f9547ae5 -- <paths>`
  for all six batch paths, plus `git log --oneline dcfe48a..0ce206c -- <batch paths>`
  (4 queue/free commits: `350d6c9`, `0fee7e4`, `2f8c46b`, `3e9bf96`) and
  `git show dcfe48a:...` for the pre-fix `queue.py`/`main.py`. Full current files read:
  `queue.py` (174 lines), `main.py` (182 lines), `free.py` (1207 lines, in two windows),
  plus `orchestrator.py` heartbeat call sites and `verifier.py` `FREE_VALUE` consumers
  (`normalize`, `_value_in_excerpt`) and `benchmark.py:578` to check consistency.

## Coverage

| Path | Review kind | What was read | Verdict |
|---|---|---|---|
| `services/worker/relay_worker/queue.py` | OCR-reviewable | Full diff + full file + base version + `_FENCE` callers | No defect filed (see analysis 1–5) |
| `services/worker/relay_worker/main.py` | OCR-reviewable | Full diff + full file + base hunk | No defect filed (see analysis 6) |
| `services/worker/relay_worker/verification/free.py` | OCR-reviewable | 8-line diff + full file incl. `_Fee` verdict/limits + `FREE_VALUE` consumers | No defect filed (see analysis 7–9) |
| `tests/integration/test_queue.py` (new hunks) | Direct | Full new-hunk diff, incl. updated `_drain`/reclaim asserts | Strong; 2 RED-valid, 3 regression guards (see analysis 10) |
| `tests/integration/test_main_lease.py` | Direct | Whole new file (67 lines) | RED-valid, strong asserts (see analysis 10) |
| `tests/unit/test_free_rule_audit.py` | Direct | Whole new file (118 lines) | RED-valid positive tests, strong negative pins (see analysis 10) |

Out-of-batch files touched only to rule out caller paths: `orchestrator.py` (all six
`heartbeat` sites pass `job.leased_by`), `verifier.py` (`FREE_VALUE`/`means_free` routing),
`benchmark.py:578`. Pre-existing `test_inputs.py` bare-`"w-test"` `complete()` calls were
not re-reviewed; they pass post-fix only through the deliberate identity half (analysis 1).

## Adversarial analysis (checklist mapped to findings: none filed)

1. Identity half reachability (`queue.py:30-32`). The `_FENCE` OR branch
   (`left(leased_by, ...) = :w || '#'`) still authorizes any live generation to a caller
   presenting the bare worker id. Post-fix **no production caller does that**: `main.py`
   passes `job.leased_by` at both sites and all six `orchestrator.py` heartbeat sites pass
   `job.leased_by` (verified by search). The branch is load-bearing only for pre-existing
   tests (`test_queue.py:91-98,111,147,176`, `test_inputs.py:125,146`), which is why they
   still pass. Enforcement of token discipline therefore lives in the callers, not the
   SQL. Filed as **observation, not a defect**: the branch is documented in the code comment
   as intentional compat, removing it would break the old tests, and with the liveness half
   (item 3) no two generations of one worker can both be live (re-lease requires expiry).
2. Prefix misfire (`queue.py:31`). Disproved: the fence compares against `:w || '#'`, so a
   worker id that is a string prefix of another (`w-a` vs `w-a-b`, `w` vs `w-a`,
   `host:1` vs `host:10`) cannot collide — the delimiter position differs. Real worker ids
   (`host:pid`) never contain `#`; a token passed where a bare id belongs cannot match the
   identity half either (`left(leased_by, len(token)+1)` vs `token || '#'` never equal for a
   live row). No finding.
3. Liveness coverage (`queue.py:101,125-126,169-170`). `heartbeat`, `fail`'s locking
   `SELECT ... FOR UPDATE`, and `_fenced_update` (hence `complete` and both `fail`
   write paths) all require `state = 'leased' AND lease_until > now()`. `lease_job`
   reclaims only expired leases; `retire_crashed` acts only on expired max-attempt leases.
   The previously gaps (renew/finish/requeue of an expired, unreclaimed lease) are closed;
   the expired-lease test asserts exactly this. No missing site found. No finding.
4. Concurrency (`queue.py:48-65,68-93,122-130`). `fail` holds the job-row lock across its
   `SELECT FOR UPDATE` → fenced `UPDATE` → `fail_task`, so no TOCTOU inside the
   transaction. `retire_crashed` locks the task row first (`FOR UPDATE OF t SKIP LOCKED`)
   but its job `UPDATE` re-checks `lease_until < now() AND attempt >= :max` and returns
   `False` on `rowcount != 1` (pre-fix returned `True` unconditionally after a missed
   `UPDATE` — fixed). Lock-ordering with `main.py`'s success path (task→job) vs `fail`
   (job→task) is pre-existing, narrowed by the new liveness check (expired jobs raise
   `LeaseLost` before touching the task row), and no new deadlock path is introduced. The
   `lease_job` `UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED)` pattern is
   unchanged. No finding.
5. `retire_crashed` semantics (`queue.py:83-93`). Single retire enforced by the job-state
   transition plus `rowcount != 1 → False`; `fail_task` runs only on a real transition, so
   `task.failed` fires exactly once (test asserts one event). The added `attempt >= :max`
   predicate in the `UPDATE` matches the `SELECT`. No finding.
6. `main.py` token passing (`main.py:79-96`). Both sites (`fail` on exception, `complete`
   on success) now pass `job.leased_by`. Search over `services/worker` shows no remaining
   production `complete`/`fail` caller using a bare `worker_id`; `orchestrator.py` never
   called them. The `run_once` stale-generation tests fail on pre-fix code (bare id
   matched the re-leased row) and pass post-fix. The `LeaseLost`-inside-`run_job` path
   (inner `except Exception` catching it, attempting a doomed `fail`, landing in the outer
   `except LeaseLost`) resolves correctly with only a spurious warning log; pre-existing
   behavior, unchanged by this batch. No finding.
7. `free.py` regex over-breadth (`free.py:37-41`). The pattern needs
   `(entrance|entry|admission) (pass|ticket)` + `is/are not required|needed|necessary`,
   so extras like parking/shuttle/Wi-Fi cannot match (they never precede pass/ticket with
   an admission word). The realistic confounders are all pinned by the new tests and
   defeated by existing machinery, verified by reading `_Fee.verdict`/`limited_by`/`priced`:
   day limits (`on Sundays`), audience limits (`for members`), scope limits (`for the
   special exhibit`), and priced surroundings (`Admission: $15`, caught by both
   `limited_by.priced` and `admission_priced`) all force `False`. `_plain` rejects any
   clause with words outside `allowed` (e.g. membership/tour fields, `Sunday`, audience
   tokens). No over-broad match with a confident false-VERIFIED construction was found;
   per precision-over-recall, no finding filed.
8. `admission_priced` / `_as_free` interaction (`free.py:576-580,604-625`). `_as_free`
   applies `_NO_PASS_REQUIRED` before `_NO_FEE`; the replacement (`free entrance`) matches
   neither later pattern, so the rewrite is idempotent. The double application in
   `says_free` (`_as_free(_join_lines(_as_free(text), fee))`) is load-bearing for split
   lines (`An entrance pass\nis not required` joins via `_CONTINUES`, then matches) —
   correct, not a bug. `quoted_free` still gates on `admission_priced`, and the
   `$15`-beside-statement test proves the gate bites for the new wording. No finding.
9. `FREE_VALUE` not extended (`free.py:51-54` vs `verifier.py:163,364`, `benchmark.py:578`).
   Checked and discarded: the claim-value path that matters (`means_free` → `says_free` →
   `quoted_free`) handles the new wording for money claims and for text claims on priced
   fields (all audit fixtures use `*_fee` fields, i.e. `_PRICED_NAME`); `FREE_VALUE` is
   only a normalization/bare-value fast path, and the pre-existing wording
   (`Admission is free`) never matched it either. Behavior is consistent pre/post batch.
   No finding.
10. RED/GREEN test strength. RED-valid (fail on pre-fix, pass post-fix, verified by reading
    both versions): `test_queue.py::test_an_expired_lease_cannot_be_renewed_completed_or_failed`
    (pre-fix had no liveness check), `::test_a_stale_lease_generation_cannot_write_to_a_re_leased_job`
    (pre-fix `leased_by` was the bare id, so both generations matched),
    both `test_main_lease.py` tests (pre-fix bare-id `fail`/`complete` matched the
    re-leased row), and `test_free_rule_audit.py::test_an_entrance_pass_that_is_not_required_is_free_entrance`
    (pre-fix no rule produced `free`; the lookalike `_NOT_NEEDED` is only an aside, never a
    confirmation signal). Regression guards that pass both pre- and post-fix (valid, but
    non-discriminating by construction): `test_a_reclaimed_job_is_only_written_by_its_current_holder`
    (cross-worker fencing predates the batch), `test_a_job_is_completed_once_only`
    (state transition guard predates it), `test_a_killed_worker_is_retired_once_and_the_task_fails_once`
    (same `rowcount` path at exactly `MAX_ATTEMPTS`), `test_a_failed_task_does_not_contaminate`
    (no steal involved). GREEN assertions are strong throughout: they assert post-state in
    the DB (`state`, `leased_by`, `last_error`, `attempt`, event counts, receipt contents),
    not merely absence of an exception. No tautologies found. No finding.

## Material behavior changes (for Hermes / reproducer)

- `jobs.leased_by` now carries the lease generation: `worker_id || '#' || attempt`
  (e.g. `w1#2`) instead of the bare worker id. Any reader parsing `leased_by` as a worker
  id must split on `#` (tests updated exactly this way in `_drain` and reclaim asserts).
- Job writes are now fenced on **both** a live lease (`lease_until > now()`) **and** the
  lease identity (`_FENCE` exact-token OR bare-id-prefix match). Expired-but-unreclaimed
  jobs are unwritable until re-leased; stale generations cannot finish/fail/renew a
  re-leased job when presenting their own token.
- `run_once` (`main.py`) presents the lease token (`job.leased_by`) to `fail`/`complete`.
- `retire_crashed`: the retiring `UPDATE` now also requires `attempt >= MAX_ATTEMPTS`,
  and the function returns `False` (instead of `True`) when the `UPDATE` touches no row.
- `verification/free.py`: `An entrance pass is not required` (and entry/admission ×
  pass/ticket × is/are not required|needed|necessary, singular/plural, optional
  a/an/the/our) now reads as `free entrance`, subject to the same limits as every other
  `free` wording (days, audiences, exhibit scope, priced surroundings).

## Findings

No findings filed. Every checklist item was traced to code and either confirmed correct or
had its suspected defect disproved above. In particular: no reachable production path
passes a bare worker id (item 1), the `#` delimiter defeats prefix collisions (item 2),
liveness is checked at every write site (item 3), the retire window is rowcount-guarded
(items 4–5), the new regex's confounders are all defeated by existing limit/price
machinery (items 7–8), and the RED tests genuinely fail pre-fix while GREEN asserts
check DB state (item 10).

REV-MU: DONE 6 files reviewed, 0 findings, 0 skipped

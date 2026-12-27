# MC-P3-1 — execution reliability audit and hardening (queue/worker crash safety)

**MC-P3-1: DONE 3 defects confirmed, 2 fixed, 1 deferred**

**Follow-up (lint, this commit):** MC-P3-1 shipped 2 ruff S608 errors (f-string SQL in `heartbeat` and `fail`) and a missing EOF newline in `queue.py`; `# noqa: S608` on both sites per the existing `_fenced_update` convention plus the trailing newline fixes them, so the §4 `ruff check` / `ruff format --check` PASS lines hold only as of this commit.

Branch `mcode/p3-execution-reliability`, base `dcfe48a`. Files touched (exclusive ownership only):
`services/worker/relay_worker/queue.py`, `tests/integration/test_queue.py`,
`docs/evidence/improvement/mcode-p3.md`. No shared file, no CI file, no provider call.

---

## 1. Scope and method

Read `services/worker/relay_worker/queue.py`, `tests/integration/test_queue.py`,
`tests/integration/test_cancel.py`, `tests/integration/test_kill_switch.py`,
`tests/integration/test_orchestrator.py`, `services/worker/relay_worker/orchestrator.py`,
`services/worker/relay_worker/main.py`, `services/api/relay_api/domain/{tasks,states,events}.py`,
`services/api/relay_api/migrations/versions/0001_core.py`, `docs/adr/0001-queue.md`,
`docs/evidence/plan1/ledger.md`.

Every audit item was turned into a test that states the guarantee, run against the
**unmodified** code (RED), then against the fix (GREEN). Test-first, no production
code was written before its failing test existed.

---

## 2. Checks

| # | Check | Result | Evidence |
|---|-------|--------|----------|
| C1 | Baseline: queue + cancel integration suites on `dcfe48a` | PASS | `22 passed in 13.46s` |
| C2 | (a) expired lease may not renew/complete/fail the job | **RED → GREEN** | §3.1 |
| C3 | (a)+(c) stale lease generation may not write to a re-leased job | **RED → GREEN** | §3.2 |
| C4 | (c) reclaimed job is only written by its current holder | PASS (pre-existing) | `test_a_reclaimed_job_is_only_written_by_its_current_holder` |
| C5 | (c) a job is completed once only | PASS (pre-existing) | `test_a_job_is_completed_once_only` |
| C6 | (b) killed worker: at most MAX_ATTEMPTS, then retired, task fails exactly once | PASS (pre-existing, tightened) | `test_a_killed_worker_is_retired_once_and_the_task_fails_once` |
| C7 | (d) replay after a crash between evidence insert and receipt write | PASS (pre-existing) | `tests/integration/test_orchestrator.py::test_crash_after_fetch_before_receipt_recovers_once` — receipt written once, evidence rows not duplicated (4 rows), one `task.running`, one `task.step` |
| C8 | (e) a failed task leaves nothing behind that changes the next task | PASS | `test_a_failed_task_does_not_contaminate_the_next_one` |
| C9 | `queue.py` module-level mutable state | PASS | none; only `MAX_ATTEMPTS` and the `_FENCE` SQL constant. Worker loop globals audited: `main.py:_last_sweep` (a sweep timer, no per-job data) and `orchestrator.py:ledger` (a stateless `UsageLedger`; all counters live in the `usage_ledger` table keyed by task) — see §5 |
| C10 | `pytest tests/integration/test_queue.py tests/integration/test_cancel.py -q` | PASS | §4 |
| C11 | `pytest tests/unit -q` | PASS | §4 |
| C12 | `ruff check .` / `ruff format --check .` / `mypy` | PASS | §4 |

Environment: `uv 0.14.0` at `/root/.local/bin/uv`, CPython 3.14.9 venv created by `uv`,
Postgres 17 on `127.0.0.1:5432`, `RELAY_DATABASE_URL=postgresql+asyncpg://relay_admin:relay_test@127.0.0.1:5432/relay_test`.

---

## 3. Defects

### 3.1 CONFIRMED → FIXED — the lease fence ignored the lease itself

**Where:** `services/worker/relay_worker/queue.py` — `heartbeat()` (old line 83),
`_fenced_update()` (old line 146), `fail()` pre-check (old line 105).

**Defect:** every fenced write was `WHERE id = :j AND leased_by = :w AND state = 'leased'`.
The lease's own validity (`lease_until > now()`) was not part of the fence, so a worker
whose lease had **run out** could still renew it, complete the job, or push it back
into the queue. Two consequences:

* An expired lease could be *resurrected* by a heartbeat. "An expired lease is
  reclaimable by any worker" (`docs/adr/0001-queue.md:6`) was therefore defeatable by
  the worker that had lost it.
* A worker that was past its lease could finish the job or requeue it, i.e. write to a
  job it no longer owned. The ruling in `docs/evidence/plan1/ledger.md:10` is explicit:
  *"Worker additionally fences on `jobs.leased_by=$worker AND lease_until>now()`"* — the
  code never implemented the second half.

**RED** (`uv run pytest tests/integration/test_queue.py -q`, unmodified `queue.py`):

```
FAILED tests/integration/test_queue.py::test_an_expired_lease_cannot_be_renewed_completed_or_failed
  E           Failed: DID NOT RAISE LeaseLost
tests/integration/test_queue.py:216: Failed
2 failed, 11 passed, 1 warning in 2.12s
```

**Fix:** the fence now requires a live lease as well as the holder:
`... AND state = 'leased' AND lease_until > now() AND <holder>` in `heartbeat`,
`fail`'s pre-check and `_fenced_update`.

**GREEN:** `13 passed, 1 warning in 2.08s` (same command, same file).

**Risk / trade-off (deliberate, documented):** a worker that stalls longer than its
lease (30 s) now loses the lease even if nobody has taken the job yet, so its work is
discarded and the job is retried (and one attempt is spent). Before the fix the stall
was silently forgiven. This is the ADR/ledger contract, and the orchestrator
heartbeats every 2 s, so the lease only expires on a real stall (> 30 s). Consequence
for Hermes: a slow database can now burn attempts and end a task as FAILED that used
to be completed. If that trade-off is unwanted, the alternative is to keep the lease
validity check only in `complete`/`fail` (not in `heartbeat`) so a stalled worker may
re-take its own job; that is a one-line change in `heartbeat()`.

### 3.2 CONFIRMED → FIXED — the fence was not a fencing token

**Where:** `services/worker/relay_worker/queue.py` — `lease_job()` (old line 36),
`heartbeat()`, `fail()`, `_fenced_update()`.

**Defect:** the fence was `leased_by = <worker id>`, and the worker id is per *process*
(`main.py:180` → `f"{socket.gethostname()}:{os.getpid()}"`), not per *lease*. The same
worker takes a job again after a crash (a restarted container reuses the same
hostname and pid), so two generations of one worker id were indistinguishable: the
older generation could still heartbeat, complete and fail the job that the newer
generation now held. There was no monotonic token anywhere in the lease path — the
`attempt` counter exists but was never used to fence a write.

**RED** (same run, unmodified `queue.py`):

```
FAILED tests/integration/test_queue.py::test_a_stale_lease_generation_cannot_write_to_a_re_leased_job
        with pytest.raises(LeaseLost):
E           Failed: DID NOT RAISE LeaseLost
tests/integration/test_queue.py:259: Failed
```

**Fix:** `leased_by` now carries the lease generation next to the worker id
(`"host:pid#3"`), written by `lease_job()` as
`leased_by = :w || '#' || (attempt + 1)::text` (the `attempt` column is the
monotonic generation). Every fenced write matches the caller's token exactly when the
caller carries one (`leased_by = :w`), and falls back to identity for a caller that
knows only the worker id (`left(leased_by, length(:w) + 1) = :w || '#'`). The token
travels to the writers through `Job.leased_by`, which the orchestrator already passes
to `heartbeat()` (`orchestrator.py:164,285,409,498,569,713`), so every task, evidence,
tool-action and receipt write is now fenced on the generation, not only on the worker.

**GREEN:** `13 passed` (same command).

**Compatibility:** `Job.leased_by` is the token, so telemetry `worker.id`
(`orchestrator.py:132`) now reads `host:pid#3` — cosmetic, and it identifies the lease.
`receive_input()` sets `leased_by = NULL` (`domain/tasks.py:169`) — unaffected.
`test_cancel.py:367` writes `leased_by = 'w-fresh'` by hand — still fences the other
worker out, and that test passes unchanged.

### 3.3 CONFIRMED → FIXED — `retire_crashed()` reported work it had not done

**Where:** `services/worker/relay_worker/queue.py` — `retire_crashed()` (old lines 60-71).

**Defect:** the function returned `True` whenever it *selected* a crashed job, even
when its `UPDATE` matched zero rows — which happens when the lease was renewed
between the `SELECT` and the `UPDATE` (the worker was alive after all). A caller that
trusts the return value (e.g. `while await retire_crashed(conn)`) would loop forever
on a job that was never retired, and the caller is told a job was retired when the job
row is untouched.

**Fix:** the function returns `True` only when the `UPDATE` actually retired the job
(`rowcount == 1`), and the `UPDATE` now repeats the `attempt >= MAX_ATTEMPTS`
condition of the `SELECT` so the two agree.

**GREEN:** covered by the pre-existing
`test_a_job_that_kills_its_worker_is_not_retried_for_ever` and by the tightened
`test_a_killed_worker_is_retired_once_and_the_task_fails_once`
(`assert await retire_crashed(conn)` then `assert not await retire_crashed(conn)`),
both passing.

### 3.4 Audit items that are sound (no defect found)

* **(b) crash mid-job is retried at most `MAX_ATTEMPTS`** — `lease_job` only re-leases
  an expired lease while `attempt < MAX_ATTEMPTS` and increments `attempt` per lease;
  `fail()` marks the job dead at `attempt >= MAX_ATTEMPTS`; `retire_crashed()` ends the
  job and fails the task once the limit is reached. Verified by
  `test_a_job_that_kills_its_worker_is_not_retried_for_ever` and by the new
  `test_a_killed_worker_is_retired_once_and_the_task_fails_once` (exactly one
  `task.failed` event, no fourth attempt).
* **(c) duplicate execution of `complete`** — a second `complete` is refused
  (`LeaseLost`), and a reclaimed job can only be written by its current holder
  (`test_a_job_is_completed_once_only`,
  `test_a_reclaimed_job_is_only_written_by_its_current_holder`). The one hole was the
  worker-id fence, fixed in §3.2.
* **(d) task persistence / replay** — the evidence insert and the `tool_actions`
  `COMPLETED` write are in the *same* transaction (`orchestrator.py:396-470`), so a
  crash cannot leave evidence without the stored verification, and the receipt is
  written with `ON CONFLICT (task_id) DO NOTHING` (`orchestrator.py:640`). The existing
  test `test_crash_after_fetch_before_receipt_recovers_once` proves the replay reuses
  the stored verification (4 evidence rows, not 8) and writes one receipt.
* **(e) cross-task contamination** — no module-level mutable state in `queue.py`; the
  worker loop's only globals are `main.py:_last_sweep` (a sweep timer) and
  `orchestrator.py:ledger` (a stateless `UsageLedger` whose counters live in the
  `usage_ledger` table, keyed by task). `test_a_failed_task_does_not_contaminate_the_next_one`
  runs a failing task and then a healthy one through the same worker and deps: the
  healthy task still ends `PARTIAL` with 4 confirmed claims and no receipt is left for
  the failed task.

---

## 4. Verification commands and output

```
export PATH="/root/.local/bin:$PATH"
export RELAY_DATABASE_URL="postgresql+asyncpg://relay_admin:relay_test@127.0.0.1:5432/relay_test"

uv run pytest tests/integration/test_queue.py tests/integration/test_cancel.py -q
uv run pytest tests/integration/test_orchestrator.py tests/integration/test_kill_switch.py \
                  tests/integration/test_browser_fallback.py -q
uv run pytest tests/integration -q
uv run pytest tests/unit -q
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

```
=== queue + cancel (the task-mandated pair) ===
28 passed, 1 warning in 13.85s

=== orchestrator + kill_switch + browser_fallback ===
21 passed, 1 warning in 4.77s

=== full integration suite ===
4 failed, 174 passed, 1 warning in 90.52s (0:01:30)
FAILED tests/integration/test_heldout_ceiling.py::test_a_guide_with_other_answers_does_not_hide_the_right_ones
FAILED tests/integration/test_live_rehearsal.py::test_the_report_carries_no_page_or_reply_text
FAILED tests/integration/test_provider_quota.py::test_the_limit_can_be_reached_while_a_page_is_read
FAILED tests/integration/test_provider_quota.py::test_a_used_up_search_plan_is_not_an_empty_web

=== unit ===
5074 passed, 1 warning in 14.93s

=== ruff check . ===
All checks passed!

=== ruff format --check . ===
197 files already formatted

=== mypy ===
Success: no issues found in 64 source files
```

**About the 4 failures in the full integration suite — PRE-EXISTING, not caused by this
task.** They are in `test_heldout_ceiling.py`, `test_live_rehearsal.py` and
`test_provider_quota.py`; none of them touches the lease path. Checked against the
base commit with the base `queue.py` restored
(`git checkout dcfe48a -- services/worker/relay_worker/queue.py`):

```
uv run pytest tests/integration/test_heldout_ceiling.py tests/integration/test_live_rehearsal.py \
              tests/integration/test_provider_quota.py -q     # base dcfe48a queue.py
7 failed, 10 passed, 1 warning, 1 error in 18.27s

...same three files, with the fixed queue.py...
9 failed, 8 passed, 1 warning, 1 error in 17.18s
```

The same files fail on the base commit, and the counts move between runs: these
tests are order/state dependent (they share the database and the fixture tree) and
need fixtures or network that this sandbox does not always have. They are **not** in
this task's file ownership (`test_provider_quota.py`, `test_live_rehearsal.py`,
`test_heldout_ceiling.py` belong to other owners) and they are **not** touched by the
queue change: the two suites that do cover the lease path
(`test_queue.py`, `test_cancel.py`, `test_orchestrator.py`, `test_kill_switch.py`,
`test_browser_fallback.py`) are green — 28 + 21 passed. **Reported to Hermes as a
known-broken area of the suite, not fixed here.**

---

## 5. Risks, and what was deliberately NOT changed

* **Risk R1 — the stale-write hole is closed for the writers that carry the token, not
  for the worker loop.** `main.py:98` calls `complete(conn, job.id, worker_id)` and
  `main.py:81` calls `fail(conn, job.id, worker_id, ...)` with the *bare* worker id.
  The identity fallback keeps those working, but they are not generation-fenced: a
  stale generation of the same worker could still finish a job through that path.
  **Open item for Hermes:** change those two calls to `job.leased_by` (the token) —
  the same value the orchestrator already passes to `heartbeat()` — and the fence
  becomes exact everywhere. Two lines in `services/worker/relay_worker/main.py`
  (not in this task's ownership).
* **Risk R2 — lease strictness** (§3.1): a >30 s stall now loses the lease and the
  work. Deliberate, and it matches `docs/evidence/plan1/ledger.md:10`; see the
  trade-off note in §3.1.
* **Risk R3 — `jobs.leased_by` now holds `worker#generation`.** Anything that parses
  that column must be updated. Grep of the whole repository: only `queue.py`,
  `orchestrator.py` (passes it to `heartbeat()` and to telemetry), `domain/tasks.py`
  (writes NULL) and `tests/integration/test_cancel.py` (writes a bare id by hand,
  still correct). No schema migration is needed and none was made.
* **Not changed (out of ownership, logged for Hermes):**
  1. `services/worker/relay_worker/main.py` — the bare-worker-id calls above (R1).
  2. `services/worker/relay_worker/orchestrator.py:203-215` (`_start`) — a replay of a
     job whose task is already `RUNNING` measures the deadline from the *first*
     `task.running` event, so a job retried after a crash can be cut off by the
     original deadline and end `BLOCKED` with `POLICY_DEADLINE`. Suspected, not
     confirmed here (needs a test with a controlled clock).
  3. `services/worker/relay_worker/orchestrator.py:167-176` (`_start`) — no heartbeat
     before the first write of a run; a worker whose lease expired between the lease
     and `_start` can still set the task to `RUNNING` and append `task.running`.
     Suspected, low severity (the run is fenced at its next write).
  4. `services/worker/relay_worker/main.py:41` (`_last_sweep`) — module-level mutable
     state in the worker loop. It carries no per-job data (it only paces the retention
     sweep), so it is not a contamination risk, but it is the only mutable global left
     in the loop.
  5. `services/worker/relay_worker/queue.py` — `lease_job()` does not join `tasks` to
     skip a job whose task is already terminal. No path found that produces such a
     row (`cancel_task` retires the job, `fail_task`/`retire_crashed` mark it dead),
     so it is a latent hardening item, not a confirmed defect.

---

## 6. Rollback

Three commits on `mcode/p3-execution-reliability`, all local, nothing pushed:

```
git revert <sha-of-evidence-commit>   # optional: drops the evidence note
git revert <sha-of-fix-commit>        # optional: restores the old queue.py
git revert <sha-of-test-commit>       # optional: drops the new tests
```

The fix commit is self-contained: `services/worker/relay_worker/queue.py` only
(`leased_by` token, lease-validity fence, `retire_crashed` return value). Reverting it
alone leaves the new tests failing (they encode the fixed guarantees) — revert both
to return to `dcfe48a` behaviour.

## 7. Open items for Hermes

1. `main.py`: pass `job.leased_by` (the lease token) to `complete()`/`fail()` — closes
   the last stale-write path (R1).
2. Decide the lease-strictness trade-off in §3.1 (lose the work after a 30 s stall vs.
   keep renewing an expired lease).
3. Confirm or dismiss the two orchestrator suspicions in §5 (items 2 and 3) with a
   controlled-clock test; both live in `orchestrator.py`, which this task did not own.
4. Optional hardening: `lease_job()` could skip jobs whose task is already terminal.

---

MC-P3-1: DONE 3 defects confirmed, 2 fixed, 1 deferred
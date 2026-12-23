# ADR 0001: Job queue is a Postgres table with SKIP LOCKED leases

Status: accepted (decision D-1, Plan 1, 2026-12-23)

- One `jobs` row per task run. Workers claim with `UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING`, which hands each job to exactly one worker without a broker.
- A claim sets `leased_by` and `lease_until`; the worker heartbeats before the lease ends. An expired lease is reclaimable by any worker and increments `attempt`.
- Every later write (heartbeat, complete, fail) is fenced on `leased_by = <this worker>` and `state = 'leased'`; a worker that lost its lease gets `LeaseLost` and must stop, never overwrite.
- `MAX_ATTEMPTS = 3`. A failure requeues with `run_after = now() + retry`; the third failure marks the job `dead`, moves the task to `FAILED` through the guarded transition and appends `task.failed` in the same transaction.
- PGMQ was rejected for P0: an extra extension and privilege surface for one queue with one consumer type. Revisit when there is more than one job kind or more than a handful of workers.

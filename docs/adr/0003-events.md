# ADR 0003: Task events as a transactional outbox

Status: accepted (Plan 1, 2026-12-23)

- `task_events(task_id, seq, type, payload, at)` with primary key `(task_id, seq)`; `seq` is 1-based and gapless per task. Every state change writes its event in the same transaction as the `tasks` row update, so a client can never observe a state without its event or an event without its state.
- Both the API (create, cancel request, input received) and the worker (running, step, heartbeat, verifying, finished) append events, always through `transition()` plus a guarded `UPDATE ... WHERE state = $expected AND revision = $expected`; zero rows updated means another writer won and the caller aborts.
- Clients read events by `GET /v1/tasks/{id}/events?after=<seq>` or as Server-Sent Events whose `id` is the `seq`, so `Last-Event-ID` resumes without loss or duplication. Delivery is at-least-once; consumers deduplicate by `seq`.

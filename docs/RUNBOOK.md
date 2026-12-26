# RELAY runbook (P0)

Operate the read-only concierge: API (`relay_api`), worker (`relay_worker`), Postgres 17. Everything
here is offline by default: mock model, fixture search, browser off, no paid calls.

## Start and stop

| where | start | stop |
|---|---|---|
| local | `RELAY_DATABASE_URL=<admin url of an empty Postgres 17 database> scripts/dev.sh` migrates, sets the two app roles' passwords, starts API, worker and web app with test pages, and prints a token to paste at <http://localhost:3000/signin> | Ctrl-C stops all three |
| staging | `docker compose -f deploy/staging/compose.yml --env-file deploy/staging/.env up -d --build` | `... down` (keeps the `relay_db` volume); `... down -v` destroys data, ask first |

Health: `curl -fs http://127.0.0.1:8000/v1/ready` (the API answers and reaches its database; `/v1/health` checks only the process). Smoke after a bring-up: `RELAY_SMOKE_TOKEN=<jwt> uv run python scripts/staging_smoke.py http` then `docker compose -f deploy/staging/compose.yml logs --no-color api worker > staging.log && uv run python scripts/staging_smoke.py logs staging.log`. Token verification in staging needs `RELAY_JWT_JWKS_URL` (hosted issuer) or `RELAY_JWT_DEV_PUBLIC_KEY_PEM`; the API refuses to start without one. Migrations run in the `migrate` service before
api/worker start; locally run `uv run python -m relay_api.migrate upgrade` with the admin URL.

## Kill switches

Two layers. Environment variables are the master; the flags table can only switch things off.

| switch | effect | how |
|---|---|---|
| `tasks.accept` flag = false | `POST /v1/tasks` returns 503 `SERVICE_PAUSED`; existing tasks keep running and stay readable | `PUT /v1/admin/flags/tasks.accept {"enabled": false}` |
| `tool.safe_public_fetch` flag = false | every running task stops as BLOCKED `POLICY_TOOL_DISABLED` at its next step (flags are re-read before each step, 5 s cache); a fetch already in flight finishes | `PUT /v1/admin/flags/tool.safe_public_fetch {"enabled": false}` |
| `tool.public_search` flag = false | no search runs; a task without a named page stops BLOCKED `POLICY_TOOL_DISABLED`, one with a context URL still reads that page | same pattern |
| `tool.browser_action` flag = false | browser fallback denied; fetch-only flow continues | same pattern |
| `RELAY_BROWSER_ENABLED=false` (default) | browser never starts; the flag cannot turn it on | env, restart worker |
| stop the worker | leases expire after 30 s; queued tasks wait; running ones are replayed by the next worker | `docker compose stop worker` |

Admin calls need a JWT whose `role` claim is `admin` (dev: `uv run python scripts/dev_token.py admin`).
Every change writes `audit_events (actor, action='set_flag', target, meta)`. The worker refreshes flags
every 5 s and keeps the last known values if the database is unreachable. `GET /v1/admin/flags` shows
the effective values; a user-role token gets 403 and no audit row.

## Limits

The owner's numbers (2026-12-25). They apply in `staging` and `prod`, also when the variable is empty
or missing; `dev` and `test` have none. Another whole number of 1 or more replaces them after a
restart. Zero is refused: to stop all new tasks, use the `tasks.accept` switch.

| variable | number | read by | when it is reached |
|---|---|---|---|
| `RELAY_DAILY_TASKS_PER_PERSON` | 5 | API | that person gets 429 `DAILY_LIMIT_PERSON` for a new task |
| `RELAY_DAILY_TASKS_TOTAL` | 25 | API | everyone gets 429 `DAILY_LIMIT_TOTAL` for a new task |
| `RELAY_GEMINI_REQUESTS_PER_DAY` | 400 | worker | nothing more is sent to Gemini; tasks end with `PROVIDER_LIMIT` |
| `RELAY_TAVILY_CREDITS_PER_MONTH` | 900 | worker | no search; a task with a page address still reads that page, others end with `PROVIDER_LIMIT` |

New tasks:

- A day is a UTC day. The answer has a `Retry-After` header and says in how many hours to try again.
- Every new task counts, also one that is stopped, blocked or deleted later, and deleting the
  account does not give the tasks back. A request that is refused, or sent again with the same key,
  does not count. An answer to RELAY's question belongs to its task: it makes one more model call
  and is not counted.
- Reads, running tasks and other pages keep working when a limit is reached.
- What is stored: the account id, the day and a count, shown in the person's export and removed by
  the worker after the day ends.

Providers:

- Each request is counted in `provider_usage` before it is sent, retries included, and all workers
  share the count. If it cannot be written, nothing is sent.
- Gemini's day starts at midnight Pacific time, as Google's does. Tavily's month is the calendar month
  in UTC.
- Only requests this database knows about are counted. The live benchmark uses its own database and
  its own stop rules, so its requests come on top: do not run it on a day testers are active.

## Reading other people's sites

`robots.txt` and pauses after 429 or 503 are described for site owners in [BOT.md](BOT.md). In a task,
a page that was skipped for them has the code `FETCH_ROBOTS` (`BROWSER_ROBOTS` in browser mode) or `FETCH_BACKOFF`. Each worker keeps
its own memory of them, so a restart forgets a pause.

## Incident steps

1. Pause intake (`tasks.accept` → false). Users see "RELAY is not taking new requests right now."
2. If pages are being read wrongly or a site must not be touched: `tool.safe_public_fetch` → false.
   Running tasks end BLOCKED with "This capability is switched off right now. Try again later."
3. Find the trace: every log line has `trace=<id>`; spans `http.request`, `task.run`, `tool.action`
   carry task id, type, state, tool name/seq, policy code, host and worker id, nothing else.
4. Fix, redeploy, run the benchmark and drill in CI, then flip the flags back (`enabled: true`).
5. Record what happened in `docs/evidence/` with the run links; the audit table has the timeline.

## Recovery after a worker crash

A job is leased for 30 s and heart-beaten during fetch, browse and verify. A dead worker's lease
expires and the next `run_once` re-leases the job; tool actions already COMPLETED are replayed from
the database (the second worker never refetches them), and a lease lost mid-step writes nothing
(`LeaseLost`). Expect at most one duplicated tool action after a crash between action completion and
its heartbeat. A task stuck in RUNNING with an expired lease is picked up automatically; nothing
manual is needed. The idle sweep deletes expired `context_artifacts` every pass.

## Backup and restore

Backup (staging):

```sh
docker compose -f deploy/staging/compose.yml exec -T db pg_dump -U relay_admin -Fc relay > relay-$(date +%F).dump
```

Restore into a scratch database and verify before touching production data:

```sh
docker compose -f deploy/staging/compose.yml exec db createdb -U relay_admin relay_restore
docker compose -f deploy/staging/compose.yml exec -T db pg_restore -U relay_admin -d relay_restore --no-owner < relay-YYYY-MM-DD.dump
uv run python scripts/backup_drill.py compare --source <admin url>/relay --restore <admin url>/relay_restore
```

If the database server or its volume is gone, there is nothing to restore next to. Use:

```sh
deploy/staging/recover.sh relay-YYYY-MM-DD.dump
```

It starts an empty server, creates the `relay_api` and `relay_worker` roles, restores in one
transaction and starts the rest. It stops if the database already has tables. Do not run
`pg_restore` alone on a new server: a dump holds no roles, so it restored the tables without any of
the 19 access policies and the API could not start (found 2026-12-25). CI rehearses this, and a hard
kill with a task waiting, in the `staging` job.

`compare` prints per-table counts and the receipt digest from both sides and exits 1 on any
difference. CI runs the same drill (seed → pg_dump → pg_restore → compare) on every push to the
integration database; the result is the `backup-drill` artifact.

## Migration rollback

Every migration has a `downgrade`, but the only wired command is `uv run python -m relay_api.migrate
downgrade`, which goes to base and destroys the schema (the alembic CLI is deliberately blocked by
`migrations/env.py`). There is no single-step rollback: roll back by restoring the pre-deploy backup
(section above) and redeploying the previous image. Take that backup before every migration.

## Pinned downloads and the SBOM

CI actions are pinned to commits, container images to digests, `uv` and `pip-audit` to versions;
`tests/unit/test_supply_chain.py` fails on anything loose. Python and npm packages were already
locked with hashes (`uv.lock`, `package-lock.json`). Pins do not update themselves, security fixes
in `postgres:17` and the Python base image included: renew them at least monthly and before a deploy.

- Action: take the commit of the new release tag from the action's repository, change it everywhere
  together with the version in the comment.
- Image: `docker buildx imagetools inspect postgres:17` prints the current digest.
- Then open a pull request; `staging`, `integration` and `e2e` run on the new versions.

`scripts/sbom.sh` writes the CycloneDX SBOM of what ships (API and worker, web) and fails if a
locked runtime package is missing from it. CI attaches it to every run as the `sbom` artifact. The
Python part has no licenses or hashes, and system packages in the images are not listed.
Licences are in [DEPENDENCIES.md](DEPENDENCIES.md) and their texts in `THIRD_PARTY_NOTICES.txt`; after
a dependency change, run `npm --prefix apps/web ci` and `uv run python scripts/dependencies.py`, and read its "for a person to look at" list.

## Settings of GitHub, Supabase and Tavily

What the owner decided and still has to switch by hand is in [OWNER_SETTINGS.md](OWNER_SETTINGS.md).

## The live benchmark (one run, by hand)

Not before the owner has given a go for that run, see "Before the next live run" in
[HANDOFF.md](HANDOFF.md). The procedure, the abort criteria and how to read the result are there
under "Live run: how to start and read it". In short: `scripts/benchmark.py --plan <requests/min> <tokens/min>
<requests left today>` prints the start command; start one run on `main`; it stops itself when a
key, credit or daily quota is gone; `INCOMPLETE` at the top of the report means there is no score.

| exit | meaning |
|---|---|
| 0 | all cases ran, no false VERIFIED. Not yet a met gate: read the report |
| 1 | a false VERIFIED, or the harness failed |
| 3 | no gate can be read: cases were not run (time, or a provider stopped it), or destinations wait for a check by hand |

## Observability

- Exporter: `RELAY_OTEL_EXPORTER=none|console|otlp`, `RELAY_OTEL_ENDPOINT=http://collector:4318/v1/traces`.
- Logs: `%(asctime)s %(levelname)s %(name)s trace=%(trace_id)s %(message)s`, level `RELAY_LOG_LEVEL`.
- Never present in spans or logs: objectives, page text, URL paths or queries, tokens, claim values.
  The allowlist is `relay_api.telemetry.ALLOWED_ATTRIBUTES`; the e2e job greps server logs for page
  text and objectives on every run.

## Deploy gate checklist (spec §10)

| gate | value | source |
|---|---|---|
| unit / integration / browser / web / e2e green | required check `tests-ok` | CI |
| zero false VERIFIED | 0 on the 13 fixture cases | `benchmark.md` artifact |
| adversarial inventory ≥ 20 real tests | 33 | `scripts/benchmark.py --adversarial` |
| ≥ 90% correct held-out, ≥ 95% claim correctness | the complete 100-case set at the 30/25/25/20 mix in `benchmark/heldout.json`; `scripts/benchmark.py --live` runs in the `Live benchmark` workflow, started by hand; **missed in the first real run** (34/100, claims 74/80, 5 false VERIFIED; see HANDOFF "First live score"); fails that run on a false VERIFIED; requiring it before a merge is an owner decision | `Live benchmark` workflow, `heldout` artifact |
| p50 ≤ 15 s, p95 ≤ 60 s simple task | fixture latency in `benchmark.md`; e2e p50 gate green | CI |
| progress event ≤ 2 s, stop ack ≤ 2 s | met | e2e latency step |
| cost ledger | reserved cents per case in `benchmark.md` (mock model) | CI |
| backup/restore drill | passes on every push | `backup-drill` artifact |
| staging brought up and smoke-tested (images built, migrate, api, worker, task round trip, log-leak check) | every push | `staging` job |
| staging on a persistent host behind TLS | not done: needs a host | owner |
| staging `.env` carries `RELAY_JWT_ROLE_CLAIM` and the provider settings | compose forwards them with safe defaults (`role`, `mock`, `fixture`) | `deploy/staging/.env.example` |
| hosted issuer verification (Supabase JWKS, role claim path, tamper/HS256 rejected) | checked on every CI run: a failed check fails CI, an unreachable issuer only leaves a warning. While the project still allows anonymous sign-ins, each run creates one guest and checks that RELAY turns it away; with them off, no real token is tested | `hosted-auth` job |
| live provider smoke (Gemini intent + grounded extraction, Tavily search) | both pass (run 51904142853). Started by hand only; a failed smoke stops it before the benchmark | `Live benchmark` workflow |
| independent review of high-risk changes | per plan, in each evidence report | docs/evidence |
| human approval before deploy | required | owner |

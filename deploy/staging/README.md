# RELAY staging

A compose definition for a single-host staging stack. CI validates it with
`docker compose -f deploy/staging/compose.yml config -q`; nothing deploys from CI.

## Layout

| service | image | notes |
|---|---|---|
| db | postgres:17, pinned by digest | named volume `relay_db`, internal network only |
| migrate | api.Dockerfile | one-shot: alembic upgrade, then `ALTER ROLE ... LOGIN PASSWORD` for the two app roles |
| api | api.Dockerfile | uvicorn on 127.0.0.1:8000 (host loopback only), read-only root, no capabilities |
| worker | worker.Dockerfile | own container, no published ports, read-only root, tmpfs /tmp, `cap_drop: ALL` |

Both app containers run as uid 999 with `no-new-privileges`. The worker image has no
Chromium: `RELAY_BROWSER_ENABLED` stays `false`; turning it on needs a browser image and
the isolation review in the Plan 4 report.

## Bring up

```sh
cp deploy/staging/.env.example deploy/staging/.env   # then replace every value
docker compose -f deploy/staging/compose.yml --env-file deploy/staging/.env up -d --build
curl -fs http://127.0.0.1:8000/v1/health
```

Put a TLS-terminating reverse proxy in front of 127.0.0.1:8000 before exposing it.

## Operate

- Pause intake or a tool: `PUT /v1/admin/flags/<key>` with an admin token (see docs/RUNBOOK.md).
- Logs: `docker compose -f deploy/staging/compose.yml logs -f api worker`. Every line carries
  `trace=<id>`; no objectives or page text are logged.
- Backup: `docker compose -f deploy/staging/compose.yml exec -T db pg_dump -U relay_admin -Fc relay > relay.dump` (`-T`: a TTY corrupts the binary dump).
  Restore and verify with `scripts/backup_drill.py compare` (CI runs the same drill on every push).
- Server or volume lost: `deploy/staging/recover.sh relay.dump` (CI rehearses it on every push).

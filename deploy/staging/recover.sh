#!/usr/bin/env bash
# Bring staging back after the database server or its volume is lost: restore a pg_dump into
# a new, empty server, then start everything. Refuses to touch a database that has tables.
# Usage: deploy/staging/recover.sh relay-YYYY-MM-DD.dump     (settings: deploy/staging/.env)
set -euo pipefail
dump=${1:?usage: recover.sh <dump file>}
[ -s "$dump" ] || { echo "recover: $dump is missing or empty" >&2; exit 1; }
compose=(docker compose -f "$(dirname "$0")/compose.yml")
sql() { "${compose[@]}" exec -T db psql -U relay_admin -d relay -v ON_ERROR_STOP=1 -Atqc "$1" < /dev/null; }

"${compose[@]}" up -d --wait db
# While a new volume is set up, Postgres answers on its socket only and then restarts.
for _ in $(seq 1 30); do
  "${compose[@]}" exec -T db pg_isready -q -h 127.0.0.1 -U relay_admin < /dev/null && break
  sleep 1
done
tables=$(sql "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
[ "$tables" = 0 ] || { echo "recover: the database already has $tables tables, nothing changed" >&2; exit 1; }

# A dump holds no roles. Without them every policy and grant in it fails to restore.
for role in relay_api relay_worker; do
  sql "DO \$\$ BEGIN CREATE ROLE $role NOLOGIN NOINHERIT; EXCEPTION WHEN duplicate_object THEN NULL; END \$\$"
done
"${compose[@]}" exec -T db pg_restore -U relay_admin -d relay --no-owner --exit-on-error --single-transaction < "$dump"
echo "recover: restored, $(sql 'SELECT count(*) FROM pg_policies') access policies in place"
"${compose[@]}" up -d  # `migrate` applies newer migrations and sets the roles' passwords

#!/usr/bin/env bash
# Run the whole app on this computer: API on :8000, worker, web app on :3000. Offline: a mock
# model, and tests/fixtures/web answers for every page. Needs uv, Node, and an empty Postgres 17
# database whose admin URL is in RELAY_DATABASE_URL. For a computer only you use: it gives the
# relay_api and relay_worker roles of that server the password "dev".
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RELAY_DATABASE_URL:?set it to postgresql+asyncpg://user:pw@localhost:5432/relay_dev}"
case "$RELAY_DATABASE_URL" in
  *@localhost[:/]* | *@127.0.0.1[:/]*) ;;
  *) echo "dev.sh works only on a database on this computer" >&2; exit 1 ;;
esac

uv sync --all-groups
[ -d apps/web/node_modules ] || (cd apps/web && npm ci)
export RELAY_ENVIRONMENT=test RELAY_FIXTURE_WEB=1 RELAY_MODEL_PROVIDER=mock RELAY_SEARCH_PROVIDER=fixture
uv run python -m relay_api.migrate upgrade
uv run python - <<'PY'
import asyncio, os
from sqlalchemy import text
from relay_api.db import make_engine

async def main() -> None:
    engine = make_engine(os.environ["RELAY_DATABASE_URL"])
    async with engine.begin() as conn:
        for role in ("relay_api", "relay_worker"):
            await conn.execute(text(f"ALTER ROLE {role} WITH LOGIN PASSWORD 'dev'"))
    await engine.dispose()

asyncio.run(main())
PY

server="${RELAY_DATABASE_URL##*@}"
tok="$(uv run python scripts/dev_token.py)"
field() { printf '%s' "$tok" | uv run python -c "import json, sys; print(json.load(sys.stdin)['$1'])"; }
RELAY_JWT_DEV_PUBLIC_KEY_PEM="$(field public_pem)"
export RELAY_JWT_DEV_PUBLIC_KEY_PEM

trap 'kill 0' EXIT # this script's own process group: API, worker and web app
RELAY_API_DATABASE_URL="postgresql+asyncpg://relay_api:dev@$server" \
  uv run uvicorn relay_api.main:create_app --factory --port 8000 &
RELAY_WORKER_DATABASE_URL="postgresql+asyncpg://relay_worker:dev@$server" \
  uv run python -m relay_worker.main &
(cd apps/web && npm run dev) &
printf '\nOpen http://localhost:3000/signin and paste this token (valid for one hour):\n\n%s\n\n' "$(field token)"
wait -n || true # one of the three ended (a port in use, for example): stop the others too
echo "stopping" >&2

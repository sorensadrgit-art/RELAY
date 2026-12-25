# relay-worker image: fetch-only. No Chromium is installed, so RELAY_BROWSER_ENABLED=1
# would fail at the first browser step; the browser path needs its own image (not P0).
FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim@sha256:c6596cb2d83b5631eadfed47fc0e764ff04410627982464a773739d93a8a23a6

RUN groupadd --system --gid 999 relay && useradd --system --uid 999 --gid 999 --create-home relay
WORKDIR /app
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_DEV=1

COPY pyproject.toml uv.lock ./
COPY services/api/pyproject.toml services/api/pyproject.toml
COPY services/worker/pyproject.toml services/worker/pyproject.toml
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-workspace --package relay-worker

COPY services services
COPY tests/fixtures tests/fixtures
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --package relay-worker && chown -R relay:relay /app

ENV PATH="/app/.venv/bin:$PATH"
ENTRYPOINT []
USER relay
CMD ["python", "-m", "relay_worker.main"]

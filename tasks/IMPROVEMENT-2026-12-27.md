# RELAY engineering improvement run — 2026-12-27

Autonomous improvement pass ordered by the repository owner (Soren) on 2026-12-27:
DISCOVER → BASELINE → DECOMPOSE → GROUND → FIX → HARDEN → OPTIMIZE → TEST → VERIFY → REPEAT,
tiers P0–P5 in strict order. Single end-of-run report to the owner.

## Ownership decision (recorded 2026-12-27, per the owner's instruction)

**Hermes is the implementation owner and orchestrator for this run.** This supersedes the
earlier designation of Claude Code as the single implementation owner under
docs/HANDOFF.md ("Ownership and rules"), for the duration of this improvement pass only.
Claude Code is not run against RELAY files or worktrees in this pass.

- Hermes works from an isolated worktree (`../wt-hermes`, branch `hermes/p0-verification-integrity`,
  cut from `dcfe48a`) and executes implementation tasks itself.
- MCode and Muse are working coders under Hermes' orchestration, each in their own isolated
  worktree with explicit non-overlapping file ownership:
  - MCode: `../wt-mcode`, branch `mcode/p3-execution-reliability`
  - Muse: `../wt-muse`, branch `muse/p4-frontend-a11y`
- Hermes remains the single orchestrator: decomposition, assignment, review against
  acceptance criteria and RED/GREEN evidence, and integration.
- No live benchmark, no provider spend, no deploy/publish/merge to `main`, no GitHub
  setting changes in this pass. All development uses mock providers and fixtures.
- The PR #42 unauthorized-merge investigation is read-only and reported only in the private
  end-of-run report to the owner; never in commits, PR text or public artifacts.

Conflict noted: docs/HANDOFF.md requires an independent whole-branch review before any
pull request. That requirement is preserved: this pass prepares review-ready isolated
branches and does not open or merge pull requests without the owner's go.

## Verified environment (evidence log)

All commands run on 2026-12-27 at `main` = `dcfe48a26f69f36e6e12d52d15cd94369276f57c`
(remote HEAD confirmed identical via `git ls-remote`; no drift).

| check | command | result |
|---|---|---|
| unit tests | `uv run pytest tests/unit -q` | PASS — 5074 passed |
| lint | `uv run ruff check .` | PASS — all checks passed |
| format | `uv run ruff format --check .` | PASS — 195 files |
| types | `uv run mypy` | PASS — no issues in 64 files |
| web unit | `npm --prefix apps/web test` | PASS — 18 files, 82 tests |
| fixture benchmark | `RELAY_DATABASE_URL=... uv run python scripts/benchmark.py --out` | PASS — 13/13 correct, 0 false VERIFIED |

uv 0.14.0 (CI-pinned version) installed; Postgres 17 (CI digest) via local Docker for
benchmark/integration runs. No provider keys used anywhere in this pass.

## Task board

Status: BACKLOG → READY → ASSIGNED → IMPLEMENTING → TESTING → VERIFIED.

See tasks/board.md for the live board.

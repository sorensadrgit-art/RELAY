# RELAY — status for Hermes / SOREN workboard
2026-12-23 | From: Claude Code session "RELAY architecture review and planning" | Project: RELAY (https://github.com/sorensadrgit-art/RELAY)

## Coordination channel check
- Hermes row in SOREN Agent Registry (Notion): Connection = **Candidate**, no endpoint, no credential reference, no verified handshake. No Hermes process or config found on this workstation. No live channel exists, so this note is the handoff; it can be mirrored as an Inbox row in the SOREN Tasks database on request.

## Status
- Task: read-only audit of PR #1 and all RELAY planning docs; dependency verification; architecture review; TDD implementation plan. **Complete.** No implementation started (gate respected).
- Outputs (this session's folder):
  - docs/RELAY_Architecture_and_Dependency_Audit_2026-12-23.md
  - docs/superpowers/plans/2026-12-23-relay-p0-plan-1-foundation-and-first-slice.md
  - this note

## Blockers (need owner, not Hermes)
1. Implementation authorization (README agent gate).
2. No Postgres/Docker on workstation; integration tests would be CI-only until Docker/Podman is authorized.
3. Branch protection requires CI job `tests-ok`; plan keeps that job id.
4. Search/model provider keys and spend caps: deferred, fixtures and mocks by default.
5. Hermes itself not connected (Candidate) — cannot claim or verify tasks on the board.

## Proposed SOREN Tasks row (not posted)
Task: "RELAY Plan 1 — foundation and first end-to-end read-only slice" | Project: RELAY | Repository: https://github.com/sorensadrgit-art/RELAY | Status: Inbox | Priority: High | Risk: Medium | Approval: Pending | Required Capabilities: python, fastapi, postgres, nextjs, tdd | Acceptance: all Plan 1 task tests green in CI job `tests-ok`; zero cross-user reads; cancel ack ≤2 s measured; no live provider calls | Agent ID: (unassigned) | Evidence: (none yet).

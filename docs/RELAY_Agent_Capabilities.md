# RELAY — Agent capability and execution gate
2026-12-23. Product owner decision: Claude Code is sole implementation owner. Hermes is optional read-only reviewer only if later explicitly requested; no Notion task, delegation or Hermes connection is required. No implementation authorization has been inferred from documentation approval.

## Observed capabilities
Two different environments were inspected read-only. No agents were restarted, no model prompts sent, no plugins installed.
| Environment | Evidence | Available relevant items |
|---|---|---|
| Connected Windows PC | `claude --version` returned 2.1.357; user skill SKILL.md files and names inspected; pstack plugin enabled | spec, plan-eng-review, plan-design-review, diagram, benchmark, test-audit, review, qa-only, codebase-design, writing-specs, autoplan, build-check; pstack plugin contains tdd and code quality review skills |
| VPS | Hermes executable found; `hermes --help` returned CLI usage including --skills, chat, verify, security; skill files found | brainstorming, writing-plans, executing-plans, pstack-tdd, architecture-diagram, improve-codebase-architecture, accessibility-audit, find-skills, receiving-code-review, verification-before-completion, acceptance-verification |
| Claude's supplied audit session (reported, not independently observed on that runtime) | Audit §3 | superpowers:writing-plans, superpowers:test-driven-development, superpowers:verification-before-completion, mattpocock-skills:tdd, security-review and accessibility skills; GitHub, Notion, Context7, Firecrawl connected |

Filesystem evidence is not proof of current session slash command registration or successful invocation. The Windows inventory does not establish superpowers availability there. Exact pstack qualified names must be resolved in Claude's own session. Hermes CLI exists, but no RELAY agent handshake or assignment is verified. No action depends on Hermes.

## Before any implementation
Claude must verify the actual checkout, current branch, git status, current runtime version, available skill/command picker and MCP status without changing settings. In Claude's interactive session use its available /help and skill picker (or Skill tool description), not a fabricated slash stack. Review installed skill instructions for side effects; do not invoke ship/deploy/merge/autonomous execution workflows. Use ordinary TDD manually if a skill is missing. Record exact verified identifiers and unavailable capabilities in the PR; no need to install optional skills.
- [ ] Confirm product owner explicitly authorized **Plan 1 implementation**, not just planning.
- [ ] Resolve Plan 1 decisions and corrections in [review addendum](RELAY_Plan_1_Preflight.md).
- [ ] Confirm local database availability or owner-approved CI-only integration testing.
- [ ] Keep all live providers and browser off, no spend; verify exact dependency versions/licenses/advisories/provenance at install time.
- [ ] Preserve protected main and real required tests-ok. No production merge/deploy without approval.

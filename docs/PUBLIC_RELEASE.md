# Before a private alpha and before a public release

What is still missing, what is already there, and what only the owner can decide. Read against the
design specification on 2026-12-25, at `c94e868` plus the pull request that added this file. The live
score has its own gate in [HANDOFF.md](HANDOFF.md). Nothing here is legal advice, and nothing here
picks a licence.

## Missing before other people use it (private alpha)

| gap | today | who |
|---|---|---|
| Sign-in and a tester list | the web app takes a pasted development token; the Supabase project allows anonymous sign-ins, so anyone who finds it could make accounts without limit | owner chooses the method and the testers, then code |
| Daily limits | built and tested, **off: no numbers set**. Until then the only limit is one live task per account, and each task can cost provider quota | owner gives the two numbers (decision 1); no code needed |
| Privacy notice and consent | no page says that requests and page text go to Google (Gemini) and requests to Tavily, or that a free Gemini tier may use them to improve products | owner (legal text), then code |
| Private contact | support is the public issue tracker | owner |
| Monitoring | `/v1/ready` and structured logs; nothing watches them, and there is no measure of queue age or of a dead worker | owner names a destination for alerts, then code |
| A host | staging runs only inside CI | owner |

## Missing before anyone can use it (public release)

| gap | today | who |
|---|---|---|
| Retention periods | screenshots: 24 hours or the end of the task. Tasks stay until deleted. Audit rows keep the account id after a deletion, backups still hold deleted data, and the Supabase login stays | owner decides the periods, then code and notice |
| Rules of the sites read | pages are read one at a time, on a person's request, with a RELAY user agent; `robots.txt` and site terms are not read, and there is no pause per site | owner decides the policy |
| Threat model file | the rules are in the specification and the tests; no single document | code session |
| Accessibility | automatic checks on components and a keyboard test; nobody has gone through it with a screen reader | a person |
| Licence of RELAY and third-party notices | see below | owner |

Already there: export and deletion of a person's data, row-level security, kill switches, an admin
role, no page text or requests in logs, a rehearsed restore, pinned dependencies and an SBOM.

## Licence facts

The repository is public and has no licence file. By default that means all rights are reserved;
GitHub's terms still let other users view and fork it. Every option, including staying without a
licence, is the owner's choice.

What the parts RELAY builds on ask for, from their own licence files. [DEPENDENCIES.md](DEPENDENCIES.md)
has the full list.

| licence | where | asks for, in short |
|---|---|---|
| MIT, BSD, ISC | most packages | keep the copyright line and licence text with copies |
| Apache-2.0 | for example `playwright`, `asyncpg`, `sharp` | the same, plus the NOTICE file and a note on changed files |
| MPL-2.0 | `certifi` (API and worker), `@vercel/og` inside `next` | keep those files under the MPL and say where their source is; does not reach other files |
| LGPL-2.1 or later versions | GNU libiconv inside `lxml` (API and worker); libvips for `sharp` (web server) | licence text, where to get the source, and the freedom to replace the library |
| CC-BY-4.0 | `caniuse-lite` | attribution; used while building, not found in the built app |

Whether something counts as giving out copies depends on what RELAY gives out:

- **Running a server** gives out only what a browser downloads: the web app's JavaScript and CSS,
  with React, Next.js and Tailwind CSS in it.
- **Publishing the container images** gives out everything in them, system packages and Node.js
  included.
- **The public repository** holds RELAY's own code and lockfiles; no third-party code, fonts or icons
  were found copied into it. `benchmark/heldout.json` holds 169 short facts read from 61 public pages.

There is no third-party notices file yet, and the built web app does not show any. One is needed
before the web app or an image is given to others, whichever licence RELAY gets.

## For the owner to decide

1. **Daily limits: how many new tasks may each person start per day, and how many may everyone
   start together?** The two answers go into `RELAY_DAILY_TASKS_PER_PERSON` and
   `RELAY_DAILY_TASKS_TOTAL` of the API; nothing else has to change. How they count is in
   [RUNBOOK.md](RUNBOOK.md), "Daily limits".
2. Licence of the repository, or none.
3. Sign-in method and testers; whether anonymous sign-ins stay on. While they are on, one person can
   make several accounts, so only the limit for everyone together really holds.
4. Privacy text, a private contact, and retention periods.
5. Policy for `robots.txt` and site terms.
6. Host and alert destination.
7. GitHub settings: auto-merge, provider keys in a protected environment (both in
   [RUNBOOK.md](RUNBOOK.md)), private vulnerability reporting (Settings, Advanced Security).
8. Commit email: commits in this public repository show the author's address. GitHub can hide it in
   new commits (Settings, Emails, "Keep my email addresses private"); old ones keep it.

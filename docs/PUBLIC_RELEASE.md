# Before a private alpha and before a public release

What is still missing, what is already there, and what only the owner can decide. Read against the
design specification on 2026-12-25, at `c94e868` plus the pull request that added this file. The live
score has its own gate in [HANDOFF.md](HANDOFF.md). Updated on 2026-12-26 with the owner's
decisions. Nothing here is legal advice.

## Missing before other people use it (private alpha)

| gap | today | who |
|---|---|---|
| Sign-in | decided: invited people only. The API turns guests away; the Supabase switches are still to be set, and the web app still takes a pasted token | owner: [OWNER_SETTINGS.md](OWNER_SETTINGS.md) 1; then code for the sign-in page |
| Tester list | none | owner |
| Private contact | support is the public issue tracker; [PRIVACY.md](PRIVACY.md) and [BOT.md](BOT.md) say so | owner |
| Monitoring | `/v1/ready` and structured logs; nothing watches them. Planned alerts: OWNER_SETTINGS 5 | owner names a destination, then code |
| A host | staging runs only inside CI; decided: no hosting spend for now | owner |
| Daily backups, deleted after 30 days | promised in the privacy notice, no job yet | code, once there is a host |

## Missing before anyone can use it (public release)

| gap | today | who |
|---|---|---|
| Legal reading of the privacy notice | written from what the code does; no lawyer has read it | owner |
| Site terms | `robots.txt` and pauses are respected; the terms of each site are not read | owner |
| Threat model file | the rules are in the specification and the tests; no single document | code session |
| Accessibility | automatic checks on components and a keyboard test; nobody has gone through it with a screen reader | a person |
| Showing the third-party notices | `THIRD_PARTY_NOTICES.txt` is in the repository; the web app and the images do not show or carry it yet | code, before either is given to others |

Already there: export and deletion of a person's data, row-level security, kill switches, an admin
role, no page text or requests in logs, a rehearsed restore, pinned dependencies and an SBOM.

## Licence facts

RELAY is under Apache-2.0 (owner's decision, 2026-12-25): anyone may use, change and share it, also
commercially, if they keep the notices and mark changed files; it includes a patent licence and gives
no right to RELAY's name. Copies already given out keep this licence even if it is changed later.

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

`THIRD_PARTY_NOTICES.txt` holds the licence texts of the packages. System packages in the images and
Node.js are not in it.

## Decided by the owner on 2026-12-25

1. **Daily limits:** 5 new tasks for each person and 25 for everyone, and hard stops at 400 Gemini
   requests a day and 900 Tavily credits a month ([RUNBOOK.md](RUNBOOK.md), "Limits").
2. **Licence:** Apache-2.0 ([LICENSE](../LICENSE), [NOTICE](../NOTICE)).
3. **Sign-in:** invited people only, no anonymous sign-ins.
4. **Privacy and retention:** [PRIVACY.md](PRIVACY.md).
5. **Other people's sites:** `robots.txt`, pauses, a name and a way to opt out ([BOT.md](BOT.md)).
6. **Hosting:** free plans only, no pay-as-you-go. The alert plan is in OWNER_SETTINGS 5.
7. **GitHub settings:** listed in OWNER_SETTINGS 3.
8. **Commit email:** hidden from now on, history left alone (OWNER_SETTINGS 4).

Still open: the testers, a private contact, where alerts go, and whether Dependabot may open updates.

# Settings only the owner can change

The owner decided these on 2026-12-25. They are settings of GitHub, Supabase and Tavily, or of the
owner's computers, so no pull request can make them. Nothing here has been changed by the code
session. States marked "now" were read on 2026-12-26 (UTC).

## 1. Supabase: only invited people

- [ ] Authentication > Sign In / Providers: switch **off** "Allow anonymous sign-ins".
- [ ] Same page: switch **off** "Allow new users to sign up". Invitations still work.
- [ ] Authentication > Users: delete the anonymous users. Every CI run made one until now, and CI
      stops making them once the first switch is off.
- [ ] Invite testers there with "Invite user".

The code is ready for this. RELAY's API turns away every token Supabase marks `is_anonymous`,
whatever the switch says, and the `hosted-auth` job in CI passes with it on or off. The check sits
in the API because it alone decides who a request belongs to; the database rules then compare that
owner with each row.

Two gaps to know about:

- **Email.** Supabase's built-in email only reaches members of your Supabase organization. Inviting
  anyone else needs your own SMTP service (Authentication > Emails).
- **The sign-in page.** The web app still takes a pasted token. An invited person cannot sign in
  until that page exists; it is code, and not built yet.

## 2. Tavily

- [ ] Leave **pay-as-you-go off**. RELAY stops itself at 900 of the 1,000 free credits a month.
- [ ] Switch **off** "Allow Use of Query Data" in the account settings, so testers' requests are not
      used to improve Tavily.

## 3. GitHub

| setting | now | do |
|---|---|---|
| Auto-merge (Settings > General) | **on** | switch **off**: a pull request merged before its review was done (number 29) |
| Who can act as you (your account's Settings > Applications, and Security log) | something other than this session marked number 42 ready and merged it on 2026-12-26 at 00:44:28 UTC | find out what it was; switching auto-merge off does not stop a direct merge |
| Private vulnerability reporting (Settings > Advanced Security) | off | switch **on**; SECURITY.md already points to it |
| Secret scanning and push protection | on | keep |
| Dependabot alerts, and security updates | security updates off; alerts not readable from here | switch **alerts on** now. See the conflict below for updates |
| CodeQL (Settings > Advanced Security > Code scanning) | not set up | "Default setup". It needs no workflow file, so the repository keeps its two |
| Rules for `main` | `tests-ok` required and up to date, squash only, threads resolved, no force push, no deletion, no exceptions | keep |
| Provider keys | repository secrets | move to an environment with you as required reviewer, name it in the jobs of `live.yml`, then remove the repository secrets. Old CI runs from before number 29 still contain the live job, and a re-run would probably spend quota (not tested; do not re-run them) |

**Conflict to decide: Dependabot updates.** They open pull requests by themselves. While something
merges pull requests here without a review, an upgrade could reach `main` unread. So there is no
`dependabot.yml`, and pins are renewed by hand ([RUNBOOK.md](RUNBOOK.md)). Once the first two rows
are settled, security updates can go on.

## 4. Commit email

Commits in this public repository show the author's email address. To hide it in new ones:

- [ ] GitHub > your account's Settings > Emails: switch **on** "Keep my email addresses private" and
      "Block command line pushes that expose my email". The page shows your address of the form
      `ID+USERNAME@users.noreply.github.com`.
- [ ] On each computer you commit from (main PC, second PC, VPS), with the address from that page:

```bash
git config --global user.email "ID+USERNAME@users.noreply.github.com"
```

- [ ] Check it there:

```bash
git config --global user.email
```

Old commits keep the old address. The history is not rewritten: that would break every existing
clone and link, and copies of the old commits would remain.

## 5. Hosting and alerts: planned, nothing bought

Free plans only, no hosting for now. When there is a host, these are the alerts to set up first:

| alert | signal, already there | why |
|---|---|---|
| API or database down for 5 minutes | `GET /v1/ready` is not 200 | nobody can use RELAY |
| Worker stopped | a job queued for more than 5 minutes (`jobs`) | tasks wait for ever |
| 80 % of a free plan used | `provider_usage`: 320 of 400 Gemini requests, 720 of 900 Tavily credits | the hard stop is near |
| Hard stop reached | tasks end with `PROVIDER_LIMIT` | nobody gets answers until the period ends |
| No backup for 26 hours | age of the newest dump | the notice promises 30 days, and a restore needs one |

Backups: one dump a day, each deleted after 30 days. That deletion is a promise in
[PRIVACY.md](PRIVACY.md), so it has to be automatic. No job does either yet, because there is no
host; `deploy/staging/recover.sh` restores a dump. Where alerts go is still open.

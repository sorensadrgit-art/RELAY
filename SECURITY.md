# Security

RELAY is in private development. Nothing is deployed, and no version is supported for public use.

## Report a problem

Please do not put details of a vulnerability in a public issue, pull request or discussion.

- If this repository's **Security** tab offers "Report a vulnerability", use it.
- If it does not, open an issue that says only that you have a security report and need a private
  contact. Leave out what it affects and how it works.

Useful in a report: the commit, what you did, what happened, and what you expected. Test only on
your own copy (`scripts/dev.sh` runs the whole app offline), never against sites or accounts that
are not yours.

## What is in scope

The API (`services/api`), the worker (`services/worker`), the web app (`apps/web`), the staging
files (`deploy/staging`) and the workflows (`.github/workflows`). The design's security rules are in
[docs/RELAY_Final_Design_Specification.md](docs/RELAY_Final_Design_Specification.md); operating
switches are in [docs/RUNBOOK.md](docs/RUNBOOK.md).

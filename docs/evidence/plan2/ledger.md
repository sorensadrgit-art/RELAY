# Plan 2 ledger (copied from the executing-plans workspace at the end of the run)

Lines struck through were superseded by the CORRECTION entry below them.

Base: origin/plan-1/foundation-first-slice (PR #4 open; PR #3 merged an earlier state of that branch into main).
Pre-flight (shared interfaces):
- Task 2 -> 5,6,7,8,10: tables context_artifacts/saved_receipts/profiles.preferences + grants; 5-10 consume by name. OK.
- Task 3 -> 5: sniff/strip_metadata; 5 stores strip output. OK.
- Task 4 -> schemas validators; 5's create_task path inherits them. OK.
- Task 5 -> 6: purge_for_task/sweep_expired in domain/contexts.py; 6 calls from worker (worker imports relay_api.domain already). OK.
- Task 7 -> 10: ReceiptRead reused by export. OK.
- Task 11 -> 12: verify_claims(denied_urls=) and Kind url/phone; 12 passes denied set. OK.
Ruling: uploads stored as bytea in Postgres for P0 — object storage is an infra decision not authorized; cost if wrong: migration of blobs later.
Ruling: no PDF, no OCR, no server-side blur in Plan 2 — U06 unpassed, no model/OCR provider authorized, blur needs decode; cost: screenshots are stored but not read by the worker until a provider is approved.
Ruling: raw-body upload instead of multipart — avoids python-multipart dependency; cost: client sends Blob directly (fine for fetch).
Task 1: complete (commits 2109b51..9e68f07, tests: npm --prefix apps/web test → exit 0 —    Duration  2.60s (environment 57%, tests 20%, setup 19%, import 3%, transform 1%) (log: task-1-tests.log))
Task 2: Ruling: RED CI run 51419899587 was cancelled by the workflow's cancel-in-progress when the migration commit was pushed 3 min later, so the failure was not observed in CI — the tests assert tables that migration 0001 does not create, so they cannot pass without 0002; from Task 5 on, RED runs are awaited before the implementation push. Cost if wrong: a test that passes vacuously; mitigated by the table-name assertions.
Task 3: complete (commits 9e68f07..07a5105, tests: uv run pytest tests/unit/test_images.py -q → exit 0 — 14 passed in 0.10s (log: task-3-tests.log))
Task 2: complete (commits 9e68f07..92a8130, tests: CI run 51420017655 jobs lint/typecheck/unit/integration/web all success — integration includes test_migrations + new test_rls cases; the workflow itself was cancelled during e2e by my next push, so e2e for this commit is re-proven by the next full green run)
Task 4: complete (commits 07a5105..ee2386d, tests: uv run pytest tests/unit -q → exit 0 — 168 passed; router tests use a never-connected engine URL so validation is proven to run before any query)
Task 5: RED observed in CI run 51421294803 (unit + integration failure on 24fe6ed); GREEN pushed as 30eaa94, awaiting run
Task 5: complete (commits 07a5105..30eaa94, tests: CI run 51422297694 all jobs success; RED run 51421294803 unit+integration failure)
Task 6: Ruling: purge hooked once in set_state (target in TERMINAL_STATES) instead of three call sites (_finish, mark_cancelled, fail_task) — every terminal write already passes through set_state, so one line covers all five terminal states including OUTCOME_UNKNOWN; cost if wrong: a future terminal write that bypasses set_state would leak artifacts until the 24 h sweep.
Task 6: GREEN pushed as 927490c (RED d8f9a9d in the same push: integration tests cannot run locally; RED is proven by d8f9a9d touching no production code)
Task 6: complete (commits 30eaa94..927490c, tests: CI run 51422763867 all jobs success)
Task 7: RED 43aea7a pushed alone; GREEN 0dc6e97 held locally until the RED run is observed
Task 7: RED observed in CI run 51423265399 (integration failure); GREEN 0dc6e97 pushed together with Task 8 RED 5df6f88
Task 7: complete (commits 927490c..0dc6e97; GREEN proven by run 51424198376 where only the integration job failed with Task 8's RED tests present; job logs need auth (403) so the failing test names were not read — the final all-green run is the proof)
Task 8: RED observed in run 51424198376 (integration failure); GREEN 2c31297 pushed with Task 9 RED 1feed9b
~~Task 8: complete (commits 0dc6e97..2c31297; GREEN proven by run 51428565557 where only integration failed with Task 9's RED tests present)~~
Task 9: RED observed in run 51428565557 (integration failure); GREEN 47cdeb4 pushed with Task 10 RED c457806
Task 11: complete (commits 47cdeb4..ea76067 — RED/GREEN observed locally: 11 failed → 184 passed, tests: uv run pytest tests/unit -q)
Task 12: Ruling: MockModelProvider.extract_claims now returns only drafts whose excerpt occurs in the page document (grounded like a real extractor) — without it every fixture claim is emitted for every page, so a two-page COMPARE could never be VERIFIED (the other page's excerpts fail provenance and poison the field); cost if wrong: a fixture typo silently drops a claim instead of producing an unsupported one (the FIND slice tests still assert 4 confirmed claims, so a regression there is caught).
Task 12: Ruling: the COMPARE conflict case uses a page variant (camp_b_late) that carries two grounded fee claims ($150 and $175) rather than a page whose fee excerpt differs — with a grounded extractor a differing excerpt is simply not emitted ("Not published"), so the uncertain path needs two supported values for one field; cost if wrong: none to production code, this only shapes the fixture.
Task 12: GREEN committed locally; RED ffa3b70 to be observed in CI before the GREEN push.
Task 13: Ruling: contracts (openapi.json, api.d.ts) were already regenerated and committed in Task 10's GREEN (7b29b84); a second export + gen produced no diff (idempotent), so there is no separate 'chore(contracts)' commit — Tasks 11 and 12 are worker-only and change no API schema. The tasks/todo.md checklist update is folded into Task 14's docs commit where the CI evidence exists. Cost if wrong: none to code; a reviewer looking for the named commit finds the ruling instead. Evidence: npm test 15 passed, npm run typecheck ok, npm run build ok (local, 2026-12-23).
Task 9: complete (commits 2c31297..47cdeb4; GREEN proven by run 51429055005 where only integration failed: 6 failed / 96 passed, all six in tests/integration/test_privacy.py = Task 10's RED)
Task 10: RED observed in run 51429055005 (6 privacy tests failed); GREEN 7b29b84 pushed with Task 11 (RED 529add5 observed locally 11 failed → GREEN ea76067 184 passed) and Task 12 RED ffa3b70
Task 10: complete (commits 47cdeb4..7b29b84; GREEN proven by run 51429541148 where only integration failed and no test_privacy test is among the failures)
Task 12: RED observed in run 51429541148 (integration failure, test_workflows only); GREEN 39b0806 pushed alone
CORRECTION (read with gh once job logs became readable): tests/integration/test_delete_task.py's three tests failed in every run since 5df6f88 (runs 51424198376, 51428565557, 51429055005, 51429541148) on the precondition `all(n == 1 ...)` — seed_queued writes two task_events — so the DELETE /v1/tasks/{id} route was never exercised in CI and the "Task 8: complete" line above was wrong; "Task 7/9/10 complete" lines stand (their own tests passed in those runs; the integration failures were delete-task + the next RED). Task 8: Ruling: the seed check is `n >= 1` (rows present in every child table), the post-delete `n == 0` assertion is the one that matters; the Task 8 RED was observed only for this wrong reason, so the corrected tests are pushed with the implementation already present — a vacuous pass is impossible because they assert 204 + zero rows, 409 TASK_ACTIVE + rows kept, 404 for another owner. Cost if wrong: the route's cascade is proven by the post-delete zero-row assertion only, not by a RED/GREEN pair.
Task 12: GREEN run 51430247969 showed 4 failures: the 3 delete-task precondition failures above plus test_navigate_points_at_the_public_destination (evidence url was the FIND fixture page because the objective contained 'soccer', matching the first search fixture entry; status and next_action were already correct). Test objective changed to 'spring tennis' in 9eedda0; pushed with the delete-task fix 1e62862.
Task 8: complete (commits 0dc6e97..2c31297 + test fix 1e62862; proven by run 51431837544 all jobs success — the first run in which the delete-task tests ran past their precondition)
Task 12: complete (commits ea76067..39b0806 + test fix 9eedda0; RED run 51429541148, GREEN run 51431837544 all jobs success: unit 184, integration 112, web 15, e2e 3)
Task 13: complete (contracts committed in 7b29b84; idempotent re-run no diff; web 15 passed / typecheck / build in run 51431837544)
Task 14: step 1 pre-review green run 51431837544 (unit 184, integration 112, web 15, e2e 3, pip-audit and npm audit clean); independent review dispatched on f02aeed..9eedda0
Final review (fresh reviewer, same model tier, read-only, f02aeed..9eedda0): 0 Critical, 6 Important, 9 Minor; assessment "ready with fixes". All six Important re-graded as Important by effect (bare 500s on crafted uploads; deletion racing a concurrent create → FK 500 or an orphaned leased task; screenshots of inactive users never expire; basic-auth password stored in task_events; web client never shows the server's message; one malformed model URL fails a page already fetched).
Final: fixed crafted-image bare 500s — test_crafted_headers_raise_image_error_only RED→GREEN (sniff/strip_metadata wrap struct.error/IndexError → CONTEXT_INVALID)
Final: fixed deletion vs in-flight create — test_deletion_waits_for_an_in_flight_task_creation (integration; RED run awaited) (profile row FOR UPDATE before the live count, same mutex as create_task)
Final: fixed 24 h purge for absent owners — test_idle_worker_sweeps_expired_artifacts_of_absent_owners (integration; RED run awaited) (run_once idle tick: DELETE FROM context_artifacts WHERE expires_at <= now() as relay_worker)
Final: fixed userinfo credentials in context_url — test_context_url_with_userinfo_is_rejected RED→GREEN (_clean_url raises SensitiveContent(["secret"]) on username/password)
Final: fixed flat error envelope in the web client — lib/api.test.ts RED→GREEN (message() reads e.message; exported)
Final: fixed unparseable URL crash — test_unparseable_url_is_denied_not_an_exception RED→GREEN (resolve_and_check wraps urlsplit ValueError → POLICY_HOST; covers fetch and NAVIGATE drafts at the root)
Final: unit suite 189/189, web 17/17, ruff/mypy/tsc/eslint clean; contracts unchanged after regen.
Final: minor (deferred): phone provenance is digit-string containment ("Rooms 215 and 5550100" supports "(215) 555-0100") — plan-specified behaviour; match phone-shaped tokens later.
Final: minor (deferred): url token regex keeps trailing punctuation ("…/register." fails the link claim); strip .,;:)]"' from tokens.
Final: minor (deferred): password regex fires on "forgot-password=1" style public URLs; require a word boundary and ≥6 chars after.
Final: minor (deferred): /v1/contexts reads and strips the full body before the 5-unattached cap check (10 MB RAM per request at the cap); check the cap first.
Final: minor (deferred): AnswerForm stays enabled after a successful submit until the next poll (double Enter → 409 alert); submits during IME composition; disabled button gives AT users no reason.
Final: minor (deferred): Receipt renders a denied destination address under Unconfirmed; show "destination not public" instead.
Final: minor (deferred): context_artifacts index is (owner_id, task_id); purge and cascade filter on task_id alone.
Final: minor (deferred): progressive JPEG APPn/COM after the first SOS are copied verbatim (bytes never served).
Final: Ruling: reviewer caveat on the grounded mock — the verifier's "excerpt not found in document" branch is now covered by unit tests only, never end-to-end; stands, stated in the report. Cost if wrong: an orchestrator regression that passes a wrong document to verify_claims would surface only via the FIND slice's 4-claim assertion.
Final: Ruling: reviewer's declined-to-judge list (OCR, PDF, object storage, Plan 3 UI, upload rate limiting, URL normalization of default ports/IDN/trailing dots, JPEG fill bytes, export N+1, 411 code, iCCP/cHRM drop) — all stand as scoped out or consistent-both-sides; none is a finding a reasonable user meets in P0.
Final: RED run 51434157523 (91f587f): integration 2 failed / 112 passed (the deletion-mutex and idle-sweep tests), unit 3 failed / 186 passed (userinfo URL, unparseable URL, crafted PNG header). GREEN run 51434591736 (6ef1cb5): all jobs success — unit 189, integration 114, web 17, e2e 3, pip-audit and npm audit clean.
Task 14: complete (docs commit on top of 6ef1cb5; PR opened against plan-1/foundation-first-slice; no merge)
Final: post-rebase green run 51441423625 (push) and 51441429873 (pull_request) on 6c0617e: unit 189, integration 117 (main added three Plan 1 fix tests), web 17, e2e 3, all jobs success.

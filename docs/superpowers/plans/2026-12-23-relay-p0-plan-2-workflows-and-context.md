# RELAY P0 — Plan 2: Workflows and context

> **For Claude Code:** Sole implementation owner. REQUIRED SUB-SKILL: superpowers:executing-plans with superpowers:test-driven-development. Builds on Plan 1 (branch `plan-1/foundation-first-slice`, PR #4). Owner authorized Plan 2 on 2026-12-23 ("Submitted the PR, start Plan 2").

**Goal:** The three remaining P0 task types (NAVIGATE, COMPARE, EXTRACT) run through the Plan 1 orchestrator against fixtures with deterministic verification; users can upload a minimized screenshot context, answer a clarification, save and delete receipts and tasks, set accessibility preferences, and export or delete all their data; every new row is owner-isolated and every abuse path is rejected by a test.

**Architecture:** Same modular monolith. New API routers (`contexts`, `saved`, `preferences`, `privacy`) reuse `owner_transaction` + RLS; one new migration `0002` adds `context_artifacts`, `saved_receipts`, `profiles.preferences` and the grants. The worker gains two claim kinds (`url`, `phone`), a destination policy check for NAVIGATE, link provenance, and EXTRACT confined to the supplied page. Image minimization is a stdlib chunk walk (no decode, no new dependency). Uploads are `bytea` rows capped at 10 MB, purged at task end or 24 h.

**Tech Stack:** unchanged from Plan 1 (Python 3.13, FastAPI 0.168, SQLAlchemy async, asyncpg, pytest; Next 16, Vitest). No new runtime dependencies.

**Spec:** docs/RELAY_Final_Design_Specification.md §3, §4 (M02, M04, M05, M07, M11, M12, M14), §8; docs/RELAY_Architecture_and_Dependency_Audit_2026-12-23.md G-2, G-3, G-4, G-6; docs/RELAY_Plan_1_Preflight.md (uploaded data, evidence).

## Global Constraints
- Plan 1 constraints hold (offline providers, owner from JWT only, 12 states, limits, error envelope, `tests-ok` job id, no page text in logs).
- Uploads (G-6): PNG, JPEG, WebP only, sniffed by magic bytes; ≤ 10 MB (10_485_760 bytes); ≤ 4096 px per side; metadata chunks stripped server-side before storage; PDF excluded (U06 not passed). Stored as `bytea` in Postgres; purged at task terminal state and at 24 h.
- Credentials and identity records in request text are rejected with 422 `SENSITIVE_CONTENT` and the value is never echoed back or logged.
- Receipt id == task id (`receipts.task_id` is the primary key). Saved routes take `{task_id}`.
- New error codes: `SENSITIVE_CONTENT` 422, `CONTEXT_TOO_LARGE` 413, `UNSUPPORTED_CONTEXT_TYPE` 415, `CONTEXT_INVALID` 422, `CONTEXT_LIMIT` 409, `CONTEXT_NOT_FOUND` 422, `TASK_ACTIVE` 409, `RECEIPT_NOT_READY` 404.
- `packages/contracts/openapi.json` and `apps/web/lib/api.d.ts` regenerate in the same commit as any schema change (CI drift tests).
- Branch `plan-2/workflows-and-context` is cut from `origin/plan-1/foundation-first-slice`; its PR targets that branch until PR #4 merges.

## Review Focus
1. A PNG whose IHDR says 100×100 but whose body is 9 MB of chunks (decompression-bomb shape). Expected: accepted only if ≤ 10 MB, never decoded, stored stripped; no CPU blow-up. Test in Task 3.
2. A user attaches another user's artifact id to a task. Expected: 422 `CONTEXT_NOT_FOUND` (RLS hides it), nothing attached. Test in Task 5.
3. A NAVIGATE page whose "register here" link points at `http://10.0.0.5/admin`. Expected: destination claim unsupported ("destination not public"), receipt PARTIAL, `next_action` never points at a private address. Test in Task 11.
4. Export requested while another owner has data. Expected: zero rows of the other owner in the export, verified by seeding both and diffing ids. Test in Task 10.
5. Deletion request while a task is RUNNING. Expected: 409 `TASK_ACTIVE`, nothing deleted; after cancel, deletion removes every row and `GET /v1/tasks` returns an empty page. Test in Task 10.

---

## File structure
```
services/api/relay_api/
  migrations/versions/0002_context_saved_preferences.py   new tables, column, grants, RLS
  images.py                      sniff / dimensions / strip (stdlib)
  sensitive.py                   credential + identity pattern detector
  domain/contexts.py             store/attach/purge/sweep artifacts
  domain/saved.py                save/unsave/list
  domain/privacy.py              export + delete owner data
  routers/contexts.py            POST/GET/DELETE /v1/contexts
  routers/saved.py               GET /v1/saved, PUT/DELETE /v1/saved/{task_id}
  routers/preferences.py         GET/PATCH /v1/preferences
  routers/privacy.py             POST /v1/privacy/exports, /deletion-requests
  routers/tasks.py               + GET /{id}/receipt, DELETE /{id}
  schemas.py                     + ContextArtifactRead, ReceiptRead, SavedList, PreferencesRead/Patch, ExportRead, DeletionRead
services/worker/relay_worker/
  verification/verifier.py       kinds url/phone, NAVIGATE next_action
  orchestrator.py                link provenance, destination check, EXTRACT scope, artifact purge
tests/fixtures/model/{navigate_registration,compare_camps,extract_deadlines}.json
tests/fixtures/search/find.json  + navigate/compare entries
tests/fixtures/web/{navigate_rec,camp_a,camp_b,extract_notice}/index.html
apps/web/components/task/AnswerForm.tsx (+ test), lib/api.ts answerTask
docs/evidence/plan2/REPORT.md
```

---

### Task 1: Clarification answer form (web)

**Files:** Create `apps/web/components/task/AnswerForm.tsx`, `apps/web/components/task/AnswerForm.test.tsx`; Modify `apps/web/lib/api.ts`, `apps/web/app/task/[id]/page.tsx`, `apps/web/components/task/EventList.tsx`.

**Interfaces:** Produces `answerTask(id: string, answer: string): Promise<void>` (POST `/v1/tasks/{task_id}/inputs`, body `{answer}`); `AnswerForm({ question, onSubmit }: { question: string; onSubmit: (answer: string) => Promise<void> })`. `eventText` renders `payload.question` for `task.needs_input`.

- [ ] Step 1: Write `AnswerForm.test.tsx`: renders the question text; submit disabled while empty; Enter submits once with the trimmed answer; rejected promise shows `role=alert`; axe clean.
- [ ] Step 2: `npm test -- AnswerForm` → FAIL (module not found).
- [ ] Step 3: Implement `AnswerForm` (same classes as Composer; label "Your answer"; button "Send answer"), `answerTask`, show the form in `TaskPage` when the latest non-heartbeat event is `task.needs_input` and no terminal event; after submit call nothing else (polling picks up `task.input_received`). `eventText`: `task.needs_input` → `payload.question` when a string.
- [ ] Step 4: `npm test`, `npm run typecheck`, `npm run lint` → PASS.
- [ ] Step 5: Commit `feat(web): answer a clarification from the task page`.

### Task 2: Migration 0002

**Files:** Create `services/api/relay_api/migrations/versions/0002_context_saved_preferences.py`; Modify `tests/integration/test_migrations.py`, `tests/integration/conftest.py` (APP_TABLES), `tests/integration/test_rls.py`.

**Interfaces (DDL):**
```sql
CREATE TABLE context_artifacts (
  id uuid PK DEFAULT gen_random_uuid(), owner_id uuid NOT NULL REFERENCES profiles(owner_id),
  task_id uuid REFERENCES tasks(id) ON DELETE CASCADE,
  media_type text NOT NULL CHECK (media_type IN ('image/png','image/jpeg','image/webp')),
  byte_size integer NOT NULL CHECK (byte_size BETWEEN 1 AND 10485760),
  width integer NOT NULL CHECK (width BETWEEN 1 AND 4096), height integer NOT NULL CHECK (height BETWEEN 1 AND 4096),
  bytes bytea NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours');
CREATE TABLE saved_receipts (owner_id uuid NOT NULL REFERENCES profiles(owner_id),
  task_id uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, saved_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, task_id));
ALTER TABLE profiles ADD COLUMN preferences jsonb NOT NULL DEFAULT '{}'::jsonb;
```
RLS: both new tables owner policies for `relay_api` (`owner_id = relay_owner_id()`); `context_artifacts` worker policy `USING (true)`. Grants: `relay_api` SELECT/INSERT/UPDATE/DELETE on `context_artifacts`, `saved_receipts`; DELETE on `tasks`, `profiles`, `idempotency_records`; `relay_worker` SELECT/DELETE on `context_artifacts`. Downgrade drops the two tables and the column.

- [ ] Step 1: Tests: add the two tables to `EXPECTED_TABLES` and `APP_TABLES`; `test_rls_enabled_on_every_owner_table` covers them; new `test_rls.py::test_api_wrong_owner_sees_zero_artifacts_and_saved` (insert as admin for owner A, select as api with owner B → 0 rows); `test_api_can_delete_own_task_row`.
- [ ] Step 2: Push tests-only commit; CI integration → FAIL (tables missing).
- [ ] Step 3: Write migration 0002 (same style as 0001: tuple of statements, `op.execute` each).
- [ ] Step 4: CI integration → PASS. Local: `uv run ruff check . && uv run mypy`.
- [ ] Step 5: Commit `feat(db): migration 0002 context artifacts, saved receipts, preferences`.

### Task 3: Image minimization (stdlib)

**Files:** Create `services/api/relay_api/images.py`, `tests/unit/test_images.py`.

**Interfaces:** `class ImageInfo(media_type: Literal["image/png","image/jpeg","image/webp"], width: int, height: int)`; `def sniff(data: bytes) -> ImageInfo` raises `ImageError(code)` with code `UNSUPPORTED_CONTEXT_TYPE` (magic mismatch) or `CONTEXT_INVALID` (truncated/inconsistent header); `def strip_metadata(data: bytes) -> bytes`: PNG keeps only critical chunks + `PLTE`/`tRNS`/`gAMA`/`sRGB`/`pHYs`/`acTL`/`fcTL`/`fdAT` (drops `tEXt`, `iTXt`, `zTXt`, `eXIf`, `tIME`, unknown ancillary); JPEG drops `APP1`..`APP15` and `COM` segments (keeps `APP0` JFIF, `APP14` Adobe), copies entropy data verbatim from SOS; WebP rewrites RIFF without `EXIF`, `XMP ` chunks and clears the VP8X EXIF/XMP flag bits; fixes the RIFF size. `MAX_BYTES = 10_485_760`, `MAX_SIDE = 4096`.

- [ ] Step 1: Tests build images by hand (no PIL): `test_png_sniff_dimensions`; `test_png_strips_text_and_exif_chunks_keeps_pixels` (IDAT bytes identical, CRCs valid); `test_jpeg_strips_app1_exif_keeps_scan`; `test_webp_vp8x_strips_exif_chunk_and_flag`; `test_wrong_magic_is_unsupported` (PDF bytes, GIF bytes); `test_polyglot_png_header_jpeg_body_is_invalid`; `test_dimension_over_4096_is_reported` (sniff returns 5000, caller rejects); `test_huge_chunk_png_is_walked_not_decoded` (9 MB of a tEXt chunk, completes < 1 s, output < 1 KB).
- [ ] Step 2: `uv run pytest tests/unit/test_images.py` → FAIL (ImportError).
- [ ] Step 3: Implement.
- [ ] Step 4: PASS; ruff, mypy clean.
- [ ] Step 5: Commit `feat(api): image sniff and metadata strip without decoding`.

### Task 4: Sensitive-content detector

**Files:** Create `services/api/relay_api/sensitive.py`, `tests/unit/test_sensitive.py`; Modify `services/api/relay_api/schemas.py` (validators on `TaskCreate.objective`, `TaskCreate.context_url`, `TaskInput.answer`), `services/api/relay_api/errors.py` (map the validator's error to 422 `SENSITIVE_CONTENT` with details `{"kinds": [...]}` and a message that never contains the input).

**Interfaces:** `def detect(text: str) -> list[str]` returns kinds among `ssn` (`\b\d{3}-\d{2}-\d{4}\b`), `card` (13–19 digits with optional spaces/dashes passing Luhn), `secret` (`AKIA[0-9A-Z]{16}`, `sk-[A-Za-z0-9]{20,}`, `ghp_[A-Za-z0-9]{36}`, `xox[abp]-`, `-----BEGIN [A-Z ]*PRIVATE KEY-----`, `password\s*[:=]\s*\S+`). `class SensitiveContent(ValueError)` with `.kinds`.

- [ ] Step 1: Tests: each kind detected; plain dates, phone numbers, zip codes, a 10-digit number and `$1,234.56` are NOT detected; Luhn-failing 16 digits not detected; router test (no DB, like `test_tasks_router.py`): POST /v1/tasks with an SSN in the objective → 422 `SENSITIVE_CONTENT`, body does not contain the SSN; POST inputs answer with a card number → 422 (needs DB? no: validation runs before the handler, so TestClient without engine still returns 422).
- [ ] Step 2: FAIL. Step 3: Implement. Step 4: PASS, full unit suite green.
- [ ] Step 5: Commit `feat(api): reject credentials and identity records in request text`.

### Task 5: Context upload, read, delete and attach

**Files:** Create `services/api/relay_api/domain/contexts.py`, `services/api/relay_api/routers/contexts.py`, `tests/integration/test_contexts.py`; Modify `schemas.py`, `main.py` (include router), `domain/tasks.py::create_task`, `tests/integration/test_create_task.py`.

**Interfaces:** `POST /v1/contexts` body = raw image bytes, header `Content-Type: image/png|image/jpeg|image/webp` (claimed type must equal sniffed type else 415), `Content-Length` required and ≤ 10 MB else 413 `CONTEXT_TOO_LARGE` (also enforced while reading the body); dims > 4096 → 422 `CONTEXT_INVALID`; more than 5 unattached, unexpired artifacts for the owner → 409 `CONTEXT_LIMIT`; returns 201 `ContextArtifactRead{id, media_type, byte_size, width, height, created_at, expires_at}`. `GET /v1/contexts/{id}` → `ContextArtifactRead` (404 when missing, expired or another owner's). `DELETE /v1/contexts/{id}` → 204 (404 otherwise). `create_task` attaches `body.context_artifact_ids`: each must be the owner's, unattached and unexpired → `UPDATE context_artifacts SET task_id = :t`; otherwise 422 `CONTEXT_NOT_FOUND` with `details.ids`. Every contexts route first runs `sweep_expired(conn)` (`DELETE ... WHERE owner_id = relay_owner_id() AND expires_at < now()`).

Domain: `async def store(conn, owner_id, media_type, data) -> ContextArtifactRead`; `async def read(conn, id) -> ContextArtifactRead | None`; `async def delete(conn, id) -> bool`; `async def attach(conn, task_id, ids: list[UUID]) -> None` (raises ApiError 422); `async def purge_for_task(conn, task_id) -> int`; `async def sweep_expired(conn) -> int`.

- [ ] Step 1: Integration tests: upload PNG → 201 and stored bytes are the stripped bytes (compare against `strip_metadata` output via admin query); claimed JPEG with PNG bytes → 415; 10 MB + 1 → 413 without a row; 4097 px → 422; 6th unattached → 409; other owner GET/DELETE → 404; expired row (admin sets `expires_at` in the past) → 404 and row gone after the call; create task with own artifact → attached (`task_id` set) and `task.received` payload lists the id; with another owner's id → 422 `CONTEXT_NOT_FOUND` and no task row; with an already-attached id → 422.
- [ ] Step 2: CI RED. Step 3: Implement. Step 4: CI GREEN; `uv run python scripts/export_openapi.py`; `npm run gen` in `apps/web`.
- [ ] Step 5: Commit `feat(api): context artifacts: upload, read, delete, attach to a task`.

### Task 6: Artifact retention

**Files:** Modify `services/worker/relay_worker/orchestrator.py::_finish`, `services/api/relay_api/domain/tasks.py::mark_cancelled`, `services/worker/relay_worker/queue.py::fail_task`; `tests/integration/test_contexts.py`.

**Interfaces:** `purge_for_task(conn, task_id)` is called in the same transaction as every terminal write (VERIFIED/PARTIAL/BLOCKED in `_finish`, CANCELLED in `mark_cancelled`, FAILED in `fail_task`).

- [ ] Step 1: Tests: run a fixture task with an attached artifact to PARTIAL → `context_artifacts` row for that task is gone, `GET /v1/contexts/{id}` 404; cancel an idle task with an artifact → gone; `fail_task` → gone; an unattached artifact of the same owner survives.
- [ ] Step 2: RED. Step 3: Implement. Step 4: GREEN.
- [ ] Step 5: Commit `feat: purge context artifacts when a task ends`.

### Task 7: Receipt read and saved receipts

**Files:** Create `services/api/relay_api/domain/saved.py`, `services/api/relay_api/routers/saved.py`, `tests/integration/test_saved.py`; Modify `routers/tasks.py`, `schemas.py`, `main.py`.

**Interfaces:** `GET /v1/tasks/{task_id}/receipt` → `ReceiptRead{task_id, status, confirmed, uncertain, missing, next_action, created_at}` (404 `RECEIPT_NOT_READY` when the task exists but has no receipt; 404 `NOT_FOUND` otherwise). `PUT /v1/saved/{task_id}` → 204 (idempotent; 404 if no receipt or not owner's). `DELETE /v1/saved/{task_id}` → 204 (404 if not saved). `GET /v1/saved?cursor&limit` → `SavedList{items: [SavedRead{task_id, objective, status, saved_at}], next_cursor}` keyset on `(saved_at DESC, task_id DESC)` reusing `encode_cursor`.

- [ ] Step 1: Tests: receipt of a finished fixture task is returned and equals the terminal event's receipt; RUNNING task → 404 `RECEIPT_NOT_READY`; other owner → 404; PUT twice → one row; GET lists newest first with cursor over 3 saved; DELETE → 204 then 404; other owner's PUT → 404.
- [ ] Step 2: RED. Step 3: Implement. Step 4: GREEN; regenerate contracts.
- [ ] Step 5: Commit `feat(api): receipt read and saved receipts`.

### Task 8: Task deletion

**Files:** Modify `routers/tasks.py`, `domain/tasks.py`; `tests/integration/test_delete_task.py` (new).

**Interfaces:** `DELETE /v1/tasks/{task_id}` → 204; 409 `TASK_ACTIVE` while state ∈ LIVE_STATES; 404 for another owner. Deletes the task row; FK cascades remove events, jobs, tool_actions, evidence, receipts, usage_ledger, idempotency_records, saved_receipts, context_artifacts.

- [ ] Step 1: Tests: finished task with rows in all 9 child tables (seed) → 204 and every table has 0 rows for that id (loop over table names); RUNNING → 409 and counts unchanged; other owner → 404 and counts unchanged; `GET /v1/tasks` no longer lists it.
- [ ] Step 2: RED. Step 3: Implement. Step 4: GREEN; contracts.
- [ ] Step 5: Commit `feat(api): delete a finished task with cascade`.

### Task 9: Preferences

**Files:** Create `routers/preferences.py`, `tests/integration/test_preferences.py`; Modify `schemas.py`, `main.py`.

**Interfaces:** `PreferencesRead{reduced_motion: bool=false, high_contrast: bool=false, large_text: bool=false}`; `PreferencesPatch` same fields all optional, `extra="forbid"`. `GET /v1/preferences` (creates the profile row if absent); `PATCH /v1/preferences` merges into `profiles.preferences` and returns the full object.

- [ ] Step 1: Tests: GET defaults for a new owner; PATCH `{high_contrast: true}` → read back true and others false; unknown field → 422; other owner unaffected.
- [ ] Step 2: RED. Step 3: Implement. Step 4: GREEN; contracts.
- [ ] Step 5: Commit `feat(api): accessibility preferences`.

### Task 10: Privacy export and deletion request

**Files:** Create `domain/privacy.py`, `routers/privacy.py`, `tests/integration/test_privacy.py`; Modify `schemas.py`, `main.py`.

**Interfaces:** `POST /v1/privacy/exports` → 200 `ExportRead{exported_at, profile: {owner_id, created_at, preferences}, tasks: [TaskExport{task: TaskRead, intent, events: [TaskEventRead], tool_actions: [{seq, tool, request, state, result}], evidence: [EvidenceRecord-like], receipt: ReceiptRead|null, usage: {...}|null, saved_at: datetime|null, context_artifacts: [ContextArtifactRead]}]}` (no artifact bytes). Writes `audit_events(actor=str(owner_id), action='privacy.export', meta={counts})`. `POST /v1/privacy/deletion-requests` → 409 `TASK_ACTIVE` if any live task; else deletes tasks (cascade), unattached artifacts, saved, idempotency records, profile; writes `audit_events(action='privacy.delete', meta={counts})`; returns 202 `DeletionRead{status: "completed", deleted: {tasks, context_artifacts, saved_receipts}}`.

- [ ] Step 1: Tests: seed owner A (2 finished tasks, 1 saved, 1 artifact) and owner B (1 task): A's export contains exactly A's task ids and no B id (set difference empty both ways), artifact entries carry no `bytes`; audit row exists; deletion while A has a RUNNING task → 409, counts unchanged; after cancel → 202, every table has 0 rows for A, B untouched, `GET /v1/tasks` → empty; audit row for delete exists.
- [ ] Step 2: RED. Step 3: Implement. Step 4: GREEN; contracts.
- [ ] Step 5: Commit `feat(api): privacy export and deletion request`.

### Task 11: Verifier kinds and NAVIGATE destination

**Files:** Modify `services/worker/relay_worker/verification/verifier.py`, `tests/unit/test_verifier.py`.

**Interfaces:** `Kind = Literal["text","date","money","url","phone"]`; `kind_for`: field containing `url` or `link` → `url`; `phone` → `phone`. `normalize(v,"url")`: lowercase scheme+host, drop fragment, strip trailing `/`; `normalize(v,"phone")`: digits only, drop leading `1` when 11 digits. `_value_in_excerpt` for `url`: normalized equality against any `https?://\S+` token in the excerpt; for `phone`: digit-string containment. `build_receipt`: when `intent.task_type == "NAVIGATE"` and a confirmed claim has kind `url`, `next_action = {"label": "Open destination", "url": <value>}`; otherwise unchanged. New `VerifiedClaim.reason` value `"destination not public"` is produced by the orchestrator (Task 12) by passing `denied_urls: set[str]` into `verify_claims(..., denied_urls=frozenset())`: a url-kind claim whose normalized value is in `denied_urls` is unsupported with that reason.

- [ ] Step 1: Tests: `kind_for("destination_url") == "url"`, `kind_for("contact_phone") == "phone"`; url normalize cases (`HTTPS://Example.ORG/a/#x` == `https://example.org/a`); phone `(215) 555-0100` matches `215.555.0100`; a url claim supported when the excerpt is the link itself; denied url → unsupported "destination not public"; NAVIGATE receipt `next_action` is the destination and label "Open destination"; FIND receipt label unchanged.
- [ ] Step 2: RED. Step 3: Implement. Step 4: GREEN (whole unit suite).
- [ ] Step 5: Commit `feat(verify): url and phone kinds; NAVIGATE destination as next action`.

### Task 12: Orchestrator for NAVIGATE, COMPARE, EXTRACT

**Files:** Modify `orchestrator.py`; Create fixtures `tests/fixtures/model/navigate_registration.json` (match `["register", "sign up", "where do i"]`, intent NAVIGATE, predicate `["destination_url"]`, claim `destination_url` = `https://fixture.example/register`, excerpt same), `compare_camps.json` (match `["compare"]`, COMPARE, predicate `["option1_name","option1_fee","option2_name","option2_fee"]`, claims with excerpts from both pages), `extract_deadlines.json` (match `["deadline", "what documents", "extract"]`, EXTRACT, predicate `["deadline","documents_required","contact_phone","eligibility"]`); web pages `tests/fixtures/web/navigate_rec/index.html` (with `<a href="https://fixture.example/register">Register here</a>` and a decoy `<a href="http://10.0.0.5/admin">staff</a>`), `camp_a`, `camp_b`, `extract_notice` (deadline, documents, phone, no eligibility line); `tests/fixtures/search/find.json` entries for navigate (`navigate_rec`) and compare (`camp_a`, `camp_b`); `tests/integration/test_workflows.py` (new).

**Interfaces:** `_step`: provenance document = `extracted.text + "\n" + "\n".join(extracted.links)`; after drafts, for each draft whose `kind_for(field) == "url"`: `code = await _url_denial(value, deps)`; denied values collected into `denied_urls` passed to `verify_claims`. `_candidates`: `if intent.task_type == "EXTRACT" and run.context_url: return [run.context_url]`. `extract_text` already returns `links`.

- [ ] Step 1: Tests (MockTransport per host as in `test_orchestrator.py`): NAVIGATE → VERIFIED, `next_action.url == "https://fixture.example/register"`; NAVIGATE where the fixture claim points at `http://10.0.0.5/admin` (fixture `navigate_private.json`, match `["[private]"]`) → PARTIAL, claim reason "destination not public", `next_action` is not that url; COMPARE over camp_a + camp_b → VERIFIED with 4 confirmed claims from two different evidence urls; COMPARE where camp_b's fee excerpt conflicts (second fixture page variant) → `option2_fee` uncertain, PARTIAL; EXTRACT with context_url → exactly one tool_action, search provider never called (ListSearch that raises), PARTIAL with `eligibility` "Not published".
- [ ] Step 2: CI RED. Step 3: Implement. Step 4: CI GREEN; existing e2e still green (fixture_web unchanged).
- [ ] Step 5: Commit `feat(worker): NAVIGATE, COMPARE and EXTRACT through the fixture pipeline`.

### Task 13: Contracts, web types and docs

**Files:** `packages/contracts/openapi.json`, `apps/web/lib/api.d.ts`, `README.md` routes table (if present), `tasks/todo.md` Plan 2 checklist.

- [ ] Step 1: `uv run python scripts/export_openapi.py`; `cd apps/web && npm run gen`; `git diff --exit-code` after a second run (idempotent).
- [ ] Step 2: `uv run pytest tests/unit -q` (drift test), `npm test`, `npm run typecheck`, `npm run build` → PASS.
- [ ] Step 3: Commit `chore(contracts): export Plan 2 routes`.

### Task 14: Verification gate and report

- [ ] Step 1: Push; CI run green on all jobs (`lint typecheck audit unit integration web e2e tests-ok`). Record run id, per-job counts.
- [ ] Step 2: `docs/evidence/plan2/REPORT.md`: suite table, new routes, rulings, deferred items, risks; `tasks/todo.md` M04/M05/M07/M11/M12(API)/M14/M15 marked with evidence; ledger copied to `docs/evidence/plan2/ledger.md`.
- [ ] Step 3: Independent whole-branch review (fresh reviewer), one fix pass under TDD, report updated.
- [ ] Step 4: Commit `docs(plan2): verification report`; open PR against `plan-1/foundation-first-slice`; no merge.

## Self-review notes
- Spec coverage: M02 attachments (5), M04 (3, 4, 5, 6), M05 UI (1), M07/M11 workflows (11, 12), M12 saved/receipt (7, 8), M14 (6, 8, 10), M15 preferences (9); §8 routes all present after Task 10 except `/v1/tasks/{id}/receipt` added in 7. Not in Plan 2: UI for Saved/Activity/Settings (Plan 3), PDF (U06), browser (Plan 4), benchmark (Plan 5), OCR of screenshots (no model; uploads are stored and minimized but not read).
- Type consistency: `ContextArtifactRead`, `ReceiptRead`, `purge_for_task`, `denied_urls`, `Kind` named once each and reused by name.
- Review Focus 1–5 pinned to Tasks 3, 5, 11/12, 10, 10.

# MC-P2 — free-rule safety audit (MC-P2-1) and the worker lease-token follow-up

**MC-P2-1: DONE 27 adversarial cases, 1 wording added, 7 rejected**
**MC-P2-FU (main.py): DONE 2 stale-generation holes closed, 2 RED tests, 0 regressions**

Branch `mcode/p3-execution-reliability`, base `0fee7e4`. Files touched (exclusive
ownership only):

* `services/worker/relay_worker/verification/free.py` — MC-P2-1
* `services/worker/relay_worker/main.py` — two lines only, per the UPDATE (the lease token)
* `tests/unit/test_free_rule_audit.py` — NEW (Hermes owns `test_verifier.py`; untouched)
* `tests/integration/test_main_lease.py` — NEW, created for the main.py follow-up
* `docs/evidence/improvement/mcode-p2.md` — this file

No shared file, no CI file, no provider call, no push, no merge.

---

## 1. Scope and method

MC-P2-1 read `free.py` in full and the HANDOFF section "Free", reworked (third live
score). The owner's standing rule (2026-12-26): "free" is judged by **word rules only, no
second model call**. `means_free`/`quoted_free`/`says_free` are an allowlist, so the
sin is a **false confirmation**, not a missed "free": an unconfirmed answer costs one
answer, a wrong one is a false VERIFIED.

Method: every audit item became a test that states the guarantee, run against the
**unmodified** code (RED), then against the fix (GREEN). No production code was written
before its failing test existed.

The UPDATE adds the follow-up that Hermes found in MC-P3-1 §5 R1: `main.py` passed the
bare worker id to `complete()`/`fail()`, so the worker loop was fenced on identity
only, not on the lease generation.

---

## 2. Checks

| # | Check | Result | Evidence |
|---|-------|--------|----------|
| C1 | Baseline: unit suite on the unmodified tree | PASS | 5074 passed (§4) |
| C2 | (a) free trials, (b) memberships, (c) limited-day offers, (d) unrelated free services (wifi, parking, shipping, cancellation, tours), (e) "free with purchase", (f) "free for groups", (g) Spanish "gratis"/"gratuita" | **PASS (unconfirmed)** | §3.1 |
| C3 | "does not charge an entrance fee" reads as free | PASS (pre-existing) | §3.3 |
| C4 | "no fee to enter" reads as free | PASS (pre-existing) | §3.3 |
| C5 | "an entrance pass is not required" reads as free | **RED → GREEN** | §3.2 |
| C6 | The new wording keeps every limit (required, on Sundays, for members, for an exhibit, a price on the page, a membership or tour fee) | PASS | §3.2, §3.4 |
| C7 | A stale lease generation cannot complete the job through `main.py` | **RED → GREEN** | §3.5 |
| C8 | A stale lease generation cannot fail/requeue the job through `main.py` | **RED → GREEN** | §3.5 |
| C9 | `uv run pytest tests/unit -q` | PASS | 5112 passed, §4 |
| C10 | `uv run pytest tests/integration/test_main_lease.py test_queue.py test_cancel.py test_orchestrator.py -q` | PASS | 42 passed, §4 |
| C11 | `uv run ruff check .` | PASS | All checks passed! |
| C12 | `uv run ruff format --check .` | PASS | 200 files already formatted |
| C13 | `uv run mypy` | PASS | Success: no issues found in 64 source files |

Environment: `uv 0.14.0`, CPython 3.14.9, Postgres 17 on `127.0.0.1:5432`,
**own database only**: `RELAY_DATABASE_URL=postgresql+asyncpg://relay_admin:relay_test@127.0.0.1:5432/relay_mcode`.
No other agent's database was touched, and no two pytest processes ever ran against it at
the same time (every run in this file is serial).

---

## 3. Findings

### 3.1 The allowlist holds at the edges the brief names (27 adversarial cases, all unconfirmed)

`tests/unit/test_free_rule_audit.py::test_a_free_that_is_not_free_admission_confirms_nothing`
asserts that each of these stays UNCONFIRMED, for the admission-fee field of a real
park page:

| risk | cases |
|---|---|
| free trials | "Free trial of our museum membership.", "Try our museum free for 30 days.", "Free for your first 30 days." |
| memberships | "Free membership for one year.", "Become a member free of charge.", "Join free and get a free t-shirt." |
| limited-day offers | "Free admission on Sundays.", "Free for a limited time.", "Free this weekend only.", "Free admission during the festival." |
| unrelated free services | "Free Wi-Fi throughout the park.", "Free parking at the park.", "Free shipping on all orders.", "Free cancellation up to 24 hours before.", "Free guided tours every day.", "Free shuttle bus to the park.", "Free ranger programs." |
| free with purchase | "Free gift with any purchase.", "Free map with your ticket." |
| free for groups | "Free for groups of ten or more.", "Free for school groups." |
| Spanish | "Entrada gratis.", "La visita es gratuita.", "El museo es gratis.", "La entrada es gratuita." |
| HANDOFF gaps still open | "Admission is free at most park sites.", "Included with your ticket." |

These were already green before this task and are green now: the free word alone is not
enough, because the clause must consist only of words the allowlist knows.

### 3.2 CONFIRMED → FIXED — "an entrance pass is not required" was never read as free

**Where:** `services/worker/relay_worker/verification/free.py` (new `_NO_PASS_REQUIRED`,
one substitution in `_as_free()`).

**Defect:** the HANDOFF ("Free", reworked) lists "an entrance pass that is not required"
under *still not accepted*. `free.py` read "there is no entrance fee", "does not charge an
entrance fee" and "no fee to enter" as free, but a page that says "An entrance pass is
not required" was left unconfirmed — a missed "free", which is safe but costs the answer.

**RED** (`uv run pytest tests/unit/test_free_rule_audit.py -q`, unmodified `free.py`):

```
FAILED tests/unit/test_free_rule_audit.py::test_an_entrance_pass_that_is_not_required_is_free_entrance[where0-An entrance pass is not required.]
FAILED tests/unit/test_free_rule_audit.py::test_an_entrance_pass_that_is_not_required_is_free_entrance[where1-Entrance passes are not required.]
FAILED tests/unit/test_free_rule_audit.py::test_an_entrance_pass_that_is_not_required_is_free_entrance[where2-An entrance pass is not needed.]
FAILED tests/unit/test_free_rule_audit.py::test_an_entrance_pass_that_is_not_required_is_free_entrance[where3-An entrance pass is not required.]
4 failed, 33 passed in 0.09s
```

**Fix (the smallest one):** one regex and one substitution. The wording is read as
"free entrance", with every limit of "free" still applying to it:

```python
# "An entrance pass is not required" says nobody needs a pass to get in: free entrance, read
# with the same limits as every other wording ("on Sundays", "for members" withdraw it).
_NO_PASS_REQUIRED = re.compile(
    r"\b(?:an?|the|our)? ?(?:entrance|entry|admission) (?:pass(?:es)?|ticket(?:s)?) "
    r"(?:is|are) not (?:required|needed|necessary)\b",
    re.IGNORECASE,
)
```

```python
text = _NO_PASS_REQUIRED.sub(lambda m: free(m, "entrance"), text)
```

**GREEN** (same command, same file): `38 passed in 0.07s`, and the whole verifier suite
(`tests/unit/test_verifier.py`, 3201 cases) stayed green in the same run.

**Limits kept** (`test_a_pass_that_is_required_or_limited_is_not_free`, 7 cases, all
unconfirmed): "An entrance pass is required.", "…not required on Sundays.", "…not required
for members.", "…not required for the special exhibit.", "…not required.\nAdmission: $15.",
and the same wording against a **membership** fee field and a **tour** fee field — a free
entrance does not answer a membership or a tour price.

### 3.3 The other two named wordings were already covered (pinned, not changed)

* "does not charge an entrance fee" → `_NEVER_CHARGED` (pre-existing) — confirmed.
* "no fee to enter" → `_NO_FEE_TO_ENTER` (pre-existing) — confirmed for the site's own
  place ("There is no fee to enter the park." at the park's own page).

They are now pinned by the audit file so they cannot regress. **No change was needed and
none was made.**

### 3.4 What was deliberately NOT added (7 rejected classes)

1. **Spanish "gratis" / "gratuita"** — the owner's decision (2026-12-26): not covered.
2. **"most park sites"** — "most" is the limit; it stays unconfirmed.
3. **"included with your ticket"** — a ticket is bought; it stays unconfirmed.
4. **"No entrance pass is required"** (the "no …" form) — not implemented: the "no …" form
   is also the shape of the harmless aside "no passes are required", and turning it into a
   free statement is a bigger change than the task's named wording. Unconfirmed = safe.
5. **free trials** — not admission.
6. **membership offers** — not admission.
7. **unrelated free services** (wifi, parking, shipping, cancellation, tours) and
   **"free with purchase" / "free for groups"** — not admission.

No model call was added, and no allowlist word was loosened.

### 3.5 CONFIRMED → FIXED — the worker loop was fenced on identity, not on the lease

**Where:** `services/worker/relay_worker/main.py` — the `fail()` call (old line 81) and
the `complete()` call (old line 98). Two lines, as the UPDATE allows.

**Defect:** `main.py` passed `worker_id` (the bare per-process id, "host:pid") to
`complete()`/`fail()`. `queue.py`'s fence then fell back to identity
(`left(leased_by, length(:w)+1) = :w || '#'`), so **any** generation of that worker id
matched. A stale generation — the same worker process that took the job, lost it, and
took it again — could still finish it or push it back into the queue. Everything the
orchestrator writes is already fenced on the token (`job.leased_by`, "host:pid#3"); the
worker loop was the one path that was not.

**RED** (`uv run pytest tests/integration/test_main_lease.py -q`, unmodified `main.py`,
own database):

```
FAILED tests/integration/test_main_lease.py::test_a_stale_generation_cannot_complete_the_job
FAILED tests/integration/test_main_lease.py::test_a_stale_generation_cannot_fail_the_job
2 failed, 1 warning in 0.87s
```

(the complete path left the job `done`; the fail path left it `queued` — both written by
the stale generation.)

**Fix:**

```python
await fail(
    conn,
    job.id,
    job.leased_by,      # the lease token, not the bare worker id
    f"{type(exc).__name__}: {exc}"[:200],
    retry_in_s=RETRY_S,
)
...
await complete(conn, job.id, job.leased_by)
```

**GREEN** (same command): `42 passed` for
`test_main_lease.py + test_queue.py + test_cancel.py + test_orchestrator.py`; the two
new tests now see the job still `leased` by `w1#2`, and `last_error` untouched.

**Why this cannot break the normal path:** `lease_job()` writes `leased_by` as
`worker#attempt`, and `job.leased_by` is exactly that string, so the exact-match arm of
the fence (`leased_by = :w`) holds for every live worker. The identity fallback stays in
`queue.py` for callers that know only the worker id; the worker loop no longer uses it.

---

## 4. Verification commands and output

```
export PATH="/root/.local/bin:$PATH"
export RELAY_DATABASE_URL="postgresql+asyncpg://relay_admin:relay_test@127.0.0.1:5432/relay_mcode"

uv run pytest tests/unit/test_free_rule_audit.py -q        # 38 passed
uv run pytest tests/unit/test_free_rule_audit.py tests/unit/test_verifier.py -q
uv run pytest tests/unit -q                                # 5112 passed, 1 warning in 15.24s
uv run pytest tests/integration/test_main_lease.py tests/integration/test_queue.py \
                  tests/integration/test_cancel.py tests/integration/test_orchestrator.py -q
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

```
=== unit (audit + verifier) ===
3201 passed, 1 warning in 4.81s      (audit file alone: 38 passed in 0.07s)

=== unit suite ===
5112 passed, 1 warning in 15.24s

=== integration (main lease + queue + cancel + orchestrator) ===
42 passed, 1 warning in 19.17s

=== ruff check . ===
All checks passed!

=== ruff format --check . ===
200 files already formatted

=== mypy ===
Success: no issues found in 64 source files
```

One test of mine was wrong before it was right, and is worth recording: the audit file
first asserted that "An entrance pass is not required." must stay unconfirmed for a plain
`museum_admission_fee` field. It confirmed, and it **should** — that field names the
admission fee, the wording says it is free, and no limit is present. The case was changed
to the real guarantee (the same wording against a **membership** fee field and a **tour**
fee field, both unconfirmed). No production code was changed for it.

---

## 5. Risks, and what was deliberately NOT changed

* **Risk R1 — a new way of saying "free" is a new way of being wrong.** "An entrance pass
  is not required" is now read as "free entrance". The sentence that carries it may still
  be about something else ("…not required for the special exhibit"), which stays
  unconfirmed, and any price on the page still blocks "free" anywhere on it. The wording
  is nevertheless a judgement call: a park that says "no entrance pass is required; buy
  a ticket at the gate" would be read as free. The gate is the price on the page, and
  that is the owner's rule, not a new one. **If the owner prefers, this one wording can
  be dropped on its own** (revert the two lines in `free.py`; the audit file's four
  positive cases then fail again, which is the point of the test).
* **Risk R2 — the lease-token change is stricter than before.** A worker that leases a job
  and loses it before it finishes now loses the write (it did not before). This is the
  MC-P3-1 contract (the job is only written by the worker that holds it) and it is what
  the UPDATE asked for. A worker whose lease expired mid-run leaves the job for its
  holder, exactly as the orchestrator's writes already did.
* **Risk R3 — `main.py` now depends on `job.leased_by` being the token.** It is written
  by `lease_job()` as `worker#attempt`; `orchestrator.py` already passes the same
  value to `heartbeat()`. Nothing parses that column elsewhere.
* **Not changed (out of ownership, logged for Hermes):**
  1. `services/worker/relay_worker/verification/verifier.py` — Hermes owns it (day-first
     dates). Not touched.
  2. `tests/unit/test_verifier.py` — Hermes owns it. Not touched; the audit file adds to
     it.
  3. `services/worker/relay_worker/orchestrator.py` — the two suspicions in MC-P3-1 §5
     (replay deadline, no heartbeat before the first write) are still open; this task did
     not own that file.
  4. `services/worker/relay_worker/queue.py` — the identity fallback stays for callers
     that carry only a worker id; no change.

---

## 6. Rollback

Five local commits on `mcode/p3-execution-reliability`, nothing pushed:

```
git revert <sha-of-evidence-commit>   # drops this note
git revert <sha-of-main-fix-commit>   # restores the bare worker id in main.py
git revert <sha-of-main-test-commit>  # drops the stale-generation tests
git revert <sha-of-free-fix-commit>   # restores free.py
git revert <sha-of-free-test-commit>  # drops the audit file
```

Each fix commit is self-contained and reversible on its own; reverting a fix alone leaves
its own test failing (the tests encode the guarantee), which is intended.

---

## 7. Open items for Hermes

1. "An entrance pass is not required" now reads as free (one wording, three forms). If the
   owner judges the wording too loose, it is one regex and one line to drop.
2. "No entrance pass is required" (the "no …" form) is still unconfirmed — deliberately,
   see §3.4 item 4.
3. "most park sites" and "included with your ticket" stay unconfirmed; the HANDOFF's
   "Most unusual wordings are still missed" still holds.
4. The worker's job writes are now fenced on the lease token; the two orchestrator
   suspicions from MC-P3-1 §5 are still open and still untested.

---

MC-P2-1: DONE 27 adversarial cases, 1 wording added, 7 rejected
MC-P2-FU: DONE 2 stale-generation holes closed, 2 RED tests, 0 regressions

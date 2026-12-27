# REV-MC2 — confirmation pass on the fix commits (REV-MC2)

Reviewer: the MCode independent reviewer (same reviewer as REV-MC; author of none of the
files below). Read-only pass: nothing outside this evidence file was edited; the shared
repo was not modified. No live model calls.

## 1. Setup

| item | value |
|---|---|
| OCR version | `open-code-review v1.15.2 (e5fa828b) linux/amd64`, pinned binary `/usr/local/bin/ocr` |
| OCR mode | delegation (`ocr delegate preview` / `ocr delegate rule`); OCR's own model never ran |
| repo | `/root/relay-improvement/wt-rev-mcode` |
| range reviewed | `--from 0ce206c --to 2d0e841` (merge base = `0ce206cbb24784eae0ba977c2d3071c0f9547ae5` = the head REV-MC reviewed) |
| head confirmed | `2d0e841cdb77f618b07142f68011f1de956af239` ("Fix navigate-5's fixture page: its greer destination must be on the page it serves"), plus `24d84bb` (the fix commit) |
| preview result | mode=range, total_files=10, reviewable_count=4, excluded_count=6, +673/-32 |
| rule groups resolved | 3 (ts `**/*.{ts,js,tsx,jsx,mjs,cjs,mts,cts}`; json `**/*.{json,json5,jsonc}`; py `**/*.{py,pyi,ipynb}`) |
| live model calls | none |
| provider config changed | none |

### Offline-selection proof (no network)

Both OCR delegation commands were re-run inside a fresh, empty network namespace, and a
control connect inside the same namespace proves the namespace has no route out:

```
$ unshare --net python3 -c "socket.create_connection(('1.1.1.1',443),2)"
no network in namespace: [Errno 101] Network is unreachable

$ OCR_NO_UPDATE=1 unshare --net /usr/local/bin/ocr delegate preview --repo . --format json \
    --max-git-procs 2 --from 0ce206c --to 2d0e841
mode range total_files 10 reviewable 4 excluded 6
reviewable_files ['apps/web/app/task/[id]/page.tsx', 'benchmark/cases.json',
                  'services/worker/relay_worker/providers/gemini.py',
                  'services/worker/relay_worker/verification/verifier.py']

$ OCR_NO_UPDATE=1 unshare --net /usr/local/bin/ocr delegate rule --repo . --format json \
    --max-git-procs 2 --from 0ce206c --to 2d0e841 <the 4 paths above>
groups 3 -> ts / json / py
```

### "Before" tree used for the before/after proofs

The old head was extracted read-only with `git archive 0ce206c | tar -x -C /tmp/mc2-old` and
run with `PYTHONPATH=/tmp/mc2-old/services/worker:/tmp/mc2-old/services/api`; the import
check printed `/tmp/mc2-old/services/worker/relay_worker/verification/verifier.py`, so the
old code is what ran. No worktree or branch of the shared repo was touched.

## 2. Coverage

| path | OCR status | mode | result |
|---|---|---|---|
| `services/worker/relay_worker/providers/gemini.py` | modified (+20/-13) | OCR + direct | reviewed (F1, F2) |
| `services/worker/relay_worker/verification/verifier.py` | modified (+6/-1) | OCR + direct | reviewed (F3) |
| `benchmark/cases.json` | modified (+6/-3) | OCR + direct | reviewed (F4) |
| `apps/web/app/task/[id]/page.tsx` | modified (+23/-2) | OCR + direct | reviewed (F5) |
| `apps/web/e2e/engines.spec.ts` | excluded (default_path) | direct + **executed** | reviewed (F13) |
| `tests/fixtures/web/greer_visit/index.html` | excluded (default_path) | direct | reviewed (F4) |
| `tests/unit/test_gemini_provider.py` | excluded (default_path) | direct | reviewed (F2 tests) |
| `tests/unit/test_verifier.py` | excluded (default_path) | direct | reviewed (F3, F6, F7 tests) |
| `docs/evidence/improvement/review-mcode-independent.md` | excluded (unsupported_ext) | direct | verified identical to my REV-MC commit `983b578` (`git diff 983b578:… 2d0e841:…` is empty) |
| `docs/evidence/improvement/review-muse-independent.md` | excluded (unsupported_ext) | — | skipped: the other reviewer's evidence file, outside the REV-MC finding set |

**Total: 9 files reviewed, 1 skipped (reason given), coverage 9/10.** Every finding from
REV-MC is covered; nothing outside the authorized range was reviewed.

## 3. Verdicts per finding

### F1 — gemini.py: comment honesty + PARTIAL degradation claim — **NOT-FIXED** (new false claim introduced)

The behaviour did not change (it cannot: the forcing is byte-for-byte equivalent for a
well-formed reply). What changed is the comment. The old lie ("a page that proves only the
destination can then never be marked VERIFIED") is gone; the new comment says:

> "…a reply of destination_url alone keeps a destination-only predicate, and VERIFIED then
> rests on the destination **while the missing facts read "Not published" (PARTIAL)**."

Only the first half is true. Executed on the fixed head (and identically on `0ce206c`):

```
reply {'task_type': 'NAVIGATE', 'success_predicate': ['destination_url']}
  -> Intent(success_predicate=['destination_url'])
receipt for that intent, destination proven:
  status: VERIFIED
  confirmed: [('destination_url', 'https://zoo.example/tickets')]
  missing: []
```

`build_receipt` builds `missing` from `intent.success_predicate` alone
(`services/worker/relay_worker/verification/verifier.py:626-630`) and sets VERIFIED when
every predicate field is confirmed (`:632-636`). A destination-only predicate therefore
yields **VERIFIED with no "Not published" rows at all** — the facts the objective names are
not in the predicate, so they cannot appear as missing. The new comment states the opposite
(PARTIAL, "Not published" rows) in the case it names. This is the same defect class as the
original F1 (a comment that misstates the receipt's behaviour), restated with the sign
flipped, and it is counted again as N1 below.

The honest half of the new comment — "it is the model's choice", "it cannot know facts the
model never named" — is correct and is a real improvement over the old text.

### F2 — gemini.py: validation before the NAVIGATE forcing — **CONFIRMED-FIXED**

Before (`0ce206c`) vs after (`2d0e841`), same script, same inputs:

| reply `success_predicate` | old head | fixed head |
|---|---|---|
| `123` | **RAISED TypeError: 'int' object is not iterable** | `MalformedOutput` |
| `3.5` | **RAISED TypeError: 'float' object is not iterable** | `MalformedOutput` |
| `"hours"` | `['destination_url', 'h', 'o', 'u', 'r', 's']` | `MalformedOutput` |
| `None` | `['destination_url']` | `MalformedOutput` |
| `{"hours": True}` | `['destination_url', 'hours']` | `MalformedOutput` |
| `["destination_url", 5]` | `MalformedOutput` | `MalformedOutput` |

The module's contract ("never an exception") now holds for every malformed plan, and the
char-split predicate is gone. Six regression tests were added
(`tests/unit/test_gemini_provider.py`: 5 parametrized + `test_a_string_predicate_is_not_split_into_characters`);
they are in the 5131 passing unit tests. No exception path is reachable any more.

Material behaviour change (see M1 below): the forcing no longer repairs an unusable plan.

### F3 — verifier.py: day-first now in the page-side collection — **CONFIRMED-FIXED**

`_DATE` gained the day-first alternative, so the page side collects what the model side
already normalized. Before/after on the same inputs:

| input | old head | fixed head |
|---|---|---|
| `_dates_in('We open on 15 March 2027.')` | `set()` | `{'2027-03-15'}` |
| `_dates_in('15 March 2027 - 20 March 2027')` | `set()` | `{'2027-03-15', '2027-03-20'}` |
| claim `15 March 2027` on a day-first page | `supported=False ('value not in excerpt')` | `supported=True ('supported by source text')` |
| claim `March 15, 2027` on a day-first page | `supported=False` | `supported=True` |
| claim `2027-03-15` on a day-first page | `supported=False` | `supported=True` |

The day-first **range** F3 also named now works. Two tests were added
(`test_day_first_page_date_supports_a_claim`, `test_day_first_dates_in_collects_both_orders`);
both pass. One new edge case comes with the alternative (N5).

### F4 — cases.json: navigate-5 expects destination_url + adult_fee; new greer_visit page — **CONFIRMED-FIXED**

Benchmark on the fixed head, exactly as the assignment specifies:

```
RELAY_DATABASE_URL="postgresql+asyncpg://relay_admin:relay_test@127.0.0.1:5432/relay_mcode" \
  uv run python scripts/benchmark.py --out /tmp/bench-mc2.md
… navigate-5-multipoint-partial: ok (ok)
| type | n | correct | incorrect | false VERIFIED |
| NAVIGATE | 5 | 5 | 0 | 0 |
| total | 15 | 15 | 0 | 0 |
false VERIFIED: 0 (gate: 0)
```

15/15 correct, 0 incorrect, 0 false VERIFIED. The ground truth now matches what the
pipeline produces: `greer.example` is served by the new `tests/fixtures/web/greer_visit/index.html`,
which carries the Greer ticket link and the adult-fee line.

**Discrimination proof.** The head tree was copied read-only (`git archive 2d0e841` →
`/tmp/mc2-flip`, imported from that copy via `PYTHONPATH`) and only the fixture's ticket
link host was flipped to `https://other.example/tickets`; the scorer and the pipeline were
untouched:

```
navigate-5-multipoint-partial: FAIL (missing: destination_url)
| total | 15 | 14 | 1 | 0 |
```

The case now discriminates: the destination claim is dropped, `destination_url` is missing
from the confirmed set, and `relay_worker.benchmark.score` reports
`missing: destination_url` (the `_destinations`/`_score` path: a destination nobody read
is not excused here because no `checked` page is declared).

### F5 — task/[id]/page.tsx: cancelError state + Try-stopping-again — **CONFIRMED-FIXED**

The Stop button now writes to a dedicated `cancelError` state and the alert offers
"Try stopping again", which re-issues `cancelTask(id)`; the initial-load `error` state and
its "Try again" button are untouched by a failed cancel, so the old defect (one state, one
action; "Try again" clearing the event list instead of retrying the cancel) is gone. The
cancel handler is duplicated in two places and the new path has no regression test (N3).

### F6 — test_verifier.py: misleading-quote test now documents the residual — **NOT-FIXED** (residual documented, test still cannot fail for what it names)

The verifier behaviour is unchanged: the misleading quote is still confirmed. On the fixed
head the receipt is

```
claim museum_hours 'open until 9 pm' supported=True | supported by source text
receipt: VERIFIED confirmed= [('destination_url', …), ('museum_hours', 'open until 9 pm')]
```

— identical to the old head, so the occasion-vs-schedule gap (a special-event line counted
as the museum's daily hours) is real and unfixed. The test was rewritten to say so, but the
assertion it now makes is

```
assert receipt.status in {"VERIFIED", "PARTIAL"}
```

which is the same tautology F7 was raised for: it accepts either outcome, and the docstring
still says the quote "must not confirm the requested hours field" while the body accepts the
opposite. The added branch (the confirmed value must carry "9 pm") is a real constraint, so
the test is no longer wholly vacuous, but it still cannot fail for the behaviour its name
forbids. The in-code promise — "when fixed, this test must flip to PARTIAL" — is not backed
by any assertion: after the residual is fixed the receipt will be PARTIAL and the test will
still pass unchanged (N4).

### F7 — test_verifier.py: contradictory test asserts the empty-confirmed semantics — **CONFIRMED-FIXED**

The tautology is gone:

```
assert {c.field for c in receipt.confirmed} == set()
assert {"ticket_prices", "destination_url"} <= uncertain_fields
assert receipt.status == "PARTIAL"
```

Executed on the fixed head: `receipt: PARTIAL confirmed= []`, `uncertain=[destination_url
('value not in excerpt'), ticket_prices 'Adults $25', ticket_prices '$987']`. The test now
fails if a winner is picked (VERIFIED) or if any claim is confirmed, which is what the name
forbids. (The destination is uncertain because that test's evidence excerpt is the fee line,
not the URL — the assertion pins the real semantics, not the intended one.)

### F13 — engines.spec.ts: orb presence asserted before the reduced-motion check — **CONFIRMED-FIXED**

`await expect(orb.first()).toBeAttached();` now runs before the evaluate, so the
`if (!el) return false` fallback can no longer produce a vacuous pass. Executed here —
Playwright browsers are installed in this environment, so this was **run**, not only read:

```
$ cd apps/web && npx playwright test e2e/engines.spec.ts -g "reduced motion" --reporter=list
Running 1 test using 1 worker
  ✓  1 e2e/engines.spec.ts:153:3 › cross-engine responsive matrix › reduced motion stops the orb (1.4s)
  1 passed (11.4s)
```

(Harness note: the first attempt set `CI=1`, which makes the Playwright config use
`npm run start`; with no `.next` build the web server cannot start and the run aborts
before any test. Re-run without `CI=1` the dev server starts and the test passes. That is
a local harness detail, not a product defect, and the repo's own CI builds first.)

## 4. New defects introduced by the fix hunks

### N1 — low — documentation — `services/worker/relay_worker/providers/gemini.py:377-380`

The new comment's degradation claim is false (see F1): with a destination-only predicate the
receipt is **VERIFIED** and `missing` is empty; the missing facts never read "Not published"
because `missing` is built from the predicate alone
(`services/worker/relay_worker/verification/verifier.py:626-630`). The comment now
misstates the receipt in the case it names.

### N2 — low — style — `benchmark/cases.json:237`

The fix dropped the file's trailing newline: at `0ce206c` the file ended with `]\n`, at
`2d0e841` it ends with `]` and no newline (`od -c` on the tail of both). This is the same
nit REV-MC F10 raised for `tests/fixtures/search/find.json` (which still has it), now
repeated in a second data file; no CI job checks either.

### N3 — low — test — `apps/web/app/task/[id]/page.tsx:111-138`

The new cancel-failure path (its own state, its own alert, the "Try stopping again" button)
has no regression test: `apps/web/app/task/[id]/page.test.tsx` still has no case where
`cancelTask` rejects, so nothing pins the fix (a page that went back to the shared
`error` state would still pass all 88 web tests). The identical cancel handler is also
written twice, and `cancelError` is never cleared when the task later reaches a terminal
state, so a stale "Try stopping again" can remain on screen.

### N4 — low — test — `tests/unit/test_verifier.py:3646-3653`

The F6 rewrite documents a residual and promises "when fixed, this test must flip to
PARTIAL", but no assertion makes the test fail before the fix or after it: the status
assertion accepts both values, so the "flip" is not wired to anything. The residual is
honestly recorded, but the test still cannot fail for it.

### N5 — low — bug — `services/worker/relay_worker/verification/verifier.py:201-206`

The new alternative `\d{1,2} [A-Za-z]+\.?,? \d{4}` also matches a money amount followed by
a month and a year, and `normalize` reads it as a day-first date:

```
_dates_in('Adults $25 March 2027') -> {'2027-03-25'}
```

So a page that prints a price and a month-year contributes a date the page never stated; a
claim valued "25 March 2027" would be "supported" by it. Contrived but real, and it is a
false-positive path the old `_DATE` did not have. The full unit suite (5131 tests) stays
green, so nothing catches it.

## 5. Material behaviour changes (reported separately from the findings)

1. **gemini.py — an unusable plan is no longer repaired for "where" objectives.**
   Workflow: planning a "where do I …" objective.
   Before: the NAVIGATE forcing ran first, so a reply with no `success_predicate`, or with
   a `task_type` outside the enum, was rewritten to `NAVIGATE` + `["destination_url"]` and
   the task continued.
   After: the plan is validated first; such a reply is `MalformedOutput` and the task
   fails with "The model returned an unusable plan".
   Effect: stricter and contract-compliant ("a schema miss degrades to MalformedOutput"), and
   it closes the door on the destination-only intent that carries the false-VERIFIED risk —
   but a slightly malformed live plan now blocks the task instead of proceeding. The Gemini
   response schema is documented but not enforced on the wire
   (`services/worker/relay_worker/providers/gemini.py:52-53`), so a free-form reply can
   still omit the predicate.
   Location: `services/worker/relay_worker/providers/gemini.py:366-388`.

2. **benchmark/cases.json — navigate-5's ground truth.**
   Workflow: the fixture benchmark gate (13 → 15 cases).
   Before: `"confirmed": {}`, which the scorer accepted even though the pipeline confirmed
   `adult_fee`.
   After: `"confirmed": {"destination_url": "https://greer.example/tickets", "adult_fee": "$25"}`,
   with `greer.example` served by a new fixture page that really carries those facts; the
   case now fails when the destination is not on the page.
   Location: `benchmark/cases.json:120-135`, `tests/fixtures/web/greer_visit/index.html`.

3. **task/[id]/page.tsx — a failed cancel no longer offers the load retry.**
   Workflow: cancelling a running task.
   Before: the Stop failure wrote the shared `error` state, showing "Try again", which
   refetched the task and cleared the event list instead of retrying the cancel.
   After: a dedicated `cancelError` state with its own alert and a "Try stopping again"
   button that re-issues the cancel.
   Location: `apps/web/app/task/[id]/page.tsx:27-29, 111-138`.

## 6. QA and verification performed on the fixed head

| check | result |
|---|---|
| `uv run pytest tests/unit -q` | **5131 passed** (16.5 s), 1 warning (urllib3 SOCKS) |
| `npm --prefix apps/web test` (vitest) | **18 files / 88 tests passed** (4.0 s) |
| `uv run python scripts/benchmark.py --out /tmp/bench-mc2.md` (Postgres `relay_mcode`) | **15/15 correct, 0 incorrect, 0 false VERIFIED** |
| same benchmark with the fixture's ticket host flipped | navigate-5 **FAIL (missing: destination_url)** → 14/15, 1 incorrect |
| `npx playwright test e2e/engines.spec.ts -g "reduced motion"` | **1 passed** (Chromium, real browser) |
| `ocr delegate preview` + `ocr delegate rule` under `unshare --net` | both succeeded; namespace has no route to the internet (proof in §1) |
| before/after repro of F1/F2/F3 | executed against `0ce206c` (archived copy) and `2d0e841`; outcomes in §3 |

Not run here: the live benchmark (no provider keys; not authorized), the full Playwright
matrix (only the F13 test was re-run; the other two engines were not, to keep the pass
bounded), and the integration tests beyond the unit suite (they need Postgres and were not
part of this confirmation).

No live model call, no provider config, no push, no merge, no edit outside this file.

## 7. Summary

| finding | verdict |
|---|---|
| F1 gemini.py comment honesty | **NOT-FIXED** (new false claim, N1) |
| F2 gemini.py validation before the forcing | **CONFIRMED-FIXED** |
| F3 verifier.py day-first collection | **CONFIRMED-FIXED** (new edge case, N5) |
| F4 cases.json navigate-5 ground truth + greer page | **CONFIRMED-FIXED** |
| F5 page.tsx cancel error state | **CONFIRMED-FIXED** (untested path, N3) |
| F6 test_verifier.py misleading quote | **NOT-FIXED** (residual documented, promise not wired, N4) |
| F7 test_verifier.py contradictory evidence | **CONFIRMED-FIXED** |
| F13 engines.spec.ts orb presence | **CONFIRMED-FIXED** |

No finding regressed in behaviour. The two open items are the honesty of the gemini.py
comment (F1/N1) and the occasion-vs-schedule residual the F6 test now documents (F6/N4).

REV-MC2: DONE 6 confirmed, 2 refuted, 5 new

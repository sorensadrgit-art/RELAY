# REV-MC — independent whole-branch review (adversarial pass)

Reviewer: the MCode independent reviewer (not the implementer of any file in this batch).
Read-only review of `review/mcode-wholebranch`; nothing outside this evidence file was edited.

## 1. Review setup

| item | value |
|---|---|
| OCR version | `open-code-review v1.15.2 (e5fa828b) linux/amd64`, pinned binary `/usr/local/bin/ocr` |
| OCR mode | delegation (`ocr delegate preview` / `ocr delegate rule`); OCR's own model never ran |
| repo | `/root/relay-improvement/wt-rev-mcode` |
| range | `--from dcfe48a --to 0ce206c` (`dcfe48a26f69f36e6e12d52d15cd94369276f57c` → `0ce206cbb24784eae0ba977c2d3071c0f9547ae5`) |
| merge base | `dcfe48a26f69f36e6e12d52d15cd94369276f57c` (equals `--from`) |
| HEAD at review time | `0ce206cbb24784eae0ba977c2d3071c0f9547ae5` |
| preview result | mode=range, total_files=31, reviewable_count=9, excluded_count=22, +2588/-82 |
| rule groups resolved | 3 (python `**/*.{py,pyi,ipynb}`; json `**/*.{json,json5,jsonc}`; ts `**/*.{ts,js,tsx,jsx,mjs,cjs,mts,cts}`) |
| live model calls | none |
| provider config changed | none |

### Offline-selection proof (no network)

Both OCR delegation commands were run inside a fresh, empty network namespace:

```
OCR_NO_UPDATE=1 unshare --net /usr/local/bin/ocr delegate preview --repo . --format json \
  --max-git-procs 2 --from dcfe48a --to 0ce206c
OCR_NO_UPDATE=1 unshare --net /usr/local/bin/ocr delegate rule --repo . --format json \
  --max-git-procs 2 --from dcfe48a --to 0ce206c <6 paths>
```

Both succeeded. A control connect inside the same namespace proves the namespace has no
route to the internet:

```
$ unshare --net python3 -c "socket connect 1.1.1.1:443"
no network in namespace: OSError [Errno 101] Network is unreachable
```

### Files excluded by OCR, and how they were handled

OCR excluded 22 files (22 × `default_path` / `unsupported_ext`). OCR's exclusion is a
*selection* boundary, not a review: the skill requires the reviewer to inspect the
excluded test/fixture files directly. Every file named in the assignment as direct review
was read and reviewed by hand (table in §2). No excluded file was silently dropped, and no
file outside the authorized scope was reviewed.

## 2. Coverage

OCR-selected files in this batch (6 of the 9 reviewable; `main.py`, `queue.py`,
`free.py` belong to the other reviewer and were **not** touched here):

| path | OCR status | mode | result |
|---|---|---|---|
| `services/worker/relay_worker/providers/gemini.py` | modified (+15/-3) | OCR + direct | reviewed |
| `services/worker/relay_worker/verification/verifier.py` | modified (+6/-0) | OCR + direct | reviewed |
| `benchmark/cases.json` | modified (+118/-23) | OCR + direct | reviewed |
| `apps/web/app/task/[id]/page.tsx` | modified (+28/-3) | OCR + direct | reviewed |
| `apps/web/app/signin/page.tsx` | modified (+3/-1) | OCR + direct | reviewed |
| `apps/web/components/receipt/Receipt.tsx` | modified (+3/-1) | OCR + direct | reviewed |

Direct review (OCR-excluded, in scope for this batch):

| path | status | result |
|---|---|---|
| `tests/unit/test_gemini_provider.py` | modified (+25/-6) | reviewed (new hunks) |
| `tests/unit/test_verifier.py` | modified (+241/-0) | reviewed (new hunks) |
| `tests/integration/test_workflows.py` | modified (+125/-0) | reviewed (new hunks) |
| `tests/fixtures/model/check_museum_wonder.json` | added | reviewed |
| `tests/fixtures/model/check_greer_partial.json` | added | reviewed |
| `tests/fixtures/web/museum_visit/index.html` | added | reviewed |
| `tests/fixtures/search/find.json` | modified (+46/-30) | reviewed |
| `apps/web/e2e/engines.spec.ts` | added (+164) | reviewed (static; not executed — no Playwright browsers here) |
| `apps/web/app/signin/page.test.tsx` | modified (+8/-0) | reviewed (new hunks) |
| `apps/web/app/task/[id]/page.test.tsx` | modified (+24/-0) | reviewed (new hunks) |
| `apps/web/components/receipt/Receipt.test.tsx` | modified (+51/-0) | reviewed (new hunks) |

**Total: 16 files reviewed, 0 skipped, coverage 16/16 = 100 %.**

## 3. Findings

### F1 — high — bug — `services/worker/relay_worker/providers/gemini.py` (lines 366–377, esp. 373)

The P0 fix keeps the fact fields **only if the model itself names them**. Nothing derives
them from the objective's own wording. The previous instruction taught the model the exact
opposite ("its only field is destination_url: the page to open, not the facts on it"), so
a model that keeps its habit answers `success_predicate: ["destination_url"]`, the
predicate stays destination-only, and the receipt can be VERIFIED on the destination alone
— the exact false VERIFIED this change exists to remove. The in-code comment claims the
opposite ("a page that proves only the destination can then never be marked VERIFIED").

Evidence (executed against this tree):

```
reply {"task_type":"NAVIGATE","success_predicate":["destination_url"]}
  -> Intent(success_predicate=['destination_url'])
reply {"task_type":"NAVIGATE","success_predicate":["destination_url","zoo_hours"]}
  -> Intent(success_predicate=['destination_url','zoo_hours'])
```

### F2 — medium — bug — `services/worker/relay_worker/providers/gemini.py` (line 373)

`data.get("success_predicate") or []` is assumed to be a list, and it is now dereferenced
*before* `Intent.model_validate`. The module's stated contract is "Any HTTP error, bad JSON
or schema miss degrades to MalformedOutput / no claims, **never an exception**"; a
malformed reply now raises instead:

```
reply {"task_type":"NAVIGATE","success_predicate":123}
  -> RAISED TypeError: 'int' object is not iterable   (not MalformedOutput)
reply {"task_type":"NAVIGATE","success_predicate":"hours"}
  -> Intent(success_predicate=['destination_url','h','o','u','r','s'])
```

The second case is worse than an exception: six one-letter fields, each unprovable, so the
receipt is permanently PARTIAL and shows five bogus "Not published" rows. Before this
change the branch overwrote `success_predicate` wholesale, so a malformed value could not
reach this code.

### F3 — high — bug — `services/worker/relay_worker/verification/verifier.py` (lines 152–158; cf. `_DATE` at line 201)

The day-first branch was added to `normalize()` only. The code that decides whether a
claim is *proven* is `_states()`, which for dates compares against `_dates_in(excerpt)`,
and `_dates_in` is driven by the `_DATE` regex — which has no day-first alternative.
So a page that writes the date day-first, which is the case the change's own comment names
("UK-style pages and plenty of US institutions write them"), is still invisible to the
comparison, and the claim is thrown away as "value not in excerpt" → "Not published" →
PARTIAL. The new branch only helps when the **model's value** is day-first and the **page**
is month-first.

Evidence (executed):

```
normalize('15 March 2027','date')       = 2027-03-15
_dates_in('We open on 15 March 2027.') = set()          <-- not collected
_dates_in('We open on March 15, 2027.')= {'2027-03-15'}
_states(value='March 15, 2027', excerpt='We open on March 15, 2027.')  = True
_states(value='15 March 2027',  excerpt='We open on March 15, 2027.')  = True   (the new branch)
_states(value='15 March 2027',  excerpt='We open on 15 March 2027.')  = False  (the real case)
_states(value='March 15, 2027', excerpt='We open on 15 March 2027.')  = False
```

A day-first *range* ("15 March 2027 - 20 March 2027") is also lost: `_dates_in` yields
nothing and `normalize` cannot parse a range. `_DATE` needs the same day-first
alternative for the change to do its job.

### F4 — medium — bug — `benchmark/cases.json` (lines 104–131; `navigate-5-multipoint-partial`)

The new case's ground truth is wrong, and the scorer cannot see it. The case maps
`greer.example` to the `museum_visit` fixture, so the page served for greer.example is
the Museum of Wonder's page, whose only link is `https://museum.example/tickets`. The
Greer model fixture (`tests/fixtures/model/check_greer_partial.json`) then claims
`destination_url` with the excerpt "https://greer.example/tickets" — not on the page, so
dropped — and `adult_fee` with the excerpt "General admission: Adults $25, Children $12.",
which *is* on the page, so it is supported. The receipt therefore confirms
`adult_fee = "$25"` and is PARTIAL only because `destination_url` and `greer_hours` are
missing. The case declares `"confirmed": {}`.

Evidence (executed): the fixture does not contain the Greer URL
(`"https://greer.example/tickets" in page → False`), the destination claim is dropped
("excerpt not found in document"), `adult_fee` is "supported by source text", and the
receipt is `status=PARTIAL, confirmed=[('adult_fee','$25')]` — while the case expects
`confirmed: {}`. And the scorer accepts it:

```
score(n5,'PARTIAL',{})                  -> correct=True  reason='ok'
score(n5,'PARTIAL',{'adult_fee':'$25'}) -> correct=True  reason='ok'  claims_unjudged=1
```

because `_fact_for()` returns `None` for a confirmed claim that matches no expected
fact, and the "against" check only flags contradictions. So the new gate case asserts a
ground truth the pipeline does not produce and cannot detect the difference. (By contrast
`navigate-4-multipoint` does discriminate: dropping `child_fee` →
`correct=False, reason='missing: child_fee'`.)

### F5 — medium — bug — `apps/web/app/task/[id]/page.tsx` (lines 113, 119–125; `retry` at 48–56)

The "Try again" button is driven by the shared `error` state, but the Stop button writes
to that same state (line 113: `cancelTask(id).catch((e: Error) => setError(e.message))`).
A failed cancel therefore shows the same alert and the same "Try again" button, and
clicking it does **not** retry the cancel: it re-fetches the task and clears the event list
(`setEvents([])`, line 52), which removes the terminal event and the receipt from the
screen until the poll refetches them. The button's own comment scopes it to "a failed
initial load". Two different failures, one state, one action.

### F6 — medium — test — `tests/unit/test_verifier.py` (line 3612)

`test_misleading_quote_does_not_confirm_a_requested_fact` does not test what it names.
The claim "open until 9 pm", quoted from "Special event Friday: open until 9 pm.", **is**
supported ("supported by source text") and lands in `receipt.confirmed`; the receipt is
PARTIAL only because `destination_url` is missing from the predicate. The test asserts
only `receipt.status == "PARTIAL"`, so it passes for a reason unrelated to the misleading
quote. Nothing asserts that `museum_hours` is left unconfirmed.

Evidence (executed):
```
supported: [('museum_hours','open until 9 pm','supported by source text')]
status: PARTIAL | confirmed: ['museum_hours'] | missing: ['destination_url']
```

### F7 — low — test — `tests/unit/test_verifier.py` (line 3699)

`test_contradictory_evidence_prevents_false_confirmation` asserts
`receipt.status in {"VERIFIED", "PARTIAL"}` — either value passes, so the test cannot fail
for the false confirmation its name forbids, and the assertion contradicts its own
docstring ("leave it unconfirmed: PARTIAL, and both claims listed as uncertain, never a
picked winner marked VERIFIED"). `assert receipt.status == "PARTIAL"` would pin the claim.

### F8 — low — test — `tests/unit/test_gemini_provider.py` (lines 636–643)

The new provider test builds the model's reply as
`[f for f in fields if f != "destination_url"]` — i.e. it hands the provider a reply that
already contains the facts. It pins the pass-through (and is RED on `dcfe48a`) but not the
P0 guarantee: the decisive case — the model naming only `destination_url`, which the
previous instruction taught it — is not covered, and that case still yields a
destination-only predicate (F1).

### F9 — low — test — `tests/unit/test_verifier.py` (lines 106–109)

The day-first cases were added to the `normalize` parameter list only. They pin the new
branch but not the behaviour the change is for (a day-first date **on the page** proving a
claim), which is exactly where the fix does not reach (F3).

### F10 — low — maintainability — `benchmark/cases.json`, `tests/fixtures/search/find.json`

Both JSON files were wholly re-formatted in the same diff (`cases.json`: every object
expanded from one line to many; `find.json`: re-indented from two spaces to one), so the
two real additions are buried in ~140 lines of whitespace churn. `find.json` also lost its
trailing newline — the file now ends with `]` and no `\n` (`od -c` confirms) — which
no CI job catches (CI runs `ruff check` / `ruff format --check` only).

### F11 — low — maintainability — `tests/fixtures/search/find.json` (lines 1–15)

The fixture search order is load-bearing and undocumented.
`FixtureSearchProvider.candidates` (`services/worker/relay_worker/providers/search.py`
lines 20–25) returns the **first** entry whose match phrase is a substring of the
objective. Both new objectives ("Where do I check the Museum of Wonder's hours and ticket
prices?", "Where do I check the Greer Art Center's hours and admission fees?") contain
"where do i", which the pre-existing fourth entry matches; the new entries only win
because they were inserted *before* it. The file carries no comment recording that
dependency, so a future case whose objective contains both a new phrase and "where do i"
silently changes host.

### F12 — low — test — `apps/web/e2e/engines.spec.ts` (the "task receipt fits" test)

`page.getByRole("link", { name: "fixture.example" })` now resolves only by Playwright's
default *substring* name matching: this branch changed the citation link's accessible name
to the full URL ("https://fixture.example/"), so the assertion matches a different name
than it reads. It still passes, but it no longer asserts what it appears to assert. Use the
full URL, or `exact: true`.

### F13 — low — test — `apps/web/e2e/engines.spec.ts` ("reduced motion stops the orb")

`const animated = await page.evaluate(() => { const orb = document.querySelector("[data-state]");
if (!orb) return false; ... })` returns `false` when no `[data-state]` element is found,
so `expect(animated).toBe(false)` passes vacuously if the orb disappears or its attribute
is renamed — the test cannot fail for the thing it names.

## 4. Material behaviour changes (reported separately from the findings)

1. **Intent layer — the NAVIGATE predicate.**
   Workflow: planning a "where do I …" objective, then the receipt's VERIFIED gate.
   Before: the branch overwrote `success_predicate` with exactly `["destination_url"]`.
   After: the predicate is `["destination_url", *model's own facts]`.
   Effect: a NAVIGATE receipt is VERIFIED only when the named facts are proven too — but
   only for facts the model names (F1).
   Location: `services/worker/relay_worker/providers/gemini.py` 366–377.

2. **Model prompt — the instruction to list facts.**
   Workflow: the live intent call.
   Before: "A question about where to find, see, order or start something is NAVIGATE, and
   its only field is destination_url: the page to open, not the facts on it."
   After: the model is asked to list the facts the objective names after
   `destination_url`. A model that follows the new instruction produces multi-field
   predicates; one that does not leaves the previous behaviour (F1).
   Location: `services/worker/relay_worker/providers/gemini.py` 94–104.

3. **Verification — day-first spelled dates.**
   Workflow: a date value that is a whole spelled date.
   Before: "15 March 2027" normalized to itself. After: to "2027-03-15" — but only through
   `normalize()`; the page-side comparison is unchanged (F3).
   Location: `services/worker/relay_worker/verification/verifier.py` 152–158.

4. **Task page — manual retry.**
   Workflow: a failed initial task load.
   Before: an error alert only, no way to retry. After: a "Try again" button that refetches
   the task and restarts the poll. Side effect: it also appears for a failed cancel, where
   it does not retry the cancel and clears the events (F5).
   Location: `apps/web/app/task/[id]/page.tsx` 48–56, 119–125.

5. **Task page — the Stop button.**
   Workflow: cancelling a running task.
   Before: the Stop button stayed visible until a terminal event arrived. After: it is
   hidden while the task state is `CANCEL_REQUESTED`.
   Location: `apps/web/app/task/[id]/page.tsx` 108.

6. **Sign-in — invalid token feedback.**
   Workflow: entering a malformed development token.
   Before: no `aria-invalid`, and the hint was a static paragraph. After:
   `aria-invalid="true"` on the field and the hint is a `role="status"` live region, so
   the change from "The token is kept in this browser only." to the error sentence is
   announced. Location: `apps/web/app/signin/page.tsx` 48, 52.

7. **Receipt — citation accessible names.**
   Workflow: reading the receipt with a screen reader.
   Before: a citation link's accessible name was the short host, so two citations from the
   same host were indistinguishable. After: the accessible name is the full URL; the visible
   text stays the host. Location: `apps/web/components/receipt/Receipt.tsx` 24.

8. **Benchmark gate — two cases.**
   Workflow: `python scripts/benchmark.py` (the CI gate; 13 → 15 fixture cases) and the
   fixture-search table behind them. `navigate-4-multipoint` is a multi-part VERIFIED case;
   `navigate-5-multipoint-partial` is the partial twin (F4).

## 5. QA and verification performed

| check | result |
|---|---|
| `uv run ruff check .` | All checks passed! |
| `uv run ruff format --check .` | 206 files already formatted |
| `pytest tests/unit/test_gemini_provider.py tests/unit/test_verifier.py tests/integration/test_workflows.py tests/unit/test_benchmark_scoring.py` | **4624 passed, 12 skipped** (14.9 s) |
| `npx vitest run` on the three changed TSX test files | **3 files / 16 tests passed** |
| `ocr delegate preview` + `ocr delegate rule` under `unshare --net` | both succeeded, no network (proof above) |

**Not executed here, and why:**

* All 12 pytest skips are `tests/integration/test_workflows.py` — "RELAY_DATABASE_URL not
  set: integration tests need Postgres". The two **new** P0 integration tests
  (`test_multipoint_navigate_partial_when_a_requested_fact_is_unproven` and
  `test_multipoint_navigate_verified_when_every_requested_fact_is_proven`, lines 206 and
  245) are therefore **unverified** in this environment; they are the only end-to-end proof
  of the P0 and they did not run.
* `scripts/benchmark.py` (the fixture harness behind `benchmark/cases.json`) also needs
  Postgres. The two new cases' expectations were therefore checked against the scorer
  directly (`relay_worker.benchmark.score`) and against a hand-built receipt
  reproducing what the pipeline produces (F4).
* `apps/web/e2e/engines.spec.ts` was reviewed statically: Playwright browsers are not
  installed here, so the cross-engine matrix was not re-run.
* No live model call, no provider config, no push, no merge, no edit outside this file.

## 6. Method

Every diff hunk was read with context
(`git --no-pager diff --no-ext-diff --no-textconv --no-color dcfe48a..0ce206c -- <path>`),
and ambiguous hunks were resolved with `git show`/`blame`/`log` against the resolved
rule group for that file — not a generic checklist. Each finding above was then executed
against this tree to confirm the behaviour claimed (a finding that did not reproduce was
discarded). Likely false positives were dropped silently.

REV-MC: DONE 16 files reviewed, 13 findings, 0 skipped

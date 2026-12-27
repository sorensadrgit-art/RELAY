# REV-MU2: independent review of the residual-fix hunks (Hermes, at e12bd72)

Scope: diff `6dd3863..37a0d5b` (hunks landed in `e12bd72`), reviewed at
`37a0d5b`. Read-only except this file. No live calls; no local Postgres in
this session (connection refused), so the rehearsal re-run was not performed
and item 4 is justified from code plus the heldout checked list.

## 1. F1 guard (`gemini.py`: `_ASKS`, `_required_facts`, `_KIND_MARKS`, `_covers`, split forcing)

Verdict: **CONFIRMED-CLOSED**, with documented residual limitations (none hit heldout).

- Over-reach: "hours and ticket prices" yields required
  `['hours', 'prices', 'ticket_prices']`, but the forcing loop collapses it:
  probe gives predicate `['destination_url', 'hours', 'prices']`
  (`ticket_prices` is covered by `prices` via `_covers`). No duplicate field
  is added, and the generic `prices` field stands in for ticket prices at
  verification. Benign.
- Under-reach (confirmed misses): "Where do I find when the museum opens?"
  yields required `[]` (no `open`/`opens` word in `_ASKS`) and the predicate
  stays `['destination_url']`; "ages" and bare "membership" have no entries;
  "Where can I find the zoo's hours?" does not match `_ASKS_WHERE`. None of
  the 25 heldout navigate objectives use these wordings (all are
  "Where do I …" or "Where does … list …"), so this is a residual limitation
  with no heldout impact.
- `_covers` against all real heldout `confirmed` field names: admission/fee
  families map correctly (`admission_prices` covers every `*admission` and
  `*fee` field; `phone_number` covers all `*phone` fields). Two notes:
  `hours` covers `days_open` (via the `open` mark) — a days-only predicate
  would suppress a required hours field; no heldout NAVIGATE case does this
  (the days+hours case is FIND, outside the guard). And `ticket_prices`
  matches no real heldout field — harmless, because the guard itself adds
  `prices`, which covers it.
- `_ASKS_WHERE` boundary: "Where does the park service list ticket prices?"
  matches (`True` by probe), as does heldout-navigate-7 ("Where does the
  National Park Service list the ferry ticket prices …"). Correct boundary
  for the heldout set.

## 2. F6 occasion rule (`verifier.py`: `_OCCASION`, `_occasion_limited`, chain position)

Verdict: **DEFECT-FOUND (minor)** — one genuine wording hole; the
answer-loss question judges honest.

- Answer-loss risk: a seasonally-only venue ("Summer hours: daily 12-6" as its
  entire schedule) is refused, but the receipt keeps the row under
  `uncertain` with reason "hours of an occasion, not the regular schedule"
  (verified: `build_receipt` lists fields with uncertain claims as uncertain,
  never as "Not published", and `_settle` preserves the reason). Status is
  PARTIAL, the quote and value stay visible. Conservative but honest — no
  silent answer loss. No heldout case is a seasonal-only venue.
- Missed wordings (probed): "Extended Friday hours: open late" → `False`;
  "members-only hours: 5-8pm" → `False`; "during the festival, open until
  10pm" → `False`. The first two misses are arguably correct (a recurring
  weekly late night or members' slot is schedule vocabulary, and
  "extended-hours weekend" IS caught). The third is a real hole: a dated
  occasion phrased without a trailing hours-word slips through and could
  false-confirm. Minor defect, no heldout impact; suggested fix is a
  `during/for … festival|event` clause independent of a trailing hours-word.
- Scoping on non-hours fields: the `hours?|open` field-name guard holds —
  `adult_fee` with an occasion excerpt returns `False`. `days_open` returns
  `True`, which is defensible (holiday-weekend days are not regular days).
  Substring over-fire (e.g. a hypothetical `reopening_fee`) affects no
  heldout field.

## 3. New unit tests (`test_gemini_provider.py`, `test_verifier.py`)

Verdict: **CONFIRMED-CLOSED** — they pin behavior, not implementation.

- The F1 tests drive the public `propose_intent` with a destination-only
  model reply and assert predicate contents (destination first, required
  facts present, no duplicates, pure navigation untouched).
- The F6 tests drive the public `verify_claims`/`build_receipt` and assert
  PARTIAL status plus the uncertain reason string; the old strict-`xfail`
  was properly removed, not edited into silence.
- One assertion consults private `gemini._covers` as a disjunct
  (`_covers(fact, f) or fact in f`), which is a mild implementation
  coupling, but the asserted property (the predicate covers the named fact)
  is behavioral. Acceptable.

## 4. Rehearsal expectation (`test_live_rehearsal.py` → "CRASHED 1, PARTIAL 1, VERIFIED 6")

Verdict: **CONFIRMED-CLOSED** — the new expectation is the honest one.

- SAMPLE is the first 2 cases per task type: `[find-1, find-2, navigate-1,
  navigate-2, compare-1, compare-2, extract-1, extract-2]`. The crashed case
  (`_third_case_only`, index 2) is navigate-1; the PARTIAL case is
  navigate-2 (index 3).
- navigate-2's oracle predicate is destination-only (its `confirmed` holds
  only `destination_url`). The F1 guard expands it to
  `[destination_url, hours, prices]`; the simulated page serves no fact
  lines, so hours+prices go unproven → PARTIAL. The real page's `checked`
  list corroborates exactly this: prices proven, "hours for the day of the
  visit only". A destination-only VERIFIED for navigate-2 would repeat the
  original defect class.

## Verification run

- `tests/unit` via the repo venv (this worktree has no pytest of its own;
  `uv run` cannot fetch in this sandbox): **5142 passed, 7 failed** of 5149.
  All 7 failures are in `test_dependency_register.py`/`test_licence.py`,
  failing inside a `uv export` subprocess (environmental), on files the
  diff does not touch — unrelated to these hunks.
- Touched-file suites: `test_gemini_provider.py` + `test_verifier.py` =
  **3308 passed**.
- `tests/integration/test_live_rehearsal.py`: skipped without
  `RELAY_DATABASE_URL`; with the documented URL it errors at connect
  (`ConnectionRefusedError: 127.0.0.1:5432` — no Postgres in this session).
  Not re-runnable here; item 4 verified by reading instead.
- Probes (all against this worktree via
  `PYTHONPATH=services/worker`, repo venv python):
  - `_ASKS_WHERE.match("Where does the park service list ticket prices?")`
    → `True`.
  - `_required_facts("Where do I check the Please Touch Museum's hours and
    ticket prices?")` → `['hours', 'prices', 'ticket_prices']`;
    destination-only reply → predicate
    `['destination_url', 'hours', 'prices']`.
  - `_required_facts("Where do I find when the museum opens?")` → `[]`,
    predicate stays `['destination_url']`; "Where can I find the zoo's
    hours?" matches guard → `False`.
  - `_occasion_limited(museum_hours, …)`: "Summer hours: daily 12-6" →
    `True`; "Holiday hours: 10 am - 7 pm." → `True`; "Open daily 10 am -
    5 pm." → `False`; "Extended Friday hours: open late" → `False`;
    "during the festival, open until 10pm" → `False`; "members-only hours:
    5-8pm" → `False`; field `adult_fee` → `False`; field `days_open` →
    `True`.
  - `_covers` sweep over all 100 heldout `confirmed` names: see item 1
    (`days_open` under `hours`; `ticket_prices`/`deadline` match nothing).

## Coverage

| Item | Subject | Verdict |
|---|---|---|
| 1 | F1 objective-word guard | CONFIRMED-CLOSED (residual under-reach noted) |
| 2 | F6 occasion rule | DEFECT-FOUND (minor: "during the festival" hole) |
| 3 | New unit tests | CONFIRMED-CLOSED |
| 4 | Rehearsal expectation change | CONFIRMED-CLOSED |

REV-MU2: DONE 1 closed-clean (F1), 1 minor defect (F6 "during the festival" wording hole), tests behavior-pinning, rehearsal expectation honest; suite 5142 passed with 7 environmental failures, touched files 3308 passed.

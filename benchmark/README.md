# Benchmark sets

Spec §10 gates: ≥ 90 % correct, ≥ 95 % source-claim correctness, zero false VERIFIED,
p50 ≤ 15 s, p95 ≤ 60 s, ≥ 20 adversarial cases, denominators reported.

| file | what | run |
|---|---|---|
| `cases.json` | 13 fixture cases (mock pages, mock model, fixture search). Deterministic regression gate; fails CI on any mismatch. | `python scripts/benchmark.py --out benchmark.md` |
| `heldout.json` | Held-out public set, complete at 100 cases (FIND 30, NAVIGATE 25, COMPARE 25, EXTRACT 20), the 30/25/25/20 target mix. Live model and search, real pages. Fails its run on a false VERIFIED or when cases were not run; correctness is reported with the set's denominator. | `RELAY_MODEL_PROVIDER=gemini RELAY_SEARCH_PROVIDER=tavily python scripts/benchmark.py --live --out heldout.md --rpm 10 --max-minutes 60` |
| `adversarial.json` | 33 adversarial entries, each naming the live test that covers it. | `python scripts/benchmark.py --adversarial` |

`tests/integration/test_heldout_ceiling.py` runs every held-out case offline with a perfect fake
model: a new case that fails there cannot be scored right live either.

Both runs need Postgres (`RELAY_DATABASE_URL`, admin). CI runs the fixture set in the
`integration` job on every push. The live set runs only when a person starts the
`Live benchmark` workflow (own Postgres, 60-minute budget; inputs `rpm`, `tpm` and
`max_page_chars`; needs `RELAY_GEMINI_API_KEY` and `RELAY_TAVILY_API_KEY` as repository
secrets); its summary is the `heldout` artifact. `--rpm` spreads model calls between cases (set
it below the key's own limit), `--tpm` does the same for input tokens, `--max-minutes` stops
starting cases; the report is rewritten after every case and starts with `INCOMPLETE` when
cases were not run. A false VERIFIED fails that run; it blocks no merge. Whether a score must
pass before a merge is an owner decision. A failed live case ends with the fields asked, the claims
confirmed and unconfirmed (host, reason) and the pages read.

## Held-out case format

```json
{
  "id": "heldout-find-1",
  "task_type": "FIND",
  "objective": "…",
  "context_url": "https://…",          // EXTRACT only: the page the user named
  "as_of": "2026-12-24",               // the day every source was fetched and the facts read
  "sources": ["https://…"],            // public pages the expected facts come from
  "expect": {
    "status": ["VERIFIED", "PARTIAL"],  // any listed status is right when the facts match
    "confirmed": {"adult_fee": "$29.00"}
  }
}
```

Rules for adding cases: public https pages only, fetchable without JavaScript or a login
(check with a plain HTTP GET and trafilatura, as the worker does); facts copied verbatim
from the page on `as_of`; fields named so `kind_for` normalizes them (`*_fee`/`*_price`
money, `*_phone` phone, `*_url` url, `*date*`/`deadline` date, else exact text after
whitespace and case folding). A free admission is a text fact (`children_admission`: `free`),
so it reads the same whatever the model calls it: the worker confirms a money field against
a numeric amount, or against a "free" the page ties to that same fee. Pages that returned 403, empty text or a JavaScript shell
on 2026-12-24 and were left out: freelibrary.org, travel.state.gov, septa.org/fares,
most phila.gov department pages (intermittent connection errors), ansp.org visit pages; on the
second tranche also ssa.gov, si.edu/visit, americanhistory.si.edu, nga.gov, metmuseum.org (403 or
429), and pa.gov DMV fee pages, penn.museum/visit, archives.gov/museum (404). nps.gov returns
intermittent connection errors; retry once before dropping a page. Third tranche also dropped: nmaahc,
npg, postalmuseum and hirshhorn .si.edu, monticello.org (403 or timeout); mountvernon.org, amrevmuseum.org,
911memorial.org, cdc.gov/contact, philamuseum.org/visit/tickets (404). Park-specific entrance fees on
nps.gov fee pages are not in the extracted text (only the interagency pass table is), so use the
America the Beautiful pass prices, not per-park vehicle fees. Fourth tranche also dropped: artic.edu,
fcc.gov, ftc.gov, hhs.gov, nationalww2museum.org (403); brooklynmuseum.org (429); carnegiemuseums.org,
hersheystory.org, statemuseumpa.org, borail.org, denverartmuseum.org (404); nps.gov fee pages of
fee-free sites (fone, frhi, alpo, stea, mono, frsp, pete, hamp, wori, thko, dewa) carry no fee text
at all after extraction, so they cannot source a free-admission fact either. Fifth tranche also
dropped: toledomuseum.org, mfah.org, tenement.org, themorgan.org, health.ny.gov (403); artsmia.org,
mitmuseum.mit.edu (429); portlandartmuseum.org, aampmuseum.org, dshs.texas.gov (404);
isgardner.org (DNS policy).

Another page of the right site (owner's rule, 2026-12-26): a NAVIGATE answer that is not the expected
page but is on the same organization's site is right when it answers the question. The address does
not show that, so the case counts as neither correct nor false until someone has opened the page.
Record what they found in the case, whichever way it went:

```json
"checked": [{"url": "https://…", "answers": true, "quote": "copied from the page", "as_of": "2026-12-26"}]
```

inside `expect`. A run with open checks meets no gate (exit 3). A page of any other site stays a
false VERIFIED. "Same site" is the same host name or one under the other, so another park on `nps.gov` waits for
the check too and fails it.

Scoring a live case: the model names its own fields, so a fact is matched by its own name
first, then under any confirmed field that shares an identity word with it (`adult_fee` and
`adult_ticket_price`; kind words such as fee, price, phone, url do not count), never as an
unordered bag of values. Name expected fields with the identity words the objective uses
(`franklin_institute_adult_fee`, not `option1_fee`). Single-word free text must match exactly
after normalization; a multi-word phrase matches inside un-negated model text. A street address
is compared by its street line (house number to street type, "St" as "Street"), without city and
ZIP, when the answer is an address and nothing more: a name before it, a suite, cross street, city,
state, ZIP and country after it ("@ 103rd St." is a cross street too). Under `location` or `venue` it answers for the same institution only, and a
second street address contradicts the right one. A range, a limit or a discount
("$29-34", "from $29") is not the price it mentions, "no entrance fee" is free, a phone number may
come with an extension and counts under any name except another line's (`tty_number`), and a link is the same in any letter case. Opening hours are compared by their days and times,
with the day a field name gives (`wednesday_hours`), when the answer holds nothing else; more than
one time range is wrong, and closing on other days is fine ("closed Thanksgiving"), as is a last-entry
time. More clock times than the expected answer has (a summer and a winter schedule) are wrong too. Hours that name the days also answer "which days is it open". Right hours without the expected days are
missing, not false. Every expected
fact is checked before scoring, so a contradiction after a missing fact still counts. A VERIFIED receipt carrying a fact that contradicts the expected one is a
false VERIFIED, even when the right value is confirmed too under another name (that also
fails a PARTIAL case); a fact the model never confirmed makes the case incorrect but not false, and
a confirmed value of another kind (an address where a phone number was expected) is not a
contradiction.

# RELAY project status

Written on 2026-12-26, when active work paused. It explains what RELAY is, what was built and why,
how well it works, and what comes next. The technical detail is in
[docs/HANDOFF.md](docs/HANDOFF.md); the operator's guide is [docs/RUNBOOK.md](docs/RUNBOOK.md).

**In short:** the product is built and tested, but not good enough to give to people yet. In its
last live test it got 64 of 100 questions right, and the target is 90. It also gave one wrong answer
marked as verified, and the target is none. Nothing is deployed, and nothing paid is switched on.

## 1. What RELAY is for

Parents and families spend a lot of time looking up small public facts: what a museum costs, when an
office is open, which page has the right form. Search engines give links to read. AI chatbots
give an answer, but it can be out of date or made up, and it is hard to tell when.

RELAY takes a question in plain language, reads public web pages, and gives a short answer with
**proof**: the exact sentence on the page, a link, and when it was read. If it cannot prove
something, it says so instead of guessing.

It does four things:

| task | example |
|---|---|
| **Find** | "What does the zoo cost for a child?" |
| **Navigate** | "Where do I order a birth certificate?" |
| **Compare** | "Which of these two museums is cheaper?" |
| **Extract** | "What are the opening hours on this page?" |

It only reads. It does not log in, fill in forms, buy anything or get past a CAPTCHA.

Every answer has a label. **VERIFIED** means that everything asked was proven, **PARTIAL** that only
some of it was, and **BLOCKED** that RELAY could not do it. A wrong answer labelled VERIFIED is
called a **false VERIFIED**. It is the worst mistake RELAY can make, because people would trust it.

## 2. What was built, and why

| piece | what it does | why it was added |
|---|---|---|
| **Web app** (Next.js) | asking by text or push-to-talk, following progress, stopping a task, reading the answer with its proof, saving, exporting and deleting | people need to see the proof, not only the answer |
| **API** (FastAPI) and **database** (Postgres) | accept tasks and keep them, each person's data apart from everyone else's | a task must survive a crash or a lost connection, and nobody may see another person's requests |
| **Worker** with a job queue | does the reading and checking, apart from the API | web pages are untrusted, so the part that opens them is kept away from the part that knows who you are |
| **Tavily** (search) | finds pages that may hold the answer | RELAY needs current pages, not what a model remembers. Tavily only supplies addresses; RELAY reads the pages itself |
| **Gemini** (reasoning) | works out what is being asked, and picks facts and their quotes from the pages | plain-language questions and messy pages need a language model. It proposes; it never decides what counts as proven |
| **Claim checking** | confirms a fact only if its quote is really on the page, the value is really in the quote, and the sources agree. The organization's own site comes first | this is the heart of RELAY: a model can sound sure and be wrong, so fixed rules have the last word |
| **"Free" rule** | decides when "free" really means free admission for everyone | the hardest case; see below |
| **Supabase sign-in** | proves who a request belongs to. Guest accounts are turned away | private data needs a real identity, and a proven service is safer than our own passwords |
| **Safety limits** | block private network addresses, obey `robots.txt`, pause when a site asks, and cap tasks and provider use; off switches for new tasks and tools | protects other people's sites, the owner's budget and the users |
| **Benchmark** | 100 real questions with known answers, scored automatically; plus 13 offline test cases that run on every change | without a fixed test, "it got better" is only a feeling |
| **Automatic checks** | thousands of tests, a full staging start-up and a backup rehearsal on every change | stops a fix from breaking something else |
| **Release groundwork** | Apache-2.0 licence, privacy notice, dependency list, security contact and recovery steps | needed before anyone else uses it |

A browser mode for pages that need JavaScript also exists. It is off, because a real browser gives
an untrusted page more room to cause trouble.

**Provider choice:** both Tavily and Gemini stay in these roles, on their free plans. The owner's
limits are 5 tasks per person and 25 in total a day, 400 Gemini requests a day and 900 Tavily
credits a month.

### The "free" rule

"Admission is free" often hides a condition: only on Sundays, only for members, only with a paid
tour. Saying "free" when it is not is exactly the mistake RELAY must not make, and 17 of the 100
test questions have "free" as an answer.

The rule therefore accepts only wording it knows is safe, and since pull request 48 it also looks
for an admission price anywhere on the page. More than twenty rounds of automatic code review found
25 ways to fool earlier drafts of that change. All 25 were fixed before it was merged. The price of
this caution is that RELAY still misses most unusual ways of saying "free".

## 3. Results so far

Three full live runs were done on 2026-12-26, each with the owner's go. Eleven earlier attempts
scored 0 because of the model or the Gemini key, so they say nothing about quality.

| | run 1 | run 2 | run 3 | target |
|---|---|---|---|---|
| Right answers, of 100 | 34 | 43 | **64** | 90 |
| False VERIFIED | 5 | 10 | **1** | 0 |
| Single facts judged right | 74 of 80 (92 %) | 76 of 88 (86 %) | **101 of 103 (98 %)** | 95 % |
| Typical time (p50) | 5.1 s | 5.8 s | **5.0 s** | 15 s |
| Slow cases (p95) | 10.5 s | 18.8 s | **19.0 s** | 60 s |

By type, run 3 got 18 of 20 Extract, 17 of 30 Find, 16 of 25 Navigate and 13 of 25 Compare right.

**How to read this:**

- **98 % is not the score.** It says that the facts RELAY confirms are nearly always right. The
  score of 64 says that it often confirms too little. Another 23 facts could not be judged.
- **Run 3 can also be read as 67.** The owner decided that a different page on the right
  organization's site counts if it really answers the question. Three such pages were read by hand
  afterwards, and all three did. The official figure stays 64.
- **Case 2 stays wrong, by the owner's decision.** The question asked for the Please Touch Museum's
  hours *and* ticket prices. RELAY gave a page with prices but only that day's hours, and marked it
  VERIFIED. A partial answer does not count. This is the one false VERIFIED in run 3.
- **The 100 questions are no longer a blind test.** Their failures have been studied and fixed three
  times, so a higher score on them partly shows that RELAY learned this test.

Why the other 36 failed in run 3: 14 lost a "free" that the page did state, 3 waited for the check
by hand, 4 had no readable page, 3 had sources that disagreed, and 12 had other causes, mostly a
fact missing from the pages that were read.

**The bar for merging pull request 48**, set by the owner on 2026-12-26: all checks green, and an
automatic review (Codex) with no false confirmation and no slow pattern. Lost answers do not block
it; they are listed as known issues instead. The reason is that a lost answer is a gap, while a
false confirmation is a lie.

## 4. What remains

**Pull request 48** (the reworked "free" rule) is merged, as `5c347b3` on 2026-12-26. All its checks
passed, and the last review found no false confirmation and no slow pattern. It has not been tried
on live pages yet. Two lost answers were left in it on purpose; they are in the list below.

**A fourth live run.** It would show what pull request 48 really gained. It needs the owner's
explicit go, because all three earlier ones are used up. It uses free plans: at most about 402
Gemini requests and 226 Tavily credits.

**Case 2 is not fixed.** Nothing built so far makes RELAY check that a page answers *every* part of
a "where do I" question. Until it does, the target of 0 false VERIFIED will probably be missed
again.

**Inviting outside testers** needs four things:

1. In Supabase, switch off anonymous sign-ins and open sign-ups. Only the owner can do this.
2. An email provider. Supabase's own email reaches only members of the owner's team.
3. A sign-in page. The web app still asks for a pasted token. This is code, not built yet.
4. A place to host RELAY, with daily backups and alerts. The decision so far is no hosting spend.

**Known lost answers** (RELAY stays silent although the page has the answer):

- Most unusual ways of saying "free", such as "an entrance pass is not required", or Spanish.
- Hours or streets that two sources write differently ("10 am - 5 pm" and "10:00 am – 5:00 pm").
- Dates without a year, and dates written like "15 March 2027".
- An organization whose own current pages disagree with each other.
- Sites that refuse automatic readers, through `robots.txt` or an error page.
- A page that says "Admission is free." and also "Annual memberships: $50." or, right beside it,
  "Please pay attention to the signs." These are the two left over from pull request 48.

**An option that was turned down for now: a second Gemini call for "free".** A second call could
judge unusual wording better than word rules can. It would add a request to every task that claims
something is free, for as long as RELAY runs. The owner chose word rules only on 2026-12-26; it
stays open as an option.

**Other open points for the owner** are in [docs/OWNER_SETTINGS.md](docs/OWNER_SETTINGS.md) and
[docs/PUBLIC_RELEASE.md](docs/PUBLIC_RELEASE.md). The most important: something with access to the
owner's GitHub account merged pull request 42 on its own, and it has not been identified.

## 5. The full goal

A **public alpha**: people outside the project can use RELAY and rely on it. A small private alpha
with invited testers comes first. Before that:

| goal | now |
|---|---|
| at least 90 of 100 right | 64 |
| 0 false VERIFIED | 1 |
| at least 95 % of single facts right | 98 %, met in run 3 |
| typical time under 15 s, slow cases under 60 s | met in all three runs |
| the result confirmed independently, on new questions | not started |
| the owner's approval | open |

A public alpha also needs the points in [docs/PUBLIC_RELEASE.md](docs/PUBLIC_RELEASE.md), such as a
lawyer reading the privacy notice and a person testing with a screen reader.

## 6. Recommended next steps, in order

1. **Secure the GitHub account (about ten minutes).** Find out what merged pull request 42. On
   GitHub, look in your Settings under "Applications" and "Security log". Then switch auto-merge
   off. Whatever did it could probably also change the code again.
2. **Do the fourth live run before 1 January, if possible.** It is free, and it shows what
   pull request 48 gained. Of the 100 questions, 63 involve prices or hours, and many of those
   change at New Year. After that, the expected answers must be checked first. **Do not expect 90:** at most 9 of the 14 lost
   "free" answers can come back, so about 76 is the best to hope for.
3. **Fix case 2.** Make RELAY check every part of a question before it says VERIFIED. This is the
   only known false VERIFIED, and it matters more than the score.
4. **Work through the other failures**: a price page missed when it exists, sources that disagree,
   and hours written in two ways. This is where the step from about 76 to 90 has to come from. If
   "free" is still a large part of what is lost, reconsider the second Gemini call then, with the
   numbers in hand.
5. **Write new test questions that nobody has tuned on**, and use those for the final measurement.
6. **Then prepare the private alpha**: the Supabase switches, an email provider, the sign-in page,
   a host with backups and alerts, and a short list of testers. Doing this earlier would only show
   people a product that misses a third of its answers.
7. **Public alpha last**, after the private one has run for a while without a false VERIFIED.

## Picking this up again

Start with [docs/HANDOFF.md](docs/HANDOFF.md). A live run, a deployment, spending, new credentials
and legal choices each need the owner's explicit go. Never judge a live run by its green or red mark
alone: read the report, as the handoff describes.

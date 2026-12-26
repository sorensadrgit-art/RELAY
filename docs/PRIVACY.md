# Privacy notice

For the people who test RELAY. It describes what the code does today and the periods the owner chose
on 2026-12-25. RELAY is not open to the public, and nothing is hosted yet. This text has not been
reviewed by a lawyer.

**In short:** RELAY keeps your requests and the answers until you delete them. It sends your request
to Google and to Tavily to find an answer. **Do not put personal, medical or confidential
information into a request.**

## What leaves RELAY, and to whom

| service | what it gets | why |
|---|---|---|
| Google, Gemini API | your request, a page address you add, your answers to RELAY's questions, and the text of the public pages RELAY reads for you | to understand the request and find the facts on the page |
| Tavily | your request, or searches made from it, and the names of websites to search in | to find pages |
| Supabase | your sign-in: email address and account id | to know who you are |
| the websites RELAY reads | the address of the page and RELAY's name ([BOT.md](BOT.md)); nothing about you, unless your request names it and it ends up in a page address | to read the page |

RELAY uses the **free** level of the Gemini API. Under
[Google's terms](https://ai.google.dev/gemini-api/terms) for unpaid services, Google may use what is
sent and what comes back to improve its products, and people at Google may read it. Tavily's
[privacy policy](https://www.tavily.com/privacy) lets it use queries to improve later answers unless
that is switched off in the account.

Screenshots you upload are not sent to any of them. RELAY sells nothing and has no advertising or
analytics.

## What RELAY keeps, and for how long

| what | how long |
|---|---|
| your requests, the answers with their short quotes (500 characters or less), the addresses of the pages they came from, what you saved, and your display settings | until you delete the task or your account |
| text of the pages RELAY reads | not stored; it is in memory while your task runs |
| pictures of the pages RELAY reads | none are taken |
| screenshots you upload yourself | until your task ends, at most about 24 hours |
| how many tasks you started today | until the day ends (UTC); deleting your account does not remove it earlier |
| a log of exports, deletions and changes to switches: time, account id, action and counts, never what you asked | 90 days, also after you delete your account |
| backups | 30 days at most, so deleted data is gone from them within 30 days |
| your sign-in at Supabase | until the owner removes it; deleting your data in RELAY does not remove it |

Technical logs hold times, task ids and error codes, not requests or page text.

## What you can do

- **See and take your data:** Settings, "Export my data".
- **Delete it:** one task at a time, or everything in Settings. It leaves the database at once and
  the backups within 30 days.
- **Remove your sign-in or ask a question:** ask the person who invited you. Otherwise open an
  [issue](https://github.com/sorensadrgit-art/RELAY/issues) that says only that you have a privacy
  question. Issues are public, so leave out anything personal.

A change to this notice appears in this file's history.

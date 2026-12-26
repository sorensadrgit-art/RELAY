# RELAYBot

You are probably here because `RELAYBot` is in your server's log. RELAY is a private project that
answers one person's question at a time, such as "what does this museum charge for children?", from
public web pages, and shows the page each fact came from.

```
User-Agent: RELAYBot/0.1 (+https://github.com/sorensadrgit-art/RELAY/blob/main/docs/BOT.md)
```

## What it does

- It opens a page because a person asked something, at most three pages for each question (and asks for at most six, when some cannot be read). It does
  not crawl, does not follow the links it finds, and builds no index.
- It reads text. It does not run scripts, fill in forms or download files. A browser mode exists and
  is switched off; it uses the same name and rules, except that a redirect is checked after it was
  followed, and then not read.
- It does not store the page. It keeps short quotes of at most 500 characters with your address, as
  the source of the answer.
- The page text goes to Google's Gemini API to find the fact. RELAY uses the free level, where
  Google may use it to improve its products.

## What it respects

- **`robots.txt`**, before every page and every redirect, under the name `RELAYBot` or `*`
  (RFC 9309). It is read again after an hour. If your server answers it with an error (5xx) or not at
  all, RELAYBot stays away and asks again after a minute or more. `Crawl-delay` is not part of that standard and is not read.
- **429 and 503:** it leaves your whole host alone for as long as `Retry-After` says, at least one
  minute and at most a day.
- **Sign-ins, paywalls and CAPTCHAs:** it never tries to get past one. It stops and tells the person
  to open the page themselves.

## Keep it out

In `robots.txt`:

```
User-agent: RELAYBot
Disallow: /
```

It takes effect within an hour. If you cannot change that file, or something looks wrong, open an
[issue](https://github.com/sorensadrgit-art/RELAY/issues) with the name of your site and the time you
saw. To report a security problem, see [SECURITY.md](../SECURITY.md).

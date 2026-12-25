"""Main-text extraction with trafilatura; falls back to stripped HTML text."""

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

import lxml.html
import trafilatura
from lxml import etree
from trafilatura.settings import Document

from relay_worker.adapters.fetch import FetchResult


@dataclass(frozen=True)
class Extracted:
    text: str
    title: str | None
    links: list[str] = field(default_factory=list)


def extract_text(result: FetchResult) -> Extracted:
    html = result.body.decode("utf-8", errors="replace")
    if result.content_type == "text/plain":
        return Extracted(text=html, title=None)
    doc = trafilatura.bare_extraction(
        html, url=result.url_final, include_tables=True, include_links=True, with_metadata=True
    )
    if not isinstance(doc, Document):  # None, or a dict only when as_dict=True
        return Extracted(
            text=_fallback_text(html),
            title=page_title(html) or None,
            links=_links(html, result.url_final),
        )
    title: str | None = page_title(html) or doc.title or None
    text: str = doc.text or _fallback_text(html)
    return Extracted(text=text, title=title, links=_links(html, result.url_final))


def own_words(body: str) -> str:
    """The page's text without lines that imitate ours: "Page address:" and "Page title:" are how
    the worker says where it is, so a page must not be able to say them."""
    return re.sub(r"(?i)\bpage\s+(address|title)\s*:", r"page \1 -", body)


def page_title(html: str) -> str:
    """The title in the page's head: often the only place that names the institution."""
    root = _parse(html)
    title = root.findtext(".//title") if root is not None else None
    return " ".join((title or "").split())[:200]


def model_document(body: str, links: list[str], limit: int) -> str:
    """Body plus links in at most `limit` characters, the form sent to the model. A page that
    does not fit keeps the start of its body and up to a quarter of the space for links. Only
    whole words and whole links are kept: a price or URL cut short would still be on the page,
    so a wrong value could pass verification."""
    whole = "\n".join([body, *links])
    if len(whole) <= limit:
        return whole
    doc = _cut(body, limit - min(sum(len(link) + 1 for link in links), limit // 4))
    for link in links:
        if len(doc) + 1 + len(link) <= limit:
            doc += "\n" + link
    return doc


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit + 1]
    line_end = head.rfind("\n")
    if line_end >= limit * 0.8:  # a whole line is worth a little space: no half sentence
        return head[:line_end]
    words = head.rsplit(None, 1)
    return words[0] if len(words) == 2 else ""


def _parse(html: str) -> lxml.html.HtmlElement | None:
    try:
        return lxml.html.fromstring(html)
    except (ValueError, etree.ParserError):
        return None


def _fallback_text(html: str) -> str:
    root = _parse(html)
    if root is None:
        return ""
    for bad in list(root.iter("script", "style", "nav", "header", "footer")):
        if bad.getparent() is not None:
            bad.drop_tree()
    return re.sub(r"\s+", " ", root.text_content()).strip()


def _links(html: str, base: str) -> list[str]:
    root = _parse(html)
    if root is None:
        return []
    seen: dict[str, None] = {}
    for _el, attr, href, _pos in root.iterlinks():
        if attr == "href" and not href.startswith(("mailto:", "tel:", "#", "javascript:")):
            # As a browser does: no line breaks in a URL, or a link could add a line of ours.
            try:
                url = urljoin(base, re.sub(r"[\r\n\t]", "", href))
            except ValueError:  # "http://[your-site]/": a dead link, not a dead page
                continue
            seen[re.sub(r"\s", "%20", url)] = None
    return list(seen)

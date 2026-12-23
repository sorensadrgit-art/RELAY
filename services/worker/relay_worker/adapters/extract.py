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
            text=_fallback_text(html), title=None, links=_links(html, result.url_final)
        )
    title: str | None = doc.title or None
    text: str = doc.text or _fallback_text(html)
    return Extracted(text=text, title=title, links=_links(html, result.url_final))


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
            seen[urljoin(base, href)] = None
    return list(seen)

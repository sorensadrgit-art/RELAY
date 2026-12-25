"""safe_public_fetch against an httpx.MockTransport that plays the remote server.
The URL policy pins public IPs; the transport sees the IP in the URL and the real
host in the Host header (and sni_hostname), exactly as a live fetch would."""

import asyncio
import hashlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from relay_worker.adapters.extract import extract_text
from relay_worker.adapters.fetch import USER_AGENT, FetchError, FetchResult, safe_public_fetch
from relay_worker.policy import PolicyDenied, UrlPolicy

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "web" / "summer_soccer" / "index.html"
HTML = FIXTURE.read_bytes()
PUBLIC = "93.184.216.34"
DNS = {"fixture.example": [PUBLIC], "internal.example": ["10.0.0.5"], "other.example": ["2.2.2.2"]}


async def resolver(host: str) -> list[str]:
    return DNS[host]


class SlowStream(httpx.AsyncByteStream):
    def __init__(self, gate: asyncio.Event) -> None:
        self._gate = gate

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"<html><body>first chunk"
        self._gate.set()
        await asyncio.sleep(0.2)
        yield b" never read</body></html>"


class Server:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.gate = asyncio.Event()

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        html = {"content-type": "text/html; charset=utf-8"}
        if path == "/":
            return httpx.Response(200, headers=html, content=HTML)
        if path == "/to-private":
            return httpx.Response(302, headers={"location": "https://internal.example/"})
        if path == "/relative":
            return httpx.Response(301, headers={"location": "/"})
        if path.startswith("/loop/"):
            n = int(path.rsplit("/", 1)[1])
            return httpx.Response(302, headers={"location": f"/loop/{n + 1}"})
        if path == "/big":
            return httpx.Response(200, headers=html, content=b"x" * 2048)
        if path == "/doc.pdf":
            return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")
        if path == "/slow":
            return httpx.Response(200, headers=html, stream=SlowStream(self.gate))
        if path == "/missing":
            return httpx.Response(404, headers=html, content=b"<html>nope</html>")
        raise AssertionError(path)


@pytest.fixture
def server() -> Server:
    return Server()


@pytest.fixture
def policy() -> UrlPolicy:
    return UrlPolicy(resolver=resolver)


async def fetch(server: Server, policy: UrlPolicy, url: str, **kw: object):  # type: ignore[no-untyped-def]
    return await safe_public_fetch(
        url,
        policy,
        transport=httpx.MockTransport(server.handle),
        **kw,  # type: ignore[arg-type]
    )


async def test_fetch_fixture_returns_sha_and_time(server: Server, policy: UrlPolicy) -> None:
    before = datetime.now(UTC)
    result = await fetch(server, policy, "https://fixture.example/")
    assert result.status == 200
    assert result.content_type == "text/html"
    assert result.body == HTML
    assert result.sha256 == hashlib.sha256(HTML).hexdigest()
    assert before <= result.retrieved_at <= datetime.now(UTC)
    assert result.url_final == "https://fixture.example/"
    assert result.hops == ["https://fixture.example/"]
    req = server.requests[0]
    assert req.url.host == PUBLIC  # connected to the pinned IP
    assert req.headers["host"] == "fixture.example"
    assert req.extensions["sni_hostname"] == "fixture.example"
    assert req.headers["user-agent"] == USER_AGENT
    assert req.headers["accept-language"] == "en-US"
    assert "cookie" not in req.headers


async def test_redirect_to_private_denied_at_hop(server: Server, policy: UrlPolicy) -> None:
    with pytest.raises(PolicyDenied) as e:
        await fetch(server, policy, "https://fixture.example/to-private")
    assert e.value.code == "POLICY_PRIVATE_ADDRESS"
    assert len(server.requests) == 1  # the private hop was never requested


async def test_relative_redirect_is_followed_and_recorded(
    server: Server, policy: UrlPolicy
) -> None:
    result = await fetch(server, policy, "https://fixture.example/relative")
    assert result.url_final == "https://fixture.example/"
    assert result.hops == ["https://fixture.example/relative", "https://fixture.example/"]


async def test_more_than_5_redirects_denied(server: Server, policy: UrlPolicy) -> None:
    with pytest.raises(FetchError) as e:
        await fetch(server, policy, "https://fixture.example/loop/0")
    assert e.value.code == "FETCH_TOO_MANY_REDIRECTS"
    assert len(server.requests) == 6  # initial + 5 redirects, then stop


async def test_body_over_limit_truncated_error(server: Server, policy: UrlPolicy) -> None:
    with pytest.raises(FetchError) as e:
        await fetch(server, policy, "https://fixture.example/big", max_bytes=1000)
    assert e.value.code == "FETCH_TOO_LARGE"


async def test_pdf_content_type_rejected(server: Server, policy: UrlPolicy) -> None:
    with pytest.raises(FetchError) as e:
        await fetch(server, policy, "https://fixture.example/doc.pdf")
    assert e.value.code == "FETCH_UNSUPPORTED_TYPE"


async def test_http_error_status_is_reported(server: Server, policy: UrlPolicy) -> None:
    with pytest.raises(FetchError) as e:
        await fetch(server, policy, "https://fixture.example/missing")
    assert e.value.code == "FETCH_HTTP_STATUS"
    assert "404" in str(e.value)


async def test_cancel_event_aborts_midstream(server: Server, policy: UrlPolicy) -> None:
    cancel = asyncio.Event()

    async def trip() -> None:
        await server.gate.wait()
        cancel.set()

    tripper = asyncio.create_task(trip())
    with pytest.raises(FetchError) as e:
        await fetch(server, policy, "https://fixture.example/slow", cancel=cancel)
    await tripper
    assert e.value.code == "FETCH_CANCELLED"


async def test_extract_contains_program_fields_and_not_nav_boilerplate(
    server: Server, policy: UrlPolicy
) -> None:
    result = await fetch(server, policy, "https://fixture.example/")
    extracted = extract_text(result)
    text = extracted.text
    for needle in (
        "Summer Soccer Skills Camp",
        "ages 7–9",
        "March 1, 2026",
        "April 15, 2026",
        "Fairmount Park, Field 3",
        "Shin guards",
    ):
        assert needle in text, needle
    for boilerplate in ("Skip to main content", "Privacy Policy", "Accessibility", "Permits"):
        assert boilerplate not in text, boilerplate
    assert "fee" not in text.lower()
    assert extracted.title is not None and "Summer Soccer Skills Camp" in extracted.title
    assert "https://fixture.example/programs/summer-soccer/faq" in extracted.links


async def test_transport_error_is_a_fetch_error_not_a_crash(policy: UrlPolicy) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(FetchError) as exc:
        await safe_public_fetch(
            "https://fixture.example/", policy, transport=httpx.MockTransport(refuse)
        )
    assert exc.value.code == "FETCH_TRANSPORT"


def _page(body: bytes, charset: str | None = None, kind: str = "text/html") -> FetchResult:
    return FetchResult(
        url_final="https://a.example/",
        status=200,
        content_type=kind,
        body=body,
        sha256="0" * 64,
        retrieved_at=datetime.now(UTC),
        hops=[],
        charset=charset,
    )


@pytest.mark.parametrize(
    ("body", "charset"),
    [
        ("Schüler: £12".encode("cp1252"), "windows-1252"),
        ("Schüler: £12".encode("cp1252"), "ISO-8859-1"),
        ("Schüler: £12".encode("cp1252"), "no-such-charset"),
        ("Schüler: £12".encode("cp1252"), "iso-8859-12"),  # looks right, does not exist
        ("Schüler: £12".encode("cp1252"), "windows-1259"),
        ("Schüler: £12".encode("cp1252"), None),
        ("Schüler: £12".encode(), "iso-8859-1"),  # the label is wrong, the bytes are UTF-8
        ("Schüler: £12".encode("utf-16"), None),
    ],
)
def test_text_is_decoded_as_the_page_says(body: bytes, charset: str | None) -> None:
    assert extract_text(_page(body, charset, "text/plain")).text == "Schüler: £12"


def test_the_charset_in_the_page_itself_counts() -> None:
    html = '<html><head><meta charset="shift_jis"></head><body><p>大人 500円</p></body></html>'
    assert "大人 500円" in extract_text(_page(html.encode("shift_jis"))).text


@pytest.mark.parametrize("charset", ["unicode_escape", "punycode", "base64", "zlib"])
def test_a_page_cannot_pick_an_arbitrary_decoder(charset: str) -> None:
    assert extract_text(_page(b"\\x41 \xff", charset, "text/plain")).text.startswith("\\x41")


def test_a_null_character_in_a_page_is_dropped() -> None:
    assert extract_text(_page(b"Adults\x00 $29", None, "text/plain")).text == "Adults $29"


def test_xhtml_with_a_declaration_keeps_its_links_and_title() -> None:
    html = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml">'
        '<head><title>Zoo</title></head><body><p>Hi</p><a href="/fees">Fees</a></body></html>'
    )
    found = extract_text(_page(html.encode(), None, "application/xhtml+xml"))
    assert found.links == ["https://a.example/fees"] and found.title == "Zoo"


async def test_the_charset_of_the_response_is_kept(policy: UrlPolicy) -> None:
    def reply(_request: httpx.Request) -> httpx.Response:
        kind = {"content-type": 'text/html; Charset="Windows-1252"'}
        return httpx.Response(200, headers=kind, content=b"<p>x</p>")

    got = await safe_public_fetch(
        "https://example.com/",
        UrlPolicy(resolver=_public_host),
        transport=httpx.MockTransport(reply),
    )
    assert got.charset == "windows-1252" and got.content_type == "text/html"


async def _public_host(host: str) -> list[str]:
    return ["93.184.216.34"]

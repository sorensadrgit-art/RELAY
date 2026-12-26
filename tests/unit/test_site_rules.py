"""robots.txt and back-off: asked before every hop, remembered per site."""

import time

import httpx
import pytest

from relay_worker.adapters import site_rules
from relay_worker.adapters.fetch import USER_AGENT, FetchError, FetchResult, safe_public_fetch
from relay_worker.adapters.site_rules import SiteRules
from relay_worker.policy import UrlPolicy

DNS = {"a.example": ["93.184.216.34"], "b.example": ["2.2.2.2"]}
PAGE = httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>ok</html>")
Reply = httpx.Response | Exception


async def _resolve(host: str) -> list[str]:
    return DNS[host]


class Site:
    """Answers by host and path; robots.txt is 404 unless given."""

    def __init__(self, **robots: Reply) -> None:
        self.pages: dict[str, Reply] = {}
        self.robots = robots
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        self.asked.append(host + request.url.path)
        if request.url.path == "/robots.txt":
            reply = self.robots.get(host[0], httpx.Response(404))
        else:
            reply = self.pages.get(host + request.url.path, PAGE)
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(reply.status_code, headers=reply.headers, content=reply.content)


def _txt(body: str, status: int = 200, kind: str = "text/plain") -> httpx.Response:
    return httpx.Response(status, headers={"content-type": kind}, content=body.encode())


async def _get(site: Site, rules: SiteRules, url: str = "https://a.example/page") -> FetchResult:
    policy = UrlPolicy(resolver=_resolve)
    return await safe_public_fetch(url, policy, rules=rules, transport=httpx.MockTransport(site))


async def _code(site: Site, rules: SiteRules, url: str = "https://a.example/page") -> str:
    try:
        await _get(site, rules, url)
    except FetchError as exc:
        return exc.code
    return "ok"


def test_the_user_agent_names_the_bot_and_a_page_that_explains_it() -> None:
    assert USER_AGENT.startswith("RELAYBot/")
    assert "+https://github.com/sorensadrgit-art/RELAY/blob/main/docs/BOT.md" in USER_AGENT


@pytest.mark.parametrize(
    ("robots", "said"),
    [
        (_txt("User-agent: *\nDisallow: /"), "FETCH_ROBOTS"),
        (_txt("User-agent: RELAYBot\nDisallow: /page"), "FETCH_ROBOTS"),
        (_txt("\ufeffUser-agent: relaybot\nDisallow: /"), "FETCH_ROBOTS"),
        (_txt("User-agent: *\nDisallow: /", kind="application/octet-stream"), "FETCH_ROBOTS"),
        (_txt("User-agent: *\nDisallow: /\n\nUser-agent: RELAYBot\nAllow: /"), "ok"),
        (_txt("User-agent: GPTBot\nDisallow: /"), "ok"),
        (_txt("User-agent: RELAYBot/0.1\nDisallow: /"), "FETCH_ROBOTS"),  # copied from a log
        (
            _txt("User-agent: *\nAllow: /\n\nuser-agent : relaybot/9 (x)\nDisallow: /"),
            "FETCH_ROBOTS",
        ),
        (_txt("User-agent: *\nDisallow: /private"), "ok"),
        (_txt("<html>not found</html>", kind="text/html"), "ok"),
        (_txt("", 404), "ok"),
        (_txt("", 403), "ok"),  # RFC 9309: "unavailable" means no rules
        (_txt("", 500), "FETCH_ROBOTS"),  # RFC 9309: "unreachable" means keep out
        (_txt("", 429), "FETCH_BACKOFF"),
        (_txt("", 503), "FETCH_BACKOFF"),
        (httpx.ConnectError("refused"), "FETCH_ROBOTS"),
    ],
)
async def test_robots_txt_decides_before_the_page_is_opened(robots: Reply, said: str) -> None:
    site = Site(a=robots)
    assert await _code(site, SiteRules()) == said
    assert site.asked[0] == "a.example/robots.txt"
    assert ("a.example/page" in site.asked) == (said == "ok")


async def test_the_query_is_part_of_what_robots_txt_decides_on() -> None:
    site = Site(a=_txt("User-agent: *\nDisallow: /*?s="))
    assert await _code(site, SiteRules(), "https://a.example/page?s=1") == "FETCH_ROBOTS"
    assert await _code(site, SiteRules(), "https://a.example/page") == "ok"


@pytest.mark.parametrize("status", [429, 503])
async def test_a_pause_asked_for_by_robots_txt_itself_is_kept(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    now = 1000.0
    monkeypatch.setattr(site_rules, "_now", lambda: now)
    site, rules = Site(a=httpx.Response(status, headers={"retry-after": "3600"})), SiteRules()
    assert await _code(site, rules) == "FETCH_BACKOFF"
    now += 3599
    assert await _code(site, rules) == "FETCH_BACKOFF"
    assert site.asked == ["a.example/robots.txt"]
    site.robots = {}
    now += 2
    assert await _code(site, rules) == "ok"


@pytest.mark.parametrize(
    ("robots", "path", "said"),
    [
        ("User-agent: *\nDisallow: /private\nAllow: /private/public", "/private/public/x", "ok"),
        ("User-agent: *\nAllow: /\nDisallow: /private", "/private/x", "FETCH_ROBOTS"),
        ("User-agent: *\nDisallow: /*.php$", "/a.php", "FETCH_ROBOTS"),
        ("User-agent: *\nDisallow: /*.php$", "/a.php5", "ok"),
        ("User-agent: *\nAllow: /page\nDisallow: /page", "/page", "ok"),  # a tie: allowed
        ("User-agent: *\nDisallow: /caf%C3%A9", "/caf\u00e9", "FETCH_ROBOTS"),
        ("User-agent: GPTBot\nUser-agent: *\nDisallow: /", "/x", "FETCH_ROBOTS"),
        (
            "User-agent: RELAYBot\nDisallow: /a\n\nUser-agent: RELAYBot\nDisallow: /b",
            "/b",
            "FETCH_ROBOTS",
        ),
        ("User-agent: *\nDisallow:", "/x", "ok"),
    ],
)
async def test_patterns_and_precedence_follow_rfc_9309(robots: str, path: str, said: str) -> None:
    assert await _code(Site(a=_txt(robots)), SiteRules(), f"https://a.example{path}") == said


@pytest.mark.parametrize("filler", ["\n", " ", "user-agent:", "a"])
async def test_a_hostile_robots_txt_cannot_hold_up_the_worker(filler: str) -> None:
    body = filler * (400_000 // len(filler)) + "\nUser-agent: *\nDisallow: /"
    started = time.perf_counter()
    assert await _code(Site(a=_txt(body)), SiteRules()) == "FETCH_ROBOTS"
    assert time.perf_counter() - started < 2


async def test_each_hop_of_a_redirect_is_asked_about() -> None:
    site = Site(b=_txt("User-agent: *\nDisallow: /"))
    site.pages["a.example/page"] = httpx.Response(302, headers={"location": "https://b.example/x"})
    assert await _code(site, SiteRules()) == "FETCH_ROBOTS"
    assert "b.example/x" not in site.asked


async def test_robots_txt_is_read_once_an_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1000.0
    monkeypatch.setattr(site_rules, "_now", lambda: now)
    site, rules = Site(), SiteRules()
    await _get(site, rules)
    await _get(site, rules, "https://a.example/other")
    assert site.asked.count("a.example/robots.txt") == 1
    now += site_rules.RULES_TTL_S + 1
    await _get(site, rules)
    assert site.asked.count("a.example/robots.txt") == 2


async def test_an_unreachable_robots_txt_is_asked_for_again_after_a_minute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1000.0
    monkeypatch.setattr(site_rules, "_now", lambda: now)
    site, rules = Site(a=_txt("", 500)), SiteRules()
    assert await _code(site, rules) == "FETCH_ROBOTS"
    site.robots = {}
    assert await _code(site, rules) == "FETCH_ROBOTS"
    now += site_rules.PAUSE_S + 1
    assert await _code(site, rules) == "ok"


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize(
    ("retry_after", "pause_s"),
    [
        (None, 60),
        ("5", 60),
        ("600", 600),
        ("999999999", 86400),
        ("soon", 60),
        ("Fri, 01 Jan 2100 00:00:00 GMT", 86400),
    ],
)
async def test_a_busy_site_is_left_alone_for_as_long_as_it_asks(
    monkeypatch: pytest.MonkeyPatch, status: int, retry_after: str | None, pause_s: int
) -> None:
    now = 1000.0
    monkeypatch.setattr(site_rules, "_now", lambda: now)
    site, rules = Site(), SiteRules()
    headers = {"retry-after": retry_after} if retry_after else {}
    site.pages["a.example/page"] = httpx.Response(status, headers=headers)
    assert await _code(site, rules) == "FETCH_HTTP_STATUS"
    asked = len(site.asked)
    now += pause_s - 1
    assert await _code(site, rules, "https://a.example/other") == "FETCH_BACKOFF"
    assert len(site.asked) == asked  # not even robots.txt
    assert await _code(site, rules, "https://b.example/page") == "ok"  # other sites go on
    now += 2
    assert await _code(site, rules, "https://a.example/other") == "ok"


@pytest.mark.parametrize(
    "same_site",
    [
        "https://a.example:443/other",
        "https://a.example./other",
        "HTTPS://A.EXAMPLE/other",
        "http://a.example/other",
    ],
)
async def test_another_spelling_of_the_site_does_not_get_round_a_pause(same_site: str) -> None:
    site, rules = Site(), SiteRules()
    site.pages["a.example/page"] = httpx.Response(429, headers={"retry-after": "600"})
    assert await _code(site, rules) == "FETCH_HTTP_STATUS"
    asked = len(site.asked)
    assert await _code(site, rules, same_site) == "FETCH_BACKOFF"
    assert len(site.asked) == asked


V6 = "https://[2606:4700:4700::1111]"


async def test_a_site_at_an_ipv6_address_is_asked_for_its_rules() -> None:
    site, rules = Site(), SiteRules()
    site.robots["["] = _txt("User-agent: *\nDisallow: /private")
    assert await _code(site, rules, f"{V6}/page") == "ok"
    assert await _code(site, rules, f"{V6}/private") == "FETCH_ROBOTS"
    assert site.asked == ["[2606:4700:4700::1111]/robots.txt", "[2606:4700:4700::1111]/page"]


@pytest.mark.parametrize(
    ("busy", "same_site"),
    [
        (f"{V6}/page", "https://[2606:4700:4700:0:0:0:0:1111]/other"),
        ("https://93.184.216.34/page", "https://0x5db8d822/other"),
        ("https://93.184.216.34/page", "https://1572395042/other"),
    ],
)
async def test_another_spelling_of_an_address_does_not_get_round_a_pause(
    busy: str, same_site: str
) -> None:
    site, rules = Site(), SiteRules()
    site.pages[busy.removeprefix("https://")] = httpx.Response(503, headers={"retry-after": "600"})
    assert await _code(site, rules, busy) == "FETCH_HTTP_STATUS"
    assert await _code(site, rules, same_site) == "FETCH_BACKOFF"


@pytest.mark.parametrize("status", [429, 503])
async def test_a_pause_belongs_to_the_host_that_robots_txt_led_to(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    now = [1000.0]
    monkeypatch.setattr(site_rules, "_now", lambda: now[0])
    to_b = httpx.Response(302, headers={"location": "https://b.example/robots.txt"})
    busy = httpx.Response(status, headers={"retry-after": "3600"})
    site, rules = Site(a=to_b, b=busy), SiteRules()
    assert await _code(site, rules) == "FETCH_ROBOTS"  # A's rules are unknown, A is not busy
    assert not rules.paused("a.example")
    assert await _code(site, rules, "https://b.example/page") == "FETCH_BACKOFF"
    now[0] += 61  # A may be asked again; B, where its robots.txt leads, may not
    assert await _code(site, rules) == "FETCH_ROBOTS"
    assert site.asked == ["a.example/robots.txt", "b.example/robots.txt", "a.example/robots.txt"]
    now[0] += 3600
    site.robots["b"] = _txt("User-agent: *\nAllow: /")
    assert await _code(site, rules) == "ok"


def test_a_shorter_pause_does_not_cut_a_longer_one(monkeypatch: pytest.MonkeyPatch) -> None:
    now, rules = [1000.0], SiteRules()
    monkeypatch.setattr(site_rules, "_now", lambda: now[0])
    for asked in ("100", "900", None):
        rules.busy("a.example", asked)
    now[0] += 899
    assert rules.paused("a.example")
    now[0] += 2
    assert not rules.paused("a.example")


async def test_what_is_remembered_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(site_rules, "MAX_SITES", 2)
    rules = SiteRules()
    for n in range(5):
        DNS[f"s{n}.example"] = ["93.184.216.34"]
        await _get(Site(), rules, f"https://s{n}.example/")
        rules.busy(f"s{n}.example", None)
    assert len(rules._rules) <= 2 and len(rules._pauses._until) <= 2
